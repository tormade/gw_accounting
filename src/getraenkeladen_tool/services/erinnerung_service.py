"""Zahlungserinnerungen vorbereiten (Vorschlag Automationen 2026-10-17, 3.5).

Vorbild Dolibarr: Die eingebaute Aufgabe "SendEmailsRemindersOnInvoiceDueDate"
erinnert n Tage nach Faelligkeit, je Zahlungsart, mit Textvorlage. Hier entsteht
ein PDF-Brief je Rechnung auf dem Briefbogen (Mail kommt spaeter). Erinnert wird
nur, was eine Faelligkeit hat (Ueberweisung) - Lastschriften zieht man selbst ein.
"""

from dataclasses import dataclass
from datetime import date, datetime
from email.message import EmailMessage
from functools import partial
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..kern.regeln.girocode import epc_text
from ..kern.regeln.rechnungsmail import rechnungsmail_empfaenger
from ..models import Document, DocumentEvent, OpenItem
from .belegausgabe_service import beleg_ausgeben
from .company_profile_service import get_company_profile
from .file_service import ensure_parent_folder
from .girocode_service import girocode_konto
from .pdf_service import (
    BRAND_GREEN,
    CONTENT_LEFT_MARGIN,
    CONTENT_RIGHT_MARGIN,
    _draw_page_background,
    _girocode_block,
    _load_letterhead,
)
from .rechnungsmail_service import MAIL_ORDNER, SammelMailErgebnis
from .report_service import paid_cents, remaining_cents
from .settings_service import get_reminder_days, get_reminder_text

ERINNERUNG_EVENT = "erinnerung"
MAX_STUFE = 2


@dataclass(frozen=True, slots=True)
class Erinnerung:
    open_item_id: int
    document_id: int
    document_number: str
    customer_name: str
    level: int
    days_overdue: int
    remaining_cents: int
    email: str | None = None


def faellige_erinnerungen(session: Session, today: date | None = None) -> list[Erinnerung]:
    today = today or date.today()
    first_days, second_days = get_reminder_days(session)
    reminders = []
    for item in session.scalars(
        select(OpenItem).where(OpenItem.status.in_(("offen", "teilbezahlt"))).order_by(OpenItem.due_date, OpenItem.document_number)
    ):
        if not item.due_date:
            continue  # ohne Faelligkeit (Lastschrift, bar) keine Erinnerung
        try:
            due = date.fromisoformat(item.due_date[:10])
        except ValueError:
            continue
        overdue = (today - due).days
        sent = _sent_reminders(session, item.document_id)
        level = len(sent) + 1
        if level > MAX_STUFE:
            continue
        if level == 1 and overdue < first_days:
            continue
        if level > 1 and (today - sent[-1]).days < second_days:
            continue
        rest = remaining_cents(session, item)
        if rest <= 0:
            continue
        document = session.get(Document, item.document_id)
        customer = document.customer if document is not None else None
        email = rechnungsmail_empfaenger(customer.invoice_email, customer.contact_email) if customer else None
        reminders.append(
            Erinnerung(item.id, item.document_id, item.document_number, item.customer_name, level, overdue, rest, email)
        )
    return reminders


def erinnerungen_drucken(session: Session, reminders: list[Erinnerung], output_dir: Path, today: date | None = None) -> Path:
    """Ein PDF mit einem Brief je Erinnerung; im Verlauf der Rechnung vermerkt."""
    today = today or date.today()
    path = output_dir / f"Zahlungserinnerungen_{today.isoformat()}.pdf"
    ensure_parent_folder(path)
    letterhead = _load_letterhead()
    styles = _styles()
    text = get_reminder_text(session)
    story = []
    for index, reminder in enumerate(reminders):
        if index:
            story.append(PageBreak())
        story += _letter(session, reminder, text, today, styles)
    document = SimpleDocTemplate(
        str(path), pagesize=A4, leftMargin=CONTENT_LEFT_MARGIN, rightMargin=CONTENT_RIGHT_MARGIN,
        topMargin=45 * mm, bottomMargin=15 * mm, title="Zahlungserinnerungen", author=letterhead["sender"],
    )
    document.build(story, onFirstPage=partial(_draw_page_background), onLaterPages=partial(_draw_page_background))
    stamp = datetime.now().strftime("%H:%M:%S")
    for reminder in reminders:
        session.add(
            DocumentEvent(
                document_id=reminder.document_id,
                event=ERINNERUNG_EVENT,
                detail=f"{reminder.level}. Erinnerung",
                created_at=f"{today.isoformat()}T{stamp}",
            )
        )
    session.commit()
    return path


