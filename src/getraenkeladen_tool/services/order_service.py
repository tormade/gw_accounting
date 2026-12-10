from datetime import date
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import DEFAULT_VAT_RATE_PERCENT, Customer, Document, DocumentLine, Order, OrderDepositReturn, OrderLine, Product
from ..schemas import DepositReturnCreate, DocumentCreate, DocumentLineItem, OrderCreate
from ..kern.regeln.rechnungsbezug import bereinigt
from ..kern.regeln.beleg import BelegParameter, PfandRueckgabe, Position, berechne_beleg, bruttopreis, nettopreis
from ..kern.regeln.status import BEARBEITEN, LIEFERSCHEIN_ERSTELLEN, RECHNUNG_ERSTELLEN, ist_erlaubt, sperrgrund
from ..vorgaenge.beleg_erzeugen import beleg_erzeugen
from .contact_service import apply_delivery_to_planning, log_order_contact
from .schreibsperre import mit_schreibsperre


# Nummer pruefen und speichern ohne fremden PC dazwischen (Mehrplatzbetrieb).
@mit_schreibsperre
def create_order(session: Session, payload: OrderCreate) -> Order:
    customer = session.get(Customer, payload.customer_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")
    order_number = payload.order_number.strip()
    if _blocking_order_number_exists(session, order_number):
        raise ValueError("Bestellnummer ist bereits vorhanden.")

    order = Order(
        order_number=order_number,
        customer_id=payload.customer_id,
        order_date=payload.order_date,
        delivery_date=payload.delivery_date,
        delivery_slot=payload.delivery_slot,
        tour_area=payload.tour_area,
        customer_order_reference=bereinigt(payload.customer_order_reference),
        commission_number=bereinigt(payload.commission_number),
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
                vat_rate_percent=product.vat_rate_percent,
            )
        )
    _append_deposit_returns(order, payload.deposit_returns)

    session.add(order)
    # Wiedervorlage wie in der Excel-Liste: Lieferung + Rhythmus.
    apply_delivery_to_planning(session, customer, order.delivery_date)
    log_order_contact(session, customer, order.order_number)
    session.commit()
    return get_order(session, order.id)


def update_order(session: Session, order_id: int, payload: OrderCreate) -> Order:
    customer = session.get(Customer, payload.customer_id)
    if customer is None:
        raise ValueError("Kunde wurde nicht gefunden.")

    order = get_order(session, order_id)
    if not ist_erlaubt(order.status, BEARBEITEN):
        raise ValueError(sperrgrund(order.status, BEARBEITEN))
    order_number = payload.order_number.strip()
    if _blocking_order_number_exists(session, order_number, exclude_order_id=order.id):
        raise ValueError("Bestellnummer ist bereits vorhanden.")
    order.order_number = order_number
    order.customer_id = payload.customer_id
    order.order_date = payload.order_date
    order.delivery_date = payload.delivery_date
    order.delivery_slot = payload.delivery_slot
    order.tour_area = payload.tour_area
    order.customer_order_reference = bereinigt(payload.customer_order_reference)
    order.commission_number = bereinigt(payload.commission_number)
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

    apply_delivery_to_planning(session, customer, order.delivery_date)
    session.commit()
    return get_order(session, order.id)


@dataclass(frozen=True)
class LinkedDocument:
    document_id: int
    document_type: str
    document_number: str
    delivery_date: str | None
    pdf_path: str


def linked_documents(session: Session, order_id: int) -> list[LinkedDocument]:
    """Alle Belege einer Bestellung in Entstehungsreihenfolge (Lieferschein vor Rechnung)."""
    return [
        LinkedDocument(
            document_id=document.id,
            document_type=document.document_type,
            document_number=document.document_number,
            delivery_date=document.delivery_date,
            pdf_path=document.pdf_path,
        )
        for document in session.scalars(
            select(Document)
            .where(Document.order_id == order_id)
            .where(Document.number_released == False)  # noqa: E712
            .order_by(Document.id)
        )
    ]


