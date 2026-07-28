from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import Customer, Document, Order, OrderDepositReturn, OrderLine, Product
from ..schemas import DepositReturnCreate, DocumentCreate, DocumentLineItem, OrderCreate
from ..vorgaenge.beleg_erzeugen import beleg_erzeugen


def create_order(session: Session, payload: OrderCreate) -> Order:
    customer = session.get(Customer, payload.customer_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")
    order_number = payload.order_number.strip()
    if _blocking_order_number_exists(session, order_number):
        raise ValueError("Auftragsnummer ist bereits vorhanden.")

    order = Order(
        order_number=order_number,
        customer_id=payload.customer_id,
        order_date=payload.order_date,
        delivery_date=payload.delivery_date,
        delivery_slot=payload.delivery_slot,
        tour_area=payload.tour_area,
        status=payload.status,
    )
    for line in payload.lines:
        product = session.get(Product, line.product_id)
        if product is None:
            raise ValueError("Produkt wurde nicht gefunden.")
        order.lines.append(
            OrderLine(
                product_id=product.id,
                product_name=product.name,
                quantity=line.quantity,
                unit_price_cents=(
                    line.unit_price_cents
                    if line.unit_price_cents is not None
                    else product.standard_price_cents
                ),
                deposit_cents=line.deposit_cents,
                price_is_override=line.price_is_override,
            )
        )
    _append_deposit_returns(order, payload.deposit_returns)

    session.add(order)
    session.commit()
    return get_order(session, order.id)


def update_order(session: Session, order_id: int, payload: OrderCreate) -> Order:
    customer = session.get(Customer, payload.customer_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")

    order = get_order(session, order_id)
    order_number = payload.order_number.strip()
    if _blocking_order_number_exists(session, order_number, exclude_order_id=order.id):
        raise ValueError("Auftragsnummer ist bereits vorhanden.")
    order.order_number = order_number
    order.customer_id = payload.customer_id
    order.order_date = payload.order_date
    order.delivery_date = payload.delivery_date
    order.delivery_slot = payload.delivery_slot
    order.tour_area = payload.tour_area
    if order.status == "geplant" or payload.status != "geplant":
        order.status = payload.status
    order.lines.clear()
    order.deposit_returns.clear()

    for line in payload.lines:
        product = session.get(Product, line.product_id)
        if product is None:
            raise ValueError("Produkt wurde nicht gefunden.")
        order.lines.append(
            OrderLine(
                product_id=product.id,
                product_name=product.name,
                quantity=line.quantity,
                unit_price_cents=(
                    line.unit_price_cents
                    if line.unit_price_cents is not None
                    else product.standard_price_cents
                ),
                deposit_cents=line.deposit_cents,
                price_is_override=line.price_is_override,
            )
        )
    _append_deposit_returns(order, payload.deposit_returns)

    session.commit()
    return get_order(session, order.id)


def get_order(session: Session, order_id: int) -> Order:
    order = session.scalar(
        select(Order)
        .options(
            selectinload(Order.lines).selectinload(OrderLine.product),
            selectinload(Order.deposit_returns),
            selectinload(Order.customer),
        )
        .where(Order.id == order_id)
    )
    if order is None:
        raise ValueError("Auftrag wurde nicht gefunden.")
    return order


def list_active_orders(session: Session, customer_id: int | None = None) -> list[Order]:
    query = (
        select(Order)
        .options(
            selectinload(Order.lines).selectinload(OrderLine.product),
            selectinload(Order.deposit_returns),
            selectinload(Order.customer),
        )
        .where(Order.status != "archiviert")
        .order_by(Order.delivery_date, Order.delivery_slot, Order.order_number)
    )
    if customer_id is not None:
        query = query.where(Order.customer_id == customer_id)
    return list(session.scalars(query))


def latest_order_for_customer(session: Session, customer_id: int) -> Order | None:
    return session.scalar(
        select(Order)
        .options(
            selectinload(Order.lines).selectinload(OrderLine.product),
            selectinload(Order.deposit_returns),
            selectinload(Order.customer),
        )
        .where(Order.customer_id == customer_id)
        .where(Order.status != "archiviert")
        .where(Order.number_released == False)  # noqa: E712
        .order_by(Order.delivery_date.desc(), Order.id.desc())
        .limit(1)
    )


def archive_order(session: Session, order_id: int) -> Order:
    order = get_order(session, order_id)
    order.status = "archiviert"
    session.commit()
    return get_order(session, order_id)


def create_order_documents(
    session: Session,
    order_id: int,
    delivery_note_number: str,
    invoice_number: str,
    datev_upload_dir: Path | None = None,
) -> list[Document]:
    delivery_order = create_order_delivery_order(session, order_id, delivery_note_number)
    invoice = create_order_invoice(session, order_id, invoice_number, datev_upload_dir=datev_upload_dir)
    return [delivery_order, invoice]


def create_order_delivery_order(
    session: Session,
    order_id: int,
    delivery_order_number: str,
    line_items: list[DocumentLineItem] | None = None,
    deposit_returns: list[DepositReturnCreate] | None = None,
    delivery_fee_enabled: bool = False,
    delivery_comment: str | None = None,
    footer_text: str | None = None,
    assets: set[str] | None = None,
) -> Document:
    order = get_order(session, order_id)
    delivery_order = beleg_erzeugen(
        session,
        DocumentCreate(
            customer_id=order.customer_id,
            order_id=order.id,
            document_type="Lieferschein",
            document_number=delivery_order_number,
            delivery_date=order.delivery_date,
            delivery_slot=order.delivery_slot,
            line_items=line_items if line_items is not None else _document_line_items(order),
            deposit_returns=deposit_returns if deposit_returns is not None else _document_deposit_returns(order),
            delivery_fee_enabled=delivery_fee_enabled,
            delivery_comment=delivery_comment,
            footer_text=footer_text,
        ),
        assets=assets,
    )
    if order.status != "fakturiert":
        order.status = "lieferauftrag_erstellt"
        session.commit()
    session.refresh(delivery_order)
    return delivery_order


def create_order_invoice(
    session: Session,
    order_id: int,
    invoice_number: str,
    line_items: list[DocumentLineItem] | None = None,
    deposit_returns: list[DepositReturnCreate] | None = None,
    delivery_fee_enabled: bool = False,
    footer_text: str | None = None,
    datev_upload_dir: Path | None = None,
    assets: set[str] | None = None,
) -> Document:
    order = get_order(session, order_id)
    invoice = beleg_erzeugen(
        session,
        DocumentCreate(
            customer_id=order.customer_id,
            order_id=order.id,
            document_type="Rechnung",
            document_number=invoice_number,
            delivery_date=order.delivery_date,
            delivery_slot=order.delivery_slot,
            line_items=line_items if line_items is not None else _document_line_items(order),
            deposit_returns=deposit_returns if deposit_returns is not None else _document_deposit_returns(order),
            delivery_fee_enabled=delivery_fee_enabled,
            footer_text=footer_text,
        ),
        datev_upload_dir=datev_upload_dir,
        assets=assets,
    )
    order.status = "fakturiert"
    session.commit()
    session.refresh(invoice)
    return invoice


def order_uses_delivery_fee(session: Session, order_id: int) -> bool:
    """Sagt, ob zu dieser Bestellung schon ein Beleg mit Lieferpauschale existiert.

    Wurde die Pauschale auf dem Lieferschein berechnet, muss sie auf der Rechnung
    ebenfalls stehen. Sonst weicht die Rechnung still vom ausgelieferten
    Lieferschein ab. Der Lieferschein hat Vorrang, weil er den ausgelieferten
    Stand abbildet.
    """
    documents = list(
        session.scalars(
            select(Document)
            .where(Document.order_id == order_id)
            .order_by(Document.id.desc())
        )
    )
    if not documents:
        return False
    delivery_notes = [document for document in documents if document.document_type == "Lieferschein"]
    massgeblich = delivery_notes or documents
    return any(bool(document.delivery_fee_enabled) for document in massgeblich)


def resolve_line_unit_price(line: OrderLine) -> int:
    """Verbindlicher Lieferpreis einer Bestellposition fuer den Beleg.

    Der zentrale Artikelstamm ist die Preisquelle: Wird ein Preis zentral
    geaendert, gilt beim naechsten Beleg der neue Wert. So koennen veraltete
    Preise aus alten Kunden-Excel-Dateien nicht mehr auf einer neuen Rechnung
    landen. Nur eine ausdruecklich als Sonderpreis gekennzeichnete Position
    behaelt ihren eigenen Preis; fehlt die Artikelverknuepfung, bleibt der
    gespeicherte Wert die letzte verlaessliche Quelle.

    Das Pfand bleibt bewusst an der Position: Es haengt an der tatsaechlich
    gelieferten Kiste (feste Stufen), nicht an der Preisliste. Viele Artikel
    haben zentral gar keinen Pfandwert gepflegt.
    """
    if line.price_is_override or line.product is None:
        return line.unit_price_cents
    return line.product.standard_price_cents


def _document_line_items(order: Order) -> list[DocumentLineItem]:
    return [
        DocumentLineItem(
            name=line.product_name,
            quantity=line.quantity,
            unit_price_cents=resolve_line_unit_price(line),
            deposit_cents=line.deposit_cents,
        )
        for line in order.lines
    ]


def _document_deposit_returns(order: Order) -> list[DepositReturnCreate]:
    return [
        DepositReturnCreate(
            name=deposit_return.name,
            quantity=deposit_return.quantity,
            deposit_cents=deposit_return.deposit_cents,
        )
        for deposit_return in order.deposit_returns
    ]


def _append_deposit_returns(order: Order, deposit_returns: list[DepositReturnCreate]) -> None:
    for deposit_return in deposit_returns:
        order.deposit_returns.append(
            OrderDepositReturn(
                name=deposit_return.name,
                quantity=deposit_return.quantity,
                deposit_cents=deposit_return.deposit_cents,
            )
        )


def _blocking_order_number_exists(session: Session, order_number: str, exclude_order_id: int | None = None) -> bool:
    query = (
        select(Order.id)
        .where(Order.order_number == order_number)
        .where(Order.status != "archiviert")
        .where(Order.number_released == False)  # noqa: E712
        .limit(1)
    )
    if exclude_order_id is not None:
        query = query.where(Order.id != exclude_order_id)
    return session.scalar(query) is not None
