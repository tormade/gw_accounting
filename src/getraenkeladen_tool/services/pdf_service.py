import json
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepInFrame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from ..kern.regeln.beleg import BelegParameter, BelegSummen, PfandRueckgabe, Position, berechne_beleg
from ..kern.regeln.leergut import lieferschein_leergutzeilen
from ..kern.regeln.girocode import GiroKonto, epc_text
from ..kern.regeln.rechnungsbezug import Rechnungsbezug
from ..kern.regeln.scan import lieferschein_qr_payload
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
BRAND_GREEN = colors.HexColor("#116149")

# Belegraster der Ordner-Excel (``vorlage_liefern_bar.xlsx`` und die je-Kunde-Dateien):
# Sie wird im Betrieb auf den vorgedruckten Briefbogen gedruckt und ist genau darauf
# eingerichtet - A4 hoch, Skalierung 95 %, Rand links 5,5 cm (rechts neben der roten
# Seitenleiste), oben 2,5 cm. Rechnung und Lieferschein zeichnen dieses Raster nach,
# damit Anschrift, Tabelle und Summen auf dem Briefbogen dort stehen, wo sie bisher
# aus Excel standen. Hoehen und Schriftgroessen unten sind Excel-Werte (Punkt bei
# 100 %); ``_pt`` rechnet sie wie Excels Seitenskalierung auf 95 % herunter.
EXCEL_SCALE = 0.95
GRID_LEFT = 55 * mm
GRID_TOP = 25 * mm
GRID_BOTTOM = 10 * mm
# Spalten A-F in Excel-Pixeln: 4,71 / 28,43 / 8,29 / 8,29 / 9,86 / 12,43 Zeichen bei
# Arial 10 (7 px je Zeichen); ein Pixel ist 0,75 pt.
_GRID_COLUMN_PIXELS = (33, 199, 58, 58, 69, 87)
GRID_COLUMNS = [pixels * 0.75 * EXCEL_SCALE for pixels in _GRID_COLUMN_PIXELS]
GRID_WIDTH = sum(GRID_COLUMNS)
COL_ANZ, COL_PRODUKT, COL_PFAND, COL_PREIS, COL_SUMME, COL_RAND = range(6)
# Fuellfarbe der Titel- und der Bruttozeile (Excel-Designfarbe "Hintergrund 2").
GRID_GREY = colors.HexColor("#E7E6E6")
GRID_LINE_WIDTH = 0.5
CELL_PADDING = 2
# Excel-Zeilenhoehen (pt): Anschrift 1-6, Standard, Titel 8, Lieferwert 32/33,
# Pfandzeilen 34-40, Netto/MwSt. 41/42, Brutto 43/44, Fuss 46.
ROW_ADDRESS = 15
ROW_DEFAULT = 12.75
ROW_TITLE = 18
ROW_SUBTOTAL = 15.75
ROW_RETURN = 20.1
ROW_TAX = 18
ROW_GROSS = 20.1
ROW_FOOTER_GAP = 15
# Positionszeilen 13-31 (inkl. Lieferpauschale) und Pfandzeilen 34-39 der Vorlage -
# kuerzere Belege werden mit Leerzeilen aufgefuellt, damit Summen und Fuss immer an
# derselben Stelle stehen; auf dem Lieferschein traegt der Fahrer dort Leergut ein.
MIN_ITEM_ROWS = 19
MIN_RETURN_ROWS = 6
# Lange Artikelnamen werden bis zu dieser Groesse verkleinert, bevor sie umbrechen.
MIN_PRODUCT_FONT_SIZE = 7.5

_WOCHENTAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
_MONATE = (
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
)
# Nur "Nr.": Die Nummern tragen ihr Kuerzel selbst (RE-..., LS-...), sonst stuende es doppelt.
NUMMER_LABEL = "Nr."
_BETRAG_WORT = {"Rechnung": "Rechnungsbetrag", "Gutschrift": "Gutschriftsbetrag"}
EIGENTUMSVORBEHALT = "Die Ware bleibt bis zur vollständigen Bezahlung Eigentum von Getränke Winklmeier."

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


