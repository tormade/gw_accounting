from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from openpyxl import load_workbook

from .file_service import locked_file_message
from ..kern.regeln.leergut import pfandstufen_fuer_beleg
from ..kern.regeln.rechnungsbezug import Rechnungsbezug, belegkopf_angaben
from ..kern.regeln.lieferanschrift import abweichende_lieferanschrift, anschrift_auf_beleg, kopfhinweis
from ..kern.regeln.zahlung import faelligkeitsdatum
from ..models import DEFAULT_VAT_RATE_PERCENT, Document, DocumentLine
from . import e_invoice_service
from .company_profile_service import get_company_profile
from .document_service import RECHNUNGSARTIGE_BELEGE, _latest_customer_excel, beleg_rechnungsbezug
from .excel_service import (
    FIRST_RETURN_ROW,
    MAX_RETURN_ROW,
    build_delivery_note_workbook,
    build_invoice_workbook,
)
from .pdf_service import build_document_pdf
from .deposit_service import lieferschein_pfandstufen
from .document_event_service import log_document_event
from .girocode_service import girocode_konto
from .settings_service import is_e_invoice_enabled


def list_documents_by_type(session: Session, document_type: str) -> list[Document]:
    return list(
        session.scalars(
            select(Document)
            .options(selectinload(Document.customer), selectinload(Document.order))
            .where(Document.document_type == document_type)
            .where(Document.number_released == False)  # noqa: E712
            .order_by(Document.delivery_date.desc(), Document.id.desc())
        )
    )


def document_totals(session: Session, document_ids: list[int]) -> dict[int, int]:
    """Brutto je Beleg aus der gespeicherten Summenzeile des Snapshots."""
    if not document_ids:
        return {}
    rows = session.execute(
        select(DocumentLine.document_id, DocumentLine.total_cents)
        .where(DocumentLine.document_id.in_(document_ids))
        .where(DocumentLine.line_type == "summary")
    )
    return {document_id: total for document_id, total in rows}


def regenerate_document_asset(session: Session, document_id: int, asset: str, event: str = "neu_erzeugt") -> Document:
    """Erzeugt Excel oder PDF eines Belegs neu; eine gesperrte Datei ergibt eine klare Meldung."""
    try:
        return _regenerate_document_asset(session, document_id, asset, event=event)
    except PermissionError as error:
        session.rollback()
        raise ValueError(locked_file_message(error.filename)) from error


def _snapshot_customer(document: Document) -> tuple[str, str | None, str | None]:
    """Kundenname, Anschrift und Zahlart vom Tag der Erstellung (Altbelege: Kundenstamm)."""
    if document.customer_name:
        return document.customer_name, document.customer_address, document.payment_method
    customer = document.customer
    return customer.name, customer.address, customer.payment_method


def _snapshot_delivery_address(document: Document) -> str | None:
    """Lieferanschrift vom Tag der Erstellung (Altbelege ohne Snapshot: Kundenstamm)."""
    if document.customer_name:
        return document.delivery_address
    return abweichende_lieferanschrift(document.customer.address, document.customer.delivery_address)


