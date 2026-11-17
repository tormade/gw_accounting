"""Datenpflege und Start-Aufraeumen (Vorschlag Automationen 2026-10-17, 2.2 und 3.1).

Jede Funktion liefert erst einen Vorschlag (Vorschau); geaendert wird nur mit den
``apply_*``-Funktionen, also nach einem bewussten Klick.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..kern.regeln.wiedervorlage import naechster_werktag, verteile_termine
from ..models import Customer, Product
from .document_service import _latest_customer_excel
from .e_invoice_service import split_address
from .onboarding_service import analyze_customer_workbook

SELF_REPORTING_MARKER = "meldet sich"
# Erkennung aus der Kunden-Excel -> feste Auswahl im Kundenformular
_PAYMENT_FROM_WORKBOOK = {"SEPA": "SEPA-Lastschrift", "Überweisung": "Überweisung"}


@dataclass(frozen=True, slots=True)
class GapEntry:
    target: str  # "customer" oder "product"
    target_id: int
    name: str
    detail: str = ""


@dataclass(slots=True)
class DataGap:
    kind: str
    label: str
    hint: str
    entries: list[GapEntry] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class FollowUpPlanEntry:
    customer_id: int
    name: str
    old_date: str | None
    new_date: str


@dataclass(frozen=True, slots=True)
class PaymentSuggestion:
    customer_id: int
    name: str
    method: str
    source_file: str


def _active_customers(session: Session) -> list[Customer]:
    return list(session.scalars(select(Customer).where(Customer.is_active == True).order_by(Customer.name)))  # noqa: E712


def data_gaps(session: Session) -> list[DataGap]:
    """Was in den Stammdaten noch fehlt - mit jedem gespeicherten Kunden wird es weniger."""
    customers = _active_customers(session)
    payment = DataGap("zahlart", "Zahlart fehlt", "Ohne Zahlart steht auf der Rechnung kein Zahlungshinweis.")
    address = DataGap("anschrift", "PLZ/Ort nicht erkennbar", "Format „Straße Nr, PLZ Ort“ – wichtig für E-Rechnung und Ladeliste.")
    phone = DataGap("telefon", "Telefon fehlt", "Für die Anrufliste.")
    duplicates = DataGap("doppelt", "Name doppelt", "Zwei Kunden mit gleichem Namen – unterscheiden oder unter Verwaltung → Kunden „Zusammenführen …“.")
    names = Counter(" ".join(customer.name.casefold().split()) for customer in customers)
    for customer in customers:
        entry = GapEntry("customer", customer.id, customer.name, (customer.address or "").replace("\n", ", "))
        if not (customer.payment_method or "").strip():
            payment.entries.append(entry)
        _street, postcode, _city = split_address(customer.address or "")
        if not postcode:
            address.entries.append(entry)
        if not (customer.phone or "").strip():
            phone.entries.append(entry)
        if names[" ".join(customer.name.casefold().split())] > 1:
            duplicates.entries.append(entry)
    products = DataGap("artikel_ohne_pfand", "Artikel ohne Pfand", "Oft richtig (z. B. Einwegware) – nur zur Kontrolle.")
    for product in session.scalars(
        select(Product).where(Product.is_active == True).where(Product.default_deposit_cents == 0).order_by(Product.name)  # noqa: E712
    ):
        products.entries.append(GapEntry("product", product.id, product.name))
    return [payment, address, phone, duplicates, products]


def self_reporting_candidates(session: Session) -> list[Customer]:
    """Kunden mit "meldet sich" in den Bemerkungen, die noch nicht markiert sind."""
    return [
        customer
        for customer in _active_customers(session)
        if not customer.self_reporting
        and SELF_REPORTING_MARKER in f"{customer.delivery_notes or ''} {customer.internal_notes or ''}".casefold()
    ]


def apply_self_reporting(session: Session, customer_ids: list[int]) -> int:
    count = 0
    for customer_id in customer_ids:
        customer = session.get(Customer, customer_id)
        if customer is not None and not customer.self_reporting:
            customer.self_reporting = True
            count += 1
    session.commit()
    return count


def plan_overdue_follow_ups(session: Session, today: date, per_day: int) -> list[FollowUpPlanEntry]:
    """Ueberfaellige Wiedervorlagen ab dem naechsten Buerotag verteilen, Prioritaet 1 zuerst.

    Kunden, die sich selbst melden, bleiben aussen vor; heutige bleiben auf heute.
    """
    overdue = [
        customer
        for customer in _active_customers(session)
        if not customer.self_reporting and customer.next_contact_date and customer.next_contact_date < today.isoformat()
    ]
    overdue.sort(key=lambda customer: (customer.priority or 99, customer.next_contact_date, customer.name.casefold()))
    dates = verteile_termine(len(overdue), naechster_werktag(today), per_day)
    return [
        FollowUpPlanEntry(customer.id, customer.name, customer.next_contact_date, new_date.isoformat())
        for customer, new_date in zip(overdue, dates, strict=True)
    ]


def apply_follow_up_plan(session: Session, plan: list[FollowUpPlanEntry]) -> int:
    for entry in plan:
        customer = session.get(Customer, entry.customer_id)
        if customer is not None:
            customer.next_contact_date = entry.new_date
    session.commit()
    return len(plan)


def deposit_stage_candidates(session: Session) -> list[tuple[int, int]]:
    """(Pfand in Cent, Anzahl Artikel) aus dem Artikelstamm, die haeufigsten zuerst."""
    counts: dict[int, int] = defaultdict(int)
    for (cents,) in session.execute(
        select(Product.default_deposit_cents).where(Product.is_active == True).where(Product.default_deposit_cents > 0)  # noqa: E712
    ):
        counts[cents] += 1
    return sorted(counts.items(), key=lambda entry: (-entry[1], entry[0]))


def suggest_payment_methods(session: Session) -> list[PaymentSuggestion]:
    """Zahlart aus der neuesten Excel im Kundenordner (Fusstext Lastschrift/Ueberweisung).

    Laut Projektregel ist die Kunden-Excel die Quelle fuer die Zahlart. Nur Kunden
    ohne Zahlart; nicht lesbare Dateien werden uebersprungen.
    """
    suggestions = []
    for customer in _active_customers(session):
        if (customer.payment_method or "").strip():
            continue
        workbook = _latest_customer_excel(Path(customer.folder_path))
        if workbook is None:
            continue
        try:
            method = analyze_customer_workbook(workbook).payment_method
        except Exception:  # noqa: BLE001 - Ausreisser-Datei: melden statt abbrechen
            continue
        if method in _PAYMENT_FROM_WORKBOOK:
            suggestions.append(PaymentSuggestion(customer.id, customer.name, _PAYMENT_FROM_WORKBOOK[method], workbook.name))
    return suggestions


def apply_payment_methods(session: Session, choices: list[tuple[int, str]]) -> int:
    count = 0
    for customer_id, method in choices:
        customer = session.get(Customer, customer_id)
        if customer is not None and not (customer.payment_method or "").strip():
            customer.payment_method = method
            count += 1
    session.commit()
    return count
