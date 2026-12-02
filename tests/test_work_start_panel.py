from pathlib import Path

from conftest import breiten_nur_mit_echter_schrift


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_work_start_does_not_open_a_customer_while_typing_a_unique_match():
    _app()
    from getraenkeladen_tool.ui.work_start_panel import WorkStartPanel

    panel = WorkStartPanel(session_factory=None)
    panel.customer_select.set_items([("Cafe Nord", 1, "München")])
    selected_customer_ids = []
    panel.customer_selected.connect(selected_customer_ids.append)

    panel.customer_select.set_search_text("Nord")

    assert panel.customer_select.current_value() is None
    assert selected_customer_ids == []

    panel.customer_select.select_first_visible_item()

    assert selected_customer_ids == [1]


def test_work_start_panel_shows_customer_search_and_open_returns_tasks():
    source = Path("src/getraenkeladen_tool/ui/work_start_panel.py").read_text(encoding="utf-8")

    assert "class WorkStartPanel" in source
    assert "customer_search_requested = Signal()" in source
    assert "customer_selected = Signal(int)" in source
    assert "return_selected = Signal(int)" in source
    assert "Bestellung aufnehmen" in source
    assert 'SearchableSelect("Kundenname eingeben' in source
    assert "begriffe.LIEFERSCHEINE_OHNE_RECHNUNG" in source
    assert "Alle Lieferscheine sind berechnet." in source
    assert "Bitte erst Kunden importieren oder unter Verwaltung anlegen." in source
    assert "list_active_customers" in source
    assert "list_open_delivery_returns" in source


def test_work_start_panel_uses_compact_task_panels_without_card_stretch():
    source = Path("src/getraenkeladen_tool/ui/work_start_panel.py").read_text(encoding="utf-8")

    assert "WorkspaceCard" not in source
    assert 'work_column.setObjectName("workStartColumn")' in source
    assert "work_column.setMaximumWidth(980)" not in source
    assert 'panel.setObjectName("workTaskPanel")' in source
    assert "panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)" in source
    assert "self.work_flow = QBoxLayout(QBoxLayout.Direction.TopToBottom)" in source
    assert "QGridLayout" not in source
    assert "self.customer_select.setMinimumWidth" not in source
    assert "self.returns_table.setMinimumWidth(320)" in source
    assert "self.open_return_button.setVisible(bool(items))" in source
    assert 'self.customer_search_button.setObjectName("secondaryActionButton")' in source
    assert 'QPushButton("Alle Kunden öffnen")' in source


def test_main_window_opens_work_start_as_first_arbeiten_screen():
    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "from .work_start_panel import WorkStartPanel" in source
    assert "self.work_start_panel = WorkStartPanel(session_factory=session_factory)" in source
    assert "self.delivery_workspace = AdaptiveStack()" in source
    assert 'tabs.addTab(self.work_start_panel, "Start")' not in source
    assert "self.work_start_panel.customer_search_requested.connect(self.open_customer_folder_tab)" in source
    assert "self.work_start_panel.customer_selected.connect(self.open_customer_focus)" in source
    assert "self.work_start_panel.return_selected.connect(self.open_return_for_order)" in source
    assert "self.return_invoice_panel = ReturnInvoicePanel(" in source
    assert 'tabs.addTab(self.return_invoice_panel, "Rücklauf")' not in source
    assert "def open_return_for_order" in source
    assert "self.return_invoice_panel.select_order(order_id)" in source


def test_return_invoice_panel_uses_return_language():
    source = Path("src/getraenkeladen_tool/ui/document_workflow_panel.py").read_text(encoding="utf-8")

    assert "class ReturnInvoicePanel(InvoicePanel)" in source
    assert "back_requested = Signal()" in source
    assert "show_work_overview_button = True" in source
    assert "Zurück zur Übersicht" in source
    assert "page_title = begriffe.RUECKLAUF_ABRECHNEN" in source
    assert "create_both_button_text = begriffe.RECHNUNG_ERSTELLEN" in source


