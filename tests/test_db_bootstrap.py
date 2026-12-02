from pathlib import Path
import sqlite3

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import bootstrap_database


def test_bootstrap_database_creates_sqlite_file(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    assert config.database_path.exists()


def test_bootstrap_database_adds_missing_document_columns(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    config.database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(config.database_path)
    connection.execute(
        "CREATE TABLE documents ("
        "id INTEGER PRIMARY KEY, "
        "customer_id INTEGER NOT NULL, "
        "document_type VARCHAR(30) NOT NULL, "
        "document_number VARCHAR(50) NOT NULL, "
        "excel_path VARCHAR(500) NOT NULL, "
        "pdf_path VARCHAR(500) NOT NULL, "
        "delivery_date VARCHAR(20), "
        "delivery_slot VARCHAR(30)"
        ")"
    )
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(documents)").fetchall()}
    connection.close()
    assert "datev_export_path" in columns
    assert "order_id" in columns
    assert "number_released" in columns


def test_bootstrap_database_creates_document_lines_snapshot_table_for_existing_database(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    config.database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(config.database_path)
    connection.execute(
        "CREATE TABLE documents ("
        "id INTEGER PRIMARY KEY, "
        "customer_id INTEGER NOT NULL, "
        "document_type VARCHAR(30) NOT NULL, "
        "document_number VARCHAR(50) NOT NULL, "
        "excel_path VARCHAR(500) NOT NULL, "
        "pdf_path VARCHAR(500) NOT NULL"
        ")"
    )
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    columns = {row[1] for row in connection.execute("PRAGMA table_info(document_lines)").fetchall()}
    connection.close()

    assert "document_lines" in tables
    assert {
        "document_id",
        "line_type",
        "name",
        "quantity",
        "unit_price_cents",
        "deposit_cents",
        "total_cents",
        "sort_order",
    }.issubset(columns)


def test_bootstrap_database_adds_order_number_released_column(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    config.database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(config.database_path)
    connection.execute(
        "CREATE TABLE orders ("
        "id INTEGER PRIMARY KEY, "
        "order_number VARCHAR(50) NOT NULL, "
        "customer_id INTEGER NOT NULL, "
        "order_date VARCHAR(20) NOT NULL, "
        "delivery_date VARCHAR(20) NOT NULL, "
        "status VARCHAR(30) NOT NULL"
        ")"
    )
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(orders)").fetchall()}
    connection.close()
    assert "number_released" in columns


def test_bootstrap_database_adds_open_item_date_and_due_columns(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    config.database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(config.database_path)
    connection.execute(
        "CREATE TABLE open_items ("
        "id INTEGER PRIMARY KEY, "
        "document_id INTEGER NOT NULL, "
        "customer_name VARCHAR(200) NOT NULL, "
        "document_number VARCHAR(50) NOT NULL, "
        "amount_cents INTEGER NOT NULL, "
        "payment_method VARCHAR(50) NOT NULL, "
        "status VARCHAR(30) DEFAULT 'offen' NOT NULL"
        ")"
    )
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(open_items)").fetchall()}
    connection.close()
    assert {"document_date", "due_date"}.issubset(columns)


def test_bootstrap_database_normalizes_legacy_delivery_order_document_type(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    config.database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(config.database_path)
    connection.execute(
        "CREATE TABLE documents ("
        "id INTEGER PRIMARY KEY, "
        "customer_id INTEGER NOT NULL, "
        "document_type VARCHAR(30) NOT NULL, "
        "document_number VARCHAR(50) NOT NULL, "
        "excel_path VARCHAR(500) NOT NULL, "
        "pdf_path VARCHAR(500) NOT NULL, "
        "delivery_date VARCHAR(20), "
        "delivery_slot VARCHAR(30)"
        ")"
    )
    connection.execute(
        "INSERT INTO documents "
        "(customer_id, document_type, document_number, excel_path, pdf_path) "
        "VALUES (1, 'Lieferauftrag', 'LS-3999', 'legacy.xlsx', 'legacy.pdf')"
    )
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    document_type = connection.execute("SELECT document_type FROM documents WHERE document_number = 'LS-3999'").fetchone()[0]
    connection.close()
    assert document_type == "Lieferschein"


def test_bootstrap_database_adds_customer_active_column(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    config.database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(config.database_path)
    connection.execute(
        "CREATE TABLE customers ("
        "id INTEGER PRIMARY KEY, "
        "name VARCHAR(200) NOT NULL, "
        "folder_path VARCHAR(500) NOT NULL"
        ")"
    )
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(customers)").fetchall()}
    active_default = connection.execute("SELECT is_active FROM customers").fetchall()
    connection.close()
    assert "is_active" in columns
    assert active_default == []


def test_bootstrap_database_adds_import_and_change_tracking_columns(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    config.database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(config.database_path)
    connection.execute(
        "CREATE TABLE customers ("
        "id INTEGER PRIMARY KEY, "
        "name VARCHAR(200) NOT NULL, "
        "folder_path VARCHAR(500) NOT NULL, "
        "is_active BOOLEAN DEFAULT 1 NOT NULL"
        ")"
    )
    connection.execute(
        "CREATE TABLE products ("
        "id INTEGER PRIMARY KEY, "
        "name VARCHAR(200) NOT NULL, "
        "unit VARCHAR(50) NOT NULL, "
        "standard_price_cents INTEGER NOT NULL, "
        "is_active BOOLEAN DEFAULT 1 NOT NULL"
        ")"
    )
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    customer_columns = {row[1] for row in connection.execute("PRAGMA table_info(customers)").fetchall()}
    product_columns = {row[1] for row in connection.execute("PRAGMA table_info(products)").fetchall()}
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    connection.close()

    assert {"source_file", "source_row"}.issubset(customer_columns)
    assert {"default_deposit_cents", "source_file", "source_row"}.issubset(product_columns)
    assert "master_data_changes" in tables


def test_bootstrap_database_creates_dropdown_options_with_units(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    units = [
        row[0]
        for row in connection.execute(
            "SELECT value FROM dropdown_options WHERE category = 'product_unit' ORDER BY sort_order, value"
        ).fetchall()
    ]
    connection.close()

    assert "dropdown_options" in tables
    assert units[:3] == ["Kiste", "Flasche", "Fass"]


def _schema_version(config: AppConfig) -> int:
    connection = sqlite3.connect(config.database_path)
    version = connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
    connection.close()
    return version


def test_bootstrap_sets_schema_version_to_latest_migration(tmp_path: Path):
    from getraenkeladen_tool.migrations import MIGRATIONS

    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    assert _schema_version(config) == len(MIGRATIONS)

    bootstrap_database(config)
    connection = sqlite3.connect(config.database_path)
    rows = connection.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0]
    connection.close()
    assert rows == 1
    assert _schema_version(config) == len(MIGRATIONS)


def test_old_database_without_schema_version_is_migrated(tmp_path: Path):
    from getraenkeladen_tool.migrations import MIGRATIONS

    config = AppConfig(base_dir=tmp_path)
    config.database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(config.database_path)
    connection.execute("CREATE TABLE products (id INTEGER PRIMARY KEY, name VARCHAR(200), unit VARCHAR(50), standard_price_cents INTEGER)")
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(products)").fetchall()}
    connection.close()
    assert "default_deposit_cents" in columns
    assert _schema_version(config) == len(MIGRATIONS)


def test_database_rejects_duplicate_document_numbers(tmp_path: Path):
    import pytest

    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    connection = sqlite3.connect(config.database_path)
    connection.execute("INSERT INTO customers (id, name, folder_path, is_active) VALUES (1, 'Cafe', 'x', 1)")
    insert = (
        "INSERT INTO documents (customer_id, document_type, document_number, excel_path, pdf_path, "
        "delivery_fee_enabled, delivery_fee_cents, number_released) VALUES (1, ?, ?, 'a', 'b', 0, 390, 0)"
    )
    connection.execute(insert, ("Rechnung", "RE-1"))
    connection.execute(insert, ("Lieferschein", "RE-1"))  # anderer Belegtyp: erlaubt
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(insert, ("Rechnung", "RE-1"))
    connection.close()


def test_existing_duplicates_create_a_check_item_instead_of_failing(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    connection = sqlite3.connect(config.database_path)
    connection.execute("DROP INDEX ux_documents_type_number")
    connection.execute("DROP TABLE schema_version")
    connection.execute("INSERT INTO customers (id, name, folder_path, is_active) VALUES (1, 'Cafe', 'x', 1)")
    insert = (
        "INSERT INTO documents (customer_id, document_type, document_number, excel_path, pdf_path, "
        "delivery_fee_enabled, delivery_fee_cents, number_released) VALUES (1, 'Rechnung', 'RE-9', 'a', 'b', 0, 390, 0)"
    )
    connection.execute(insert)
    connection.execute(insert)
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    messages = [row[0] for row in connection.execute("SELECT message FROM onboarding_issues").fetchall()]
    connection.close()
    assert any("RE-9" in message for message in messages)


def test_migration_makes_stored_customer_folders_valid_on_windows(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    connection = sqlite3.connect(config.database_path)
    connection.execute(
        "INSERT INTO customers (name, folder_path, is_active) VALUES "
        "('Design >S<', 'Kunden/Design >S<', 1), ('Cafe Nord', 'Kunden/Cafe Nord', 1)"
    )
    connection.execute("UPDATE schema_version SET version = 14")
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    folders = dict(connection.execute("SELECT name, folder_path FROM customers").fetchall())
    connection.close()
    assert folders == {"Design >S<": "Kunden/Design -S-", "Cafe Nord": "Kunden/Cafe Nord"}


def test_feedback_spalten_kommen_auch_wenn_stand_17_schon_lief(tmp_path: Path):
    """Echte Datenbank vom 30.11.2026: Stand 17 lief, als er nur die Lieferanschrift kannte."""
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    connection = sqlite3.connect(config.database_path)
    for table, column in [
        ("customers", "no_delivery_fee"),
        ("customers", "prices_net"),
        ("customers", "surcharge_label"),
        ("customers", "surcharge_cents"),
        ("document_lines", "note"),
        ("documents", "commission_number"),
        ("documents", "prices_net"),
        ("orders", "commission_number"),
    ]:
        connection.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    connection.execute("DELETE FROM schema_version")
    connection.execute("INSERT INTO schema_version (version) VALUES (17)")
    connection.commit()
    connection.close()

    bootstrap_database(config)

    connection = sqlite3.connect(config.database_path)
    customers = {row[1] for row in connection.execute("PRAGMA table_info(customers)")}
    documents = {row[1] for row in connection.execute("PRAGMA table_info(documents)")}
    orders = {row[1] for row in connection.execute("PRAGMA table_info(orders)")}
    lines = {row[1] for row in connection.execute("PRAGMA table_info(document_lines)")}
    connection.close()
    assert {"no_delivery_fee", "prices_net", "surcharge_label", "surcharge_cents"} <= customers
    assert {"commission_number", "prices_net"} <= documents
    assert "commission_number" in orders
    assert "note" in lines
