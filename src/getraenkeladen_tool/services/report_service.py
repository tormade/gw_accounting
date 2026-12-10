from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from pathlib import Path
from dataclasses import dataclass
import logging

from ..models import Customer, Document, OpenItem, Order, Payment
from .document_event_service import log_document_event
from .file_service import ensure_parent_folder

_logger = logging.getLogger("getraenkeladen_tool.zahlungen")


@dataclass(frozen=True)
class DashboardSummary:
    target_date: str
    delivery_count: int
    open_item_count: int
    due_contact_count: int
    next_steps: tuple[str, str, str]


@dataclass(frozen=True, slots=True)
class InvoiceWorkItem:
    id: int
    customer_name: str
    document_number: str
    document_date: str | None
    due_date: str | None
    amount_cents: int
    payment_method: str
    status: str
    status_bucket: str
    paid_cents: int = 0
    remaining_cents: int = 0
    document_id: int | None = None


@dataclass(frozen=True, slots=True)
class DeliveryReturnWorkItem:
    order_id: int
    order_number: str
    customer_name: str
    delivery_date: str
    delivery_slot: str | None
    delivery_note_number: str


@dataclass(frozen=True, slots=True)
class CustomerInvoiceWarning:
    open_count: int
    due_count: int
    overdue_count: int
    amount_cents: int


def get_dashboard_summary(session: Session, target_date: str) -> DashboardSummary:
    return DashboardSummary(
        target_date=target_date,
        delivery_count=len(list_daily_deliveries(session, target_date)),
        open_item_count=len(list_open_items(session)),
        due_contact_count=len(list_due_contacts(session, target_date)),
        next_steps=(
            f"Lieferliste fuer {target_date} pruefen.",
            "Offene Posten kontrollieren und Zahlungseingaenge markieren.",
            "Faellige Kundenkontakte abarbeiten.",
        ),
    )


def list_open_items(session: Session, payment_method: str | None = None) -> list[OpenItem]:
    statement = (
        select(OpenItem)
        .where(OpenItem.status == "offen")
        .order_by(OpenItem.due_date, OpenItem.customer_name, OpenItem.document_number)
    )
    if payment_method:
        statement = statement.where(OpenItem.payment_method == payment_method)
    return list(session.scalars(statement))


def list_invoice_worklist(session: Session, status_filter: str = "offen", target_date: str | None = None) -> list[InvoiceWorkItem]:
    """Rechnungsliste je Filter.

    "alle" = alle noch offenen (inkl. teilbezahlt), "gesamt" = wirklich alle
    (auch bezahlt und storniert), sonst ein Status-/Faelligkeitsfilter.
    """
    statement = select(OpenItem).order_by(OpenItem.due_date, OpenItem.customer_name, OpenItem.document_number)
    if status_filter not in ("bezahlt", "storniert", "gesamt"):
        statement = statement.where(OpenItem.status.not_in(("bezahlt", "storniert")))
    paid_by_item = dict(
        session.execute(select(Payment.open_item_id, func.sum(Payment.amount_cents)).group_by(Payment.open_item_id)).all()
    )
    items = sorted(
        (_invoice_work_item(item, target_date, int(paid_by_item.get(item.id) or 0)) for item in session.scalars(statement)),
        key=_invoice_sort_key,
    )
    if status_filter in ("alle", "gesamt"):
        return items
    return [item for item in items if item.status_bucket == status_filter or item.status == status_filter]


def get_customer_invoice_warning(session: Session, customer_id: int, target_date: str | None = None) -> CustomerInvoiceWarning:
    """Offene Rechnungen eines Kunden: ueber die Kunden-ID (nicht den Namen), ohne
    stornierte und bezahlte Posten, Betrag = noch offener Rest (Teilzahlungen abgezogen)."""
    items = list(
        session.scalars(
            select(OpenItem)
            .join(Document, Document.id == OpenItem.document_id)
            .where(Document.customer_id == customer_id)
            .where(OpenItem.status.not_in(("bezahlt", "storniert")))
            .order_by(OpenItem.due_date, OpenItem.document_number)
        )
    )
    due_count = 0
    overdue_count = 0
    if target_date:
        for item in items:
            if item.due_date == target_date:
                due_count += 1
            elif item.due_date and item.due_date < target_date:
                overdue_count += 1
    return CustomerInvoiceWarning(
        open_count=len(items),
        due_count=due_count,
        overdue_count=overdue_count,
        amount_cents=sum(remaining_cents(session, item) for item in items),
    )


