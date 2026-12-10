import re

from sqlalchemy.orm import Session
from sqlalchemy import select

from ..kern.regeln.adresse import fasse_adresse_zusammen, zerlege_adresse
from ..models import Customer, MasterDataChange
from ..schemas import CustomerCreate
from .audit_service import list_master_data_changes, log_master_data_change
from .schreibsperre import mit_schreibsperre


CUSTOMER_NUMBER_PREFIX = "K-"
_NUMBER_TAIL = re.compile(r"(\d+)$")


def suggest_customer_number(session: Session) -> str:
    """Naechste Nummer nach der hoechsten vorhandenen (K-00001, K-00002 ...)."""
    highest = 0
    for (number,) in session.execute(select(Customer.customer_number).where(Customer.customer_number.is_not(None))):
        match = _NUMBER_TAIL.search(number or "")
        if match and (number or "").startswith(CUSTOMER_NUMBER_PREFIX):
            highest = max(highest, int(match.group(1)))
    return f"{CUSTOMER_NUMBER_PREFIX}{highest + 1:05d}"


def _check_customer_number(session: Session, number: str, own_id: int | None = None) -> None:
    holder = session.scalar(select(Customer).where(Customer.customer_number == number))
    if holder is not None and holder.id != own_id:
        raise ValueError(f"Kundennummer {number} ist schon vergeben ({holder.name}).")


def _sync_address_fields(data: dict, current: Customer | None = None) -> None:
    """Haelt address und (street, postal_code, city) in beide Richtungen konsistent."""
    structured_keys = ("street", "postal_code", "city")
    has_structured_input = any(key in data for key in structured_keys)
    has_address_input = "address" in data

    if has_structured_input and any((data.get(key) or "").strip() for key in structured_keys):
        street = data.get("street", current.street if current else None)
        postal_code = data.get("postal_code", current.postal_code if current else None)
        city = data.get("city", current.city if current else None)
        data["street"] = (street or "").strip() or None
        data["postal_code"] = (postal_code or "").strip() or None
        data["city"] = (city or "").strip() or None
        data["address"] = fasse_adresse_zusammen(data["street"], data["postal_code"], data["city"])
    elif has_structured_input and not has_address_input:
        street = data.get("street", current.street if current else None)
        postal_code = data.get("postal_code", current.postal_code if current else None)
        city = data.get("city", current.city if current else None)
        data["street"] = (street or "").strip() or None
        data["postal_code"] = (postal_code or "").strip() or None
        data["city"] = (city or "").strip() or None
        data["address"] = fasse_adresse_zusammen(data["street"], data["postal_code"], data["city"])
    elif has_address_input:
        street, postal_code, city = zerlege_adresse(data.get("address"))
        data["street"] = street
        data["postal_code"] = postal_code
        data["city"] = city


# Nummer pruefen und speichern ohne fremden PC dazwischen (Mehrplatzbetrieb).
@mit_schreibsperre
def create_customer(session: Session, payload: CustomerCreate) -> Customer:
    data = payload.model_dump()
    # Strukturierte Felder nur dann vorrangig nutzen, wenn mindestens eines gesetzt ist.
    if not any((data.get(k) or "").strip() for k in ("street", "postal_code", "city")):
        data.pop("street", None)
        data.pop("postal_code", None)
        data.pop("city", None)
    _sync_address_fields(data)
    number = (data.get("customer_number") or "").strip()
    if number:
        _check_customer_number(session, number)
    data["customer_number"] = number or suggest_customer_number(session)
    customer = Customer(**data)
    session.add(customer)
    session.commit()
    session.refresh(customer)
    return customer


# Beschriftungen der Kundenfelder, wie sie im Formular stehen (Rueckfragen, Vorschauen).
CUSTOMER_FIELD_LABELS = {
    "name": "Kunde",
    "customer_number": "Kundennummer",
    "folder_path": "Kundenordner",
    "address": "Adresse",
    "street": "Straße",
    "postal_code": "PLZ",
    "city": "Ort",
    "phone": "Telefon",
    "contact_name": "Kontaktperson",
    "contact_email": "Kontakt-E-Mail",
    "invoice_email": "Rechnungs-E-Mail",
    "payment_method": "Zahlart",
    "next_contact_date": "Nächster Kontakt",
    "delivery_notes": "Lieferhinweise",
    "opening_hours": "Öffnungszeiten",
    "delivery_address": "Lieferanschrift",
    "no_delivery_fee": "Keine Lieferpauschale",
    "prices_net": "Preise netto (Gewerbe)",
    "surcharge_label": "Zuschlag",
    "surcharge_cents": "Zuschlag Betrag",
    "internal_notes": "Interne Notizen",
    "rhythm_weeks": "Rhythmus",
    "priority": "Priorität",
    "abo_note": "Abo",
    "order_hint": "Hinweis bei Bestellung",
    "self_reporting": "Meldet sich selbst",
    "abo_active": "Abo-Kunde",
    "pause_until": "Pausiert bis",
    "abo_weekday": "Abo-Liefertag",
    "invoice_recipient_name": "Rechnungsempfänger",
    "invoice_recipient_line2": "Empfänger Zusatzzeile",
    "buyer_reference": "Käuferreferenz",
    "cost_center": "Kostenstelle",
    "supplier_number": "Unsere Lieferantennr.",
    "order_reference_required": "Bestellnummer Pflicht",
    "last_delivery_date": "Letzte Lieferung",
}


