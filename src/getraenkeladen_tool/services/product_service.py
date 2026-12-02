from sqlalchemy.orm import Session
from sqlalchemy import func, select

from ..models import CustomerAssortmentItem, MasterDataChange, Order, OrderLine, Product
from ..schemas import ProductCreate
from .audit_service import list_master_data_changes, log_master_data_change


def create_product(session: Session, payload: ProductCreate) -> Product:
    product = Product(**payload.model_dump())
    session.add(product)
    session.commit()
    session.refresh(product)
    return product


def list_active_products(session: Session) -> list[Product]:
    return list(
        session.scalars(
            select(Product)
            .where(Product.is_active == True)  # noqa: E712
            .order_by(Product.name)
        )
    )


def list_products(session: Session) -> list[Product]:
    return list(session.scalars(select(Product).order_by(Product.name)))


# Felder, die das Artikelformular pflegt. Einheit und Importquelle stehen nicht
# im Formular und duerfen beim Speichern dort nicht ueberschrieben werden.
PRODUCT_FORM_FIELDS = frozenset(
    {"name", "standard_price_cents", "default_deposit_cents", "article_number", "is_active", "vat_rate_percent"}
)


def update_product(
    session: Session,
    product_id: int,
    payload: ProductCreate,
    fields: frozenset[str] | None = None,
) -> Product:
    """Aktualisiert einen Artikel; ``fields`` begrenzt die uebernommenen Felder."""
    product = session.get(Product, product_id)
    if product is None:
        raise ValueError("Produkt wurde nicht gefunden.")

    for field, value in payload.model_dump().items():
        if fields is not None and field not in fields:
            continue
        old_value = getattr(product, field)
        log_master_data_change(
            session,
            entity_type="product",
            entity_id=product.id,
            action="update",
            field_name=field,
            old_value=old_value,
            new_value=value,
            source=payload.source_file,
        )
        setattr(product, field, value)
    session.commit()
    session.refresh(product)
    return product


def deactivate_product(session: Session, product_id: int) -> Product:
    product = session.get(Product, product_id)
    if product is None:
        raise ValueError("Produkt wurde nicht gefunden.")

    log_master_data_change(
        session,
        entity_type="product",
        entity_id=product.id,
        action="deactivate",
        field_name="is_active",
        old_value=product.is_active,
        new_value=False,
    )
    product.is_active = False
    session.commit()
    session.refresh(product)
    return product


def restore_product(session: Session, product_id: int) -> Product:
    product = session.get(Product, product_id)
    if product is None:
        raise ValueError("Produkt wurde nicht gefunden.")

    log_master_data_change(
        session,
        entity_type="product",
        entity_id=product.id,
        action="restore",
        field_name="is_active",
        old_value=product.is_active,
        new_value=True,
    )
    product.is_active = True
    session.commit()
    session.refresh(product)
    return product


def list_product_changes(session: Session, product_id: int) -> list[MasterDataChange]:
    return list_master_data_changes(session, "product", product_id)


def revert_product_change(session: Session, change_id: int) -> Product:
    change = session.get(MasterDataChange, change_id)
    if change is None or change.entity_type != "product":
        raise ValueError("Aenderung wurde nicht gefunden.")
    product = session.get(Product, change.entity_id)
    if product is None:
        raise ValueError("Produkt wurde nicht gefunden.")
    setattr(product, change.field_name, _deserialize_product_value(change.field_name, change.old_value))
    log_master_data_change(
        session,
        entity_type="product",
        entity_id=product.id,
        action="revert",
        field_name=change.field_name,
        old_value=change.new_value,
        new_value=change.old_value,
        source=f"revert:{change.id}",
    )
    session.commit()
    session.refresh(product)
    return product


def _deserialize_product_value(field_name: str, value: str | None):
    if field_name in {"is_active"}:
        return value == "True"
    if field_name in {"source_row", "standard_price_cents", "default_deposit_cents"}:
        return int(value) if value not in (None, "") else 0
    return value


def find_duplicate_products(
    session: Session,
    name: str,
    article_number: str | None,
    exclude_product_id: int | None = None,
) -> tuple[Product | None, Product | None]:
    """(gleicher Name, gleiche Artikelnummer) bei einem anderen Artikel - sonst None.

    Der Name wird ohne Gross-/Kleinschreibung und Randleerzeichen verglichen.
    """
    normalized = " ".join(name.split()).casefold()
    same_name = same_number = None
    for product in session.scalars(select(Product)):
        if product.id == exclude_product_id:
            continue
        if same_name is None and " ".join(product.name.split()).casefold() == normalized:
            same_name = product
        if (
            same_number is None
            and article_number
            and (product.article_number or "").strip() == article_number.strip()
        ):
            same_number = product
    return same_name, same_number


def product_usage(session: Session, product_id: int) -> tuple[int, int]:
    """(offene Bestellungen ohne Sonderpreis, aktive Kundensortimente) mit diesem Artikel.

    Offen heisst: noch nicht berechnet - genau dort wirkt eine zentrale
    Preisaenderung laut Invariante 3 noch auf den naechsten Beleg.
    """
    open_orders = session.scalar(
        select(func.count(func.distinct(Order.id)))
        .join(OrderLine, OrderLine.order_id == Order.id)
        .where(OrderLine.product_id == product_id)
        .where(OrderLine.price_is_override == False)  # noqa: E712
        .where(Order.status.in_(("geplant", "lieferauftrag_erstellt")))
    )
    assortments = session.scalar(
        select(func.count(CustomerAssortmentItem.id))
        .where(CustomerAssortmentItem.product_id == product_id)
        .where(CustomerAssortmentItem.is_active == True)  # noqa: E712
    )
    return int(open_orders or 0), int(assortments or 0)
