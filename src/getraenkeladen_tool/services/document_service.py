from datetime import date, datetime, timezone
import logging
import os
from pathlib import Path
from uuid import uuid4
from shutil import copy2

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..adapter.beleg_ausgabe import DateiBelegAusgabe
from ..kern.ports import BelegAusgabe
from ..kern.regeln.kunde import lieferschein_kontaktzeile
from ..kern.regeln.leergut import pfandstufen_fuer_beleg
from ..kern.regeln.lieferanschrift import abweichende_lieferanschrift, anschrift_auf_beleg, kopfhinweis
from ..kern.regeln.beleg import BelegParameter, BelegSummen, PfandRueckgabe, Position, berechne_beleg, nettopreis
from ..kern.regeln.rechnungsbezug import Rechnungsbezug, belegkopf_angaben, bereinigt, fehlende_bestellnummer
from ..kern.regeln.zahlung import faelligkeitsdatum, fusstext, ist_sepa
from ..models import Customer, DEFAULT_VAT_RATE_PERCENT, Document, DocumentEvent, DocumentLine, OpenItem, Order, Payment
from ..schemas import DepositReturnCreate, DocumentCreate, DocumentLineItem
from .company_profile_service import get_company_profile
from .file_naming_service import DocumentPaths, build_document_paths
from .file_service import ensure_parent_folder, locked_file_message
from .document_event_service import log_document_event
from .girocode_service import girocode_konto
from .settings_service import get_payment_term_days, get_sepa_folder, is_e_invoice_enabled
from .schreibsperre import mit_schreibsperre
from .deposit_service import lieferschein_pfandstufen

_logger = logging.getLogger("getraenkeladen_tool.belege")


# Nummer pruefen und speichern ohne fremden PC dazwischen (Mehrplatzbetrieb).
@mit_schreibsperre
def create_document(
    session: Session,
    payload: DocumentCreate,
    datev_upload_dir: Path | None = None,
    assets: set[str] | None = None,
    ausgabe: BelegAusgabe | None = None,
) -> Document:
    return _create_document_core(
        session,
        payload,
        datev_upload_dir=datev_upload_dir,
        assets=assets,
        ausgabe=ausgabe,
    )


