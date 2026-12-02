"""Daten fuer die Belegkarten (Lieferschein, Rechnung, Gutschrift).

Stellt alles zusammen, was eine Karte zeigt - aus dem gespeicherten Beleg-
Snapshot, nicht aus der veraenderlichen Bestellung. Reine Lesefunktion, keine
Oberflaeche.
"""

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..kern.regeln import begriffe
from ..kern.regeln.beleg import summen_aus_bruttozeilen, summen_aus_nettozeilen
from ..kern.regeln.fortschritt import Schritt, naechster_schritt_text, vorgangs_fortschritt
from ..models import DEFAULT_VAT_RATE_PERCENT, Document, DocumentLine, OpenItem, Order
from .document_event_service import describe_event, list_document_events
from .report_service import list_payments


@dataclass(frozen=True)
class CardLine:
    line_type: str  # position, deposit_return, delivery_fee
    name: str
    quantity: int
    unit_price_cents: int
    deposit_cents: int
    total_cents: int


@dataclass(frozen=True)
class CardPayment:
    payment_id: int
    payment_date: str
    amount_cents: int
    note: str | None
    method: str | None = None


@dataclass(frozen=True)
class CardLink:
    label: str
    key: str  # "order:5", "document:7"


@dataclass(frozen=True)
class VorgangsStand:
    """Wo der Vorgang steht: die vier Schritte und ein Satz zum naechsten."""

    schritte: tuple[Schritt, ...]
    naechster_schritt: str


def vorgangs_stand(session: Session, order_id: int | None) -> VorgangsStand | None:
    """Fortschritt Bestellt -> Geliefert -> Berechnet -> Bezahlt fuer eine Bestellung.

    Massgeblich sind die Belege: Eine stornierte Rechnung zaehlt nicht, der Vorgang
    steht dann wieder bei "Geliefert". Altdaten ohne Beleg richten sich nach dem
    Status der Bestellung.
    """
    order = session.get(Order, order_id) if order_id is not None else None
    if order is None:
        return None
    documents = list(
        session.scalars(
            select(Document).where(Document.order_id == order.id).where(Document.number_released == False)  # noqa: E712
        )
    )
    invoice_ids = [document.id for document in documents if document.document_type == "Rechnung"]
    cancelled = set(
        session.scalars(
            select(Document.reference_document_id)
            .where(Document.document_type == "Gutschrift")
            .where(Document.reference_document_id.in_(invoice_ids))
        )
    ) if invoice_ids else set()
    valid_invoices = [invoice_id for invoice_id in invoice_ids if invoice_id not in cancelled]
    has_delivery_note = any(document.document_type in ("Lieferschein", "Lieferauftrag") for document in documents)
    paid = part_paid = False
    if valid_invoices:
        item = session.scalar(select(OpenItem).where(OpenItem.document_id == max(valid_invoices)).limit(1))
        paid = item is not None and item.status == "bezahlt"
        part_paid = item is not None and item.status == "teilbezahlt"
    schritte = vorgangs_fortschritt(
        lieferschein=has_delivery_note or order.status == "lieferauftrag_erstellt",
        rechnung=bool(valid_invoices) or order.status == "fakturiert",
        bezahlt=paid,
    )
    return VorgangsStand(schritte, naechster_schritt_text(schritte, teilbezahlt=part_paid))


@dataclass
class DocumentCardData:
    document_id: int
    document_type: str
    document_number: str
    customer_id: int
    customer_name: str
    customer_address: str | None
    payment_method: str | None
    delivery_date: str | None
    delivery_slot: str | None
    order_id: int | None
    order_number: str | None
    lines: list[CardLine]
    brutto_cents: int
    netto_cents: int
    mwst_cents: int
    excel_path: str
    pdf_path: str
    excel_exists: bool
    pdf_exists: bool
    status_key: str  # offen, ueberfaellig, teilbezahlt, bezahlt, storniert, lieferschein_offen, abgerechnet, ...
    # (Steuersatz in Prozent, MwSt. in Cent) je Satz - wie auf PDF und E-Rechnung.
    vat_groups: list[tuple[float, int]] = field(default_factory=list)
    # Rechnungs-/Belegdatum (Ausstellung), getrennt vom Lieferdatum.
    document_date: str | None = None
    write_off_cents: int = 0
    write_off_reason: str | None = None
    # Belegausgabe: schon erzeugt, aber verschwunden (nicht: nie erzeugt).
    pdf_missing: bool = False
    excel_missing: bool = False
    open_item_id: int | None = None
    due_date: str | None = None
    paid_cents: int = 0
    remaining_cents: int = 0
    payments: list[CardPayment] = field(default_factory=list)
    links: list[CardLink] = field(default_factory=list)
    history: list[str] = field(default_factory=list)
    reference_document_id: int | None = None
    reference_number: str | None = None
    credit_note_id: int | None = None
    credit_note_number: str | None = None
    invoice_for_delivery_note: str | None = None
    # Fortschritt des Vorgangs; None bei Belegen ohne Bestellung und bei Gutschriften.
    progress: VorgangsStand | None = None


