"""Automationen, Paket 2 "Tagesgeschaeft" (docs/verbesserungen-und-automationen-2026-10-17.md)."""

import os
from datetime import date, timedelta

from getraenkeladen_tool.kern.regeln.lieferpauschale import lieferpauschale_vorschlag, traeger
from getraenkeladen_tool.models import Customer, CustomerContact, Document, OpenItem, Product
from getraenkeladen_tool.schemas import DepositReturnCreate, OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.contact_service import list_contacts
from getraenkeladen_tool.services.daily_print_service import delivery_notes_for_day
from getraenkeladen_tool.services.order_service import create_order, create_order_delivery_order, update_order
from getraenkeladen_tool.services.report_service import list_contacts_due_until, record_payment
from getraenkeladen_tool.services.sammelabrechnung_service import sammel_abrechnen, sammel_vorschau
from getraenkeladen_tool.services.tagesabschluss_service import tagesabschluss

DAY = "2026-10-16"


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _customer(session, name, **fields):
    fields.setdefault("folder_path", f"Kunden/{name}")
    customer = Customer(name=name, is_active=True, **fields)
    session.add(customer)
    session.commit()
    return customer


def _product(session, name="Spezi", deposit=310):
    product = Product(name=name, unit="Kiste", standard_price_cents=1880, default_deposit_cents=deposit, is_active=True)
    session.add(product)
    session.commit()
    return product


def _order_with_note(session, customer, product, number, quantity=3, day=DAY, slot=None, returns=0):
    order = create_order(
        session,
        OrderCreate(
            order_number=f"AUF-{number}", customer_id=customer.id, order_date=day, delivery_date=day, delivery_slot=slot,
            lines=[OrderLineCreate(product_id=product.id, quantity=quantity, deposit_cents=product.default_deposit_cents)],
            deposit_returns=[DepositReturnCreate(name="Pfand 3,10 EUR", quantity=returns, deposit_cents=310)] if returns else [],
        ),
    )
    note = create_order_delivery_order(session, order.id, f"LS-{number}", assets=set())
    return order, note


# --- Anrufliste ---------------------------------------------------------------------------


def test_call_list_leaves_out_self_reporting_customers(session):
    _customer(session, "Ruft man an", next_contact_date="2026-10-17")
    _customer(session, "Meldet sich", next_contact_date="2026-10-17", self_reporting=True)
    _customer(session, "Abo", next_contact_date="2026-10-17", abo_active=True)
    names = [customer.name for customer in list_contacts_due_until(session, "2026-10-17", "2026-10-03")]
    assert names == ["Abo", "Ruft man an"]


def test_new_order_is_logged_as_contact_once(session):
    customer = _customer(session, "Cafe Nord", rhythm_weeks=4)
    product = _product(session)
    order = create_order(session, OrderCreate(order_number="AUF-1", customer_id=customer.id, order_date=DAY,
                                              delivery_date=DAY, lines=[OrderLineCreate(product_id=product.id, quantity=2)]))
    update_order(session, order.id, OrderCreate(order_number="AUF-1", customer_id=customer.id, order_date=DAY,
                                                delivery_date=DAY, lines=[OrderLineCreate(product_id=product.id, quantity=3)]))
    entries = list_contacts(session, customer.id)
    assert [(entry.result, entry.note) for entry in entries] == [("bestellt", "Bestellung AUF-1")]


