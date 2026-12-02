"""Zahlen fuer Seitenleiste und Uebersicht: wie viel Arbeit liegt gerade an?

Die Werte stehen bewusst in der Navigation und auf der Startseite. So ist beim
Blick auf das Fenster sichtbar, wo etwas offen ist, ohne jeden Bereich zu oeffnen.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Customer, Document, OpenItem, Order, Payment


@dataclass(frozen=True, slots=True)
class WorkloadSummary:
    active_customers: int
    open_orders: int
    open_returns: int
    open_invoices: int
    open_invoice_amount_cents: int
    # Teil der offenen Rechnungen, dessen Faelligkeit schon vorbei ist.
    overdue_invoices: int = 0
    overdue_invoice_amount_cents: int = 0


def get_workload_summary(session: Session, today: date | None = None) -> WorkloadSummary:
    active_customers = session.scalar(
        select(func.count(Customer.id)).where(Customer.is_active == True)  # noqa: E712
    )
    # "Offen" = noch ohne Lieferschein; Bestellungen mit Lieferschein zaehlen als
    # offener Ruecklauf (eigene Kachel) - so passt die Zahl zum Filter der Liste.
    open_orders = session.scalar(select(func.count(Order.id)).where(Order.status == "geplant"))
    still_open = OpenItem.status.notin_(("bezahlt", "storniert"))
    open_invoices = session.scalar(select(func.count(OpenItem.id)).where(still_open))
    # Offener Betrag = Rechnungsbetraege minus bereits erfasste Teilzahlungen.
    invoiced = session.scalar(select(func.coalesce(func.sum(OpenItem.amount_cents), 0)).where(still_open))
    already_paid = session.scalar(
        select(func.coalesce(func.sum(Payment.amount_cents), 0))
        .join(OpenItem, OpenItem.id == Payment.open_item_id)
        .where(still_open)
    )
    open_invoice_amount = int(invoiced or 0) - int(already_paid or 0)
    # Gleiche Regel wie "Heute zu klaeren": faellig vor heute und noch nicht bezahlt.
    today_iso = (today or date.today()).isoformat()
    overdue_condition = still_open & OpenItem.due_date.is_not(None) & (OpenItem.due_date != "") & (
        OpenItem.due_date < today_iso
    )
    overdue_count = session.scalar(select(func.count(OpenItem.id)).where(overdue_condition))
    overdue_invoiced = session.scalar(select(func.coalesce(func.sum(OpenItem.amount_cents), 0)).where(overdue_condition))
    overdue_paid = session.scalar(
        select(func.coalesce(func.sum(Payment.amount_cents), 0))
        .join(OpenItem, OpenItem.id == Payment.open_item_id)
        .where(overdue_condition)
    )
    return WorkloadSummary(
        active_customers=int(active_customers or 0),
        open_orders=int(open_orders or 0),
        open_returns=count_open_returns(session),
        open_invoices=int(open_invoices or 0),
        open_invoice_amount_cents=int(open_invoice_amount or 0),
        overdue_invoices=int(overdue_count or 0),
        overdue_invoice_amount_cents=int(overdue_invoiced or 0) - int(overdue_paid or 0),
    )


def count_open_returns(session: Session) -> int:
    """Lieferscheine, zu denen es keine gueltige Rechnung gibt.

    Eine stornierte Rechnung zaehlt nicht: Der Lieferschein ist dann wieder abzurechnen.
    Sonst zeigte die Seitenleiste eine andere Zahl als die Liste der offenen Ruecklaeufe.
    """
    cancelled_invoices = (
        select(Document.reference_document_id)
        .where(Document.document_type == "Gutschrift")
        .where(Document.reference_document_id.is_not(None))
    )
    invoiced_orders = (
        select(Document.order_id)
        .where(Document.document_type == "Rechnung")
        .where(Document.order_id.is_not(None))
        .where(Document.id.not_in(cancelled_invoices))
    )
    offen = session.scalar(
        select(func.count(func.distinct(Document.order_id)))
        .where(Document.document_type == "Lieferschein")
        .where(Document.order_id.is_not(None))
        .where(Document.order_id.notin_(invoiced_orders))
    )
    return int(offen or 0)
