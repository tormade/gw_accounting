"""Lieferanweisungen beim Lieferschein: sehen, aendern, in den Kundenstamm uebernehmen (01.12.2026).

Beim Erstellen eines Lieferscheins stehen die Lieferhinweise aus dem Kundenstamm
(fuer Fahrer, intern) und der Hinweis, der auf den Lieferschein gedruckt wird.
Beide lassen sich dort aendern; mit "Im Kundenstamm speichern" gelten die
Aenderungen auch fuer die naechsten Lieferungen.
"""

import os
from pathlib import Path

import pytest
from pypdf import PdfReader

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import bootstrap_database, create_session_factory
from getraenkeladen_tool.models import Customer, MasterDataChange
from getraenkeladen_tool.schemas import CustomerCreate, OrderCreate, OrderLineCreate, ProductCreate
from getraenkeladen_tool.services.customer_service import create_customer, lieferhinweise_uebernehmen
from getraenkeladen_tool.services.order_service import create_order
from getraenkeladen_tool.services.product_service import create_product


def _qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def factory(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    return create_session_factory(config)


def _kunde_mit_bestellung(session):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Gasthaus Zur Linde",
            folder_path="Kunden/Gasthaus Zur Linde",
            delivery_notes="Kellerabgang links",
            delivery_document_note="Nur vormittags",
        ),
    )
    product = create_product(session, ProductCreate(name="Tegernseer Hell 20x0,5", unit="Kiste", standard_price_cents=2180))
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-1",
            customer_id=customer.id,
            order_date="2026-12-01",
            delivery_date="2026-12-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=4, deposit_cents=310)],
        ),
    )
    return customer.id, order.id


# --- Dienst -------------------------------------------------------------------------


def test_uebernimmt_nur_geaenderte_felder_mit_protokoll(factory):
    session = factory()
    customer_id, _order_id = _kunde_mit_bestellung(session)

    changed = lieferhinweise_uebernehmen(session, customer_id, "Kellerabgang rechts", "Nur vormittags")

    assert changed == ["Lieferhinweise"]
    customer = session.get(Customer, customer_id)
    assert (customer.delivery_notes, customer.delivery_document_note) == ("Kellerabgang rechts", "Nur vormittags")
    log = session.query(MasterDataChange).filter_by(entity_id=customer_id, field_name="delivery_notes").one()
    assert (log.old_value, log.new_value, log.source) == ("Kellerabgang links", "Kellerabgang rechts", "Lieferschein")


def test_ohne_aenderung_nichts_tun(factory):
    session = factory()
    customer_id, _order_id = _kunde_mit_bestellung(session)
    before = session.query(MasterDataChange).count()

    assert lieferhinweise_uebernehmen(session, customer_id, " Kellerabgang links ", "Nur vormittags") == []
    assert session.query(MasterDataChange).count() == before


def test_leeres_feld_loescht_den_hinweis(factory):
    session = factory()
    customer_id, _order_id = _kunde_mit_bestellung(session)
    assert lieferhinweise_uebernehmen(session, customer_id, "Kellerabgang links", "  ") == ["Hinweis auf Lieferschein"]
    assert session.get(Customer, customer_id).delivery_document_note is None


# --- Belegfenster --------------------------------------------------------------------


def test_lieferschein_zeigt_beide_hinweise_aus_dem_kundenstamm(factory):
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    session = factory()
    _customer_id, order_id = _kunde_mit_bestellung(session)
    panel = DeliveryNotePanel(session_factory=factory)
    panel.select_order(order_id)

    assert panel.customer_delivery_notes.text() == "Kellerabgang links"
    assert panel.document_note.text() == "Nur vormittags"
    assert panel.save_notes_to_customer.isChecked()
    assert not panel.customer_notes_box.isHidden()


def test_rechnung_zeigt_keine_lieferhinweise():
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel

    panel = InvoicePanel(session_factory=None)
    assert panel.customer_notes_box.isHidden()


def test_geaenderte_hinweise_landen_auf_lieferschein_und_im_kundenstamm(factory):
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    session = factory()
    customer_id, order_id = _kunde_mit_bestellung(session)
    panel = DeliveryNotePanel(session_factory=factory)
    panel.select_order(order_id)
    panel.document_number.setText("LS-1")
    panel.customer_delivery_notes.setText("Kellerabgang rechts, Schlüssel beim Wirt")
    panel.document_note.setText("Nur vormittags bis 11 Uhr")

    request = panel._document_creation_request({"pdf"})
    assert request.save_notes_to_customer is True
    document = DeliveryNotePanel._create_document_for_order(session, request)

    session.expire_all()
    customer = session.get(Customer, customer_id)
    assert customer.delivery_notes == "Kellerabgang rechts, Schlüssel beim Wirt"
    assert customer.delivery_document_note == "Nur vormittags bis 11 Uhr"
    assert document.delivery_comment == "Nur vormittags bis 11 Uhr"


