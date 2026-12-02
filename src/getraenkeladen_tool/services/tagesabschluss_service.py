"""Tagesabschluss: alle Lieferscheine eines Tages - zurueck? abgerechnet? bezahlt?

Branchenvergleich, Pipeline Nr. 2 (beschlossen). Abends ein Blick genuegt.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document, OpenItem
from .daily_print_service import delivery_notes_for_day


@dataclass(frozen=True, slots=True)
class TagesabschlussZeile:
    delivery_note_id: int
    delivery_note_number: str
    customer_name: str
    returned: bool
    invoice_number: str | None
    paid: bool


def tagesabschluss(session: Session, target_date: str) -> list[TagesabschlussZeile]:
    cancelled = {
        reference
        for (reference,) in session.execute(select(Document.reference_document_id).where(Document.document_type == "Gutschrift"))
        if reference is not None
    }
    rows = []
    for note in delivery_notes_for_day(session, target_date):
        invoice = None
        if note.order_id is not None:
            invoice = session.scalar(
                select(Document)
                .where(Document.order_id == note.order_id)
                .where(Document.document_type == "Rechnung")
                .where(Document.number_released == False)  # noqa: E712
                .where(Document.id.not_in(cancelled) if cancelled else Document.id.is_not(None))
                .order_by(Document.id.desc())
                .limit(1)
            )
        status = session.scalar(select(OpenItem.status).where(OpenItem.document_id == invoice.id)) if invoice else None
        rows.append(
            TagesabschlussZeile(
                note.id,
                note.document_number,
                note.customer_name or note.customer.name,
                invoice is not None,
                invoice.document_number if invoice else None,
                status == "bezahlt",
            )
        )
    return rows