def similar_customers(session: Session, name: str) -> list[Customer]:
    """Aktive Kunden mit aehnlichem Namen (Dublettenwarnung beim Anlegen)."""
    from .automation_service import find_duplicate_risks

    labels = {risk.existing_label for risk in find_duplicate_risks(session, customer_name=name) if risk.entity_type == "customer"}
    return [customer for customer in list_active_customers(session) if customer.name in labels]


def list_customers(session: Session) -> list[Customer]:
    return list(session.scalars(select(Customer).order_by(Customer.name)))


def list_active_customers(session: Session) -> list[Customer]:
    return list(
        session.scalars(
            select(Customer)
            .where(Customer.is_active == True)  # noqa: E712
            .order_by(Customer.name)
        )
    )


def update_customer(session: Session, customer_id: int, payload: CustomerCreate) -> Customer:
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")

    # Nur ausdruecklich uebergebene Felder aendern: Das Formular kennt z. B. keine
    # Herkunft (source_file) und der Import keine Zahlart - beide duerfen nicht
    # still geloescht werden.
    changes = payload.model_dump(exclude_unset=True)
    _sync_address_fields(changes, current=customer)
    if "customer_number" in changes:
        changes["customer_number"] = (changes["customer_number"] or "").strip() or customer.customer_number
        _check_customer_number(session, changes["customer_number"], own_id=customer.id)
    for field, value in changes.items():
        old_value = getattr(customer, field)
        log_master_data_change(
            session,
            entity_type="customer",
            entity_id=customer.id,
            action="update",
            field_name=field,
            old_value=old_value,
            new_value=value,
            source=payload.source_file,
        )
        setattr(customer, field, value)
    session.commit()
    session.refresh(customer)
    return customer


def lieferhinweise_uebernehmen(
    session: Session,
    customer_id: int,
    lieferhinweise: str | None,
    quelle: str = "Lieferschein",
) -> list[str]:
    """Beim Lieferschein geaenderte Lieferhinweise in den Kundenstamm schreiben.

    Nur bei tatsaechlicher Aenderung; sie steht im Aenderungsprotokoll (Quelle
    "Lieferschein") und laesst sich am Kunden zuruecknehmen. Ein leeres Feld
    loescht den Hinweis. Rueckgabe: ``["Lieferhinweise"]`` oder ``[]``.
    """
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")
    wert = (lieferhinweise or "").strip() or None
    alt = customer.delivery_notes
    if ((alt or "").strip() or None) == wert:
        return []
    log_master_data_change(
        session,
        entity_type="customer",
        entity_id=customer.id,
        action="update",
        field_name="delivery_notes",
        old_value=alt,
        new_value=wert,
        source=quelle,
    )
    customer.delivery_notes = wert
    session.commit()
    return ["Lieferhinweise"]


def preise_netto_uebernehmen(
    session: Session,
    customer_id: int,
    preise_netto: bool,
    quelle: str = "Bestellung",
) -> bool:
    """Beim Bestellen oder Beleg-Erzeugen geaenderte Netto-Einstellung am Kunden merken.

    Nur bei tatsaechlicher Aenderung; landet im Aenderungsprotokoll und laesst sich
    jederzeit zuruecknehmen. Rueckgabe: True wenn geaendert, sonst False.
    """
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")
    neu = bool(preise_netto)
    alt = bool(customer.prices_net)
    if alt == neu:
        return False
    log_master_data_change(
        session,
        entity_type="customer",
        entity_id=customer.id,
        action="update",
        field_name="prices_net",
        old_value=alt,
        new_value=neu,
        source=quelle,
    )
    customer.prices_net = neu
    session.commit()
    return True


def archive_customer(session: Session, customer_id: int) -> Customer:
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")

    log_master_data_change(
        session,
        entity_type="customer",
        entity_id=customer.id,
        action="archive",
        field_name="is_active",
        old_value=customer.is_active,
        new_value=False,
    )
    customer.is_active = False
    session.commit()
    session.refresh(customer)
    return customer


def restore_customer(session: Session, customer_id: int) -> Customer:
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")

    log_master_data_change(
        session,
        entity_type="customer",
        entity_id=customer.id,
        action="restore",
        field_name="is_active",
        old_value=customer.is_active,
        new_value=True,
    )
    customer.is_active = True
    session.commit()
    session.refresh(customer)
    return customer


def list_customer_changes(session: Session, customer_id: int) -> list[MasterDataChange]:
    return list_master_data_changes(session, "customer", customer_id)


def revert_customer_change(session: Session, change_id: int) -> Customer:
    change = session.get(MasterDataChange, change_id)
    if change is None or change.entity_type != "customer":
        raise ValueError("Aenderung wurde nicht gefunden.")
    customer = session.get(Customer, change.entity_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")
    setattr(customer, change.field_name, _deserialize_customer_value(change.field_name, change.old_value))
    log_master_data_change(
        session,
        entity_type="customer",
        entity_id=customer.id,
        action="revert",
        field_name=change.field_name,
        old_value=change.new_value,
        new_value=change.old_value,
        source=f"revert:{change.id}",
    )
    session.commit()
    session.refresh(customer)
    return customer


def _deserialize_customer_value(field_name: str, value: str | None):
    if field_name in {"is_active"}:
        return value == "True"
    if field_name in {"source_row"}:
        return int(value) if value not in (None, "") else None
    return value
