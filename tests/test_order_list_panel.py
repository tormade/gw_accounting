"""Bereich "Auftraege" startet mit einer Liste (Plan P3.1)."""

import os

from getraenkeladen_tool.models import Customer, Product
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.order_service import (
    archive_order,
    create_order,
    create_order_delivery_order,
    create_order_invoice,
    list_order_overview,
)


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _seed(session, tmp_path):
    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True)
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add_all([customer, product])
    session.commit()
    ids = {}
    for number, quantity in (("AUF-1", 2), ("AUF-2", 1), ("AUF-3", 3), ("AUF-4", 1)):
        order = create_order(
            session,
            OrderCreate(
                order_number=number,
                customer_id=customer.id,
                order_date="2026-07-01",
                delivery_date=f"2026-07-0{number[-1]}",
                lines=[OrderLineCreate(product_id=product.id, quantity=quantity, deposit_cents=300)],
            ),
        )
        ids[number] = order.id
    create_order_delivery_order(session, ids["AUF-2"], "LS-2", assets={"excel"})
    create_order_delivery_order(session, ids["AUF-3"], "LS-3", assets={"excel"})
    create_order_invoice(session, ids["AUF-3"], "RE-3", assets={"excel"})
    archive_order(session, ids["AUF-4"])
    return ids


def test_overview_filters_by_status_and_hides_archived(session, tmp_path):
    _seed(session, tmp_path)

    assert [row.order_number for row in list_order_overview(session, "alle")] == ["AUF-3", "AUF-2", "AUF-1"]
    assert [row.order_number for row in list_order_overview(session, "offen")] == ["AUF-1"]
    assert [row.order_number for row in list_order_overview(session, "lieferschein")] == ["AUF-2"]
    assert [row.order_number for row in list_order_overview(session, "berechnet")] == ["AUF-3"]


def test_overview_total_includes_deposit(session, tmp_path):
    _seed(session, tmp_path)
    row = next(row for row in list_order_overview(session) if row.order_number == "AUF-1")
    assert row.total_cents == 2 * (1000 + 300)
    assert row.delivered_positions == 1


def test_panel_lists_searches_and_opens(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.order_list_panel import OrderListPanel

    ids = _seed(session, tmp_path)
    panel = OrderListPanel(session_factory=lambda: session)
    panel.set_filter("alle")

    assert panel.table.rowCount() == 3
    assert panel.table.item(0, 5).text() == "Berechnet"

    panel.search_field.setText("AUF-2")
    visible = [row for row in range(panel.table.rowCount()) if not panel.table.isRowHidden(row)]
    assert len(visible) == 1

    opened = []
    panel.order_open_requested.connect(opened.append)
    panel.table.selectRow(visible[0])
    panel.open_selected()
    assert opened == [ids["AUF-2"]]


def test_main_window_orders_area_starts_with_list(tmp_path):
    _app()
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import bootstrap_database, create_session_factory
    from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow

    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    window = MainWindow(session_factory=create_session_factory(config), config=config)

    window.navigation.setCurrentRow(MAIN_TABS.index("Bestellungen"))
    assert window.orders_workspace.currentWidget() is window.order_list_panel

    window.order_list_panel.new_order_button.click()
    assert window.navigation.currentRow() == MAIN_TABS.index("Kunden")


def test_delivery_note_list_shows_return_status_and_offers_return(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_archive_panel import DELIVERY_NOTE_COLUMNS, DocumentArchivePanel

    ids = _seed(session, tmp_path)
    panel = DocumentArchivePanel(session_factory=lambda: session, document_type_filter="Lieferschein")

    assert tuple(panel.document_table.horizontalHeaderItem(c).text() for c in range(6)) == DELIVERY_NOTE_COLUMNS
    rows = {
        panel.document_table.item(row, 1).text(): panel.document_table.item(row, 4).text()
        for row in range(panel.document_table.rowCount())
    }
    assert rows == {"LS-2": "Geliefert", "LS-3": "Berechnet (RE-3)"}

    panel.document_filter.setCurrentIndex(panel.document_filter.findData("return_open"))
    visible = [row for row in range(panel.document_table.rowCount()) if not panel.document_table.isRowHidden(row)]
    assert [panel.document_table.item(row, 1).text() for row in visible] == ["LS-2"]

    requested = []
    panel.return_requested.connect(requested.append)
    panel.document_table.selectRow(visible[0])
    assert panel.return_button.isEnabled() is True
    panel.return_button.click()
    assert requested == [ids["AUF-2"]]

    panel.document_filter.setCurrentIndex(panel.document_filter.findData("all"))
    ls3_row = next(row for row in range(panel.document_table.rowCount()) if panel.document_table.item(row, 1).text() == "LS-3")
    panel.document_table.selectRow(ls3_row)
    assert panel.return_button.isEnabled() is False
