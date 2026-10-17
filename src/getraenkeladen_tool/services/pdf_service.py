import json
from datetime import datetime
from functools import partial
from pathlib import Path

import reportlab
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..kern.regeln.beleg import BelegParameter, BelegSummen, PfandRueckgabe, Position, berechne_beleg
from ..kern.regeln.girocode import GiroKonto, epc_text
from ..models import DEFAULT_VAT_RATE_PERCENT
from .file_service import ensure_parent_folder


LETTERHEAD_PATH = Path(__file__).resolve().parents[3] / "templates" / "briefkopf.json"
# Offizieller Briefbogen (rote Seitenleiste mit Logo, Kontakt, Oeffnungszeiten,
# Bankverbindung und Handelsregister-Angaben) - wird als Vollseiten-Hintergrund auf
# jede Seite gezeichnet. Ersetzt den frueheren, selbst gebauten Kopf/Fuss.
LETTERHEAD_IMAGE_PATH = Path(__file__).resolve().parents[3] / "assets" / "brand" / "briefbogen.png"
# Breite der roten Seitenleiste im Briefbogen-Bild (gemessen: 213 von 906px Bildbreite)
# umgerechnet auf A4 (210mm) - der Textbereich muss rechts davon beginnen, sonst
# ueberdeckt der Beleginhalt die Seitenleiste.
LETTERHEAD_SIDEBAR_WIDTH = 213 / 906 * 210 * mm
PAGE_WIDTH, PAGE_HEIGHT = A4
CONTENT_LEFT_MARGIN = LETTERHEAD_SIDEBAR_WIDTH + 9 * mm
CONTENT_RIGHT_MARGIN = 16 * mm
CONTENT_WIDTH = PAGE_WIDTH - CONTENT_LEFT_MARGIN - CONTENT_RIGHT_MARGIN
BRAND_GREEN = colors.HexColor("#116149")
SOFT_GREEN = colors.HexColor("#e8f3ee")
SOFT_BEIGE = colors.HexColor("#f4f1ea")
TEXT_DARK = colors.HexColor("#1f2a24")

# Reportlabs eingebaute "Helvetica" ist eine der 14 Standard-PDF-Schriften: Sie wird
# NICHT in die Datei eingebettet (der Betrachter bringt sie mit). Fuer die E-Rechnung
# (ZUGFeRD/Factur-X) muss das PDF aber PDF/A-3 sein, und PDF/A verlangt eingebettete
# Schriften ausnahmslos. "Vera" liegt als echte TrueType-Schriftdatei im reportlab-
# Paket selbst bei (Bitstream-Vera-Lizenz, frei einbettbar) - kein zusaetzlicher
# Download noetig, auf jedem Rechner mit installiertem reportlab vorhanden.
EMBEDDED_FONT_REGULAR = "Vera"
EMBEDDED_FONT_BOLD = "Vera-Bold"
_embedded_fonts_registered = False

# Bekannte Einschraenkung: reportlab/Platypus traegt beim Seitenaufbau intern immer
# einen zusaetzlichen, unbenutzten Font-Ressourceneintrag "/Helvetica" (Standardwert
# des Canvas) ein, selbst wenn ``embed_fonts=True`` gesetzt ist und nirgends im
# sichtbaren Text verwendet wird - im Inhaltsstrom steht dazu nur ein leerer
# BT/Tf/ET-Block ohne gezeichnete Zeichen. Das laesst sich ohne Eingriff in
# reportlab-Interna nicht sauber entfernen; da kein Glyph damit gerendert wird,
# betrifft es die PDF/A-Regel ISO 19005-3:2012 6.2.11.4.1 ("Schriften, die zum
# Rendern *verwendet* werden") nach bisheriger Pruefung nicht in der Praxis.