def latest_order_document_number(session: Session, order_id: int, document_type: str) -> str | None:
    """Neueste gueltige Belegnummer; stornierte Rechnungen zaehlen nicht mehr."""
    query = (
        select(Document.document_number)
        .where(Document.order_id == order_id)
        .where(Document.document_type == document_type)
        .where(Document.number_released == False)  # noqa: E712
        .order_by(Document.id.desc())
        .limit(1)
    )
    if document_type == "Rechnung":
        cancelled = select(Document.reference_document_id).where(Document.document_type == "Gutschrift")
        query = query.where(Document.id.not_in(cancelled.where(Document.reference_document_id.is_not(None))))
    return session.scalar(query)


def order_fingerprint(order: Order) -> dict:
    """Stand einer Bestellung zum Vergleichen (gleichzeitiges Bearbeiten an zwei PCs).

    Die Schluessel sind die Beschriftungen, die der Sachbearbeiter in der Rueckfrage liest.
    """
    return {
        "Bestellnummer": order.order_number,
        "Kunde": order.customer_id,
        "Lieferdatum": order.delivery_date,
        "Zeitfenster": order.delivery_slot or "",
        "Bestellnr. des Kunden": order.customer_order_reference or "",
        "Komm.-Nr. des Kunden": order.commission_number or "",
        "Status": order.status,
        "Artikel": tuple(
            (line.product_id, line.quantity, line.unit_price_cents, line.deposit_cents, bool(line.price_is_override))
            for line in order.lines
        ),
        "Leergut": tuple((item.name, item.quantity, item.deposit_cents) for item in order.deposit_returns),
    }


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
        raise ValueError("Bestellung wurde nicht gefunden.")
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


@dataclass(frozen=True)
class OrderOverviewRow:
    order_id: int
    order_number: str
    customer_name: str
    delivery_date: str
    delivery_slot: str | None
    delivered_positions: int
    total_cents: int
    status: str


ORDER_STATUS_FILTERS = {
    "offen": ("geplant",),
    "lieferschein": ("lieferauftrag_erstellt",),
    "berechnet": ("fakturiert",),
    "alle": None,
}


def list_order_overview(session: Session, status_filter: str = "alle") -> list[OrderOverviewRow]:
    """Auftragsliste fuer den Bereich "Auftraege": nicht archivierte Bestellungen.

    Die Summe zeigt den Warenwert mit Pfand und Pfand-Rueckgaben zum aktuellen
    Preis (ohne Lieferpauschale - die wird erst am Beleg entschieden).
    """
    allowed = ORDER_STATUS_FILTERS.get(status_filter)
    rows = []
    for order in list_active_orders(session):
        if allowed is not None and order.status not in allowed:
            continue
        preise_netto = bool(order.customer.prices_net) if order.customer is not None else False
        totals = berechne_beleg(
            positionen=[
                Position(
                    line.product_name,
                    line.quantity,
                    nettopreis(resolve_line_unit_price(line), line_vat_rate(line) / 100)
                    if preise_netto
                    else resolve_line_unit_price(line),
                    line.deposit_cents,
                    line_vat_rate(line) / 100,
                )
                for line in order.lines
            ],
            ruecknahmen=[
                PfandRueckgabe(item.name, item.quantity, item.deposit_cents) for item in order.deposit_returns
            ],
            parameter=BelegParameter(preise_netto=preise_netto),
        )
        rows.append(
            OrderOverviewRow(
                order_id=order.id,
                order_number=order.order_number,
                customer_name=order.customer.name,
                delivery_date=order.delivery_date,
                delivery_slot=order.delivery_slot,
                delivered_positions=sum(1 for line in order.lines if line.quantity > 0),
                total_cents=totals.brutto_cents,
                status=order.status,
            )
        )
    return sorted(rows, key=lambda row: (row.delivery_date or "", row.order_number), reverse=True)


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
    delivery_fee_cents: int = 390,
    delivery_comment: str | None = None,
    footer_text: str | None = None,
    assets: set[str] | None = None,
) -> Document:
    order = get_order(session, order_id)
    _ensure_document_allowed(session, order, LIEFERSCHEIN_ERSTELLEN, "Lieferschein", delivery_order_number)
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
            delivery_fee_cents=delivery_fee_cents,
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
    delivery_fee_cents: int = 390,
    footer_text: str | None = None,
    datev_upload_dir: Path | None = None,
    assets: set[str] | None = None,
    document_date: str | None = None,
    blank_totals_for_driver: bool = False,
) -> Document:
    """Rechnung zur Bestellung. Rechnungsdatum = heute, wenn nichts anderes angegeben."""
    order = get_order(session, order_id)
    _ensure_document_allowed(session, order, RECHNUNG_ERSTELLEN, "Rechnung", invoice_number)
    invoice = beleg_erzeugen(
        session,
        DocumentCreate(
            customer_id=order.customer_id,
            order_id=order.id,
            document_type="Rechnung",
            document_number=invoice_number,
            document_date=document_date or date.today().isoformat(),
            delivery_date=order.delivery_date,
            delivery_slot=order.delivery_slot,
            line_items=line_items if line_items is not None else _document_line_items(order),
            deposit_returns=deposit_returns if deposit_returns is not None else _document_deposit_returns(order),
            delivery_fee_enabled=delivery_fee_enabled,
            delivery_fee_cents=delivery_fee_cents,
            footer_text=footer_text,
            blank_totals_for_driver=blank_totals_for_driver,
        ),
        datev_upload_dir=datev_upload_dir,
        assets=assets,
    )
    order.status = "fakturiert"
    session.commit()
    session.refresh(invoice)
    return invoice


