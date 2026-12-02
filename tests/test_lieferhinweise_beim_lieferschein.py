"""Lieferhinweise beim Lieferschein: ein Feld, gedruckt, im Kundenstamm gepflegt (02.12.2026).

Frueher gab es "Lieferhinweise" (intern) und "Hinweis auf Lieferschein" (gedruckt).
Das war doppelt und verwirrend; die Bemerkungen der Lieferkunden-Liste sind
Hinweise fuer den Lieferschein. Jetzt gibt es nur noch "Lieferhinweise": vorbelegt
aus dem Kundenstamm, aenderbar, gedruckt, und mit Haken zurueck in den Kundenstamm.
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


def test_uebernimmt_geaenderte_lieferhinweise_mit_protokoll(factory):
    session = factory()
    customer_id, _order_id = _kunde_mit_bestellung(session)

    changed = lieferhinweise_uebernehmen(session, customer_id, "Kellerabgang rechts")

    assert changed == ["Lieferhinweise"]
    assert session.get(Customer, customer_id).delivery_notes == "Kellerabgang rechts"
    log = session.query(MasterDataChange).filter_by(entity_id=customer_id, field_name="delivery_notes").one()
    assert (log.old_value, log.new_value, log.source) == ("Kellerabgang links", "Kellerabgang rechts", "Lieferschein")


def test_ohne_aenderung_nichts_tun(factory):
    session = factory()
    customer_id, _order_id = _kunde_mit_bestellung(session)
    before = session.query(MasterDataChange).count()

    assert lieferhinweise_uebernehmen(session, customer_id, " Kellerabgang links ") == []
    assert session.query(MasterDataChange).count() == before


def test_leeres_feld_loescht_den_hinweis(factory):
    session = factory()
    customer_id, _order_id = _kunde_mit_bestellung(session)
    assert lieferhinweise_uebernehmen(session, customer_id, "  ") == ["Lieferhinweise"]
    assert session.get(Customer, customer_id).delivery_notes is None


# --- Belegfenster --------------------------------------------------------------------


def test_lieferschein_zeigt_nur_ein_feld_mit_den_lieferhinweisen(factory):
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    session = factory()
    _customer_id, order_id = _kunde_mit_bestellung(session)
    panel = DeliveryNotePanel(session_factory=factory)
    panel.select_order(order_id)

    assert panel.document_note.text() == "Kellerabgang links"
    assert panel.note_label == "Lieferhinweise (auf dem Lieferschein)"
    assert panel.save_notes_to_customer.isChecked()
    assert not hasattr(panel, "customer_delivery_notes")


def test_rechnung_bietet_kein_speichern_im_kundenstamm():
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel

    panel = InvoicePanel(session_factory=None)
    assert panel.save_notes_to_customer.isHidden()


def test_geaenderte_hinweise_landen_auf_lieferschein_und_im_kundenstamm(factory):
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    session = factory()
    customer_id, order_id = _kunde_mit_bestellung(session)
    panel = DeliveryNotePanel(session_factory=factory)
    panel.select_order(order_id)
    panel.document_number.setText("LS-1")
    panel.document_note.setText("Kellerabgang rechts, nur vormittags")

    request = panel._document_creation_request({"pdf"})
    assert request.save_notes_to_customer is True
    document = DeliveryNotePanel._create_document_for_order(session, request)

    session.expire_all()
    assert session.get(Customer, customer_id).delivery_notes == "Kellerabgang rechts, nur vormittags"
    assert document.delivery_comment == "Kellerabgang rechts, nur vormittags"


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
    assert session.get(Customer, customer_id).delivery_notes == "Kellerabgang links"
    assert document.delivery_comment == "Heute ausnahmsweise ab 14 Uhr"


def test_lieferhinweise_stehen_im_pdf(factory):
    _qt()
    from getraenkeladen_tool.services.belegausgabe_service import beleg_ausgeben
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    session = factory()
    _customer_id, order_id = _kunde_mit_bestellung(session)
    panel = DeliveryNotePanel(session_factory=factory)
    panel.select_order(order_id)
    panel.document_number.setText("LS-3")
    document = DeliveryNotePanel._create_document_for_order(session, panel._document_creation_request({"pdf"}))
    beleg_ausgeben(session, document.id, "pdf")

    assert "Kellerabgang links" in PdfReader(document.pdf_path).pages[0].extract_text()


def test_rueckfrage_nennt_die_aenderung_im_kundenstamm(factory, monkeypatch):
    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    session = factory()
    _customer_id, order_id = _kunde_mit_bestellung(session)
    panel = DeliveryNotePanel(session_factory=factory)
    panel.select_order(order_id)
    panel.document_number.setText("LS-4")
    panel.document_note.setText("Kellerabgang rechts")
    shown = []
    monkeypatch.setattr(panel, "confirm_document_summary", lambda summary: shown.append(summary) or False)

    panel._confirm_before_creation(panel._document_creation_request({"pdf"}))
    assert "Im Kundenstamm wird geändert: Lieferhinweise" in shown[0]

    panel.save_notes_to_customer.setChecked(False)
    panel._confirm_before_creation(panel._document_creation_request({"pdf"}))
    assert "Kundenstamm" not in shown[1]


def test_kundenformular_hat_nur_noch_ein_feld_lieferhinweise():
    _qt()
    from PySide6.QtWidgets import QFormLayout

    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    panel = CustomerPanel(session_factory=None)
    labels = [
        form.labelForField(panel.delivery_notes).text()
        for form in panel.findChildren(QFormLayout)
        if form.getWidgetPosition(panel.delivery_notes)[0] >= 0
    ]
    assert labels == ["Lieferhinweise (auf Lieferschein gedruckt)"]
    assert not hasattr(panel, "delivery_document_note")


# --- Zusammenlegen der alten Felder ---------------------------------------------------


def test_hinweise_zusammenfuegen_ohne_doppelte():
    from getraenkeladen_tool.kern.regeln.lieferanschrift import hinweise_zusammenfuegen

    assert hinweise_zusammenfuegen("Kellerabgang links", "Nur vormittags") == "Kellerabgang links, Nur vormittags"
    assert hinweise_zusammenfuegen("Nur vormittags", " nur vormittags ") == "Nur vormittags"
    assert hinweise_zusammenfuegen("Nur vormittags, Hof", "Hof") == "Nur vormittags, Hof"
    assert hinweise_zusammenfuegen(None, "  ") is None


def test_migration_legt_hinweis_auf_lieferschein_in_lieferhinweise(factory):
    from sqlalchemy import text

    from getraenkeladen_tool.migrations import migration_19_ein_feld_lieferhinweise

    session = factory()
    customer_id, _order_id = _kunde_mit_bestellung(session)
    session.execute(
        text("UPDATE customers SET delivery_document_note = 'Nur vormittags' WHERE id = :id"), {"id": customer_id}
    )
    session.commit()

    with session.get_bind().begin() as connection:
        migration_19_ein_feld_lieferhinweise(connection)

    session.expire_all()
    row = session.execute(
        text("SELECT delivery_notes, delivery_document_note FROM customers WHERE id = :id"), {"id": customer_id}
    ).one()
    assert tuple(row) == ("Kellerabgang links, Nur vormittags", None)
