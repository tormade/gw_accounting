from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from conftest import breiten_nur_mit_echter_schrift


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_order_panel_exposes_searchable_selects_and_back_navigation():
    from getraenkeladen_tool.ui.order_panel import OrderPanel
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    _app()
    panel = OrderPanel(session_factory=None)

    assert isinstance(panel.customer_select, SearchableSelect)
    assert isinstance(panel.product_select, SearchableSelect)
    assert panel.back_button.text() == "Zurück"
    assert panel.order_editor_widget.objectName() == "orderEditorWorkspace"
    assert panel.order_footer.objectName() == "pageFooter"
    assert panel.assortment_table.isVisible() is False
    assert panel.order_total_label.objectName() == "totalAmount"
    assert panel.order_lines_table.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu


def test_order_panel_prefills_lines_from_customer_assortment_when_started_from_customer_folder(session):
    _app()
    from getraenkeladen_tool.models import Customer, CustomerAssortmentItem, Product
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Cafe Nord", folder_path="/tmp/Cafe Nord", address="Markt 1", is_active=True)
    water = Product(
        name="Adelholzener Wasser 12x0,7",
        unit="Kiste",
        standard_price_cents=890,
        default_deposit_cents=330,
        is_active=True,
    )
    spezi = Product(
        name="Paulaner Spezi 20x0,5",
        unit="Kiste",
        standard_price_cents=1490,
        default_deposit_cents=310,
        is_active=True,
    )
    session.add_all([customer, water, spezi])
    session.flush()
    session.add_all(
        [
            CustomerAssortmentItem(
                customer_id=customer.id,
                product_id=water.id,
                source_product_name=water.name,
                last_quantity=4,
                last_unit_price_cents=890,
                last_deposit_cents=330,
                sort_order=1,
                price_decision="zentraler_preis",
            ),
            CustomerAssortmentItem(
                customer_id=customer.id,
                product_id=spezi.id,
                source_product_name=spezi.name,
                last_quantity=2,
                last_unit_price_cents=1490,
                last_deposit_cents=310,
                sort_order=2,
                price_decision="zentraler_preis",
            ),
        ]
    )
    session.commit()
    session_factory = lambda: session

    panel = OrderPanel(session_factory=session_factory)
    panel.open_new_order_for_customer(customer.id)

    assert panel.customer_select.current_value() == customer.id
    assert panel.assortment_table.rowCount() == 2
    assert panel.assortment_table.item(0, 0).text() == water.name
    assert panel.assortment_table.item(0, 1).text() == "4"
    assert panel.order_lines_table.rowCount() == 2
    assert panel.order_lines_table.item(0, 0).text() == water.name
    assert panel.order_lines_table.item(0, 1).text() == "4"
    assert panel.order_lines_table.item(1, 0).text() == spezi.name
    assert panel.order_lines_table.item(1, 1).text() == "2"
    assert "letzten Mengen" in panel.status_label.text()
    panel.close_order_dialog()


def test_order_panel_prefills_customer_assortment_when_customer_is_selected_in_empty_order(session):
    _app()
    from getraenkeladen_tool.models import Customer, CustomerAssortmentItem, Product
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Cafe Nord", folder_path="/tmp/Cafe Nord", address="Markt 1", is_active=True)
    water = Product(
        name="Adelholzener Wasser 12x0,7",
        unit="Kiste",
        standard_price_cents=890,
        default_deposit_cents=330,
        is_active=True,
    )
    spezi = Product(
        name="Paulaner Spezi 20x0,5",
        unit="Kiste",
        standard_price_cents=1490,
        default_deposit_cents=310,
        is_active=True,
    )
    session.add_all([customer, water, spezi])
    session.flush()
    session.add_all(
        [
            CustomerAssortmentItem(
                customer_id=customer.id,
                product_id=water.id,
                source_product_name=water.name,
                last_quantity=4,
                last_unit_price_cents=890,
                last_deposit_cents=330,
                sort_order=1,
                price_decision="zentraler_preis",
            ),
            CustomerAssortmentItem(
                customer_id=customer.id,
                product_id=spezi.id,
                source_product_name=spezi.name,
                last_quantity=0,
                last_unit_price_cents=1490,
                last_deposit_cents=310,
                sort_order=2,
                price_decision="zentraler_preis",
            ),
        ]
    )
    session.commit()

    panel = OrderPanel(session_factory=lambda: session)
    panel.reset_order_form()
    panel.customer_select.select_value(customer.id)

    assert panel.order_lines_table.rowCount() == 2
    assert panel.order_lines_table.item(0, 0).text() == water.name
    assert panel.order_lines_table.item(0, 1).text() == "4"
    assert panel.order_lines_table.item(1, 0).text() == spezi.name
    assert panel.order_lines_table.item(1, 1).text() == "0"