def _ensure_document_allowed(session: Session, order: Order, action: str, document_type: str, number: str) -> None:
    """Statusregel fuer neue Belege; das Vervollstaendigen eines vorhandenen Belegs bleibt erlaubt.

    Nach der Rechnung entsteht weder ein neuer Lieferschein noch eine zweite
    Rechnung (Entscheidung E4). Ein schon vorhandener Beleg derselben Bestellung
    mit derselben Nummer darf aber fertig erzeugt werden (z. B. fehlende PDF).
    """
    if ist_erlaubt(order.status, action):
        return
    existing = session.scalar(
        select(Document.id)
        .where(Document.order_id == order.id)
        .where(Document.document_type == document_type)
        .where(Document.document_number == number.strip())
        .limit(1)
    )
    if existing is None:
        raise ValueError(sperrgrund(order.status, action))


def order_uses_delivery_fee(session: Session, order_id: int) -> bool:
    """Sagt, ob zu dieser Bestellung schon ein Beleg mit Lieferpauschale existiert.

    Wurde die Pauschale auf dem Lieferschein berechnet, muss sie auf der Rechnung
    ebenfalls stehen. Sonst weicht die Rechnung still vom ausgelieferten
    Lieferschein ab. Der Lieferschein hat Vorrang, weil er den ausgelieferten
    Stand abbildet.
    """
    return _delivery_fee_reference_document(session, order_id) is not None


def order_delivery_fee_cents(session: Session, order_id: int) -> int | None:
    """Der auf dem massgeblichen Beleg tatsaechlich berechnete Pauschalbetrag.

    Die Pauschale ist seit kurzem frei einstellbar (nicht mehr immer 3,90 EUR) -
    beim Uebernehmen vom Lieferschein auf die Rechnung muss deshalb auch der
    Betrag mitkommen, nicht nur, dass ueberhaupt eine Pauschale galt.
    """
    document = _delivery_fee_reference_document(session, order_id)
    return document.delivery_fee_cents if document is not None else None


def _delivery_fee_reference_document(session: Session, order_id: int) -> Document | None:
    documents = list(
        session.scalars(
            select(Document)
            .where(Document.order_id == order_id)
            .order_by(Document.id.desc())
        )
    )
    if not documents:
        return None
    delivery_notes = [document for document in documents if document.document_type == "Lieferschein"]
    massgeblich = delivery_notes or documents
    return next((document for document in massgeblich if document.delivery_fee_enabled), None)


@dataclass(frozen=True)
class DeliveryNoteContent:
    """Der gespeicherte Stand eines Lieferscheins, als Vorlage fuer die Rechnung."""

    document_number: str
    line_items: list[DocumentLineItem]
    deposit_returns: list[DepositReturnCreate]
    delivery_fee_enabled: bool
    delivery_fee_cents: int


