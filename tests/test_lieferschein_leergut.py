"""Lieferschein: Pfandstufen unten vorgedruckt, Anzahl traegt der Fahrer ein.

Wunsch Thomas 2026-11-08 mit Bild der bisherigen Ordner-Excel:
"- 3,10 EUR / - 4,50 EUR / - 1,50 EUR", darunter Leerzeilen, dann "Ihre Pfand Rückgabe".
"""

from pathlib import Path

from openpyxl import load_workbook
from pypdf import PdfReader

from getraenkeladen_tool.kern.regeln.leergut import lieferschein_leergutzeilen
from getraenkeladen_tool.services.excel_service import build_delivery_note_workbook, build_invoice_workbook
from getraenkeladen_tool.services.pdf_service import build_document_pdf

LINES = [{"name": "Helles 20x0,5", "quantity": 8, "unit_price_cents": 1890, "deposit_cents": 310}]
STUFEN = (310, 450, 150)


def test_rule_prints_every_stage_and_puts_known_returns_into_their_row():
    zeilen = lieferschein_leergutzeilen([450, 15], STUFEN)
    assert zeilen == [(None, 310), (0, 450), (None, 150), (1, 15)]
    # Platz reicht nicht: vorgedruckte Stufen fallen zuerst weg, Rueckgaben nie.
    assert lieferschein_leergutzeilen([15, 20], STUFEN, max_zeilen=3) == [(None, 310), (0, 15), (1, 20)]


def _pdf_text(path: Path) -> str:
    with PdfReader(path) as reader:
        return "\n".join(page.extract_text() for page in reader.pages)


def test_delivery_note_pdf_shows_the_deposit_stages_for_the_driver(tmp_path):
    target = tmp_path / "ls.pdf"
    build_document_pdf(target, "Lieferschein", "Gasthof Zur Linde", "LS-1", LINES, deposit_returns=[],
                       document_date="2026-11-08", deposit_stages=STUFEN)
    text = _pdf_text(target)
    stellen = [text.index(betrag) for betrag in ("-3,10 €", "-4,50 €", "-1,50 €")]
    assert stellen == sorted(stellen), "Reihenfolge wie vorgegeben"
    assert "Pfandrückgabe" in text


def test_known_return_fills_its_stage_row(tmp_path):
    target = tmp_path / "ls.pdf"
    build_document_pdf(target, "Lieferschein", "Gasthof Zur Linde", "LS-1", LINES,
                       deposit_returns=[{"name": "Kiste 3,10", "quantity": 12, "deposit_cents": 310}],
                       document_date="2026-11-08", deposit_stages=STUFEN)
    text = _pdf_text(target)
    assert text.count("-3,10 €") == 1  # keine doppelte Zeile fuer 3,10
    assert "-37,20 €" in text
    assert "-4,50 €" in text and "-1,50 €" in text


def test_invoice_pdf_prints_the_stages_too(tmp_path):
    # Christiane (30.11.2026): Auch auf der Rechnung stehen die Pfandsaetze vorgedruckt.
    target = tmp_path / "re.pdf"
    build_document_pdf(target, "Rechnung", "Gasthof Zur Linde", "RE-1", LINES, deposit_returns=[],
                       document_date="2026-11-08", deposit_stages=STUFEN)
    assert "-4,50 €" in _pdf_text(target)


def test_invoice_pdf_without_stages_lists_only_actual_returns(tmp_path):
    target = tmp_path / "re.pdf"
    build_document_pdf(target, "Rechnung", "Gasthof Zur Linde", "RE-1", LINES, deposit_returns=[],
                       document_date="2026-11-08")
    assert "-4,50 €" not in _pdf_text(target)


def test_delivery_note_excel_prints_the_stages_like_the_folder_excel(tmp_path):
    target = tmp_path / "ls.xlsx"
    build_delivery_note_workbook(target, "Gasthof Zur Linde", "LS-1", LINES, document_date="2026-11-08",
                                 deposit_returns=[{"name": "Kiste 4,50", "quantity": 2, "deposit_cents": 450}],
                                 deposit_stages=STUFEN)
    sheet = load_workbook(target).active
    rows = [(sheet.cell(row=row, column=1).value, sheet.cell(row=row, column=3).value) for row in range(34, 40)]
    assert rows[:3] == [(None, -3.1), (2, -4.5), (None, -1.5)]
    assert rows[3:] == [(None, None), (None, None), (None, None)]


def test_invoice_excel_keeps_only_actual_returns(tmp_path):
    target = tmp_path / "re.xlsx"
    build_invoice_workbook(target, "Gasthof Zur Linde", "RE-1", LINES, document_date="2026-11-08", deposit_returns=[])
    sheet = load_workbook(target).active
    assert all(sheet.cell(row=row, column=3).value is None for row in range(34, 40))
