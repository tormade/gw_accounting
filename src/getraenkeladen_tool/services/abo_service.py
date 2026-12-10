"""Abo-Bestellvorschlag: faellige Abo-Kunden mit fester Abo-Vorlage oder letzten Mengen vorbereiten.

Entscheidung E12 / Dolibarr D14: Dolibarr erzeugt aus Abos automatisch Rechnungen.
Das uebernehmen wir bewusst nicht - hier entsteht nur ein Vorschlag, und nach
Bestaetigung eine offene Bestellung ("Keine Rechnung ohne Klick").

Abo-Schutz:
* Pausierte Kunden (``pause_until >= heute``) fallen automatisch aus Vorschlaegen
  und Anrufliste heraus und erscheinen nach Ablauf der Pause wieder.
* Pflegt der Kunde eine feste Abo-Vorlage (``CustomerAboItem``), wird diese
  verwendet statt der letzten Bestellung - eine einmalige Sonderbestellung (z. B.
  Sommerfest) verfaelscht das naechste Abo nicht.
* Ein optionaler fester Liefer-Wochentag (``abo_weekday``, 0=Mo..6=So) richtet das
  vorgeschlagene Lieferdatum automatisch auf den naechsten passenden Tag aus.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..kern.regeln.zeitfenster import zeitfenster_vorschlag
from ..models import Customer, CustomerAboItem, Order, Product
from ..schemas import OrderCreate, OrderLineCreate
from .number_suggestion_service import suggest_order_number
from .order_service import create_order, latest_order_for_customer, resolve_line_unit_price

ABO_WEEKDAY_LABELS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")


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
    source_label: str = "Letzte Bestellung"
    abo_weekday: int | None = None


def is_customer_paused(customer: Customer, today: date | None = None) -> bool:
    """True, solange ``pause_until`` gueltig und >= heute ist."""
    until = (customer.pause_until or "").strip()[:10]
    if not until:
        return False
    ref = (today or date.today()).isoformat()
    return until >= ref


def suggest_abo_delivery_date(weekday: int | None, today: date | None = None) -> str:
    """Naechstes passendes Lieferdatum ab heute (inkl. heute, wenn der Wochentag stimmt)."""
    ref = today or date.today()
    if weekday is None or not (0 <= weekday <= 6):
        return ref.isoformat()
    delta = (weekday - ref.weekday()) % 7
    return (ref + timedelta(days=delta)).isoformat()


def list_abo_items(session: Session, customer_id: int) -> list[CustomerAboItem]:
    return list(
        session.scalars(
            select(CustomerAboItem)
            .options(selectinload(CustomerAboItem.product))
            .where(CustomerAboItem.customer_id == customer_id)
            .order_by(CustomerAboItem.sort_order, CustomerAboItem.id)
        )
    )


def save_abo_items(
    session: Session,
    customer_id: int,
    items: list[tuple[int, int]],
) -> list[CustomerAboItem]:
    """Speichert die feste Abo-Vorlage eines Kunden als ``[(product_id, quantity), ...]``."""
    session.query(CustomerAboItem).filter(CustomerAboItem.customer_id == customer_id).delete(
        synchronize_session=False
    )
    saved: list[CustomerAboItem] = []
    for index, (product_id, quantity) in enumerate(items):
        if quantity <= 0:
            continue
        product = session.get(Product, product_id)
        if product is None:
            continue
        row = CustomerAboItem(
            customer_id=customer_id,
            product_id=product.id,
            product_name=product.name,
            quantity=int(quantity),
            sort_order=index,
        )
        session.add(row)
        saved.append(row)
    session.commit()
    return list_abo_items(session, customer_id)


def copy_last_order_to_abo_items(session: Session, customer_id: int) -> list[CustomerAboItem]:
    """Uebernimmt die lieferbaren Artikel der letzten Bestellung als feste Abo-Vorlage."""
    last = latest_order_for_customer(session, customer_id)
    if last is None:
        raise ValueError("Für diesen Kunden gibt es noch keine Bestellung als Vorlage.")
    lines, _skipped = _usable_lines(last)
    if not lines:
        raise ValueError("Die letzte Bestellung enthält keine aktiven Artikel mit Menge > 0.")
    return save_abo_items(session, customer_id, [(line.product_id, line.quantity) for line in lines])


def _usable_lines(order: Order) -> tuple[list, list[str]]:
    usable, skipped = [], []
    for line in order.lines:
        if line.product is None or not line.product.is_active or line.quantity <= 0:
            if line.quantity > 0:
                skipped.append(line.product_name)
            continue
        usable.append(line)
    return usable, skipped


def _usable_abo_items(abo_items: list[CustomerAboItem]) -> tuple[list[CustomerAboItem], list[str]]:
    usable, skipped = [], []
    for item in abo_items:
        if item.product is None or not item.product.is_active or item.quantity <= 0:
            if item.quantity > 0:
                skipped.append(item.product_name)
            continue
        usable.append(item)
    return usable, skipped


def _due_customers(session: Session, today: date) -> list[Customer]:
    candidates = list(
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
    return [customer for customer in candidates if not is_customer_paused(customer, today)]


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
        fixed_items = list_abo_items(session, customer.id)
        last = latest_order_for_customer(session, customer.id)
        if fixed_items:
            usable_fixed, skipped = _usable_abo_items(fixed_items)
            summary = (
                ", ".join(f"{item.quantity} × {item.product.name}" for item in usable_fixed)
                or "keine lieferbaren Artikel"
            )
            total_cents = sum(
                item.quantity * (item.product.standard_price_cents + item.product.default_deposit_cents)
                for item in usable_fixed
            )
            vorschlaege.append(
                AboVorschlag(
                    customer_id=customer.id,
                    customer_name=customer.name,
                    due_date=customer.next_contact_date,
                    last_order_number=last.order_number if last else "",
                    last_delivery_date=last.delivery_date if last else "",
                    summary=summary,
                    total_cents=total_cents,
                    abo_note=customer.abo_note or "",
                    skipped=skipped,
                    source_label="Feste Abo-Vorlage",
                    abo_weekday=customer.abo_weekday,
                )
            )
            continue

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
                source_label="Letzte Bestellung",
                abo_weekday=customer.abo_weekday,
            )
        )
    return vorschlaege


def abo_bestellungen_anlegen(
    session: Session, customer_ids: list[int], delivery_date: str, today: date | None = None
) -> list[Order]:
    """Legt fuer die gewaehlten Abo-Kunden offene Bestellungen an (feste Vorlage vor letzter Bestellung)."""
    today = today or date.today()
    orders = []
    for customer_id in customer_ids:
        customer = session.get(Customer, customer_id)
        if customer is None or is_customer_paused(customer, today) or _has_open_order(session, customer_id):
            continue
        last = latest_order_for_customer(session, customer_id)
        fixed_items = list_abo_items(session, customer_id)
        if fixed_items:
            usable_fixed, _skipped = _usable_abo_items(fixed_items)
            if not usable_fixed:
                continue
            order_lines = [
                OrderLineCreate(
                    product_id=item.product.id,
                    quantity=item.quantity,
                    unit_price_cents=item.product.standard_price_cents,
                    deposit_cents=item.product.default_deposit_cents,
                    vat_rate_percent=item.product.vat_rate_percent,
                )
                for item in usable_fixed
            ]
        else:
            if last is None:
                continue
            lines, _skipped = _usable_lines(last)
            if not lines:
                continue
            order_lines = [
                OrderLineCreate(
                    product_id=line.product_id,
                    quantity=line.quantity,
                    unit_price_cents=resolve_line_unit_price(line),
                    deposit_cents=line.deposit_cents,
                    price_is_override=line.price_is_override,
                    vat_rate_percent=line.vat_rate_percent,
                )
                for line in lines
            ]

        payload = OrderCreate(
            order_number=suggest_order_number(session, fallback_date=delivery_date),
            customer_id=customer_id,
            order_date=today.isoformat(),
            delivery_date=delivery_date,
            delivery_slot=zeitfenster_vorschlag(last.delivery_slot if last else None, customer.opening_hours) or None,
            lines=order_lines,
        )
        orders.append(create_order(session, payload))
    return orders
