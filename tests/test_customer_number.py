"""Kundennummer: vorgeschlagen (K-00001 ...), frei ueberschreibbar, eindeutig.

Wie Belegnummern: Das Programm schlaegt die naechste freie Nummer vor, uebernimmt
aber genau das, was im Feld steht. Bestehende Kunden bekommen beim Update eine
Nummer nach ihrer Reihenfolge.
"""

import os
import sqlite3

import pytest

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import bootstrap_database
from getraenkeladen_tool.schemas import CustomerCreate
from getraenkeladen_tool.services.customer_service import create_customer, suggest_customer_number, update_customer


def _payload(name, number=None):
    return CustomerCreate(name=name, folder_path=f"Kunden/{name}", customer_number=number)


def test_new_customers_get_the_next_free_number(session):
    assert suggest_customer_number(session) == "K-00001"
    first = create_customer(session, _payload("Cafe Nord"))
    second = create_customer(session, _payload("Bäckerei Süd"))
    assert (first.customer_number, second.customer_number) == ("K-00001", "K-00002")
    own = create_customer(session, _payload("Metzgerei Karl", "K-00100"))
    assert own.customer_number == "K-00100"
    assert suggest_customer_number(session) == "K-00101"


def test_duplicate_number_is_refused(session):
    create_customer(session, _payload("Cafe Nord", "K-00007"))
    other = create_customer(session, _payload("Bäckerei Süd"))
    with pytest.raises(ValueError, match="K-00007.*Cafe Nord"):
        create_customer(session, _payload("Metzgerei Karl", "K-00007"))
    with pytest.raises(ValueError, match="schon vergeben"):
        update_customer(session, other.id, CustomerCreate(name="Bäckerei Süd", folder_path="x", customer_number="K-00007"))


def test_migration_numbers_existing_customers(tmp_path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    connection = sqlite3.connect(config.database_path)
    connection.execute("INSERT INTO customers (name, folder_path, is_active) VALUES ('Alt A', 'a', 1), ('Alt B', 'b', 1)")
    connection.execute("UPDATE customers SET customer_number = NULL")
    connection.execute("UPDATE schema_version SET version = 10")
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    numbers = [row[0] for row in connection.execute("SELECT customer_number FROM customers ORDER BY id")]
    connection.close()
    assert numbers == ["K-00001", "K-00002"]


def test_customer_form_suggests_number_and_offers_payment_choices(session):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    create_customer(session, _payload("Cafe Nord"))
    panel = CustomerPanel(session_factory=lambda: session)
    panel.new_customer()
    assert panel.customer_number.text() == "K-00002"
    choices = [panel.payment_method.itemText(index) for index in range(panel.payment_method.count())]
    assert {"SEPA-Lastschrift", "Überweisung", "Bar"} <= set(choices)
    assert panel.payment_method.isEditable()  # eigene Schreibweise bleibt moeglich
    panel.payment_method.setText("Überweisung")
    assert panel.payment_method.text() == "Überweisung"


def test_customer_search_finds_the_number(session):
    from getraenkeladen_tool.ui.customer_search_items import customer_search_items

    customer = create_customer(session, _payload("Cafe Nord"))
    (_label, _value, _subtitle, _group, extra), = customer_search_items([customer])
    assert "K-00001" in extra