@dataclass(frozen=True)
class _Schrift:
    regular: str
    bold: str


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
    deposit_stages: tuple[int, ...] = (),
    rechnungsbezug: Rechnungsbezug | None = None,
    kopfangaben: tuple[str, ...] | None = None,
    preise_netto: bool = False,
    kontaktzeile: str | None = None,
    summen_leer_fuer_fahrer: bool = False,
) -> None:
    """``preise_netto``: Preise, Pfand und Pauschale sind netto, die MwSt. kommt obendrauf
    ("Ihr Lieferwert netto", "zuzügl. 19% Mehrwertsteuer").

    ``kopfangaben``: Nummern des Kunden im Kopf (Bestell-/Komm.-Nr.); ohne Angabe die
    des Rechnungsbezugs.

    ``rechnungsbezug``: Empfaenger-Firmierung und Referenzen des Kunden (nur Rechnungen);
    der Name steht dann wie in der E-Rechnung, die Referenzen in einer Kopfzeile.

    ``deposit_stages``: Pfandstufen, die auf dem Lieferschein vorgedruckt werden.

    ``embed_fonts=True`` zeichnet mit einer eingebetteten TrueType-Schrift statt der
    Standard-PDF-Schrift Helvetica - Voraussetzung fuer PDF/A-3 (E-Rechnung). Das
    sichtbare Schriftbild weicht dabei minimal von Helvetica ab; alle anderen Belege
    bleiben unveraendert bei der Standardschrift.
    """
    ensure_parent_folder(output_path)
    letterhead = _load_letterhead()
    if embed_fonts:
        _ensure_embedded_fonts_registered()
    schrift = (
        _Schrift(EMBEDDED_FONT_REGULAR, EMBEDDED_FONT_BOLD) if embed_fonts else _Schrift("Helvetica", "Helvetica-Bold")
    )
    bezug = rechnungsbezug or Rechnungsbezug()
    if bezug.empfaenger_zusatz:
        customer_address = "\n".join(part for part in (bezug.empfaenger_zusatz, customer_address) if part)
    story = _build_story(
        document_title=document_title,
        customer_name=bezug.empfaenger_name(customer_name),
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
        schrift=schrift,
        girocode_konto=girocode_konto,
        deposit_stages=tuple(deposit_stages),
        references=tuple(kopfangaben) if kopfangaben is not None else tuple(bezug.kopfangaben()),
        preise_netto=preise_netto,
        kontaktzeile=kontaktzeile,
        summen_leer_fuer_fahrer=summen_leer_fuer_fahrer,
    )
    document = BaseDocTemplate(
        str(output_path),
        pagesize=A4,
        pageCompression=0,
        title=f"{document_title} {document_number}",
        author=letterhead["sender"],
    )
    # Rahmen ohne Innenabstand: Das Raster beginnt exakt am Excel-Seitenrand.
    frame = Frame(
        GRID_LEFT,
        GRID_BOTTOM,
        GRID_WIDTH,
        PAGE_HEIGHT - GRID_TOP - GRID_BOTTOM,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
    )
    page_background = partial(_draw_page_background, font_name=schrift.regular)
    document.addPageTemplates([PageTemplate(id="Briefbogen", frames=[frame], onPage=page_background)])
    document.build(story)


def _build_story(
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
    schrift: _Schrift,
    delivery_date: str | None = None,
    girocode_konto: GiroKonto | None = None,
    deposit_stages: tuple[int, ...] = (),
    references: tuple[str, ...] = (),
    preise_netto: bool = False,
    kontaktzeile: str | None = None,
    summen_leer_fuer_fahrer: bool = False,
) -> list:
    """Beleg im Raster der Ordner-Excel: Kopf (Zeilen 1-11), Positionen (12-32),
    Pfandrueckgabe (33-40), Summen (41-43) und Fuss (44-48)."""
    title = _display_title(document_title)
    is_delivery_note = title == "Lieferschein"
    blank_for_driver = bool(summen_leer_fuer_fahrer and title == "Rechnung" and not deposit_returns)
    beleg_summen = _berechne(line_items, deposit_returns, delivery_fee_enabled, delivery_fee_cents, preise_netto)
    payment_code = (
        epc_text(girocode_konto, beleg_summen.brutto_cents, f"Rechnung {document_number}")
        if girocode_konto is not None and not is_delivery_note and not blank_for_driver
        else None
    )
    return [
        _kopf(
            title, document_number, customer_name, customer_address, document_date, delivery_date, note_text, schrift,
            references, kontaktzeile=kontaktzeile,
        ),
        _positionen(line_items, beleg_summen, delivery_fee_enabled, schrift, preise_netto),
        _pfandrueckgabe(
            deposit_returns, beleg_summen, is_delivery_note, schrift, deposit_stages,
            blank_for_driver=blank_for_driver,
        ),
        *_summen(
            title, beleg_summen, schrift, preise_netto, document_number=document_number,
            blank_for_driver=blank_for_driver,
        ),
        *_fuss(footer_text, payment_code, schrift, title=title),
    ]


def _pt(excel_points: float) -> float:
    """Excel-Masse (Punkt bei 100 %) auf die 95-%-Skalierung der Druckvorlage."""
    return excel_points * EXCEL_SCALE


def _grid_style(schrift: _Schrift) -> list:
    return [
        ("FONT", (0, 0), (-1, -1), schrift.regular, _pt(10)),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.black),
        ("LEFTPADDING", (0, 0), (-1, -1), CELL_PADDING),
        ("RIGHTPADDING", (0, 0), (-1, -1), CELL_PADDING),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        # Excel richtet Zellinhalte unten aus.
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
    ]


def _grid_table(rows: list[list], heights: list[float], style: list) -> Table:
    table = Table(rows, colWidths=GRID_COLUMNS, rowHeights=heights, hAlign="LEFT")
    table.setStyle(TableStyle(style))
    return table


