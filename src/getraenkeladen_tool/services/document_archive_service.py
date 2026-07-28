from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from openpyxl import load_workbook

from ..models import Document
from .document_service import _latest_customer_excel
from .excel_service import (
    FIRST_RETURN_ROW,
    MAX_RETURN_ROW,
    build_delivery_note_workbook,
    build_invoice_workbook,
)
from .pdf_service import build_document_pdf


def list_documents_by_type(session: Session, document_type: str) -> list[Document]:
    return list(
        session.scalars(
            select(Document)
            .options(selectinload(Document.customer))
            .where(Document.document_type == document_type)
            .where(Document.number_released == False)  # noqa: E712
            .order_by(Document.delivery_date.desc(), Document.id.desc())
        )
    )


def regenerate_document_asset(session: Session, document_id: int, asset: str) -> Document:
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

    if asset == "pdf":
        build_document_pdf(
            Path(document.pdf_path),
            document.document_type,
            document.customer.name,
            document.document_number,
            line_items,
            deposit_returns=deposit_returns,
            document_date=document.delivery_date,
            customer_address=document.customer.address,
            delivery_fee_enabled=bool(document.delivery_fee_enabled),
            note_text=document.delivery_comment,
            footer_text=document.footer_text,
        )
        return document

    excel_path = Path(document.excel_path)
    source_workbook_path = _latest_customer_excel(
        Path(document.customer.folder_path),
        exclude_path=excel_path,
    )
    if document.document_type == "Rechnung":
        build_invoice_workbook(
            excel_path,
            document.customer.name,
            document.document_number,
            line_items,
            document_date=document.delivery_date,
            deposit_returns=deposit_returns,
            delivery_fee_enabled=bool(document.delivery_fee_enabled),
            invoice_footer_text=document.footer_text,
            source_workbook_path=source_workbook_path,
        )
    else:
        build_delivery_note_workbook(
            excel_path,
            document.customer.name,
            document.document_number,
            line_items,
            document_date=document.delivery_date,
            deposit_returns=deposit_returns,
            delivery_fee_enabled=bool(document.delivery_fee_enabled),
            delivery_comment=document.delivery_comment,
            footer_text=document.footer_text,
            source_workbook_path=source_workbook_path,
        )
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
        }
        for line in document.lines
        if line.line_type == "position"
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
