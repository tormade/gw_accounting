"""Eine auf dem Lieferschein berechnete Lieferpauschale gilt auch auf der Rechnung.

Ohne diese Uebernahme wich die Rechnung still vom ausgelieferten Lieferschein ab:
Der Kunde bekam die Pauschale auf dem Lieferschein, aber nicht auf der Rechnung.
"""

import os

from getraenkeladen_tool.models import Customer, Product
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.order_service import (
    create_order,
    create_order_delivery_order,
    create_order_invoice,
    order_delivery_fee_cents,
    order_uses_delivery_fee,
)


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _order_with_delivery_note(session, tmp_path, *, delivery_fee: bool):
    customer = Customer(
        name="Cafe Nord",
        folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        payment_method="SEPA",
        is_active=True,
    )
    product = Product(
        name="Wasser 12x0,7",
        unit="Kiste",
        standard_price_cents=1299,
        default_deposit_cents=330,
        is_active=True,
    )
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-500",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=2, deposit_cents=330)],
        ),
    )
    create_order_delivery_order(
        session,
        order.id,
        "LS-500",
        delivery_fee_enabled=delivery_fee,
    )
    return order


def test_delivery_fee_on_delivery_note_is_detected(session, tmp_path):
    order = _order_with_delivery_note(session, tmp_path, delivery_fee=True)

    assert order_uses_delivery_fee(session, order.id) is True


def test_order_without_delivery_fee_stays_untouched(session, tmp_path):
    order = _order_with_delivery_note(session, tmp_path, delivery_fee=False)

    assert order_uses_delivery_fee(session, order.id) is False


def test_order_without_any_document_reports_no_fee(session, tmp_path):
    customer = Customer(name="Solo", folder_path=str(tmp_path / "Solo"), is_active=True)
    product = Product(name="Cola", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-501",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=1)],
        ),
    )

    assert order_uses_delivery_fee(session, order.id) is False


def test_invoice_panel_preselects_the_delivery_fee_from_the_delivery_note(session, tmp_path):
    """Der eigentliche Bug: Die Rechnung startete immer mit 'Keine Pauschale'."""
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel

    order = _order_with_delivery_note(session, tmp_path, delivery_fee=True)

    panel = InvoicePanel(session_factory=lambda: session)
    panel.select_order(order.id)

    assert panel._delivery_fee_enabled() is True
    assert "Lieferpauschale" in panel.status_label.text()


def test_invoice_panel_keeps_no_fee_when_the_delivery_note_had_none(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel

    order = _order_with_delivery_note(session, tmp_path, delivery_fee=False)

    panel = InvoicePanel(session_factory=lambda: session)
    panel.select_order(order.id)

    assert panel._delivery_fee_enabled() is False
    assert "Lieferpauschale" not in panel.status_label.text()


def test_invoice_created_after_delivery_note_contains_the_fee(session, tmp_path):
    """Fachlicher Abschluss: Die Pauschale steht danach wirklich auf der Rechnung."""
    order = _order_with_delivery_note(session, tmp_path, delivery_fee=True)

    invoice = create_order_invoice(
        session,
        order.id,
        "RG-500",
        delivery_fee_enabled=order_uses_delivery_fee(session, order.id),
    )

    fee_lines = [line for line in invoice.lines if line.line_type == "delivery_fee"]
    assert len(fee_lines) == 1
    assert fee_lines[0].total_cents == 390


def test_delivery_fee_amount_is_freely_adjustable_not_fixed_to_390(session, tmp_path):
    """Die Pauschale ist nicht mehr fest 3,90 EUR - der Betrag ist frei einstellbar."""
    customer = Customer(
        name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), payment_method="SEPA", is_active=True
    )
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-510",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=1)],
        ),
    )

    invoice = create_order_invoice(
        session,
        order.id,
        "RG-510",
        delivery_fee_enabled=True,
        delivery_fee_cents=450,
    )

    fee_lines = [line for line in invoice.lines if line.line_type == "delivery_fee"]
    assert len(fee_lines) == 1
    assert fee_lines[0].total_cents == 450


def _order_with_delivery_note_amount(session, tmp_path, *, delivery_fee_cents: int, order_number: str, ls_number: str):
    customer = Customer(
        name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), payment_method="SEPA", is_active=True
    )
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number=order_number,
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=1)],
        ),
    )
    create_order_delivery_order(
        session, order.id, ls_number, delivery_fee_enabled=True, delivery_fee_cents=delivery_fee_cents
    )
    return order


def test_delivery_fee_amount_is_carried_over_with_the_delivery_note(session, tmp_path):
    """Nicht nur ob, auch WIEVIEL Pauschale galt, muss auf die Rechnung uebernommen werden."""
    order = _order_with_delivery_note_amount(
        session, tmp_path, delivery_fee_cents=450, order_number="AUF-511", ls_number="LS-511"
    )

    assert order_delivery_fee_cents(session, order.id) == 450

    invoice = create_order_invoice(
        session,
        order.id,
        "RG-511",
        delivery_fee_enabled=order_uses_delivery_fee(session, order.id),
        delivery_fee_cents=order_delivery_fee_cents(session, order.id) or 390,
    )

    fee_lines = [line for line in invoice.lines if line.line_type == "delivery_fee"]
    assert len(fee_lines) == 1
    assert fee_lines[0].total_cents == 450


def test_invoice_panel_preselects_the_carried_over_amount_not_just_the_default(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel

    order = _order_with_delivery_note_amount(
        session, tmp_path, delivery_fee_cents=450, order_number="AUF-512", ls_number="LS-512"
    )

    panel = InvoicePanel(session_factory=lambda: session)
    panel.select_order(order.id)

    assert panel._delivery_fee_enabled() is True
    assert panel._delivery_fee_cents() == 450
    assert panel.delivery_fee_amount.text() == "4,50"
