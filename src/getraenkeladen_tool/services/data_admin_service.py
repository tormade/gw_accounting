"""Administrative Datenpflege: Bestellungen und Belege loeschen, Datenbank zuruecksetzen.

Dieser Service kapselt die gefaehrlichen, unwiderruflichen Datenoperationen fuer den
Verwaltungsbereich. Es werden ausschliesslich Datensaetze in der SQLite-Datenbank
geloescht. Bereits erzeugte Excel-/PDF-Dateien in den Kundenordnern bleiben erhalten
und muessen bei Bedarf getrennt entfernt werden.
"""

from dataclasses import dataclass
import logging

from sqlalchemy.orm import Session

from ..kern.regeln.festschreibung import ist_festgeschrieben
from ..models import (
    Customer,
    CustomerAboItem,
    CustomerAssortmentItem,
    CustomerContact,
    Document,
    DocumentEvent,
    DocumentLine,
    MasterDataChange,
    OnboardingIssue,
    OpenItem,
    Order,
    OrderDepositReturn,
    OrderLine,
    Payment,
    Product,
    ProductAlias,
)
from .settings_service import get_lock_date


_logger = logging.getLogger("getraenkeladen_tool.loeschen")


class LockedDocumentError(ValueError):
    """Ein Beleg liegt im festgeschriebenen Zeitraum (Verwaltung -> Einstellungen)."""


def locked_document_numbers(
    session: Session, *, order_id: int | None = None, document_id: int | None = None
) -> list[str]:
    """Belegnummern im festgeschriebenen Zeitraum; ohne Filter alle."""
    lock_date = get_lock_date(session)
    if lock_date is None:
        return []
    query = session.query(Document)
    if order_id is not None:
        query = query.filter(Document.order_id == order_id)
    if document_id is not None:
        query = query.filter(Document.id == document_id)
    return [
        document.document_number
        for document in query.order_by(Document.document_number)
        if ist_festgeschrieben(document.document_type, document.document_date or document.delivery_date, lock_date)
    ]


def _refuse_locked(session: Session, **filters) -> None:
    numbers = locked_document_numbers(session, **filters)
    if numbers:
        shown = ", ".join(numbers[:5]) + (" …" if len(numbers) > 5 else "")
        raise LockedDocumentError(
            f"{shown} {'ist' if len(numbers) == 1 else 'sind'} festgeschrieben (Verwaltung → Einstellungen) "
            "und kann nicht gelöscht werden – bitte stornieren."
        )


def _log_document_deletion(session: Session, document_ids: list[int], reason: str) -> None:
    """Jede Loeschung eines Belegs mit Art, Nummer und Betrag protokollieren (wie Odoo)."""
    for document in session.query(Document).filter(Document.id.in_(document_ids)):
        total = (
            session.query(DocumentLine.total_cents)
            .filter(DocumentLine.document_id == document.id, DocumentLine.line_type == "summary")
            .scalar()
        )
        amount = f"{(total or 0) / 100:.2f}".replace(".", ",")
        _logger.warning(
            "Beleg gelöscht (%s): %s %s, Lieferdatum %s, Betrag %s €",
            reason,
            document.document_type,
            document.document_number,
            document.delivery_date or "-",
            amount,
        )


@dataclass(slots=True)
class OrderOverview:
    id: int
    order_number: str
    customer_name: str
    order_date: str
    delivery_date: str
    status: str
    line_count: int
    document_count: int


@dataclass(slots=True)
class DocumentOverview:
    id: int
    document_type: str
    document_number: str
    customer_name: str
    delivery_date: str | None
    order_id: int | None
    open_item_count: int


@dataclass(slots=True)
class ResetSummary:
    orders: int = 0
    documents: int = 0
    open_items: int = 0
    customers: int = 0
    products: int = 0


def list_orders_overview(session: Session) -> list[OrderOverview]:
    orders = (
        session.query(Order)
        .order_by(Order.order_date.desc(), Order.id.desc())
        .all()
    )
    overviews: list[OrderOverview] = []
    for order in orders:
        document_count = (
            session.query(Document).filter(Document.order_id == order.id).count()
        )
        customer_name = order.customer.name if order.customer is not None else "Unbekannt"
        overviews.append(
            OrderOverview(
                id=order.id,
                order_number=order.order_number,
                customer_name=customer_name,
                order_date=order.order_date,
                delivery_date=order.delivery_date,
                status=order.status,
                line_count=len(order.lines),
                document_count=document_count,
            )
        )
    return overviews


def list_documents_overview(session: Session) -> list[DocumentOverview]:
    documents = (
        session.query(Document)
        .order_by(Document.delivery_date.desc(), Document.id.desc())
        .all()
    )
    overviews: list[DocumentOverview] = []
    for document in documents:
        open_item_count = (
            session.query(OpenItem).filter(OpenItem.document_id == document.id).count()
        )
        customer_name = (
            document.customer.name if document.customer is not None else "Unbekannt"
        )
        overviews.append(
            DocumentOverview(
                id=document.id,
                document_type=document.document_type,
                document_number=document.document_number,
                customer_name=customer_name,
                delivery_date=document.delivery_date,
                order_id=document.order_id,
                open_item_count=open_item_count,
            )
        )
    return overviews


