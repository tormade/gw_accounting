"""Tests fuer die Detail-Verbesserungen aus Christianes Feedback-Mails vom 30.11.2026
(Original-Beispiele Pauli, WISAG, Scott Sports, Acrelec)."""

from email import policy
from email.parser import BytesParser
from pathlib import Path

from openpyxl import Workbook
from pypdf import PdfReader
from PySide6.QtWidgets import QApplication

from getraenkeladen_tool.kern.regeln.kunde import lieferschein_kontaktzeile, sieht_nach_gewerbe_aus
from getraenkeladen_tool.kern.regeln.rechnungsmail import rechnungsmail_empfaenger
from getraenkeladen_tool.models import Customer, MasterDataChange
from getraenkeladen_tool.schemas import CustomerCreate, OrderCreate, OrderLineCreate, ProductCreate
from getraenkeladen_tool.services.customer_service import create_customer, preise_netto_uebernehmen
from getraenkeladen_tool.services.master_data_import_service import import_master_data
from getraenkeladen_tool.services.order_service import (
    create_order,
    create_order_delivery_order,
    create_order_invoice,
)
from getraenkeladen_tool.services.pdf_service import EIGENTUMSVORBEHALT, build_document_pdf
from getraenkeladen_tool.services.product_service import create_product
from getraenkeladen_tool.services.rechnungsmail_service import rechnungsmail_entwurf
from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel
from getraenkeladen_tool.ui.order_panel import OrderPanel


def _app():
    return QApplication.instance() or QApplication([])


def test_gewerbe_heuristic_and_preise_netto_saved_from_order_panel(session, tmp_path: Path, monkeypatch):
    assert sieht_nach_gewerbe_aus("WISAG Produktionsservice GmbH")
    assert sieht_nach_gewerbe_aus("Scott Sports AG")
    assert not sieht_nach_gewerbe_aus("Frau Pauli")

    wasser = create_product(
        session, ProductCreate(name="Wasser 12x0,7", unit="Kiste", standard_price_cents=1190, default_deposit_cents=310)
    )
    firma = create_customer(
        session,
        CustomerCreate(
            name="Acrelec GmbH",
            folder_path=str(tmp_path / "Acrelec"),
            address="Einsteinstr. 12, 85716 Unterschleißheim",
            payment_method="Überweisung",
            prices_net=False,
        ),
    )

    _app()
    panel = OrderPanel(session_factory=lambda: session)
    panel.customer_select.select_value(firma.id)
    assert not panel.prices_net_checkbox.isChecked()
    assert "Firmenkunde" in panel.prices_net_hint.text()

    panel.product_select.select_value(wasser.id)
    panel.quantity.setValue(2)
    panel.add_order_line()
    brutto_label = panel.order_total_label.text()
    panel.prices_net_checkbox.setChecked(True)
    netto_label = panel.order_total_label.text()
    assert brutto_label != netto_label
    assert "Netto" in panel.order_breakdown_label.text()

    panel.order_number.setText("AUF-B2B-1")
    monkeypatch.setattr(panel, "confirm_automation_warnings", lambda _w: True)
    assert panel.save_order() is True

    reloaded = session.get(Customer, firma.id)
    assert reloaded is not None and reloaded.prices_net is True
    changes = (
        session.query(MasterDataChange)
        .filter(
            MasterDataChange.entity_type == "customer",
            MasterDataChange.entity_id == firma.id,
            MasterDataChange.field_name == "prices_net",
        )
        .all()
    )
    assert len(changes) == 1 and changes[0].source == "Bestellung"