def delivery_note_content(session: Session, order_id: int) -> DeliveryNoteContent | None:
    """Liest die Snapshot-Zeilen des neuesten Lieferscheins einer Bestellung.

    Der Lieferschein bildet ab, was tatsaechlich ausgeliefert wurde. Korrekturen,
    die beim Erstellen des Lieferscheins erfasst wurden, stehen nur hier - nicht
    in der Bestellung. Ohne Lieferschein oder ohne Snapshot (Altbelege) ``None``.
    """
    delivery_note = session.scalar(
        select(Document)
        .where(Document.order_id == order_id)
        .where(Document.document_type == "Lieferschein")
        .where(Document.number_released == False)  # noqa: E712
        .order_by(Document.id.desc())
        .limit(1)
    )
    if delivery_note is None:
        return None
    snapshot = list(
        session.scalars(
            select(DocumentLine)
            .where(DocumentLine.document_id == delivery_note.id)
            .order_by(DocumentLine.sort_order)
        )
    )
    if not snapshot:
        return None
    return DeliveryNoteContent(
        document_number=delivery_note.document_number,
        line_items=[
            DocumentLineItem(
                name=line.name,
                quantity=line.quantity,
                # Netto-Lieferschein: zurueck auf den Bruttopreis, die Rechnung rechnet
                # ihn wieder um und kommt auf denselben Nettopreis (kein Doppelabzug).
                unit_price_cents=(
                    bruttopreis(line.unit_price_cents, line.vat_rate_percent / 100)
                    if delivery_note.prices_net
                    else line.unit_price_cents
                ),
                deposit_cents=line.deposit_cents,
                vat_rate_percent=line.vat_rate_percent,
                product_id=line.product_id,
                note=line.note,
                is_heading=line.line_type == "heading",
                is_surcharge=line.line_type == "surcharge",
            )
            for line in snapshot
            if line.line_type in {"position", "heading", "surcharge"}
        ],
        deposit_returns=[
            DepositReturnCreate(name=line.name, quantity=line.quantity, deposit_cents=line.deposit_cents)
            for line in snapshot
            if line.line_type == "deposit_return"
        ],
        delivery_fee_enabled=bool(delivery_note.delivery_fee_enabled),
        delivery_fee_cents=(
            bruttopreis(delivery_note.delivery_fee_cents, 0.19) if delivery_note.prices_net else delivery_note.delivery_fee_cents
        ),
    )


def delivery_note_matches_order(content: DeliveryNoteContent, order: Order) -> bool:
    """Gleicher Inhalt in Artikeln, Mengen, Pfand und Pfand-Rueckgaben?

    Preise zaehlen bewusst nicht: Der Lieferschein haelt den Preis zum Zeitpunkt
    der Auslieferung fest, die Bestellung zeigt den aktuellen Zentralpreis.
    """
    order_lines = [(line.product_name, line.quantity, line.deposit_cents) for line in order.lines]
    order_names = {line.product_name for line in order.lines}
    # Zwischenueberschriften und Zusatzzeilen des Belegs (Zuschlag) stehen nie in der Bestellung.
    note_lines = [
        (item.name, item.quantity, item.deposit_cents)
        for item in content.line_items
        if not item.is_heading and not item.is_surcharge and (item.product_id is not None or item.name in order_names)
    ]
    order_returns = [(item.name, item.quantity, item.deposit_cents) for item in order.deposit_returns]
    note_returns = [(item.name, item.quantity, item.deposit_cents) for item in content.deposit_returns]
    return order_lines == note_lines and order_returns == note_returns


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
            vat_rate_percent=line_vat_rate(line),
            product_id=line.product_id,
        )
        for line in order.lines
    ]


def line_vat_rate(line: OrderLine) -> float:
    """Steuersatz wie der Preis aus dem Artikelstamm zum Zeitpunkt des Belegs."""
    product = getattr(line, "product", None)
    if product is not None and getattr(product, "vat_rate_percent", None):
        return product.vat_rate_percent
    return getattr(line, "vat_rate_percent", None) or DEFAULT_VAT_RATE_PERCENT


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
