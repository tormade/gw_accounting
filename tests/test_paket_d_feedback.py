"""Paket D aus Christianes Feedback vom 30.11.2026.

- Zuschlag je Lieferung (z. B. Stockwerk) als feste Angabe am Kunden.
- Zwischenueberschrift fuer einen zweiten Lieferort (Scott: "Showroom Parkring").
- "nicht lieferbar" neben der Summe.
- Rechnungen mit SEPA-Lastschrift zusaetzlich in einen SEPA-Ordner.
- Rechnung per Mail: Entwurf mit PDF-Anhang, gesendet wird von Hand.
"""

import email
from email import policy
from pathlib import Path

from pypdf import PdfReader

from getraenkeladen_tool.kern.regeln.rechnungsmail import rechnungsmail_empfaenger, rechnungsmail_text
from getraenkeladen_tool.schemas import CustomerCreate, DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.document_archive_service import regenerate_document_asset
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.rechnungsmail_service import rechnungsmail_entwurf
from getraenkeladen_tool.services.settings_service import set_sepa_folder


def _pdf_text(path) -> str:
    return "".join(page.extract_text() for page in PdfReader(path).pages)


def _kunde(session, tmp_path, **fields):
    return create_customer(
        session,
        CustomerCreate(
            name=fields.pop("name", "Scott Sports AG"),
            folder_path=str(tmp_path / "Kunden" / "Scott"),
            address="Zeppelinstrasse 22c, 85748 Garching-Hochbrück",
            **fields,
        ),
    )


def _beleg(session, customer, art="Rechnung", nummer="RE-D1", lines=None):
    return create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type=art,
            document_number=nummer,
            delivery_date="2026-11-30",
            line_items=lines
            or [
                DocumentLineItem(name="Adelh. naturell 12x0,75", quantity=6, unit_price_cents=925, deposit_cents=330),
                DocumentLineItem(name="Adelh. classic 12x0,75", quantity=0, unit_price_cents=925, deposit_cents=330, note="nicht lieferbar"),
                DocumentLineItem(name="Showroom Business Campus Parkring 28-32", quantity=0, unit_price_cents=0, is_heading=True),
                DocumentLineItem(name="Labert.Steph. classic 12x0,7", quantity=2, unit_price_cents=925, deposit_cents=450),
            ],
        ),
    )


# --- Zuschlag ----------------------------------------------------------------------


def test_kunde_speichert_zuschlag(session, tmp_path: Path):
    customer = _kunde(session, tmp_path, surcharge_label="Stockwerkszuschlag", surcharge_cents=200)
    assert (customer.surcharge_label, customer.surcharge_cents) == ("Stockwerkszuschlag", 200)


def test_belegfenster_schlaegt_den_zuschlag_einmal_vor():
    import os
    from types import SimpleNamespace

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    panel = DeliveryNotePanel(session_factory=None)
    customer = SimpleNamespace(surcharge_label="Stockwerkszuschlag", surcharge_cents=200)
    panel._apply_customer_surcharge(customer)
    panel._apply_customer_surcharge(customer)
    items = panel._line_items_from_table()
    assert [(item.name, item.quantity, item.unit_price_cents) for item in items] == [("Stockwerkszuschlag", 1, 200)]


# --- Ueberschrift und "nicht lieferbar" ---------------------------------------------


def test_ueberschrift_und_nicht_lieferbar_im_pdf(session, tmp_path: Path):
    invoice = _beleg(session, _kunde(session, tmp_path))
    text = _pdf_text(invoice.pdf_path)

    assert "Showroom Business Campus Parkring 28-32" in text
    assert "nicht lieferbar" in text
    # 6 x (9,25 + 3,30) + 2 x (9,25 + 4,50) = 75,30 + 27,50 = 102,80
    assert "102,80 €" in text

    kinds = {(line.line_type, line.note) for line in invoice.lines if line.line_type in {"heading", "position"}}
    assert ("heading", None) in kinds
    assert ("position", "nicht lieferbar") in kinds


def test_neu_erzeugt_behaelt_ueberschrift_und_vermerk(session, tmp_path: Path):
    invoice = _beleg(session, _kunde(session, tmp_path), nummer="RE-D2")
    Path(invoice.pdf_path).unlink()
    regenerate_document_asset(session, invoice.id, "pdf")
    text = _pdf_text(invoice.pdf_path)
    assert "Showroom Business Campus Parkring 28-32" in text
    assert "nicht lieferbar" in text


def test_rechnung_uebernimmt_ueberschrift_vom_lieferschein(session, tmp_path: Path):
    from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate, ProductCreate
    from getraenkeladen_tool.services.order_service import create_order, delivery_note_content
    from getraenkeladen_tool.services.product_service import create_product

    customer = _kunde(session, tmp_path, prices_net=True)
    product = create_product(session, ProductCreate(name="Adelh. naturell 12x0,75", unit="Kiste", standard_price_cents=1101))
    order = create_order(
        session,
        OrderCreate(
            order_number="B-D3",
            customer_id=customer.id,
            order_date="2026-11-30",
            delivery_date="2026-11-30",
            lines=[OrderLineCreate(product_id=product.id, quantity=6, deposit_cents=330)],
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            order_id=order.id,
            document_type="Lieferschein",
            document_number="LS-D3",
            delivery_date="2026-11-30",
            line_items=[
                DocumentLineItem(name="Adelh. naturell 12x0,75", quantity=6, unit_price_cents=1101, deposit_cents=330, product_id=product.id),
                DocumentLineItem(name="Showroom Parkring", quantity=0, unit_price_cents=0, is_heading=True),
            ],
        ),
    )
    content = delivery_note_content(session, order.id)
    assert [item.is_heading for item in content.line_items] == [False, True]
    # Netto-Lieferschein (9,25): zurueck auf den Bruttopreis, damit die Rechnung nicht doppelt umrechnet.
    assert content.line_items[0].unit_price_cents == 1101


