"""Belegkarten nach Dolibarr-Muster (Plan Q2.2/Q2.3)."""

import os
from pathlib import Path

from getraenkeladen_tool.models import Customer, OpenItem, Product
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.order_service import create_order, create_order_delivery_order, create_order_invoice


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _invoice(session, tmp_path, payment_method="Überweisung"):
    customer = Customer(name="Cafe Karte", folder_path=str(tmp_path / "Kunden" / "Karte"), is_active=True,
                        payment_method=payment_method, address="Marktplatz 4\n85354 Freising")
    product = Product(name="Wasser 12x0,7", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(session, OrderCreate(order_number="AUF-K1", customer_id=customer.id, order_date="2026-07-01",
                                              delivery_date="2030-07-02",
                                              lines=[OrderLineCreate(product_id=product.id, quantity=2, deposit_cents=300)]))
    order_id = order.id
    delivery_note = create_order_delivery_order(session, order_id, "LS-K1")
    invoice = create_order_invoice(session, order_id, "RE-K1", delivery_fee_enabled=True, delivery_fee_cents=390)
    return order_id, delivery_note.id, invoice.id


def test_invoice_card_shows_amounts_payments_and_actions(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.cards.document_cards import InvoiceCard

    order_id, delivery_note_id, invoice_id = _invoice(session, tmp_path)
    card = InvoiceCard(session_factory=lambda: session)
    card.load(invoice_id)

    assert card.banner.title_label.text() == "Rechnung RE-K1"
    assert card.banner.status_pill.text() == "Offen"
    assert card.left_fields.value("Lieferdatum") == "02.07.2030"
    # Faelligkeit zaehlt ab dem Rechnungsdatum (heute), nicht ab dem Lieferdatum.
    from datetime import date, timedelta

    assert card.left_fields.value("Zahlbar bis") == (date.today() + timedelta(days=7)).strftime("%d.%m.%Y")
    assert card.right_fields.value("Gesamt") == "29,90 €"  # 2 x (10,00 + 3,00) + 3,90
    assert card.right_fields.value("Restbetrag") == "29,90 €"
    assert card.lines_table.rowCount() == 2  # Position + Lieferpauschale
    assert "Lieferschein LS-K1" in card.links_label.text() and "Bestellung AUF-K1" in card.links_label.text()
    assert card.action_bar.button("cancel").isEnabled()
    assert not card.action_bar.button("delete_payment").isEnabled()
    assert card.action_bar.button("delete_payment").toolTip() == "Es ist keine Zahlung erfasst."

    monkeypatch.setattr(card, "ask_payment", lambda number, remaining: (1000, "2026-07-05", "bar"))
    card.record_payment()
    assert card.banner.status_pill.text() == "Teilbezahlt"
    assert card.right_fields.value("Restbetrag") == "19,90 €"
    assert "05.07.2026 · 10,00 € · bar" in card.payments_label.text()
    assert not card.action_bar.button("cancel").isEnabled()
    assert card.action_bar.button("cancel").toolTip() == "Erst die erfassten Zahlungen löschen."
    assert "Zahlung erfasst" in card.history_label.text()

    monkeypatch.setattr(card, "confirm_mark_paid", lambda number, remaining: True)
    card.mark_paid()
    assert card.banner.status_pill.text() == "Bezahlt"
    assert not card.action_bar.button("payment").isEnabled()
    assert session.query(OpenItem).one().status == "bezahlt"


def test_invoice_card_cancel_creates_credit_note(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.cards.document_cards import InvoiceCard

    _order_id, _ln, invoice_id = _invoice(session, tmp_path)
    card = InvoiceCard(session_factory=lambda: session)
    card.load(invoice_id)
    monkeypatch.setattr(card, "ask_credit_note_number", lambda *args: "GS-K1")
    card.cancel_invoice()

    assert card.banner.status_pill.text() == "Storniert"
    assert card.left_fields.value("Storniert durch") == "Gutschrift GS-K1"
    assert not card.action_bar.button("cancel").isEnabled()


def test_missing_payment_method_is_highlighted(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.cards.document_cards import InvoiceCard

    _order_id, _ln, invoice_id = _invoice(session, tmp_path, payment_method=None)
    card = InvoiceCard(session_factory=lambda: session)
    card.load(invoice_id)
    assert card.left_fields.value_labels["Zahlart"].property("tone") == "warning"


def test_delivery_note_card_return_state(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.cards.document_cards import DeliveryNoteCard

    _order_id, delivery_note_id, _invoice_id = _invoice(session, tmp_path)
    card = DeliveryNoteCard(session_factory=lambda: session)
    card.load(delivery_note_id)
    assert card.banner.status_pill.text() == "Berechnet"
    assert card.left_fields.value("Rechnung") == "RE-K1"
    assert not card.action_bar.button("return").isEnabled()
    assert "RE-K1" in card.action_bar.button("return").toolTip()


def test_main_window_opens_invoice_card_from_list_and_back(tmp_path):
    _app()
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import bootstrap_database, create_session_factory
    from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow

    config = AppConfig(base_dir=tmp_path / "app")
    bootstrap_database(config)
    factory = create_session_factory(config)
    db = factory()
    _order_id, _ln, invoice_id = _invoice(db, tmp_path)
    db.close()
    window = MainWindow(session_factory=factory, config=config)
    window.navigation.setCurrentRow(MAIN_TABS.index("Rechnungen"))
    panel = window.open_items_panel
    panel.refresh_open_items()
    panel.open_items_table.selectRow(0)
    panel.open_selected_invoice()

    assert window.invoices_workspace.currentWidget() is window.invoice_card
    assert window.invoice_card.current_id == invoice_id
    assert window.invoice_card.banner.position_label.text() == "1 von 1"
    window.invoice_card.banner.back_button.click()
    assert window.invoices_workspace.currentWidget() is panel


def test_order_card_flow_view_edit_save_back(tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import bootstrap_database, create_session_factory
    from getraenkeladen_tool.ui.main_window import MainWindow

    config = AppConfig(base_dir=tmp_path / "app")
    bootstrap_database(config)
    factory = create_session_factory(config)
    db = factory()
    customer = Customer(name="Cafe Ablauf", folder_path=str(tmp_path / "A"), is_active=True, payment_method="SEPA")
    product = Product(name="Saft", unit="Kiste", standard_price_cents=900, is_active=True)
    db.add_all([customer, product])
    db.commit()
    order = create_order(db, OrderCreate(order_number="AUF-F1", customer_id=customer.id, order_date="2030-07-01",
                                         delivery_date="2030-07-02",
                                         lines=[OrderLineCreate(product_id=product.id, quantity=2, deposit_cents=310)]))
    order_id = order.id
    db.close()

    window = MainWindow(session_factory=factory, config=config)
    window.open_order_for_id(order_id)
    card = window.order_card
    assert window.orders_workspace.currentWidget() is card
    assert card.banner.title_label.text() == "Bestellung AUF-F1"
    assert card.banner.status_pill.text() == "Bestellt"
    assert card.right_fields.value("Gesamt (ohne Lieferpauschale)") == "24,20 €"
    assert card.action_bar.button("edit").isEnabled()

    card.action_bar.button("edit").click()
    assert window.orders_workspace.currentWidget() is window.order_panel
    assert window.order_panel.current_order_id == order_id

    window.order_panel.back_button.click()
    assert window.orders_workspace.currentWidget() is card

    # Nach der Rechnung: Ändern gesperrt mit Grund
    db = factory()
    create_order_invoice(db, order_id, "RE-F1")
    db.close()
    card.reload()
    assert card.banner.status_pill.text() == "Berechnet"
    assert not card.action_bar.button("edit").isEnabled()
    assert "Stornierung" in card.action_bar.button("edit").toolTip()
    assert "Rechnung RE-F1" in card.links_label.text()


def test_invoice_card_asks_before_recording_an_overpayment(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.cards.document_cards import InvoiceCard

    _order_id, _delivery_note_id, invoice_id = _invoice(session, tmp_path)
    card = InvoiceCard(session_factory=lambda: session)
    card.load(invoice_id)
    monkeypatch.setattr(card, "ask_payment", lambda number, remaining: (5000, "2026-07-05", None))
    questions = []
    monkeypatch.setattr(card, "confirm_overpayment", lambda over, remaining: questions.append((over, remaining)) or False)

    card.record_payment()
    assert questions == [(2010, 2990)]
    assert card.banner.status_pill.text() == "Offen"

    monkeypatch.setattr(card, "confirm_overpayment", lambda over, remaining: True)
    card.record_payment()
    assert card.banner.status_pill.text() == "Bezahlt"


def test_invoice_card_shows_vat_per_rate_like_pdf_and_e_invoice(session, tmp_path):
    _app()
    from getraenkeladen_tool.kern.regeln.beleg import BelegParameter, Position, berechne_beleg
    from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem
    from getraenkeladen_tool.services.document_service import create_document
    from getraenkeladen_tool.ui.cards.document_cards import InvoiceCard

    customer = Customer(name="Cafe Milch", folder_path=str(tmp_path / "Kunden" / "Milch"), is_active=True)
    session.add(customer)
    session.commit()
    invoice = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-M1",
            delivery_date="2026-10-01",
            line_items=[
                DocumentLineItem(name="Wasser", quantity=2, unit_price_cents=1000, deposit_cents=300),
                DocumentLineItem(name="H-Milch", quantity=1, unit_price_cents=2150, vat_rate_percent=7.0),
            ],
        ),
        assets={"excel"},
    )
    beleg = berechne_beleg(
        [Position("Wasser", 2, 1000, 300, 0.19), Position("H-Milch", 1, 2150, 0, 0.07)], [], BelegParameter()
    )
    card = InvoiceCard(session_factory=lambda: session)
    card.load(invoice.id)

    def euro(cents: int) -> str:
        return f"{cents / 100:.2f}".replace(".", ",") + " €"

    assert card.right_fields.value("Netto") == euro(beleg.netto_cents)
    gruppen = {round(g.mwst_satz * 100): g for g in beleg.mwst_gruppen}
    assert card.right_fields.value("MwSt. 19 %") == euro(gruppen[19].mwst_cents)
    assert card.right_fields.value("MwSt. 7 %") == euro(gruppen[7].mwst_cents)