def _kopf(
    title: str,
    document_number: str,
    customer_name: str,
    customer_address: str | None,
    document_date: str | None,
    delivery_date: str | None,
    note_text: str | None,
    schrift: _Schrift,
    references: tuple[str, ...] = (),
    kontaktzeile: str | None = None,
) -> Table:
    """Zeilen 1-11: Anschrift, Hinweis oben rechts, Datum, Titelband, Datumsangaben."""
    rows = [[""] * 6 for _ in range(11)]
    style = _grid_style(schrift)
    for row, text in _anschrift_zeilen(customer_name, customer_address).items():
        rows[row][0] = text
        # Zeile 5 teilt sich die Breite mit dem Datum (C5:F5), Zeilen 1-4 mit dem Hinweis (D1).
        last_column = COL_PRODUKT if row == 4 else (COL_PFAND if note_text and row < 4 else COL_RAND)
        style += [("SPAN", (0, row), (last_column, row)), ("FONT", (0, row), (0, row), schrift.regular, _pt(12))]
    if note_text:
        # Liefer-/Zugangshinweis wie in der Ordner-Excel in D1, bei Bedarf verkleinert.
        note_style = ParagraphStyle("BelegHinweis", fontName=schrift.regular, fontSize=_pt(10), leading=_pt(12.75))
        width = sum(GRID_COLUMNS[COL_PREIS:]) - 2 * CELL_PADDING
        rows[0][COL_PREIS] = KeepInFrame(
            width, 4 * _pt(ROW_ADDRESS), [Paragraph(escape(note_text).replace("\n", "<br/>"), note_style)], mode="shrink"
        )
        style += [("SPAN", (COL_PREIS, 0), (COL_RAND, 3)), ("VALIGN", (COL_PREIS, 0), (COL_PREIS, 0), "TOP")]
    header_date = (delivery_date or document_date) if title == "Lieferschein" else document_date
    rows[4][COL_PFAND] = _langes_datum(header_date)
    style += [
        ("SPAN", (COL_PFAND, 4), (COL_RAND, 4)),
        ("ALIGN", (COL_PFAND, 4), (COL_PFAND, 4), "RIGHT"),
        ("FONT", (COL_PFAND, 4), (COL_PFAND, 4), schrift.regular, _pt(12)),
    ]

    # Zeile 8: graues Titelband mit Belegart links, Nummer rechts.
    label = NUMMER_LABEL
    rows[7][0] = title
    style += [
        ("BACKGROUND", (0, 7), (COL_RAND, 7), GRID_GREY),
        ("FONT", (0, 7), (0, 7), schrift.bold, _pt(14)),
        ("FONT", (COL_PFAND, 7), (COL_RAND, 7), schrift.regular, _pt(12)),
        ("ALIGN", (COL_PFAND, 7), (COL_RAND, 7), "RIGHT"),
    ]
    number_fits = (
        pdfmetrics.stringWidth(document_number, schrift.regular, _pt(12)) <= GRID_COLUMNS[COL_RAND] - 2 * CELL_PADDING
    )
    if number_fits:
        rows[7][COL_SUMME], rows[7][COL_RAND] = label, document_number
        style.append(("SPAN", (0, 7), (COL_PREIS, 7)))
    else:
        rows[7][COL_PFAND] = f"{label} {document_number}"
        style += [("SPAN", (0, 7), (COL_PRODUKT, 7)), ("SPAN", (COL_PFAND, 7), (COL_RAND, 7))]

    date_lines = _datumszeilen(title, document_date, delivery_date)
    left_meta_lines = list(date_lines)
    if (kontaktzeile or "").strip() and len(left_meta_lines) < 3:
        left_meta_lines.append(kontaktzeile.strip())
    # Referenzen des Kunden (Bestellnr., Kostenstelle ...) rechtsbuendig neben den Daten,
    # eine je Zeile; ab der dritten teilen sie sich die letzte Zeile.
    reference_rows = list(references[:2]) + ([" · ".join(references[2:])] if references[2:] else [])
    for offset, text in enumerate(left_meta_lines):
        rows[8 + offset][0] = text
        last_column = COL_PRODUKT if offset < len(reference_rows) else COL_RAND
        style.append(("SPAN", (0, 8 + offset), (last_column, 8 + offset)))
    reference_style = ParagraphStyle(
        "BelegBezug", fontName=schrift.regular, fontSize=_pt(10), leading=_pt(12), alignment=TA_RIGHT
    )
    for offset, text in enumerate(reference_rows):
        row = 8 + offset
        first_column = COL_PFAND if offset < len(left_meta_lines) else 0
        width = sum(GRID_COLUMNS[first_column:]) - 2 * CELL_PADDING
        rows[row][first_column] = KeepInFrame(
            width, _pt(ROW_DEFAULT), [Paragraph(escape(text), reference_style)], mode="shrink"
        )
        style.append(("SPAN", (first_column, row), (COL_RAND, row)))

    heights = [_pt(ROW_ADDRESS)] * 6 + [_pt(ROW_DEFAULT), _pt(ROW_TITLE)] + [_pt(ROW_DEFAULT)] * 3
    return _grid_table(rows, heights, style)


