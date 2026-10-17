"""Anrufe und Wiedervorlage (Plan R3.1, Odoo "Erledigt und naechste planen").

Ein erledigter Anruf wird mit Ergebnis protokolliert; der naechste Kontakt folgt
aus dem Rhythmus des Kunden (Wochen) bzw. dem Standard aus den Einstellungen.
"""

from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..kern.regeln.wiedervorlage import ERGEBNISSE, kontakt_nach_lieferung, naechster_kontakt
from ..models import Customer, CustomerContact
from .audit_service import log_master_data_change
from .settings_service import get_default_rhythm_weeks


def effective_rhythm_weeks(session: Session, customer: Customer) -> int:
    return customer.rhythm_weeks or get_default_rhythm_weeks(session)


def suggest_next_contact(session: Session, customer_id: int, result: str, today: date | None = None) -> str:
    customer = _customer(session, customer_id)
    return naechster_kontakt(result, today or date.today(), effective_rhythm_weeks(session, customer)).isoformat()


def record_contact(
    session: Session,
    customer_id: int,
    result: str,
    note: str | None = None,
    next_contact_date: str | None = None,
    today: date | None = None,
) -> CustomerContact:
    """Anruf erledigt: Verlauf schreiben und die Wiedervorlage setzen."""
    if result not in ERGEBNISSE:
        raise ValueError("Unbekanntes Ergebnis.")
    customer = _customer(session, customer_id)
    today = today or date.today()
    next_date = next_contact_date or suggest_next_contact(session, customer_id, result, today)
    contact = CustomerContact(
        customer_id=customer.id,
        contact_date=today.isoformat(),
        result=result,
        note=(note or "").strip() or None,
        next_contact_date=next_date,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    session.add(contact)
    _set_next_contact(session, customer, next_date, source=f"Anruf: {ERGEBNISSE[result]}")
    session.commit()
    session.refresh(contact)
    return contact


def list_contacts(session: Session, customer_id: int) -> list[CustomerContact]:
    return list(
        session.scalars(
            select(CustomerContact)
            .where(CustomerContact.customer_id == customer_id)
            .order_by(CustomerContact.contact_date.desc(), CustomerContact.id.desc())
        )
    )


def log_order_contact(session: Session, customer: Customer, order_number: str, today: date | None = None) -> None:
    """Eine neue Bestellung ist ein Kontakt: im Verlauf "bestellt" vermerken.

    Die Wiedervorlage setzt ``apply_delivery_to_planning`` (Lieferung + Rhythmus).
    """
    session.add(
        CustomerContact(
            customer_id=customer.id,
            contact_date=(today or date.today()).isoformat(),
            result="bestellt",
            note=f"Bestellung {order_number}",
            next_contact_date=customer.next_contact_date,
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
    )


def apply_delivery_to_planning(session: Session, customer: Customer, delivery_date: str) -> None:
    """Neue Bestellung: naechster Kontakt = Lieferung + Rhythmus (wie die Excel-Liste)."""
    try:
        delivery = date.fromisoformat(delivery_date)
    except (TypeError, ValueError):
        return
    next_date = kontakt_nach_lieferung(delivery, effective_rhythm_weeks(session, customer)).isoformat()
    _set_next_contact(session, customer, next_date, source="Bestellung")
    if not customer.last_delivery_date or delivery_date > customer.last_delivery_date:
        customer.last_delivery_date = delivery_date


def _set_next_contact(session: Session, customer: Customer, next_date: str, source: str) -> None:
    log_master_data_change(
        session,
        entity_type="customer",
        entity_id=customer.id,
        action="update",
        field_name="next_contact_date",
        old_value=customer.next_contact_date,
        new_value=next_date,
        source=source,
    )
    customer.next_contact_date = next_date


def _customer(session: Session, customer_id: int) -> Customer:
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")
    return customer
