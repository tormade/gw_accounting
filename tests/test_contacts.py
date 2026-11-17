"""Anruf erledigt, Kontaktverlauf, Wiedervorlage aus dem Rhythmus (Plan R3.1, Odoo O1).

In der Lieferkunden-Liste gilt bei allen Kunden: naechster Kontakt = letzte
Lieferung + Rhythmus (Wochen). Das Programm schreibt die Wiedervorlage jetzt
genauso fort - nach einem Anruf und bei jeder neuen Bestellung.
"""

import os
from datetime import date

from getraenkeladen_tool.kern.regeln.wiedervorlage import (
    ERGEBNISSE,
    kontakt_nach_lieferung,
    naechster_kontakt,
    naechster_werktag,
)
from getraenkeladen_tool.models import Customer, Product
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.contact_service import list_contacts, record_contact, suggest_next_contact
from getraenkeladen_tool.services.order_service import create_order, update_order


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_kernregel_naechster_kontakt():
    montag = date(2026, 10, 12)
    assert naechster_kontakt("bestellt", montag, 4) == date(2026, 11, 9)
    assert naechster_kontakt("kein_bedarf", montag, 2) == date(2026, 10, 26)
    assert naechster_kontakt("nicht_erreicht", montag, 4) == date(2026, 10, 13)
    # Samstag ist Buerotag (8.30-12.30), Sonntag nicht.
    assert naechster_werktag(date(2026, 10, 16)) == date(2026, 10, 17)
    assert naechster_werktag(date(2026, 10, 17)) == date(2026, 10, 19)
    assert kontakt_nach_lieferung(date(2026, 9, 1), 4) == date(2026, 9, 29)
    assert set(ERGEBNISSE) == {"bestellt", "kein_bedarf", "nicht_erreicht", "rueckruf"}


def _customer(session, tmp_path, rhythm=4):
    customer = Customer(
        name="Cafe Nord",
        folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        is_active=True,
        rhythm_weeks=rhythm,
        next_contact_date="2026-10-12",
    )
    session.add(customer)
    session.commit()
    return customer


def test_record_contact_logs_and_moves_the_next_contact(session, tmp_path):
    customer = _customer(session, tmp_path)
    contact = record_contact(session, customer.id, "kein_bedarf", note="hat noch genug", today=date(2026, 10, 12))

    session.refresh(customer)
    assert customer.next_contact_date == "2026-11-09"
    assert contact.next_contact_date == "2026-11-09"
    entries = list_contacts(session, customer.id)
    assert [(entry.contact_date, entry.result, entry.note) for entry in entries] == [
        ("2026-10-12", "kein_bedarf", "hat noch genug")
    ]


def test_chosen_date_wins_and_default_rhythm_applies_without_own_rhythm(session, tmp_path):
    customer = _customer(session, tmp_path, rhythm=None)
    assert suggest_next_contact(session, customer.id, "bestellt", today=date(2026, 10, 12)) == "2026-11-09"
    record_contact(session, customer.id, "rueckruf", next_contact_date="2026-10-20", today=date(2026, 10, 12))
    session.refresh(customer)
    assert customer.next_contact_date == "2026-10-20"


def test_new_order_moves_the_follow_up_like_the_excel_list(session, tmp_path):
    customer = _customer(session, tmp_path, rhythm=3)
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add(product)
    session.commit()
    order = create_order(
        session,
        OrderCreate(order_number="AUF-1", customer_id=customer.id, order_date="2026-10-12",
                    delivery_date="2026-10-14", lines=[OrderLineCreate(product_id=product.id, quantity=1)]),
    )
    session.refresh(customer)
    assert customer.next_contact_date == "2026-11-04"  # 14.10. + 3 Wochen
    assert customer.last_delivery_date == "2026-10-14"

    update_order(
        session,
        order.id,
        OrderCreate(order_number="AUF-1", customer_id=customer.id, order_date="2026-10-12",
                    delivery_date="2026-10-16", lines=[OrderLineCreate(product_id=product.id, quantity=1)]),
    )
    session.refresh(customer)
    assert customer.next_contact_date == "2026-11-06"


