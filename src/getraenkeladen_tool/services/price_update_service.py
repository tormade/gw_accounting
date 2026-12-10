"""Preisaenderungs-Assistent fuer Brauerei- oder Lieferanten-Preiserhoehungen.

Berechnet neue Artikelpreise (fester Betrag oder Prozent, kaufmaennisch gerundet)
als Vorschau, zeigt betroffene Kunden mit eigenem Sonderpreis sowie offene
Bestellungen und schreibt jede Aenderung ins Aenderungsprotokoll (rueckgaengig machbar).
"""

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Customer, CustomerAssortmentItem, Order, OrderLine, Product
from .audit_service import log_master_data_change
from .schreibsperre import mit_schreibsperre


@dataclass(frozen=True, slots=True)
class PriceChangePreview:
    product_id: int
    product_name: str
    article_number: str
    old_price_cents: int
    new_price_cents: int
    diff_cents: int
    custom_price_customers: list[str] = field(default_factory=list)
    open_order_count: int = 0


def _compute_new_price_cents(old_cents: int, *, delta_cents: int = 0, percent: float = 0.0) -> int:
    if percent:
        factor = Decimal("1") + (Decimal(str(percent)) / Decimal("100"))
        scaled = (Decimal(old_cents) * factor).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        result = int(scaled) + int(delta_cents)
    else:
        result = int(old_cents) + int(delta_cents)
    return max(0, result)


def preview_bulk_price_change(
    session: Session,
    product_ids: list[int],
    *,
    delta_cents: int = 0,
    percent: float = 0.0,
) -> list[PriceChangePreview]:
    """Erstellt eine Vorschau geaenderter Artikelpreise samt Sonderpreis- und Bestellhinweisen."""
    if not product_ids:
        return []
    products = list(
        session.scalars(
            select(Product)
            .where(Product.id.in_(product_ids))
            .where(Product.is_active == True)  # noqa: E712
            .order_by(Product.name)
        )
    )
    if not products:
        return []

    ids = [product.id for product in products]
    # Kunden mit festem Sonderpreis (price_decision == 'excel') fuer diese Artikel
    override_rows = session.execute(
        select(CustomerAssortmentItem.product_id, Customer.name)
        .join(Customer, Customer.id == CustomerAssortmentItem.customer_id)
        .where(CustomerAssortmentItem.product_id.in_(ids))
        .where(CustomerAssortmentItem.is_active == True)  # noqa: E712
        .where(Customer.is_active == True)  # noqa: E712
        .where(CustomerAssortmentItem.price_decision == "excel")
        .order_by(Customer.name)
    ).all()
    overrides_by_product: dict[int, list[str]] = {}
    for product_id, customer_name in override_rows:
        overrides_by_product.setdefault(int(product_id), []).append(str(customer_name))

    # Offene Bestellungen je Artikel (ziehen beim Beleg automatisch den neuen Preis)
    open_order_rows = session.execute(
        select(OrderLine.product_id, func.count(func.distinct(Order.id)))
        .join(Order, Order.id == OrderLine.order_id)
        .where(OrderLine.product_id.in_(ids))
        .where(OrderLine.quantity > 0)
        .where(Order.status == "geplant")
        .where(Order.number_released == False)  # noqa: E712
        .group_by(OrderLine.product_id)
    ).all()
    open_orders_by_product = {int(pid): int(cnt) for pid, cnt in open_order_rows}

    previews: list[PriceChangePreview] = []
    for product in products:
        new_cents = _compute_new_price_cents(
            product.standard_price_cents,
            delta_cents=delta_cents,
            percent=percent,
        )
        previews.append(
            PriceChangePreview(
                product_id=product.id,
                product_name=product.name,
                article_number=product.article_number or "",
                old_price_cents=product.standard_price_cents,
                new_price_cents=new_cents,
                diff_cents=new_cents - product.standard_price_cents,
                custom_price_customers=overrides_by_product.get(product.id, []),
                open_order_count=open_orders_by_product.get(product.id, 0),
            )
        )
    return previews


@mit_schreibsperre
def apply_bulk_price_change(
    session: Session,
    previews: list[PriceChangePreview],
    *,
    source: str = "Sammel-Preisanpassung",
) -> int:
    """Uebernimmt die bestaetigten neuen Preise und protokolliert jede Aenderung im Verlauf."""
    changed = 0
    for entry in previews:
        if entry.new_price_cents == entry.old_price_cents:
            continue
        product = session.get(Product, entry.product_id)
        if product is None:
            continue
        old_value = product.standard_price_cents
        if old_value == entry.new_price_cents:
            continue
        log_master_data_change(
            session,
            entity_type="product",
            entity_id=product.id,
            action="update",
            field_name="standard_price_cents",
            old_value=old_value,
            new_value=entry.new_price_cents,
            source=source,
        )
        product.standard_price_cents = entry.new_price_cents
        changed += 1
    if changed:
        session.commit()
    return changed
