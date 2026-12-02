"""Liste als Excel (Odoo: Export der Listenansicht, Dolibarr: Export der Liste).

Exportiert wird, was die Liste gerade zeigt - Filter und Sortierung bleiben -
mit echten Zahlen, Betraegen und Daten statt Text, damit Excel rechnen kann.
"""

import os
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

from getraenkeladen_tool.kern.regeln.betrag import anzeige_betrag_cents
from getraenkeladen_tool.models import Customer
from getraenkeladen_tool.services.list_export_service import write_list_workbook


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_display_amounts_are_read_back():
    assert anzeige_betrag_cents("1.234,56 €") == 123456
    assert anzeige_betrag_cents("−3,90 €") == -390
    assert anzeige_betrag_cents("12,00 EUR") == 1200
    assert anzeige_betrag_cents("Cafe") is None


def test_workbook_has_typed_cells_header_and_filter(tmp_path: Path):
    path = write_list_workbook(
        tmp_path / "Listen" / "Rechnungen.xlsx",
        "Rechnungen",
        ["Nummer", "Datum", "Menge", "Betrag", "Kunde"],
        [["RE-1", "16.10.2026", "3", "1.234,56 €", "Cafe Nord"], ["RE-2", "", "–", "−3,90 €", "Bäckerei"]],
    )
    sheet = load_workbook(path).active
    assert sheet.title == "Rechnungen"
    assert [cell.value for cell in sheet[1]] == ["Nummer", "Datum", "Menge", "Betrag", "Kunde"]
    assert sheet["A1"].font.bold
    assert sheet.freeze_panes == "A2"
    assert sheet.auto_filter.ref == "A1:E3"
    assert sheet["B2"].value == datetime(2026, 10, 16) and sheet["B2"].number_format == "DD.MM.YYYY"
    assert sheet["C2"].value == 3
    assert sheet["D2"].value == 1234.56 and "€" in sheet["D2"].number_format
    assert sheet["D3"].value == -3.9
    assert sheet["B3"].value is None and sheet["C3"].value == "–"
    assert sheet["A2"].value == "RE-1"


def test_customer_list_exports_visible_rows_in_shown_order(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.components import list_export
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    for name in ("Zeller Hof", "Adler Wirt", "Bäckerei Süd"):
        session.add(Customer(name=name, folder_path=str(tmp_path / name), is_active=True))
    session.commit()
    panel = CustomerPanel(session_factory=lambda: session)
    panel.refresh_customers()
    opened = []
    monkeypatch.setattr(list_export, "open_in_file_manager", lambda path: opened.append(Path(path)) or True)
    monkeypatch.setattr(list_export, "export_folder", lambda: tmp_path / "Listen")
    table = panel.customers_table
    for row in range(table.rowCount()):
        if table.item(row, 0).text() == "Zeller Hof":
            table.setRowHidden(row, True)

    panel.export_list_button.click()

    assert len(opened) == 1 and opened[0].parent == tmp_path / "Listen"
    assert opened[0].name.startswith("Kunden_") and opened[0].suffix == ".xlsx"
    sheet = load_workbook(opened[0]).active
    names = [sheet.cell(row=row, column=1).value for row in range(2, sheet.max_row + 1)]
    assert names == [table.item(row, 0).text() for row in range(table.rowCount()) if not table.isRowHidden(row)]
    assert "Zeller Hof" not in names and len(names) == 2


def test_all_main_lists_have_the_export_button(session):
    _app()
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel
    from getraenkeladen_tool.ui.document_archive_panel import DocumentArchivePanel
    from getraenkeladen_tool.ui.order_list_panel import OrderListPanel
    from getraenkeladen_tool.ui.product_panel import ProductPanel
    from getraenkeladen_tool.ui.report_panel import ReportPanel

    factory = lambda: session  # noqa: E731
    for panel in (
        CustomerPanel(session_factory=factory),
        ProductPanel(session_factory=factory),
        OrderListPanel(session_factory=factory),
        ReportPanel(session_factory=factory),
        DocumentArchivePanel(session_factory=factory),
    ):
        assert panel.export_list_button.text() == "Liste als Excel"