def _create_document_core(
    session: Session,
    payload: DocumentCreate,
    *,
    datev_upload_dir: Path | None = None,
    assets: set[str] | None = None,
    ausgabe: BelegAusgabe | None = None,
    preise_netto_vorgabe: bool | None = None,
    preise_bereits_netto: bool = False,
    auto_commit: bool = True,
) -> Document:
    is_partial_generation = assets is not None
    # None = beides (bisheriges Verhalten); eine leere Menge = nur den Beleg speichern
    # (Belegausgabe: PDF/Excel entstehen spaeter per Knopf, siehe belegausgabe_service).
    requested_assets = {"excel", "pdf"} if assets is None else set(assets)
    if not requested_assets <= {"excel", "pdf"}:
        raise ValueError("assets darf nur excel und pdf enthalten.")

    customer = session.get(Customer, payload.customer_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")

    document_type = payload.document_type.strip()
    document_number = payload.document_number.strip()
    document = _existing_document(session, document_type, document_number)
    # Gewerbekunde mit Netto-Preisen: Die Artikelpreise (brutto im Stamm) werden hier
    # einmal in Nettopreise umgerechnet; alles Weitere rechnet mit Nettobetraegen.
    # Bei Gutschriften zu bestehenden Netto-Rechnungen kommen die Snapshot-Zeilen schon
    # netto an (``preise_bereits_netto=True``) und duerfen kein zweites Mal geteilt werden.
    if preise_netto_vorgabe is not None:
        preise_netto = preise_netto_vorgabe
    else:
        preise_netto = bool(document.prices_net) if document is not None else bool(customer.prices_net)
    if preise_netto and not preise_bereits_netto:
        payload = _netto_payload(payload)
    if document is not None and not is_partial_generation:
        raise ValueError(_duplicate_number_message(document_type))
    if document is not None and (document.customer_id != customer.id or document.order_id != payload.order_id):
        raise ValueError(_duplicate_number_message(document_type))

    # Rechnungsdatum (Ausstellung) getrennt vom Lieferdatum; ohne Angabe wie bisher.
    document_date = payload.document_date or payload.delivery_date or "ohne-datum"
    # Lieferschein: Pfandstufen unten vorgedruckt, der Fahrer traegt die Anzahl ein.
    # Lieferschein und Rechnung: Pfandsaetze der gelieferten Ware unten vorgedruckt
    # (Christiane, 30.11.2026), der Fahrer bzw. das Buero traegt nur die Anzahl ein.
    pfand_vordruck = (
        pfandstufen_fuer_beleg(lieferschein_pfandstufen(session), [item.deposit_cents for item in payload.line_items])
        if document_type in {"Lieferschein", "Rechnung"}
        else ()
    )
    payment_term_days = get_payment_term_days(session)
    footer_text = _document_footer_text(document_type, customer, payload, payment_term_days)
    due_date = _invoice_due_date(document_type, customer, document_date, payment_term_days)
    paths = build_document_paths(
        customer_folder=Path(customer.folder_path),
        document_type=document_type,
        document_number=document_number,
        customer_name=customer.name,
        document_date=document_date,
    )
    if document is not None and document.excel_path and document.pdf_path:
        # Ein gespeicherter Beleg behaelt seine Dateinamen (auch aus dem alten Schema "RE_RE-..."),
        # sonst zeigte die Datenbank auf eine schon erzeugte Datei unter anderem Namen nicht mehr.
        paths = DocumentPaths(excel_path=Path(document.excel_path), pdf_path=Path(document.pdf_path))
    source_workbook_path = _latest_customer_excel(Path(customer.folder_path), exclude_path=paths.excel_path)
    line_items = [item.model_dump() for item in payload.line_items]
    deposit_returns = [item.model_dump() for item in payload.deposit_returns]

    if document_type not in {"Rechnung", "Lieferauftrag", "Lieferschein", "Gutschrift"}:
        raise ValueError("Belegtyp muss Rechnung, Lieferschein oder Gutschrift sein.")
    bezug = _credit_note_reference(session, payload) if document_type == "Gutschrift" else None
    rechnungsbezug = _rechnungsbezug(session, customer, payload, document_type, document)
    bestellnummer, kommissionsnummer = _kundennummern(session, payload, document_type, document, rechnungsbezug)

    if document is not None and is_partial_generation and _has_snapshot(session, document.id):
        expected_lines = _document_snapshot_lines(document.id, payload, preise_netto)
        if not _snapshot_matches_payload(session, document.id, expected_lines):
            raise ValueError("Belegdaten passen nicht zum bereits erzeugten Teil-Export. Bitte Excel und PDF zusammen neu erzeugen.")

    ausgabe = ausgabe or DateiBelegAusgabe()
    # Reihenfolge fuer einen sauberen Abbruch: Dateien zuerst in temporaere Pfade,
    # dann die Datenbank vorbereiten, dann die Dateien an ihren Platz schieben und
    # erst ganz zum Schluss committen. Scheitert unterwegs etwas, bleibt weder eine
    # halbe Datei im Kundenordner noch ein Datensatz ohne Datei zurueck.
    temp_paths: dict[str, Path] = {}
    try:
        if "excel" in requested_assets:
            temp_paths["excel"] = _temporary_path(paths.excel_path)
            ausgabe.schreibe_excel(
                temp_paths["excel"],
                document_type,
                customer.name,
                document_number,
                line_items,
                belegdatum=document_date,
                pfand_rueckgaben=deposit_returns,
                lieferpauschale_aktiv=payload.delivery_fee_enabled,
                lieferpauschale_cents=payload.delivery_fee_cents,
                lieferhinweis=payload.delivery_comment,
                fusstext=footer_text,
                vorlage=source_workbook_path,
                pfand_vordruck=pfand_vordruck,
                preise_netto=preise_netto,
            )

        if "pdf" in requested_assets:
            e_invoice_company_profile = None
            if document_type in {"Rechnung", "Gutschrift"} and is_e_invoice_enabled(session):
                e_invoice_company_profile = get_company_profile(session)
            temp_paths["pdf"] = _temporary_path(paths.pdf_path)
            ausgabe.schreibe_pdf(
                temp_paths["pdf"],
                document_type,
                customer.name,
                document_number,
                line_items,
                belegdatum=document_date,
                pfand_rueckgaben=deposit_returns,
                kundenadresse=anschrift_auf_beleg(document_type, customer.address, customer.delivery_address),
                lieferpauschale_aktiv=payload.delivery_fee_enabled,
                lieferpauschale_cents=payload.delivery_fee_cents,
                lieferhinweis=kopfhinweis(
                    document_type, customer.address, customer.delivery_address, payload.delivery_comment
                ),
                fusstext=footer_text,
                company_profile=e_invoice_company_profile,
                faelligkeitsdatum=due_date,
                bezug=bezug,
                zahlart=customer.payment_method,
                lieferdatum=payload.delivery_date,
                girocode_konto=girocode_konto(session, document_type, customer.payment_method),
                pfand_vordruck=pfand_vordruck,
                rechnungsbezug=rechnungsbezug,
                kopfangaben=belegkopf_angaben(document_type, rechnungsbezug, bestellnummer, kommissionsnummer),
                preise_netto=preise_netto,
                kontaktzeile=(
                    lieferschein_kontaktzeile(customer.contact_name, customer.phone)
                    if document_type == "Lieferschein"
                    else None
                ),
                summen_leer_fuer_fahrer=bool(payload.blank_totals_for_driver),
            )

        document = _store_document(
            session,
            document,
            customer,
            payload,
            document_type,
            document_number,
            paths,
            footer_text,
            due_date,
            preise_netto,
        )
        _store_rechnungsbezug(document, rechnungsbezug)
        if document_type not in RECHNUNGSARTIGE_BELEGE:
            document.customer_order_reference = bestellnummer
        document.commission_number = kommissionsnummer

        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for asset, temp_path in temp_paths.items():
            final_path = paths.excel_path if asset == "excel" else paths.pdf_path
            if temp_path.exists():
                os.replace(temp_path, final_path)
                if asset == "pdf":
                    document.pdf_created_at = created_at
                else:
                    document.excel_created_at = created_at

        if "pdf" in requested_assets:
            apply_pdf_folder_copies(session, document, paths.pdf_path, datev_upload_dir=datev_upload_dir)

        if auto_commit:
            session.commit()
    except PermissionError as error:
        session.rollback()
        for temp_path in temp_paths.values():
            temp_path.unlink(missing_ok=True)
        _logger.warning("Datei gesperrt bei %s %s: %s", document_type, document_number, error)
        raise ValueError(f"{document_type} {document_number}: {locked_file_message(error.filename)}") from error
    except Exception:
        session.rollback()
        for temp_path in temp_paths.values():
            temp_path.unlink(missing_ok=True)
        _logger.exception("Beleg konnte nicht erstellt werden: %s %s", document_type, document_number)
        raise
    if auto_commit:
        session.refresh(document)
    _logger.info("Beleg gespeichert: %s %s (%s)", document_type, document_number, ", ".join(sorted(requested_assets)))
    return document


def apply_pdf_folder_copies(
    session: Session,
    document: Document,
    pdf_path: Path,
    *,
    datev_upload_dir: Path | None = None,
) -> None:
    """Ein gemeinsamer Pfad fuer DATEV- und SEPA-Ordnerkopien nach der PDF-Erzeugung.

    Wird sowohl bei direkter Erstellung (``create_document``) als auch bei
    nachtraeglicher/getrennter Ausgabe (``beleg_ausgeben``, UI, Sammelabrechnung)
    genutzt, damit keine Kopie still entfaellt.
    """
    if not pdf_path.is_file():
        return
    document_date = document.document_date or document.delivery_date or "ohne-datum"
    if document.document_type in RECHNUNGSARTIGE_BELEGE and datev_upload_dir is not None and not document.datev_export_path:
        document.datev_export_path = _try_copy_to_datev(pdf_path, datev_upload_dir, document_date)

    payment_method = document.payment_method or (document.customer.payment_method if document.customer is not None else None)
    sepa_folder = get_sepa_folder(session)
    if document.document_type == "Rechnung" and ist_sepa(payment_method) and sepa_folder:
        target = sepa_folder / document_date[:7] / pdf_path.name
        already_logged = (
            session.scalar(
                select(DocumentEvent.id)
                .where(DocumentEvent.document_id == document.id)
                .where(DocumentEvent.event == "sepa_ordner")
                .limit(1)
            )
            is not None
        )
        copied = str(target) if target.is_file() else _try_copy_to_datev(pdf_path, sepa_folder, document_date)
        if copied is not None and not already_logged:
            log_document_event(session, document.id, "sepa_ordner", str(sepa_folder))


def _temporary_path(final_path: Path) -> Path:
    ensure_parent_folder(final_path)
    return final_path.with_name(f"{final_path.stem}.tmp-{uuid4().hex}{final_path.suffix}")


def _store_document(
    session: Session,
    document: Document | None,
    customer: Customer,
    payload: DocumentCreate,
    document_type: str,
    document_number: str,
    paths,
    footer_text: str | None,
    due_date: str | None,
    preise_netto: bool = False,
) -> Document:
    if document is None:
        document = Document(
            customer_id=customer.id,
            order_id=payload.order_id,
            document_type=document_type,
            document_number=document_number,
            excel_path=str(paths.excel_path),
            pdf_path=str(paths.pdf_path),
            datev_export_path=None,
            document_date=payload.document_date or payload.delivery_date,
            delivery_date=payload.delivery_date,
            delivery_slot=payload.delivery_slot,
            delivery_fee_enabled=payload.delivery_fee_enabled,
            delivery_fee_cents=payload.delivery_fee_cents,
            delivery_comment=payload.delivery_comment,
            footer_text=footer_text,
            reference_document_id=payload.reference_document_id,
            customer_name=customer.name,
            customer_address=customer.address,
            delivery_address=abweichende_lieferanschrift(customer.address, customer.delivery_address),
            prices_net=preise_netto,
            payment_method=customer.payment_method,
            due_date=due_date,
        )
        session.add(document)
        session.flush()
        log_document_event(session, document.id, "erstellt", f"{document_type} {document_number}")
    else:
        log_document_event(session, document.id, "neu_erzeugt", "Excel/PDF vervollständigt")
        document.excel_path = str(paths.excel_path)
        document.pdf_path = str(paths.pdf_path)
        document.document_date = payload.document_date or payload.delivery_date
        document.delivery_date = payload.delivery_date
        document.delivery_slot = payload.delivery_slot
        document.delivery_fee_enabled = payload.delivery_fee_enabled
        document.delivery_fee_cents = payload.delivery_fee_cents
        document.delivery_comment = payload.delivery_comment
        document.footer_text = footer_text

    snapshot_lines = _document_snapshot_lines(document.id, payload, preise_netto)
    session.query(DocumentLine).filter(DocumentLine.document_id == document.id).delete()
    session.add_all(snapshot_lines)
    snapshot_total_cents = snapshot_lines[-1].total_cents

    if document_type == "Rechnung":
        amount_cents = snapshot_total_cents
        open_item = session.scalar(select(OpenItem).where(OpenItem.document_id == document.id).limit(1))
        if open_item is None:
            session.add(
                OpenItem(
                    document_id=document.id,
                    customer_name=customer.name,
                    document_number=document_number,
                    document_date=document.document_date,
                    due_date=due_date,
                    amount_cents=amount_cents,
                    payment_method=customer.payment_method or "unbekannt",
                    status="offen",
                )
            )
        else:
            open_item.customer_name = customer.name
            open_item.document_number = document_number
            open_item.document_date = document.document_date
            open_item.due_date = due_date
            open_item.amount_cents = amount_cents
            open_item.payment_method = customer.payment_method or "unbekannt"
    session.flush()
    return document


RECHNUNGSARTIGE_BELEGE = {"Rechnung", "Gutschrift"}


def beleg_rechnungsbezug(document: Document) -> Rechnungsbezug:
    """Rechnungsbezug, wie er beim Erstellen des Belegs gespeichert wurde."""
    return Rechnungsbezug.aus(
        empfaenger=document.invoice_recipient_name,
        empfaenger_zusatz=document.invoice_recipient_line2,
        kaeuferreferenz=document.buyer_reference,
        bestellnummer=document.customer_order_reference,
        kostenstelle=document.cost_center,
        lieferantennummer=document.supplier_number,
    )


def kunden_rechnungsbezug(customer: Customer, bestellnummer: str | None = None) -> Rechnungsbezug:
    return Rechnungsbezug.aus(
        empfaenger=customer.invoice_recipient_name,
        empfaenger_zusatz=customer.invoice_recipient_line2,
        kaeuferreferenz=customer.buyer_reference,
        bestellnummer=bestellnummer,
        kostenstelle=customer.cost_center,
        lieferantennummer=customer.supplier_number,
    )


def bestellnummer_hinweis(customer: Customer, order: Order | None) -> str | None:
    """Hinweis vor der Rechnung, wenn der Kunde seine Bestellnummer verlangt und sie fehlt."""
    bezug = kunden_rechnungsbezug(customer, order.customer_order_reference if order is not None else None)
    if not fehlende_bestellnummer(customer.order_reference_required, bezug):
        return None
    return f"Bestellnummer fehlt – „{customer.name}“ verlangt sie auf jeder Rechnung (Bestellung → Weitere Angaben)."


def _rechnungsbezug(
    session: Session,
    customer: Customer,
    payload: DocumentCreate,
    document_type: str,
    document: Document | None,
) -> Rechnungsbezug:
    """Nur Rechnung und Gutschrift tragen den Bezug; Lieferscheine bleiben wie bisher.

    Ein schon gespeicherter Beleg behaelt seinen Bezug, eine Gutschrift uebernimmt den
    der stornierten Rechnung - beides unabhaengig von spaeteren Stammdatenaenderungen.
    """
    if document_type not in RECHNUNGSARTIGE_BELEGE:
        return Rechnungsbezug()
    if document is not None and not beleg_rechnungsbezug(document).ist_leer:
        return beleg_rechnungsbezug(document)
    if document_type == "Gutschrift" and payload.reference_document_id is not None:
        invoice = session.get(Document, payload.reference_document_id)
        if invoice is not None:
            return beleg_rechnungsbezug(invoice)
    bestellnummer = payload.customer_order_reference
    if not (bestellnummer or "").strip() and payload.order_id is not None:
        order = session.get(Order, payload.order_id)
        bestellnummer = order.customer_order_reference if order is not None else None
    return kunden_rechnungsbezug(customer, bestellnummer)


def _kundennummern(
    session: Session,
    payload: DocumentCreate,
    document_type: str,
    document: Document | None,
    bezug: Rechnungsbezug,
) -> tuple[str | None, str | None]:
    """(Bestellnummer, Kommissionsnummer) des Kunden fuer den Belegkopf.

    Ein gespeicherter Beleg behaelt seine Nummern, eine Gutschrift uebernimmt die der
    Rechnung; sonst gilt die Angabe beim Erstellen, ersatzweise die der Bestellung.
    """
    if document is not None and (document.customer_order_reference or document.commission_number):
        return document.customer_order_reference, document.commission_number
    if document_type == "Gutschrift" and payload.reference_document_id is not None:
        invoice = session.get(Document, payload.reference_document_id)
        if invoice is not None:
            return invoice.customer_order_reference, invoice.commission_number
    order = session.get(Order, payload.order_id) if payload.order_id is not None else None
    bestellnummer = bezug.bestellnummer if document_type in RECHNUNGSARTIGE_BELEGE else (
        bereinigt(payload.customer_order_reference) or (order.customer_order_reference if order is not None else None)
    )
    kommission = bereinigt(payload.commission_number) or (order.commission_number if order is not None else None)
    return bestellnummer, kommission


def _store_rechnungsbezug(document: Document, bezug: Rechnungsbezug) -> None:
    document.invoice_recipient_name = bezug.empfaenger
    document.invoice_recipient_line2 = bezug.empfaenger_zusatz
    document.buyer_reference = bezug.kaeuferreferenz
    document.customer_order_reference = bezug.bestellnummer
    document.cost_center = bezug.kostenstelle
    document.supplier_number = bezug.lieferantennummer


def _credit_note_reference(session: Session, payload: DocumentCreate) -> tuple[str, str | None]:
    if payload.reference_document_id is None:
        raise ValueError("Eine Gutschrift braucht die stornierte Rechnung.")
    invoice = session.get(Document, payload.reference_document_id)
    if invoice is None or invoice.document_type != "Rechnung":
        raise ValueError("Die zu stornierende Rechnung wurde nicht gefunden.")
    return invoice.document_number, invoice.document_date or invoice.delivery_date


def is_invoice_cancelled(session: Session, invoice_id: int) -> bool:
    return (
        session.scalar(
            select(Document.id)
            .where(Document.document_type == "Gutschrift")
            .where(Document.reference_document_id == invoice_id)
            .limit(1)
        )
        is not None
    )


@mit_schreibsperre
def cancel_invoice(
    session: Session,
    invoice_id: int,
    credit_note_number: str,
    datev_upload_dir: Path | None = None,
    ausgabe: BelegAusgabe | None = None,
    assets: set[str] | None = None,
    document_date: str | None = None,
) -> Document:
    """Rechnung stornieren: Gutschrift mit denselben Positionen, Posten "storniert".

    ``document_date``: Datum der Gutschrift, leer = heute.

    Leitlinie wie Dolibarr: Eine erstellte Rechnung wird nicht geaendert, sondern
    per Gutschrift aufgehoben. Danach ist die Bestellung wieder abrechenbar - mit
    einer neuen Rechnungsnummer. ``assets=set()`` speichert nur die Gutschrift
    (die Belegausgabe erzeugt die Dateien danach).
    """
    invoice = session.get(Document, invoice_id)
    if invoice is None or invoice.document_type != "Rechnung":
        raise ValueError("Die Rechnung wurde nicht gefunden.")
    if is_invoice_cancelled(session, invoice.id):
        raise ValueError(f"Rechnung {invoice.document_number} ist bereits storniert.")
    open_item = session.scalar(select(OpenItem).where(OpenItem.document_id == invoice.id).limit(1))
    if open_item is not None:
        paid = session.scalar(
            select(func.coalesce(func.sum(Payment.amount_cents), 0)).where(Payment.open_item_id == open_item.id)
        )
        if paid:
            raise ValueError(
                "Auf diese Rechnung sind schon Zahlungen erfasst. Bitte zuerst die Zahlungen löschen."
            )
    snapshot = sorted(invoice.lines, key=lambda line: line.sort_order)
    if not snapshot:
        raise ValueError("Zu dieser Altrechnung fehlen die gespeicherten Positionen. Bitte manuell stornieren.")
    fee_line = next((line for line in snapshot if line.line_type == "delivery_fee"), None)
    invoice_is_net = bool(invoice.prices_net)
    payload = DocumentCreate(
        customer_id=invoice.customer_id,
        order_id=invoice.order_id,
        document_type="Gutschrift",
        document_number=credit_note_number,
        # Gutschrift ist heute ausgestellt (oder am uebergebenen Tag); das Lieferdatum bleibt das der Rechnung.
        document_date=document_date or date.today().isoformat(),
        delivery_date=invoice.delivery_date,
        delivery_slot=invoice.delivery_slot,
        line_items=[
            DocumentLineItem(
                name=line.name,
                quantity=line.quantity,
                unit_price_cents=line.unit_price_cents,
                deposit_cents=line.deposit_cents,
                vat_rate_percent=line.vat_rate_percent,
                product_id=line.product_id,
                note=line.note,
                is_heading=line.line_type == "heading",
                is_surcharge=line.line_type == "surcharge",
            )
            for line in snapshot
            if line.line_type in {"position", "heading", "surcharge"}
        ],
        deposit_returns=[
            DepositReturnCreate(name=line.name, quantity=line.quantity, deposit_cents=line.deposit_cents)
            for line in snapshot
            if line.line_type == "deposit_return"
        ],
        delivery_fee_enabled=fee_line is not None,
        delivery_fee_cents=fee_line.unit_price_cents if fee_line is not None else 390,
        footer_text=(
            f"Gutschrift zur Rechnung {invoice.document_number} vom "
            f"{_german_date(invoice.document_date or invoice.delivery_date)}. Der Betrag wird erstattet bzw. verrechnet."
        ),
        reference_document_id=invoice.id,
    )
    # Gutschrift und Storno-Status laufen atomar in einer Transaktion; bei Netto-Rechnungen
    # sind die Snapshot-Zeilen bereits netto und duerfen nicht erneut geteilt werden.
    credit_note = _create_document_core(
        session,
        payload,
        datev_upload_dir=datev_upload_dir,
        ausgabe=ausgabe,
        assets=assets,
        preise_netto_vorgabe=invoice_is_net,
        preise_bereits_netto=invoice_is_net,
        auto_commit=False,
    )

    if open_item is not None:
        open_item.status = "storniert"
    log_document_event(session, invoice.id, "storniert", f"durch Gutschrift {credit_note.document_number}")
    if invoice.order_id is not None:
        order = session.get(Order, invoice.order_id)
        has_delivery_note = session.scalar(
            select(Document.id)
            .where(Document.order_id == order.id)
            .where(Document.document_type == "Lieferschein")
            .limit(1)
        )
        order.status = "lieferauftrag_erstellt" if has_delivery_note is not None else "geplant"
    session.commit()
    session.refresh(credit_note)
    return credit_note


def _german_date(iso_date: str | None) -> str:
    try:
        return date.fromisoformat(iso_date or "").strftime("%d.%m.%Y")
    except ValueError:
        return iso_date or "-"


def _duplicate_number_message(document_type: str) -> str:
    if document_type == "Rechnung":
        return "Rechnungsnummer ist bereits vorhanden."
    return f"{document_type}-Nummer ist bereits vorhanden."


def latest_invoice_number(session: Session) -> str | None:
    return session.scalar(
        select(Document.document_number)
        .where(Document.document_type == "Rechnung")
        .order_by(Document.id.desc())
        .limit(1)
    )


def _existing_document(session: Session, document_type: str, document_number: str) -> Document | None:
    return session.scalar(
        select(Document)
        .where(Document.document_type == document_type)
        .where(Document.document_number == document_number)
        .where(Document.number_released == False)  # noqa: E712
        .limit(1)
    )


def _copy_invoice_pdf_to_datev(pdf_path: Path, datev_upload_dir: Path, document_date: str) -> Path:
    month_folder = datev_upload_dir / document_date[:7]
    target_path = month_folder / pdf_path.name
    ensure_parent_folder(target_path)
    copy2(pdf_path, target_path)
    return target_path


def _try_copy_to_datev(pdf_path: Path, datev_upload_dir: Path, document_date: str) -> str | None:
    """DATEV-Kopie anlegen; ist der Ordner nicht erreichbar (NAS aus), bleibt die Rechnung trotzdem gueltig.

    Die fehlende Kopie zeigt der Monatsabschluss an; "Fehlende Rechnungen kopieren"
    unter Einstellungen holt sie nach.
    """
    try:
        return str(_copy_invoice_pdf_to_datev(pdf_path, datev_upload_dir, document_date))
    except OSError as error:
        _logger.warning("DATEV-Kopie nicht moeglich (%s): %s", datev_upload_dir, error)
        return None


def _latest_customer_excel(customer_folder: Path, exclude_path: Path | None = None) -> Path | None:
    if not customer_folder.is_dir():
        return None
    excluded = exclude_path.resolve() if exclude_path is not None else None
    candidates = []
    for path in customer_folder.iterdir():
        if not path.is_file() or path.suffix.lower() != ".xlsx":
            continue
        if path.name.startswith("~$"):
            continue
        if excluded is not None and path.resolve() == excluded:
            continue
        candidates.append(path)
    if not candidates:
        return None
    return max(candidates, key=lambda path: (path.stat().st_mtime, path.name.lower()))


def _netto_payload(payload: DocumentCreate) -> DocumentCreate:
    """Brutto-Artikelpreise und Pauschale -> Nettopreise je Steuersatz; Pfand bleibt
    beim Nennbetrag (im Zwischenhandel ist Pfand netto, zuzueglich USt.)."""
    return payload.model_copy(
        update={
            "line_items": [
                item.model_copy(update={"unit_price_cents": nettopreis(item.unit_price_cents, item.vat_rate_percent / 100)})
                for item in payload.line_items
            ],
            "delivery_fee_cents": nettopreis(payload.delivery_fee_cents, DEFAULT_VAT_RATE_PERCENT / 100),
        }
    )


def _document_calculation(payload: DocumentCreate, preise_netto: bool = False) -> BelegSummen:
    return berechne_beleg(
        positionen=[
            Position(
                item.name,
                item.quantity,
                item.unit_price_cents,
                item.deposit_cents,
                item.vat_rate_percent / 100,
                ist_zuschlag=item.is_surcharge,
            )
            for item in payload.line_items
        ],
        ruecknahmen=[
            PfandRueckgabe(item.name, item.quantity, item.deposit_cents)
            for item in payload.deposit_returns
        ],
        parameter=BelegParameter(
            lieferpauschale_aktiv=payload.delivery_fee_enabled,
            lieferpauschale_cents=payload.delivery_fee_cents,
            preise_netto=preise_netto,
        ),
    )


def _document_snapshot_lines(document_id: int, payload: DocumentCreate, preise_netto: bool = False) -> list[DocumentLine]:
    result = _document_calculation(payload, preise_netto)
    lines: list[DocumentLine] = []
    sort_order = 0
    for item, total_cents in zip(payload.line_items, result.positionssummen_cents, strict=True):
        lines.append(
            DocumentLine(
                document_id=document_id,
                line_type="heading" if item.is_heading else ("surcharge" if item.is_surcharge else "position"),
                name=item.name,
                quantity=item.quantity,
                unit_price_cents=item.unit_price_cents,
                deposit_cents=item.deposit_cents,
                total_cents=total_cents,
                sort_order=sort_order,
                vat_rate_percent=item.vat_rate_percent,
                product_id=item.product_id,
                note=(item.note or "").strip() or None,
            )
        )
        sort_order += 1
    for item, total_cents in zip(payload.deposit_returns, result.ruecknahme_summen_cents, strict=True):
        lines.append(
            DocumentLine(
                document_id=document_id,
                line_type="deposit_return",
                name=item.name,
                quantity=item.quantity,
                unit_price_cents=0,
                deposit_cents=item.deposit_cents,
                total_cents=total_cents,
                sort_order=sort_order,
                # Pfand wird steuerlich wie die zugehoerige Ware behandelt; ohne
                # Artikelbezug ist der Standardsatz die praktikable Annahme.
                vat_rate_percent=DEFAULT_VAT_RATE_PERCENT,
            )
        )
        sort_order += 1
    if result.lieferpauschale_cents:
        lines.append(
            DocumentLine(
                document_id=document_id,
                line_type="delivery_fee",
                name="Lieferpauschale",
                quantity=1,
                unit_price_cents=result.lieferpauschale_cents,
                deposit_cents=0,
                total_cents=result.lieferpauschale_cents,
                sort_order=sort_order,
                vat_rate_percent=DEFAULT_VAT_RATE_PERCENT,
            )
        )
        sort_order += 1
    lines.append(
        DocumentLine(
            document_id=document_id,
            line_type="summary",
            name="Brutto",
            quantity=1,
            unit_price_cents=result.brutto_cents,
            deposit_cents=0,
            total_cents=result.brutto_cents,
            sort_order=sort_order,
            vat_rate_percent=DEFAULT_VAT_RATE_PERCENT,
        )
    )
    return lines


def _document_footer_text(
    document_type: str, customer: Customer, payload: DocumentCreate, payment_term_days: int
) -> str | None:
    return fusstext(
        belegart=document_type,
        zahlart=customer.payment_method,
        belegdatum=payload.document_date or payload.delivery_date or "ohne-datum",
        vorgabe=payload.footer_text,
        zahlungsziel_tage=payment_term_days,
    )


def _invoice_due_date(document_type: str, customer: Customer, document_date: str, payment_term_days: int) -> str | None:
    return faelligkeitsdatum(
        belegart=document_type,
        zahlart=customer.payment_method,
        belegdatum=document_date,
        zahlungsziel_tage=payment_term_days,
    )


def _has_snapshot(session: Session, document_id: int) -> bool:
    return session.scalar(select(DocumentLine.id).where(DocumentLine.document_id == document_id).limit(1)) is not None


def _snapshot_matches_payload(session: Session, document_id: int, expected_lines: list[DocumentLine]) -> bool:
    existing_lines = list(
        session.scalars(
            select(DocumentLine)
            .where(DocumentLine.document_id == document_id)
            .order_by(DocumentLine.sort_order)
        )
    )
    return [_snapshot_signature(line) for line in existing_lines] == [
        _snapshot_signature(line) for line in expected_lines
    ]


def _snapshot_signature(line: DocumentLine) -> tuple[str, str, int, int, int, int, float]:
    return (
        line.line_type,
        line.name,
        line.quantity,
        line.unit_price_cents,
        line.deposit_cents,
        line.total_cents,
        line.vat_rate_percent,
    )