def test_order_panel_confirms_direct_invoice_before_emitting_signal():
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    _app()
    panel = OrderPanel(session_factory=None)
    panel.current_order_id = 7
    emitted = []
    panel.invoice_requested.connect(emitted.append)

    panel.confirm_instant_invoice = lambda: False
    panel.request_invoice_for_selected_order()
    assert emitted == []

    panel.confirm_instant_invoice = lambda: True
    panel.request_invoice_for_selected_order()
    assert emitted == [7]


def test_order_panel_prefills_zero_quantity_assortment_lines_as_empty_order_placeholders(session):
    _app()
    from getraenkeladen_tool.models import Customer, CustomerAssortmentItem, Product
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Cafe Nord", folder_path="/tmp/Cafe Nord", address="Markt 1", is_active=True)
    water = Product(
        name="Adelholzener Wasser 12x0,7",
        unit="Kiste",
        standard_price_cents=890,
        default_deposit_cents=330,
        is_active=True,
    )
    spezi = Product(
        name="Paulaner Spezi 20x0,5",
        unit="Kiste",
        standard_price_cents=1490,
        default_deposit_cents=310,
        is_active=True,
    )
    session.add_all([customer, water, spezi])
    session.flush()
    session.add_all(
        [
            CustomerAssortmentItem(
                customer_id=customer.id,
                product_id=water.id,
                source_product_name=water.name,
                last_quantity=0,
                last_unit_price_cents=890,
                last_deposit_cents=330,
                sort_order=1,
                price_decision="zentraler_preis",
            ),
            CustomerAssortmentItem(
                customer_id=customer.id,
                product_id=spezi.id,
                source_product_name=spezi.name,
                last_quantity=2,
                last_unit_price_cents=1490,
                last_deposit_cents=310,
                sort_order=2,
                price_decision="zentraler_preis",
            ),
        ]
    )
    session.commit()

    panel = OrderPanel(session_factory=lambda: session)
    panel.open_new_order_for_customer(customer.id)

    assert panel.order_lines_table.rowCount() == 2
    assert panel.order_lines_table.item(0, 0).text() == water.name
    assert panel.order_lines_table.item(0, 1).text() == "0"
    assert panel.order_lines_table.item(1, 0).text() == spezi.name
    assert panel.order_lines_table.item(1, 1).text() == "2"
    assert "Positionen aus den letzten Mengen" in panel.status_label.text()
    panel.close_order_dialog()


def test_order_panel_product_picker_shows_customer_recommendations_before_all_products(session):
    _app()
    from getraenkeladen_tool.models import Customer, CustomerAssortmentItem, Product
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Cafe Nord", folder_path="/tmp/Cafe Nord", address="Markt 1", is_active=True)
    water = Product(
        name="Wasser 12x0,7",
        unit="Kiste",
        standard_price_cents=1299,
        default_deposit_cents=330,
        is_active=True,
    )
    spezi = Product(
        name="Spezi 20x0,5",
        unit="Kiste",
        standard_price_cents=1490,
        default_deposit_cents=310,
        is_active=True,
    )
    session.add_all([customer, water, spezi])
    session.flush()
    session.add(
        CustomerAssortmentItem(
            customer_id=customer.id,
            product_id=water.id,
            source_product_name=water.name,
            last_quantity=4,
            last_unit_price_cents=1299,
            last_deposit_cents=330,
            sort_order=1,
            price_decision="zentraler_preis",
        )
    )
    session.commit()

    panel = OrderPanel(session_factory=lambda: session)
    panel.customer_select.select_value(customer.id)

    assert panel.product_select.visible_labels() == [
        "Empfohlen für diesen Kunden",
        "Wasser 12x0,7",
        "Alle Artikel",
        "Spezi 20x0,5",
    ]


