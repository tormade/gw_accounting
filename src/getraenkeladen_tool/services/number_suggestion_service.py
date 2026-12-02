"""Nummernvorschlaege fuer Bestellungen und Belege.

Leitplanke: Nummern werden nur vorgeschlagen und bleiben frei ueberschreibbar.

Belege (Rechnung, Lieferschein, Gutschrift) folgen dem Nummernformat des
Geschaeftsjahres (``kern/regeln/belegnummer.py``), Standard ``RE-2027-000001``.
Jede Belegart zaehlt fuer sich, im neuen Jahr beginnt der Zaehler wieder bei 1.
Altnummern in anderen Formaten bleiben gueltig, zaehlen aber nicht mit.

Bestellnummern: wie Odoo (``sequence.mixin``) erkennt der Vorschlag ein Datum in der letzten
Nummer: Tag (JJJJMMTT), Monat (JJJJ-MM) oder Jahr (JJJJ). Beginnt ein neuer
Zeitraum, wird das Datum auf das Belegdatum gesetzt und der Zaehler beginnt bei 1.
Bereits vergebene Nummern werden uebersprungen.
"""

from datetime import date
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..kern.regeln.belegnummer import (
    FormatStand,
    Nummernformat,
    format_fuer_jahr,
    frueheste_gueltigkeit,
    staende_mit,
)
from ..models import Document, Order
from .settings_service import get_number_format_staende, set_number_format_staende

_DAILY = re.compile(r"^(?P<prefix>.*?)(?P<year>(19|20|21)\d{2})(?P<month>0[1-9]|1[0-2])(?P<day>0[1-9]|[12]\d|3[01])(?P<sep>\D+)(?P<seq>\d+)(?P<suffix>\D*)$")
_MONTHLY = re.compile(r"^(?P<prefix>.*?)(?P<year>(19|20|21)\d{2})(?P<sep1>\D?)(?P<month>0[1-9]|1[0-2])(?P<sep>\D+)(?P<seq>\d+)(?P<suffix>\D*)$")
_YEARLY = re.compile(r"^(?P<prefix>.*?)(?P<year>(19|20|21)\d{2})(?P<sep>\D+)(?P<seq>\d+)(?P<suffix>\D*)$")
_TRAILING = re.compile(r"(\d+)(\D*)$")


def suggest_order_number(session: Session, prefix: str = "AUF-", fallback_date: str | None = None) -> str:
    latest = session.scalar(
        select(Order.order_number)
        .where(Order.number_released == False)  # noqa: E712
        .order_by(Order.id.desc())
        .limit(1)
    )
    taken = lambda number: _order_number_exists(session, number)  # noqa: E731
    return _free_number(_next_number(latest, prefix, fallback_date), taken)


def suggest_document_number(
    session: Session,
    document_type: str,
    prefix: str | None = None,
    fallback_date: str | None = None,
) -> str:
    """Naechste Nummer im Format des Geschaeftsjahres, z. B. ``RE-2027-000042``."""
    year = (_parse_date(fallback_date) or date.today()).year
    fmt = format_fuer_jahr(get_number_format_staende(session), year)
    series = fmt.serie(document_type, year, prefix)
    numbers = session.scalars(
        select(Document.document_number)
        .where(Document.document_type == document_type)
        .where(Document.number_released == False)  # noqa: E712
        .where(Document.document_number.like(f"{series}%"))
    )
    counters = [counter for number in numbers if (counter := fmt.zaehler_aus(document_type, year, number, prefix))]
    candidate = fmt.nummer(document_type, year, max(counters, default=0) + 1, prefix)
    taken = lambda number: _document_number_exists(session, document_type, number)  # noqa: E731
    return _free_number(candidate, taken)


def current_number_format(session: Session, today: date | None = None) -> Nummernformat:
    return format_fuer_jahr(get_number_format_staende(session), (today or date.today()).year)


def pending_number_format(session: Session, today: date | None = None) -> FormatStand | None:
    """Ein beschlossenes, aber erst kuenftig geltendes Format (z. B. ab 2028)."""
    year = (today or date.today()).year
    return next((stand for stand in get_number_format_staende(session) if stand.ab_jahr > year), None)