def _positionen(
    line_items: list[dict],
    beleg_summen: BelegSummen,
    delivery_fee_enabled: bool,
    schrift: _Schrift,
    preise_netto: bool = False,
) -> Table:
    """Zeilen 12-32: Kopfzeile, Positionen (Leerzeilen bis Zeile 31) und Lieferwert."""
    rows = [["Anz.", "Produkt", "Pfand", "Preis", "Summe", ""]]
    heights = [_pt(ROW_DEFAULT)]
    style = _grid_style(schrift) + [("FONT", (0, 0), (COL_SUMME, 0), schrift.bold, _pt(8))]
    for index, item in enumerate(line_items):
        quantity = item["quantity"]
        row = len(rows)
        if item.get("is_heading"):
            # Zwischenueberschrift (z. B. zweiter Lieferort): fett, ohne Betraege.
            rows.append(["", item["name"], "", "", "", ""])
            style += [
                ("SPAN", (COL_PRODUKT, row), (COL_SUMME, row)),
                ("FONT", (COL_PRODUKT, row), (COL_PRODUKT, row), schrift.bold, _pt(10)),
            ]
            heights.append(_pt(ROW_DEFAULT))
            continue
        name, height = _produktzelle(item["name"], row, schrift, style)
        note = (item.get("note") or "").strip()
        is_surcharge = bool(item.get("is_surcharge"))
        deposit_cents = item.get("deposit_cents", 0)
        rows.append(
            [
                "" if is_surcharge else (str(quantity) if quantity > 0 else ""),
                name,
                "" if (is_surcharge and not deposit_cents) else _betrag(deposit_cents),
                _betrag(item["unit_price_cents"]),
                _betrag(beleg_summen.positionssummen_cents[index]) if quantity > 0 else "",
                note,
            ]
        )
        if note:
            # Vermerk rechts neben der Summe, wie "nicht lieferbar" auf Christianes Belegen.
            style.append(("FONT", (COL_RAND, row), (COL_RAND, row), schrift.regular, _pt(8)))
        heights.append(height)
    if delivery_fee_enabled:
        fee = _betrag(beleg_summen.lieferpauschale_cents)
        rows.append(["1", "Lieferpauschale", "", fee, fee, ""])
        heights.append(_pt(ROW_DEFAULT))
    _auffuellen(rows, heights, MIN_ITEM_ROWS, _pt(ROW_DEFAULT))
    last_item_row = len(rows) - 1

    # Zeile 32: Mengensumme (ohne Lieferpauschale, wie =SUMME(A13:A30)) und Lieferwert.
    rows.append(
        [
            str(beleg_summen.mengen_summe),
            "Ihr Lieferwert netto" if preise_netto else "Ihr Lieferwert",
            "",
            "",
            "",
            _betrag(beleg_summen.lieferwert_cents + beleg_summen.lieferpauschale_cents),
        ]
    )
    heights.append(_pt(ROW_SUBTOTAL))
    total_row = len(rows) - 1
    style += [
        ("GRID", (0, 0), (COL_SUMME, last_item_row), GRID_LINE_WIDTH, colors.black),
        ("ALIGN", (COL_ANZ, 1), (COL_ANZ, -1), "CENTER"),
        ("ALIGN", (COL_PFAND, 1), (COL_SUMME, last_item_row), "RIGHT"),
        ("SPAN", (COL_PRODUKT, total_row), (COL_SUMME, total_row)),
        ("GRID", (0, total_row), (COL_RAND, total_row), GRID_LINE_WIDTH, colors.black),
        ("FONT", (COL_PRODUKT, total_row), (COL_PRODUKT, total_row), schrift.bold, _pt(12)),
        ("FONT", (COL_RAND, total_row), (COL_RAND, total_row), schrift.regular, _pt(12)),
        ("ALIGN", (COL_PRODUKT, total_row), (COL_RAND, total_row), "RIGHT"),
    ]
    table = Table(rows, colWidths=GRID_COLUMNS, rowHeights=heights, hAlign="LEFT", repeatRows=1)
    table.setStyle(TableStyle(style))
    return table