def test_call_done_dialog_from_the_overview(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.work_start_panel import WorkStartPanel

    customer = _customer(session, tmp_path)
    customer.next_contact_date = date.today().isoformat()
    session.commit()
    customer_id = customer.id
    panel = WorkStartPanel(session_factory=lambda: session)
    panel.refresh()
    assert panel.today_contacts_table.rowCount() == 1
    panel.today_contacts_table.selectRow(0)
    monkeypatch.setattr(panel, "ask_contact_result", lambda name, suggest: ("nicht_erreicht", None, "Mailbox"))

    panel.call_done()

    session.expire_all()
    assert session.get(Customer, customer_id).next_contact_date == naechster_werktag(date.today()).isoformat()
    assert list_contacts(session, customer_id)[0].note == "Mailbox"
    assert panel.today_contacts_table.rowCount() == 0


def _wait_until(predicate, timeout=5.0):
    import time

    from PySide6.QtWidgets import QApplication

    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


def test_customer_card_shows_follow_up_and_contact_history(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.customer_folder_panel import CustomerFolderPanel

    customer = _customer(session, tmp_path, rhythm=4)
    customer_id = customer.id
    record_contact(session, customer_id, "kein_bedarf", note="hat noch genug", today=date(2026, 10, 12))
    panel = CustomerFolderPanel(session_factory=lambda: session)
    panel.customer_select.select_value(customer_id)
    assert _wait_until(lambda: panel.contacts_table.rowCount() == 1)

    assert panel.customer_follow_up_label.text() == "09.11.2026 · alle 4 Wochen"
    assert panel.contacts_table.item(0, 1).text() == "Kein Bedarf"
    assert panel.contacts_table.item(0, 2).text() == "hat noch genug"

    monkeypatch.setattr(panel, "ask_contact_result", lambda name, suggest: ("rueckruf", "2026-11-02", "nach Urlaub"))
    panel.call_done()
    assert _wait_until(lambda: panel.contacts_table.rowCount() == 2)
    assert panel.customer_follow_up_label.text().startswith("02.11.2026")


def test_order_hint_is_shown_when_taking_an_order(session, tmp_path):
    # Odoo sale_warn_msg: Hinweis am Kunden erscheint bei jeder neuen Bestellung.
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = _customer(session, tmp_path)
    customer.order_hint = "Nur vormittags liefern, Leergut immer mitnehmen"
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add(product)
    session.commit()
    panel = OrderPanel(session_factory=lambda: session)
    panel.refresh_master_data()
    panel.open_new_order_for_customer(customer.id)

    assert not panel.order_hint_band.isHidden()
    assert "Nur vormittags" in panel.order_hint_band.text()


def test_customer_page_hides_empty_details_until_a_customer_is_chosen(session, tmp_path):
    """Pruefung 2026-11-14: vor der Auswahl standen acht Striche und eine leere Tabelle da."""
    _app()
    from getraenkeladen_tool.ui.customer_folder_panel import CustomerFolderPanel

    customer = _customer(session, tmp_path, rhythm=4)
    record_contact(session, customer.id, "kein_bedarf", today=date(2026, 10, 12))
    panel = CustomerFolderPanel(session_factory=lambda: session)

    assert panel.fields_section.isHidden() and panel.tabs_section.isHidden()

    panel.customer_select.select_value(customer.id)
    assert _wait_until(lambda: panel.contacts_table.rowCount() == 1)
    assert not panel.fields_section.isHidden() and not panel.tabs_section.isHidden()

    panel.customer_select.clear_selection()
    panel.load_selected_customer()
    assert panel.fields_section.isHidden() and panel.tabs_section.isHidden()
