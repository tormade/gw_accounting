import os

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import bootstrap_database, create_session_factory
from getraenkeladen_tool.models import Customer, Document, Order, OrderLine


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _factory_with_data(tmp_path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    session_factory = create_session_factory(config)
    session = session_factory()
    try:
        customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Cafe Nord"))
        session.add(customer)
        session.commit()
        order = Order(
            order_number="B-1",
            customer_id=customer.id,
            order_date="2026-06-21",
            delivery_date="2026-06-22",
        )
        order.lines.append(OrderLine(product_name="Wasser", quantity=3, unit_price_cents=1299, deposit_cents=330))
        session.add(order)
        session.commit()
        session.add(
            Document(
                customer_id=customer.id,
                order_id=order.id,
                document_type="Rechnung",
                document_number="RG-1",
                excel_path=str(tmp_path / "RG-1.xlsx"),
                pdf_path=str(tmp_path / "RG-1.pdf"),
                delivery_date="2026-06-22",
            )
        )
        session.commit()
        order_id = order.id
    finally:
        session.close()
    return session_factory, config, order_id


def test_data_admin_panel_lists_orders_and_documents(tmp_path):
    _app()
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    session_factory, config, _ = _factory_with_data(tmp_path)
    panel = DataAdminPanel(session_factory=session_factory, config=config)
    panel.refresh()

    assert panel.order_table.rowCount() == 1
    assert panel.order_table.item(0, 0).text() == "B-1"
    assert panel.document_table.rowCount() == 1
    assert panel.document_table.item(0, 1).text() == "RG-1"
    # DB-Pfad wird sichtbar gemacht
    from PySide6.QtWidgets import QLabel

    label_texts = " ".join(label.text() for label in panel.findChildren(QLabel))
    assert str(config.database_path) in label_texts


def test_data_admin_panel_delete_buttons_start_disabled(tmp_path):
    _app()
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    session_factory, config, _ = _factory_with_data(tmp_path)
    panel = DataAdminPanel(session_factory=session_factory, config=config)
    panel.refresh()

    assert panel.delete_order_button.isEnabled() is False
    assert panel.delete_document_button.isEnabled() is False

    panel.order_table.selectRow(0)
    assert panel.delete_order_button.isEnabled() is True


def test_data_admin_panel_deleting_order_removes_row(tmp_path):
    _app()
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    session_factory, config, _ = _factory_with_data(tmp_path)
    panel = DataAdminPanel(session_factory=session_factory, config=config)
    panel.refresh()
    panel.order_table.selectRow(0)

    order_id = panel._selected_id(panel.order_table, panel.order_ids_by_row)
    from getraenkeladen_tool.services import data_admin_service

    session = session_factory()
    try:
        assert data_admin_service.delete_order(session, order_id) is True
    finally:
        session.close()

    panel.refresh()
    assert panel.order_table.rowCount() == 0
    # Beleg der Bestellung ist mitgeloescht
    assert panel.document_table.rowCount() == 0


def test_data_admin_panel_back_button_emits_back_requested():
    _app()
    from unittest.mock import Mock
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    panel = DataAdminPanel(session_factory=None, config=None)
    spy = Mock()
    panel.back_requested.connect(spy)

    panel.back_button.click()

    spy.assert_called_once()


def test_full_reset_buttons_use_the_stronger_critical_role():
    # Bedienbarkeits-Audit 2026-09-02, Punkt B.6: die zwei Aktionen, die alles
    # auf einmal unwiderruflich loeschen, sollen kraeftiger auffallen als das
    # normale role="danger" (z. B. "Ausgewaehlte Bestellung loeschen").
    _app()
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    panel = DataAdminPanel(session_factory=None, config=None)

    assert panel.reset_transactions_button.property("role") == "critical"
    assert panel.reset_all_button.property("role") == "critical"
    assert panel.delete_order_button.property("role") == "danger"
    assert panel.delete_document_button.property("role") == "danger"


def test_backup_now_writes_zip_with_customer_folders_and_remembers_target(tmp_path, monkeypatch):
    # Plan R5: Sicherung auf Knopfdruck, z. B. auf einen USB-Stick.
    _app()
    import zipfile

    from getraenkeladen_tool.services.settings_service import set_storage_root
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    session_factory, config, _ = _factory_with_data(tmp_path)
    session = session_factory()
    set_storage_root(session, tmp_path)
    session.close()
    (tmp_path / "Kunden" / "Cafe Nord").mkdir(parents=True)
    (tmp_path / "Kunden" / "Cafe Nord" / "RG-1.pdf").write_bytes(b"%PDF")
    panel = DataAdminPanel(session_factory=session_factory, config=config)
    panel.refresh()
    monkeypatch.setattr(panel, "ask_backup_target", lambda start: tmp_path / "Stick")
    panel.include_customer_folders_box.setChecked(True)

    panel.backup_now()

    archives = list((tmp_path / "Stick").glob("Sicherung_Getraenke_*.zip"))
    assert len(archives) == 1
    with zipfile.ZipFile(archives[0]) as bundle:
        assert "Kunden/Cafe Nord/RG-1.pdf" in bundle.namelist()
    assert "Letzte Sicherung" in panel.backup_status_label.text()
    seen = []
    monkeypatch.setattr(panel, "ask_backup_target", lambda start: seen.append(start))
    panel.backup_now()
    assert seen == [tmp_path / "Stick"]


def test_restore_asks_twice_then_restores_and_requests_restart(tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.services.backup_service import create_manual_backup
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    session_factory, config, _ = _factory_with_data(tmp_path)
    archive = create_manual_backup(config.database_path, tmp_path / "Stick")
    session = session_factory()
    session.add(Customer(name="Später angelegt", folder_path=str(tmp_path / "x")))
    session.commit()
    session.close()
    panel = DataAdminPanel(session_factory=session_factory, config=config)
    restarts = []
    monkeypatch.setattr(panel, "ask_backup_source", lambda: archive)
    monkeypatch.setattr(panel, "_confirm", lambda title, message: True)
    monkeypatch.setattr(panel, "request_restart", lambda safety_copy: restarts.append(safety_copy.exists()))

    panel.restore_from_backup()

    session = session_factory()
    names = [customer.name for customer in session.query(Customer).all()]
    session.close()
    assert names == ["Cafe Nord"]
    assert restarts == [True]