def test_order_panel_prefills_from_latest_order_when_customer_has_no_assortment(session):
    _app()
    from getraenkeladen_tool.models import Customer, Order, OrderLine, Product
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Cafe Nord", folder_path="/tmp/Cafe Nord", address="Markt 1", is_active=True)
    water = Product(
        name="Adelholzener Wasser 12x0,7",
        unit="Kiste",
        standard_price_cents=890,
        default_deposit_cents=330,
        is_active=True,
    )
    spezi = Product(
        name="Paulaner Spezi 20x0,5",
        unit="Kiste",
        standard_price_cents=1490,
        default_deposit_cents=310,
        is_active=True,
    )
    session.add_all([customer, water, spezi])
    session.flush()
    session.add(
        Order(
            order_number="ALT-1",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-01",
            status="geplant",
            lines=[
                OrderLine(
                    product_id=water.id,
                    product_name=water.name,
                    quantity=4,
                    unit_price_cents=890,
                    deposit_cents=330,
                ),
                OrderLine(
                    product_id=spezi.id,
                    product_name=spezi.name,
                    quantity=2,
                    unit_price_cents=1490,
                    deposit_cents=310,
                ),
            ],
        )
    )
    session.commit()

    panel = OrderPanel(session_factory=lambda: session)
    panel.open_new_order_for_customer(customer.id)

    assert panel.customer_select.current_value() == customer.id
    assert panel.assortment_table.rowCount() == 2
    assert panel.assortment_table.item(0, 0).text() == water.name
    assert panel.assortment_table.item(0, 1).text() == "4"
    assert panel.order_lines_table.rowCount() == 2
    assert panel.order_lines_table.item(0, 0).text() == water.name
    assert panel.order_lines_table.item(0, 1).text() == "4"
    assert panel.order_lines_table.item(1, 0).text() == spezi.name
    assert panel.order_lines_table.item(1, 1).text() == "2"
    assert "letzter Bestellung" in panel.status_label.text()
    panel.close_order_dialog()


def test_order_panel_skips_unresolved_assortment_items_when_prefilling_from_customer_folder(session):
    _app()
    from getraenkeladen_tool.models import Customer, CustomerAssortmentItem, Product
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Cafe Nord", folder_path="/tmp/Cafe Nord", is_active=True)
    water = Product(
        name="Adelholzener Wasser 12x0,7",
        unit="Kiste",
        standard_price_cents=890,
        default_deposit_cents=330,
        is_active=True,
    )
    session.add_all([customer, water])
    session.flush()
    session.add_all(
        [
            CustomerAssortmentItem(
                customer_id=customer.id,
                product_id=water.id,
                source_product_name=water.name,
                last_quantity=4,
                last_unit_price_cents=890,
                last_deposit_cents=330,
                sort_order=1,
            ),
            CustomerAssortmentItem(
                customer_id=customer.id,
                product_id=None,
                source_product_name="Unbekannte Limo 20x0,5",
                last_quantity=3,
                last_unit_price_cents=1090,
                last_deposit_cents=310,
                sort_order=2,
            ),
        ]
    )
    session.commit()
    session_factory = lambda: session

    panel = OrderPanel(session_factory=session_factory)
    panel.open_new_order_for_customer(customer.id)

    assert panel.order_lines_table.rowCount() == 1
    assert panel.order_lines_table.item(0, 0).text() == water.name
    assert "Ungeklärte Artikel wurden ausgelassen." in panel.status_label.text()
    panel.close_order_dialog()