def _pfandrueckgabe(
    deposit_returns: list[dict],
    beleg_summen: BelegSummen,
    is_delivery_note: bool,
    schrift: _Schrift,
    deposit_stages: tuple[int, ...] = (),
    blank_for_driver: bool = False,
) -> Table:
    """Zeilen 33-40: Pfandrueckgabe mit hohen Zeilen - auf dem Lieferschein traegt der
    Fahrer zurueckgenommenes Leergut von Hand ein. Die Pfandstufen stehen dort schon
    vorgedruckt (wie in der Ordner-Excel), nur die Anzahl fehlt."""
    # Christiane (30.11.2026): auf jedem Beleg "Pfandrückgabe", wie die Kunden es kennen.
    rows = [["", "Pfandrückgabe:", "", "", "", ""]]
    heights = [_pt(ROW_SUBTOTAL)]
    style = _grid_style(schrift)
    reihenfolge = lieferschein_leergutzeilen(
        [deposit_return["deposit_cents"] for deposit_return in deposit_returns], deposit_stages
    )
    for index, cents in reihenfolge:
        if index is None:
            rows.append(["", "", _betrag(-cents), "", "", ""])
            heights.append(_pt(ROW_RETURN))
            continue
        deposit_return = deposit_returns[index]
        row = len(rows)
        name, height = _produktzelle(deposit_return["name"], row, schrift, style)
        rows.append(
            [
                str(deposit_return["quantity"]),
                name,
                _betrag(-deposit_return["deposit_cents"]),
                "",
                _betrag(beleg_summen.ruecknahme_summen_cents[index]),
                "",
            ]
        )
        heights.append(max(_pt(ROW_RETURN), height))
    _auffuellen(rows, heights, MIN_RETURN_ROWS, _pt(ROW_RETURN))
    last_return_row = len(rows) - 1

    return_qty = sum(int(entry["quantity"]) for entry in deposit_returns)
    total_text = (
        "€"
        if blank_for_driver
        else (_betrag(beleg_summen.pfand_rueckgabe_cents) if deposit_returns else "")
    )
    rows.append(
        [
            str(return_qty) if return_qty > 0 else "",
            "Ihre Pfand Rückgabe",
            "",
            "",
            "",
            total_text,
        ]
    )
    heights.append(_pt(ROW_RETURN))
    total_row = len(rows) - 1
    style += [
        ("GRID", (0, 1), (COL_SUMME, last_return_row), GRID_LINE_WIDTH, colors.black),
        ("ALIGN", (COL_ANZ, 1), (COL_ANZ, total_row), "CENTER"),
        ("ALIGN", (COL_PFAND, 1), (COL_PFAND, last_return_row), "CENTER"),
        ("ALIGN", (COL_SUMME, 1), (COL_SUMME, last_return_row), "RIGHT"),
        ("SPAN", (COL_PRODUKT, total_row), (COL_SUMME, total_row)),
        ("GRID", (0, total_row), (COL_RAND, total_row), GRID_LINE_WIDTH, colors.black),
        ("FONT", (COL_PRODUKT, total_row), (COL_PRODUKT, total_row), schrift.bold, _pt(12)),
        ("FONT", (COL_RAND, total_row), (COL_RAND, total_row), schrift.regular, _pt(12)),
        ("ALIGN", (COL_PRODUKT, total_row), (COL_RAND, total_row), "RIGHT"),
    ]
    style += [("SPAN", (COL_PFAND, row), (COL_PREIS, row)) for row in range(1, last_return_row + 1)]
    return _grid_table(rows, heights, style)


def _auffuellen(rows: list[list], heights: list[float], min_rows: int, row_height: float) -> None:
    """Leerzeilen bis zur Hoehe des Vorlagenbereichs. Gemessen wird die Hoehe, nicht die
    Zeilenzahl: Ein umgebrochener Artikelname verbraucht Leerzeilen, statt Summen und
    Fuss nach unten zu schieben."""
    target = min_rows * row_height
    while sum(heights[1:]) + row_height <= target + 0.01:
        rows.append([""] * 6)
        heights.append(row_height)


def _summen(
    title: str,
    beleg_summen: BelegSummen,
    schrift: _Schrift,
    preise_netto: bool = False,
    document_number: str | None = None,
    blank_for_driver: bool = False,
) -> list:
    """Zeilen 41-43. Netto/MwSt. kommen aus dem gemeinsamen Rechenergebnis
    (berechne_beleg) - dieselben Werte wie auf der Karte und in der E-Rechnung, je
    Steuersatz. Der Lieferschein weist keine Steuer aus (wie Dolibarr/Odoo): Ein
    Lieferschein mit gesonderter MwSt. kann im Zweifel als Rechnung gelten - dafuer
    bekommt er Platz fuer Bemerkungen und die Empfangsquittung."""
    if title == "Lieferschein":
        gross = _grid_table(
            [["Ihr Gesamtbetrag", "", "", "", "", _betrag(beleg_summen.brutto_cents)]],
            [_pt(ROW_GROSS)],
            _gross_style(schrift),
        )
        return [gross, Spacer(1, 2 * mm), _empfangsquittung(schrift, document_number=document_number)]

    betrag_wort = _BETRAG_WORT.get(title, "Betrag")
    zuschlag = "zuzügl. " if preise_netto else ""
    if blank_for_driver:
        # Barzahler-Vorabdruck (Beispiel Pauli): Fahrer traegt Leergut & Barbetrag vor Ort ein.
        tax_rows = [
            [f"{zuschlag}{gruppe.mwst_satz * 100:g}% Mehrwertsteuer", "", "", "", "€", ""]
            for gruppe in beleg_summen.mwst_gruppen
        ] or [["19% Mehrwertsteuer", "", "", "", "€", ""]]
        rows = [["Netto " + betrag_wort, "", "", "", "€", ""], *tax_rows]
        rows.append([f"Ihr Brutto {betrag_wort}", "", "", "", "", "€"])
    else:
        tax_rows = [
            [f"{zuschlag}{gruppe.mwst_satz * 100:g}% Mehrwertsteuer", "", "", "", _betrag(gruppe.mwst_cents), ""]
            for gruppe in beleg_summen.mwst_gruppen
        ] or [["19% Mehrwertsteuer", "", "", "", _betrag(0), ""]]
        rows = [["Netto " + betrag_wort, "", "", "", _betrag(beleg_summen.netto_cents), ""], *tax_rows]
        rows.append([f"Ihr Brutto {betrag_wort}", "", "", "", "", _betrag(beleg_summen.brutto_cents)])
    gross_row = len(rows) - 1
    style = _gross_style(schrift, gross_row)
    for row in range(gross_row):
        style += [
            ("SPAN", (0, row), (COL_PREIS, row)),
            ("GRID", (0, row), (COL_SUMME, row), GRID_LINE_WIDTH, colors.black),
            ("ALIGN", (0, row), (COL_SUMME, row), "RIGHT"),
        ]
    heights = [_pt(ROW_TAX)] * gross_row + [_pt(ROW_GROSS)]
    return [_grid_table(rows, heights, style)]


