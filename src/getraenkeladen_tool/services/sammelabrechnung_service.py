"""Rueckläufe "wie geliefert" gesammelt abrechnen (Vorschlag Automationen 3.4 b, Roadmap Punkt 8).

Der haeufigste Fall: Der Lieferschein kommt unveraendert zurueck. Dann entsteht
die Rechnung genau aus dem Lieferschein-Inhalt - fuer viele Lieferscheine in einem
Lauf, nach einer Vorschau. Lieferscheine mit Abweichungen bleiben Einzelfaelle.
"""

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..kern.regeln import status as status_regeln
from ..models import Document, Order
from .belegausgabe_service import beleg_ausgeben
from .document_archive_service import document_totals
from .document_service import bestellnummer_hinweis
from .number_suggestion_service import suggest_document_number
from .order_service import create_order_invoice, delivery_note_content, delivery_note_matches_order
from .schreibsperre import schreibsperre


@dataclass(frozen=True, slots=True)
class SammelVorschlag:
    delivery_note_id: int
    order_id: int | None
    delivery_note_number: str
    customer_name: str
    total_cents: int
    ok: bool
    reason: str = ""
    hint: str = ""


def sammel_vorschau(session: Session, delivery_note_ids: list[int]) -> list[SammelVorschlag]:
    totals = document_totals(session, delivery_note_ids)
    proposals = []
    for note in session.scalars(select(Document).where(Document.id.in_(delivery_note_ids)).order_by(Document.document_number)):
        name = note.customer_name or note.customer.name
        order = session.get(Order, note.order_id) if note.order_id is not None else None
        reason = ""
        if note.document_type != "Lieferschein" or order is None:
            reason = "kein Lieferschein zu einer Bestellung"
        elif order.status != status_regeln.LIEFERSCHEIN_RAUS:
            reason = "schon berechnet" if order.status == status_regeln.BERECHNET else "kein Lieferschein zum Abrechnen"
        else:
            content = delivery_note_content(session, order.id)
            if content is None or content.document_number != note.document_number:
                reason = "neuerer Lieferschein vorhanden – einzeln abrechnen"
            elif not delivery_note_matches_order(content, order):
                reason = "Bestellung nach dem Lieferschein geändert – einzeln abrechnen"
        hints = [] if (note.customer.payment_method or "").strip() else ["Zahlart fehlt"]
        order_hint = bestellnummer_hinweis(note.customer, order)
        if order_hint:
            hints.append("Bestellnummer fehlt")
        hint = ", ".join(hints)
        proposals.append(
            SammelVorschlag(note.id, note.order_id, note.document_number, name, totals.get(note.id, 0), not reason, reason, hint)
        )
    return proposals


def sammel_abrechnen(
    session: Session,
    proposals: list[SammelVorschlag],
    document_date: str,
    assets: set[str],
    datev_upload_dir: Path | None = None,
) -> list[Document]:
    """Rechnungen fuer alle ``ok``-Vorschlaege; Nummern fortlaufend vorgeschlagen."""
    invoices = []
    for proposal in proposals:
        if not proposal.ok or proposal.order_id is None:
            continue
        # Erst sperren, dann die naechste Nummer lesen: sonst vergeben zwei PCs dieselbe.
        schreibsperre(session)
        content = delivery_note_content(session, proposal.order_id)
        number = suggest_document_number(session, "Rechnung", fallback_date=document_date)
        invoice = create_order_invoice(
            session,
            proposal.order_id,
            number,
            line_items=list(content.line_items),
            deposit_returns=list(content.deposit_returns),
            delivery_fee_enabled=content.delivery_fee_enabled,
            delivery_fee_cents=content.delivery_fee_cents,
            footer_text=None,  # automatischer Zahlungshinweis aus Zahlart und Zahlungsziel
            assets=set(),
            document_date=document_date,
        )
        for asset in sorted(assets, key=lambda name: name != "pdf"):
            try:
                beleg_ausgeben(session, invoice.id, asset, datev_upload_dir=datev_upload_dir)
            except Exception:  # noqa: BLE001 - Rechnung ist gespeichert, Datei laesst sich nachholen
                session.rollback()
        invoices.append(invoice)
    return invoices