def list_open_delivery_returns(session: Session) -> list[DeliveryReturnWorkItem]:
    orders = session.scalars(
        select(Order)
        .where(Order.status == "lieferauftrag_erstellt")
        .order_by(Order.delivery_date, Order.delivery_slot, Order.customer_id, Order.order_number)
    )
    items: list[DeliveryReturnWorkItem] = []
    for order in orders:
        cancelled_invoices = (
            select(Document.reference_document_id)
            .where(Document.document_type == "Gutschrift")
            .where(Document.reference_document_id.is_not(None))
        )
        invoice_exists = session.scalar(
            select(Document.id)
            .where(Document.order_id == order.id)
            .where(Document.document_type == "Rechnung")
            .where(Document.id.not_in(cancelled_invoices))
            .limit(1)
        )
        if invoice_exists is not None:
            continue
        delivery_note = session.scalar(
            select(Document)
            .where(Document.order_id == order.id)
            .where(Document.document_type == "Lieferschein")
            .order_by(Document.id.desc())
            .limit(1)
        )
        if delivery_note is None:
            continue
        items.append(
            DeliveryReturnWorkItem(
                order_id=order.id,
                order_number=order.order_number,
                customer_name=order.customer.name,
                delivery_date=order.delivery_date,
                delivery_slot=order.delivery_slot,
                delivery_note_number=delivery_note.document_number,
            )
        )
    return items


def paid_cents(session: Session, open_item_id: int) -> int:
    return int(
        session.scalar(
            select(func.coalesce(func.sum(Payment.amount_cents), 0)).where(Payment.open_item_id == open_item_id)
        )
        or 0
    )


def list_payments(session: Session, open_item_id: int) -> list[Payment]:
    return list(
        session.scalars(
            select(Payment).where(Payment.open_item_id == open_item_id).order_by(Payment.payment_date, Payment.id)
        )
    )


# Gruende fuer einen ausgebuchten Rest (Odoo "als voll bezahlt markieren", Dolibarr close_code).
WRITE_OFF_REASONS = ("Skonto", "Bankgebühr", "Forderungsausfall", "Sonstiges")
PAYMENT_METHODS = ("Überweisung", "Lastschrift", "Bar", "Sonstiges")


def remaining_cents(session: Session, open_item: OpenItem) -> int:
    """Noch offen = Betrag - Zahlungen - ausgebuchter Rest (storniert: 0)."""
    if open_item.status == "storniert":
        return 0
    return max(open_item.amount_cents - paid_cents(session, open_item.id) - (open_item.write_off_cents or 0), 0)


class OverpaymentError(ValueError):
    """Zahlung uebersteigt den offenen Rest - erst nach ausdruecklicher Bestaetigung erfassen."""

    def __init__(self, overpaid_cents: int, remaining_cents: int) -> None:
        self.overpaid_cents = overpaid_cents
        self.remaining_cents = remaining_cents
        super().__init__(
            f"Die Zahlung ist {_format_cents(overpaid_cents)} € höher als der offene Rest "
            f"von {_format_cents(remaining_cents)} €."
        )


