"""Ende-zu-Ende: der komplette Hauptweg laut Zielbild (Plan P6.1).

Kunde -> Bestellung (5 Kisten) -> Lieferschein -> Ruecklauf (4 Kisten) -> Rechnung
-> Teilzahlung -> Restzahlung -> bezahlt; zweite Bestellung -> Rechnung -> Storno
-> neue Rechnung mit neuer Nummer.
"""

import os
from pathlib import Path

from getraenkeladen_tool.kern.regeln.beleg import BelegParameter, Position, berechne_beleg
from getraenkeladen_tool.models import Customer, DocumentLine, OpenItem, Product
from getraenkeladen_tool.schemas import DocumentLineItem, OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.document_service import cancel_invoice
from getraenkeladen_tool.services.order_service import (
    create_order,
    create_order_delivery_order,
    create_order_invoice,
    get_order,
    linked_documents,
)
from getraenkeladen_tool.services.report_service import list_invoice_worklist, mark_open_item_paid, record_payment


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _summary(session, document_id):
    return session.query(DocumentLine).filter_by(document_id=document_id, line_type="summary").one().total_cents


def test_complete_main_path(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import ReturnInvoicePanel

    customer = Customer(
        name="Metzgerei Karl",
        folder_path=str(tmp_path / "Kunden" / "Metzgerei Karl"),
        is_active=True,
        payment_method="Überweisung",
    )
    product = Product(name="Frucade Colamix", unit="Kiste", standard_price_cents=1048, is_active=True)
    session.add_all([customer, product])
    session.commit()
    customer_id, product_id = customer.id, product.id

    # 1. Bestellung mit 5 Kisten, Lieferschein mit Lieferpauschale
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-E2E-1",
            customer_id=customer_id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[OrderLineCreate(product_id=product_id, quantity=5, deposit_cents=310)],
        ),
    )
    order_id = order.id
    create_order_delivery_order(session, order_id, "LS-E2E-1", delivery_fee_enabled=True, delivery_fee_cents=390)
    assert get_order(session, order_id).status == "lieferauftrag_erstellt"

    # 2. Ruecklauf: nur 4 Kisten geliefert - Korrektur am Lieferschein-Stand im Ruecklauf-Fenster
    panel = ReturnInvoicePanel(session_factory=lambda: session)
    panel.select_order(order_id)
    assert panel.lines_table.item(0, 1).text() == "5"
    assert panel._delivery_fee_enabled() is True
    panel.lines_table.item(0, 1).setText("4")
    panel.document_number.setText("RE-E2E-1")
    # Belegausgabe: gespeichert wird der Beleg, die Dateien kommen laut Einstellung
    # (Voreinstellung Rechnung: nur PDF).
    from datetime import date, timedelta

    from getraenkeladen_tool.models import Document
    from getraenkeladen_tool.ui.document_workflow_panel import _create_document_in_background

    request = panel._document_creation_request(panel.auto_assets())
    result = _create_document_in_background(lambda: session, ReturnInvoicePanel._create_document_for_order, request)
    invoice = session.get(Document, result.document_id)
    invoice_id = invoice.id

    expected = berechne_beleg(
        [Position("Frucade Colamix", 4, 1048, 310)],
        [],
        BelegParameter(lieferpauschale_aktiv=True, lieferpauschale_cents=390),
    )
    assert _summary(session, invoice_id) == expected.brutto_cents == 4 * (1048 + 310) + 390
    assert Path(invoice.pdf_path).exists() and not Path(invoice.excel_path).exists()
    # Zahlungsziel 7 Tage ab Rechnungsdatum (heute), deutsches Datum.
    assert (date.today() + timedelta(days=7)).strftime("%d.%m.%Y") in invoice.footer_text
    assert get_order(session, order_id).status == "fakturiert"

    # 3. Teilzahlung, dann Rest -> bezahlt
    item = session.query(OpenItem).filter_by(document_id=invoice_id).one()
    record_payment(session, item.id, 2000, "2026-07-10")
    assert item.status == "teilbezahlt"
    mark_open_item_paid(session, item.id)
    assert item.status == "bezahlt"
    assert list_invoice_worklist(session, "alle", "2026-07-20") == []

    # 4. Zweite Bestellung: Sofort-Rechnung, Storno, neue Rechnung
    second = create_order(
        session,
        OrderCreate(
            order_number="AUF-E2E-2",
            customer_id=customer_id,
            order_date="2026-07-03",
            delivery_date="2026-07-03",
            lines=[OrderLineCreate(product_id=product_id, quantity=2, deposit_cents=310)],
        ),
    )
    second_id = second.id
    wrong = create_order_invoice(session, second_id, "RE-E2E-2")
    credit = cancel_invoice(session, wrong.id, "GS-E2E-1")
    assert _summary(session, credit.id) == _summary(session, wrong.id)
    assert get_order(session, second_id).status == "geplant"
    corrected = create_order_invoice(
        session,
        second_id,
        "RE-E2E-3",
        line_items=[DocumentLineItem(name="Frucade Colamix", quantity=1, unit_price_cents=1048, deposit_cents=310)],
    )
    assert _summary(session, corrected.id) == 1048 + 310
    assert [(doc.document_type, doc.document_number) for doc in linked_documents(session, second_id)] == [
        ("Rechnung", "RE-E2E-2"),
        ("Gutschrift", "GS-E2E-1"),
        ("Rechnung", "RE-E2E-3"),
    ]
    open_numbers = [entry.document_number for entry in list_invoice_worklist(session, "alle", "2026-07-03")]
    assert open_numbers == ["RE-E2E-3"]
