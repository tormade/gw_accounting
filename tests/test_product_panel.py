from getraenkeladen_tool.models import Product
from getraenkeladen_tool.schemas import ProductCreate
from getraenkeladen_tool.services.product_service import create_product, list_products


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _imported_product(session, name="Wasser 12x0,7", price_cents=650):
    return create_product(
        session,
        ProductCreate(
            name=name,
            unit="Kiste",
            standard_price_cents=price_cents,
            default_deposit_cents=330,
            source_file="Artikel Liste Preise.xlsx",
            source_row=7,
        ),
    )


def _panel(session):
    from getraenkeladen_tool.ui.product_panel import ProductPanel

    panel = ProductPanel(session_factory=lambda: session)
    panel.show_products(list_products(session))
    return panel


def _select(panel, product_id):
    for row, candidate in panel.product_ids_by_row.items():
        if candidate == product_id:
            panel.products_table.selectRow(row)
            return
    raise AssertionError("Produkt nicht in der Liste")


def test_saving_an_edit_keeps_unit_and_import_source(session):
    _app()
    product = _imported_product(session)
    panel = _panel(session)
    _select(panel, product.id)
    panel.load_selected_product()

    panel.price_eur.setText("6,90")
    panel.save_product()

    session.expire_all()
    stored = session.get(Product, product.id)
    assert stored.standard_price_cents == 690
    assert stored.unit == "Kiste"
    assert stored.source_file == "Artikel Liste Preise.xlsx"
    assert stored.source_row == 7


def test_price_with_decimal_point_is_not_multiplied(session):
    _app()
    product = _imported_product(session)
    panel = _panel(session)
    _select(panel, product.id)
    panel.load_selected_product()

    panel.price_eur.setText("12.99")
    panel.save_product()

    session.expire_all()
    assert session.get(Product, product.id).standard_price_cents == 1299


def test_invalid_price_warns_and_saves_nothing(session, monkeypatch):
    _app()
    from PySide6.QtWidgets import QMessageBox

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args))
    product = _imported_product(session)
    panel = _panel(session)
    _select(panel, product.id)
    panel.load_selected_product()

    panel.price_eur.setText("abc")
    panel.save_product()

    session.expire_all()
    assert session.get(Product, product.id).standard_price_cents == 650
    assert warnings
    assert panel.price_eur.property("state") == "error"


def test_deactivate_uses_the_selected_row_not_the_loaded_product(session, monkeypatch):
    _app()
    first = _imported_product(session, name="A Wasser")
    second = _imported_product(session, name="B Saft")
    panel = _panel(session)
    monkeypatch.setattr(panel, "confirm_deactivation", lambda *_args: True)
    _select(panel, first.id)
    panel.load_selected_product()

    _select(panel, second.id)
    panel.deactivate_current_product()

    session.expire_all()
    assert session.get(Product, first.id).is_active is True
    assert session.get(Product, second.id).is_active is False


def test_deactivate_can_be_cancelled(session, monkeypatch):
    _app()
    product = _imported_product(session)
    panel = _panel(session)
    monkeypatch.setattr(panel, "confirm_deactivation", lambda *_args: False)
    _select(panel, product.id)

    panel.deactivate_current_product()

    session.expire_all()
    assert session.get(Product, product.id).is_active is True


def test_customer_archive_can_be_cancelled(session, monkeypatch):
    _app()
    from getraenkeladen_tool.models import Customer
    from getraenkeladen_tool.schemas import CustomerCreate
    from getraenkeladen_tool.services.customer_service import create_customer, list_customers
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    customer = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path="Kunden/Cafe Nord"))
    panel = CustomerPanel(session_factory=lambda: session)
    panel.show_customers(list_customers(session))
    panel.customers_table.selectRow(0)
    monkeypatch.setattr(panel, "confirm_archive", lambda _name: False)

    panel.archive_selected_customer()

    session.expire_all()
    assert session.get(Customer, customer.id).is_active is True


def test_search_and_status_filter(session):
    _app()
    _imported_product(session, name="Adelholzener Classic")
    archived = _imported_product(session, name="Adelholzener Alt")
    archived.is_active = False
    session.commit()
    _imported_product(session, name="Spezi 20x0,5")
    panel = _panel(session)

    def visible():
        return [
            panel.products_table.item(row, 0).text()
            for row in range(panel.products_table.rowCount())
            if not panel.products_table.isRowHidden(row)
        ]

    assert visible() == ["Adelholzener Classic", "Spezi 20x0,5"]
    panel.search_field.setText("adelh")
    assert visible() == ["Adelholzener Classic"]
    panel.filter_bar.setCurrentIndex(2)  # Alle
    assert visible() == ["Adelholzener Alt", "Adelholzener Classic"]
    panel.filter_bar.setCurrentIndex(1)  # Archiviert
    panel.products_table.selectRow(0)
    assert panel.restore_button.isHidden() is False
    assert panel.deactivate_button.isHidden() is True


