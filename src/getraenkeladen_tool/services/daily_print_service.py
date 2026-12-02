"""Tagesdruck: Ladeliste + alle Lieferscheine eines Tages in einem PDF (Plan R3.2).

Odoo fasst die Lieferungen einer Tour zusammen und summiert je Artikel
(stock_picking_batch), Dolibarr fuegt markierte Belege zu einem PDF zusammen
(builddoc). Fehlende Lieferschein-PDFs entstehen dabei ueber die Belegausgabe.

Der Tagesdruck ist nur zum Ausdrucken: Liegt Briefbogenpapier im Drucker, kommen die
Lieferscheine ohne Briefbogen-Hintergrund hinein und die Ladeliste rueckt rechts neben
die rote Seitenleiste. Die abgelegten Lieferschein-PDFs behalten den Briefbogen.
"""

from collections import defaultdict
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from pypdf import PdfWriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..kern.regeln.lieferanschrift import abweichende_lieferanschrift
from ..models import Document, DocumentLine
from .belegausgabe_service import beleg_ausgeben
from .e_invoice_service import split_address
from .file_service import ensure_parent_folder
from .pdf_service import GRID_LEFT, ohne_briefbogen
from .settings_service import is_letterhead_paper

# Tour-Reihenfolge: vormittags zuerst, dann ganztags/ohne Angabe, dann nachmittags.
_SLOT_ORDER = {"vormittag": 0, "ganztags": 1, "": 1, "nachmittag": 2}


def delivery_notes_for_day(session: Session, target_date: str) -> list[Document]:
    documents = session.scalars(
        select(Document)
        .where(Document.document_type == "Lieferschein")
        .where(Document.delivery_date == target_date)
        .where(Document.number_released == False)  # noqa: E712
    )
    return sorted(
        documents,
        key=lambda document: (
            _SLOT_ORDER.get((document.delivery_slot or "").lower(), 1),
            # Innerhalb des Zeitfensters nach PLZ und Ort - die Reihenfolge wird so
            # fast von selbst zur Tour (Vorschlag Automationen 2.4).
            _postcode_and_city(document),
            (document.customer_name or document.customer.name).lower(),
            document.document_number,
        ),
    )


def _stop_address(document: Document) -> str:
    """Wohin der Fahrer faehrt: die Lieferanschrift des Lieferscheins, sonst die Kundenanschrift."""
    if document.customer_name:
        return document.delivery_address or document.customer_address or ""
    customer = document.customer
    return abweichende_lieferanschrift(customer.address, customer.delivery_address) or customer.address or ""


def _postcode_and_city(document: Document) -> tuple[str, str]:
    address = _stop_address(document)
    _street, postcode, city = split_address(address)
    return (postcode or "99999", (city or "").lower())


def loading_list(session: Session, target_date: str) -> list[tuple[str, int]]:
    """Was auf den Wagen muss: Summe je Artikel ueber alle Lieferscheine des Tages."""
    totals: dict[str, int] = defaultdict(int)
    for document in delivery_notes_for_day(session, target_date):
        for line in session.scalars(
            select(DocumentLine)
            .where(DocumentLine.document_id == document.id)
            .where(DocumentLine.line_type == "position")
        ):
            if line.quantity > 0:
                totals[line.name] += line.quantity
    return sorted(totals.items(), key=lambda item: item[0].lower())


def build_daily_print(session: Session, target_date: str, output_dir: Path) -> Path:
    """Ein PDF: Ladeliste, danach jeder Lieferschein in Tour-Reihenfolge."""
    documents = delivery_notes_for_day(session, target_date)
    if not documents:
        raise ValueError(f"Für den {_german(target_date)} gibt es keine Lieferscheine.")
    pdf_paths = [beleg_ausgeben(session, document.id, "pdf") for document in documents]

    output_path = output_dir / f"Tagesdruck_{target_date}.pdf"
    ensure_parent_folder(output_path)
    list_path = output_dir / f".Ladeliste_{target_date}.pdf"
    letterhead_paper = is_letterhead_paper(session)
    _write_loading_list(
        list_path, target_date, loading_list(session, target_date), documents,
        left_margin=GRID_LEFT if letterhead_paper else 18 * mm,
    )
    writer = PdfWriter()
    try:
        for path in [list_path, *pdf_paths]:
            writer.append(str(path))
        with output_path.open("wb") as handle:
            writer.write(handle)
    finally:
        writer.close()
        list_path.unlink(missing_ok=True)
    if letterhead_paper:
        ohne_briefbogen(output_path, output_path)
    return output_path


