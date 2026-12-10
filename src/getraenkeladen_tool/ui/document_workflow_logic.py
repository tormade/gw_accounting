"""Ausgelagerte Logik und Datenstrukturen fuer das Beleg-Workflow-Fenster.

Haelt Hintergrund-Ausfuehrung, Vorschau-Rechnung, Zusammenfassungstexte und
Formatierung getrennt vom Qt-Widget-Aufbau in ``document_workflow_panel.py``.
"""

from dataclasses import dataclass
from pathlib import Path

from ..kern.regeln.beleg import BelegParameter, BelegSummen, PfandRueckgabe, Position, berechne_beleg, nettopreis
from ..schemas import DepositReturnCreate, DocumentLineItem
from ..services.automation_service import verify_document_assets
from ..services.belegausgabe_service import beleg_ausgeben
from .components.format import euro

DOCUMENT_WORKFLOW_ACTIONS = {
    "suggestDocumentNumberButton": "Nummer vorschlagen",
    "removeDocumentLineButton": "Markierten Artikel entfernen",
}
DOCUMENT_WORKFLOW_BUTTON_ROLES = {
    "suggestDocumentNumberButton": "quiet",
    "removeDocumentLineButton": "danger",
}
DOCUMENT_LINE_COLUMNS = ("Artikel", "Menge", "Preis je Stück €", "Pfand je Stück €", "Summe €", "Vermerk")
NICHT_LIEFERBAR = "nicht lieferbar"
# Rueckfall ohne Datenbank; der aktuelle Betrag kommt aus den Einstellungen (5,90 EUR).
DEFAULT_DELIVERY_FEE_CENTS = 590


def format_euro_amount(cents: int) -> str:
    return f"{cents / 100:.2f}".replace(".", ",")


@dataclass(frozen=True, slots=True)
class DocumentCreationRequest:
    order_id: int
    document_number: str
    line_items: tuple[DocumentLineItem, ...]
    deposit_returns: tuple[DepositReturnCreate, ...]
    delivery_fee_enabled: bool
    note: str | None
    assets: frozenset[str]
    delivery_fee_cents: int = DEFAULT_DELIVERY_FEE_CENTS
    datev_upload_dir: Path | None = None
    document_date: str | None = None
    # Nur Lieferschein: Lieferhinweise aus dem Kundenstamm, ggf. geaendert zurueckschreiben.
    save_notes_to_customer: bool = False
    # Optional im Belegdialog umgestellt (wird am Kunden gemerkt).
    prices_net: bool | None = None
    # Barzahler-Vorabdruck (Beispiel Pauli): Endsummen unten leer lassen fuer den Fahrer.
    blank_totals_for_driver: bool = False


@dataclass(frozen=True, slots=True)
class DocumentCreationResult:
    document_id: int
    document_number: str
    excel_path: str
    pdf_path: str
    excel_exists: bool
    pdf_exists: bool
    output_warnings: tuple[str, ...] = ()


def create_document_in_background(
    session_factory, document_creator, request: DocumentCreationRequest
) -> DocumentCreationResult:
    """Beleg speichern, danach die gewuenschten Dateien erzeugen (Belegausgabe).

    Der Beleg ist der Datensatz: Er bleibt gespeichert, auch wenn eine Datei nicht
    erzeugt werden kann (z. B. in Excel geoeffnet) - dann gibt es einen Hinweis und
    die Datei laesst sich spaeter auf der Karte erzeugen.
    """
    session = session_factory()
    try:
        document = document_creator(session, request)
        produced: set[str] = set()
        warnings: list[str] = []
        for asset in sorted(request.assets, key=lambda name: name != "pdf"):
            try:
                if request.blank_totals_for_driver and asset == "pdf":
                    beleg_ausgeben(
                        session,
                        document.id,
                        asset,
                        datev_upload_dir=request.datev_upload_dir,
                        summen_leer_fuer_fahrer=True,
                    )
                else:
                    beleg_ausgeben(session, document.id, asset, datev_upload_dir=request.datev_upload_dir)
                produced.add(asset)
            except Exception as error:  # noqa: BLE001 - der Beleg selbst ist gespeichert
                session.rollback()
                warnings.append(f"{'PDF' if asset == 'pdf' else 'Excel'} konnte nicht erzeugt werden: {error}")
        verification = verify_document_assets(session, document.id, expected_assets=produced)
        if not verification.ok:
            failed_checks = "; ".join(check.message for check in verification.checks if not check.ok)
            raise RuntimeError(f"Belegprüfung fehlgeschlagen: {failed_checks or 'Erwartete Datei fehlt.'}")
        return DocumentCreationResult(
            document_id=document.id,
            document_number=document.document_number,
            excel_path=document.excel_path,
            pdf_path=document.pdf_path,
            excel_exists=Path(document.excel_path).is_file(),
            pdf_exists=Path(document.pdf_path).is_file(),
            output_warnings=tuple(warnings),
        )
    finally:
        session.close()