def _ensure_embedded_fonts_registered() -> None:
    global _embedded_fonts_registered
    if _embedded_fonts_registered:
        return
    fonts_dir = Path(reportlab.__file__).resolve().parent / "fonts"
    pdfmetrics.registerFont(TTFont(EMBEDDED_FONT_REGULAR, str(fonts_dir / "Vera.ttf")))
    pdfmetrics.registerFont(TTFont(EMBEDDED_FONT_BOLD, str(fonts_dir / "VeraBd.ttf")))
    # Ohne Familienzuordnung findet reportlab bei Inline-<b>-Text (z. B. im
    # Briefkopf) die fette Variante nicht und laesst den Text lautlos unfett.
    pdfmetrics.registerFontFamily(
        EMBEDDED_FONT_REGULAR,
        normal=EMBEDDED_FONT_REGULAR,
        bold=EMBEDDED_FONT_BOLD,
        italic=EMBEDDED_FONT_REGULAR,
        boldItalic=EMBEDDED_FONT_BOLD,
    )
    _embedded_fonts_registered = True


def build_document_pdf(
    output_path: Path,
    document_title: str,
    customer_name: str,
    document_number: str,
    line_items: list[dict],
    deposit_returns: list[dict] | None = None,
    document_date: str | None = None,
    customer_address: str | None = None,
    delivery_fee_enabled: bool = False,
    delivery_fee_cents: int = 390,
    note_text: str | None = None,
    footer_text: str | None = None,
    embed_fonts: bool = False,
    delivery_date: str | None = None,
    girocode_konto: GiroKonto | None = None,
) -> None:
    """``embed_fonts=True`` zeichnet mit einer eingebetteten TrueType-Schrift statt der
    Standard-PDF-Schrift Helvetica - Voraussetzung fuer PDF/A-3 (E-Rechnung). Das
    sichtbare Schriftbild weicht dabei minimal von Helvetica ab; alle anderen Belege
    bleiben unveraendert bei der Standardschrift.
    """
    ensure_parent_folder(output_path)
    letterhead = _load_letterhead()
    if embed_fonts:
        _ensure_embedded_fonts_registered()
    font_regular = EMBEDDED_FONT_REGULAR if embed_fonts else "Helvetica"
    font_bold = EMBEDDED_FONT_BOLD if embed_fonts else "Helvetica-Bold"
    story = _build_story(
        letterhead=letterhead,
        document_title=document_title,
        customer_name=customer_name,
        customer_address=customer_address,
        document_number=document_number,
        line_items=line_items,
        deposit_returns=deposit_returns or [],
        document_date=document_date,
        delivery_date=delivery_date,
        delivery_fee_enabled=delivery_fee_enabled,
        delivery_fee_cents=delivery_fee_cents,
        note_text=note_text,
        footer_text=footer_text,
        font_regular=font_regular,
        font_bold=font_bold,
        girocode_konto=girocode_konto,
    )
    document = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        rightMargin=CONTENT_RIGHT_MARGIN,
        leftMargin=CONTENT_LEFT_MARGIN,
        topMargin=45 * mm,
        bottomMargin=15 * mm,
        pageCompression=0,
        title=f"{document_title} {document_number}",
        author=letterhead["sender"],
    )
    page_background = partial(_draw_page_background, font_name=font_regular)
    document.build(story, onFirstPage=page_background, onLaterPages=page_background)