def test_overview_prepares_an_order_for_the_selected_call(session, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.work_start_panel import WorkStartPanel

    customer = _customer(session, "Cafe Nord", next_contact_date=date.today().isoformat())
    _customer(session, "Abo-Kunde", next_contact_date=date.today().isoformat(), abo_active=True)
    panel = WorkStartPanel(session_factory=lambda: session)
    panel.refresh()
    names = [panel.today_contacts_table.item(row, 0).text() for row in range(panel.today_contacts_table.rowCount())]
    assert "Abo-Kunde (Abo)" in names
    requested = []
    panel.prepare_order_requested.connect(requested.append)
    panel.today_contacts_table.selectRow(names.index("Cafe Nord"))
    assert panel.prepare_order_button.isEnabled()
    panel.prepare_order_button.click()
    assert requested == [customer.id]


# --- Lieferpauschale ----------------------------------------------------------------------


def test_lieferpauschale_regel():
    assert traeger([(3, 310), (2, 330), (5, 0)]) == 5  # nur Positionen mit Pfand zaehlen
    assert lieferpauschale_vorschlag(5, 6) is True
    assert lieferpauschale_vorschlag(6, 6) is False


def test_document_dialog_suggests_the_delivery_fee_until_the_user_decides(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    customer = _customer(session, "Cafe Nord")
    product = _product(session)
    small = create_order(session, OrderCreate(order_number="AUF-1", customer_id=customer.id, order_date=DAY, delivery_date=DAY,
                                              lines=[OrderLineCreate(product_id=product.id, quantity=4, deposit_cents=310)]))
    big = create_order(session, OrderCreate(order_number="AUF-2", customer_id=customer.id, order_date=DAY, delivery_date=DAY,
                                            lines=[OrderLineCreate(product_id=product.id, quantity=8, deposit_cents=310)]))
    panel = DeliveryNotePanel(session_factory=lambda: session)
    panel.select_order(small.id)
    assert panel.delivery_fee_checkbox.isChecked()
    assert "4 Träger" in panel.delivery_fee_hint.text()
    panel.select_order(big.id)
    assert not panel.delivery_fee_checkbox.isChecked()
    assert "8 Träger" in panel.delivery_fee_hint.text()
    # Wer selbst entscheidet, wird nicht mehr ueberstimmt.
    panel.delivery_fee_checkbox.click()
    panel.update_total()
    assert panel.delivery_fee_checkbox.isChecked()


# --- Sammel-Abrechnung --------------------------------------------------------------------


def test_returns_as_delivered_are_billed_in_one_run(session):
    customer = _customer(session, "Cafe Nord", payment_method="Überweisung")
    other = _customer(session, "Baeckerei Sued")
    product = _product(session)
    order_a, note_a = _order_with_note(session, customer, product, "1", quantity=3, returns=2)
    order_b, note_b = _order_with_note(session, other, product, "2", quantity=1)
    order_c, note_c = _order_with_note(session, other, product, "3", quantity=2)
    # Nach dem Lieferschein geaendert -> einzeln abrechnen
    update_order(session, order_c.id, OrderCreate(order_number="AUF-3", customer_id=other.id, order_date=DAY,
                                                  delivery_date=DAY, lines=[OrderLineCreate(product_id=product.id, quantity=5, deposit_cents=310)]))

    preview = sammel_vorschau(session, [note_a.id, note_b.id, note_c.id])
    assert [(entry.delivery_note_number, entry.ok) for entry in preview] == [("LS-1", True), ("LS-2", True), ("LS-3", False)]
    assert "geändert" in preview[2].reason
    assert preview[1].hint == "Zahlart fehlt"

    invoices = sammel_abrechnen(session, preview, document_date="2026-10-17", assets=set())

    assert [invoice.document_number for invoice in invoices] == ["RE-2026-000001", "RE-2026-000002"]
    session.expire_all()
    invoice_a = session.get(Document, invoices[0].id)
    assert invoice_a.order_id == order_a.id and invoice_a.document_date == "2026-10-17"
    assert session.query(OpenItem).filter_by(document_id=invoice_a.id).one().amount_cents == 3 * (1880 + 310) - 2 * 310
    assert sammel_vorschau(session, [note_a.id])[0].ok is False  # schon abgerechnet


def test_delivery_note_list_bills_marked_returns(session, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.document_archive_panel import DocumentArchivePanel

    customer = _customer(session, "Cafe Nord", payment_method="Überweisung")
    product = _product(session)
    _order_with_note(session, customer, product, "1")
    _order_with_note(session, customer, product, "2")
    panel = DocumentArchivePanel(session_factory=lambda: session, document_type_filter="Lieferschein", page_title="Lieferscheine")
    panel.refresh_archive()
    panel.document_table.selectAll()
    shown = []
    monkeypatch.setattr(panel, "confirm_batch", lambda preview, document_date: shown.append(preview) or True)
    monkeypatch.setattr("getraenkeladen_tool.ui.document_archive_panel.get_auto_outputs", lambda session, document_type: set())

    panel.bill_returns_as_delivered()

    assert len(shown[0]) == 2
    assert session.query(Document).filter_by(document_type="Rechnung").count() == 2


# --- Ladeliste und Tagesabschluss ---------------------------------------------------------


def test_loading_order_follows_postcode_within_the_time_slot(session):
    product = _product(session)
    far = _customer(session, "A-Ferne", address="Hauptstr. 1, 85406 Zolling")
    near = _customer(session, "Z-Nahe", address="Bahnhofstr. 2, 85354 Freising")
    morning = _customer(session, "M-Morgens", address="Dorfweg 3, 85406 Zolling")
    _order_with_note(session, far, product, "1")
    _order_with_note(session, near, product, "2")
    _order_with_note(session, morning, product, "3", slot="vormittag")
    names = [note.customer_name or note.customer.name for note in delivery_notes_for_day(session, DAY)]
    assert names == ["M-Morgens", "Z-Nahe", "A-Ferne"]


def test_tagesabschluss_shows_return_invoice_and_payment(session):
    customer = _customer(session, "Cafe Nord", payment_method="Überweisung")
    product = _product(session)
    _order_with_note(session, customer, product, "1")
    _order, note_b = _order_with_note(session, customer, product, "2")
    invoices = sammel_abrechnen(session, sammel_vorschau(session, [note_b.id]), document_date=DAY, assets=set())
    open_item = session.query(OpenItem).filter_by(document_id=invoices[0].id).one()
    record_payment(session, open_item.id, open_item.amount_cents)

    rows = {row.delivery_note_number: row for row in tagesabschluss(session, DAY)}
    assert (rows["LS-1"].returned, rows["LS-1"].invoice_number, rows["LS-1"].paid) == (False, None, False)
    assert (rows["LS-2"].returned, rows["LS-2"].invoice_number, rows["LS-2"].paid) == (True, "RE-2026-000001", True)


def test_customer_form_saves_self_reporting_and_abo(session):
    _app()
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    customer = _customer(session, "Cafe Nord")
    customer_id = customer.id
    panel = CustomerPanel(session_factory=lambda: session)
    panel.load_customer_by_id(customer_id)
    panel.self_reporting.setChecked(True)
    panel.abo_active.setChecked(True)
    panel.save_customer()
    session.expire_all()
    saved = session.get(Customer, customer_id)
    assert saved.self_reporting and saved.abo_active


def test_open_returns_count_matches_the_list_after_an_invoice_was_cancelled(session):
    """Seitenleiste, Kachel und Liste muessen dieselbe Zahl zeigen (Pruefung 2026-11-15: 5 gegen 6).

    Eine stornierte Rechnung macht den Lieferschein wieder offen - der Zaehler hielt ihn fuer abgerechnet.
    """
    from getraenkeladen_tool.services.document_service import cancel_invoice
    from getraenkeladen_tool.services.report_service import list_open_delivery_returns
    from getraenkeladen_tool.services.workload_service import count_open_returns

    customer = _customer(session, "Cafe Nord", payment_method="Überweisung")
    product = _product(session)
    _order_with_note(session, customer, product, "1")
    _order_with_note(session, customer, product, "2")
    _order, billed_note = _order_with_note(session, customer, product, "3")
    invoice = sammel_abrechnen(session, sammel_vorschau(session, [billed_note.id]), document_date=DAY, assets=set())[0]
    assert count_open_returns(session) == len(list_open_delivery_returns(session)) == 2

    cancel_invoice(session, invoice.id, "GS-1", assets=set())

    assert count_open_returns(session) == len(list_open_delivery_returns(session)) == 3
