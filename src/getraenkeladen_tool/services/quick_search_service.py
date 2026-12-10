"""Globale Schnellsuche (Strg+K) ueber Kunden, Bestellungen, Lieferscheine und Rechnungen.

Erkennt ausserdem QR-Scans vom Lieferschein (``GW-LS:<Lieferscheinnummer>``) und
setzt offene Ruecklaeufe direkt ganz nach oben, damit ein Handscanner von ueberall im
Programm sofort in den passenden Ruecklauf springen kann.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..kern.regeln.scan import parse_lieferschein_scan
from ..kern.regeln.suche import passt, trefferguete
from ..models import Customer, Document, Order


@dataclass(frozen=True, slots=True)
class QuickSearchHit:
    kind: str  # "return_open" | "customer" | "order" | "delivery_note" | "invoice"
    entity_id: int
    title: str
    subtitle: str
    badge: str


def quick_search(session: Session, query: str, limit: int = 20) -> list[QuickSearchHit]:
    raw = (query or "").strip()
    if not raw:
        return []

    scanned = parse_lieferschein_scan(raw)
    effective = scanned or raw
    hits: list[tuple[tuple, QuickSearchHit]] = []

    # 1. Belege (Lieferscheine, Rechnungen, Gutschriften)
    documents = list(
        session.scalars(
            select(Document)
            .options(selectinload(Document.customer), selectinload(Document.order))
            .where(Document.number_released == False)  # noqa: E712
            .order_by(Document.id.desc())
            .limit(400)
        )
    )
    for doc in documents:
        customer_name = doc.customer_name or (doc.customer.name if doc.customer else "")
        if scanned is not None:
            if doc.document_number.strip().lower() != scanned.strip().lower():
                continue
            rank_val = (0, 0)
        else:
            found_rank = trefferguete(effective, doc.document_number, customer_name)
            if found_rank is None:
                continue
            rank_val = found_rank if isinstance(found_rank, tuple) else (int(found_rank),)

        if doc.document_type == "Lieferschein":
            is_open_return = bool(
                doc.order is not None and doc.order.status == "lieferauftrag_erstellt"
            )
            if is_open_return:
                hits.append(
                    (
                        (0 if scanned else 1, rank_val, doc.document_number),
                        QuickSearchHit(
                            kind="return_open",
                            entity_id=doc.order_id,
                            title=f"{doc.document_number} · {customer_name}",
                            subtitle=f"Offener Rücklauf · geliefert am {doc.delivery_date or '–'}",
                            badge="Rücklauf",
                        ),
                    )
                )
            else:
                hits.append(
                    (
                        (0 if scanned else 3, rank_val, doc.document_number),
                        QuickSearchHit(
                            kind="delivery_note",
                            entity_id=doc.id,
                            title=f"{doc.document_number} · {customer_name}",
                            subtitle=f"Lieferschein vom {doc.delivery_date or '–'}",
                            badge="Lieferschein",
                        ),
                    )
                )
        else:
            hits.append(
                (
                    (3, rank_val, doc.document_number),
                    QuickSearchHit(
                        kind="invoice",
                        entity_id=doc.id,
                        title=f"{doc.document_number} · {customer_name}",
                        subtitle=f"{doc.document_type} vom {doc.document_date or doc.delivery_date or '–'}",
                        badge=doc.document_type,
                    ),
                )
            )

    if scanned is not None:
        hits.sort(key=lambda entry: entry[0])
        return [hit for _key, hit in hits[:limit]]

    # 2. Kunden (aktiv)
    customers = list(
        session.scalars(
            select(Customer)
            .where(Customer.is_active == True)  # noqa: E712
            .order_by(Customer.name)
        )
    )
    for customer in customers:
        rank_val = trefferguete(
            effective,
            customer.name,
            customer.customer_number or "",
            customer.address or "",
            customer.phone or "",
        )
        if rank_val is None:
            continue
        rank_tuple = rank_val if isinstance(rank_val, tuple) else (int(rank_val),)
        sub_parts = [part for part in (customer.customer_number, customer.address, customer.phone) if part]
        hits.append(
            (
                (1, rank_tuple, customer.name),
                QuickSearchHit(
                    kind="customer",
                    entity_id=customer.id,
                    title=customer.name,
                    subtitle=" · ".join(sub_parts) or "Kunde",
                    badge="Kunde",
                ),
            )
        )

    # 3. Bestellungen (aktiv, letzte 300)
    orders = list(
        session.scalars(
            select(Order)
            .options(selectinload(Order.customer))
            .where(Order.status != "archiviert")
            .where(Order.number_released == False)  # noqa: E712
            .order_by(Order.id.desc())
            .limit(300)
        )
    )
    for order in orders:
        customer_name = order.customer.name if order.customer else ""
        if not passt(effective, order.order_number, customer_name):
            continue
        found_rank = trefferguete(effective, order.order_number, customer_name)
        rank_tuple = (
            found_rank if isinstance(found_rank, tuple) else (int(found_rank),)
        ) if found_rank is not None else (9,)
        hits.append(
            (
                (2, rank_tuple, order.order_number),
                QuickSearchHit(
                    kind="order",
                    entity_id=order.id,
                    title=f"{order.order_number} · {customer_name}",
                    subtitle=f"Lieferung {order.delivery_date or '–'}",
                    badge="Bestellung",
                ),
            )
        )

    hits.sort(key=lambda entry: entry[0])
    return [hit for _key, hit in hits[:limit]]
