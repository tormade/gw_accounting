"""Zahlung mit Zahlungsart und Differenz-Behandlung (Plan R4.1, Odoo payment_difference_handling).

Ist eine Zahlung kleiner als der offene Rest, kann der Rest mit Grund ausgebucht
werden (Skonto, Bankgebuehr, Forderungsausfall, Sonstiges) - sonst bleibt er offen.
"""

import os

from getraenkeladen_tool.models import Customer, OpenItem, Payment
from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.report_service import (
    WRITE_OFF_REASONS,
    delete_payment,
    record_payment,
    remaining_cents,
)


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _invoice(session, tmp_path, amount_cents=10000):
    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True, payment_method="Überweisung")
    session.add(customer)
    session.commit()
    invoice = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-1",
            delivery_date="2026-10-01",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=amount_cents)],
        ),
        assets=set(),
    )
    return session.query(OpenItem).filter_by(document_id=invoice.id).one(), invoice


def test_partial_payment_with_write_off_closes_the_invoice(session, tmp_path):
    open_item, _invoice_doc = _invoice(session, tmp_path)
    assert set(WRITE_OFF_REASONS) == {"Skonto", "Bankgebühr", "Forderungsausfall", "Sonstiges"}

    record_payment(session, open_item.id, 9800, method="Überweisung", write_off_reason="Skonto")

    session.refresh(open_item)
    assert open_item.status == "bezahlt"
    assert open_item.write_off_cents == 200
    assert open_item.write_off_reason == "Skonto"
    assert remaining_cents(session, open_item) == 0
    assert session.query(Payment).one().method == "Überweisung"


def test_partial_payment_without_write_off_stays_open(session, tmp_path):
    open_item, _invoice_doc = _invoice(session, tmp_path)
    record_payment(session, open_item.id, 9800, method="Bar")
    session.refresh(open_item)
    assert open_item.status == "teilbezahlt"
    assert remaining_cents(session, open_item) == 200


def test_deleting_the_payment_also_undoes_the_write_off(session, tmp_path):
    open_item, _invoice_doc = _invoice(session, tmp_path)
    record_payment(session, open_item.id, 9800, write_off_reason="Bankgebühr")
    payment = session.query(Payment).one()
    delete_payment(session, payment.id)
    session.refresh(open_item)
    assert open_item.status == "offen"
    assert open_item.write_off_cents == 0 and open_item.write_off_reason is None


def test_invoice_card_records_method_and_write_off(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.cards.document_cards import InvoiceCard

    _open_item, invoice = _invoice(session, tmp_path)
    card = InvoiceCard(session_factory=lambda: session)
    card.load(invoice.id)
    monkeypatch.setattr(
        card, "ask_payment", lambda number, remaining: (9800, "2026-10-10", "Kontoauszug 12", "Überweisung", "Skonto")
    )
    card.record_payment()

    assert card.banner.status_pill.text() == "Bezahlt"
    assert card.right_fields.value("Restbetrag") == "0,00 €"
    assert "Skonto" in card.payments_label.text() and "2,00 €" in card.payments_label.text()
    assert "Überweisung" in card.payments_label.text()