def erinnerungen_als_mail_entwuerfe(
    session: Session,
    reminders: list[Erinnerung],
    ziel_ordner: Path = MAIL_ORDNER,
    datev_upload_dir: Path | None = None,
    today: date | None = None,
) -> SammelMailErgebnis:
    """Erstellt fuer jede Erinnerung mit E-Mail-Adresse einen .eml-Entwurf inkl. Original-Rechnungs-PDF."""
    today = today or date.today()
    stamp = datetime.now().strftime("%H:%M:%S")
    text_body = get_reminder_text(session)
    profil = get_company_profile(session)
    absender = (profil.legal_name if profil is not None else "") or "Getränke Winklmeier"
    ergebnis = SammelMailErgebnis()

    for reminder in reminders:
        document = session.get(Document, reminder.document_id)
        customer = document.customer if document is not None else None
        empfaenger = reminder.email or (
            rechnungsmail_empfaenger(customer.invoice_email, customer.contact_email) if customer else None
        )
        if not empfaenger or document is None:
            ergebnis.ohne_mail.append(f"{reminder.document_number} ({reminder.customer_name})")
            continue
        try:
            pdf_path = beleg_ausgeben(session, document.id, "pdf", datev_upload_dir=datev_upload_dir)
            item = session.get(OpenItem, reminder.open_item_id)
            due_str = _german_date(item.due_date if item else None)
            doc_date = _german_date(document.document_date or document.delivery_date)
            rest_str = _euro_amount(reminder.remaining_cents)
            heading = "Zahlungserinnerung" if reminder.level == 1 else f"{reminder.level}. Zahlungserinnerung"

            lines = [
                "Guten Tag,",
                "",
                text_body,
                "",
                f"Rechnung Nr.: {reminder.document_number}",
                f"Rechnungsdatum: {doc_date}",
                f"Fällig am: {due_str} ({reminder.days_overdue} Tage überfällig)",
                f"Offener Betrag: {rest_str}",
            ]
            if profil is not None and (profil.iban or "").strip():
                bank_line = f"Bankverbindung: IBAN {profil.iban.strip()}"
                if (profil.bic or "").strip():
                    bank_line += f", BIC {profil.bic.strip()}"
                lines += ["", bank_line]
            lines += ["", "Im Anhang finden Sie eine Kopie der Rechnung.", "", "Mit freundlichen Grüßen", absender]

            message = EmailMessage()
            message["To"] = empfaenger
            if profil is not None and (profil.email or "").strip():
                message["From"] = profil.email.strip()
            message["Subject"] = f"{heading}: Rechnung {reminder.document_number} – {absender}"
            message["X-Unsent"] = "1"
            message.set_content("\n".join(lines))
            message.add_attachment(
                Path(pdf_path).read_bytes(),
                maintype="application",
                subtype="pdf",
                filename=Path(pdf_path).name,
            )

            safe_number = "".join(c if c.isalnum() or c in "-_" else "_" for c in reminder.document_number)
            target = ziel_ordner / f"Erinnerung_{reminder.level}_{safe_number}.eml"
            ensure_parent_folder(target)
            target.write_bytes(bytes(message))
            session.add(
                DocumentEvent(
                    document_id=reminder.document_id,
                    event=ERINNERUNG_EVENT,
                    detail=f"{reminder.level}. Erinnerung (E-Mail an {empfaenger})",
                    created_at=f"{today.isoformat()}T{stamp}",
                )
            )
            session.commit()
            ergebnis.erstellt.append(target)
        except Exception as error:  # noqa: BLE001
            session.rollback()
            ergebnis.fehler.append(f"{reminder.document_number}: {error}")
    return ergebnis


