"""Morgen-Stapel: alle offenen Bestellungen eines Liefertages gesammelt zu Lieferscheinen machen.

Analog ``sammelabrechnung_service``: erst Vorschau mit Summe, Lieferpauschale und
Hinweisen, dann bewusste Bestaetigung. Jeder Lieferschein zieht Live-Preise aus dem
Artikelstamm, uebernimmt ggf. den festen Kundenzuschlag als ``is_surcharge=True``
und nutzt die zentrale Lieferpauschalen-Regel.
"""

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..kern.regeln.beleg import BelegParameter, PfandRueckgabe, Position, berechne_beleg
from ..kern.regeln.lieferpauschale import lieferpauschale_vorschlag
from ..models import DEFAULT_VAT_RATE_PERCENT, Document, Order, OrderLine
from ..schemas import DocumentLineItem
from .belegausgabe_service import beleg_ausgeben
from .number_suggestion_service import suggest_document_number
from .order_service import (
    _document_deposit_returns,
    _document_line_items,
    create_order_delivery_order,
    line_vat_rate,
    resolve_line_unit_price,
)
from .schreibsperre import schreibsperre
from .settings_service import get_fee_cents, get_fee_threshold, is_auto_fee_enabled


@dataclass(frozen=True, slots=True)
class SammelLieferscheinVorschlag:
    order_id: int
    order_number: str
    customer_name: str
    delivery_date: str
    delivery_slot: str
    carrier_count: int
    total_cents: int
    delivery_fee_enabled: bool
    delivery_fee_cents: int
    ok: bool
    reason: str = ""
    hint: str = ""


def _order_line_items_with_surcharge(order: Order) -> list[DocumentLineItem]:
    items = _document_line_items(order)
    customer = order.customer
    if customer is not None and (customer.surcharge_cents or 0) > 0:
        label = (customer.surcharge_label or "").strip() or "Zuschlag"
        items.append(
            DocumentLineItem(
                name=label,
                quantity=1,
                unit_price_cents=int(customer.surcharge_cents),
                deposit_cents=0,
                vat_rate_percent=DEFAULT_VAT_RATE_PERCENT,
                is_surcharge=True,
            )
        )
    return items


def sammel_lieferschein_vorschau(session: Session, target_date: str) -> list[SammelLieferscheinVorschlag]:
    """Alle noch offenen Bestellungen (``status == 'geplant'``) fuer ``target_date``."""
    orders = list(
        session.scalars(
            select(Order)
            .options(
                selectinload(Order.customer),
                selectinload(Order.lines).selectinload(OrderLine.product),
                selectinload(Order.deposit_returns),
            )
            .where(Order.delivery_date == target_date)
            .where(Order.status == "geplant")
            .where(Order.number_released == False)  # noqa: E712
            .order_by(Order.delivery_slot, Order.order_number)
        )
    )
    auto_fee = is_auto_fee_enabled(session)
    threshold = get_fee_threshold(session)
    fee_cents = get_fee_cents(session)

    proposals: list[SammelLieferscheinVorschlag] = []
    for order in orders:
        customer = order.customer
        positive_lines = [line for line in order.lines if line.quantity > 0]
        if not positive_lines:
            proposals.append(
                SammelLieferscheinVorschlag(
                    order_id=order.id,
                    order_number=order.order_number,
                    customer_name=customer.name if customer else "",
                    delivery_date=order.delivery_date,
                    delivery_slot=order.delivery_slot or "",
                    carrier_count=0,
                    total_cents=0,
                    delivery_fee_enabled=False,
                    delivery_fee_cents=fee_cents,
                    ok=False,
                    reason="keine Artikel mit Menge > 0",
                )
            )
            continue

        carrier_count = sum(line.quantity for line in positive_lines)
        no_fee = bool(customer.no_delivery_fee) if customer else False
        fee_enabled = auto_fee and lieferpauschale_vorschlag(carrier_count, threshold, no_fee)

        line_items = _order_line_items_with_surcharge(order)
        deposit_returns = _document_deposit_returns(order)
        totals = berechne_beleg(
            positionen=[
                Position(
                    item.name,
                    item.quantity,
                    item.unit_price_cents,
                    item.deposit_cents,
                    item.vat_rate_percent / 100,
                    ist_zuschlag=item.is_surcharge,
                )
                for item in line_items
            ],
            ruecknahmen=[
                PfandRueckgabe(ret.name, ret.quantity, ret.deposit_cents) for ret in deposit_returns
            ],
            parameter=BelegParameter(
                lieferpauschale_aktiv=fee_enabled,
                lieferpauschale_cents=fee_cents,
                mwst_satz=DEFAULT_VAT_RATE_PERCENT / 100,
                preise_netto=bool(customer.prices_net) if customer else False,
            ),
        )

        hints: list[str] = []
        if customer and not (customer.address or "").strip():
            hints.append("Adresse fehlt")
        if fee_enabled:
            hints.append(f"Lieferpauschale {fee_cents / 100:.2f} €".replace(".", ","))
        if customer and (customer.surcharge_cents or 0) > 0:
            label = (customer.surcharge_label or "").strip() or "Zuschlag"
            hints.append(f"+ {label}")

        proposals.append(
            SammelLieferscheinVorschlag(
                order_id=order.id,
                order_number=order.order_number,
                customer_name=customer.name if customer else "",
                delivery_date=order.delivery_date,
                delivery_slot=order.delivery_slot or "",
                carrier_count=carrier_count,
                total_cents=totals.brutto_cents,
                delivery_fee_enabled=fee_enabled,
                delivery_fee_cents=fee_cents,
                ok=True,
                hint=", ".join(hints),
            )
        )
    return proposals


def sammel_lieferscheine_erstellen(
    session: Session,
    proposals: list[SammelLieferscheinVorschlag],
    assets: set[str],
    progress_callback: Callable[[int, int, str], None] | None = None,
) -> list[Document]:
    """Erstellt Lieferscheine fuer alle ``ok``-Vorschlaege; Nummern fortlaufend vorgeschlagen."""
    ready = [proposal for proposal in proposals if proposal.ok]
    created: list[Document] = []
    total = len(ready)
    for index, proposal in enumerate(ready, start=1):
        if progress_callback is not None:
            progress_callback(index, total, proposal.customer_name)
        schreibsperre(session)
        order = session.get(Order, proposal.order_id)
        if order is None or order.status != "geplant":
            continue
        number = suggest_document_number(session, "Lieferschein", fallback_date=proposal.delivery_date)
        line_items = _order_line_items_with_surcharge(order)
        deposit_returns = _document_deposit_returns(order)
        comment = (order.customer.delivery_notes or "").strip() or None if order.customer else None
        delivery_note = create_order_delivery_order(
            session,
            order.id,
            number,
            line_items=line_items,
            deposit_returns=deposit_returns,
            delivery_fee_enabled=proposal.delivery_fee_enabled,
            delivery_fee_cents=proposal.delivery_fee_cents,
            delivery_comment=comment,
            assets=set(),
        )
        for asset in sorted(assets, key=lambda name: name != "pdf"):
            try:
                beleg_ausgeben(session, delivery_note.id, asset)
            except Exception:  # noqa: BLE001 - Beleg ist gespeichert, Datei laesst sich nachholen
                session.rollback()
        created.append(delivery_note)
    return created