def test_order_panel_skips_open_price_mismatches_when_prefilling_from_customer_folder(session):
    _app()
    from getraenkeladen_tool.models import Customer, CustomerAssortmentItem, Product
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Cafe Nord", folder_path="/tmp/Cafe Nord", is_active=True)
    water = Product(
        name="Adelholzener Wasser 12x0,7",
        unit="Kiste",
        standard_price_cents=890,
        default_deposit_cents=330,
        is_active=True,
    )
    frucade = Product(
        name="Frucade Colamix 20x0,5",
        unit="Kiste",
        standard_price_cents=1190,
        default_deposit_cents=310,
        is_active=True,
    )
    session.add_all([customer, water, frucade])
    session.flush()
    session.add_all(
        [
            CustomerAssortmentItem(
                customer_id=customer.id,
                product_id=water.id,
                source_product_name=water.name,
                last_quantity=4,
                last_unit_price_cents=890,
                last_deposit_cents=330,
                sort_order=1,
                price_decision="zentraler_preis",
            ),
            CustomerAssortmentItem(
                customer_id=customer.id,
                product_id=frucade.id,
                source_product_name=frucade.name,
                last_quantity=3,
                last_unit_price_cents=1048,
                last_deposit_cents=310,
                sort_order=2,
                price_decision="offen",
            ),
        ]
    )
    session.commit()

    panel = OrderPanel(session_factory=lambda: session)
    panel.open_new_order_for_customer(customer.id)

    assert panel.order_lines_table.rowCount() == 1
    assert panel.order_lines_table.item(0, 0).text() == water.name
    assert "Preisabweichungen wurden ausgelassen." in panel.status_label.text()
    panel.close_order_dialog()


def test_document_workflow_panels_expose_expected_controls_and_logic():
    from types import SimpleNamespace

    from getraenkeladen_tool.schemas import DocumentLineItem
    from getraenkeladen_tool.ui.deposit_return_presets import DEPOSIT_RETURN_PRESETS
    from getraenkeladen_tool.ui.document_workflow_logic import (
        DOCUMENT_LINE_COLUMNS,
        DocumentCreationRequest,
        build_creation_summary,
        created_asset_label,
        created_asset_result,
    )
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel, InvoicePanel
    from getraenkeladen_tool.ui.order_panel_logic import format_automation_warnings
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    _app()
    assert DEPOSIT_RETURN_PRESETS == (
        ("Pfand 1,50 EUR", 150),
        ("Pfand 3,10 EUR", 310),
        ("Pfand 4,50 EUR", 450),
    )
    assert DOCUMENT_LINE_COLUMNS == ("Artikel", "Menge", "Preis je Stück €", "Pfand je Stück €", "Summe €", "Vermerk")
    assert created_asset_label(set()) == "ohne Dateien"
    assert created_asset_label({"excel", "pdf"}) == "Excel + PDF"
    assert created_asset_label({"pdf"}) == "PDF"
    assert "Excel:" in created_asset_result("Excel + PDF", Path("a.xlsx"), Path("a.pdf"))
    assert "PDF:" in created_asset_result("Excel + PDF", Path("a.xlsx"), Path("a.pdf"))

    delivery_panel = DeliveryNotePanel(session_factory=None)
    invoice_panel = InvoicePanel(session_factory=None)
    assert isinstance(delivery_panel.order_select, SearchableSelect)
    assert delivery_panel.create_both_button.text() == "Lieferschein erstellen"
    assert invoice_panel.create_both_button.text() == "Rechnung erstellen"
    assert delivery_panel.delivery_fee_checkbox.text() == "Lieferpauschale berechnen"
    assert delivery_panel.remove_line_button.text() == "Markierten Artikel entfernen"
    assert delivery_panel.more_output_box.isCheckable() is True
    assert not hasattr(delivery_panel, "document_tabs")

    summary = build_creation_summary(
        "Rechnung",
        DocumentCreationRequest(
            order_id=1,
            document_number="RE-2026-000001",
            line_items=(
                DocumentLineItem(name="Wasser", quantity=2, unit_price_cents=1000, deposit_cents=330),
                DocumentLineItem(name="Stockwerk", quantity=1, unit_price_cents=200, is_surcharge=True),
            ),
            deposit_returns=(),
            delivery_fee_enabled=False,
            note=None,
            assets=frozenset({"pdf"}),
        ),
        "Café Nord",
    )
    assert "1 Positionen mit Menge" in summary
    assert "28,60 €" in summary

    warning_text = format_automation_warnings(
        [
            SimpleNamespace(severity="error", message="Nummer fehlt"),
            SimpleNamespace(severity="warning", message="Menge ungewöhnlich"),
            SimpleNamespace(severity="info", message="Hinweis"),
        ]
    )
    assert "Blocker:" in warning_text
    assert "Warnungen:" in warning_text
    assert "Hinweise:" in warning_text


