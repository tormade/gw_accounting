"""Rechnung stornieren per Gutschrift (Plan P5.2/P5.2b, Entscheidungen E2/E3)."""

from pathlib import Path

import pytest
from facturx import get_xml_from_pdf, xml_check_xsd

from getraenkeladen_tool.models import Customer, Document, DocumentLine, OpenItem, Product
from getraenkeladen_tool.schemas import CompanyProfileUpdate, OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.company_profile_service import ensure_company_profile_seeded, update_company_profile
from getraenkeladen_tool.services.document_service import cancel_invoice, is_invoice_cancelled
from getraenkeladen_tool.services.e_invoice_service import build_invoice_xml
from getraenkeladen_tool.services.number_suggestion_service import suggest_document_number
from getraenkeladen_tool.services.order_service import (
    create_order,
    create_order_delivery_order,
    create_order_invoice,
    get_order,
    latest_order_document_number,
)
from getraenkeladen_tool.services.report_service import list_open_delivery_returns, record_payment
from getraenkeladen_tool.services.settings_service import set_e_invoice_enabled


def _invoice(session, tmp_path, *, fee=True):
    customer = Customer(
        name="Cafe Storno",
        folder_path=str(tmp_path / "Kunden" / "Cafe Storno"),
        is_active=True,
        payment_method="SEPA",
        address="Marktplatz 4",
    )
    product = Product(name="Wasser 12x0,7", unit="Kiste", standard_price_cents=1299, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-ST",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=3, deposit_cents=330)],
        ),
    )
    order_id = order.id
    create_order_delivery_order(session, order_id, "LS-ST")
    invoice = create_order_invoice(session, order_id, "RE-ST", delivery_fee_enabled=fee, delivery_fee_cents=450)
    return order_id, invoice


def test_cancel_creates_credit_note_and_reopens_order(session, tmp_path):
    order_id, invoice = _invoice(session, tmp_path)
    invoice_id = invoice.id
    invoice_total = session.query(DocumentLine).filter_by(document_id=invoice_id, line_type="summary").one().total_cents

    credit = cancel_invoice(session, invoice_id, "GS-1")

    assert credit.document_type == "Gutschrift"
    assert credit.reference_document_id == invoice_id
    assert credit.delivery_fee_cents == 450
    credit_total = session.query(DocumentLine).filter_by(document_id=credit.id, line_type="summary").one().total_cents
    assert credit_total == invoice_total
    assert "RE-ST" in credit.footer_text
    assert Path(credit.pdf_path).exists() and Path(credit.excel_path).exists()
    assert "_GS-1_" in Path(credit.pdf_path).name and "GS_GS" not in Path(credit.pdf_path).name

    assert session.query(OpenItem).filter_by(document_id=invoice_id).one().status == "storniert"
    assert session.query(OpenItem).filter_by(document_id=credit.id).count() == 0
    assert is_invoice_cancelled(session, invoice_id)
    assert get_order(session, order_id).status == "lieferauftrag_erstellt"
    assert latest_order_document_number(session, order_id, "Rechnung") is None
    assert [item.order_id for item in list_open_delivery_returns(session)] == [order_id]

    new_invoice = create_order_invoice(session, order_id, "RE-ST-2")
    assert new_invoice.document_number == "RE-ST-2"
    assert latest_order_document_number(session, order_id, "Rechnung") == "RE-ST-2"


def test_cancel_is_refused_twice_and_with_payments(session, tmp_path):
    order_id, invoice = _invoice(session, tmp_path)
    invoice_id = invoice.id
    item = session.query(OpenItem).filter_by(document_id=invoice_id).one()
    record_payment(session, item.id, 100)
    with pytest.raises(ValueError, match="Zahlungen"):
        cancel_invoice(session, invoice_id, "GS-2")

    from getraenkeladen_tool.services.report_service import delete_payment, list_payments

    delete_payment(session, list_payments(session, item.id)[0].id)
    cancel_invoice(session, invoice_id, "GS-2")
    with pytest.raises(ValueError, match="bereits storniert"):
        cancel_invoice(session, invoice_id, "GS-3")


def test_credit_note_number_suggestion_uses_gs_prefix(session, tmp_path):
    _order_id, invoice = _invoice(session, tmp_path)
    cancel_invoice(session, invoice.id, "GS-2026-000007")
    assert suggest_document_number(session, "Gutschrift", fallback_date="2026-12-02") == "GS-2026-000008"