def test_duplicate_article_number_is_refused(session, monkeypatch):
    _app()
    from PySide6.QtWidgets import QMessageBox

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args))
    existing = _imported_product(session, name="Wasser")
    existing.article_number = "4711"
    session.commit()
    panel = _panel(session)
    panel.new_product()
    panel.product_name.setText("Anderes Wasser")
    panel.article_number.setText("4711")
    panel.price_eur.setText("5,00")
    panel.save_product()

    assert session.query(Product).count() == 1
    assert warnings and "4711" in warnings[0][2]


def test_price_change_shows_impact_on_open_orders(session, monkeypatch):
    _app()
    from getraenkeladen_tool.models import Customer
    from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
    from getraenkeladen_tool.services.order_service import create_order

    product = _imported_product(session)
    customer = Customer(name="Cafe", folder_path="x", is_active=True)
    session.add(customer)
    session.commit()
    create_order(
        session,
        OrderCreate(
            order_number="A-1",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-01",
            lines=[OrderLineCreate(product_id=product.id, quantity=1)],
        ),
    )
    panel = _panel(session)
    _select(panel, product.id)
    panel.load_selected_product()
    asked = []
    monkeypatch.setattr(panel, "confirm_price_change", lambda *args: asked.append(args) or False)

    panel.price_eur.setText("9,99")
    panel.save_product()

    session.expire_all()
    assert asked == [(650, 999, 1, 0)]
    assert session.get(Product, product.id).standard_price_cents == 650


def test_change_history_can_revert_a_price(session, monkeypatch):
    _app()
    product = _imported_product(session)
    panel = _panel(session)
    _select(panel, product.id)
    panel.load_selected_product()
    panel.price_eur.setText("7,00")
    panel.save_product()
    shown = []

    def choose(_name, rows):
        shown.extend(rows)
        return next(row[0] for row in rows if row[2] == "Preis")

    monkeypatch.setattr(panel, "choose_change_to_revert", choose)
    panel.show_changes()

    session.expire_all()
    assert any(row[2] == "Preis" and row[3] == "6,50 €" and row[4] == "7,00 €" for row in shown)
    assert session.get(Product, product.id).standard_price_cents == 650


def test_unsaved_article_changes_ask_before_loading_another(session, monkeypatch):
    _app()
    first = _imported_product(session, name="A Wasser")
    second = _imported_product(session, name="B Saft")
    panel = _panel(session)
    _select(panel, first.id)
    panel.load_selected_product()
    panel.price_eur.setText("9,99")

    asked = []
    monkeypatch.setattr(panel, "ask_unsaved_changes", lambda subject: asked.append(subject) or "cancel")
    _select(panel, second.id)
    panel.load_selected_product()
    assert asked == ["„A Wasser“"]
    assert panel.product_name.text() == "A Wasser"

    monkeypatch.setattr(panel, "ask_unsaved_changes", lambda subject: "discard")
    panel.load_selected_product()
    assert panel.product_name.text() == "B Saft"
    session.expire_all()
    assert session.get(Product, first.id).standard_price_cents == 650

    panel.price_eur.setText("7,77")
    monkeypatch.setattr(panel, "ask_unsaved_changes", lambda subject: "save")
    panel.new_product()
    session.expire_all()
    assert session.get(Product, second.id).standard_price_cents == 777
    assert panel.product_name.text() == ""


def test_list_card_form_flow(session, monkeypatch):
    _app()
    product = _imported_product(session, name="Kartenwasser")
    panel = _panel(session)
    assert panel.pages.currentWidget() is panel.list_page

    _select(panel, product.id)
    panel.open_selected_card()
    assert panel.pages.currentWidget() is panel.card
    assert panel.card.banner.title_label.text() == "Kartenwasser"
    assert panel.card.left_fields.value("Preis") == "6,50 €"
    assert panel.card.banner.status_pill.text() == "Aktiv"

    panel.card.action_bar.button("edit").click()
    assert panel.pages.currentWidget() is panel.form_page
    assert panel.product_name.text() == "Kartenwasser"

    panel.price_eur.setText("6,90")
    panel.save_product()
    assert panel.pages.currentWidget() is panel.card
    assert panel.card.left_fields.value("Preis") == "6,90 €"
    assert panel.card.lines_table.rowCount() >= 1  # Aenderungsverlauf

    panel.new_product()
    assert panel.pages.currentWidget() is panel.form_page
    panel.cancel_edit()
    assert panel.pages.currentWidget() in (panel.card, panel.list_page)


def test_product_card_has_no_second_page_margin():
    # Q4.5: Die Artikelkarte steckt in der Verwaltungsseite mit eigenem Rand.
    _app()
    from getraenkeladen_tool.ui.product_panel import ProductCard

    margins = ProductCard().surface.layout.contentsMargins()
    assert (margins.left(), margins.top(), margins.right()) == (0, 0, 0)