STATUS_LABELS = {
    "offen": ("Offen", "offen"),
    "ueberfaellig": ("Überfällig", "kritisch"),
    "teilbezahlt": ("Teilbezahlt", "warnung"),
    "bezahlt": ("Bezahlt", "erledigt"),
    "storniert": ("Storniert", "neutral"),
    "gutschrift": ("Gutschrift", "neutral"),
    # Lieferschein ohne Rechnung bzw. mit Rechnung - dieselben Worte wie bei der Bestellung.
    "ruecklauf_offen": (begriffe.GELIEFERT, "offen"),
    "abgerechnet": (begriffe.BERECHNET, "erledigt"),
    "lieferschein": ("Lieferschein", "neutral"),
}


def snapshot_totals(snapshot: list[DocumentLine], preise_netto: bool = False) -> tuple[int, int, list]:
    """(brutto, netto, MwSt.-Gruppen) eines Belegs aus seinen gespeicherten Zeilen.

    Dasselbe Rechenergebnis wie PDF und E-Rechnung (Rundungsrest verteilt, je Satz).
    """
    summary = next((line for line in snapshot if line.line_type == "summary"), None)
    positions = [line for line in snapshot if line.line_type != "summary"]
    brutto = summary.total_cents if summary is not None else sum(line.total_cents for line in positions)
    zeilen = [(line.total_cents, (line.vat_rate_percent or DEFAULT_VAT_RATE_PERCENT) / 100) for line in positions]
    if preise_netto:
        # Netto-Beleg: Zeilen sind netto, die Summenzeile traegt schon das Brutto.
        netto, _mwst, gruppen = summen_aus_nettozeilen(zeilen)
        return brutto, netto, gruppen
    netto, _mwst, gruppen = summen_aus_bruttozeilen(zeilen or [(brutto, DEFAULT_VAT_RATE_PERCENT / 100)])
    return brutto, netto, gruppen


def document_card_data(session: Session, document_id: int, today: str | None = None) -> DocumentCardData:
    document = session.get(Document, document_id)
    if document is None:
        raise ValueError("Der Beleg wurde nicht gefunden.")
    today = today or date.today().isoformat()
    snapshot = list(
        session.scalars(
            select(DocumentLine).where(DocumentLine.document_id == document.id).order_by(DocumentLine.sort_order)
        )
    )
    lines = [
        CardLine(line.line_type, line.name, line.quantity, line.unit_price_cents, line.deposit_cents, line.total_cents)
        for line in snapshot
        if line.line_type != "summary"
    ]
    brutto, netto, gruppen = snapshot_totals(snapshot, bool(document.prices_net))
    order = session.get(Order, document.order_id) if document.order_id is not None else None
    customer = document.customer

    data = DocumentCardData(
        document_id=document.id,
        document_type=document.document_type,
        document_number=document.document_number,
        customer_id=customer.id,
        customer_name=customer.name,
        customer_address=customer.address,
        payment_method=customer.payment_method,
        delivery_date=document.delivery_date,
        document_date=document.document_date or document.delivery_date,
        delivery_slot=document.delivery_slot,
        order_id=document.order_id,
        order_number=order.order_number if order is not None else None,
        lines=lines,
        brutto_cents=brutto,
        netto_cents=netto,
        mwst_cents=brutto - netto,
        vat_groups=[(gruppe.mwst_satz * 100, gruppe.mwst_cents) for gruppe in gruppen],
        excel_path=document.excel_path,
        pdf_path=document.pdf_path,
        excel_exists=Path(document.excel_path).is_file(),
        pdf_exists=Path(document.pdf_path).is_file(),
        pdf_missing=document.pdf_created_at is not None and not Path(document.pdf_path).is_file(),
        excel_missing=document.excel_created_at is not None and not Path(document.excel_path).is_file(),
        status_key="lieferschein",
        reference_document_id=document.reference_document_id,
    )

    if document.document_type == "Rechnung":
        _fill_invoice(session, document, data, today)
    elif document.document_type == "Gutschrift":
        data.status_key = "gutschrift"
        reference = session.get(Document, document.reference_document_id) if document.reference_document_id else None
        data.reference_number = reference.document_number if reference is not None else None
    elif document.document_type in ("Lieferschein", "Lieferauftrag"):
        _fill_delivery_note(session, document, order, data)

    if order is not None:
        data.links.append(CardLink(f"Bestellung {order.order_number}", f"order:{order.id}"))
        for other in session.scalars(
            select(Document).where(Document.order_id == order.id).where(Document.id != document.id).order_by(Document.id)
        ):
            data.links.append(CardLink(f"{other.document_type} {other.document_number}", f"document:{other.id}"))
    elif data.reference_document_id is not None and data.reference_number:
        data.links.append(CardLink(f"Rechnung {data.reference_number}", f"document:{data.reference_document_id}"))
    data.history = [describe_event(event) for event in list_document_events(session, document.id)]
    if document.document_type != "Gutschrift":
        data.progress = vorgangs_stand(session, document.order_id)
    return data


