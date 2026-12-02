"""Belegnummer ohne doppeltes Kuerzel.

Die Nummern tragen ihr Kuerzel selbst ("RE-20261203-1", "LS-..."). Die Vorlage
schrieb davor noch "Re. Nr." bzw. "LS Nr." - auf dem Beleg stand das Kuerzel
doppelt, in der Excel-Vorlage sogar "Re. Nr." auf jedem Lieferschein. Das Etikett
heisst jetzt fuer alle Belege nur "Nr.".
"""

from pathlib import Path

from openpyxl import Workbook, load_workbook
from pypdf import PdfReader

from getraenkeladen_tool.services.excel_service import TEMPLATE_PATH, build_delivery_note_workbook, build_invoice_workbook
from getraenkeladen_tool.services.pdf_service import build_document_pdf

LINES = [{"name": "Apfelschorle", "quantity": 4, "unit_price_cents": 1499}]


def _pdf_text(path: Path) -> str:
    return "".join(page.extract_text() for page in PdfReader(path).pages)


def test_pdf_zeigt_das_kuerzel_nur_einmal(tmp_path: Path):
    for title, number in (("Rechnung", "RE-20261203-1"), ("Lieferschein", "LS-20261203-1"), ("Gutschrift", "GS-20261203-1")):
        path = tmp_path / f"{number}.pdf"
        build_document_pdf(path, title, "Cafe Nord", number, LINES, document_date="2026-12-03")
        text = _pdf_text(path)
        assert "Re. Nr." not in text and "LS Nr." not in text, title
        assert "Nr." in text and number in text, title


def test_excel_vorlage_hat_nur_nr_als_etikett():
    assert load_workbook(TEMPLATE_PATH).active["E8"].value == "Nr."


def test_excel_beleg_schreibt_nr_auch_in_alte_kundendateien(tmp_path: Path):
    # Kundendateien aus dem Ordner (Vorlage fuer den naechsten Beleg) tragen noch "Re. Nr.".
    old = tmp_path / "alt.xlsx"
    workbook = load_workbook(TEMPLATE_PATH)
    workbook.active["E8"] = "Re. Nr."
    workbook.save(old)

    delivery = tmp_path / "LS-1.xlsx"
    build_delivery_note_workbook(
        output_path=delivery, customer_name="Cafe Nord", document_number="LS-1", document_date="2026-12-03",
        line_items=LINES, source_workbook_path=old,
    )
    invoice = tmp_path / "RE-1.xlsx"
    build_invoice_workbook(
        invoice, "Cafe Nord", "RE-1", LINES, document_date="2026-12-03", source_workbook_path=old,
    )
    for path, number in ((delivery, "LS-1"), (invoice, "RE-1")):
        sheet = load_workbook(path).active
        assert sheet["E8"].value == "Nr."
        assert sheet["F8"].value == number


def test_einlesen_erkennt_das_neue_etikett(tmp_path: Path):
    from getraenkeladen_tool.services.automation_service import _document_number_from_cells
    from getraenkeladen_tool.services.onboarding_service import _find_document_number

    assert _document_number_from_cells([("Rechnung", None, None, None, "Nr.", "2471")]) == "2471"
    assert _document_number_from_cells([("Re. Nr.", "2470")]) == "2470"

    workbook = Workbook()
    sheet = workbook.active
    sheet["E8"] = "Nr."
    sheet["F8"] = "2471"
    assert _find_document_number(sheet) == "2471"