def test_overview_shows_today_and_tiles_lead_to_filtered_lists(tmp_path):
    import os
    from datetime import date, timedelta

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import bootstrap_database, create_session_factory
    from getraenkeladen_tool.models import Customer, Product
    from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
    from getraenkeladen_tool.services.order_service import create_order
    from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow

    today = date.today().isoformat()
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    factory = create_session_factory(config)
    db = factory()
    due = Customer(name="Anruf Kunde", folder_path=str(tmp_path / "a"), is_active=True,
                   next_contact_date=(date.today() - timedelta(days=2)).isoformat(), phone="089 1")
    later = Customer(name="Spaeter Kunde", folder_path=str(tmp_path / "b"), is_active=True,
                     next_contact_date=(date.today() + timedelta(days=5)).isoformat())
    product = Product(name="Saft", unit="Kiste", standard_price_cents=900, is_active=True)
    db.add_all([due, later, product])
    db.commit()
    order = create_order(db, OrderCreate(order_number="AUF-HEUTE", customer_id=later.id, order_date=today,
                                         delivery_date=today, lines=[OrderLineCreate(product_id=product.id, quantity=1)]))
    order_id = order.id
    db.close()

    window = MainWindow(session_factory=factory, config=config)
    panel = window.work_start_panel
    panel.refresh()

    assert panel.today_deliveries_table.rowCount() == 1
    assert panel.today_deliveries_table.item(0, 0).text() == "Spaeter Kunde"
    assert [panel.today_contacts_table.item(r, 0).text() for r in range(panel.today_contacts_table.rowCount())] == ["Anruf Kunde"]

    opened = []
    panel.order_selected.disconnect()
    panel.order_selected.connect(opened.append)
    panel._emit_row_id(panel.today_deliveries_table, 0, panel.order_selected)
    assert opened == [order_id]

    panel.metric_orders.clicked.emit()
    assert window.orders_workspace.currentWidget() is window.order_list_panel
    assert window.order_list_panel.current_filter() == "offen"

    panel.metric_returns.clicked.emit()
    assert window.navigation.currentRow() == MAIN_TABS.index("Lieferscheine")
    assert window.delivery_notes_panel.document_filter.currentData() == "return_open"


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@breiten_nur_mit_echter_schrift
def test_overview_uses_two_columns_on_wide_windows_and_one_on_narrow():
    """Pruefung 2026-11-14: Die Uebersicht nutzte auf Full-HD nur die halbe Breite."""
    from PySide6.QtWidgets import QBoxLayout

    from getraenkeladen_tool.ui.work_start_panel import WorkStartPanel

    _app()
    panel = WorkStartPanel()
    panel.resize(1600, 900)
    panel.show()
    assert panel.work_flow.direction() == QBoxLayout.Direction.LeftToRight
    assert panel.today_deliveries_table.width() > 300

    panel.resize(900, 900)
    _app().processEvents()
    assert panel.work_flow.direction() == QBoxLayout.Direction.TopToBottom
    panel.close()


def test_open_invoice_tile_names_the_overdue_part(session):
    from getraenkeladen_tool.models import Customer, Document, OpenItem
    from getraenkeladen_tool.services.report_service import record_payment
    from getraenkeladen_tool.services.workload_service import get_workload_summary
    from getraenkeladen_tool.ui.work_start_panel import WorkStartPanel

    _app()
    customer = Customer(name="Cafe Zahl", folder_path="Kunden/Zahl", is_active=True)
    session.add(customer)
    session.flush()
    for number, amount, due in (("RE-1", 10000, "2026-01-01"), ("RE-2", 5000, "2999-01-01"), ("RE-3", 2000, None)):
        document = Document(customer_id=customer.id, document_type="Rechnung", document_number=number,
                            excel_path="a", pdf_path="b")
        session.add(document)
        session.flush()
        session.add(OpenItem(document_id=document.id, customer_name="Cafe Zahl", document_number=number,
                             amount_cents=amount, payment_method="Ueberweisung", status="offen", due_date=due))
    session.commit()
    overdue_item = session.query(OpenItem).filter_by(document_number="RE-1").one()
    record_payment(session, overdue_item.id, 3000, "2026-07-01", "Bar")

    summary = get_workload_summary(session)
    assert summary.open_invoice_amount_cents == 14000
    assert (summary.overdue_invoices, summary.overdue_invoice_amount_cents) == (1, 7000)

    panel = WorkStartPanel(session_factory=lambda: session)
    assert panel.metric_invoices.hint_label.text() == "davon 70,00 € überfällig"
    assert not panel.metric_invoices.hint_label.isHidden()
    assert panel.metric_orders.hint_label.isHidden()