def _build_story(
    letterhead: dict[str, str],
    document_title: str,
    customer_name: str,
    customer_address: str | None,
    document_number: str,
    line_items: list[dict],
    deposit_returns: list[dict],
    document_date: str | None,
    delivery_fee_enabled: bool,
    delivery_fee_cents: int,
    note_text: str | None,
    footer_text: str | None,
    font_regular: str = "Helvetica",
    font_bold: str = "Helvetica-Bold",
    delivery_date: str | None = None,
    girocode_konto: GiroKonto | None = None,
) -> list:
    styles = getSampleStyleSheet()
    normal = ParagraphStyle(
        "WinklmeierNormal",
        parent=styles["Normal"],
        fontName=font_regular,
        fontSize=9,
        leading=12,
        textColor=TEXT_DARK,
    )
    muted = ParagraphStyle("WinklmeierMuted", parent=normal, textColor=colors.HexColor("#66736b"))
    title = ParagraphStyle(
        "WinklmeierTitle",
        parent=normal,
        fontName=font_bold,
        fontSize=24,
        leading=28,
        textColor=BRAND_GREEN,
    )

    story = []

    recipient_lines = [customer_name]
    if customer_address:
        recipient_lines.extend(customer_address.splitlines())
    meta_table = Table(
        [
            [
                Paragraph("<b>Empfänger</b><br/>" + "<br/>".join(recipient_lines), normal),
                Paragraph(
                    f"<b>{_display_title(document_title)}</b><br/>"
                    f"Belegnummer: {document_number}<br/>"
                    + _date_lines(_display_title(document_title), document_date, delivery_date)
                    + (f"<br/>Hinweis: {note_text}" if note_text else ""),
                    normal,
                ),
            ]
        ],
        # Verhaeltnis 92:67 des urspruenglichen Layouts beibehalten, nur auf die
        # durch die Briefbogen-Seitenleiste schmalere Inhaltsbreite skaliert.
        colWidths=[CONTENT_WIDTH * 0.579, CONTENT_WIDTH * 0.421],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SOFT_BEIGE),
                ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#e1ddd3")),
                ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#e1ddd3")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.extend([meta_table, Spacer(1, 8 * mm), Paragraph(_display_title(document_title).upper(), title), Spacer(1, 5 * mm)])

    rows, beleg_summen = _line_rows(line_items, deposit_returns, delivery_fee_enabled, delivery_fee_cents)
    # Artikelnamen sind als reiner String sonst NICHT umbruchfaehig - eine zu lange
    # Bezeichnung wuerde ueber die Spaltengrenze hinaus geschrieben und die Nachbarspalte
    # (Preis) ueberlappen, statt in eine zweite Zeile umzubrechen. Als Paragraph bekommt
    # die Zelle automatischen Zeilenumbruch und die Tabellenzeile waechst mit.
    cell_style = ParagraphStyle(
        "WinklmeierTableCell", parent=normal, fontName=font_regular, fontSize=8.5, leading=10.5
    )
    for row in rows[1:]:
        row[1] = Paragraph(row[1], cell_style)
    # Verhaeltnis 18:72:24:24:25 des urspruenglichen Layouts beibehalten (nicht staerker
    # zugunsten von Artikel verschoben) - die Kopfzelle "Menge" braucht ihre urspruengliche
    # Breite, sonst wird ihr eigener Text an der Zellkante abgeschnitten.
    table = Table(
        rows,
        colWidths=[
            CONTENT_WIDTH * (18 / 163),
            CONTENT_WIDTH * (72 / 163),
            CONTENT_WIDTH * (24 / 163),
            CONTENT_WIDTH * (24 / 163),
            CONTENT_WIDTH * (25 / 163),
        ],
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_GREEN),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), font_bold),
                ("FONTNAME", (0, 1), (-1, -1), font_regular),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d8d6cf")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fbfaf6")]),
                ("ALIGN", (0, 0), (0, -1), "RIGHT"),
                ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.extend([table, Spacer(1, 7 * mm)])

    # Netto/MwSt. kommen aus dem gemeinsamen Rechenergebnis (berechne_beleg) -
    # dieselben Werte wie auf der Karte und in der E-Rechnung, je Steuersatz.
    tax_rows = [
        [f"MwSt. {gruppe.mwst_satz * 100:g}%", _format_euro(gruppe.mwst_cents)] for gruppe in beleg_summen.mwst_gruppen
    ] or [["MwSt. 19%", _format_euro(0)]]
    is_delivery_note = _display_title(document_title) == "Lieferschein"
    # Lieferschein ohne Steuerausweis (wie Dolibarr/Odoo): Ein Lieferschein mit
    # gesonderter MwSt. kann im Zweifel als Rechnung gelten.
    total_rows = (
        [["Gesamtbetrag", _format_euro(beleg_summen.brutto_cents)]]
        if is_delivery_note
        else [
            ["Netto", _format_euro(beleg_summen.netto_cents)],
            *tax_rows,
            ["Gesamtbetrag", _format_euro(beleg_summen.brutto_cents)],
        ]
    )
    totals = Table(
        total_rows,
        colWidths=[38 * mm, 32 * mm],
        hAlign="RIGHT",
    )
    totals.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SOFT_GREEN),
                ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#cfe3d9")),
                ("FONTNAME", (0, 0), (-1, -1), font_regular),
                ("FONTNAME", (0, -1), (-1, -1), font_bold),
                ("TEXTCOLOR", (0, -1), (-1, -1), BRAND_GREEN),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("PADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.extend([totals, Spacer(1, 7 * mm)])
    payment_code = (
        epc_text(girocode_konto, beleg_summen.brutto_cents, f"Rechnung {document_number}")
        if girocode_konto is not None and not is_delivery_note
        else None
    )
    if payment_code is not None:
        story.extend([_girocode_block(payment_code, muted), Spacer(1, 4 * mm)])
    if footer_text:
        story.extend([Paragraph(footer_text, muted), Spacer(1, 3 * mm)])
    if is_delivery_note:
        story.extend([_delivery_receipt_box(normal), Spacer(1, 4 * mm)])
    story.append(Paragraph("Vielen Dank für Ihren Einkauf", muted))
    return story


def _girocode_block(payload: str, style: ParagraphStyle) -> Table:
    """QR-Code rechts neben einem kurzen Hinweis (Banking-App scannen)."""
    widget = QrCodeWidget(payload, barLevel="M")
    left, bottom, right, top = widget.getBounds()
    size = 26 * mm
    drawing = Drawing(size, size, transform=[size / (right - left), 0, 0, size / (top - bottom), 0, 0])
    drawing.add(widget)
    hint = Paragraph(
        "GiroCode: Mit der Banking-App scannen – Empfänger, IBAN, Betrag und "
        "Rechnungsnummer sind dann ausgefüllt.",
        style,
    )
    block = Table([[hint, drawing]], colWidths=[60 * mm, 28 * mm], hAlign="RIGHT")
    block.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("PADDING", (0, 0), (-1, -1), 2)]))
    return block


