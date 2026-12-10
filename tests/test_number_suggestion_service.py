from getraenkeladen_tool.models import Customer, Order
from getraenkeladen_tool.schemas import CustomerCreate, DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.number_suggestion_service import (
    suggest_document_number,
    suggest_order_number,
)


def test_suggest_order_number_increments_latest_order_number(session, tmp_path):
    customer = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Cafe")))
    session.add(Order(order_number="AUF-1009", customer_id=customer.id, order_date="2026-07-05", delivery_date="2026-07-05"))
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


def _document(session, tmp_path, document_type, number):
    customer = session.query(Customer).first()
    if customer is None:
        customer = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Cafe")))
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type=document_type,
            document_number=number,
            delivery_date="2026-09-03",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
        assets={"excel"},
    )


def test_first_number_of_a_year_is_kuerzel_year_and_six_digit_counter(session):
    # Format seit 0.1.6: Kuerzel-Jahr-6-stelliger Zaehler, ohne Tagesdatum.
    assert suggest_document_number(session, "Rechnung", fallback_date="2027-01-04") == "RE-2027-000001"
    assert suggest_document_number(session, "Lieferschein", fallback_date="2027-01-04") == "LS-2027-000001"
    assert suggest_document_number(session, "Gutschrift", fallback_date="2027-01-04") == "GS-2027-000001"


def test_counter_continues_from_the_highest_number_of_the_year(session, tmp_path):
    _invoice(session, tmp_path, "RE-2027-000041")
    _invoice(session, tmp_path, "RE-2027-000007")  # spaeter angelegt, aber kleiner
    assert suggest_document_number(session, "Rechnung", fallback_date="2027-05-02") == "RE-2027-000042"


def test_counter_restarts_with_the_year_of_the_document_date(session, tmp_path):
    _invoice(session, tmp_path, "RE-2026-000318")
    assert suggest_document_number(session, "Rechnung", fallback_date="2026-12-31") == "RE-2026-000319"
    assert suggest_document_number(session, "Rechnung", fallback_date="2027-01-02") == "RE-2027-000001"


def test_each_document_type_counts_on_its_own(session, tmp_path):
    _document(session, tmp_path, "Rechnung", "RE-2027-000010")
    _document(session, tmp_path, "Lieferschein", "LS-2027-000003")
    assert suggest_document_number(session, "Rechnung", fallback_date="2027-03-01") == "RE-2027-000011"
    assert suggest_document_number(session, "Lieferschein", fallback_date="2027-03-01") == "LS-2027-000004"


def test_old_number_formats_do_not_influence_the_new_counter(session, tmp_path):
    # Altbestand (RE-20261011-3, RE-2027-0005, Excel-Nummern) bleibt gueltig, zaehlt aber nicht mit.
    _invoice(session, tmp_path, "RE-20261011-3")
    _invoice(session, tmp_path, "RE-2027-0005")
    _invoice(session, tmp_path, "4711")
    assert suggest_document_number(session, "Rechnung", fallback_date="2027-01-04") == "RE-2027-000001"


def test_manually_typed_numbers_of_other_lengths_are_ignored(session, tmp_path):
    _invoice(session, tmp_path, "RE-2027-9999")
    _invoice(session, tmp_path, "RE-2027-000002")
    assert suggest_document_number(session, "Rechnung", fallback_date="2027-01-04") == "RE-2027-000003"
