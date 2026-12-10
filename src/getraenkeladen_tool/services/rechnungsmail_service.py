"""Rechnung per Mail: Entwurf mit PDF-Anhang fuer das Mailprogramm.

Christiane (30.11.2026): "Re Versand per mail". Das Programm sendet nichts selbst -
es schreibt eine .eml-Datei mit "X-Unsent: 1". Outlook und Windows-Mail oeffnen sie
als Entwurf: Empfaenger, Betreff, Text und die Rechnungs-PDF stehen schon drin, der
Sachbearbeiter prueft und klickt selbst auf Senden.
"""

from dataclasses import dataclass, field
from datetime import date
from email.message import EmailMessage
from pathlib import Path

from sqlalchemy.orm import Session

from ..kern.regeln.rechnungsmail import rechnungsmail_betreff, rechnungsmail_empfaenger, rechnungsmail_text
from ..models import Document, DocumentLine
from .belegausgabe_service import beleg_ausgeben
from .company_profile_service import get_company_profile
from .document_event_service import log_document_event
from .file_service import ensure_parent_folder

MAIL_ORDNER = Path("Mail-Entwürfe")
RECHNUNGSARTIG = {"Rechnung", "Gutschrift"}


def _euro(cents: int) -> str:
    text = f"{cents / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{text} €"


def _datum(iso: str | None) -> str:
    try:
        return date.fromisoformat(iso or "").strftime("%d.%m.%Y")
    except ValueError:
        return iso or ""


def rechnungsmail_entwurf(
    session: Session,
    document_id: int,
    ziel_ordner: Path = MAIL_ORDNER,
    datev_upload_dir: Path | None = None,
) -> Path:
    """Legt den Mail-Entwurf an und gibt den Pfad der .eml-Datei zurueck."""
    document = session.get(Document, document_id)
    if document is None:
        raise ValueError("Der Beleg wurde nicht gefunden.")
    if document.document_type not in RECHNUNGSARTIG:
        raise ValueError("Per Mail gehen nur Rechnungen und Gutschriften.")
    customer = document.customer
    empfaenger = rechnungsmail_empfaenger(customer.invoice_email, customer.contact_email)
    if empfaenger is None:
        raise ValueError(f"Für {customer.name} ist keine Rechnungs- oder Kontakt-E-Mail hinterlegt.")

    pdf_path = beleg_ausgeben(session, document_id, "pdf", datev_upload_dir=datev_upload_dir)
    profil = get_company_profile(session)
    absender = (profil.legal_name if profil is not None else "") or ""
    summe = next((line.total_cents for line in document.lines if line.line_type == "summary"), None)
    if summe is None:
        summe = sum(line.total_cents for line in document.lines if isinstance(line, DocumentLine))

    message = EmailMessage()
    message["To"] = empfaenger
    if profil is not None and (profil.email or "").strip():
        message["From"] = profil.email.strip()
    message["Subject"] = rechnungsmail_betreff(document.document_type, document.document_number, absender)
    # Outlook/Windows-Mail oeffnen die Datei damit als Entwurf statt als empfangene Mail.
    message["X-Unsent"] = "1"
    message.set_content(
        rechnungsmail_text(
            document.document_type,
            document.document_number,
            _datum(document.document_date or document.delivery_date),
            _euro(summe),
            document.footer_text,
            absender,
        )
    )
    message.add_attachment(Path(pdf_path).read_bytes(), maintype="application", subtype="pdf", filename=Path(pdf_path).name)

    safe_number = "".join(char if char.isalnum() or char in "-_" else "_" for char in document.document_number)
    target = ziel_ordner / f"{document.document_type}_{safe_number}.eml"
    ensure_parent_folder(target)
    target.write_bytes(bytes(message))
    log_document_event(session, document.id, "mail_entwurf", empfaenger)
    session.commit()
    return target


@dataclass(slots=True)
class SammelMailErgebnis:
    erstellt: list[Path] = field(default_factory=list)
    ohne_mail: list[str] = field(default_factory=list)
    fehler: list[str] = field(default_factory=list)


def sammel_rechnungsmail_entwuerfe(
    session: Session,
    document_ids: list[int],
    ziel_ordner: Path = MAIL_ORDNER,
    datev_upload_dir: Path | None = None,
) -> SammelMailErgebnis:
    """Erstellt fuer mehrere Rechnungen/Gutschriften jeweils einen .eml-Entwurf mit PDF-Anhang."""
    ergebnis = SammelMailErgebnis()
    for document_id in document_ids:
        document = session.get(Document, document_id)
        if document is None or document.document_type not in RECHNUNGSARTIG:
            continue
        customer = document.customer
        empfaenger = rechnungsmail_empfaenger(customer.invoice_email, customer.contact_email) if customer else None
        if empfaenger is None:
            ergebnis.ohne_mail.append(f"{document.document_number} ({document.customer_name or (customer.name if customer else '')})")
            continue
        try:
            path = rechnungsmail_entwurf(
                session,
                document.id,
                ziel_ordner=ziel_ordner,
                datev_upload_dir=datev_upload_dir,
            )
            ergebnis.erstellt.append(path)
        except Exception as error:  # noqa: BLE001 - einzelne Fehler brechen den Stapel nicht ab
            session.rollback()
            ergebnis.fehler.append(f"{document.document_number}: {error}")
    return ergebnis