def test_credit_note_xml_is_type_381_with_reference_and_positive_amounts():
    from getraenkeladen_tool.models import CompanyProfile

    profile = CompanyProfile(
        id=1, legal_name="Getraenke Winklmeier GmbH", street="Hauptstr. 1", postal_code="85368",
        city="Moosburg", country_code="DE", ust_id_nr="DE123456789", steuernummer="123/456/78901",
        iban="DE00123456780000000000", bic="TESTDEFFXXX",
    )
    xml_bytes = build_invoice_xml(
        belegnummer="GS-1",
        belegdatum="2026-07-05",
        faelligkeitsdatum=None,
        kundenname="Cafe Nord",
        kundenadresse="Marktplatz 4",
        positionen=[{"name": "Wasser", "quantity": 2, "unit_price_cents": 1000, "deposit_cents": 0}],
        pfand_rueckgaben=[],
        lieferpauschale_aktiv=False,
        company_profile=profile,
        type_code="381",
        bezug=("RE-1", "2026-07-02"),
    )
    xml_check_xsd(xml_bytes, flavor="factur-x", level="en16931")
    text = xml_bytes.decode("utf-8")
    assert "<ram:TypeCode>381</ram:TypeCode>" in text
    assert "<ram:InvoiceReferencedDocument>" in text and "RE-1" in text
    assert "<ram:GrandTotalAmount>20.0</ram:GrandTotalAmount>" in text
    assert "erstattet" in text


def test_credit_note_pdf_embeds_381_when_e_invoice_is_active(session, tmp_path):
    ensure_company_profile_seeded(session)
    update_company_profile(
        session,
        CompanyProfileUpdate(
            legal_name="Getraenke Winklmeier GmbH", street="Hauptstr. 1", postal_code="85368", city="Moosburg",
            ust_id_nr="DE123456789", steuernummer="123/456/78901", iban="DE00123456780000000000", bic="TESTDEFFXXX",
        ),
    )
    set_e_invoice_enabled(session, True)
    _order_id, invoice = _invoice(session, tmp_path)

    credit = cancel_invoice(session, invoice.id, "GS-E1")

    _name, xml_bytes = get_xml_from_pdf(Path(credit.pdf_path).read_bytes())
    text = xml_bytes.decode("utf-8")
    assert "<ram:TypeCode>381</ram:TypeCode>" in text
    assert "RE-ST" in text
    assert session.query(Document).filter_by(document_type="Gutschrift").count() == 1


def test_deleting_an_invoice_offers_cancellation_first(session, tmp_path, monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.services import data_admin_service
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    order_id, invoice = _invoice(session, tmp_path)
    invoice_id = invoice.id
    panel = DataAdminPanel(session_factory=lambda: session)
    requested = []
    panel.cancel_invoice_requested.connect(requested.append)

    monkeypatch.setattr(panel, "ask_cancel_instead", lambda: "cancel_invoice")
    assert panel._invoice_delete_allowed(document_id=invoice_id) is False
    assert requested == [invoice_id]

    monkeypatch.setattr(panel, "ask_cancel_instead", lambda: "delete")
    assert panel._invoice_delete_allowed(order_id=order_id) is True

    cancel_invoice(session, invoice_id, "GS-DEL")
    assert data_admin_service.active_invoice_ids(session, order_id=order_id) == []


def test_document_history_records_lifecycle(session, tmp_path):
    from getraenkeladen_tool.services.data_admin_service import delete_order
    from getraenkeladen_tool.services.document_event_service import describe_event, list_document_events
    from getraenkeladen_tool.models import DocumentEvent, Payment
    from getraenkeladen_tool.services.report_service import delete_payment, list_payments

    order_id, invoice = _invoice(session, tmp_path)
    invoice_id = invoice.id
    item = session.query(OpenItem).filter_by(document_id=invoice_id).one()
    record_payment(session, item.id, 500)
    delete_payment(session, list_payments(session, item.id)[0].id)
    cancel_invoice(session, invoice_id, "GS-H")

    events = [event.event for event in list_document_events(session, invoice_id)]
    assert events == ["erstellt", "zahlung_erfasst", "zahlung_geloescht", "storniert"]
    assert "Storniert – durch Gutschrift GS-H" in describe_event(list_document_events(session, invoice_id)[-1])

    delete_order(session, order_id)
    assert session.query(DocumentEvent).count() == 0
    assert session.query(Payment).count() == 0
