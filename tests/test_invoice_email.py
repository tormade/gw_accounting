"""Kontakt- und Rechnungsadresse werden getrennt gefuehrt.

Zielbild: Kunden haben zwei E-Mail-Adressen. Der Rechnungsversand kann an eine
andere Stelle gehen als der Kundenkontakt (z. B. Steuerbuero oder Zentrale).
"""

from pathlib import Path

from getraenkeladen_tool.models import Customer
from getraenkeladen_tool.schemas import CustomerCreate
from getraenkeladen_tool.services.customer_service import create_customer

INPUT_DIR = Path("/Users/thomasrumel/Documents/Codex/2026-06-20/Input")


def test_customer_stores_both_email_addresses(session):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path="/tmp/Cafe Nord",
            contact_email="theke@cafe-nord.test",
            invoice_email="buchhaltung@cafe-nord.test",
        ),
    )

    stored = session.get(Customer, customer.id)
    assert stored.contact_email == "theke@cafe-nord.test"
    assert stored.invoice_email == "buchhaltung@cafe-nord.test"


def test_onboarding_keeps_invoice_email_separate_from_contact_email(session):
    """Frueher wurde die Rechnungsadresse in contact_email gefaltet und ging verloren."""
    if not INPUT_DIR.exists():
        import pytest

        pytest.skip("Input-Ordner mit echten Kundendaten nicht verfuegbar.")

    from getraenkeladen_tool.services.master_data_import_service import import_master_data_from_folder
    from getraenkeladen_tool.services.onboarding_service import onboard_customer_from_sources

    import_master_data_from_folder(session, INPUT_DIR)
    result = onboard_customer_from_sources(
        session,
        customer_name="Metzgerei Karl",
        customer_list_path=INPUT_DIR / "Lieferkunden Liste.xlsx",
        workbook_path=INPUT_DIR / "_ RE 0525 Metzgerei Karl .xlsx",
    )

    assert result.customer.invoice_email == "rechnungen-metzgereikarl@outlook.de"


def test_bootstrap_adds_invoice_email_column_to_existing_database(tmp_path):
    from sqlalchemy import inspect, text

    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import _create_engine, bootstrap_database

    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)

    engine = _create_engine(config.database_path)
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE customers DROP COLUMN invoice_email"))
        # Alt-Datenbanken stammen aus der Zeit vor der Schema-Version.
        connection.execute(text("DROP TABLE schema_version"))
    assert "invoice_email" not in {c["name"] for c in inspect(engine).get_columns("customers")}

    bootstrap_database(config)
    columns = {c["name"] for c in inspect(_create_engine(config.database_path)).get_columns("customers")}
    assert "invoice_email" in columns


# Der Oberflaechen-Rundlauf fuer die Rechnungsadresse liegt bei den uebrigen
# Kundenpflege-Tests in `test_customer_panel.py`.
