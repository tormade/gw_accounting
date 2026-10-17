"""Was heute zu klaeren ist - die Pruefautomatik fuer die Uebersicht.

Die Pruefungen aus der Roadmap vom Juli (automation_service) erwarteten zu jedem
Beleg sofort Excel und PDF; seit der Belegausgabe (Belege ohne Dateien) wuerden
sie jeden Beleg bemaengeln. Diese Liste nimmt nur, was wirklich etwas zu tun
bedeutet, und sagt jeweils, wohin ein Klick fuehrt
(Vorschlag Automationen 2026-10-17, Punkt 2.1).
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..kern.regeln import status as status_regeln
from ..models import Customer, CustomerAssortmentItem, Document, OnboardingIssue, OpenItem, Order
from .belegausgabe_service import file_state
from .report_service import remaining_cents
from .settings_service import get_auto_outputs

# Ein Lieferschein ist normal ein paar Tage unterwegs; danach fragen wir nach.
RUECKLAUF_NACH_TAGEN = 7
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
    return sorted(points, key=lambda point: SEVERITY_ORDER.get(point.severity, 9))


def _open_checklist(session: Session) -> list[Klaerpunkt]:
    count = len(list(session.scalars(select(OnboardingIssue.id).where(OnboardingIssue.status != "erledigt"))))
    if not count:
        return []
    return [Klaerpunkt("pruefpunkte", f"{count} offene Prüfpunkte", "Import-Konflikte und Preisabweichungen klären.", "checklist")]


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
                "Rücklauf fehlt",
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
                        "„PDF / Drucken“ erzeugt sie (auch die DATEV-Kopie).",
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
            f"{len(overdue)} Rechnungen überfällig",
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