def test_order_panel_document_actions_use_loaded_order_when_table_selection_is_empty():
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    panel = OrderPanel(session_factory=None)
    emitted_delivery_order_ids = []
    emitted_invoice_order_ids = []
    panel.current_order_id = 42
    panel.orders_table.clearSelection()
    panel.confirm_instant_invoice = lambda: True
    panel.delivery_note_requested.connect(emitted_delivery_order_ids.append)
    panel.invoice_requested.connect(emitted_invoice_order_ids.append)

    panel.request_delivery_note_for_selected_order()
    panel.request_invoice_for_selected_order()

    assert emitted_delivery_order_ids == [42]
    assert emitted_invoice_order_ids == [42]


def test_order_panel_reselects_saved_order_after_refresh_even_when_old_row_was_selected(session):
    _app()
    from getraenkeladen_tool.models import Customer, Order
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Cafe Nord", folder_path="/tmp/Cafe Nord", is_active=True)
    session.add(customer)
    session.flush()
    old_order = Order(
        order_number="AUF-1010",
        customer_id=customer.id,
        order_date="2026-06-23",
        delivery_date="2026-06-23",
        status="geplant",
    )
    saved_order = Order(
        order_number="1237",
        customer_id=customer.id,
        order_date="2026-07-05",
        delivery_date="2026-07-05",
        status="lieferauftrag_erstellt",
    )
    session.add_all([old_order, saved_order])
    session.flush()
    saved_order_id = saved_order.id
    session.commit()

    panel = OrderPanel(session_factory=lambda: session)
    panel.orders_table.setCurrentCell(0, 0)
    panel.current_order_id = saved_order_id

    panel.refresh_orders()

    selected_order_number = panel.orders_table.item(panel.orders_table.currentRow(), 0).text()
    assert selected_order_number == "1237"


def test_order_panel_clears_product_picker_after_adding_line_for_next_mouse_selection(session):
    _app()
    from getraenkeladen_tool.models import Product
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    product = Product(
        name="Wasser 12x0,7",
        unit="Kiste",
        standard_price_cents=1299,
        default_deposit_cents=330,
        is_active=True,
    )
    session.add(product)
    session.commit()

    panel = OrderPanel(session_factory=lambda: session)
    panel.product_select.select_value(product.id)
    panel.quantity.setValue(2)

    panel.add_order_line()

    assert panel.order_lines_table.rowCount() == 1
    assert panel.product_select.current_value() is None
    assert panel.product_select.search_input.text() == ""
    # Kompakte Artikelsuche: nach dem Hinzufuegen eingeklappt, ein Klick ins Feld oeffnet sie wieder.
    assert panel.product_select.result_list.maximumHeight() == 0
    panel.product_select.show_all()
    assert panel.product_select.result_list.maximumHeight() == panel.product_select.DEFAULT_LIST_HEIGHT
    # Naechster Artikel startet mit Menge 1 (Menge 0 wird weiterhin abgewiesen).
    assert panel.quantity.value() == 1
    assert panel.unit_price_eur.text() == ""
    assert panel.deposit_eur.text() == ""


def test_order_line_context_menu_can_copy_selected_position_into_order():
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    panel = OrderPanel(session_factory=None)
    panel._append_order_line_to_table("Wasser 12x0,7", 4, 1299, 330, product_id=12)
    panel.order_lines_table.setCurrentCell(0, 0)

    panel.copy_selected_order_line()

    assert panel.order_lines_table.rowCount() == 2
    assert panel.order_lines_table.item(1, 0).text() == "Wasser 12x0,7"
    assert panel.order_lines_table.item(1, 1).text() == "4"
    assert panel.order_lines_table.item(1, 2).text() == "12,99"
    assert panel.order_lines_table.item(1, 3).text() == "3,30"
    assert panel.order_lines_table.item(1, 0).data(Qt.ItemDataRole.UserRole) == 12
    assert "Position in die neue Bestellung übernommen" in panel.status_label.text()


