"""Belegzeilen merken sich den Artikel (Dolibarr facturedet.fk_product, Odoo product_id).

Name, Preis und Steuersatz bleiben als Snapshot am Beleg; der Artikelbezug sorgt
dafuer, dass Auswertungen auch nach einer Umbenennung richtig zusammenzaehlen.
"""

import sqlite3

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import bootstrap_database
from getraenkeladen_tool.models import Customer, Document, DocumentLine, Product
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.document_service import cancel_invoice
from getraenkeladen_tool.services.evaluation_service import quantities_by_article
from getraenkeladen_tool.services.order_service import create_order, create_order_invoice


def _order_invoice(session, tmp_path):
    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True)
    product = Product(name="Wasser 12x0,7", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(order_number="AUF-1", customer_id=customer.id, order_date="2026-10-12", delivery_date="2026-10-14",
                    lines=[OrderLineCreate(product_id=product.id, quantity=4)]),
    )
    invoice = create_order_invoice(session, order.id, "RE-1", assets=set(), document_date="2026-10-14")
    return product, invoice


def test_invoice_lines_keep_the_product(session, tmp_path):
    product, invoice = _order_invoice(session, tmp_path)
    line = session.query(DocumentLine).filter_by(document_id=invoice.id, line_type="position").one()
    assert line.product_id == product.id


def test_credit_note_keeps_the_product_and_rename_does_not_split_quantities(session, tmp_path):
    product, invoice = _order_invoice(session, tmp_path)
    product.name = "Wasser Kiste 12x0,7"
    session.commit()
    assert [(row.name, row.quantity) for row in quantities_by_article(session, "2026-10-01", "2026-10-31")] == [
        ("Wasser Kiste 12x0,7", 4)
    ]
    credit = cancel_invoice(session, invoice.id, "GS-1", assets=set())
    line = session.query(DocumentLine).filter_by(document_id=credit.id, line_type="position").one()
    assert line.product_id == product.id


def test_migration_links_old_lines_by_unique_name(tmp_path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    connection = sqlite3.connect(config.database_path)
    connection.execute("INSERT INTO customers (name, folder_path, is_active) VALUES ('A', 'a', 1)")
    connection.execute("INSERT INTO products (name, unit, standard_price_cents, default_deposit_cents, is_active, vat_rate_percent) VALUES ('Cola', 'Kiste', 100, 0, 1, 19), ('Doppelt', 'Kiste', 1, 0, 1, 19), ('Doppelt', 'Kiste', 2, 0, 1, 19)")
    connection.execute("INSERT INTO documents (customer_id, document_type, document_number, excel_path, pdf_path, delivery_fee_enabled, delivery_fee_cents, number_released) VALUES (1, 'Rechnung', 'RE-1', '', '', 0, 0, 0)")
    connection.execute("INSERT INTO document_lines (document_id, line_type, name, quantity, unit_price_cents, deposit_cents, total_cents, sort_order, vat_rate_percent) VALUES (1, 'position', 'Cola', 1, 100, 0, 100, 0, 19), (1, 'position', 'Doppelt', 1, 1, 0, 1, 1, 19)")
    connection.execute("UPDATE schema_version SET version = 11")
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    links = dict(connection.execute("SELECT name, product_id FROM document_lines"))
    connection.close()
    assert links == {"Cola": 1, "Doppelt": None}


def test_document_dialog_keeps_the_product_per_row(session, tmp_path):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.document_workflow_panel import InvoicePanel

    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True)
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(order_number="AUF-2", customer_id=customer.id, order_date="2026-10-01", delivery_date="2026-10-02",
                    lines=[OrderLineCreate(product_id=product.id, quantity=1)]),
    )
    panel = InvoicePanel(session_factory=lambda: session)
    panel.select_order(order.id)
    assert [item.product_id for item in panel._line_items_from_table()] == [product.id]
