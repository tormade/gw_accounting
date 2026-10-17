"""Kontoauszug einlesen und Zahlungseingaenge offenen Rechnungen zuordnen.

Vorschlag Automationen 2026-10-17, 3.3. Das Online-Banking (Volksbank/Raiffeisen,
Sparkasse) speichert die Umsaetze als CSV. Gesucht wird die Rechnungsnummer im
Verwendungszweck, verglichen der Betrag mit dem offenen Rest. Wie bei Odoo bleibt
es ein Vorschlag: Gebucht wird erst nach "Ausgewählte übernehmen".
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document, OpenItem, Payment
from ..kern.regeln.suche import passt
from .report_service import record_payment, remaining_cents

# Ab dieser Quote gilt ein zu kleiner Betrag als Skonto (Odoo: "payment tolerance").
SKONTO_MINDESTQUOTE = 0.97

_DATE_HEADERS = ("buchungstag", "buchungsdatum", "datum")
_AMOUNT_HEADERS = ("betrag", "umsatz", "betrag (eur)")
_PURPOSE_HEADERS = ("verwendungszweck", "vorgang/verwendungszweck", "buchungstext")
_NAME_HEADERS = (
    "name zahlungsbeteiligter",
    "beguenstigter/zahlungspflichtiger",
    "begünstigter/zahlungspflichtiger",
    "empfänger/zahlungspflichtiger",
    "empfaenger/zahlungspflichtiger",
    "auftraggeber/empfänger",
    "auftraggeber/empfaenger",
    "name",
)


@dataclass(frozen=True, slots=True)
class Umsatz:
    booking_date: str
    name: str
    purpose: str
    amount_cents: int


@dataclass(slots=True)
class Zuordnung:
    umsatz: Umsatz
    status: str  # passt, skonto, teilzahlung, zu_viel, vermutlich, schon_erfasst, schon_bezahlt, kein_treffer
    open_item_id: int | None = None
    document_number: str | None = None
    customer_name: str | None = None
    remaining_cents: int = 0
    selected: bool = False

    @property
    def write_off_reason(self) -> str | None:
        return "Skonto" if self.status == "skonto" else None


STATUS_TEXT = {
    "passt": "passt",
    "skonto": "Skonto – Rest wird ausgebucht",
    "teilzahlung": "Teilzahlung – Rest bleibt offen",
    "zu_viel": "mehr als offen – bitte prüfen",
    "vermutlich": "vermutlich (Betrag und Name) – bitte prüfen",
    "schon_erfasst": "schon erfasst",
    "schon_bezahlt": "Rechnung schon bezahlt",
    "kein_treffer": "keine Rechnung gefunden",
}


def read_bank_csv(path: Path) -> list[Umsatz]:
    """Zahlungseingaenge (positive Betraege) aus einer Bank-CSV."""
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    delimiter = ";" if text.count(";") >= text.count(",") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    header_index, header = _find_header(rows)
    if header is None:
        raise ValueError("In der Datei wurde keine Kopfzeile mit Buchungstag, Verwendungszweck und Betrag gefunden.")
    date_column = _column(header, _DATE_HEADERS)
    amount_column = _column(header, _AMOUNT_HEADERS)
    purpose_column = _column(header, _PURPOSE_HEADERS)
    name_column = _column(header, _NAME_HEADERS)
    # Altes Volksbank-Format: Betrag ohne Vorzeichen, daneben "S"/"H".
    sign_column = amount_column + 1 if amount_column + 1 < len(header) and not header[amount_column + 1].strip() else None
    umsaetze = []
    for row in rows[header_index + 1:]:
        if len(row) <= max(date_column, amount_column, purpose_column):
            continue
        amount = _parse_amount(row[amount_column])
        if amount is None:
            continue
        if sign_column is not None and sign_column < len(row) and row[sign_column].strip().upper() == "S":
            amount = -abs(amount)
        booking_date = _parse_date(row[date_column])
        if amount <= 0 or booking_date is None:
            continue
        name = row[name_column].strip() if name_column is not None and name_column < len(row) else ""
        umsaetze.append(Umsatz(booking_date, name, " ".join(row[purpose_column].split()), amount))
    return umsaetze


def zuordnen(session: Session, umsaetze: list[Umsatz]) -> list[Zuordnung]:
    cancelled_documents = {
        reference
        for (reference,) in session.execute(select(Document.reference_document_id).where(Document.document_type == "Gutschrift"))
        if reference is not None
    }
    items = [
        item
        for item in session.scalars(select(OpenItem).where(OpenItem.status != "storniert"))
        if item.document_id not in cancelled_documents
    ]
    keys = sorted(((_compact(item.document_number), item) for item in items), key=lambda entry: -len(entry[0]))
    result = []
    for umsatz in umsaetze:
        purpose_key = _compact(umsatz.purpose)
        item = next((candidate for key, candidate in keys if key and key in purpose_key), None)
        if item is not None:
            result.append(_by_number(session, umsatz, item))
            continue
        open_items = [candidate for candidate in items if candidate.status in ("offen", "teilbezahlt")]
        same_amount = [candidate for candidate in open_items if remaining_cents(session, candidate) == umsatz.amount_cents]
        named = [candidate for candidate in same_amount if passt(candidate.customer_name, umsatz.name) or passt(umsatz.name, candidate.customer_name)]
        if len(named) == 1:
            candidate = named[0]
            result.append(Zuordnung(umsatz, "vermutlich", candidate.id, candidate.document_number, candidate.customer_name,
                                    remaining_cents(session, candidate)))
        else:
            result.append(Zuordnung(umsatz, "kein_treffer"))
    return result


def uebernehmen(session: Session, zuordnungen: list[Zuordnung]) -> int:
    """Zahlungen fuer die ausgewaehlten Zuordnungen eintragen (eine bewusste Aktion)."""
    count = 0
    for match in zuordnungen:
        if match.open_item_id is None or match.status in ("schon_erfasst", "schon_bezahlt", "kein_treffer"):
            continue
        note = f"Kontoauszug: {match.umsatz.name} – {match.umsatz.purpose}"[:200]
        record_payment(
            session,
            match.open_item_id,
            match.umsatz.amount_cents,
            payment_date=match.umsatz.booking_date,
            note=note,
            method="Überweisung",
            write_off_reason=match.write_off_reason,
            allow_overpayment=match.status == "zu_viel",
        )
        count += 1
    return count


def _by_number(session: Session, umsatz: Umsatz, item: OpenItem) -> Zuordnung:
    already = session.scalar(
        select(Payment.id)
        .where(Payment.open_item_id == item.id)
        .where(Payment.amount_cents == umsatz.amount_cents)
        .where(Payment.payment_date == umsatz.booking_date)
        .limit(1)
    )
    rest = remaining_cents(session, item)
    base = dict(open_item_id=item.id, document_number=item.document_number, customer_name=item.customer_name, remaining_cents=rest)
    if already is not None:
        return Zuordnung(umsatz, "schon_erfasst", **base)
    if item.status == "bezahlt" or rest == 0:
        return Zuordnung(umsatz, "schon_bezahlt", **base)
    if umsatz.amount_cents == rest:
        return Zuordnung(umsatz, "passt", selected=True, **base)
    if umsatz.amount_cents > rest:
        return Zuordnung(umsatz, "zu_viel", **base)
    if umsatz.amount_cents >= rest * SKONTO_MINDESTQUOTE:
        return Zuordnung(umsatz, "skonto", selected=True, **base)
    return Zuordnung(umsatz, "teilzahlung", selected=True, **base)


def _find_header(rows: list[list[str]]) -> tuple[int, list[str] | None]:
    for index, row in enumerate(rows[:30]):
        lowered = [cell.strip().strip('"').casefold() for cell in row]
        if any(cell in _DATE_HEADERS for cell in lowered) and any(cell in _AMOUNT_HEADERS for cell in lowered) and any(
            cell in _PURPOSE_HEADERS for cell in lowered
        ):
            return index, lowered
    return -1, None


def _column(header: list[str], names: tuple[str, ...]) -> int | None:
    for name in names:  # Reihenfolge = Vorrang (z. B. Verwendungszweck vor Buchungstext)
        if name in header:
            return header.index(name)
    return None


def _parse_amount(value: str) -> int | None:
    text = value.strip().replace("€", "").replace("EUR", "").replace(" ", "")
    if not text:
        return None
    negative = text.startswith("-") or text.endswith("-")
    text = text.strip("+-")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        cents = round(float(text) * 100)
    except ValueError:
        return None
    return -cents if negative else cents


def _parse_date(value: str) -> str | None:
    text = value.strip()
    for pattern in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    return None


def _compact(value: str | None) -> str:
    return re.sub(r"[^0-9A-Z]", "", (value or "").upper())
