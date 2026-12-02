"""Feinschliff nach der Oberflaechen-Pruefung 2026-11-14 (Optik und Bedienung)."""

import pytest


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _order_of(bar) -> list[str]:
    layout = bar.layout()
    names = []
    for index in range(layout.count()):
        widget = layout.itemAt(index).widget()
        names.append(getattr(widget, "key", "|"))
    return names


def test_action_bar_groups_buttons_with_separators_and_keeps_danger_last():
    from getraenkeladen_tool.ui.components.action_bar import ActionBar

    _app()
    bar = ActionBar()
    bar.add_action("pay", "Zahlung erfassen", role="primary")
    bar.add_action("delete", "Löschen", role="danger")
    bar.add_separator()
    bar.add_action("print", "Drucken")
    bar.add_separator()

    assert _order_of(bar) == ["pay", "|", "print", "|", "delete"]


def test_invoice_card_separates_payment_output_and_destructive_actions():
    from getraenkeladen_tool.ui.cards.document_cards import InvoiceCard

    _app()
    card = InvoiceCard()

    assert _order_of(card.action_bar) == [
        "payment", "paid", "|", "print", "pdf", "mail", "excel", "order", "|", "delete_payment", "cancel",
    ]


def test_payment_dialog_names_invoice_customer_and_open_amount(monkeypatch):
    from PySide6.QtWidgets import QDialog, QLabel

    from getraenkeladen_tool.ui import invoice_dialogs

    _app()
    seen: dict = {}

    def fake_exec(dialog):
        seen["texts"] = [label.text() for label in dialog.findChildren(QLabel)]
        seen["width"] = dialog.minimumWidth()
        return 0

    monkeypatch.setattr(QDialog, "exec", fake_exec)

    assert invoice_dialogs.ask_payment(None, "RE-7", 27674, customer_name="Gasthof Zur Linde") is None
    assert "Zahlung zu Rechnung RE-7" in seen["texts"]
    assert any("Gasthof Zur Linde" in text and "276,74 €" in text for text in seen["texts"])
    assert seen["width"] >= 420


def test_management_tiles_show_icon_title_and_description_separately():
    from PySide6.QtWidgets import QLabel, QPushButton

    from getraenkeladen_tool.ui.management_home_panel import MANAGEMENT_ROUTES, ManagementHomePanel

    _app()
    panel = ManagementHomePanel()
    tiles = {button.property("routeId"): button for button in panel.findChildren(QPushButton)}

    assert set(tiles) == {route_id for route_id, _title, _subtitle in MANAGEMENT_ROUTES}
    for route_id, title, subtitle in MANAGEMENT_ROUTES:
        tile = tiles[route_id]
        assert tile.findChild(QLabel, "managementRouteTitle").text() == title
        assert tile.findChild(QLabel, "managementRouteSubtitle").text() == subtitle
        assert tile.accessibleName() == title
        icon_label = tile.findChild(QLabel, "managementRouteIcon")
        assert icon_label is not None and not icon_label.pixmap().isNull()


def test_backup_has_its_own_tile_apart_from_deleting_data(session, tmp_path):
    """Pruefung 2026-11-14: Die Sicherung lag hinter der roten Kachel "Datenbank & Zuruecksetzen"."""
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.ui.main_window import MainWindow
    from getraenkeladen_tool.ui.management_home_panel import MANAGEMENT_ROUTES

    _app()
    routes = {route_id: title for route_id, title, _subtitle in MANAGEMENT_ROUTES}
    assert "Sicherung" in routes
    assert "Sicherung" not in routes["Datenbank"]

    window = MainWindow(session_factory=lambda: session, config=AppConfig(base_dir=tmp_path))
    admin = window.data_admin_panel
    try:
        window.open_management_section("Sicherung")
        assert window.management_workspace.currentWidget() is admin
        assert not admin.backup_now_button.isHidden() and not admin.backup_card.isHidden()
        assert admin.orders_card.isHidden() and admin.danger_card.isHidden()
        assert "Sicherung" in admin.page_header.headline_label.text()

        window.open_management_section("Datenbank")
        assert admin.backup_card.isHidden() and admin.mehrplatz_card.isHidden()
        assert not admin.orders_card.isHidden() and not admin.danger_card.isHidden()
        assert "löschen" in admin.page_header.headline_label.text().lower()

        # "Sicherung faellig" auf der Uebersicht fuehrt zur Sicherung, nicht zum Loeschen.
        window.open_clarify_target("backup", -1)
        assert not admin.backup_card.isHidden() and admin.danger_card.isHidden()
    finally:
        window.close()