def test_leergut_is_its_own_section_with_one_row_per_deposit_stage(session):
    # Rueckmeldung 2026-11-08: Artikel und Pfand waren nicht klar abgrenzbar. Leergut
    # steht jetzt in einem eigenen Bereich, je Pfandstufe eine Zeile, nur Anzahl eintippen.
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    panel = OrderPanel(session_factory=lambda: session)

    assert panel.leergut_box.property("tone") == "leergut"
    names = [panel.deposit_returns_table.item(row, 0).text() for row in range(panel.deposit_returns_table.rowCount())]
    assert names == ["Pfand 1,50 EUR", "Pfand 3,10 EUR", "Pfand 4,50 EUR"]
    assert panel._deposit_returns_from_table() == []


def test_recorded_return_lands_in_matching_stage_row(session):
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    panel = OrderPanel(session_factory=lambda: session)
    panel._append_deposit_return_to_table("Kiste 3,10", 2, 310)
    panel._append_deposit_return_to_table("", 4, 15)

    returns = [(item.name, item.quantity, item.deposit_cents) for item in panel._deposit_returns_from_table()]
    assert returns == [("Kiste 3,10", 2, 310), ("Pfand 0,15 EUR", 4, 15)]
    assert panel.deposit_returns_table.rowCount() == 4  # drei Stufen + "anderer Betrag"
    assert "Leergut zurück 6,80 €" in panel.order_breakdown_label.text()

    # Anzahl direkt in der Tabelle aendern, 0 heisst: nicht zurueckgegeben.
    panel.deposit_returns_table.item(1, 1).setText("0")
    assert [(item.name, item.quantity) for item in panel._deposit_returns_from_table()] == [("Pfand 0,15 EUR", 4)]

    panel.reset_order_form()
    assert panel._deposit_returns_from_table() == []
    assert panel.deposit_returns_table.rowCount() == 3


def test_order_lines_table_shows_hint_only_while_empty():
    # Bedienbarkeits-Audit 2026-09-02, Punkt B.4: eine leere Mengenliste soll
    # sagen, was zu tun ist, statt nur eine leere weisse Flaeche zu zeigen.
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    panel = OrderPanel(session_factory=None)

    assert panel.order_lines_table.rowCount() == 0
    assert not panel.order_lines_empty_hint.isHidden()

    panel.order_lines_table.insertRow(0)

    assert panel.order_lines_empty_hint.isHidden()

    panel.order_lines_table.removeRow(0)

    assert not panel.order_lines_empty_hint.isHidden()


def test_order_editor_is_compact_like_the_cards():
    # Q4.5: kurzer Zurueck-Knopf, keine Zeilennummern, Positions-Knoepfe in einer Reihe.
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    panel = OrderPanel(session_factory=None)
    assert panel.back_button.text() == "Zurück"
    for table in (panel.order_lines_table, panel.deposit_returns_table, panel.assortment_table):
        assert table.verticalHeader().isVisible() is False
    row = panel.position_actions_row
    widgets = [row.itemAt(index).widget() for index in range(row.count()) if row.itemAt(index).widget() is not None]
    # Unter der Artikeltabelle nur noch "Markierten Artikel entfernen" - es gilt nur fuer Artikel.
    assert widgets == [panel.remove_line_button]


def test_order_footer_with_total_and_save_stays_outside_the_scrolling_content():
    """Summe und "Bestellung speichern" bleiben sichtbar, egal wie lang die Bestellung ist."""
    from PySide6.QtWidgets import QScrollArea

    from getraenkeladen_tool.ui.order_panel import OrderPanel

    _app()
    panel = OrderPanel()

    def inside_scroll_area(widget) -> bool:
        parent = widget.parentWidget()
        while parent is not None and parent is not panel:
            if isinstance(parent, QScrollArea):
                return True
            parent = parent.parentWidget()
        return False

    assert isinstance(panel.order_editor_scroll, QScrollArea)
    assert inside_scroll_area(panel.order_lines_table)
    for widget in (panel.save_order_button, panel.order_total_label, panel.create_delivery_note_button):
        assert not inside_scroll_area(widget)
        assert panel.order_footer.isAncestorOf(widget)


def test_order_number_and_rare_actions_are_collapsed_until_needed():
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    _app()
    panel = OrderPanel()
    panel.show()

    assert not panel.more_details_content.isVisible()
    assert panel.more_details_content.isAncestorOf(panel.order_number)
    assert panel.more_details_content.isAncestorOf(panel.refresh_data_button)
    assert panel.more_details_content.isAncestorOf(panel.cancel_order_dialog_button)

    panel.order_number.setText("AUF-1")
    assert "AUF-1" in panel.more_details_button.text()

    panel.more_details_button.click()
    assert panel.more_details_content.isVisible()


