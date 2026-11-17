"""Abo-Bestellvorschlag: faellige Abo-Kunden mit den letzten Mengen vorbereiten.

Entscheidung E12 / Dolibarr D14: Dolibarr erzeugt aus Abos automatisch Rechnungen.
Das uebernehmen wir bewusst nicht - hier entsteht nur ein Vorschlag, und nach
Bestaetigung eine offene Bestellung ("Keine Rechnung ohne Klick").

Faellig ist ein Abo-Kunde, wenn seine Wiedervorlage erreicht ist, es eine fruehere
Bestellung als Vorbild gibt und keine Bestellung mehr offen ist. Preise kommen wie
immer aus dem Artikelstamm (Sonderpreise bleiben), das Pfand von der Position.
"""

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..kern.regeln.zeitfenster import zeitfenster_vorschlag
from ..models import Customer, Order
from ..schemas import OrderCreate, OrderLineCreate
from .number_suggestion_service import suggest_order_number
from .order_service import create_order, latest_order_for_customer, resolve_line_unit_price


@dataclass(frozen=True, slots=True)
class AboVorschlag:
    customer_id: int
    customer_name: str
    due_date: str
    last_order_number: str
    last_delivery_date: str
    # "4 × Wasser, 2 × Helles" bzw. "keine lieferbaren Artikel"
    summary: str
    total_cents: int
    abo_note: str = ""
    # Artikel der Vorlage, die es nicht mehr gibt (archiviert) - werden ausgelassen
    skipped: list[str] = field(default_factory=list)


def _usable_lines(order: Order) -> tuple[list, list[str]]:
    usable, skipped = [], []
    for line in order.lines:
        if line.product is None or not line.product.is_active or line.quantity <= 0:
            if line.quantity > 0:
                skipped.append(line.product_name)
            continue
        usable.append(line)
    return usable, skipped


def _due_customers(session: Session, today: date) -> list[Customer]:
    return list(
        session.scalars(
            select(Customer)
            .where(Customer.is_active == True)  # noqa: E712
            .where(Customer.abo_active == True)  # noqa: E712
            .where(Customer.next_contact_date.is_not(None))
            .where(Customer.next_contact_date != "")
            .where(Customer.next_contact_date <= today.isoformat())
            .order_by(Customer.next_contact_date, Customer.name)
        )
    )


def _has_open_order(session: Session, customer_id: int) -> bool:
    return (
        session.scalar(
            select(Order.id)
            .where(Order.customer_id == customer_id)
            .where(Order.status == "geplant")
            .where(Order.number_released == False)  # noqa: E712
            .limit(1)
        )
        is not None
    )


def faellige_abo_vorschlaege(session: Session, today: date | None = None) -> list[AboVorschlag]:
    today = today or date.today()
    vorschlaege = []
    for customer in _due_customers(session, today):
        if _has_open_order(session, customer.id):
            continue
        last = latest_order_for_customer(session, customer.id)
        if last is None:
            continue  # ohne Vorbild bleibt der Kunde ein normaler Anruf
        lines, skipped = _usable_lines(last)
        vorschlaege.append(
            AboVorschlag(
                customer_id=customer.id,
                customer_name=customer.name,
                due_date=customer.next_contact_date,
                last_order_number=last.order_number,
                last_delivery_date=last.delivery_date,
                summary=", ".join(f"{line.quantity} × {line.product_name}" for line in lines)
                or "keine lieferbaren Artikel",
                total_cents=sum(line.quantity * (resolve_line_unit_price(line) + line.deposit_cents) for line in lines),
                abo_note=customer.abo_note or "",
                skipped=skipped,
            )
        )
    return vorschlaege


def abo_bestellungen_anlegen(
    session: Session, customer_ids: list[int], delivery_date: str, today: date | None = None
) -> list[Order]:
    """Legt fuer die gewaehlten Abo-Kunden offene Bestellungen mit den letzten Mengen an."""
    today = today or date.today()
    orders = []
    for customer_id in customer_ids:
        customer = session.get(Customer, customer_id)
        last = latest_order_for_customer(session, customer_id) if customer is not None else None
        if customer is None or last is None or _has_open_order(session, customer_id):
            continue
        lines, _skipped = _usable_lines(last)
        if not lines:
            continue
        payload = OrderCreate(
            order_number=suggest_order_number(session, fallback_date=delivery_date),
            customer_id=customer_id,
            order_date=today.isoformat(),
            delivery_date=delivery_date,
            delivery_slot=zeitfenster_vorschlag(last.delivery_slot, customer.opening_hours) or None,
            lines=[
                OrderLineCreate(
                    product_id=line.product_id,
                    product_name=line.product_name,
                    quantity=line.quantity,
                    unit_price_cents=resolve_line_unit_price(line),
                    deposit_cents=line.deposit_cents,
                    price_is_override=line.price_is_override,
                )
                for line in lines
            ],
        )
        orders.append(create_order(session, payload))
    return orders