def _euro_amount(cents: int) -> str:
    return f"{cents / 100:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _german_date(iso: str | None) -> str:
    try:
        return date.fromisoformat((iso or "")[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return iso or "–"


def _sent_reminders(session: Session, document_id: int) -> list[date]:
    sent = []
    for (created_at,) in session.execute(
        select(DocumentEvent.created_at)
        .where(DocumentEvent.document_id == document_id)
        .where(DocumentEvent.event == ERINNERUNG_EVENT)
        .order_by(DocumentEvent.created_at)
    ):
        try:
            sent.append(date.fromisoformat(created_at[:10]))
        except ValueError:
            continue
    return sent


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()["Normal"]
    normal = ParagraphStyle("ErinnerungNormal", parent=base, fontSize=10, leading=14)
    return {
        "normal": normal,
        "muted": ParagraphStyle("ErinnerungMuted", parent=normal, textColor=colors.HexColor("#66736b"), fontSize=9),
        "title": ParagraphStyle("ErinnerungTitel", parent=normal, fontName="Helvetica-Bold", fontSize=20, leading=24,
                                textColor=BRAND_GREEN),
    }


def _letter(session: Session, reminder: Erinnerung, text: str, today: date, styles) -> list:
    document = session.get(Document, reminder.document_id)
    item = session.get(OpenItem, reminder.open_item_id)
    name = document.customer_name or document.customer.name
    address = (document.customer_address if document.customer_name else document.customer.address) or ""
    recipient = "<br/>".join([name, *address.replace(", ", "\n").splitlines()])
    title = "Zahlungserinnerung" if reminder.level == 1 else f"{reminder.level}. Zahlungserinnerung"
    story = [
        Paragraph(recipient, styles["normal"]),
        Spacer(1, 10 * mm),
        Paragraph(f"Datum: {today.strftime('%d.%m.%Y')}", styles["muted"]),
        Spacer(1, 4 * mm),
        Paragraph(title, styles["title"]),
        Spacer(1, 6 * mm),
        Paragraph("Sehr geehrte Damen und Herren,", styles["normal"]),
        Spacer(1, 3 * mm),
        Paragraph(text, styles["normal"]),
        Spacer(1, 6 * mm),
    ]
    rows = [
        ["Rechnung", "Rechnungsdatum", "fällig seit", "Betrag", "bezahlt", "offen"],
        [
            document.document_number,
            _german(document.document_date or document.delivery_date),
            _german(item.due_date),
            _euro(item.amount_cents),
            _euro(paid_cents(session, item.id)),
            _euro(reminder.remaining_cents),
        ],
    ]
    table = Table(rows, colWidths=[30 * mm, 26 * mm, 22 * mm, 22 * mm, 20 * mm, 22 * mm], hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (-1, 1), (-1, 1), "Helvetica-Bold"),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8f3ee")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c8c8c8")),
                ("ALIGN", (3, 0), (-1, -1), "RIGHT"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story += [table, Spacer(1, 6 * mm)]
    konto = girocode_konto(session, "Rechnung", document.payment_method or document.customer.payment_method)
    payload = epc_text(konto, reminder.remaining_cents, f"Rechnung {document.document_number}") if konto else None
    if payload:
        story += [_girocode_block(payload, styles["muted"]), Spacer(1, 4 * mm)]
    story += [
        Paragraph("Mit freundlichen Grüßen", styles["normal"]),
        Spacer(1, 2 * mm),
        Paragraph(_load_letterhead()["sender"], styles["normal"]),
    ]
    return story


def _german(iso_date: str | None) -> str:
    try:
        return date.fromisoformat((iso_date or "")[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return iso_date or ""


def _euro(cents: int) -> str:
    whole, rest = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{whole:,}".replace(",", ".") + f",{rest:02d} €"
