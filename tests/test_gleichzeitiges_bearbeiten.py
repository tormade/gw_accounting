"""Zwei PCs bearbeiten denselben Datensatz: Beim Speichern wird gewarnt statt still ueberschrieben.

Bisher galt ohne Hinweis die zuletzt gespeicherte Fassung (docs/mehrplatz-nas.md, Grenzen).
Die Tests stellen den zweiten PC nach, indem sie den Datensatz nach dem Laden ins Formular
direkt in der Datenbank aendern.
"""

from getraenkeladen_tool.kern.regeln.konflikt import geaenderte_felder
from getraenkeladen_tool.models import Customer, Product
from getraenkeladen_tool.schemas import CustomerCreate, OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.order_service import create_order, get_order


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_kern_nennt_nur_felder_die_sich_seit_dem_laden_geaendert_haben():
    geladen = {"name": "Cafe Nord", "phone": "089 1", "payment_method": "SEPA", "nur_im_formular": True}
    aktuell = {"name": "Cafe Nord", "phone": "089 2", "payment_method": "", "id": 7}

    assert geaenderte_felder(geladen, aktuell) == ["phone", "payment_method"]
    assert geaenderte_felder(geladen, dict(geladen)) == []
    assert geaenderte_felder(geladen, aktuell, ignorieren=("phone",)) == ["payment_method"]


def _customer_panel(session):
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    customer = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path="Kunden/Cafe Nord", phone="089 1"))
    customer_id = customer.id
    panel = CustomerPanel(session_factory=lambda: session)
    panel.load_customer_by_id(customer_id)
    return panel, customer_id


def _other_pc_changes_phone(session, customer_id: int) -> None:
    # Das Formular schliesst seine Sitzung; der "zweite PC" liest den Kunden deshalb neu.
    session.get(Customer, customer_id).phone = "089 999"
    session.commit()


def test_customer_form_warns_when_another_pc_changed_the_customer(session, monkeypatch):
    _app()
    panel, customer_id = _customer_panel(session)
    _other_pc_changes_phone(session, customer_id)
    asked: list[list[str]] = []
    monkeypatch.setattr(panel, "confirm_foreign_change", lambda fields: asked.append(fields) or False)

    panel.customer_name.setText("Cafe Nord GmbH")
    panel.save_customer()

    assert asked == [["Telefon"]]
    customer = session.get(Customer, customer_id)
    assert (customer.name, customer.phone) == ("Cafe Nord", "089 999")  # nichts ueberschrieben


def test_customer_form_saves_after_confirmation_and_without_foreign_change(session, monkeypatch):
    _app()
    panel, customer_id = _customer_panel(session)
    asked: list[list[str]] = []
    monkeypatch.setattr(panel, "confirm_foreign_change", lambda fields: asked.append(fields) or True)

    panel.customer_name.setText("Cafe Nord GmbH")
    panel.save_customer()
    assert asked == []  # niemand hat dazwischen geaendert: keine Rueckfrage
    assert session.get(Customer, customer_id).name == "Cafe Nord GmbH"

    panel.load_customer_by_id(customer_id)
    _other_pc_changes_phone(session, customer_id)
    panel.customer_name.setText("Cafe Nord KG")
    panel.save_customer()
    assert asked == [["Telefon"]]
    assert session.get(Customer, customer_id).name == "Cafe Nord KG"


def test_product_form_warns_when_another_pc_changed_the_price(session, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.product_panel import ProductPanel

    product = Product(name="Wasser", unit="Kiste", standard_price_cents=690, default_deposit_cents=330)
    session.add(product)
    session.commit()
    product_id = product.id
    panel = ProductPanel(session_factory=lambda: session)
    panel.show_products([product])
    panel.products_table.selectRow(0)
    panel.load_selected_product()
    session.get(Product, product_id).standard_price_cents = 750
    session.commit()
    asked: list[list[str]] = []
    monkeypatch.setattr(panel, "confirm_foreign_change", lambda fields: asked.append(fields) or False)
    monkeypatch.setattr(panel, "_confirm_duplicates_and_price", lambda session, payload: True)

    panel.product_name.setText("Wasser still")
    panel.save_product()

    assert asked == [["Preis"]]
    product = session.get(Product, product_id)
    assert (product.name, product.standard_price_cents) == ("Wasser", 750)


def test_order_form_warns_when_another_pc_changed_the_order(session, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Gasthof", folder_path="Kunden/Gasthof")
    water = Product(name="Wasser", unit="Kiste", standard_price_cents=690, default_deposit_cents=330)
    session.add_all([customer, water])
    session.flush()
    customer_id, water_id = customer.id, water.id

    def payload(quantity: int) -> OrderCreate:
        return OrderCreate(
            order_number="AUF-1",
            customer_id=customer_id,
            order_date="2026-11-01",
            delivery_date="2026-11-01",
            lines=[OrderLineCreate(product_id=water_id, product_name="Wasser", quantity=quantity,
                                   unit_price_cents=690, deposit_cents=330)],
        )

    order_id = create_order(session, payload(2)).id
    panel = OrderPanel(session_factory=lambda: session)
    panel.load_order_by_id(order_id)
    # Zweiter PC erhoeht die Menge auf 5.
    from getraenkeladen_tool.services.order_service import update_order

    update_order(session, order_id, payload(5))
    asked: list[bool] = []
    monkeypatch.setattr(panel, "confirm_foreign_change", lambda fields: asked.append(True) or False)
    monkeypatch.setattr(panel, "confirm_documented_order_change", lambda: True)
    monkeypatch.setattr(panel, "confirm_automation_warnings", lambda warnings: True)

    panel.order_lines_table.item(0, 1).setText("3")
    panel.save_order()

    assert asked == [True]
    assert get_order(session, order_id).lines[0].quantity == 5  # Stand des anderen PCs bleibt

    # Nach der Rueckfrage mit "trotzdem speichern" gilt die eigene Fassung.
    monkeypatch.setattr(panel, "confirm_foreign_change", lambda fields: True)
    panel.save_order()
    assert get_order(session, order_id).lines[0].quantity == 3
