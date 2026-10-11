"""Rechnungsdatum getrennt vom Lieferdatum (Gesamtpruefung F3, Odoo invoice_date/delivery_date).

Bisher war das Rechnungsdatum immer das Lieferdatum: Eine Rechnung, die beim
Ruecklauf Tage spaeter entsteht, war rueckdatiert, und die Faelligkeit zaehlte ab
dem Lieferdatum. § 14 UStG verlangt Ausstellungs- UND Lieferdatum.
"""

import os
from datetime import date
from pathlib import Path

from pypdf import PdfReader

from getraenkeladen_tool.models import Customer, Document, OpenItem, Product
from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem, OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.document_service import cancel_invoice, create_document
from getraenkeladen_tool.services.order_service import create_order, create_order_invoice


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _customer(session, tmp_path, payment_method="Überweisung"):
    customer = Customer(
        name="Cafe Nord",
        folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        is_active=True,
        payment_method=payment_method,
        address="Marktplatz 4, 85354 Freising",
    )
    session.add(customer)
    session.commit()
    return customer


def _pdf_text(path: str) -> str:
    with PdfReader(path) as reader:
        return "".join(page.extract_text() for page in reader.pages)


def test_invoice_keeps_its_own_date_and_due_date_counts_from_it(session, tmp_path):
    customer = _customer(session, tmp_path)
    invoice = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-1",
            document_date="2026-10-11",
            delivery_date="2026-10-03",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
    )

    assert invoice.document_date == "2026-10-11"
    assert invoice.delivery_date == "2026-10-03"
    open_item = session.query(OpenItem).filter_by(document_id=invoice.id).one()
    assert open_item.document_date == "2026-10-11"
    assert open_item.due_date == "2026-10-18"
    text = _pdf_text(invoice.pdf_path)
    assert "Rechnungsdatum: 11.10.2026" in text
    assert "Lieferdatum: 03.10.2026" in text
    assert "18.10.2026" in text  # Zahlungsziel im Fusstext ab Rechnungsdatum


def test_delivery_note_shows_only_the_delivery_date(session, tmp_path):
    customer = _customer(session, tmp_path)
    note = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Lieferschein",
            document_number="LS-1",
            delivery_date="2026-10-03",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
    )
    text = _pdf_text(note.pdf_path)
    assert "Lieferdatum: 03.10.2026" in text
    assert "Rechnungsdatum" not in text


def test_order_invoice_is_dated_today_unless_a_date_is_given(session, tmp_path):
    customer = _customer(session, tmp_path)
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add(product)
    session.commit()
    first = create_order(
        session,
        OrderCreate(order_number="AUF-1", customer_id=customer.id, order_date="2026-10-01",
                    delivery_date="2026-10-03", lines=[OrderLineCreate(product_id=product.id, quantity=1)]),
    )
    invoice = create_order_invoice(session, first.id, "RE-1", assets={"excel"})
    assert invoice.document_date == date.today().isoformat()
    assert invoice.delivery_date == "2026-10-03"

    second = create_order(
        session,
        OrderCreate(order_number="AUF-2", customer_id=customer.id, order_date="2026-10-01",
                    delivery_date="2026-10-03", lines=[OrderLineCreate(product_id=product.id, quantity=1)]),
    )
    dated = create_order_invoice(session, second.id, "RE-2", document_date="2026-10-05", assets={"excel"})
    assert dated.document_date == "2026-10-05"


def test_credit_note_is_dated_today_and_keeps_the_delivery_date(session, tmp_path):
    customer = _customer(session, tmp_path)
    invoice = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-1",
            document_date="2026-10-04",
            delivery_date="2026-10-03",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
        assets={"excel"},
    )
    credit_note = cancel_invoice(session, invoice.id, "GS-1")
    assert credit_note.document_date == date.today().isoformat()
    assert credit_note.delivery_date == "2026-10-03"
    assert "vom 04.10.2026" in (credit_note.footer_text or "")


def test_e_invoice_carries_invoice_date_and_delivery_date(session, tmp_path):
    from facturx import get_xml_from_pdf

    from getraenkeladen_tool.schemas import CompanyProfileUpdate
    from getraenkeladen_tool.services.company_profile_service import ensure_company_profile_seeded, update_company_profile
    from getraenkeladen_tool.services.settings_service import set_e_invoice_enabled

    ensure_company_profile_seeded(session)
    update_company_profile(
        session,
        CompanyProfileUpdate(
            legal_name="Getraenke Winklmeier GmbH", street="Hauptstr. 1", postal_code="85368", city="Moosburg",
            ust_id_nr="DE123456789", steuernummer="123/456/78901", iban="DE00123456780000000000", bic="TESTDEFFXXX",
        ),
    )
    set_e_invoice_enabled(session, True)
    customer = _customer(session, tmp_path)
    invoice = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-1",
            document_date="2026-10-11",
            delivery_date="2026-10-03",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
    )
    _name, xml_bytes = get_xml_from_pdf(Path(invoice.pdf_path).read_bytes(), check_xsd=False)
    xml_text = xml_bytes.decode("utf-8")
    exchanged = xml_text.split("<rsm:ExchangedDocument>")[1].split("</rsm:ExchangedDocument>")[0]
    delivery = xml_text.split("<ram:ApplicableHeaderTradeDelivery>")[1].split("</ram:ApplicableHeaderTradeDelivery>")[0]
    assert ">20261011<" in exchanged
    assert ">20261003<" in delivery


def test_invoice_card_shows_both_dates(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.cards.document_cards import InvoiceCard

    customer = _customer(session, tmp_path)
    invoice = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-1",
            document_date="2026-10-11",
            delivery_date="2026-10-03",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
        assets={"excel"},
    )
    card = InvoiceCard(session_factory=lambda: session)
    card.load(invoice.id)
    assert card.left_fields.value("Rechnungsdatum") == "11.10.2026"
    assert card.left_fields.value("Lieferdatum") == "03.10.2026"
    assert card.left_fields.value("Zahlbar bis") == "18.10.2026"


def test_invoice_dialog_asks_for_the_invoice_date(session):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel, InvoicePanel

    invoice_panel = InvoicePanel(session_factory=lambda: session)
    assert invoice_panel.document_date.iso_date() == date.today().isoformat()
    assert not invoice_panel.document_date.isHidden()
    delivery_panel = DeliveryNotePanel(session_factory=lambda: session)
    assert delivery_panel.document_date.isHidden()
