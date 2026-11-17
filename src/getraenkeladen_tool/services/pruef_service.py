"""Was heute zu klaeren ist - die Pruefautomatik fuer die Uebersicht.

Die Pruefungen aus der Roadmap vom Juli (automation_service) erwarteten zu jedem
Beleg sofort Excel und PDF; seit der Belegausgabe (Belege ohne Dateien) wuerden
sie jeden Beleg bemaengeln. Diese Liste nimmt nur, was wirklich etwas zu tun
bedeutet, und sagt jeweils, wohin ein Klick fuehrt
(Vorschlag Automationen 2026-10-17, Punkt 2.1).
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..kern.regeln import status as status_regeln
from ..models import Customer, CustomerAssortmentItem, Document, OnboardingIssue, OpenItem, Order
from .belegausgabe_service import file_state
from .report_service import remaining_cents
from .settings_service import LAST_BACKUP_SETTING_KEY, get_auto_outputs, get_lock_date, get_setting

# Ein Lieferschein ist normal ein paar Tage unterwegs; danach fragen wir nach.
RUECKLAUF_NACH_TAGEN = 7
# Sicherung von Hand (USB/NAS): Erinnerung, wenn die letzte laenger her ist.
SICHERUNG_NACH_TAGEN = 7
MONATSNAMEN = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
               "November", "Dezember")
SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


@dataclass(frozen=True, slots=True)
class Klaerpunkt:
    kind: str
    title: str
    detail: str
    # Wohin ein Klick fuehrt: "customer", "document", "order", "checklist", "invoices"
    target: str
    target_id: int | None = None
    severity: str = "warning"


def heute_zu_klaeren(session: Session, today: date | None = None) -> list[Klaerpunkt]:
    today = today or date.today()
    points: list[Klaerpunkt] = []
    points += _open_checklist(session)
    points += _old_returns(session, today)
    points += _invoices_without_pdf(session)
    points += _duplicate_invoices(session)
    points += _overdue_invoices(session, today)
    points += _unassigned_articles(session)
    points += _price_deviations(session)
    points += _abo_orders(session, today)
    points += _reminders_due(session, today)
    points += _month_end(session, today)
    points += _backup_reminder(session, today)
    points = _zusammenfassen(points)
    return sorted(points, key=lambda point: SEVERITY_ORDER.get(point.severity, 9))


# Viele gleiche Punkte als eine Zeile, die zur gefilterten Liste fuehrt.
_SAMMELZIEL = {
    "rechnung_ohne_pdf": ("Rechnungen ohne PDF", "archive_no_pdf"),
    "ruecklauf_alt": ("Rückläufe fehlen", "returns"),
}
SAMMEL_AB = 4


def _zusammenfassen(points: list[Klaerpunkt]) -> list[Klaerpunkt]:
    result = []
    for kind, (title, target) in _SAMMELZIEL.items():
        group = [point for point in points if point.kind == kind]
        if len(group) >= SAMMEL_AB:
            numbers = ", ".join(point.detail.split(" · ")[0] for point in group[:3])
            result.append(Klaerpunkt(kind, f"{len(group)} {title}", f"{numbers} …", target, None, group[0].severity))
        else:
            result.extend(group)
    result.extend(point for point in points if point.kind not in _SAMMELZIEL)
    return result


def offener_monatsabschluss(session: Session, today: date) -> str | None:
    """Vormonat ("2026-09"), wenn darin Rechnungen stehen und er noch nicht festgeschrieben ist."""
    first_of_month = today.replace(day=1)
    previous_last = first_of_month - timedelta(days=1)
    month = previous_last.strftime("%Y-%m")
    lock_date = get_lock_date(session)
    if lock_date and lock_date >= previous_last.isoformat():
        return None
    has_documents = any(
        (document.document_date or document.delivery_date or "").startswith(month)
        for document in session.scalars(
            select(Document).where(Document.document_type.in_(("Rechnung", "Gutschrift"))).where(Document.number_released == False)  # noqa: E712
        )
    )
    return month if has_documents else None


def monatsabschluss_pruefungen(session: Session, month: str) -> list[str]:
    """Was vor dem Abschluss eines Monats noch offen ist (als Saetze)."""
    checks = []
    for document in session.scalars(
        select(Document).where(Document.document_type.in_(("Rechnung", "Gutschrift"))).where(Document.number_released == False)  # noqa: E712
        .order_by(Document.document_number)
    ):
        if not (document.document_date or document.delivery_date or "").startswith(month):
            continue
        if "pdf" in get_auto_outputs(session, document.document_type) and not file_state(document)["pdf"]:
            checks.append(f"{document.document_number}: PDF fehlt – auf der Belegkarte „PDF“ oder „Drucken“ (erzeugt auch die DATEV-Kopie).")
        elif document.document_type == "Rechnung" and file_state(document)["pdf"] and not document.datev_export_path:
            checks.append(f"{document.document_number}: DATEV-Kopie fehlt.")
    for note in session.scalars(
        select(Document)
        .join(Order, Order.id == Document.order_id)
        .where(Document.document_type == "Lieferschein")
        .where(Document.number_released == False)  # noqa: E712
        .where(Order.status == status_regeln.LIEFERSCHEIN_RAUS)
        .order_by(Document.document_number)
    ):
        if (note.delivery_date or "").startswith(month):
            checks.append(f"{note.document_number} ({note.customer_name or note.customer.name}): Rücklauf noch nicht abgerechnet.")
    return checks


def _abo_orders(session: Session, today: date) -> list[Klaerpunkt]:
    """Abo-Kunden mit faelliger Lieferung: Bestellungen mit den letzten Mengen vorschlagen."""
    from .abo_service import faellige_abo_vorschlaege

    count = len(faellige_abo_vorschlaege(session, today))
    if not count:
        return []
    title = "1 Abo-Bestellung vorbereiten" if count == 1 else f"{count} Abo-Bestellungen vorbereiten"
    return [Klaerpunkt("abo", title, "Abo-Kunden mit fälliger Lieferung – Bestellung mit den letzten Mengen anlegen.", "abo", None, "info")]


def _reminders_due(session: Session, today: date) -> list[Klaerpunkt]:
    from .erinnerung_service import faellige_erinnerungen

    due = faellige_erinnerungen(session, today)
    if not due:
        return []
    return [Klaerpunkt("erinnerungen", "1 Zahlungserinnerung fällig" if len(due) == 1 else f"{len(due)} Zahlungserinnerungen fällig",
                       "Unter „Rechnungen“ → „Zahlungserinnerungen …“ drucken.", "reminders")]


def _month_end(session: Session, today: date) -> list[Klaerpunkt]:
    month = offener_monatsabschluss(session, today)
    if month is None:
        return []
    name = MONATSNAMEN[int(month[5:7]) - 1]
    return [Klaerpunkt("monatsabschluss", f"{name} abschließen", "Prüfen, Rechnungsausgangsbuch erzeugen, festschreiben.",
                       "month_end", None, "info")]


def _backup_reminder(session: Session, today: date) -> list[Klaerpunkt]:
    value = get_setting(session, LAST_BACKUP_SETTING_KEY) or ""
    try:
        last = datetime.strptime(value.split("|")[0].strip(), "%d.%m.%Y %H:%M").date()
    except ValueError:
        last = None
    if last is not None and (today - last).days < SICHERUNG_NACH_TAGEN:
        return []
    detail = "Noch nie auf USB-Stick oder anderes Laufwerk gesichert." if last is None else (
        f"Letzte Sicherung von Hand vor {(today - last).days} Tagen."
    )
    return [Klaerpunkt("sicherung", "Sicherung fällig", detail + " Verwaltung → Sicherung → „Jetzt sichern“.", "backup", None, "info")]


def _open_checklist(session: Session) -> list[Klaerpunkt]:
    count = len(list(session.scalars(select(OnboardingIssue.id).where(OnboardingIssue.status != "erledigt"))))
    if not count:
        return []
    title = "1 offener Prüfpunkt" if count == 1 else f"{count} offene Prüfpunkte"
    return [Klaerpunkt("pruefpunkte", title, "Import-Konflikte und Preisabweichungen klären.", "checklist")]


def _old_returns(session: Session, today: date) -> list[Klaerpunkt]:
    limit = (today - timedelta(days=RUECKLAUF_NACH_TAGEN)).isoformat()
    notes = session.scalars(
        select(Document)
        .join(Order, Order.id == Document.order_id)
        .where(Document.document_type == "Lieferschein")
        .where(Document.number_released == False)  # noqa: E712
        .where(Order.status == status_regeln.LIEFERSCHEIN_RAUS)
        .where(Document.delivery_date <= limit)
        .order_by(Document.delivery_date)
    )
    points = []
    for note in notes:
        name = note.customer_name or note.customer.name
        points.append(
            Klaerpunkt(
                "ruecklauf_alt",
                "Lieferschein ohne Rechnung",
                f"{note.document_number} · {name} · geliefert {_german(note.delivery_date)}",
                "document",
                note.id,
            )
        )
    return points


def _invoices_without_pdf(session: Session) -> list[Klaerpunkt]:
    points = []
    for document_type in ("Rechnung", "Gutschrift"):
        if "pdf" not in get_auto_outputs(session, document_type):
            continue  # PDF bewusst nur per Knopf - dann ist "keine PDF" kein Fehler
        for document in session.scalars(
            select(Document).where(Document.document_type == document_type).where(Document.number_released == False)  # noqa: E712
        ):
            if not file_state(document)["pdf"]:
                points.append(
                    Klaerpunkt(
                        "rechnung_ohne_pdf",
                        f"{document_type} ohne PDF",
                        f"{document.document_number} · {document.customer_name or document.customer.name} – "
                        "„PDF“ oder „Drucken“ erzeugt sie (auch die DATEV-Kopie).",
                        "document",
                        document.id,
                        "error",
                    )
                )
    return points


def _duplicate_invoices(session: Session) -> list[Klaerpunkt]:
    cancelled = {
        reference
        for (reference,) in session.execute(
            select(Document.reference_document_id).where(Document.document_type == "Gutschrift")
        )
        if reference is not None
    }
    by_order: dict[int, list[Document]] = defaultdict(list)
    for invoice in session.scalars(
        select(Document)
        .where(Document.document_type == "Rechnung")
        .where(Document.number_released == False)  # noqa: E712
        .where(Document.order_id.is_not(None))
    ):
        if invoice.id not in cancelled:
            by_order[invoice.order_id].append(invoice)
    points = []
    for order_id, invoices in by_order.items():
        if len(invoices) > 1:
            numbers = ", ".join(sorted(invoice.document_number for invoice in invoices))
            points.append(Klaerpunkt("doppelte_rechnung", "Mehrere Rechnungen zu einer Bestellung", numbers, "order", order_id, "error"))
    return points


def _overdue_invoices(session: Session, today: date) -> list[Klaerpunkt]:
    overdue = [
        item
        for item in session.scalars(select(OpenItem).where(OpenItem.status.in_(("offen", "teilbezahlt"))))
        if item.due_date and item.due_date < today.isoformat()
    ]
    if not overdue:
        return []
    total = sum(remaining_cents(session, item) for item in overdue)
    return [
        Klaerpunkt(
            "ueberfaellig",
            "1 Rechnung überfällig" if len(overdue) == 1 else f"{len(overdue)} Rechnungen überfällig",
            f"zusammen {_euro(total)} offen – Zahlung prüfen oder erinnern.",
            "invoices",
        )
    ]


def _unassigned_articles(session: Session) -> list[Klaerpunkt]:
    by_customer: dict[int, list[str]] = defaultdict(list)
    names: dict[int, str] = {}
    for item in session.scalars(
        select(CustomerAssortmentItem)
        .options(selectinload(CustomerAssortmentItem.customer))
        .where(CustomerAssortmentItem.is_active == True)  # noqa: E712
        .where(CustomerAssortmentItem.product_id.is_(None))
    ):
        by_customer[item.customer_id].append(item.source_product_name)
        names[item.customer_id] = item.customer.name
    return [
        Klaerpunkt("artikel_nicht_zugeordnet", "Artikel ohne Zuordnung", f"{names[customer_id]}: {', '.join(articles[:3])}",
                   "customer", customer_id, "info")
        for customer_id, articles in sorted(by_customer.items(), key=lambda entry: names[entry[0]].casefold())
    ]


def _price_deviations(session: Session) -> list[Klaerpunkt]:
    by_customer: dict[int, int] = defaultdict(int)
    for item in session.scalars(
        select(CustomerAssortmentItem)
        .options(selectinload(CustomerAssortmentItem.product))
        .where(CustomerAssortmentItem.is_active == True)  # noqa: E712
        .where(CustomerAssortmentItem.product_id.is_not(None))
        .where(CustomerAssortmentItem.price_decision == "offen")
    ):
        if item.product is not None and item.last_unit_price_cents and item.last_unit_price_cents != item.product.standard_price_cents:
            by_customer[item.customer_id] += 1
    points = []
    for customer_id, count in by_customer.items():
        customer = session.get(Customer, customer_id)
        points.append(
            Klaerpunkt("preis_abweichung", "Kundenpreis weicht ab", f"{customer.name}: {count} Artikel", "customer", customer_id, "info")
        )
    return points


def _german(iso_date: str | None) -> str:
    try:
        return date.fromisoformat((iso_date or "")[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return iso_date or ""


def _euro(cents: int) -> str:
    whole, rest = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{whole:,}".replace(",", ".") + f",{rest:02d} €"
