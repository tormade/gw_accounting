from getraenkeladen_tool.models import Customer, Order
from getraenkeladen_tool.schemas import CustomerCreate, DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.number_suggestion_service import (
    suggest_document_number,
    suggest_order_number,
)


def test_suggest_document_number_increments_latest_matching_number(session, tmp_path):
    customer = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Cafe")))
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-0525",
            delivery_date="2026-07-05",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
    )

    assert suggest_document_number(session, "Rechnung", prefix="RE-") == "RE-0526"


def test_suggest_document_number_uses_date_fallback_when_no_numeric_suffix_exists(session):
    assert suggest_document_number(session, "Lieferschein", prefix="LS-", fallback_date="2026-07-05") == "LS-20260705-1"


def test_suggest_order_number_increments_latest_order_number(session):
    session.add(Order(order_number="AUF-1009", customer_id=1, order_date="2026-07-05", delivery_date="2026-07-05"))
    session.commit()

    assert suggest_order_number(session, prefix="AUF-") == "AUF-1010"


def _invoice(session, tmp_path, number):
    customer = session.query(Customer).first()
    if customer is None:
        customer = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Cafe")))
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number=number,
            delivery_date="2026-09-03",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
        assets={"excel"},
    )


def test_daily_number_moves_to_the_new_date_and_restarts(session, tmp_path):
    # Odoo-Idee O4: Aus "RE-20260903-5" wurde am 11.10. bisher "RE-20260903-6".
    _invoice(session, tmp_path, "RE-20260903-5")
    assert suggest_document_number(session, "Rechnung", fallback_date="2026-10-11") == "RE-20261011-1"
    assert suggest_document_number(session, "Rechnung", fallback_date="2026-09-03") == "RE-20260903-6"


def test_yearly_and_monthly_numbers_restart_in_the_new_period(session, tmp_path):
    _invoice(session, tmp_path, "RE-2026-0042")
    assert suggest_document_number(session, "Rechnung", fallback_date="2026-12-31") == "RE-2026-0043"
    assert suggest_document_number(session, "Rechnung", fallback_date="2027-01-02") == "RE-2027-0001"
    _invoice(session, tmp_path, "RE-2026-10-007")
    assert suggest_document_number(session, "Rechnung", fallback_date="2026-11-02") == "RE-2026-11-001"


def test_suggestion_skips_numbers_that_already_exist(session, tmp_path):
    _invoice(session, tmp_path, "RE-20261011-1")
    _invoice(session, tmp_path, "RE-20260903-5")
    assert suggest_document_number(session, "Rechnung", fallback_date="2026-10-11") == "RE-20261011-2"