def active_invoice_ids(session: Session, *, order_id: int | None = None, document_id: int | None = None) -> list[int]:
    """Nicht stornierte Rechnungen einer Bestellung bzw. der Beleg selbst, falls Rechnung."""
    query = session.query(Document.id).filter(Document.document_type == "Rechnung")
    if order_id is not None:
        query = query.filter(Document.order_id == order_id)
    if document_id is not None:
        query = query.filter(Document.id == document_id)
    cancelled = {
        reference_id
        for (reference_id,) in session.query(Document.reference_document_id)
        .filter(Document.document_type == "Gutschrift")
        .filter(Document.reference_document_id.is_not(None))
    }
    return [invoice_id for (invoice_id,) in query if invoice_id not in cancelled]


def delete_document(session: Session, document_id: int) -> bool:
    """Loescht einen Beleg samt Belegzeilen und offenen Posten. Idempotent."""
    exists = session.query(Document).filter(Document.id == document_id).count() > 0
    if not exists:
        return False
    _refuse_locked(session, document_id=document_id)
    _log_document_deletion(session, [document_id], "Verwaltung")
    _delete_document_dependents(session, [document_id])
    session.query(Document).filter(Document.id == document_id).delete(
        synchronize_session=False
    )
    session.commit()
    return True


def _delete_document_dependents(session: Session, document_ids: list[int]) -> None:
    """Zahlungen, offene Posten, Belegzeilen und Verlauf der Belege mitloeschen."""
    open_item_ids = [
        row[0] for row in session.query(OpenItem.id).filter(OpenItem.document_id.in_(document_ids)).all()
    ]
    if open_item_ids:
        session.query(Payment).filter(Payment.open_item_id.in_(open_item_ids)).delete(synchronize_session=False)
    session.query(OpenItem).filter(OpenItem.document_id.in_(document_ids)).delete(synchronize_session=False)
    session.query(DocumentLine).filter(DocumentLine.document_id.in_(document_ids)).delete(synchronize_session=False)
    session.query(DocumentEvent).filter(DocumentEvent.document_id.in_(document_ids)).delete(synchronize_session=False)
    # Selbstreferenz (Gutschrift -> stornierte Rechnung) loesen, damit Foreign-Key-Pruefung sauber bleibt.
    session.query(Document).filter(Document.reference_document_id.in_(document_ids)).update(
        {Document.reference_document_id: None}, synchronize_session=False
    )


def delete_order(session: Session, order_id: int) -> bool:
    """Loescht eine Bestellung samt Positionen, Pfand-Rueckgaben und zugehoerigen Belegen."""
    exists = session.query(Order).filter(Order.id == order_id).count() > 0
    if not exists:
        return False
    _refuse_locked(session, order_id=order_id)
    document_ids = [
        row[0]
        for row in session.query(Document.id).filter(Document.order_id == order_id).all()
    ]
    if document_ids:
        _log_document_deletion(session, document_ids, "mit Bestellung")
        _delete_document_dependents(session, document_ids)
        session.query(Document).filter(Document.id.in_(document_ids)).delete(
            synchronize_session=False
        )
    session.query(OrderLine).filter(OrderLine.order_id == order_id).delete(
        synchronize_session=False
    )
    session.query(OrderDepositReturn).filter(
        OrderDepositReturn.order_id == order_id
    ).delete(synchronize_session=False)
    session.query(Order).filter(Order.id == order_id).delete(synchronize_session=False)
    session.commit()
    return True


def _delete_transactional_tables(session: Session) -> ResetSummary:
    _refuse_locked(session)
    summary = ResetSummary(
        orders=session.query(Order).count(),
        documents=session.query(Document).count(),
        open_items=session.query(OpenItem).count(),
    )
    _logger.warning(
        "Zurücksetzen: %s Bestellungen, %s Belege, %s offene Posten gelöscht",
        summary.orders,
        summary.documents,
        summary.open_items,
    )
    session.query(Payment).delete(synchronize_session=False)
    session.query(DocumentEvent).delete(synchronize_session=False)
    session.query(OpenItem).delete(synchronize_session=False)
    session.query(DocumentLine).delete(synchronize_session=False)
    session.query(Document).update({Document.reference_document_id: None}, synchronize_session=False)
    session.query(Document).delete(synchronize_session=False)
    session.query(OrderLine).delete(synchronize_session=False)
    session.query(OrderDepositReturn).delete(synchronize_session=False)
    session.query(Order).delete(synchronize_session=False)
    return summary


def reset_transactional_data(session: Session) -> ResetSummary:
    """Loescht alle Bestellungen, Belege und offenen Posten. Stammdaten bleiben erhalten."""
    summary = _delete_transactional_tables(session)
    session.commit()
    return summary


def reset_all_data(session: Session) -> ResetSummary:
    """Loescht die komplette Arbeitsdatenbank inklusive Kunden- und Artikelstammdaten.

    Erhalten bleiben nur seed-basierte Vorgaben wie die Standard-Einheiten (dropdown_options).
    """
    summary = _delete_transactional_tables(session)
    summary.customers = session.query(Customer).count()
    summary.products = session.query(Product).count()
    session.query(CustomerAboItem).delete(synchronize_session=False)
    session.query(CustomerContact).delete(synchronize_session=False)
    session.query(CustomerAssortmentItem).delete(synchronize_session=False)
    session.query(ProductAlias).delete(synchronize_session=False)
    session.query(OnboardingIssue).delete(synchronize_session=False)
    session.query(MasterDataChange).delete(synchronize_session=False)
    session.query(Customer).delete(synchronize_session=False)
    session.query(Product).delete(synchronize_session=False)
    session.commit()
    return summary
