from getraenkeladen_tool.models import (
    Customer,
    Document,
    DocumentLine,
    OpenItem,
    Order,
    OrderDepositReturn,
    OrderLine,
    Product,
)
from getraenkeladen_tool.services import data_admin_service


def _make_customer(session, name="Cafe Nord"):
    customer = Customer(name=name, folder_path=f"/tmp/{name}")
    session.add(customer)
    session.commit()
    return customer


def _make_product(session, name="Wasser 0,7"):
    product = Product(name=name, unit="Kiste", standard_price_cents=1299, default_deposit_cents=330)
    session.add(product)
    session.commit()
    return product


def _make_order(session, customer, number="B-1"):
    order = Order(
        order_number=number,
        customer_id=customer.id,
        order_date="2026-06-21",
        delivery_date="2026-06-22",
    )
    order.lines.append(OrderLine(product_name="Wasser 0,7", quantity=5, unit_price_cents=1299, deposit_cents=330))
    order.deposit_returns.append(OrderDepositReturn(name="Pfand 3,10 EUR", quantity=2, deposit_cents=310))
    session.add(order)
    session.commit()
    return order


def _make_document(session, customer, order=None, number="RG-1", doc_type="Rechnung", with_open_item=True):
    document = Document(
        customer_id=customer.id,
        order_id=order.id if order is not None else None,
        document_type=doc_type,
        document_number=number,
        excel_path=f"/tmp/{number}.xlsx",
        pdf_path=f"/tmp/{number}.pdf",
        delivery_date="2026-06-22",
    )
    document.lines.append(
        DocumentLine(line_type="position", name="Wasser 0,7", quantity=5, unit_price_cents=1299, deposit_cents=330, total_cents=8145)
    )
    session.add(document)
    session.commit()
    if with_open_item:
        session.add(
            OpenItem(
                document_id=document.id,
                customer_name=customer.name,
                document_number=number,
                amount_cents=8145,
                payment_method="SEPA",
            )
        )
        session.commit()
    return document


def test_list_orders_and_documents_overview(session):
    customer = _make_customer(session)
    order = _make_order(session, customer)
    _make_document(session, customer, order)

    orders = data_admin_service.list_orders_overview(session)
    assert len(orders) == 1
    assert orders[0].order_number == "B-1"
    assert orders[0].customer_name == "Cafe Nord"
    assert orders[0].line_count == 1
    assert orders[0].document_count == 1

    documents = data_admin_service.list_documents_overview(session)
    assert len(documents) == 1
    assert documents[0].document_number == "RG-1"
    assert documents[0].open_item_count == 1


def test_delete_document_removes_lines_and_open_items(session):
    customer = _make_customer(session)
    document = _make_document(session, customer)

    assert data_admin_service.delete_document(session, document.id) is True

    assert session.query(Document).count() == 0
    assert session.query(DocumentLine).count() == 0
    assert session.query(OpenItem).count() == 0
    # Nicht vorhandener Beleg -> idempotent
    assert data_admin_service.delete_document(session, 9999) is False


def test_delete_order_removes_order_and_linked_documents(session):
    customer = _make_customer(session)
    order = _make_order(session, customer)
    _make_document(session, customer, order)

    assert data_admin_service.delete_order(session, order.id) is True

    assert session.query(Order).count() == 0
    assert session.query(OrderLine).count() == 0
    assert session.query(OrderDepositReturn).count() == 0
    assert session.query(Document).count() == 0
    assert session.query(DocumentLine).count() == 0
    assert session.query(OpenItem).count() == 0
    assert data_admin_service.delete_order(session, 9999) is False


def test_reset_transactional_data_keeps_master_data(session):
    customer = _make_customer(session)
    _make_product(session)
    order = _make_order(session, customer)
    _make_document(session, customer, order)

    summary = data_admin_service.reset_transactional_data(session)

    assert summary.orders == 1
    assert summary.documents == 1
    assert summary.open_items == 1
    assert session.query(Order).count() == 0
    assert session.query(Document).count() == 0
    assert session.query(OpenItem).count() == 0
    # Stammdaten bleiben erhalten
    assert session.query(Customer).count() == 1
    assert session.query(Product).count() == 1


def test_reset_all_data_clears_everything(session):
    customer = _make_customer(session)
    _make_product(session)
    order = _make_order(session, customer)
    _make_document(session, customer, order)

    summary = data_admin_service.reset_all_data(session)

    assert summary.orders == 1
    assert summary.documents == 1
    assert summary.customers == 1
    assert summary.products == 1
    assert session.query(Order).count() == 0
    assert session.query(Document).count() == 0
    assert session.query(OpenItem).count() == 0
    assert session.query(Customer).count() == 0
    assert session.query(Product).count() == 0