def _fill_invoice(session: Session, document: Document, data: DocumentCardData, today: str) -> None:
    credit_note = session.scalar(
        select(Document)
        .where(Document.document_type == "Gutschrift")
        .where(Document.reference_document_id == document.id)
        .limit(1)
    )
    if credit_note is not None:
        data.credit_note_id = credit_note.id
        data.credit_note_number = credit_note.document_number
    item = session.scalar(select(OpenItem).where(OpenItem.document_id == document.id).limit(1))
    if item is None:
        data.status_key = "storniert" if credit_note is not None else "offen"
        return
    payments = list_payments(session, item.id)
    paid = sum(payment.amount_cents for payment in payments)
    data.open_item_id = item.id
    data.due_date = item.due_date
    data.paid_cents = paid
    data.remaining_cents = 0 if item.status == "storniert" else max(item.amount_cents - paid - (item.write_off_cents or 0), 0)
    data.payments = [CardPayment(p.id, p.payment_date, p.amount_cents, p.note, p.method) for p in payments]
    data.write_off_cents = item.write_off_cents or 0
    data.write_off_reason = item.write_off_reason
    if item.status in ("storniert", "bezahlt"):
        data.status_key = item.status
    elif item.due_date and item.due_date < today:
        data.status_key = "ueberfaellig"
    else:
        data.status_key = item.status if item.status in ("teilbezahlt",) else "offen"


def _fill_delivery_note(session: Session, document: Document, order: Order | None, data: DocumentCardData) -> None:
    if order is None:
        return
    from .order_service import latest_order_document_number

    invoice_number = latest_order_document_number(session, order.id, "Rechnung")
    data.invoice_for_delivery_note = invoice_number
    if invoice_number:
        data.status_key = "abgerechnet"
    elif order.status == "lieferauftrag_erstellt":
        data.status_key = "ruecklauf_offen"


@dataclass
class OrderCardData:
    order_id: int
    order_number: str
    status: str
    customer_id: int
    customer_name: str
    customer_address: str | None
    payment_method: str | None
    delivery_notes: str | None
    order_date: str | None
    delivery_date: str | None
    delivery_slot: str | None
    lines: list[CardLine]
    goods_cents: int
    deposit_return_cents: int
    total_cents: int
    special_price_count: int
    links: list[CardLink] = field(default_factory=list)
    history: list[str] = field(default_factory=list)
    progress: VorgangsStand | None = None


def order_card_data(session: Session, order_id: int) -> OrderCardData:
    """Bestellung zum Ansehen: Positionen zum aktuellen Preis (Invariante 3), Summen, Belege, Verlauf."""
    from ..kern.regeln.beleg import BelegParameter, PfandRueckgabe, Position, berechne_beleg
    from .order_service import get_order, linked_documents, resolve_line_unit_price

    order = get_order(session, order_id)
    lines = []
    positions = []
    special = 0
    for line in order.lines:
        price = resolve_line_unit_price(line)
        special += 1 if line.price_is_override else 0
        positions.append(Position(line.product_name, line.quantity, price, line.deposit_cents))
        lines.append(
            CardLine(
                "special" if line.price_is_override else "position",
                line.product_name,
                line.quantity,
                price,
                line.deposit_cents,
                (price + line.deposit_cents) * line.quantity,
            )
        )
    returns = [PfandRueckgabe(item.name, item.quantity, item.deposit_cents) for item in order.deposit_returns]
    for item in order.deposit_returns:
        lines.append(CardLine("deposit_return", item.name, item.quantity, 0, item.deposit_cents, -item.deposit_cents * item.quantity))
    totals = berechne_beleg(positions, returns, BelegParameter())
    customer = order.customer
    data = OrderCardData(
        order_id=order.id,
        order_number=order.order_number,
        status=order.status,
        customer_id=customer.id,
        customer_name=customer.name,
        customer_address=customer.address,
        payment_method=customer.payment_method,
        delivery_notes=customer.delivery_notes,
        order_date=order.order_date,
        delivery_date=order.delivery_date,
        delivery_slot=order.delivery_slot,
        lines=lines,
        goods_cents=totals.lieferwert_cents,
        deposit_return_cents=totals.pfand_rueckgabe_cents,
        total_cents=totals.brutto_cents,
        special_price_count=special,
    )
    history = []
    for document in linked_documents(session, order.id):
        data.links.append(CardLink(f"{document.document_type} {document.document_number}", f"document:{document.document_id}"))
        history += [f"{describe_event(event)} ({document.document_number})" for event in list_document_events(session, document.document_id)]
    data.history = sorted(history)
    data.progress = vorgangs_stand(session, order.id)
    return data