def record_payment(
    session: Session,
    open_item_id: int,
    amount_cents: int,
    payment_date: str | None = None,
    note: str | None = None,
    allow_overpayment: bool = False,
    method: str | None = None,
    write_off_reason: str | None = None,
) -> OpenItem:
    """Zahlungseingang erfassen; der Status folgt aus der Summe aller Zahlungen.

    Eine Ueberzahlung wird wie in Dolibarr nicht still angenommen, sondern erst mit
    ``allow_overpayment=True`` (nach Rueckfrage in der Oberflaeche)."""
    open_item = session.get(OpenItem, open_item_id)
    if open_item is None:
        raise ValueError("Offener Posten wurde nicht gefunden.")
    if open_item.status == "storniert":
        raise ValueError("Die Rechnung ist storniert. Zahlungen sind nicht mehr möglich.")
    if amount_cents <= 0:
        raise ValueError("Bitte einen Betrag größer 0 eingeben.")
    remaining = remaining_cents(session, open_item)
    if amount_cents > remaining and not allow_overpayment:
        raise OverpaymentError(amount_cents - remaining, remaining)
    if write_off_reason is not None and write_off_reason not in WRITE_OFF_REASONS:
        raise ValueError("Unbekannter Grund für das Ausbuchen.")
    session.add(
        Payment(
            open_item_id=open_item.id,
            payment_date=payment_date or date.today().isoformat(),
            amount_cents=amount_cents,
            method=(method or "").strip() or None,
            note=(note or "").strip() or None,
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
    )
    if write_off_reason and amount_cents < remaining:
        # Rest mit Grund ausbuchen: Rechnung gilt danach als bezahlt.
        open_item.write_off_cents = remaining - amount_cents
        open_item.write_off_reason = write_off_reason
        log_document_event(
            session,
            open_item.document_id,
            "rest_ausgebucht",
            f"{_format_cents(open_item.write_off_cents)} EUR ({write_off_reason})",
        )
    session.flush()
    _sync_open_item_status(session, open_item)
    log_document_event(session, open_item.document_id, "zahlung_erfasst", f"{_format_cents(amount_cents)} EUR")
    _logger.info("Zahlung erfasst: %s, %s €", open_item.document_number, _format_cents(amount_cents))
    session.commit()
    session.refresh(open_item)
    return open_item


def delete_payment(session: Session, payment_id: int) -> OpenItem:
    payment = session.get(Payment, payment_id)
    if payment is None:
        raise ValueError("Zahlung wurde nicht gefunden.")
    open_item = session.get(OpenItem, payment.open_item_id)
    log_document_event(session, open_item.document_id, "zahlung_geloescht", f"{_format_cents(payment.amount_cents)} EUR")
    if open_item.write_off_cents:
        # Der ausgebuchte Rest gehoerte zu dieser Zahlung - mit ihr zurueck.
        open_item.write_off_cents = 0
        open_item.write_off_reason = None
    _logger.warning("Zahlung gelöscht: %s, %s €", open_item.document_number, _format_cents(payment.amount_cents))
    session.delete(payment)
    session.flush()
    _sync_open_item_status(session, open_item)
    session.commit()
    session.refresh(open_item)
    return open_item


def _sync_open_item_status(session: Session, open_item: OpenItem) -> None:
    if open_item.status == "storniert":
        return
    paid = paid_cents(session, open_item.id) + (open_item.write_off_cents or 0)
    if paid <= 0:
        open_item.status = "offen"
    elif paid < open_item.amount_cents:
        open_item.status = "teilbezahlt"
    else:
        open_item.status = "bezahlt"


def mark_open_item_paid(session: Session, open_item_id: int) -> OpenItem:
    """Restbetrag als Zahlung von heute erfassen."""
    open_item = session.get(OpenItem, open_item_id)
    if open_item is None:
        raise ValueError("Offener Posten wurde nicht gefunden.")
    remaining = remaining_cents(session, open_item)
    if remaining > 0:
        return record_payment(session, open_item.id, remaining)
    open_item.status = "bezahlt"
    session.commit()
    session.refresh(open_item)
    return open_item


def mark_open_item_partially_paid(session: Session, open_item_id: int, amount_cents: int | None = None) -> OpenItem:
    """Teilzahlung erfassen. Ohne Betrag (Altweg) nur den Status setzen."""
    if amount_cents is not None:
        return record_payment(session, open_item_id, amount_cents)
    open_item = session.get(OpenItem, open_item_id)
    if open_item is None:
        raise ValueError("Offener Posten wurde nicht gefunden.")

    open_item.status = "teilbezahlt"
    session.commit()
    session.refresh(open_item)
    return open_item


def list_due_contacts(session: Session, target_date: str) -> list[Customer]:
    return list(
        session.scalars(
            select(Customer)
            .where(Customer.next_contact_date == target_date)
            .order_by(Customer.name)
        )
    )


def list_contacts_due_until(session: Session, target_date: str, since: str | None = None) -> list[Customer]:
    """Aktive Kunden mit Wiedervorlage bis zum Stichtag, die neuesten zuerst.

    ``since`` begrenzt nach hinten: Uralte, nie gepflegte Wiedervorlagen aus der
    Datenuebernahme sollen die heutigen Anrufe nicht verdraengen.
    """
    query = (
        select(Customer)
        .where(Customer.is_active == True)  # noqa: E712
        # Kunden, die sich selbst melden, gehoeren nicht auf die Anrufliste (Zielbild).
        .where(Customer.self_reporting == False)  # noqa: E712
        .where(Customer.next_contact_date.is_not(None))
        .where(Customer.next_contact_date != "")
        .where(Customer.next_contact_date <= target_date)
        .order_by(Customer.next_contact_date.desc(), Customer.name)
    )
    if since is not None:
        query = query.where(Customer.next_contact_date >= since)
    customers = list(session.scalars(query))
    # Pausierte Kunden (Urlaub/Pause bis >= Stichtag) fallen aus der Anrufliste heraus.
    return [
        customer
        for customer in customers
        if not ((customer.pause_until or "").strip()[:10] >= target_date)
    ]


def list_orders_for_delivery_date(session: Session, target_date: str) -> list[Order]:
    """Noch nicht berechnete Bestellungen mit Lieferdatum am Stichtag, nach Zeitfenster."""
    return list(
        session.scalars(
            select(Order)
            .options(selectinload(Order.customer))
            .where(Order.delivery_date == target_date)
            .where(Order.status.in_(("geplant", "lieferauftrag_erstellt")))
            .order_by(Order.delivery_slot, Order.order_number)
        )
    )


def list_daily_deliveries(session: Session, target_date: str) -> list[Document]:
    return list(
        session.scalars(
            select(Document)
            .where(Document.delivery_date == target_date)
            .where(Document.document_type == "Lieferschein")
            .where(Document.number_released == False)  # noqa: E712
            .order_by(Document.delivery_slot, Document.document_number)
        )
    )


def export_open_items_csv(session: Session, output_path: Path) -> Path:
    rows = [["Kunde", "Rechnungsnr.", "Rechnungsdatum", "Faelligkeit", "Zahlart", "Betrag EUR", "Bezahlt EUR", "Rest EUR", "Status"]]
    for item in list_invoice_worklist(session, "alle", date.today().isoformat()):
        rows.append(
            [
                item.customer_name,
                item.document_number,
                item.document_date or "",
                item.due_date or "",
                item.payment_method,
                _format_cents(item.amount_cents),
                _format_cents(item.paid_cents),
                _format_cents(item.remaining_cents),
                item.status,
            ]
        )
    return _write_csv(output_path, rows)


def export_daily_deliveries_csv(session: Session, target_date: str, output_path: Path) -> Path:
    rows = [["Datum", "Zeitfenster", "Belegnr.", "Kunde", "Adresse", "Hinweise", "Oeffnungszeiten"]]
    for document in list_daily_deliveries(session, target_date):
        rows.append(
            [
                document.delivery_date or "",
                document.delivery_slot or "",
                document.document_number,
                document.customer.name,
                document.customer.address or "",
                document.customer.delivery_notes or "",
                document.customer.opening_hours or "",
            ]
        )
    return _write_csv(output_path, rows)


def export_due_contacts_csv(session: Session, target_date: str, output_path: Path) -> Path:
    rows = [["Kontakttermin", "Kunde", "E-Mail", "Hinweise"]]
    for customer in list_due_contacts(session, target_date):
        rows.append(
            [
                customer.next_contact_date or "",
                customer.name,
                customer.contact_email or "",
                customer.delivery_notes or "",
            ]
        )
    return _write_csv(output_path, rows)


def _format_cents(value: int) -> str:
    return f"{value / 100:.2f}".replace(".", ",")


def _invoice_work_item(item: OpenItem, target_date: str | None, paid: int = 0) -> InvoiceWorkItem:
    return InvoiceWorkItem(
        id=item.id,
        customer_name=item.customer_name,
        document_number=item.document_number,
        document_date=item.document_date,
        due_date=item.due_date,
        amount_cents=item.amount_cents,
        payment_method=item.payment_method,
        status=item.status,
        status_bucket=_invoice_status_bucket(item, target_date),
        paid_cents=paid,
        remaining_cents=max(item.amount_cents - paid - (item.write_off_cents or 0), 0) if item.status != "storniert" else 0,
        document_id=item.document_id,
    )


def _invoice_status_bucket(item: OpenItem, target_date: str | None) -> str:
    if item.status in ("bezahlt", "storniert"):
        return item.status
    if item.due_date and target_date and item.due_date < target_date:
        return "ueberfaellig"
    if item.status == "teilbezahlt":
        return "teilbezahlt"
    if item.due_date and target_date:
        if item.due_date < target_date:
            return "ueberfaellig"
        if item.due_date == target_date:
            return "faellig"
    return "offen"


def _invoice_sort_key(item: InvoiceWorkItem) -> tuple[int, str, str, str]:
    priority = {
        "ueberfaellig": 0,
        "faellig": 1,
        "teilbezahlt": 2,
        "offen": 3,
        "bezahlt": 4,
        "storniert": 5,
    }.get(item.status_bucket, 9)
    return (priority, item.due_date or "9999-12-31", item.customer_name, item.document_number)


def _write_csv(output_path: Path, rows: list[list[str]]) -> Path:
    ensure_parent_folder(output_path)
    output_path.write_text(
        "\n".join(";".join(_escape_csv_cell(cell)) for cell in rows) + "\n",
        encoding="utf-8",
    )
    return output_path


def _escape_csv_cell(value: str) -> str:
    if any(character in value for character in ['"', ";", "\n"]):
        return '"' + value.replace('"', '""') + '"'
    return value