def test_ohne_haken_nur_dieser_lieferschein(factory):
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    session = factory()
    customer_id, order_id = _kunde_mit_bestellung(session)
    panel = DeliveryNotePanel(session_factory=factory)
    panel.select_order(order_id)
    panel.document_number.setText("LS-2")
    panel.document_note.setText("Heute ausnahmsweise ab 14 Uhr")
    panel.save_notes_to_customer.setChecked(False)

    document = DeliveryNotePanel._create_document_for_order(session, panel._document_creation_request({"pdf"}))

    session.expire_all()
    assert session.get(Customer, customer_id).delivery_document_note == "Nur vormittags"
    assert document.delivery_comment == "Heute ausnahmsweise ab 14 Uhr"


def test_gedruckter_hinweis_steht_im_pdf(factory):
    _qt()
    from getraenkeladen_tool.services.belegausgabe_service import beleg_ausgeben
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    session = factory()
    _customer_id, order_id = _kunde_mit_bestellung(session)
    panel = DeliveryNotePanel(session_factory=factory)
    panel.select_order(order_id)
    panel.document_number.setText("LS-3")
    panel.document_note.setText("Nur vormittags bis 11 Uhr")
    document = DeliveryNotePanel._create_document_for_order(session, panel._document_creation_request({"pdf"}))
    beleg_ausgeben(session, document.id, "pdf")

    text = PdfReader(document.pdf_path).pages[0].extract_text()
    assert "Nur vormittags bis 11 Uhr" in text
    assert "Kellerabgang" not in text  # interne Lieferhinweise werden nicht gedruckt


def test_rueckfrage_nennt_die_aenderung_im_kundenstamm(factory, monkeypatch):
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    session = factory()
    _customer_id, order_id = _kunde_mit_bestellung(session)
    panel = DeliveryNotePanel(session_factory=factory)
    panel.select_order(order_id)
    panel.document_number.setText("LS-4")
    panel.customer_delivery_notes.setText("Kellerabgang rechts")
    shown = []
    monkeypatch.setattr(panel, "confirm_document_summary", lambda summary: shown.append(summary) or False)

    panel._confirm_before_creation(panel._document_creation_request({"pdf"}))
    assert "Im Kundenstamm wird geändert: Lieferhinweise" in shown[0]

    panel.save_notes_to_customer.setChecked(False)
    panel._confirm_before_creation(panel._document_creation_request({"pdf"}))
    assert "Kundenstamm" not in shown[1]


def test_kundenformular_zeigt_beide_hinweise_zusammen_und_klar_benannt():
    _qt()
    from PySide6.QtWidgets import QFormLayout

    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    panel = CustomerPanel(session_factory=None)
    layout, _role = None, None
    for form in panel.findChildren(QFormLayout):
        row, _ = form.getWidgetPosition(panel.delivery_notes)
        if row >= 0:
            layout = form
            break
    assert layout is not None
    notes_row, _ = layout.getWidgetPosition(panel.delivery_notes)
    document_row, _ = layout.getWidgetPosition(panel.delivery_document_note)
    assert document_row == notes_row + 1
    label = lambda widget: layout.labelForField(widget).text()  # noqa: E731
    assert label(panel.delivery_notes) == "Lieferhinweise (Fahrer, nicht gedruckt)"
    assert label(panel.delivery_document_note) == "Hinweis auf Lieferschein (gedruckt)"


# --- Uebernahme-Knopf "Auf Lieferschein drucken" (01.12.2026, Familie Wagner) -------


def test_knopf_kopiert_lieferhinweise_in_den_gedruckten_hinweis():
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    panel = DeliveryNotePanel(session_factory=None)
    panel.customer_delivery_notes.setText("Leergut steht in der Garage")
    panel.copy_notes_to_document_button.click()
    assert panel.document_note.text() == "Leergut steht in der Garage"

    panel.copy_notes_to_document_button.click()  # nicht doppelt
    assert panel.document_note.text() == "Leergut steht in der Garage"


def test_knopf_haengt_an_vorhandenen_hinweis_an():
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    panel = DeliveryNotePanel(session_factory=None)
    panel.document_note.setText("Nur vormittags")
    panel.customer_delivery_notes.setText("Leergut in der Garage")
    panel.copy_notes_to_document_button.click()
    assert panel.document_note.text() == "Nur vormittags, Leergut in der Garage"


def test_knopf_nur_aktiv_mit_lieferhinweis():
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    panel = DeliveryNotePanel(session_factory=None)
    assert not panel.copy_notes_to_document_button.isEnabled()
    panel.customer_delivery_notes.setText("Kellerabgang links")
    assert panel.copy_notes_to_document_button.isEnabled()
