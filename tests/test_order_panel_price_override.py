"""Bestellpanel: zentrale Preise gewinnen, Sonderpreise werden gekennzeichnet."""

import os

from getraenkeladen_tool.models import Customer, Product
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.order_service import create_order


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _panel(session_factory):
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    return OrderPanel(session_factory=session_factory)


def _seed(session, price_cents=1299):
    customer = Customer(name="Cafe Nord", folder_path="/tmp/Cafe Nord", is_active=True)
    product = Product(
        name="Wasser 12x0,7",
        unit="Kiste",
        standard_price_cents=price_cents,
        default_deposit_cents=330,
        is_active=True,
    )
    session.add_all([customer, product])
    session.commit()
    return customer, product


def test_prefill_uses_current_central_price_not_the_old_order_price(session):
    _app()
    customer, product = _seed(session, price_cents=1299)
    create_order(
        session,
        OrderCreate(
            order_number="B-ALT",
            customer_id=customer.id,
            order_date="2026-06-01",
            delivery_date="2026-06-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=4, deposit_cents=330)],
        ),
    )
    # Zentrale Preispflege nach der alten Bestellung
    product.standard_price_cents = 1499
    session.commit()

    panel = _panel(lambda: session)
    panel.customer_select.select_value(customer.id)
    panel.prefill_order_lines_from_customer_assortment()

    assert panel.order_lines_table.rowCount() == 1
    assert panel.order_lines_table.item(0, 2).text() == "14,99"
    assert panel._row_price_is_override(0) is False


def test_special_price_from_old_order_is_kept_and_marked(session):
    _app()
    customer, product = _seed(session, price_cents=1299)
    create_order(
        session,
        OrderCreate(
            order_number="B-SONDER",
            customer_id=customer.id,
            order_date="2026-06-01",
            delivery_date="2026-06-02",
            lines=[
                OrderLineCreate(
                    product_id=product.id,
                    quantity=4,
                    unit_price_cents=1000,
                    deposit_cents=330,
                    price_is_override=True,
                )
            ],
        ),
    )
    product.standard_price_cents = 1499
    session.commit()

    panel = _panel(lambda: session)
    panel.customer_select.select_value(customer.id)
    panel.prefill_order_lines_from_customer_assortment()

    assert panel.order_lines_table.item(0, 2).text() == "10,00"
    assert panel._row_price_is_override(0) is True


def test_manual_price_edit_marks_row_as_special_price(session):
    _app()
    customer, product = _seed(session, price_cents=1299)
    panel = _panel(lambda: session)
    panel._append_order_line_to_table("Wasser 12x0,7", 2, 1299, 330, product.id)

    assert panel._row_price_is_override(0) is False

    panel.order_lines_table.item(0, 2).setText("11,50")

    assert panel._row_price_is_override(0) is True
    lines = panel._order_lines_from_table()
    assert lines[0].price_is_override is True
    assert lines[0].unit_price_cents == 1150


def test_untouched_row_is_saved_without_override_flag(session):
    _app()
    customer, product = _seed(session, price_cents=1299)
    panel = _panel(lambda: session)
    panel._append_order_line_to_table("Wasser 12x0,7", 2, 1299, 330, product.id)

    # Andere Spalte bearbeiten darf keinen Sonderpreis erzeugen.
    panel.order_lines_table.item(0, 1).setText("5")

    lines = panel._order_lines_from_table()
    assert lines[0].quantity == 5
    assert lines[0].price_is_override is False


def _panel_with_line(session, monkeypatch):
    customer, product = _seed(session)
    panel = _panel(lambda: session)
    panel.refresh_master_data()
    panel.customer_select.select_value(customer.id)
    panel.order_number.setText("B-CHECK")
    panel._append_order_line_to_table("Wasser 12x0,7", 2, 1299, 330, product.id)
    warnings = []
    monkeypatch.setattr(panel, "warn_invalid_order_save", lambda message: warnings.append(message))
    return panel, warnings


def test_invalid_quantity_blocks_saving_with_readable_message(session, monkeypatch):
    _app()
    from getraenkeladen_tool.models import Order

    panel, warnings = _panel_with_line(session, monkeypatch)
    panel.order_lines_table.item(0, 1).setText("zwei")

    panel.save_order()

    assert session.query(Order).count() == 0
    assert len(warnings) == 1
    assert 'Wasser 12x0,7: Menge "zwei" ist keine ganze Zahl.' in warnings[0]
    assert "invalid literal" not in warnings[0]


def test_unknown_article_is_reported_instead_of_silently_dropped(session, monkeypatch):
    _app()
    from PySide6.QtCore import Qt
    from getraenkeladen_tool.models import Order

    panel, warnings = _panel_with_line(session, monkeypatch)
    item = panel.order_lines_table.item(0, 0)
    item.setData(Qt.ItemDataRole.UserRole, None)
    item.setText("Unbekannter Saft")

    panel.save_order()

    assert session.query(Order).count() == 0
    assert "Unbekannter Saft: Artikel ist nicht in der Artikelliste" in warnings[0]
