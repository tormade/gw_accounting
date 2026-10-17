"""Belegverlauf: nachvollziehbar, was mit einem Beleg passiert ist.

Eintraege werden nur hinzugefuegt (nie geaendert); der Aufrufer committet
zusammen mit seiner eigentlichen Aenderung.
"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DocumentEvent

EVENT_LABELS = {
    "erstellt": "Erstellt",
    "neu_erzeugt": "Datei neu erzeugt",
    "datei_erzeugt": "Datei erzeugt",
    "zahlung_erfasst": "Zahlung erfasst",
    "zahlung_geloescht": "Zahlung gelöscht",
    "rest_ausgebucht": "Rest ausgebucht",
    "storniert": "Storniert",
    "erinnerung": "Zahlungserinnerung",
}


def log_document_event(session: Session, document_id: int, event: str, detail: str | None = None) -> None:
    session.add(
        DocumentEvent(
            document_id=document_id,
            event=event,
            detail=detail,
            created_at=datetime.now().isoformat(timespec="seconds"),
        )
    )


def list_document_events(session: Session, document_id: int) -> list[DocumentEvent]:
    return list(
        session.scalars(
            select(DocumentEvent)
            .where(DocumentEvent.document_id == document_id)
            .order_by(DocumentEvent.created_at, DocumentEvent.id)
        )
    )


def describe_event(event: DocumentEvent) -> str:
    when = event.created_at[:16].replace("T", " ")
    try:
        day, time = when.split(" ")
        year, month, date_day = day.split("-")
        when = f"{date_day}.{month}.{year} {time}"
    except ValueError:
        pass
    label = EVENT_LABELS.get(event.event, event.event)
    return f"{when}: {label}" + (f" – {event.detail}" if event.detail else "")