def test_lists_do_not_repeat_the_row_count_below_the_footer(session):
    """Die Anzahl steht schon in der Fusszeile der Liste ("22 Bestellungen · Summe ...")."""
    from getraenkeladen_tool.ui.document_archive_panel import DocumentArchivePanel
    from getraenkeladen_tool.ui.order_list_panel import OrderListPanel

    _app()
    orders = OrderListPanel(session_factory=lambda: session)
    orders.refresh()
    assert "Bestellungen" not in orders.status_label.text()

    notes = DocumentArchivePanel(session_factory=lambda: session, document_type_filter="Lieferschein")
    notes.refresh_archive()
    assert "Lieferscheine" not in notes.status_label.text()


def test_metric_tiles_keep_their_content_at_the_top():
    """Eine Kachel mit Zusatzzeile darf die Nachbarkacheln nicht auseinanderziehen."""
    from getraenkeladen_tool.ui.layouts import MetricTile

    _app()
    tile = MetricTile("Offene Bestellungen", "3")
    tile.resize(300, 160)
    tile.show()
    _app().processEvents()

    assert tile.value_label.geometry().top() - tile.label.geometry().bottom() < 24
    tile.close()


def test_keyboard_shortcuts_are_visible_in_tooltips_and_help(session):
    """Pruefung 2026-11-14: Die Kuerzel gab es, aber nichts wies darauf hin."""
    from getraenkeladen_tool.ui.main_window import GENERAL_HELP_TEXT, MAIN_TABS, MainWindow

    _app()
    window = MainWindow(session_factory=lambda: session)
    try:
        for index, label in enumerate(MAIN_TABS):
            assert f"Strg+{index + 1}" in window.navigation.item(index).toolTip()
            assert label in window.navigation.item(index).toolTip()
        assert "Strg+F" in window.order_list_panel.search_field.toolTip()
        assert "Strg+F" in window.customer_folder_panel.customer_select.search_input.toolTip()
        assert "Strg+N" in window.customer_folder_panel.new_order_button.toolTip()
        assert "Strg+S" in window.program_settings_panel.save_button.toolTip()
        assert "Esc" in window.order_panel.back_button.toolTip()
        # Der Hinweis ueberlebt das Sperren/Entsperren der Bestellung.
        window.order_panel.update_document_action_state()
        assert "Strg+S" in window.order_panel.save_order_button.toolTip()
        for keys in ("Strg+F", "Strg+N", "Strg+S", "Strg+1", "Esc"):
            assert keys in GENERAL_HELP_TEXT
    finally:
        window.close()


def test_ctrl_s_saves_the_settings_page(session, monkeypatch):
    from getraenkeladen_tool.ui.main_window import MainWindow

    _app()
    window = MainWindow(session_factory=lambda: session)
    try:
        window.show()
        window.go_to_main_tab(5)
        window.open_management_section("Einstellungen")
        saved: list[bool] = []
        monkeypatch.setattr(window.program_settings_panel, "save", lambda: saved.append(True))

        assert window.save_in_current_editor() is True
        assert saved == [True]
    finally:
        window.close()


def _open_order(session, number: str = "AUF-1"):
    from getraenkeladen_tool.models import Customer, Product
    from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
    from getraenkeladen_tool.services.order_service import create_order

    customer = Customer(name="Gasthof Zähler", folder_path="Kunden/Zaehler", is_active=True)
    water = Product(name="Wasser", unit="Kiste", standard_price_cents=690, default_deposit_cents=330)
    session.add_all([customer, water])
    session.flush()
    return create_order(
        session,
        OrderCreate(
            order_number=number,
            customer_id=customer.id,
            order_date="2026-11-01",
            delivery_date="2026-11-01",
            lines=[OrderLineCreate(product_id=water.id, product_name="Wasser", quantity=1, unit_price_cents=690, deposit_cents=330)],
        ),
    )


