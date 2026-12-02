"""Preisregel: Der zentrale Artikelstamm bestimmt den Belegpreis.

Hintergrund: In den gewachsenen Kunden-Excel-Dateien stehen teilweise veraltete
Preise. Wird ein Preis zentral angepasst, muss der neue Preis beim naechsten
Beleg gelten. Nur ein ausdruecklich gekennzeichneter Sonderpreis bleibt stehen.
"""

from getraenkeladen_tool.models import OrderLine, Product
from getraenkeladen_tool.schemas import CustomerCreate, OrderCreate, OrderLineCreate, ProductCreate
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.order_service import (
    create_order,
    get_order,
    resolve_line_unit_price,
)
from getraenkeladen_tool.services.product_service import create_product


def _customer(session, tmp_path):
    return create_customer(
        session,
        CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Cafe Nord"), payment_method="SEPA"),
    )


def _product(session, price_cents=1299, deposit_cents=330):
    return create_product(
        session,
        ProductCreate(
            name="Wasser 12x0,7",
            unit="Kiste",
            standard_price_cents=price_cents,
            default_deposit_cents=deposit_cents,
        ),
    )


def test_central_price_change_applies_to_next_document(session, tmp_path):
    customer = _customer(session, tmp_path)
    product = _product(session, price_cents=1299, deposit_cents=330)
    order = create_order(
        session,
        OrderCreate(
            order_number="B-1",
            customer_id=customer.id,
            order_date="2026-06-21",
            delivery_date="2026-06-22",
            lines=[OrderLineCreate(product_id=product.id, quantity=3, deposit_cents=330)],
        ),
    )

    # Zentrale Preispflege nach der Bestellaufnahme
    product.standard_price_cents = 1499
    product.default_deposit_cents = 310
    session.commit()

    line = get_order(session, order.id).lines[0]
    assert resolve_line_unit_price(line) == 1499
    # Pfand haengt an der gelieferten Kiste und bleibt an der Position.
    assert line.deposit_cents == 330


def test_marked_special_price_survives_central_price_change(session, tmp_path):
    customer = _customer(session, tmp_path)
    product = _product(session, price_cents=1299, deposit_cents=330)
    order = create_order(
        session,
        OrderCreate(
            order_number="B-2",
            customer_id=customer.id,
            order_date="2026-06-21",
            delivery_date="2026-06-22",
            lines=[
                OrderLineCreate(
                    product_id=product.id,
                    quantity=3,
                    unit_price_cents=1000,
                    deposit_cents=150,
                    price_is_override=True,
                )
            ],
        ),
    )

    product.standard_price_cents = 1499
    session.commit()

    line = get_order(session, order.id).lines[0]
    assert line.price_is_override is True
    assert resolve_line_unit_price(line) == 1000


def test_unmarked_deviating_price_does_not_survive(session, tmp_path):
    """Ein abweichender Preis ohne Sonderpreis-Kennzeichen ist nicht verbindlich."""
    customer = _customer(session, tmp_path)
    product = _product(session, price_cents=1299, deposit_cents=330)
    create_order(
        session,
        OrderCreate(
            order_number="B-3",
            customer_id=customer.id,
            order_date="2026-06-21",
            delivery_date="2026-06-22",
            lines=[
                OrderLineCreate(
                    product_id=product.id,
                    quantity=1,
                    unit_price_cents=999,
                    deposit_cents=100,
                )
            ],
        ),
    )

    line = session.query(OrderLine).one()
    assert line.price_is_override is False
    assert resolve_line_unit_price(line) == 1299


def test_line_without_product_keeps_stored_price(session):
    """Ohne Artikelverknuepfung bleibt der gespeicherte Wert die letzte Quelle."""
    line = OrderLine(product_name="Freier Posten", quantity=1, unit_price_cents=555, deposit_cents=0)
    assert resolve_line_unit_price(line) == 555


def test_invoice_uses_current_central_price(session, tmp_path):
    from getraenkeladen_tool.services.order_service import create_order_invoice

    customer = _customer(session, tmp_path)
    product = _product(session, price_cents=1000, deposit_cents=0)
    order = create_order(
        session,
        OrderCreate(
            order_number="B-4",
            customer_id=customer.id,
            order_date="2026-06-21",
            delivery_date="2026-06-22",
            lines=[OrderLineCreate(product_id=product.id, quantity=2)],
        ),
    )

    product.standard_price_cents = 1200
    session.commit()

    invoice = create_order_invoice(session, order.id, "RG-9001")
    position = [line for line in invoice.lines if line.line_type == "position"][0]
    assert position.unit_price_cents == 1200
    assert position.total_cents == 2400


def test_bootstrap_adds_price_override_column_to_existing_database(tmp_path):
    from sqlalchemy import inspect, text

    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import _create_engine, bootstrap_database

    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)

    engine = _create_engine(config.database_path)
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE order_lines DROP COLUMN price_is_override"))
        # Alt-Datenbanken stammen aus der Zeit vor der Schema-Version.
        connection.execute(text("DROP TABLE schema_version"))
    assert "price_is_override" not in {c["name"] for c in inspect(engine).get_columns("order_lines")}

    bootstrap_database(config)
    assert "price_is_override" in {c["name"] for c in inspect(_create_engine(config.database_path)).get_columns("order_lines")}