def _line_rows(
    line_items: list[dict], deposit_returns: list[dict], delivery_fee_enabled: bool, delivery_fee_cents: int
) -> tuple[list[list[str]], BelegSummen]:
    rows = [["Menge", "Artikel", "Preis", "Pfand", "Summe"]]
    beleg_summen = berechne_beleg(
        positionen=[
            Position(
                bezeichnung=item["name"],
                menge=item["quantity"],
                preis_cents=item["unit_price_cents"],
                pfand_cents=item.get("deposit_cents", 0),
                mwst_satz=item.get("vat_rate_percent", DEFAULT_VAT_RATE_PERCENT) / 100,
            )
            for item in line_items
        ],
        ruecknahmen=[
            PfandRueckgabe(
                bezeichnung=deposit_return["name"],
                menge=deposit_return["quantity"],
                pfand_cents=deposit_return["deposit_cents"],
            )
            for deposit_return in deposit_returns
        ],
        parameter=BelegParameter(lieferpauschale_aktiv=delivery_fee_enabled, lieferpauschale_cents=delivery_fee_cents),
    )
    for index, item in enumerate(line_items):
        deposit_cents = item.get("deposit_cents", 0)
        line_total = beleg_summen.positionssummen_cents[index]
        quantity = item["quantity"]
        rows.append(
            [
                str(quantity) if quantity > 0 else "",
                item["name"],
                _format_euro(item["unit_price_cents"]),
                _format_euro(deposit_cents),
                _format_euro(line_total) if quantity > 0 else "",
            ]
        )
    if delivery_fee_enabled:
        rows.append(
            [
                "1",
                "Lieferpauschale",
                "",
                _format_euro(beleg_summen.lieferpauschale_cents),
                _format_euro(beleg_summen.lieferpauschale_cents),
            ]
        )
    if deposit_returns:
        rows.append(["", "Pfandrückgabe:", "", "", ""])
        for index, deposit_return in enumerate(deposit_returns):
            line_total = beleg_summen.ruecknahme_summen_cents[index]
            rows.append(
                [
                    str(deposit_return["quantity"]),
                    deposit_return["name"],
                    "",
                    _format_euro(-deposit_return["deposit_cents"]),
                    _format_euro(line_total),
                ]
            )
    return rows, beleg_summen