def test_delivery_note_prints_contact_phone_eigentum_and_return_quantity(session, tmp_path: Path):
    assert lieferschein_kontaktzeile("Frau Kolb", "089 693393-416") == "Frau Kolb · 089 693393-416"

    wasser = create_product(
        session, ProductCreate(name="Wasser", unit="Kiste", standard_price_cents=1000, default_deposit_cents=310)
    )
    wisag = create_customer(
        session,
        CustomerCreate(
            name="WISAG Produktionsservice GmbH",
            folder_path=str(tmp_path / "WISAG"),
            address="Mittenheimer Str. 68, 85764 Oberschleißheim",
            contact_name="Frau Kolb",
            phone="089 693393-416",
            payment_method="Überweisung",
        ),
    )
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-WISAG-1",
            customer_id=wisag.id,
            order_date="2026-12-10",
            delivery_date="2026-12-10",
            lines=[OrderLineCreate(product_id=wasser.id, quantity=2, deposit_cents=310)],
        ),
    )
    ls = create_order_delivery_order(
        session,
        order.id,
        "LS-WISAG-1",
        delivery_fee_enabled=True,
        delivery_fee_cents=590,
        assets={"pdf"},
    )
    reader = PdfReader(ls.pdf_path)
    assert len(reader.pages) == 1
    text = reader.pages[0].extract_text() or ""
    assert "Frau Kolb · 089 693393-416" in text
    assert "Lieferpauschale" in text
    assert EIGENTUMSVORBEHALT in text

    # Ueberweisungs-Rechnung zeigt Eigentumsvorbehalt + Gesamtanzahl zurueckgenommener Kisten
    inv_pdf = tmp_path / "inv.pdf"
    build_document_pdf(
        output_path=inv_pdf,
        document_title="Rechnung",
        customer_name="Scott Sports AG",
        document_number="RE-SCOTT-1",
        line_items=[{"name": "Wasser", "quantity": 6, "unit_price_cents": 1000, "deposit_cents": 310}],
        deposit_returns=[
            {"name": "Pfand 3,10", "quantity": 3, "deposit_cents": 310},
            {"name": "Pfand 4,50", "quantity": 2, "deposit_cents": 450},
        ],
        document_date="2026-12-10",
        footer_text="Bitte überweisen Sie den Rechnungsbetrag bis zum 17.12.2026.",
    )
    inv_text = (PdfReader(str(inv_pdf)).pages[0].extract_text() or "")
    assert EIGENTUMSVORBEHALT in inv_text
    assert "5" in inv_text and "Ihre Pfand Rückgabe" in inv_text


def test_barzahler_blank_totals_for_driver_like_pauli(session, tmp_path: Path):
    pauli_pdf = tmp_path / "pauli.pdf"
    build_document_pdf(
        output_path=pauli_pdf,
        document_title="Rechnung",
        customer_name="Frau Pauli",
        document_number="RE-PAULI-1",
        line_items=[{"name": "Augustiner Hell", "quantity": 2, "unit_price_cents": 2180, "deposit_cents": 342}],
        deposit_returns=[],
        document_date="2026-11-30",
        delivery_fee_enabled=True,
        delivery_fee_cents=590,
        footer_text="Rechnungsbetrag bar erhalten am 30.11.2026",
        summen_leer_fuer_fahrer=True,
    )
    text = PdfReader(str(pauli_pdf)).pages[0].extract_text() or ""
    assert "56,34 €" in text  # Ihr Lieferwert (2 * (21,80 + 3,42) + 5,90)
    assert "47,34 €" not in text  # Netto bleibt fuer den Fahrer leer!
    assert EIGENTUMSVORBEHALT not in text  # Barzahler hat keinen Eigentumsvorbehalt

    # Im InvoicePanel ist die Checkbox bei Bar-Kunden sichtbar, bei Ueberweisern nicht
    wasser = create_product(
        session, ProductCreate(name="Wasser", unit="Kiste", standard_price_cents=1000, default_deposit_cents=310)
    )
    bar_kunde = create_customer(
        session, CustomerCreate(name="Frau Pauli", folder_path=str(tmp_path / "Pauli"), payment_method="Bar")
    )
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-PAULI",
            customer_id=bar_kunde.id,
            order_date="2026-11-30",
            delivery_date="2026-11-30",
            lines=[OrderLineCreate(product_id=wasser.id, quantity=2, deposit_cents=310)],
        ),
    )
    _app()
    panel = InvoicePanel(session_factory=lambda: session)
    panel.select_order(order.id)
    assert not panel.blank_totals_for_driver_checkbox.isHidden()
    assert not panel.blank_totals_for_driver_checkbox.isChecked()


