"""Abo-Bestellvorschlag (Dolibarr D14, Entscheidung E12): Vorschlag ja, Automatik nein.

Fuer Abo-Kunden mit faelliger Lieferung schlaegt das Programm die Bestellung mit den
letzten Mengen vor. Angelegt wird sie erst nach Bestaetigung - als offene Bestellung,
nie als Lieferschein oder Rechnung.
"""

from datetime import date

from getraenkeladen_tool.models import Customer, Document, Order, Product
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.abo_service import abo_bestellungen_anlegen, faellige_abo_vorschlaege
from getraenkeladen_tool.services.order_service import create_order, get_order
from getraenkeladen_tool.services.pruef_service import heute_zu_klaeren

TODAY = date(2026, 11, 16)


def _abo_customer(session, name="Hotel Abo", *, abo=True, due="2026-11-16", order_date="2026-11-02"):
    customer = Customer(name=name, folder_path=f"Kunden/{name}", abo_active=abo, rhythm_weeks=2,
                        opening_hours="vormittag")
    water = session.query(Product).filter_by(name="Wasser").one_or_none()
    if water is None:
        water = Product(name="Wasser", unit="Kiste", standard_price_cents=690, default_deposit_cents=330)
        session.add(water)
    session.add(customer)
    session.flush()
    create_order(
        session,
        OrderCreate(order_number=f"AUF-{customer.id}", customer_id=customer.id, order_date=order_date,
                    delivery_date=order_date, delivery_slot="nachmittag",
                    lines=[OrderLineCreate(product_id=water.id, product_name="Wasser", quantity=4,
                                           unit_price_cents=650, deposit_cents=330)]),
    )
    customer = session.get(Customer, customer.id)
    customer.next_contact_date = due
    # Die Vorlage ist geliefert und berechnet - sonst gaebe es schon eine offene Bestellung.
    session.query(Order).filter_by(customer_id=customer.id).one().status = "berechnet"
    session.commit()
    return customer.id


def test_due_abo_customers_get_a_suggestion_with_last_quantities_at_current_prices(session):
    customer_id = _abo_customer(session)
    _abo_customer(session, "Hotel Später", due="2026-11-30")
    _abo_customer(session, "Kein Abo", abo=False)

    vorschlaege = faellige_abo_vorschlaege(session, TODAY)

    assert [(v.customer_id, v.customer_name) for v in vorschlaege] == [(customer_id, "Hotel Abo")]
    vorschlag = vorschlaege[0]
    assert vorschlag.summary == "4 × Wasser"
    assert vorschlag.total_cents == 4 * (690 + 330)  # zentraler Preis 6,90 statt der alten 6,50
    assert (vorschlag.due_date, vorschlag.last_delivery_date) == ("2026-11-16", "2026-11-02")


def test_no_suggestion_while_an_order_is_still_open_or_without_a_previous_order(session):
    with_open_order = _abo_customer(session, "Schon bestellt")
    session.query(Order).filter_by(customer_id=with_open_order).one().status = "geplant"
    session.add(Customer(name="Neu ohne Vorbild", folder_path="Kunden/Neu", abo_active=True,
                         next_contact_date="2026-11-10"))
    session.commit()

    assert faellige_abo_vorschlaege(session, TODAY) == []


def test_creating_abo_orders_makes_open_orders_only_and_moves_the_follow_up(session):
    customer_id = _abo_customer(session)

    orders = abo_bestellungen_anlegen(session, [customer_id], "2026-11-17", TODAY)

    assert len(orders) == 1
    order = get_order(session, orders[0].id)
    assert (order.status, order.delivery_date, order.delivery_slot) == ("geplant", "2026-11-17", "nachmittag")
    assert [(line.product_name, line.quantity, line.unit_price_cents, line.deposit_cents) for line in order.lines] == [
        ("Wasser", 4, 690, 330)
    ]
    assert order.order_number != f"AUF-{customer_id}"
    # Keine Rechnung ohne Klick: Es entsteht kein Beleg.
    assert session.query(Document).count() == 0
    # Naechste Wiedervorlage = Lieferung + Rhythmus; der Kunde ist nicht mehr faellig.
    assert session.get(Customer, customer_id).next_contact_date == "2026-12-01"
    assert faellige_abo_vorschlaege(session, TODAY) == []


def test_archived_articles_are_left_out_and_named(session):
    customer_id = _abo_customer(session)
    session.query(Product).filter_by(name="Wasser").one().is_active = False
    session.commit()

    vorschlag = faellige_abo_vorschlaege(session, TODAY)[0]

    assert vorschlag.summary == "keine lieferbaren Artikel"
    assert vorschlag.skipped == ["Wasser"]
    assert abo_bestellungen_anlegen(session, [customer_id], "2026-11-17", TODAY) == []


def test_overview_names_due_abo_orders(session):
    _abo_customer(session)

    points = [point for point in heute_zu_klaeren(session, TODAY) if point.kind == "abo"]

    assert len(points) == 1
    assert points[0].title == "1 Abo-Bestellung vorbereiten"
    assert points[0].target == "abo"


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_dialog_lists_suggestions_and_returns_only_ticked_customers(session):
    from PySide6.QtCore import Qt

    from getraenkeladen_tool.ui.abo_dialog import AboOrdersDialog

    _app()
    first = _abo_customer(session, "Hotel Eins", due="2026-11-10")
    second = _abo_customer(session, "Hotel Zwei", due="2026-11-12")
    dialog = AboOrdersDialog(None, faellige_abo_vorschlaege(session, TODAY), "2026-11-17")

    assert dialog.table.rowCount() == 2
    assert dialog.selected_customer_ids() == [first, second]  # alle vorausgewaehlt
    assert dialog.table.item(0, 3).text() == "4 × Wasser"
    assert dialog.delivery_date.iso_date() == "2026-11-17"

    dialog.table.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    assert dialog.selected_customer_ids() == [second]
    assert dialog.create_button.isEnabled()
    dialog.table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
    assert not dialog.create_button.isEnabled()


def test_overview_point_opens_the_dialog_and_creates_the_confirmed_orders(session, monkeypatch):
    from getraenkeladen_tool.ui.main_window import MainWindow

    _app()
    customer_id = _abo_customer(session, due=date.today().isoformat())
    window = MainWindow(session_factory=lambda: session)
    try:
        seen: list[int] = []

        def fake_dialog(vorschlaege):
            seen.extend(v.customer_id for v in vorschlaege)
            return [customer_id], "2026-11-17"

        monkeypatch.setattr(window, "ask_abo_orders", fake_dialog)

        window.open_clarify_target("abo", -1)

        assert seen == [customer_id]
        new_orders = session.query(Order).filter_by(customer_id=customer_id, status="geplant").all()
        assert [order.delivery_date for order in new_orders] == ["2026-11-17"]

        # Abgebrochen: nichts wird angelegt.
        monkeypatch.setattr(window, "ask_abo_orders", lambda vorschlaege: None)
        window.open_clarify_target("abo", -1)
        assert session.query(Order).filter_by(customer_id=customer_id).count() == 2
    finally:
        window.close()
