"""Vorabpruefung der E-Rechnung und Pruefziffern (Odoo-Idee O11).

Odoo sammelt vor dem Erzeugen alle fehlenden Pflichtangaben als lesbare Liste
(``_export_invoice_constraints``) und prueft USt-IdNr./IBAN (base_vat/base_iban).
Hier: nur Hinweise, nichts wird blockiert (die Firmendaten sind bewusst Testdaten).
"""

from getraenkeladen_tool.kern.regeln.pruefziffern import iban_gueltig, ust_id_gueltig
from getraenkeladen_tool.models import CompanyProfile, Customer
from getraenkeladen_tool.services.e_invoice_service import e_invoice_hints


def _profile(**overrides) -> CompanyProfile:
    values = dict(
        id=1,
        legal_name="Getraenke Winklmeier GmbH",
        street="Hauptstr. 1",
        postal_code="85368",
        city="Moosburg",
        country_code="DE",
        ust_id_nr="DE136695976",
        steuernummer="123/456/78901",
        iban="DE89370400440532013000",
        bic="COBADEFFXXX",
    )
    values.update(overrides)
    return CompanyProfile(**values)


def _customer(**overrides) -> Customer:
    values = dict(name="Cafe Nord", folder_path="Kunden/Cafe Nord", address="Marktplatz 4, 85354 Freising", payment_method="SEPA")
    values.update(overrides)
    return Customer(**values)


def test_pruefziffern():
    assert ust_id_gueltig("DE136695976")
    assert ust_id_gueltig("DE 136 695 976")
    assert not ust_id_gueltig("DE999999999")
    assert iban_gueltig("DE89 3704 0044 0532 0130 00")
    assert not iban_gueltig("DE00123456780000000000")


def test_complete_data_gives_no_hints():
    assert e_invoice_hints(_profile(), _customer()) == []


def test_test_data_and_gaps_are_named_in_one_list():
    hints = e_invoice_hints(
        _profile(legal_name="Getraenke Winklmeier GmbH (TESTDATEN)", ust_id_nr="DE999999999", iban=""),
        _customer(address="Hinterhof", payment_method=None),
    )
    text = "\n".join(hints)
    assert "Testdaten" in text
    assert "USt-IdNr." in text
    assert "IBAN" in text
    assert "PLZ" in text
    assert "Zahlart" in text


def test_invoice_summary_lists_the_e_invoice_hints(session, tmp_path, monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.models import Product
    from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
    from getraenkeladen_tool.services.company_profile_service import ensure_company_profile_seeded
    from getraenkeladen_tool.services.order_service import create_order
    from getraenkeladen_tool.services.settings_service import set_e_invoice_enabled
    from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel

    ensure_company_profile_seeded(session)  # Platzhalter-Firmendaten
    set_e_invoice_enabled(session, True)
    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden"), address="Hinterhof", payment_method="SEPA", is_active=True)
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(session, OrderCreate(order_number="AUF-1", customer_id=customer.id, order_date="2026-10-01",
                                              delivery_date="2026-10-02", lines=[OrderLineCreate(product_id=product.id, quantity=1)]))
    panel = InvoicePanel(session_factory=lambda: session)
    panel.select_order(order.id)
    summaries = []
    monkeypatch.setattr(panel, "confirm_document_summary", lambda summary: summaries.append(summary) or False)
    panel._confirm_before_creation(panel._document_creation_request({"excel", "pdf"}))

    assert "Hinweise zur E-Rechnung" in summaries[0]
    assert "PLZ und Ort" in summaries[0]
