"""Berechnete Bestellungen sind schreibgeschuetzt (Plan P2.2, Entscheidung E4)."""

import os

import pytest

from getraenkeladen_tool.models import Customer, Order, Product
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.order_service import (
    create_order,
    create_order_delivery_order,
    create_order_invoice,
    get_order,
    update_order,
)


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _invoiced_order(session, tmp_path):
    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True)
    product = Product(name="Wasser 12x0,7", unit="Kiste", standard_price_cents=1299, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-LOCK",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=3)],
        ),
    )
    create_order_delivery_order(session, order.id, "LS-LOCK", assets={"excel"})
    create_order_invoice(session, order.id, "RE-LOCK", assets={"excel"})
    return get_order(session, order.id), product


def test_service_refuses_to_change_an_invoiced_order(session, tmp_path):
    order, product = _invoiced_order(session, tmp_path)
    payload = OrderCreate(
        order_number=order.order_number,
        customer_id=order.customer_id,
        order_date=order.order_date,
        delivery_date=order.delivery_date,
        lines=[OrderLineCreate(product_id=product.id, quantity=9)],
    )
    with pytest.raises(ValueError, match="Bereits berechnet"):
        update_order(session, order.id, payload)


def test_no_new_delivery_note_or_second_invoice_after_invoicing(session, tmp_path):
    order, _product = _invoiced_order(session, tmp_path)
    with pytest.raises(ValueError, match="Bereits berechnet"):
        create_order_delivery_order(session, order.id, "LS-LOCK-2", assets={"excel"})
    with pytest.raises(ValueError, match="Bereits berechnet"):
        create_order_invoice(session, order.id, "RE-LOCK-2", assets={"excel"})


def test_existing_invoice_can_still_be_completed(session, tmp_path):
    order, _product = _invoiced_order(session, tmp_path)
    invoice = create_order_invoice(session, order.id, "RE-LOCK", assets={"pdf"})
    assert invoice.document_number == "RE-LOCK"


def test_order_editor_is_read_only_for_invoiced_order(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    order, _product = _invoiced_order(session, tmp_path)
    panel = OrderPanel(session_factory=lambda: session)
    panel.load_order_by_id(order.id)

    assert panel.order_lock_banner.isHidden() is False
    assert "RE-LOCK" in panel.order_lock_banner.text()
    assert panel.order_status_pill.text() == "Berechnet"
    assert panel.order_status_pill.property("tone") == "erledigt"
    assert panel.save_order_button.isEnabled() is False
    assert panel.create_delivery_note_button.isEnabled() is False
    assert panel.create_invoice_button.isEnabled() is False
    assert "Stornierung" in panel.create_invoice_button.toolTip()
    assert panel.order_number.isEnabled() is False
    assert panel.copy_order_button.isHidden() is False

    panel.copy_selected_order_as_new()

    assert panel.save_order_button.isEnabled() is True
    assert panel.order_lock_banner.isHidden() is True
    assert panel.current_order_id is None


def test_open_order_stays_editable(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Cafe Offen", folder_path=str(tmp_path / "Offen"), is_active=True)
    product = Product(name="Saft", unit="Kiste", standard_price_cents=900, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-OFFEN",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=1)],
        ),
    )
    panel = OrderPanel(session_factory=lambda: session)
    panel.load_order_by_id(order.id)

    assert panel.order_lock_banner.isHidden() is True
    assert panel.save_order_button.isEnabled() is True
    assert panel.create_delivery_note_button.isEnabled() is True
    assert panel.order_status_pill.text() == "Bestellt"


def test_delivery_note_panel_blocks_creation_after_invoice(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    order, _product = _invoiced_order(session, tmp_path)
    panel = DeliveryNotePanel(session_factory=lambda: session)
    panel.select_order(order.id)

    assert panel.create_both_button.isEnabled() is False
    assert "Bereits berechnet" in panel.status_label.text()
    assert session.query(Order).count() == 1


def test_linked_documents_show_delivery_note_and_invoice(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    order, _product = _invoiced_order(session, tmp_path)
    panel = OrderPanel(session_factory=lambda: session)
    panel.load_order_by_id(order.id)

    text = panel.linked_documents_label.text()
    assert panel.linked_documents_label.isHidden() is False
    assert "Bestellung AUF-LOCK" in text
    assert "Lieferschein LS-LOCK" in text
    assert "Rechnung RE-LOCK" in text
    assert text.index("LS-LOCK") < text.index("RE-LOCK")

    opened = []
    monkeypatch.setattr("getraenkeladen_tool.ui.order_panel.open_in_file_manager", lambda path: opened.append(path) or True)
    from getraenkeladen_tool.services.order_service import linked_documents

    invoice = linked_documents(session, order.id)[-1]
    from pathlib import Path

    Path(invoice.pdf_path).parent.mkdir(parents=True, exist_ok=True)
    Path(invoice.pdf_path).write_bytes(b"pdf")
    panel.linked_documents_label.document_requested.emit(invoice.pdf_path)
    assert opened == [Path(invoice.pdf_path)]


def test_archiving_asks_and_mentions_open_return(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Cafe Archiv", folder_path=str(tmp_path / "Archiv"), is_active=True)
    product = Product(name="Saft", unit="Kiste", standard_price_cents=900, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-ARCH",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=1)],
        ),
    )
    order_id = order.id
    create_order_delivery_order(session, order_id, "LS-ARCH", assets={"excel"})
    panel = OrderPanel(session_factory=lambda: session)
    panel.current_order_id = order_id
    asked = []
    monkeypatch.setattr(panel, "confirm_archive_order", lambda *args: asked.append(args) or False)

    panel.archive_selected_order()

    session.expire_all()
    assert get_order(session, order_id).status == "lieferauftrag_erstellt"
    assert asked == [("AUF-ARCH", "Cafe Archiv", "lieferauftrag_erstellt")]


def test_unsaved_order_changes_ask_before_going_back(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Cafe Neu", folder_path=str(tmp_path / "Neu"), is_active=True)
    product = Product(name="Saft", unit="Kiste", standard_price_cents=900, is_active=True)
    session.add_all([customer, product])
    session.commit()
    panel = OrderPanel(session_factory=lambda: session)
    panel.refresh_master_data()
    panel.open_new_order_for_customer(customer.id)
    back = []
    panel.back_requested.connect(lambda: back.append(True))

    panel.back_button.click()
    assert back == [True]  # nichts eingegeben: keine Rueckfrage

    panel._append_order_line_to_table("Saft", 3, 900, 0, product.id)
    asked = []
    monkeypatch.setattr(panel, "ask_unsaved_changes", lambda subject: asked.append(subject) or "cancel")
    panel.back_button.click()
    assert back == [True]
    assert asked and "Bestellung" in asked[0]
