"""Kunden zusammenfuehren: Dubletten aufloesen (Dolibarr D17, Entscheidung E9).

Der entfallende Kunde gibt seine Bestellungen, Belege, Kontakte und letzten Mengen an
den bleibenden Kunden ab; leere Felder werden ergaenzt, Notizen angehaengt. Der
entfallende Kunde wird archiviert, nicht geloescht - so bleibt nachvollziehbar, was
war, und "Wiederherstellen" ist moeglich. Gedruckte Belege behalten ihre Kopfdaten
(Name und Anschrift vom Tag der Erstellung). Alles laeuft in einer Transaktion.
"""

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..kern.regeln.zusammenfuehren import Zusammenfuehrung, fuehre_felder_zusammen
from ..models import Customer, CustomerAboItem, CustomerAssortmentItem, CustomerContact, Document, Order
from .audit_service import log_master_data_change
from .customer_service import CUSTOMER_FIELD_LABELS

# Felder, die beim Zusammenfuehren betrachtet werden, in Anzeigereihenfolge.
MERGE_FIELDS = (
    "address",
    "phone",
    "contact_name",
    "contact_email",
    "invoice_email",
    "payment_method",
    "next_contact_date",
    "delivery_notes",
    "opening_hours",
    "delivery_address",
    "no_delivery_fee",
    "prices_net",
    "surcharge_label",
    "surcharge_cents",
    "internal_notes",
    "rhythm_weeks",
    "priority",
    "abo_note",
    "order_hint",
    "last_delivery_date",
    "self_reporting",
    "abo_active",
)


@dataclass(frozen=True, slots=True)
class MergePreview:
    keep_name: str
    remove_name: str
    orders: int
    documents: int
    contacts: int
    assortment_items: int
    # Beschriftungen der Felder, die beim bleibenden Kunden ergaenzt werden
    filled_fields: list[str] = field(default_factory=list)
    # (Beschriftung, Wert des bleibenden, Wert des entfallenden) - der bleibende Wert gilt
    differences: list[tuple[str, str, str]] = field(default_factory=list)


def _label(field_name: str) -> str:
    return CUSTOMER_FIELD_LABELS.get(field_name, field_name)


def _pair(session: Session, keep_id: int, remove_id: int) -> tuple[Customer, Customer]:
    if keep_id == remove_id:
        raise ValueError("Ein Kunde kann nicht mit sich selbst zusammengeführt werden.")
    keep, remove = session.get(Customer, keep_id), session.get(Customer, remove_id)
    if keep is None or remove is None:
        raise ValueError("Kunde wurde nicht gefunden.")
    return keep, remove


def _field_merge(keep: Customer, remove: Customer) -> Zusammenfuehrung:
    return fuehre_felder_zusammen(
        {name: getattr(keep, name) for name in MERGE_FIELDS},
        {name: getattr(remove, name) for name in MERGE_FIELDS},
    )


def _movable_assortment(session: Session, keep_id: int, remove_id: int) -> list[CustomerAssortmentItem]:
    """Letzte Mengen des entfallenden Kunden, die der bleibende noch nicht hat."""
    own = list(session.scalars(select(CustomerAssortmentItem).where(CustomerAssortmentItem.customer_id == keep_id)))
    own_products = {item.product_id for item in own if item.product_id is not None}
    own_names = {item.source_product_name.strip().casefold() for item in own}
    return [
        item
        for item in session.scalars(
            select(CustomerAssortmentItem).where(CustomerAssortmentItem.customer_id == remove_id)
        )
        if item.product_id not in own_products and item.source_product_name.strip().casefold() not in own_names
    ]


def _count(session: Session, model, customer_id: int) -> int:
    return int(session.scalar(select(func.count(model.id)).where(model.customer_id == customer_id)) or 0)


def preview_merge(session: Session, keep_id: int, remove_id: int) -> MergePreview:
    """Was beim Zusammenfuehren passieren wuerde - aendert nichts."""
    keep, remove = _pair(session, keep_id, remove_id)
    merged = _field_merge(keep, remove)
    return MergePreview(
        keep_name=keep.name,
        remove_name=remove.name,
        orders=_count(session, Order, remove_id),
        documents=_count(session, Document, remove_id),
        contacts=_count(session, CustomerContact, remove_id),
        assortment_items=len(_movable_assortment(session, keep_id, remove_id)),
        filled_fields=[_label(name) for name in MERGE_FIELDS if name in merged.aenderungen],
        differences=[
            (_label(name), str(merged.unterschiede[name][0]), str(merged.unterschiede[name][1]))
            for name in MERGE_FIELDS
            if name in merged.unterschiede
        ],
    )


def merge_customers(session: Session, keep_id: int, remove_id: int, today: date | None = None) -> MergePreview:
    """Fuehrt ``remove_id`` in ``keep_id`` ueber und archiviert den entfallenden Kunden."""
    preview = preview_merge(session, keep_id, remove_id)
    keep, remove = _pair(session, keep_id, remove_id)
    try:
        for name, value in _field_merge(keep, remove).aenderungen.items():
            log_master_data_change(
                session, entity_type="customer", entity_id=keep.id, action="merge", field_name=name,
                old_value=getattr(keep, name), new_value=value, source=f"Kunde {remove.customer_number or remove.id}",
            )
            setattr(keep, name, value)
        for item in _movable_assortment(session, keep_id, remove_id):
            item.customer_id = keep.id
        for model in (Order, Document, CustomerContact, CustomerAboItem):
            for row in session.scalars(select(model).where(model.customer_id == remove_id)):
                row.customer_id = keep.id
        note = (
            f"Zusammengeführt mit {keep.customer_number or ''} {keep.name}".replace("  ", " ")
            + f" am {(today or date.today()).strftime('%d.%m.%Y')}."
        )
        log_master_data_change(
            session, entity_type="customer", entity_id=remove.id, action="merge", field_name="is_active",
            old_value=remove.is_active, new_value=False, source=f"Kunde {keep.customer_number or keep.id}",
        )
        remove.internal_notes = f"{remove.internal_notes.strip()} | {note}" if (remove.internal_notes or "").strip() else note
        remove.is_active = False
        # Der archivierte Kunde darf nicht mehr auf der Anrufliste stehen.
        remove.next_contact_date = None
        session.commit()
    except Exception:
        session.rollback()
        raise
    return preview
