"""Vorgang: Aus einer Bestellung einen Beleg erzeugen.

Die Ausgabe (Excel/PDF) laeuft ueber den Port `BelegAusgabe`. Ohne Angabe wird
der Standard-Adapter genutzt; Tests koennen eine Attrappe einsetzen, ohne echte
Dateien zu schreiben.
"""

from pathlib import Path

from sqlalchemy.orm import Session

from ..kern.ports import BelegAusgabe
from ..models import Document
from ..schemas import DocumentCreate
from ..services.document_service import create_document


def beleg_erzeugen(
    session: Session,
    payload: DocumentCreate,
    datev_upload_dir: Path | None = None,
    assets: set[str] | None = None,
    ausgabe: BelegAusgabe | None = None,
) -> Document:
    return create_document(
        session=session,
        payload=payload,
        datev_upload_dir=datev_upload_dir,
        assets=assets,
        ausgabe=ausgabe,
    )