def _gross_style(schrift: _Schrift, row: int = 0) -> list:
    """Graue, fette Endsummenzeile (A43:E43 verbunden, Betrag in F43)."""
    return _grid_style(schrift) + [
        ("SPAN", (0, row), (COL_SUMME, row)),
        ("GRID", (0, row), (COL_RAND, row), GRID_LINE_WIDTH, colors.black),
        ("BACKGROUND", (0, row), (COL_RAND, row), GRID_GREY),
        ("FONT", (0, row), (COL_RAND, row), schrift.bold, _pt(12)),
        ("ALIGN", (0, row), (COL_RAND, row), "RIGHT"),
    ]


def _empfangsquittung(schrift: _Schrift, document_number: str | None = None) -> Table:
    """Feld fuer den Fahrer: Bemerkungen notieren, Empfang quittieren lassen + QR-Code fuer 1-Sekunden-Ruecklauf.

    Der ausgefuellte Lieferschein ist die Grundlage fuer den Ruecklauf (Rechnung).
    Der kleine QR-Code rechts enthaelt ``GW-LS:<Lieferscheinnummer>`` ohne die Box zu erhoehen."""
    label = ParagraphStyle("BelegFeld", fontName=schrift.regular, fontSize=_pt(8), leading=_pt(10))
    qr_col_width = 16 * mm
    if (document_number or "").strip():
        qr_drawing = _girocode_bild(lieferschein_qr_payload(document_number), 13 * mm)
        box = Table(
            [
                [Paragraph(f"<font name='{schrift.bold}'>Bemerkungen</font>", label), "", qr_drawing],
                [Paragraph(f"<font name='{schrift.bold}'>Ware erhalten</font><br/>Datum, Unterschrift", label), "", ""],
            ],
            colWidths=[sum(GRID_COLUMNS[:2]), sum(GRID_COLUMNS[2:]) - qr_col_width, qr_col_width],
            rowHeights=[9 * mm, 13 * mm],
            hAlign="LEFT",
        )
        box.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), GRID_LINE_WIDTH, colors.black),
                    ("SPAN", (2, 0), (2, 1)),
                    ("VALIGN", (0, 0), (1, 1), "TOP"),
                    ("VALIGN", (2, 0), (2, 1), "MIDDLE"),
                    ("ALIGN", (2, 0), (2, 1), "CENTER"),
                    ("PADDING", (0, 0), (1, 1), CELL_PADDING),
                    ("PADDING", (2, 0), (2, 1), 1),
                ]
            )
        )
        return box

    box = Table(
        [
            [Paragraph(f"<font name='{schrift.bold}'>Bemerkungen</font>", label), ""],
            [Paragraph(f"<font name='{schrift.bold}'>Ware erhalten</font><br/>Datum, Unterschrift", label), ""],
        ],
        colWidths=[sum(GRID_COLUMNS[:2]), sum(GRID_COLUMNS[2:])],
        rowHeights=[9 * mm, 13 * mm],
        hAlign="LEFT",
    )
    box.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), GRID_LINE_WIDTH, colors.black),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), CELL_PADDING),
            ]
        )
    )
    return box