def _regenerate_document_asset(session: Session, document_id: int, asset: str, event: str = "neu_erzeugt") -> Document:
    """Erzeugt Excel oder PDF eines Belegs neu.

    Quelle sind die beim Erzeugen gespeicherten Beleg-Snapshotzeilen. Damit ist ein
    Beleg unabhaengig von der editierbaren Excel-Datei reproduzierbar: Wird die
    Excel im Kundenordner geaendert oder geloescht, bleibt der urspruengliche
    Belegstand erhalten. Nur Altbelege ohne Snapshot werden weiterhin aus der
    Excel-Datei rekonstruiert.
    """
    if asset not in {"excel", "pdf"}:
        raise ValueError("Es kann nur Excel oder PDF neu erzeugt werden.")

    document = session.get(Document, document_id)
    if document is None or document.number_released:
        raise ValueError("Der Beleg wurde nicht gefunden.")

    content = _content_from_snapshot(document)
    if content is None:
        content = _content_from_workbook(document)
    line_items, deposit_returns = content
    customer_name, customer_address, payment_method = _snapshot_customer(document)
    delivery_address = _snapshot_delivery_address(document)
    document_date = document.document_date or document.delivery_date
    due_date = document.due_date or faelligkeitsdatum(
        belegart=document.document_type, zahlart=payment_method, belegdatum=document_date or "ohne-datum"
    )

    bezug = None
    if document.document_type == "Gutschrift" and document.reference_document_id is not None:
        invoice = session.get(Document, document.reference_document_id)
        if invoice is not None:
            bezug = (invoice.document_number, invoice.document_date or invoice.delivery_date)

    if asset == "pdf":
        rechnungsartig = document.document_type in RECHNUNGSARTIGE_BELEGE
        rechnungsbezug = beleg_rechnungsbezug(document) if rechnungsartig else None
        kopfangaben = belegkopf_angaben(
            document.document_type,
            rechnungsbezug or Rechnungsbezug(),
            document.customer_order_reference,
            document.commission_number,
        )
        e_rechnung_folgt = rechnungsartig and is_e_invoice_enabled(session)
        build_document_pdf(
            Path(document.pdf_path),
            document.document_type,
            customer_name,
            document.document_number,
            line_items,
            deposit_returns=deposit_returns,
            document_date=document_date,
            delivery_date=document.delivery_date,
            customer_address=anschrift_auf_beleg(document.document_type, customer_address, delivery_address),
            delivery_fee_enabled=bool(document.delivery_fee_enabled),
            delivery_fee_cents=document.delivery_fee_cents,
            note_text=kopfhinweis(document.document_type, customer_address, delivery_address, document.delivery_comment),
            footer_text=document.footer_text,
            embed_fonts=e_rechnung_folgt,
            girocode_konto=girocode_konto(session, document.document_type, payment_method),
            deposit_stages=(
                pfandstufen_fuer_beleg(lieferschein_pfandstufen(session), [item["deposit_cents"] for item in line_items])
                if document.document_type in {"Lieferschein", "Rechnung"}
                else ()
            ),
            rechnungsbezug=rechnungsbezug,
            kopfangaben=kopfangaben,
            preise_netto=bool(document.prices_net),
        )
        if e_rechnung_folgt:
            e_invoice_service.build_and_embed_invoice(
                Path(document.pdf_path),
                belegnummer=document.document_number,
                belegdatum=document_date or "ohne-datum",
                faelligkeitsdatum=due_date,
                kundenname=customer_name,
                kundenadresse=customer_address,
                positionen=line_items,
                pfand_rueckgaben=deposit_returns,
                lieferpauschale_aktiv=bool(document.delivery_fee_enabled),
                lieferpauschale_cents=document.delivery_fee_cents,
                company_profile=get_company_profile(session),
                type_code=(
                    e_invoice_service.CREDIT_NOTE_TYPE_CODE
                    if document.document_type == "Gutschrift"
                    else e_invoice_service.INVOICE_TYPE_CODE
                ),
                bezug=bezug,
                zahlart=payment_method,
                lieferdatum=document.delivery_date,
                rechnungsbezug=rechnungsbezug,
                preise_netto=bool(document.prices_net),
            )
        log_document_event(session, document.id, event, "PDF")
        session.commit()
        return document

    excel_path = Path(document.excel_path)
    source_workbook_path = _latest_customer_excel(
        Path(document.customer.folder_path),
        exclude_path=excel_path,
    )
    if document.document_type in {"Rechnung", "Gutschrift"}:
        build_invoice_workbook(
            excel_path,
            customer_name,
            document.document_number,
            line_items,
            document_date=document_date,
            deposit_returns=deposit_returns,
            delivery_fee_enabled=bool(document.delivery_fee_enabled),
            delivery_fee_cents=document.delivery_fee_cents,
            invoice_footer_text=document.footer_text,
            source_workbook_path=source_workbook_path,
            document_title=document.document_type,
            preise_netto=bool(document.prices_net),
        )
    else:
        build_delivery_note_workbook(
            excel_path,
            customer_name,
            document.document_number,
            line_items,
            document_date=document.delivery_date,
            deposit_returns=deposit_returns,
            delivery_fee_enabled=bool(document.delivery_fee_enabled),
            delivery_fee_cents=document.delivery_fee_cents,
            delivery_comment=document.delivery_comment,
            footer_text=document.footer_text,
            source_workbook_path=source_workbook_path,
            deposit_stages=lieferschein_pfandstufen(session),
            preise_netto=bool(document.prices_net),
        )
    log_document_event(session, document.id, event, "Excel")
    session.commit()
    return document