def test_sidebar_shows_icons_and_counters_for_open_work(session):
    """Seitenleiste: Symbol je Bereich, Zaehler nur dort, wo etwas zu tun ist."""
    from getraenkeladen_tool.models import Document, OpenItem
    from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow

    _app()
    order = _open_order(session)
    document = Document(customer_id=order.customer_id, document_type="Rechnung", document_number="RE-1",
                        excel_path="a", pdf_path="b")
    session.add(document)
    session.flush()
    session.add(OpenItem(document_id=document.id, customer_name="Gasthof Zähler", document_number="RE-1",
                         amount_cents=1000, payment_method="Ueberweisung", status="offen", due_date="2026-01-01"))
    session.commit()

    window = MainWindow(session_factory=lambda: session)
    try:
        window.refresh_sidebar_counts()
        navigation = window.navigation
        for index, label in enumerate(MAIN_TABS):
            assert navigation.item(index).text() == label  # Text bleibt der reine Bereichsname
            assert not navigation.item(index).icon().isNull()
        assert navigation.badge(MAIN_TABS.index("Bestellungen")) == ("1", "neutral")
        assert navigation.badge(MAIN_TABS.index("Rechnungen")) == ("1", "kritisch")
        assert navigation.badge(MAIN_TABS.index("Lieferscheine")) == ("", "neutral")
        assert navigation.badge(MAIN_TABS.index("Kunden")) == ("", "neutral")
        assert "1 überfällig" in navigation.item(MAIN_TABS.index("Rechnungen")).toolTip()
    finally:
        window.close()


def test_article_search_list_opens_only_when_typing_or_focused():
    """Die Artikelliste stand immer offen und kostete rund 200 px Hoehe."""
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    _app()
    always = SearchableSelect("Kunde suchen")
    always.set_items([("Wasser", 1), ("Weißbier", 2)])
    assert always._is_expanded()

    compact = SearchableSelect("Artikel suchen", expand_on_typing=True)
    compact.set_items([("Wasser", 1), ("Weißbier", 2)])
    assert not compact._is_expanded()
    assert compact.visible_labels() == ["Wasser", "Weißbier"]  # gefuellt, nur eingeklappt

    compact.search_input.setText("Wei")
    assert compact._is_expanded()
    assert compact.visible_labels() == ["Weißbier"]

    compact.search_input.setText("")
    assert not compact._is_expanded()

    compact.show_all()
    assert compact._is_expanded()


def test_order_form_uses_the_compact_article_search():
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    _app()
    panel = OrderPanel()
    assert panel.product_select.expand_on_typing is True
    assert panel.customer_select.expand_on_typing is False


def test_day_lists_live_under_evaluations_not_on_the_invoice_page(session):
    """Tageslieferungen und Kontaktliste zum Stichtag gehoeren zu den Auswertungen."""
    from getraenkeladen_tool.ui.main_window import MainWindow

    _app()
    window = MainWindow(session_factory=lambda: session)
    try:
        invoices = window.open_items_panel
        assert not hasattr(invoices, "secondary_lists_toggle")
        assert not invoices.isAncestorOf(invoices.deliveries_table)
        assert window.evaluation_panel.isAncestorOf(invoices.deliveries_table)
        assert window.evaluation_panel.isAncestorOf(invoices.contacts_table)
        assert window.evaluation_panel.isAncestorOf(invoices.target_date)
    finally:
        window.close()


@pytest.mark.stilwechsel
def test_admin_lists_fit_150_percent_scaling_even_with_very_large_font():
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel
    from getraenkeladen_tool.ui.layouts import SIDEBAR_WIDTH
    from getraenkeladen_tool.ui.product_panel import ProductPanel
    from getraenkeladen_tool.ui.theme import stylesheet_for_scale

    app = _app()
    before = app.styleSheet()
    try:
        app.setStyleSheet(stylesheet_for_scale(1.3))
        for panel_class in (CustomerPanel, ProductPanel):
            panel = panel_class(session_factory=None)
            assert panel.minimumSizeHint().width() <= 1280 - SIDEBAR_WIDTH, panel_class.__name__
    finally:
        app.setStyleSheet(before)
