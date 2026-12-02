"""Steuersatz je Artikel (Gesamtpruefung F1): H-Milch 7 %, alles andere 19 %.

Die Artikelliste rechnet selbst mit 1,07 bzw. 1,19 ("Liefer Preis" / "Liefern Netto",
"Laden VK" / "Netto VK") - daraus wird der Satz abgeleitet, nicht geraten.
"""

import os

from openpyxl import Workbook

from getraenkeladen_tool.models import Customer, DocumentLine, Product
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.master_data_import_service import import_master_data
from getraenkeladen_tool.services.order_service import create_order, create_order_invoice


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _article_file(path, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tabelle1"
    sheet.append(["Prudukt Bezeichnung", "Pfand", "Laden VK", "Netto VK", "Liefer Preis", "Liefern Netto"])
    for row in rows:
        sheet.append(list(row))
    workbook.save(path)


def test_import_derives_the_vat_rate_from_the_article_list(session, tmp_path):
    path = tmp_path / "Artikel Liste Preise.xlsx"
    _article_file(
        path,
        [
            ("Leberecht H Milch laktosefrei 3,5%", 0, 23.0, 23.0 / 1.07, 23.0, 23.0 / 1.07),
            ("Adelholzener Classic 12x0,7", 3.3, 10.3, 10.3 / 1.19, 13.8, 13.8 / 1.19),
            ("Ohne Netto-Spalten", 0, None, None, 9.5, None),
        ],
    )
    import_master_data(session, article_path=path, customer_path=None)

    rates = {product.name: product.vat_rate_percent for product in session.query(Product)}
    assert rates == {
        "Leberecht H Milch laktosefrei 3,5%": 7.0,
        "Adelholzener Classic 12x0,7": 19.0,
        "Ohne Netto-Spalten": 19.0,
    }


def test_invoice_takes_the_current_vat_rate_of_the_article(session, tmp_path):
    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True)
    milk = Product(name="H-Milch", unit="Kiste 12x1", standard_price_cents=2150, vat_rate_percent=7.0, is_active=True)
    water = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add_all([customer, milk, water])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-1",
            customer_id=customer.id,
            order_date="2026-10-01",
            delivery_date="2026-10-02",
            lines=[
                OrderLineCreate(product_id=milk.id, quantity=1),
                OrderLineCreate(product_id=water.id, quantity=2, deposit_cents=300),
            ],
        ),
    )
    invoice = create_order_invoice(session, order.id, "RE-1", assets={"excel"})

    rates = {
        line.name: line.vat_rate_percent
        for line in session.query(DocumentLine).filter_by(document_id=invoice.id, line_type="position")
    }
    assert rates == {"H-Milch": 7.0, "Wasser": 19.0}


def test_document_dialog_keeps_the_vat_rate_per_row(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel

    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True)
    milk = Product(name="H-Milch", unit="Kiste 12x1", standard_price_cents=2150, vat_rate_percent=7.0, is_active=True)
    session.add_all([customer, milk])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-2",
            customer_id=customer.id,
            order_date="2026-10-01",
            delivery_date="2026-10-02",
            lines=[OrderLineCreate(product_id=milk.id, quantity=1)],
        ),
    )
    panel = InvoicePanel(session_factory=lambda: session)
    panel.select_order(order.id)

    assert [item.vat_rate_percent for item in panel._line_items_from_table()] == [7.0]


def test_product_form_saves_the_vat_rate(session):
    _app()
    from getraenkeladen_tool.ui.product_panel import ProductPanel

    product = Product(name="H-Milch", unit="Kiste", standard_price_cents=2150, is_active=True)
    session.add(product)
    session.commit()
    product_id = product.id
    panel = ProductPanel(session_factory=lambda: session)
    panel.refresh_products()
    panel.edit_card_product(product_id)
    panel.vat_rate.setCurrentIndex(panel.vat_rate.findData(7.0))
    panel.save_product()

    session.expire_all()
    assert session.get(Product, product_id).vat_rate_percent == 7.0
