"""Belege nehmen den zentralen Preis; die Rechnung uebernimmt den Lieferschein-Stand."""

import os

from getraenkeladen_tool.models import Customer, Product
from getraenkeladen_tool.schemas import DocumentLineItem, OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.order_service import (
    create_order,
    create_order_delivery_order,
    delivery_note_content,
    get_order,
    update_order,
)


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _order(session, tmp_path, *, quantity=5, override=False):
    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True)
    product = Product(name="Wasser 12x0,7", unit="Kiste", standard_price_cents=1299, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-700",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[
                OrderLineCreate(
                    product_id=product.id,
                    quantity=quantity,
                    unit_price_cents=1100 if override else None,
                    deposit_cents=330,
                    price_is_override=override,
                )
            ],
        ),
    )
    return order, product


def _table_rows(panel):
    rows = []
    for row in range(panel.lines_table.rowCount()):
        rows.append(
            (
                panel.lines_table.item(row, 0).text(),
                panel.lines_table.item(row, 1).text(),
                panel.lines_table.item(row, 2).text(),
            )
        )
    return rows


def test_delivery_note_panel_uses_current_central_price(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    order, product = _order(session, tmp_path)
    product.standard_price_cents = 1399
    session.commit()

    panel = DeliveryNotePanel(session_factory=lambda: session)
    panel.select_order(order.id)

    assert _table_rows(panel) == [("Wasser 12x0,7", "5", "13,99")]


def test_special_price_survives_central_price_change(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    order, product = _order(session, tmp_path, override=True)
    product.standard_price_cents = 1399
    session.commit()

    panel = DeliveryNotePanel(session_factory=lambda: session)
    panel.select_order(order.id)

    assert _table_rows(panel) == [("Wasser 12x0,7", "5", "11,00")]


def test_invoice_takes_corrected_quantities_from_delivery_note(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import ReturnInvoicePanel

    order, _product = _order(session, tmp_path, quantity=5)
    create_order_delivery_order(
        session,
        order.id,
        "LS-700",
        line_items=[DocumentLineItem(name="Wasser 12x0,7", quantity=4, unit_price_cents=1299, deposit_cents=330)],
        assets={"excel"},
    )

    panel = ReturnInvoicePanel(session_factory=lambda: session)
    asked = []
    monkeypatch.setattr(panel, "use_delivery_note_for_invoice", lambda number: asked.append(number) or True)
    panel.select_order(order.id)

    assert _table_rows(panel) == [("Wasser 12x0,7", "4", "12,99")]
    assert asked == ["LS-700"]
    assert "LS-700" in panel.status_label.text()


def test_invoice_can_take_order_when_it_was_corrected_after_the_delivery_note(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import ReturnInvoicePanel

    order, product = _order(session, tmp_path, quantity=5)
    create_order_delivery_order(session, order.id, "LS-701", assets={"excel"})
    stored = get_order(session, order.id)
    update_order(
        session,
        order.id,
        OrderCreate(
            order_number=stored.order_number,
            customer_id=stored.customer_id,
            order_date=stored.order_date,
            delivery_date=stored.delivery_date,
            status=stored.status,
            lines=[OrderLineCreate(product_id=product.id, quantity=3, deposit_cents=330)],
        ),
    )

    panel = ReturnInvoicePanel(session_factory=lambda: session)
    monkeypatch.setattr(panel, "use_delivery_note_for_invoice", lambda _number: False)
    panel.select_order(order.id)

    assert _table_rows(panel) == [("Wasser 12x0,7", "3", "12,99")]


def test_no_question_when_delivery_note_matches_order(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import ReturnInvoicePanel

    order, _product = _order(session, tmp_path, quantity=5)
    create_order_delivery_order(session, order.id, "LS-702", assets={"excel"})

    panel = ReturnInvoicePanel(session_factory=lambda: session)

    def fail(_number):
        raise AssertionError("Keine Rueckfrage erwartet")

    monkeypatch.setattr(panel, "use_delivery_note_for_invoice", fail)
    panel.select_order(order.id)

    assert _table_rows(panel) == [("Wasser 12x0,7", "5", "12,99")]


def test_delivery_note_content_is_none_without_delivery_note(session, tmp_path):
    order, _product = _order(session, tmp_path)
    assert delivery_note_content(session, order.id) is None


def test_invoice_copies_to_configured_datev_folder_not_working_directory(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel

    order, _product = _order(session, tmp_path)
    datev_dir = tmp_path / "datev_upload"
    panel = InvoicePanel(session_factory=lambda: session, datev_upload_dir=datev_dir)
    panel.select_order(order.id)
    panel.document_number.setText("RE-DATEV-1")

    request = panel._document_creation_request({"pdf", "excel"})
    from getraenkeladen_tool.models import Document
    from getraenkeladen_tool.ui.document_workflow_panel import _create_document_in_background

    # Belegausgabe: erst speichern, dann die Dateien (die erste Rechnungs-PDF geht an DATEV).
    result = _create_document_in_background(lambda: session, InvoicePanel._create_document_for_order, request)
    document = session.get(Document, result.document_id)

    assert request.datev_upload_dir == datev_dir
    assert document.datev_export_path is not None
    # DATEV-Monat = Monat des Rechnungsdatums (heute), nicht des Lieferdatums.
    from datetime import date

    assert str(datev_dir / date.today().isoformat()[:7]) in document.datev_export_path


def test_main_window_derives_datev_folder_from_config(tmp_path):
    _app()
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.ui.main_window import MainWindow

    window = MainWindow(session_factory=None, config=AppConfig(base_dir=tmp_path))

    assert window.datev_upload_dir() == tmp_path / "datev_upload"
    assert window.invoice_panel.datev_upload_dir == tmp_path / "datev_upload"


def test_invoice_without_payment_method_asks_before_creating(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel

    order, _product = _order(session, tmp_path)
    panel = InvoicePanel(session_factory=lambda: session)
    panel.select_order(order.id)
    panel.document_number.setText("RE-ZA-1")
    asked, started = [], []
    monkeypatch.setattr(panel, "confirm_missing_payment_method", lambda name: asked.append(name) or False)
    monkeypatch.setattr(panel, "_start_document_creation", lambda *args: started.append(args))

    panel.create_complete_document()

    assert asked == ["Cafe Nord"]
    assert started == []
    assert "Zahlart" in panel.status_label.text()


def test_invoice_with_payment_method_does_not_ask(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel

    order, _product = _order(session, tmp_path)
    order.customer.payment_method = "SEPA"
    session.commit()
    panel = InvoicePanel(session_factory=lambda: session)
    panel.select_order(order.id)
    panel.document_number.setText("RE-ZA-2")
    started = []

    def fail(_name):
        raise AssertionError("Keine Rueckfrage erwartet")

    monkeypatch.setattr(panel, "confirm_missing_payment_method", fail)
    monkeypatch.setattr(panel, "confirm_document_summary", lambda _summary: True)
    monkeypatch.setattr(panel, "_start_document_creation", lambda *args: started.append(args))

    panel.create_complete_document()

    assert len(started) == 1


def test_customer_view_highlights_missing_payment_method():
    _app()
    from types import SimpleNamespace

    from getraenkeladen_tool.ui.customer_folder_panel import CustomerFolderPanel

    panel = CustomerFolderPanel(session_factory=None)
    panel._show_payment_method("")
    # Q4.5: Beschriftung "Zahlart" steht links im Feldraster, rechts nur der Wert.
    assert panel.customer_payment_label.text().startswith("fehlt")
    assert panel.customer_payment_label.property("tone") == "warning"

    panel._show_payment_method("SEPA")
    assert panel.customer_payment_label.text() == "SEPA"
    assert panel.customer_payment_label.property("tone") == ""


def test_summary_is_shown_before_creating_and_can_cancel(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    order, _product = _order(session, tmp_path, quantity=2)
    panel = DeliveryNotePanel(session_factory=lambda: session)
    panel.select_order(order.id)
    panel.document_number.setText("LS-SUM-1")
    panel._set_delivery_fee_enabled(True)
    summaries, started = [], []
    monkeypatch.setattr(panel, "confirm_document_summary", lambda summary: summaries.append(summary) or False)
    monkeypatch.setattr(panel, "_start_document_creation", lambda *args: started.append(args))

    panel.create_complete_document()

    assert started == []
    assert "Lieferschein LS-SUM-1 für Cafe Nord" in summaries[0]
    assert "1 Positionen mit Menge" in summaries[0]
    assert "Lieferpauschale 5,90 €" in summaries[0]
    # 2 x (12,99 Preis + 3,30 Pfand) + 3,90 Pauschale
    assert "Gesamt: 38,48 €" in summaries[0]  # 5,90 statt 3,90 Pauschale
    assert "nicht erstellt" in panel.status_label.text()


def test_number_is_prefilled_and_deviation_only_hints(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    order, _product = _order(session, tmp_path)
    panel = DeliveryNotePanel(session_factory=lambda: session)
    panel.select_order(order.id)

    suggestion = panel.document_number.text()
    assert suggestion.startswith("LS-")
    assert panel.number_hint.isHidden() is True

    panel.document_number.setText("LS-EIGENE-7")
    assert panel.number_hint.isHidden() is False
    assert suggestion in panel.number_hint.text()
    assert panel._document_creation_request({"excel", "pdf"}).document_number == "LS-EIGENE-7"


def test_new_order_starts_with_suggested_number(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    order, _product = _order(session, tmp_path)
    panel = OrderPanel(session_factory=lambda: session)
    panel.open_new_order_for_customer(order.customer_id)

    assert panel.order_number.text() == "AUF-701"
    assert panel.order_number_hint.isHidden() is True
    panel.order_number.setText("2606196")
    assert panel.order_number_hint.isHidden() is False