def gueltig_ab_bei_aenderung(session: Session, today: date | None = None) -> int:
    """Ab welchem Jahr ein jetzt geaendertes Format gelten wuerde."""
    return frueheste_gueltigkeit((today or date.today()).year, _last_document_year(session))


def aendere_belegnummer_format(session: Session, fmt: Nummernformat, today: date | None = None) -> int:
    """Format speichern; gilt sofort oder - wenn es schon Belege gibt - ab dem naechsten Jahr."""
    today = today or date.today()
    fmt = fmt.bereinigt()
    errors = fmt.fehler()
    if errors:
        raise ValueError(" ".join(errors))
    ab_jahr = gueltig_ab_bei_aenderung(session, today)
    staende = staende_mit(get_number_format_staende(session), FormatStand(ab_jahr, fmt))
    set_number_format_staende(session, staende, today.isoformat())
    return ab_jahr


def _last_document_year(session: Session) -> int | None:
    value = session.scalar(
        select(func.max(func.substr(func.coalesce(Document.document_date, Document.delivery_date), 1, 4)))
        .where(Document.number_released == False)  # noqa: E712
    )
    return int(value) if value and str(value).isdigit() else None


def _next_number(latest: str | None, prefix: str, fallback_date: str | None) -> str:
    target = _parse_date(fallback_date) or date.today()
    if latest:
        latest = latest.strip()
        dated = _next_dated_number(latest, target)
        if dated is not None:
            return dated
        match = _TRAILING.search(latest)
        if match:
            number = match.group(1)
            return f"{latest[: match.start(1)]}{int(number) + 1:0{len(number)}d}{match.group(2)}"
    return f"{prefix}{target.strftime('%Y%m%d')}-1"


def _next_dated_number(latest: str, target: date) -> str | None:
    match = _DAILY.match(latest)
    if match and _valid_day(match):
        same = (int(match["year"]), int(match["month"]), int(match["day"])) == (target.year, target.month, target.day)
        period = target.strftime("%Y%m%d")
        return _with_counter(match, period, same)
    match = _MONTHLY.match(latest)
    if match:
        same = (int(match["year"]), int(match["month"])) == (target.year, target.month)
        period = f"{target.year:04d}{match['sep1']}{target.month:02d}"
        return _with_counter(match, period, same)
    match = _YEARLY.match(latest)
    if match:
        same = int(match["year"]) == target.year
        return _with_counter(match, f"{target.year:04d}", same)
    return None


def _with_counter(match: re.Match, period: str, same_period: bool) -> str:
    width = len(match["seq"])
    counter = int(match["seq"]) + 1 if same_period else 1
    return f"{match['prefix']}{period}{match['sep']}{counter:0{width}d}{match['suffix']}"


def _free_number(candidate: str, taken) -> str:
    """Vergebene Nummern ueberspringen, statt einen doppelten Vorschlag zu machen."""
    for _ in range(1000):
        if not taken(candidate):
            return candidate
        match = _TRAILING.search(candidate)
        if not match:
            return candidate
        number = match.group(1)
        candidate = f"{candidate[: match.start(1)]}{int(number) + 1:0{len(number)}d}{match.group(2)}"
    return candidate


def _valid_day(match: re.Match) -> bool:
    try:
        date(int(match["year"]), int(match["month"]), int(match["day"]))
    except ValueError:
        return False
    return True


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _document_number_exists(session: Session, document_type: str, number: str) -> bool:
    return (
        session.scalar(
            select(Document.id)
            .where(Document.document_type == document_type)
            .where(Document.document_number == number)
            .where(Document.number_released == False)  # noqa: E712
            .limit(1)
        )
        is not None
    )


def _order_number_exists(session: Session, number: str) -> bool:
    return (
        session.scalar(
            select(Order.id)
            .where(Order.order_number == number)
            .where(Order.number_released == False)  # noqa: E712
            .where(Order.status != "archiviert")
            .limit(1)
        )
        is not None
    )
