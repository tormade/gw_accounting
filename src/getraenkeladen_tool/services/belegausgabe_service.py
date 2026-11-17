"""Belegausgabe: PDF und Excel entstehen aus dem gespeicherten Beleg, wenn sie gebraucht werden.

Wie Odoo/Dolibarr (siehe docs/vorschlag-belegausgabe-2026-10-11.md): Der Beleg ist
der Datensatz, die PDF eine Ausgabe davon. ``beleg_ausgeben`` liefert die Datei;
gibt es sie schon, wird sie nur geoeffnet - eine einmal erzeugte Rechnungs-PDF
bleibt so die verbindliche Fassung (Odoo: "we don't regenerate pdf if it already
exists"). Fehlt sie, wird sie aus Snapshot und Kopfdaten des Belegs erzeugt.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document
from .document_archive_service import regenerate_document_asset
from .document_service import _copy_invoice_pdf_to_datev, _try_copy_to_datev

_logger = logging.getLogger("getraenkeladen_tool.belege")
RECHNUNGSARTIGE = {"Rechnung", "Gutschrift"}


def beleg_ausgeben(
    session: Session,
    document_id: int,
    asset: str,
    datev_upload_dir: Path | None = None,
) -> Path:
    """PDF oder Excel eines Belegs bereitstellen (erzeugen, falls noch nicht vorhanden)."""
    if asset not in {"pdf", "excel"}:
        raise ValueError("Es gibt nur PDF und Excel.")
    document = session.get(Document, document_id)
    if document is None or document.number_released:
        raise ValueError("Der Beleg wurde nicht gefunden.")
    path = Path(document.pdf_path if asset == "pdf" else document.excel_path)

    if not path.exists():
        regenerate_document_asset(session, document_id, asset, event="datei_erzeugt")
        document = session.get(Document, document_id)
        _logger.info("%s erzeugt: %s %s", asset.upper(), document.document_type, document.document_number)

    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if asset == "pdf" and document.pdf_created_at is None:
        document.pdf_created_at = stamp
    if asset == "excel" and document.excel_created_at is None:
        document.excel_created_at = stamp
    if (
        asset == "pdf"
        and document.document_type in RECHNUNGSARTIGE
        and datev_upload_dir is not None
        and not document.datev_export_path
    ):
        # Erste Rechnungs-PDF geht wie bisher in den DATEV-Ordner (Monat des Rechnungsdatums).
        document_date = document.document_date or document.delivery_date or "ohne-datum"
        document.datev_export_path = _try_copy_to_datev(path, datev_upload_dir, document_date)
    session.commit()
    return path


def file_state(document: Document) -> dict[str, bool]:
    """Welche Dateien es gibt und ob eine schon erzeugte Datei verschwunden ist."""
    state = {}
    for asset, raw_path, created_at in (
        ("pdf", document.pdf_path, document.pdf_created_at),
        ("excel", document.excel_path, document.excel_created_at),
    ):
        exists = bool(raw_path) and Path(raw_path).exists()
        state[asset] = exists
        state[f"{asset}_missing"] = created_at is not None and not exists
    return state


@dataclass(frozen=True, slots=True)
class DatevAbgleich:
    kopiert: int
    schon_da: int
    ohne_pdf: int
    fehler: tuple[str, ...] = ()


def datev_ordner_auffuellen(session: Session, datev_upload_dir: Path) -> DatevAbgleich:
    """Jede Rechnung und Gutschrift mit PDF, die im DATEV-Ordner fehlt, hineinkopieren.

    Fuer einen neu gewaehlten Ordner (z. B. auf der NAS) oder nachdem der Ordner
    nicht erreichbar war. Lieferscheine kommen nie hinein. Vorhandene Dateien
    werden nicht ueberschrieben; Ablage wie beim Erstellen: Unterordner je Monat.
    """
    kopiert = schon_da = ohne_pdf = 0
    fehler: list[str] = []
    documents = session.scalars(
        select(Document)
        .where(Document.document_type.in_(tuple(RECHNUNGSARTIGE)))
        .where(Document.number_released == False)  # noqa: E712
        .order_by(Document.id)
    ).all()
    for document in documents:
        pdf = Path(document.pdf_path) if document.pdf_path else None
        if pdf is None or not pdf.is_file():
            ohne_pdf += 1
            continue
        document_date = document.document_date or document.delivery_date or "ohne-datum"
        target = datev_upload_dir / document_date[:7] / pdf.name
        if target.is_file():
            schon_da += 1
            document.datev_export_path = str(target)
            continue
        try:
            document.datev_export_path = str(_copy_invoice_pdf_to_datev(pdf, datev_upload_dir, document_date))
            kopiert += 1
        except OSError as error:
            fehler.append(f"{document.document_number}: {error}")
    session.commit()
    return DatevAbgleich(kopiert=kopiert, schon_da=schon_da, ohne_pdf=ohne_pdf, fehler=tuple(fehler))