def _draw_page_background(canvas, document, font_name: str = "Helvetica") -> None:
    """Zeichnet den offiziellen Briefbogen (rote Seitenleiste, Vollseiten-Hintergrund)
    auf jede Seite, bevor der Beleginhalt darueber in den Frame flieSSt. Kontakt-,
    Bank- und Handelsregister-Angaben stehen bereits im Bild - ein eigener Fuss
    (wie frueher die duenne rote Linie) ist daher nicht mehr noetig, nur die
    Seitenzahl bei mehrseitigen Belegen.
    """
    canvas.saveState()
    canvas.drawImage(
        str(LETTERHEAD_IMAGE_PATH),
        0,
        0,
        width=PAGE_WIDTH,
        height=PAGE_HEIGHT,
        preserveAspectRatio=False,
        mask=None,
    )
    canvas.setFillColor(colors.HexColor("#66736b"))
    canvas.setFont(font_name, 7)
    canvas.drawRightString(PAGE_WIDTH - CONTENT_RIGHT_MARGIN, 9 * mm, f"Seite {document.page}")
    canvas.restoreState()


def _load_letterhead() -> dict[str, str]:
    return json.loads(LETTERHEAD_PATH.read_text(encoding="utf-8"))


def _display_title(document_title: str) -> str:
    return "Lieferschein" if document_title == "Lieferauftrag" else document_title


def _delivery_receipt_box(style: ParagraphStyle) -> Table:
    """Feld fuer den Fahrer: Leergut-Ruecknahme notieren und Empfang quittieren lassen.

    Der ausgefuellte Lieferschein ist die Grundlage fuer den Ruecklauf (Rechnung)."""
    box = Table(
        [
            [Paragraph("<b>Leergut zurück / Bemerkungen</b>", style), ""],
            [Paragraph("<b>Ware erhalten</b><br/>Datum, Unterschrift", style), ""],
        ],
        colWidths=[CONTENT_WIDTH * 0.32, CONTENT_WIDTH * 0.68],
        rowHeights=[22 * mm, 18 * mm],
    )
    box.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#b9b6ad")),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d8d6cf")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return box


def _date_lines(title: str, document_date: str | None, delivery_date: str | None) -> str:
    """Rechnung: Rechnungs- UND Lieferdatum (§ 14 UStG); Lieferschein: Lieferdatum."""
    if title == "Lieferschein":
        return f"Lieferdatum: {_display_date(delivery_date or document_date)}"
    label = "Rechnungsdatum" if title == "Rechnung" else "Datum"
    return (
        f"{label}: {_display_date(document_date)}<br/>"
        f"Lieferdatum: {_display_date(delivery_date or document_date)}"
    )


def _display_date(document_date: str | None) -> str:
    if document_date:
        try:
            return datetime.strptime(document_date, "%Y-%m-%d").strftime("%d.%m.%Y")
        except ValueError:
            return document_date
    return datetime.today().strftime("%d.%m.%Y")


def _format_euro(cents: int) -> str:
    return f"{cents / 100:.2f} EUR".replace(".", ",")