def output_hint_text(assets: set[str] | frozenset[str]) -> str:
    labels = {"pdf": "PDF", "excel": "Excel"}
    produced = " und ".join(labels[asset] for asset in sorted(assets, key=lambda name: name != "pdf"))
    if produced:
        return f"Der Beleg wird gespeichert, {produced} wird im Kundenordner abgelegt."
    return "Der Beleg wird gespeichert. PDF oder Excel jederzeit über die Belegkarte."


def customer_note_changes(customer, request: DocumentCreationRequest) -> list[str]:
    """Welche Kunden-Einstellungen das Erstellen im Kundenstamm aendert (fuer die Rueckfrage)."""
    changes = []
    if request.save_notes_to_customer:
        old = getattr(customer, "delivery_notes", None)
        if ((old or "").strip() or None) != ((request.note or "").strip() or None):
            changes.append("Lieferhinweise")
    if request.prices_net is not None and bool(getattr(customer, "prices_net", False)) != bool(request.prices_net):
        changes.append("Preise netto (Gewerbekunde)")
    return changes


def preview_unit_price(brutto_cents: int, mwst_satz: float, preise_netto: bool) -> int:
    return nettopreis(brutto_cents, mwst_satz) if preise_netto else brutto_cents


def preview_parameters(fee_enabled: bool, fee_cents: int, preise_netto: bool) -> BelegParameter:
    return BelegParameter(
        lieferpauschale_aktiv=fee_enabled,
        lieferpauschale_cents=preview_unit_price(fee_cents, 0.19, preise_netto),
        preise_netto=preise_netto,
    )


def build_creation_summary(
    document_singular: str,
    request: DocumentCreationRequest,
    customer_name: str,
    *,
    preise_netto: bool = False,
) -> str:
    totals = berechne_beleg(
        positionen=[
            Position(
                item.name,
                item.quantity,
                preview_unit_price(item.unit_price_cents, item.vat_rate_percent / 100, preise_netto),
                item.deposit_cents,
                item.vat_rate_percent / 100,
                ist_zuschlag=item.is_surcharge,
            )
            for item in request.line_items
        ],
        ruecknahmen=[
            PfandRueckgabe(item.name, item.quantity, item.deposit_cents) for item in request.deposit_returns
        ],
        parameter=preview_parameters(request.delivery_fee_enabled, request.delivery_fee_cents, preise_netto),
    )
    delivered = sum(1 for item in request.line_items if item.quantity > 0 and not item.is_heading and not item.is_surcharge)
    fee = (
        f"Lieferpauschale {euro(request.delivery_fee_cents)}"
        if request.delivery_fee_enabled
        else "ohne Lieferpauschale"
    )
    lines = [
        f"{document_singular} {request.document_number} für {customer_name}",
        f"{delivered} Positionen mit Menge, {len(request.deposit_returns)} Zeilen Leergut zurück, {fee}",
        f"Gesamt: {euro(totals.brutto_cents)}"
        + (" (Netto-Preise, MwSt. obendrauf)" if preise_netto else ""),
    ]
    return "\n".join(lines)


def format_total_breakdown(result: BelegSummen) -> str:
    """Aufschluesselung unter der Gesamtsumme aus derselben Kernberechnung wie Beleg und PDF."""
    parts = [f"Artikel inkl. Pfand {euro(result.lieferwert_cents)}"]
    if result.pfand_rueckgabe_cents:
        parts.append(f"Leergut zurück {euro(-result.pfand_rueckgabe_cents)}")
    if result.lieferpauschale_cents:
        parts.append(f"Lieferpauschale {euro(result.lieferpauschale_cents)}")
    return parts[0] + "".join(("   −   " if part.startswith("Leergut") else "   +   ") + part for part in parts[1:])


def created_asset_label(assets: set[str] | frozenset[str]) -> str:
    if not assets:
        return "ohne Dateien"
    if assets == {"excel", "pdf"}:
        return "Excel + PDF"
    return "Excel" if assets == {"excel"} else "PDF"


def created_asset_result(asset_label: str, excel_path: Path | None, pdf_path: Path | None) -> str:
    if asset_label == "ohne Dateien":
        return "Gespeichert. PDF oder Excel jederzeit über die Belegkarte."
    if asset_label == "Excel + PDF":
        return f"Excel + PDF erstellt:\nExcel: {excel_path}\nPDF: {pdf_path}"
    if asset_label == "Excel":
        return f"Excel erstellt:\nExcel: {excel_path}"
    return f"PDF erstellt:\nPDF: {pdf_path}"