def _write_loading_list(
    path: Path,
    target_date: str,
    articles: list[tuple[str, int]],
    documents: list[Document],
    left_margin: float = 18 * mm,
) -> None:
    styles = getSampleStyleSheet()
    normal = ParagraphStyle("Ladeliste", parent=styles["Normal"], fontSize=9.5, leading=12)
    title = ParagraphStyle("LadelisteTitel", parent=normal, fontName="Helvetica-Bold", fontSize=18, leading=22)
    heading = ParagraphStyle("LadelisteAbschnitt", parent=normal, fontName="Helvetica-Bold", fontSize=12, leading=15)
    story = [
        Paragraph(f"Ladeliste {_german(target_date)}", title),
        Paragraph(f"{len(documents)} Lieferscheine · {sum(qty for _name, qty in articles)} Gebinde", normal),
        Spacer(1, 6 * mm),
        Paragraph("Artikel", heading),
        Spacer(1, 2 * mm),
    ]
    article_rows = [["Menge", "Artikel"]] + [[str(qty), Paragraph(name, normal)] for name, qty in articles]
    # Spalten fuer 174 mm Breite; neben der Briefbogen-Seitenleiste anteilig schmaler.
    scale = (A4[0] - left_margin - 18 * mm) / (174 * mm)
    story.append(_table(article_rows, [width * scale for width in (22 * mm, 150 * mm)]))
    story += [Spacer(1, 8 * mm), Paragraph("Stopps", heading), Spacer(1, 2 * mm)]
    stop_rows = [["#", "Zeit", "Kunde / Anschrift", "Lieferschein", "Hinweis"]]
    for number, document in enumerate(documents, start=1):
        name = document.customer_name or document.customer.name
        address = _stop_address(document)
        phone = document.customer.phone or ""
        contact = f"<b>{name}</b><br/>{address}" + (f"<br/>Tel. {phone}" if phone else "")
        stop_rows.append(
            [
                str(number),
                (document.delivery_slot or "").capitalize(),
                Paragraph(contact, normal),
                document.document_number,
                # Hinweis vom Lieferschein und der interne Lieferhinweis des Kunden - die
                # Ladeliste ist nur fuer den Fahrer (Bedienbarkeits-Test 2026-10-17, A7).
                Paragraph(_fahrerhinweis(document.delivery_comment, document.customer.delivery_notes), normal),
            ]
        )
    story.append(_table(stop_rows, [width * scale for width in (8 * mm, 22 * mm, 72 * mm, 32 * mm, 38 * mm)]))
    SimpleDocTemplate(
        str(path), pagesize=A4, leftMargin=left_margin, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
        title=f"Ladeliste {target_date}",
    ).build(story)


def _table(rows: list[list], widths: list[float]) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c8c8c8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _german(iso_date: str) -> str:
    try:
        return date.fromisoformat(iso_date).strftime("%d.%m.%Y")
    except ValueError:
        return iso_date


def _fahrerhinweis(lieferschein_hinweis: str | None, lieferhinweise: str | None) -> str:
    """Beide Hinweise fuer den Fahrer, gleicher Text nur einmal (01.12.2026)."""
    teile: list[str] = []
    for text in (lieferschein_hinweis, lieferhinweise):
        text = (text or "").strip()
        if text and text.casefold() not in (teil.casefold() for teil in teile):
            teile.append(escape(text))
    return "<br/>".join(teile)
