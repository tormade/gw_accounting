"""Auswertungen: Umsatz je Monat, Top-Kunden, Mengen je Artikel, Rechnungsausgangsbuch.

Gezaehlt werden Rechnungen nach Rechnungsdatum; Gutschriften mindern den Umsatz im
Monat ihres Datums. Netto/MwSt. kommen aus demselben Rechenweg wie PDF und
E-Rechnung (Snapshot-Zeilen, je Steuersatz).
"""

import os
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from getraenkeladen_tool.models import Customer
from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.document_service import cancel_invoice, create_document
from getraenkeladen_tool.services.evaluation_service import (
    export_invoice_register,
    invoice_register,
    quantities_by_article,
    revenue_by_month,
    top_customers,
)


def _customer(session, tmp_path, name, payment="Überweisung"):
    customer = Customer(name=name, folder_path=str(tmp_path / "Kunden" / name), is_active=True, payment_method=payment)
    session.add(customer)
    session.commit()
    return customer


def _invoice(session, customer, number, day, lines, document_type="Rechnung"):
    return create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type=document_type,
            document_number=number,
            delivery_date=day,
            document_date=day,
            line_items=[
                DocumentLineItem(name=name, quantity=qty, unit_price_cents=price, vat_rate_percent=rate)
                for name, qty, price, rate in lines
            ],
        ),
        assets=set(),
    )


def _data(session, tmp_path):
    nord = _customer(session, tmp_path, "Cafe Nord")
    sued = _customer(session, tmp_path, "Bäckerei Süd", payment="SEPA")
    _invoice(session, nord, "RE-1", "2026-09-10", [("Wasser", 2, 1190, 19.0)])  # 23,80 brutto
    _invoice(session, nord, "RE-2", "2026-10-02", [("Wasser", 1, 1190, 19.0), ("H-Milch", 3, 107, 7.0)])  # 11,90 + 3,21
    _invoice(session, sued, "RE-3", "2026-10-05", [("Cola", 5, 2380, 19.0)])  # 119,00
    _invoice(session, sued, "LS-1", "2026-10-05", [("Cola", 99, 2380, 19.0)], document_type="Lieferschein")
    return nord, sued


def test_revenue_by_month_counts_invoices_by_invoice_date(session, tmp_path):
    _data(session, tmp_path)
    months = revenue_by_month(session, 2026)
    assert len(months) == 12
    september, october = months[8], months[9]
    assert (september.count, september.brutto_cents, september.netto_cents) == (1, 2380, 2000)
    assert october.count == 2
    assert october.brutto_cents == 1190 + 321 + 11900
    assert october.netto_cents == 1000 + 300 + 10000
    assert october.mwst_cents == october.brutto_cents - october.netto_cents
    assert months[0].count == 0 and months[0].brutto_cents == 0


def test_credit_note_reduces_revenue_in_its_own_month(session, tmp_path):
    from getraenkeladen_tool.models import Document

    _data(session, tmp_path)
    invoice = session.query(Document).filter_by(document_number="RE-1").one()
    cancel_invoice(session, invoice.id, "GS-1", assets=set())
    today = date.today()
    months = revenue_by_month(session, today.year)
    current = months[today.month - 1]
    assert current.credit_count == 1
    # Die Gutschrift (heute) zieht 23,80 EUR ab.
    expected = {9: 2380, 10: 13411}.get(today.month, 0) if today.year == 2026 else 0
    assert current.brutto_cents == expected - 2380


def test_top_customers_and_quantities(session, tmp_path):
    _data(session, tmp_path)
    top = top_customers(session, "2026-01-01", "2026-12-31")
    assert [(row.name, row.count, row.brutto_cents) for row in top] == [
        ("Bäckerei Süd", 1, 11900),
        ("Cafe Nord", 2, 2380 + 1190 + 321),
    ]
    quantities = quantities_by_article(session, "2026-10-01", "2026-10-31")
    assert [(row.name, row.quantity) for row in quantities] == [("Cola", 5), ("H-Milch", 3), ("Wasser", 1)]
    assert quantities[0].netto_cents == 10000


def test_invoice_register_for_a_month_with_vat_split(session, tmp_path):
    _data(session, tmp_path)
    rows = invoice_register(session, 2026, 10)
    assert [row.number for row in rows] == ["RE-2", "RE-3"]
    re2 = rows[0]
    assert re2.customer == "Cafe Nord" and re2.payment_method == "Überweisung"
    assert (re2.netto_19_cents, re2.mwst_19_cents) == (1000, 190)
    assert (re2.netto_7_cents, re2.mwst_7_cents) == (300, 21)
    assert re2.brutto_cents == 1511
    assert re2.status == "offen"
    assert len(invoice_register(session, 2026, None)) == 3  # ganzes Jahr


def test_invoice_register_excel_with_sum_row(session, tmp_path):
    _data(session, tmp_path)
    path = export_invoice_register(session, 2026, 10, tmp_path / "Listen")
    assert path.name == "Rechnungsausgangsbuch_2026-10.xlsx"
    sheet = load_workbook(path).active
    headers = [cell.value for cell in sheet[1]]
    assert headers[:4] == ["Datum", "Belegnummer", "Art", "Kunde"]
    assert sheet["A2"].value == datetime(2026, 10, 2)
    brutto_column = headers.index("Brutto") + 1
    assert sheet.cell(row=2, column=brutto_column).value == 15.11
    assert sheet.cell(row=4, column=1).value == "Summe"
    assert sheet.cell(row=4, column=brutto_column).value.startswith("=SUM(")


def test_evaluation_page_shows_year_and_exports(session, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui import evaluation_panel
    from getraenkeladen_tool.ui.evaluation_panel import EvaluationPanel
    from getraenkeladen_tool.ui.management_home_panel import MANAGEMENT_ROUTES

    assert "Auswertungen" in [route_id for route_id, _title, _subtitle in MANAGEMENT_ROUTES]
    _data(session, tmp_path)
    panel = EvaluationPanel(session_factory=lambda: session)
    panel.year.setValue(2026)
    panel.refresh()
    assert panel.month_table.rowCount() == 12
    assert panel.month_table.item(9, 1).text() == "2"
    assert panel.customer_table.item(0, 0).text() == "Bäckerei Süd"
    assert panel.article_table.item(0, 0).text() == "Cola"
    assert "157,91 €" in panel.year_total_label.text()

    opened = []
    monkeypatch.setattr(evaluation_panel, "open_in_file_manager", lambda path: opened.append(Path(path)) or True)
    monkeypatch.setattr(evaluation_panel, "export_folder", lambda: tmp_path / "Listen")
    panel.register_month.setCurrentIndex(panel.register_month.findData(10))
    panel.export_register()
    assert opened == [tmp_path / "Listen" / "Rechnungsausgangsbuch_2026-10.xlsx"]
