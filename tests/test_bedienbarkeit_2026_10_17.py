"""Befunde aus dem Bedienbarkeits-Test vom 17.10.2026 (docs/bedienbarkeit-test-2026-10-17.md).

Eine etwa 60-jaehrige Person ohne IT-Erfahrung soll das ganze Programm nutzen
koennen. Jeder Test hier haelt einen dort gefundenen Stolperstein fest.
"""

import os

import pytest

from getraenkeladen_tool.models import Customer, Product


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from getraenkeladen_tool.app import create_app

    return create_app()


def test_a3_question_buttons_are_german():
    _app()
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox()
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    texts = {box.button(QMessageBox.StandardButton.Yes).text().replace("&", ""), box.button(QMessageBox.StandardButton.No).text().replace("&", "")}
    assert texts == {"Ja", "Nein"}


def test_a2_long_unbreakable_text_does_not_blow_up_the_page_width():
    # Nach "Jetzt sichern" stand ein langer Pfad auf der Seite; die Seitenraender
    # wuchsen mit der Breite mit, bis die Seite 1,5 Mio. Pixel breit und leer war.
    app = _app()
    from PySide6.QtWidgets import QLabel, QScrollArea

    from getraenkeladen_tool.ui.layouts import ContentSurface

    area = QScrollArea()
    area.setWidgetResizable(True)
    surface = ContentSurface()
    label = QLabel("Letzte Sicherung: " + "/sehr/langer/pfad" * 120)
    surface.layout.addWidget(label)
    area.setWidget(surface)
    area.resize(1100, 700)
    area.show()
    for _ in range(30):
        app.processEvents()
    label.setText("Letzte Sicherung: " + "x" * 400)
    for _ in range(30):
        app.processEvents()
    assert surface.width() < 10_000
    area.resize(2200, 700)
    for _ in range(30):
        app.processEvents()
    assert surface.width() < 10_000
    area.close()