# --- SEPA-Ordner ---------------------------------------------------------------------


def test_sepa_rechnung_landet_im_sepa_ordner(session, tmp_path: Path):
    sepa = tmp_path / "SEPA"
    set_sepa_folder(session, sepa)
    invoice = _beleg(session, _kunde(session, tmp_path, payment_method="SEPA-Lastschrift"), nummer="RE-D4")
    assert (sepa / "2026-11" / Path(invoice.pdf_path).name).exists()


def test_ueberweiser_rechnung_nicht_im_sepa_ordner(session, tmp_path: Path):
    sepa = tmp_path / "SEPA"
    set_sepa_folder(session, sepa)
    _beleg(session, _kunde(session, tmp_path, payment_method="Überweisung"), nummer="RE-D5")
    assert not sepa.exists()


# --- Rechnung per Mail ---------------------------------------------------------------


def test_empfaenger_rechnungsmail_vor_kontaktmail():
    assert rechnungsmail_empfaenger("verwaltung@acrelec.de", "patrick.garner@acrelec.com") == "verwaltung@acrelec.de"
    assert rechnungsmail_empfaenger(None, " info@kunde.de ") == "info@kunde.de"
    assert rechnungsmail_empfaenger("", "kein-at") is None


def test_mailtext_nennt_nummer_betrag_und_zahlungshinweis():
    text = rechnungsmail_text("Rechnung", "2611645", "30.11.2026", "63,50 €", "Bitte überweisen Sie bis 07.12.2026.", "Getränke Winklmeier")
    assert "Rechnung Nr. 2611645 vom 30.11.2026 über 63,50 €" in text
    assert "Bitte überweisen Sie bis 07.12.2026." in text
    assert text.endswith("Getränke Winklmeier")


def test_mail_entwurf_mit_pdf_anhang(session, tmp_path: Path):
    customer = _kunde(session, tmp_path, name="Acrelec GmbH", invoice_email="verwaltung@acrelec.de", payment_method="Überweisung")
    invoice = _beleg(session, customer, nummer="2611645")

    path = rechnungsmail_entwurf(session, invoice.id, ziel_ordner=tmp_path / "Mail")

    message = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    assert message["To"] == "verwaltung@acrelec.de"
    assert message["X-Unsent"] == "1"
    assert "2611645" in message["Subject"]
    attachments = list(message.iter_attachments())
    assert attachments[0].get_filename() == Path(invoice.pdf_path).name
    assert attachments[0].get_content() == Path(invoice.pdf_path).read_bytes()
    from getraenkeladen_tool.models import DocumentEvent

    events = session.query(DocumentEvent).filter_by(document_id=invoice.id, event="mail_entwurf").all()
    assert [event.detail for event in events] == ["verwaltung@acrelec.de"]


def test_mail_entwurf_ohne_adresse_meldet_das(session, tmp_path: Path):
    import pytest

    invoice = _beleg(session, _kunde(session, tmp_path), nummer="RE-D7")
    with pytest.raises(ValueError, match="keine Rechnungs- oder Kontakt-E-Mail"):
        rechnungsmail_entwurf(session, invoice.id, ziel_ordner=tmp_path / "Mail")


# --- "Nicht lieferbar" umkehrbar (01.12.2026) ---------------------------------------


def _panel_mit_zeile(menge=6):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    panel = DeliveryNotePanel(session_factory=None)
    panel._append_line("Adelh. naturell 12x0,75", menge, 925, 330)
    panel.lines_table.setCurrentCell(0, 0)
    return panel


def test_nicht_lieferbar_zweiter_klick_stellt_menge_wieder_her():
    panel = _panel_mit_zeile(6)

    panel.mark_selected_not_available()
    item = panel._line_items_from_table()[0]
    assert (item.quantity, item.note) == (0, "nicht lieferbar")
    assert panel.not_available_button.text() == "Wieder lieferbar"

    panel.mark_selected_not_available()
    item = panel._line_items_from_table()[0]
    assert (item.quantity, item.note) == (6, None)
    assert panel.not_available_button.text() == "Nicht lieferbar"


def test_knopf_folgt_der_markierten_zeile():
    panel = _panel_mit_zeile(6)
    panel._append_line("Coca Cola 20x0,5 Glas", 2, 2480, 450)
    panel.mark_selected_not_available()

    panel.lines_table.setCurrentCell(1, 0)
    assert panel.not_available_button.text() == "Nicht lieferbar"
    panel.lines_table.setCurrentCell(0, 0)
    assert panel.not_available_button.text() == "Wieder lieferbar"


def test_von_hand_eingetragener_vermerk_wird_ohne_alte_menge_nur_geloescht():
    from PySide6.QtWidgets import QTableWidgetItem

    panel = _panel_mit_zeile(0)
    panel.lines_table.setItem(0, 5, QTableWidgetItem("nicht lieferbar"))

    panel.mark_selected_not_available()
    item = panel._line_items_from_table()[0]
    assert (item.quantity, item.note) == (0, None)