def _content_from_snapshot(document: Document) -> tuple[list[dict], list[dict]] | None:
    """Belegpositionen und Pfand-Rueckgaben aus den gespeicherten Snapshotzeilen.

    Die Lieferpauschale wird bewusst nicht als Position zurueckgegeben: Sie wird
    ueber ``delivery_fee_enabled`` erneut berechnet und wuerde sonst doppelt zaehlen.
    """
    if not document.lines:
        return None
    line_items = [
        {
            "name": line.name,
            "quantity": line.quantity,
            "unit_price_cents": line.unit_price_cents,
            "deposit_cents": line.deposit_cents,
            "vat_rate_percent": line.vat_rate_percent,
            "note": line.note,
            "is_heading": line.line_type == "heading",
        }
        for line in document.lines
        if line.line_type in {"position", "heading"}
    ]
    deposit_returns = [
        {
            "name": line.name,
            "quantity": line.quantity,
            "deposit_cents": line.deposit_cents,
        }
        for line in document.lines
        if line.line_type == "deposit_return"
    ]
    if not line_items:
        return None
    return line_items, deposit_returns


def _content_from_workbook(document: Document) -> tuple[list[dict], list[dict]]:
    """Rueckfallweg fuer Altbelege, die noch ohne Snapshot erzeugt wurden."""
    excel_path = Path(document.excel_path)
    if not excel_path.exists():
        raise ValueError(
            "Für diesen Beleg sind keine gespeicherten Belegdaten vorhanden und die "
            "Excel-Datei fehlt. Der Beleg kann deshalb nicht neu erzeugt werden."
        )
    workbook = load_workbook(excel_path, data_only=True)
    sheet = workbook.active
    return _line_items_from_workbook(sheet), _deposit_returns_from_workbook(sheet)


def _line_items_from_workbook(sheet) -> list[dict]:
    items = []
    for row in range(13, 31):
        name = sheet.cell(row=row, column=2).value
        quantity = sheet.cell(row=row, column=1).value
        if not name or not quantity:
            continue
        items.append(
            {
                "name": str(name),
                "quantity": int(quantity),
                "deposit_cents": _euro_to_cents(sheet.cell(row=row, column=3).value),
                "unit_price_cents": _euro_to_cents(sheet.cell(row=row, column=4).value),
                # Altbelege ohne Snapshot kennen keinen gespeicherten Satz mehr.
                "vat_rate_percent": DEFAULT_VAT_RATE_PERCENT,
            }
        )
    return items


def _deposit_returns_from_workbook(sheet) -> list[dict]:
    returns = []
    for row in range(FIRST_RETURN_ROW, MAX_RETURN_ROW + 1):
        name = sheet.cell(row=row, column=2).value
        quantity = sheet.cell(row=row, column=1).value
        deposit_value = sheet.cell(row=row, column=3).value
        if not name or not quantity or not deposit_value:
            continue
        returns.append(
            {
                "name": str(name),
                "quantity": int(quantity),
                "deposit_cents": abs(_euro_to_cents(deposit_value)),
            }
        )
    return returns


def _euro_to_cents(value) -> int:
    if value is None:
        return 0
    return int(round(float(value) * 100))