def test_a2_backup_status_shows_file_name_not_the_whole_path(tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import bootstrap_database, create_session_factory
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    factory = create_session_factory(config)
    panel = DataAdminPanel(session_factory=factory, config=config)
    target = tmp_path / "ein" / "sehr" / "tief" / "verschachtelter" / "USB-STICK"
    monkeypatch.setattr(panel, "ask_backup_target", lambda start: target)
    panel.include_customer_folders_box.setChecked(False)
    panel.backup_now()
    text = panel.backup_status_label.text()
    assert "Sicherung_Getraenke_" in text and "USB-STICK" in text
    assert str(tmp_path) not in text
    assert str(tmp_path) not in panel.status_label.text()


def _window_with_open_order(session, tmp_path):
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import create_session_factory
    from getraenkeladen_tool.ui.main_window import MainWindow

    _app()
    customer = Customer(name="Neumair Gisela", folder_path=str(tmp_path / "Kunden" / "Neumair"), is_active=True)
    product = Product(name="Paulaner Spezi 20x0,5", unit="Kiste", standard_price_cents=1880, default_deposit_cents=310, is_active=True)
    session.add_all([customer, product])
    session.commit()
    window = MainWindow(session_factory=create_session_factory(AppConfig(base_dir=tmp_path)))
    window.resize(1366, 768)
    window.show()
    window.open_new_order_for_customer(customer.id)
    return window, product


def _click_sidebar(window, label):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    item = window.navigation.findItems(label, Qt.MatchFlag.MatchExactly)[0]
    rect = window.navigation.visualItemRect(item)
    QTest.mouseClick(window.navigation.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center())


def test_a1_sidebar_asks_before_dropping_an_unsaved_order(session, tmp_path, monkeypatch):
    from getraenkeladen_tool.ui.main_window import MAIN_TABS

    window, _product = _window_with_open_order(session, tmp_path)
    monkeypatch.setattr(window.order_panel, "has_unsaved_order_changes", lambda: True)
    asked = []
    monkeypatch.setattr(window.order_panel, "ask_unsaved_changes", lambda subject: asked.append(subject) or "cancel")

    _click_sidebar(window, "Übersicht")

    assert asked, "Die Seitenleiste muss vor dem Verwerfen fragen"
    assert window.navigation.currentRow() == MAIN_TABS.index("Bestellungen")
    assert window.orders_workspace.currentWidget() is window.order_panel

    # Auch ein erneuter Klick auf "Bestellungen" (fuehrt zur Liste) fragt.
    asked.clear()
    _click_sidebar(window, "Bestellungen")
    assert asked and window.orders_workspace.currentWidget() is window.order_panel

    monkeypatch.setattr(window.order_panel, "ask_unsaved_changes", lambda subject: "discard")
    _click_sidebar(window, "Übersicht")
    assert window.navigation.currentRow() == MAIN_TABS.index("Übersicht")
    window.close()


def test_a1_sidebar_does_not_ask_without_changes(session, tmp_path, monkeypatch):
    from getraenkeladen_tool.ui.main_window import MAIN_TABS

    window, _product = _window_with_open_order(session, tmp_path)
    monkeypatch.setattr(window.order_panel, "has_unsaved_order_changes", lambda: False)
    monkeypatch.setattr(window.order_panel, "ask_unsaved_changes", lambda subject: pytest.fail("ohne Aenderung nicht fragen"))
    _click_sidebar(window, "Übersicht")
    assert window.navigation.currentRow() == MAIN_TABS.index("Übersicht")
    window.close()


def test_a4_search_ignores_umlaut_spelling_and_word_order():
    from getraenkeladen_tool.ui.components.search import passt

    assert passt("muller anita", "Müller Anita")
    assert passt("Mueller", "Müller Anita")
    assert passt("anita müller", "Müller Anita")
    assert passt("boehm", "Böhm Getränke")
    assert passt("Lindenstr Unterschleissheim", "Neumair Gisela", "Lindenstr. 1b, 85716 Unterschleißheim")
    assert not passt("muller karl", "Müller Anita")
    assert passt("", "egal")


def test_a4_customer_search_finds_mueller_without_umlaut():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelectItem, filter_searchable_items

    items = [SearchableSelectItem("Müller Anita", 1, "St.-Benedikt-Str 1, 85716 Unterschleißheim"), SearchableSelectItem("Mühlhuber", 2, "")]
    assert [item.value for item in filter_searchable_items(items, "muller anita")] == [1]
    assert [item.value for item in filter_searchable_items(items, "Unterschleissheim muller")] == [1]


def test_a4_list_filters_use_the_same_tolerant_search(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel
    from getraenkeladen_tool.ui.product_panel import ProductPanel

    session.add_all([
        Customer(name="Müller Anita", folder_path="Kunden/Müller Anita", address="Hauptstr. 1, 85406 Zolling", is_active=True),
        Customer(name="Bäckerei Süd", folder_path="Kunden/Bäckerei Süd", is_active=True),
        Product(name="Löwenbräu Hell 20x0,5", unit="Kiste", standard_price_cents=1500, is_active=True),
    ])
    session.commit()
    customers = CustomerPanel(session_factory=lambda: session)
    customers.refresh_customers()
    customers.search_field.setText("muller zolling")
    visible = [customers.customers_table.item(r, 0).text() for r in range(customers.customers_table.rowCount()) if not customers.customers_table.isRowHidden(r)]
    assert visible == ["Müller Anita"]
    products = ProductPanel(session_factory=lambda: session)
    products.refresh_products()
    products.search_field.setText("loewenbrau")
    visible = [products.products_table.item(r, 0).text() for r in range(products.products_table.rowCount()) if not products.products_table.isRowHidden(r)]
    assert visible == ["Löwenbräu Hell 20x0,5"]


def test_a5_position_without_quantity_is_not_added(session):
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    product = Product(name="Adelholzener Extra still 12x0,5 PET", unit="Kiste", standard_price_cents=790, default_deposit_cents=330, is_active=True)
    session.add(product)
    session.commit()
    panel = OrderPanel(session_factory=lambda: session)
    panel.refresh_master_data()
    panel.product_select.select_value(product.id)
    panel.quantity.setValue(0)

    panel.add_order_line()

    assert panel.order_lines_table.rowCount() == 0
    assert "Menge" in panel.status_label.text()
    assert panel.product_select.current_value() == product.id  # Auswahl bleibt, nur Menge fehlt


def test_a6_new_customer_gets_a_folder_proposal_and_can_be_saved(session):
    _app()
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    panel = CustomerPanel(session_factory=lambda: session)
    panel.new_customer()
    panel.customer_name.setText("Gasthaus Zur Linde / Saal")
    panel.address.setText("Dorfstraße 3, 85406 Zolling")

    panel.save_customer()

    customer = session.query(Customer).filter_by(name="Gasthaus Zur Linde / Saal").one()
    assert customer.folder_path == "Kunden/Gasthaus Zur Linde - Saal"


def _order_for(session, tmp_path, delivery_notes="Rückgebäude", phone="089 310 6808"):
    from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
    from getraenkeladen_tool.services.order_service import create_order

    customer = Customer(name="Neumair Gisela", folder_path=str(tmp_path / "Kunden" / "Neumair"), is_active=True,
                        address="Lindenstr. 1b, 85716 Unterschleißheim", delivery_notes=delivery_notes, phone=phone)
    product = Product(name="Paulaner Spezi 20x0,5", unit="Kiste", standard_price_cents=1880, default_deposit_cents=310, is_active=True)
    session.add_all([customer, product])
    session.commit()
    return create_order(
        session,
        OrderCreate(order_number="AUF-1", customer_id=customer.id, order_date="2026-10-17", delivery_date="2026-10-17",
                    lines=[OrderLineCreate(product_id=product.id, quantity=3)]),
    )


def test_a7_customer_remarks_do_not_land_on_the_customer_paper_by_themselves(session, tmp_path):
    # Die "Lieferhinweise" kommen aus den Bemerkungen der Lieferkunden-Liste und
    # enthalten auch interne Notizen ("meldet sich ..."). Sie gehoeren auf die
    # Ladeliste fuer den Fahrer, nicht ungefragt auf den Lieferschein des Kunden.
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel, InvoicePanel

    order = _order_for(session, tmp_path, delivery_notes="meldet sich, Rückgebäude")
    panel = DeliveryNotePanel(session_factory=lambda: session)
    panel.select_order(order.id)
    assert panel.document_note.text() == ""
    # B11: kein veralteter Satz mehr ("danach Excel oder PDF erstellen")
    assert "Excel oder PDF" not in panel.status_label.text()
    # Die Rechnung bekommt den Lieferhinweis nicht als Zahlungshinweis.
    invoice_panel = InvoicePanel(session_factory=lambda: session)
    invoice_panel.select_order(order.id)
    assert invoice_panel.document_note.text() == ""


def test_a7_loading_list_shows_hint_and_phone_for_the_driver(session, tmp_path):
    from pypdf import PdfReader

    from getraenkeladen_tool.services.daily_print_service import build_daily_print
    from getraenkeladen_tool.services.order_service import create_order_delivery_order

    order = _order_for(session, tmp_path)
    create_order_delivery_order(session, order.id, "LS-1", assets=set())
    path = build_daily_print(session, "2026-10-17", tmp_path / "Tagesdruck")
    with PdfReader(path) as reader:
        first_page = reader.pages[0].extract_text()
    assert "Rückgebäude" in first_page
    assert "089 310 6808" in first_page


def test_a8_partially_paid_without_any_payment_is_repaired(tmp_path):
    import sqlite3

    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import bootstrap_database

    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    connection = sqlite3.connect(config.database_path)
    connection.execute("INSERT INTO customers (name, folder_path, is_active) VALUES ('A', 'a', 1)")
    connection.execute("INSERT INTO documents (customer_id, document_type, document_number, excel_path, pdf_path, delivery_fee_enabled, delivery_fee_cents, number_released) VALUES (1, 'Rechnung', 'RE-1', '', '', 0, 0, 0), (1, 'Rechnung', 'RE-2', '', '', 0, 0, 0)")
    connection.execute("INSERT INTO open_items (document_id, customer_name, document_number, amount_cents, payment_method, status, write_off_cents) VALUES (1, 'A', 'RE-1', 15140, '', 'teilbezahlt', 0), (2, 'A', 'RE-2', 1000, '', 'teilbezahlt', 0)")
    connection.execute("INSERT INTO payments (open_item_id, amount_cents, payment_date, created_at) VALUES (2, 500, '2026-10-01', '2026-10-01T10:00')")
    connection.execute("UPDATE schema_version SET version = 12")
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    statuses = dict(connection.execute("SELECT document_number, status FROM open_items"))
    connection.close()
    assert statuses == {"RE-1": "offen", "RE-2": "teilbezahlt"}


def test_b1_after_creating_the_new_document_card_opens_with_a_print_hint(session, tmp_path, monkeypatch):
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import create_session_factory
    from getraenkeladen_tool.services.order_service import create_order_delivery_order
    from getraenkeladen_tool.ui.components import message_bar
    from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow

    _app()
    order = _order_for(session, tmp_path)
    note = create_order_delivery_order(session, order.id, "LS-1", assets=set())
    window = MainWindow(session_factory=create_session_factory(AppConfig(base_dir=tmp_path)))
    shown = []
    monkeypatch.setattr(window.message_bar, "show_message", lambda text, kind="ok": shown.append(text))

    window.open_created_document(note.id)

    assert window.navigation.currentRow() == MAIN_TABS.index("Lieferscheine")
    assert window.delivery_workspace.currentWidget() is window.delivery_note_card
    assert any("„Drucken“" in text for text in shown)
    # Der Druck-Knopf heisst so, wie die Person ihn sucht.
    labels = [button.text() for button in window.delivery_note_card.findChildren(__import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton)]
    assert "Drucken" in labels and "PDF" in labels  # Druckfassung und abgelegte PDF
    assert message_bar.AUTO_HIDE_MS >= 6000  # Erfolgsmeldung lange genug zum Lesen
    window.close()


def test_b1_return_invoice_and_dialogs_open_the_created_document():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")
    assert "self.return_invoice_panel.document_created.connect(self.open_created_document)" in source
    assert "self._document_created(active_dialog, document_id)" in source


def test_b3_order_card_highlights_the_next_step(session, tmp_path):
    _app()
    from getraenkeladen_tool.services.order_service import create_order_delivery_order
    from getraenkeladen_tool.ui.cards.order_card import OrderCard

    order = _order_for(session, tmp_path)
    order_id = order.id
    card = OrderCard(session_factory=lambda: session)
    card.load(order_id)
    assert card.action_bar.button("delivery_note").property("role") == "primary"
    assert card.action_bar.button("edit").property("role") == "secondary"

    create_order_delivery_order(session, order_id, "LS-1", assets=set())
    card.load(order_id)
    assert card.action_bar.button("invoice").text() == "Rücklauf abrechnen"
    assert card.action_bar.button("invoice").property("role") == "primary"
    assert card.action_bar.button("delivery_note").property("role") == "secondary"


def test_b5_new_customer_button_on_the_customer_page(session, tmp_path):
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import create_session_factory
    from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow
    from getraenkeladen_tool.ui.management_home_panel import MANAGEMENT_ROUTES

    _app()
    window = MainWindow(session_factory=create_session_factory(AppConfig(base_dir=tmp_path)))
    window.go_to_main_tab(MAIN_TABS.index("Kunden"))
    assert window.customer_folder_panel.new_customer_button.text() == "Neuer Kunde"

    window.customer_folder_panel.new_customer_button.click()

    assert window.management_workspace.currentWidget() is window.customer_panel
    assert window.customer_panel.pages.currentWidget() is window.customer_panel.form_page
    assert window.customer_panel.form_title.text() == "Neuer Kunde"
    assert window.customer_panel.back_button.text() == "Zurück zu den Kunden"
    titles = {route: (title, subtitle) for route, title, subtitle in MANAGEMENT_ROUTES}
    assert "anlegen" in (titles["Kunden"][0] + titles["Kunden"][1]).lower()
    window.close()


def test_b6_phone_and_payment_method_are_in_the_main_form(session):
    _app()
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    panel = CustomerPanel(session_factory=lambda: session)
    panel.new_customer()
    assert panel.additional_details_content.isHidden()
    assert not panel.additional_details_content.isAncestorOf(panel.phone)
    assert not panel.additional_details_content.isAncestorOf(panel.payment_method)


def test_b7_opening_an_entry_scrolls_to_it_and_only_one_quantity_label(session, monkeypatch):
    app = _app()
    from PySide6.QtWidgets import QFormLayout, QLabel, QScrollArea

    from getraenkeladen_tool.ui import order_panel as order_panel_module
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    panel = OrderPanel(session_factory=lambda: session)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(panel)
    area.resize(1100, 500)
    area.show()
    app.processEvents()
    scrolled = []
    monkeypatch.setattr(order_panel_module, "_scroll_into_view", lambda widget: scrolled.append(widget))

    panel.add_product_toggle.click()
    app.processEvents()
    assert scrolled and scrolled[-1] is panel.add_product_content

    panel.deposit_return_toggle.click()
    app.processEvents()
    assert scrolled[-1] is panel.deposit_return_content
    assert not panel.add_product_toggle.isChecked(), "Artikel-Eingabe schliesst, wenn Pfand erfasst wird"
    labels = [label.text() for label in panel.deposit_return_content.findChildren(QLabel)]
    assert "Menge" not in labels and "Kisten zurück" in labels
    area.close()


def test_b9_new_order_from_the_list_asks_for_the_customer_with_an_empty_search(session, tmp_path):
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import create_session_factory
    from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow

    _app()
    order = _order_for(session, tmp_path)
    window = MainWindow(session_factory=create_session_factory(AppConfig(base_dir=tmp_path)))
    window.open_customer_focus(order.customer_id)
    window.order_list_panel.new_order_requested.emit()

    panel = window.customer_folder_panel
    assert window.navigation.currentRow() == MAIN_TABS.index("Kunden")
    assert panel.customer_select.search_input.text() == ""
    assert "Neue Bestellung" in panel.banner.title_label.text()
    window.close()


def test_b10_help_answers_print_and_new_customer_and_explains_terms():
    from getraenkeladen_tool.ui.main_window import GENERAL_HELP_TEXT

    assert "„Drucken“" in GENERAL_HELP_TEXT and "Briefbogenpapier" in GENERAL_HELP_TEXT
    assert "Neuer Kunde" in GENERAL_HELP_TEXT
    for term in ("Rücklauf", "ausbuchen", "Stornieren"):
        assert term in GENERAL_HELP_TEXT


def test_b12_overdue_calls_are_marked(session, tmp_path):
    _app()
    from datetime import date, timedelta

    from getraenkeladen_tool.ui.work_start_panel import WorkStartPanel

    overdue = (date.today() - timedelta(days=9)).isoformat()
    session.add_all([
        Customer(name="Küfner Johanna", folder_path="Kunden/Küfner", is_active=True, next_contact_date=overdue),
        Customer(name="Neumair Gisela", folder_path="Kunden/Neumair", is_active=True, next_contact_date=date.today().isoformat()),
    ])
    session.commit()
    panel = WorkStartPanel(session_factory=lambda: session)
    panel.refresh()
    table = panel.today_contacts_table
    cells = {table.item(row, 0).text(): table.item(row, 2) for row in range(table.rowCount())}
    assert cells["Neumair Gisela"].text() == "heute"
    assert cells["Küfner Johanna"].text().startswith("seit ")
    assert cells["Küfner Johanna"].foreground().color().name() == "#98211f"
