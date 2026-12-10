"""Auswertungen: Umsatz je Monat, Top-Kunden, Mengen je Artikel, Rechnungsausgangsbuch.

Grundlage sind die gespeicherten Rechnungen und Gutschriften (Snapshot-Zeilen),
nicht die Bestellungen. Gezaehlt wird nach Rechnungsdatum; eine Gutschrift mindert
den Umsatz im Monat ihres eigenen Datums (Odoo/Dolibarr werten genauso nach
Buchungsdatum). Netto und MwSt. kommen aus demselben Rechenweg wie PDF und
E-Rechnung (``snapshot_totals``).
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..kern.regeln.beleg import berechne_mwst_zeile
from ..models import Document, OpenItem, Product
from .document_view_service import snapshot_totals
from .list_export_service import Betrag, write_list_workbook

REVENUE_TYPES = ("Rechnung", "Gutschrift")
MONTH_NAMES = (
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
)


@dataclass
class MonthRevenue:
    month: int
    count: int = 0
    credit_count: int = 0
    netto_cents: int = 0
    mwst_cents: int = 0
    brutto_cents: int = 0


@dataclass
class CustomerRevenue:
    name: str
    count: int = 0
    netto_cents: int = 0
    brutto_cents: int = 0


@dataclass
class ArticleQuantity:
    name: str
    quantity: int = 0
    netto_cents: int = 0


@dataclass
class RegisterRow:
    document_date: str
    number: str
    document_type: str
    customer: str
    netto_19_cents: int
    mwst_19_cents: int
    netto_7_cents: int
    mwst_7_cents: int
    netto_cents: int
    mwst_cents: int
    brutto_cents: int
    payment_method: str
    status: str
    other_rates: dict[float, int] = field(default_factory=dict)


@dataclass
class _Amounts:
    document: Document
    sign: int
    brutto: int
    netto: int
    groups: list


def _documents(session: Session, date_from: str, date_to: str) -> list[_Amounts]:
    documents = session.scalars(
        select(Document)
        .options(selectinload(Document.lines), selectinload(Document.customer))
        .where(Document.document_type.in_(REVENUE_TYPES))
        .where(Document.number_released == False)  # noqa: E712
    )
    result = []
    for document in documents:
        day = _date_of(document)
        if not day or not (date_from <= day <= date_to):
            continue
        brutto, netto, groups = snapshot_totals(list(document.lines), bool(document.prices_net))
        sign = -1 if document.document_type == "Gutschrift" else 1
        result.append(_Amounts(document, sign, brutto, netto, groups))
    return sorted(result, key=lambda item: (_date_of(item.document), item.document.document_number))


def revenue_by_month(session: Session, year: int) -> list[MonthRevenue]:
    months = [MonthRevenue(month) for month in range(1, 13)]
    for item in _documents(session, f"{year}-01-01", f"{year}-12-31"):
        row = months[int(_date_of(item.document)[5:7]) - 1]
        if item.sign > 0:
            row.count += 1
        else:
            row.credit_count += 1
        row.brutto_cents += item.sign * item.brutto
        row.netto_cents += item.sign * item.netto
        row.mwst_cents += item.sign * (item.brutto - item.netto)
    return months


def top_customers(session: Session, date_from: str, date_to: str, limit: int = 25) -> list[CustomerRevenue]:
    totals: dict[str, CustomerRevenue] = {}
    for item in _documents(session, date_from, date_to):
        name = item.document.customer_name or item.document.customer.name
        row = totals.setdefault(name, CustomerRevenue(name))
        if item.sign > 0:
            row.count += 1
        row.brutto_cents += item.sign * item.brutto
        row.netto_cents += item.sign * item.netto
    ranked = sorted(totals.values(), key=lambda row: (-row.brutto_cents, row.name.casefold()))
    return ranked[:limit]


def quantities_by_article(session: Session, date_from: str, date_to: str) -> list[ArticleQuantity]:
    """Berechnete Mengen je Artikel (Positionen; Gutschriften ziehen ab).

    Zeilen mit Artikelbezug zaehlen unter dem heutigen Artikelnamen zusammen,
    Freitextzeilen unter ihrem Namen.
    """
    product_names = dict(session.execute(select(Product.id, Product.name)).all())
    totals: dict[object, ArticleQuantity] = defaultdict(lambda: ArticleQuantity(""))
    for item in _documents(session, date_from, date_to):
        for line in item.document.lines:
            if line.line_type != "position":
                continue
            key = ("artikel", line.product_id) if line.product_id in product_names else ("name", line.name)
            row = totals[key]
            row.name = product_names.get(line.product_id, line.name)
            row.quantity += item.sign * line.quantity
            line_amount = line.quantity * line.unit_price_cents
            if item.document.prices_net:
                # Netto-Beleg: gespeicherte Einzelpreise sind bereits netto.
                row.netto_cents += item.sign * line_amount
            else:
                rate = (line.vat_rate_percent or 19.0) / 100
                row.netto_cents += item.sign * berechne_mwst_zeile(line_amount, rate).netto_cents
    return sorted(
        (row for row in totals.values() if row.quantity),
        key=lambda row: (-row.quantity, row.name.casefold()),
    )


def invoice_register(session: Session, year: int, month: int | None) -> list[RegisterRow]:
    """Rechnungsausgangsbuch: jede Rechnung und Gutschrift eines Monats (oder Jahres)."""
    if month is None:
        date_from, date_to = f"{year}-01-01", f"{year}-12-31"
    else:
        date_from, date_to = f"{year}-{month:02d}-01", f"{year}-{month:02d}-31"
    items = _documents(session, date_from, date_to)
    statuses = {
        open_item.document_id: open_item.status
        for open_item in session.scalars(
            select(OpenItem).where(OpenItem.document_id.in_([item.document.id for item in items]))
        )
    }
    rows = []
    for item in items:
        by_rate = {round(group.mwst_satz * 100, 2): group for group in item.groups}
        sign = item.sign

        def part(rate: float, attribute: str) -> int:
            group = by_rate.get(rate)
            return sign * getattr(group, attribute) if group is not None else 0

        document = item.document
        rows.append(
            RegisterRow(
                document_date=_date_of(document),
                number=document.document_number,
                document_type=document.document_type,
                customer=document.customer_name or document.customer.name,
                netto_19_cents=part(19.0, "netto_cents"),
                mwst_19_cents=part(19.0, "mwst_cents"),
                netto_7_cents=part(7.0, "netto_cents"),
                mwst_7_cents=part(7.0, "mwst_cents"),
                netto_cents=sign * item.netto,
                mwst_cents=sign * (item.brutto - item.netto),
                brutto_cents=sign * item.brutto,
                payment_method=document.payment_method or document.customer.payment_method or "",
                status="Gutschrift" if sign < 0 else statuses.get(document.id, "offen"),
                other_rates={rate: group.netto_cents for rate, group in by_rate.items() if rate not in (19.0, 7.0)},
            )
        )
    return rows


REGISTER_HEADERS = [
    "Datum", "Belegnummer", "Art", "Kunde", "Netto 19 %", "MwSt. 19 %", "Netto 7 %", "MwSt. 7 %",
    "Netto", "MwSt.", "Brutto", "Zahlart", "Status",
]


def export_invoice_register(session: Session, year: int, month: int | None, output_dir: Path) -> Path:
    rows = invoice_register(session, year, month)
    period = f"{year}-{month:02d}" if month is not None else f"{year}"
    title = f"Rechnungsausgangsbuch {period}"
    table = [
        [
            datetime.fromisoformat(row.document_date[:10]),
            row.number,
            row.document_type,
            row.customer,
            Betrag(row.netto_19_cents),
            Betrag(row.mwst_19_cents),
            Betrag(row.netto_7_cents),
            Betrag(row.mwst_7_cents),
            Betrag(row.netto_cents),
            Betrag(row.mwst_cents),
            Betrag(row.brutto_cents),
            row.payment_method,
            row.status.capitalize(),
        ]
        for row in rows
    ]
    return write_list_workbook(
        output_dir / f"Rechnungsausgangsbuch_{period}.xlsx",
        title,
        REGISTER_HEADERS,
        table,
        sum_columns={5, 6, 7, 8, 9, 10, 11},
    )


def _date_of(document: Document) -> str:
    return (document.document_date or document.delivery_date or "")[:10]
