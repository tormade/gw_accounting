"""Drucken auf vorgedrucktes Briefbogenpapier.

Abgelegte PDFs tragen den Briefbogen als Hintergrund - so gehen sie per Mail raus
und muessen nach dem Drucken nicht wieder eingescannt werden. Im Drucker liegt im
Betrieb aber Papier, auf dem der Briefbogen schon steht. Zum Ausdrucken entsteht
deshalb eine Druckfassung ohne Hintergrundbild (Einstellung "Druckpapier"); sie wird
nicht abgelegt und gilt nicht als Beleg.
"""

from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from ..models import Document
from .belegausgabe_service import beleg_ausgeben
from .pdf_service import ohne_briefbogen
from .settings_service import is_letterhead_paper

# Relativ zum Ablageordner, wie "Tagesdruck".
DRUCK_ORDNER = Path("Druck")


def druckfassung(session: Session, source: Path, target: Path) -> Path:
    """Datei, die gedruckt wird: auf Briefbogenpapier ``source`` ohne Briefbogen
    (als ``target``), auf weissem Papier ``source`` selbst."""
    if not is_letterhead_paper(session):
        return source
    try:
        return ohne_briefbogen(source, target)
    except PermissionError:
        # Die vorige Druckfassung ist noch im PDF-Programm geoeffnet (Windows sperrt sie).
        return ohne_briefbogen(source, target.with_name(f"{target.stem}_{datetime.now():%H%M%S}{target.suffix}"))


def beleg_drucken(
    session: Session,
    document_id: int,
    print_dir: Path = DRUCK_ORDNER,
    datev_upload_dir: Path | None = None,
) -> Path:
    """Belegkarte "Drucken": stellt erst die abgelegte PDF bereit (wie "PDF", inklusive
    DATEV-Kopie bei der ersten Rechnungs-PDF) und liefert dann die Datei zum Drucken."""
    archived = beleg_ausgeben(session, document_id, "pdf", datev_upload_dir=datev_upload_dir)
    document = session.get(Document, document_id)
    safe_number = "".join(char if char.isalnum() or char in "-_" else "_" for char in document.document_number)
    return druckfassung(session, archived, print_dir / f"{document.document_type}_{safe_number}_Druck.pdf")