def _fuss(
    footer_text: str | None,
    payment_code: str | None,
    schrift: _Schrift,
    title: str = "Rechnung",
) -> list:
    """Zeilen 44-48: Eigentumsvorbehalt (Lieferschein/Ueberweisung), Zahlungshinweis (A45)
    und Dank (B48:E48). Ein GiroCode steht rechts daneben, unten buendig."""
    footer_style = ParagraphStyle("BelegFuss", fontName=schrift.bold, fontSize=_pt(10), leading=_pt(12.75))
    thanks_style = ParagraphStyle("BelegDank", parent=footer_style, alignment=TA_CENTER)
    hint_style = ParagraphStyle(
        "BelegGiroCode", fontName=schrift.regular, fontSize=_pt(8), leading=_pt(10), textColor=colors.HexColor("#444444")
    )
    eigentum_style = ParagraphStyle("BelegEigentum", fontName=schrift.regular, fontSize=_pt(8.5), leading=_pt(10.5))
    show_eigentum = title == "Lieferschein" or (
        title == "Rechnung" and bool(footer_text) and "überweisen" in footer_text.lower()
    )
    top_gap = 2 * mm if title == "Lieferschein" else _pt(ROW_GROSS)
    content: list = [Spacer(1, top_gap)]
    if show_eigentum:
        content.append(Paragraph(EIGENTUMSVORBEHALT, eigentum_style))
        if footer_text:
            content.append(Spacer(1, 1.5 * mm))
    if footer_text:
        content.append(Paragraph(escape(footer_text), footer_style))
    if payment_code is not None:
        content += [
            Spacer(1, 1 * mm),
            Paragraph("GiroCode: mit der Banking-App scannen, dann ist die Überweisung ausgefüllt.", hint_style),
        ]
    dank_gap = 2 * mm if title == "Lieferschein" else (_pt(ROW_FOOTER_GAP) + _pt(ROW_DEFAULT))
    content.append(Spacer(1, dank_gap))
    thanks = Paragraph("Vielen Dank für Ihren Einkauf", thanks_style)
    if payment_code is None:
        # Dank mittig ueber B-E wie in der Vorlage.
        thanks_row = Table(
            [["", thanks, ""]],
            colWidths=[GRID_COLUMNS[COL_ANZ], sum(GRID_COLUMNS[COL_PRODUKT:COL_RAND]), GRID_COLUMNS[COL_RAND]],
            hAlign="LEFT",
        )
        thanks_row.setStyle(TableStyle([("PADDING", (0, 0), (-1, -1), 0)]))
        return [*content, thanks_row]
    code_size = 24 * mm
    block = Table(
        [[[*content, thanks], _girocode_bild(payload=payment_code, size=code_size)]],
        colWidths=[GRID_WIDTH - code_size, code_size],
        hAlign="LEFT",
    )
    block.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (0, 0), "TOP"),
                ("VALIGN", (1, 0), (1, 0), "BOTTOM"),
                ("PADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return [block]


def _produktzelle(name: str, row: int, schrift: _Schrift, style: list) -> tuple[object, float]:
    """Artikelname fuer Spalte B. Ist er etwas zu lang, wird er kleiner gesetzt (das
    Raster bleibt); nur sehr lange Namen brechen um, dann waechst die Zeile mit.

    Als reiner String waere ein zu langer Name NICHT umbruchfaehig und wuerde ueber die
    Spaltengrenze hinaus in die Nachbarspalte (Pfand) geschrieben."""
    available = GRID_COLUMNS[COL_PRODUKT] - 2 * CELL_PADDING
    size = _pt(10)
    width = pdfmetrics.stringWidth(name, schrift.regular, size)
    if width <= available:
        return name, _pt(ROW_DEFAULT)
    if size * available / width >= MIN_PRODUCT_FONT_SIZE:
        style.append(("FONTSIZE", (COL_PRODUKT, row), (COL_PRODUKT, row), size * available / width))
        return name, _pt(ROW_DEFAULT)
    cell_style = ParagraphStyle("BelegProdukt", fontName=schrift.regular, fontSize=size, leading=_pt(11.5))
    paragraph = Paragraph(escape(name), cell_style)
    _width, height = paragraph.wrap(available, PAGE_HEIGHT)
    return paragraph, max(_pt(ROW_DEFAULT), height + 2.5)


def _anschrift_zeilen(customer_name: str, customer_address: str | None) -> dict[int, str]:
    """Anschrift wie in den Ordner-Dateien: Ort in Zeile 5 (neben dem Datum), Strasse in
    Zeile 3, Name und Zusaetze darueber. Laengere Anschriften laufen von Zeile 1 durch."""
    lines = [customer_name, *_adresszeilen(customer_address)]
    if len(lines) > 4:
        fitted = lines[:5] + ([", ".join(lines[5:])] if len(lines) > 5 else [])
        return dict(enumerate(fitted))
    *front, last = lines
    placed = {4: last} if front else {1: last}
    for offset, line in enumerate(reversed(front)):
        placed[2 - offset] = line
    return placed


def _adresszeilen(customer_address: str | None) -> list[str]:
    """"Marktplatz 4, 85354 Freising" (eine Zeile aus der Kundenliste) wird zu Strasse
    und PLZ/Ort getrennt; mehrzeilige Anschriften bleiben, wie sie sind."""
    lines: list[str] = []
    for line in (customer_address or "").splitlines():
        street, separator, rest = line.rpartition(", ")
        if separator and rest[:5].isdigit():
            lines += [street.strip(), rest.strip()]
        elif line.strip():
            lines.append(line.strip())
    return lines


def _berechne(
    line_items: list[dict],
    deposit_returns: list[dict],
    delivery_fee_enabled: bool,
    delivery_fee_cents: int,
    preise_netto: bool = False,
) -> BelegSummen:
    return berechne_beleg(
        positionen=[
            Position(
                bezeichnung=item["name"],
                menge=item["quantity"],
                preis_cents=item["unit_price_cents"],
                pfand_cents=item.get("deposit_cents", 0),
                mwst_satz=item.get("vat_rate_percent", DEFAULT_VAT_RATE_PERCENT) / 100,
                ist_zuschlag=bool(item.get("is_surcharge")),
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
        parameter=BelegParameter(
            lieferpauschale_aktiv=delivery_fee_enabled, lieferpauschale_cents=delivery_fee_cents, preise_netto=preise_netto
        ),
    )


def ohne_briefbogen(source: Path, target: Path) -> Path:
    """Druckfassung fuer vorgedrucktes Briefbogenpapier: dieselbe PDF ohne das
    seitenfuellende Briefbogen-Bild, sonst unveraendert - gedruckt wird genau der
    abgelegte Beleg, auch wenn er aelter ist als die aktuelle Vorlage.

    Erkannt wird das Bild an seiner Platzierung (ein Bild ueber die ganze A4-Seite,
    wie ``_draw_page_background`` es zeichnet), nicht an der Bilddatei - so klappt es
    auch mit Belegen, die noch mit einem anderen Briefbogen-Bild erzeugt wurden."""
    import pikepdf

    with pikepdf.open(source, allow_overwriting_input=True) as pdf:
        for page in pdf.pages:
            kept: list = []
            removed: set[str] = set()
            for operands, operator in pikepdf.parse_content_stream(page):
                if str(operator) == "Do" and kept and _ist_vollseitige_platzierung(kept[-1]):
                    removed.add(str(operands[0]))
                    continue
                kept.append((operands, operator))
            if not removed:
                continue
            page.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(kept))
            xobjects = page.obj.Resources.get("/XObject")
            for name in removed:
                if xobjects is not None and name in xobjects:
                    del xobjects[name]
        ensure_parent_folder(target)
        pdf.save(target)
    return target


def _ist_vollseitige_platzierung(operation) -> bool:
    operands, operator = operation
    if str(operator) != "cm" or len(operands) != 6:
        return False
    values = [float(value) for value in operands]
    expected = (PAGE_WIDTH, 0, 0, PAGE_HEIGHT, 0, 0)
    return all(abs(value - target) < 1 for value, target in zip(values, expected))


def _girocode_bild(payload: str, size: float) -> Drawing:
    widget = QrCodeWidget(payload, barLevel="M")
    left, bottom, right, top = widget.getBounds()
    drawing = Drawing(size, size, transform=[size / (right - left), 0, 0, size / (top - bottom), 0, 0])
    drawing.add(widget)
    return drawing


def _girocode_block(payload: str, style: ParagraphStyle) -> Table:
    """QR-Code rechts neben einem kurzen Hinweis (Banking-App scannen)."""
    hint = Paragraph(
        "GiroCode: Mit der Banking-App scannen – Empfänger, IBAN, Betrag und "
        "Rechnungsnummer sind dann ausgefüllt.",
        style,
    )
    block = Table([[hint, _girocode_bild(payload, 26 * mm)]], colWidths=[60 * mm, 28 * mm], hAlign="RIGHT")
    block.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("PADDING", (0, 0), (-1, -1), 2)]))
    return block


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


