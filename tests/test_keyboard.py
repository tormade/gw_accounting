"""Tastaturbedienung (Plan Q4.3): Strg+F, Strg+N, Strg+S, Esc, Strg+1..6."""

import os

from getraenkeladen_tool.models import Customer, Product
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.order_service import create_order


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


import pytest


@pytest.fixture(autouse=True)
def _close_windows():
    yield
    from PySide6.QtWidgets import QApplication

    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QApplication.processEvents()


def _window(tmp_path):
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import bootstrap_database, create_session_factory
    from getraenkeladen_tool.ui.main_window import MainWindow

    config = AppConfig(base_dir=tmp_path / "app")
    bootstrap_database(config)
    factory = create_session_factory(config)
    db = factory()
    customer = Customer(name="Cafe Taste", folder_path=str(tmp_path / "T"), is_active=True, payment_method="SEPA")
    product = Product(name="Saft", unit="Kiste", standard_price_cents=900, is_active=True)
    db.add_all([customer, product])
    db.commit()
    order = create_order(db, OrderCreate(order_number="AUF-T1", customer_id=customer.id, order_date="2030-07-01",
                                         delivery_date="2030-07-02",
                                         lines=[OrderLineCreate(product_id=product.id, quantity=1)]))
    order_id = order.id
    db.close()
    window = MainWindow(session_factory=factory, config=config)
    window.show()
    return window, order_id


def test_shortcuts_are_installed(tmp_path):
    _app()
    window, _order_id = _window(tmp_path)
    keys = {shortcut.key().toString() for shortcut in window.shortcuts}
    assert {"Ctrl+F", "Ctrl+N", "Ctrl+S", "Ctrl+1", "Ctrl+6"} <= keys
    assert "Esc" not in keys  # Esc bleibt zuerst bei Feldern wie der Kundensuche


def test_ctrl_number_switches_area_and_ctrl_f_focuses_search(tmp_path):
    app = _app()
    from getraenkeladen_tool.ui.main_window import MAIN_TABS

    window, _order_id = _window(tmp_path)
    shortcut = next(s for s in window.shortcuts if s.key().toString() == "Ctrl+3")
    shortcut.activated.emit()
    assert window.navigation.currentRow() == MAIN_TABS.index("Bestellungen")
    assert window.focus_search() is True
    app.processEvents()
    assert window.focusWidget() is window.order_list_panel.search_field


def test_escape_goes_from_editor_to_card_to_list(tmp_path):
    _app()
    window, order_id = _window(tmp_path)
    window.open_order_for_id(order_id)
    window.edit_order(order_id)
    assert window.orders_workspace.currentWidget() is window.order_panel
    assert window.go_back() is True
    assert window.orders_workspace.currentWidget() is window.order_card
    assert window.go_back() is True
    assert window.orders_workspace.currentWidget() is window.order_list_panel
    assert window.go_back() is False


def test_escape_key_reaches_window_only_when_unused(tmp_path):
    _app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window, order_id = _window(tmp_path)
    window.open_order_for_id(order_id)
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert window.orders_workspace.currentWidget() is window.order_list_panel


def test_ctrl_n_in_article_admin_opens_new_form_and_ctrl_s_saves(tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.main_window import MAIN_TABS

    window, _order_id = _window(tmp_path)
    window.navigation.setCurrentRow(MAIN_TABS.index("Verwaltung"))
    window.open_management_section("Artikel")
    window.new_in_current_area()
    panel = window.product_panel
    assert panel.pages.currentWidget() is panel.form_page
    panel.product_name.setText("Tastenwasser")
    panel.price_eur.setText("5,00")
    assert window.save_in_current_editor() is True
    assert panel.pages.currentWidget() is panel.card
    assert panel.card.banner.title_label.text() == "Tastenwasser"


def test_window_title_names_area_and_open_record(tmp_path):
    app = _app()
    from getraenkeladen_tool.ui.main_window import MAIN_TABS

    window, order_id = _window(tmp_path)
    window.navigation.setCurrentRow(MAIN_TABS.index("Rechnungen"))
    app.processEvents()
    assert window.windowTitle() == "Rechnungen – Getränke Winklmeier"
    window.open_order_for_id(order_id)
    app.processEvents()
    assert window.windowTitle() == "Bestellung AUF-T1 – Getränke Winklmeier"
    assert not window.windowIcon().isNull()