def test_multiple_invoice_emails_supported(session, tmp_path: Path):
    assert (
        rechnungsmail_empfaenger("verwaltung@acrelec.de; patrick.garner@acrelec.com", None)
        == "verwaltung@acrelec.de, patrick.garner@acrelec.com"
    )
    assert (
        rechnungsmail_empfaenger("a@x.de, A@X.DE; b@y.de", None)
        == "a@x.de, b@y.de"
    )

    wasser = create_product(
        session, ProductCreate(name="Wasser", unit="Kiste", standard_price_cents=1000, default_deposit_cents=0)
    )
    acrelec = create_customer(
        session,
        CustomerCreate(
            name="Acrelec GmbH",
            folder_path=str(tmp_path / "Acrelec"),
            payment_method="Überweisung",
            invoice_email="verwaltung@acrelec.de; patrick.garner@acrelec.com",
        ),
    )
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-ACR",
            customer_id=acrelec.id,
            order_date="2026-12-10",
            delivery_date="2026-12-10",
            lines=[OrderLineCreate(product_id=wasser.id, quantity=1)],
        ),
    )
    invoice = create_order_invoice(session, order.id, "RE-ACR-1", assets={"pdf"})
    eml_path = rechnungsmail_entwurf(session, invoice.id, ziel_ordner=tmp_path / "mails")
    eml = BytesParser(policy=policy.default).parsebytes(eml_path.read_bytes())
    assert "verwaltung@acrelec.de" in eml["To"]
    assert "patrick.garner@acrelec.com" in eml["To"]


def test_master_list_import_reads_new_trailing_columns_without_clobbering(session, tmp_path: Path):
    article_file = tmp_path / "Artikel.xlsx"
    wb_a = Workbook()
    ws_a = wb_a.active
    ws_a.append(["Artikel", "Einheit", "Liefer Preis", "Pfand"])
    ws_a.append(["Wasser", "Kiste", 10.0, 3.1])
    wb_a.save(article_file)

    customer_file = tmp_path / "Lieferkunden.xlsx"
    wb_c = Workbook()
    ws_c = wb_c.active
    ws_c.append(
        [
            "Name",
            "Straße",
            "Hausnummer",
            "PLZ",
            "Ort",
            "Lieferadresse",
            "Firmenbezeichnung",
            "Preise netto",
            "Keine Lieferpauschale",
            "Stockwerkszuschlag",
            "Kostenstelle",
        ]
    )
    ws_c.append(
        [
            "Acrelec GmbH",
            "Einsteinstr.",
            "12",
            "85716",
            "Unterschleißheim",
            "Gutenbergstr. 5, 85716 Unterschleißheim",
            "Acrelec Deutschland GmbH",
            "ja",
            "x",
            "2,50",
            "KST-4711",
        ]
    )
    wb_c.save(customer_file)

    res = import_master_data(session, article_path=article_file, customer_path=customer_file)
    assert res.customers_created == 1
    c = session.query(Customer).filter_by(name="Acrelec GmbH").one()
    assert c.delivery_address == "Gutenbergstr. 5, 85716 Unterschleißheim"
    assert c.invoice_recipient_name == "Acrelec Deutschland GmbH"
    assert c.prices_net is True
    assert c.no_delivery_fee is True
    assert c.surcharge_cents == 250
    assert c.cost_center == "KST-4711"

    # Erneuter Import aus aelterer Liste ohne diese Spalten darf bestehende Werte NICHT loeschen!
    old_customer_file = tmp_path / "Lieferkunden_alt.xlsx"
    wb_old = Workbook()
    ws_old = wb_old.active
    ws_old.append(["Name", "Straße", "Hausnummer", "PLZ", "Ort"])
    ws_old.append(["Acrelec GmbH", "Einsteinstr.", "12", "85716", "Unterschleißheim"])
    wb_old.save(old_customer_file)

    import_master_data(session, article_path=article_file, customer_path=old_customer_file)
    session.refresh(c)
    assert c.prices_net is True
    assert c.no_delivery_fee is True
    assert c.delivery_address == "Gutenbergstr. 5, 85716 Unterschleißheim"
    assert c.surcharge_cents == 250