def _datumszeilen(title: str, document_date: str | None, delivery_date: str | None) -> list[str]:
    """Rechnung: Rechnungs- UND Lieferdatum (§ 14 UStG); Lieferschein: Lieferdatum."""
    delivered = f"Lieferdatum: {_display_date(delivery_date or document_date)}"
    if title == "Lieferschein":
        return [delivered]
    label = "Rechnungsdatum" if title == "Rechnung" else "Datum"
    return [f"{label}: {_display_date(document_date)}", delivered]


def _display_date(document_date: str | None) -> str:
    if document_date:
        try:
            return datetime.strptime(document_date, "%Y-%m-%d").strftime("%d.%m.%Y")
        except ValueError:
            return document_date
    return datetime.today().strftime("%d.%m.%Y")


def _langes_datum(document_date: str | None) -> str:
    """Datum oben rechts wie in der Ordner-Excel: "Mittwoch, 10. Juni 2026"."""
    try:
        day = datetime.strptime(document_date, "%Y-%m-%d") if document_date else datetime.today()
    except ValueError:
        return document_date
    return f"{_WOCHENTAGE[day.weekday()]}, {day.day}. {_MONATE[day.month - 1]} {day.year}"


def _betrag(cents: int) -> str:
    """Betrag wie das Excel-Waehrungsformat: "1.234,56 €"."""
    return f"{cents / 100:,.2f} €".replace(",", "#").replace(".", ",").replace("#", ".")