def test_missing_order_number_opens_the_collapsed_section(session, monkeypatch):
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    _app()
    panel = OrderPanel(session_factory=lambda: session)
    panel.show()
    monkeypatch.setattr(panel.customer_select, "current_value", lambda: 1)
    monkeypatch.setattr(panel, "warn_invalid_order_save", lambda message: None)
    panel.order_number.clear()

    panel.save_order()

    assert panel.more_details_content.isVisible()


def test_page_title_names_the_kind_of_order_instead_of_a_second_heading():
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    _app()
    panel = OrderPanel()
    panel.show()

    panel.open_order_dialog("Neue Bestellung für diesen Kunden")

    assert panel.headline_label.text() == "Neue Bestellung für diesen Kunden"
    assert not panel.order_mode_label.isVisible()


def test_new_order_suggests_delivery_slot_from_last_order_or_customer(session):
    """Zeitfenster vorbelegt: letzte Bestellung, sonst Angabe am Kunden; Handauswahl bleibt."""
    from getraenkeladen_tool.models import Customer, Product
    from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
    from getraenkeladen_tool.services.order_service import create_order
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    _app()
    water = Product(name="Wasser", unit="Kiste", standard_price_cents=690, default_deposit_cents=330)
    session.add(water)
    session.flush()
    morning = Customer(name="Bäckerei Früh", folder_path="Kunden/Frueh", opening_hours="vormittag")
    regular = Customer(name="Gasthof Spät", folder_path="Kunden/Spaet", opening_hours="vormittag")
    unknown = Customer(name="Neu & Leer", folder_path="Kunden/Neu")
    session.add_all([morning, regular, unknown])
    session.commit()
    create_order(
        session,
        OrderCreate(
            order_number="AUF-1",
            customer_id=regular.id,
            order_date="2026-11-01",
            delivery_date="2026-11-01",
            delivery_slot="nachmittag",
            lines=[OrderLineCreate(product_id=water.id, product_name="Wasser", quantity=1, unit_price_cents=690, deposit_cents=330)],
        ),
    )

    panel = OrderPanel(session_factory=lambda: session)

    panel.open_new_order_for_customer(morning.id)
    assert panel.delivery_slot.currentText() == "vormittag"
    assert not panel.has_unsaved_order_changes()

    panel.open_new_order_for_customer(regular.id)
    assert panel.delivery_slot.currentText() == "nachmittag"

    # Kundenwechsel ersetzt nur den Vorschlag, nicht eine Handauswahl.
    panel.customer_select.select_value(unknown.id)
    panel.apply_selected_customer()
    assert panel.delivery_slot.currentText() == ""
    panel.delivery_slot.setCurrentText("ganztags")
    panel.customer_select.select_value(morning.id)
    panel.apply_selected_customer()
    assert panel.delivery_slot.currentText() == "ganztags"


@pytest.mark.stilwechsel
@breiten_nur_mit_echter_schrift
def test_order_page_fits_a_full_hd_screen_at_150_percent_scaling():
    """Bei 150 % bleiben neben der Seitenleiste rund 1030 Punkte - die Fussleiste darf nicht breiter sein."""
    from getraenkeladen_tool.ui.layouts import SIDEBAR_WIDTH
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    from getraenkeladen_tool.ui.theme import APP_STYLESHEET, stylesheet_for_scale

    app = _app()
    before = app.styleSheet()
    try:
        # Mit dem echten Stil messen (breitere Knoepfe), auch in grosser Schrift.
        for sheet in (APP_STYLESHEET, stylesheet_for_scale(1.3)):
            app.setStyleSheet(sheet)
            panel = OrderPanel()
            panel.copy_order_button.setVisible(True)
            assert panel.order_footer.minimumSizeHint().width() <= 1280 - SIDEBAR_WIDTH
            assert panel.minimumSizeHint().width() <= 1280 - SIDEBAR_WIDTH
    finally:
        app.setStyleSheet(before)
