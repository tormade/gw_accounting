"""Nummerierte Schema-Migrationen der SQLite-Datenbank.

Jede Schemaaenderung bekommt eine eigene Funktion und wird hinten an
``MIGRATIONS`` angehaengt - nie umsortieren, nie nachtraeglich aendern. Die
Datenbank merkt sich in ``schema_version``, bis zu welcher Nummer sie schon
migriert ist; ``bootstrap_database`` fuehrt nur die fehlenden aus.
"""

from sqlalchemy import inspect, text

from .services.file_naming_service import windows_taugliche_pfadangabe


def migration_1_bisherige_spalten(connection) -> None:
    """Alle Spaltenergaenzungen aus der Zeit vor der Schema-Version (idempotent)."""
    inspector = inspect(connection)
    table_names = inspector.get_table_names()

    if "documents" in table_names:
        document_columns = {column["name"] for column in inspector.get_columns("documents")}
        if "datev_export_path" not in document_columns:
            connection.execute(text("ALTER TABLE documents ADD COLUMN datev_export_path VARCHAR(500)"))
        if "order_id" not in document_columns:
            connection.execute(text("ALTER TABLE documents ADD COLUMN order_id INTEGER"))
        if "number_released" not in document_columns:
            connection.execute(text("ALTER TABLE documents ADD COLUMN number_released BOOLEAN DEFAULT 0 NOT NULL"))
        if "delivery_fee_enabled" not in document_columns:
            connection.execute(text("ALTER TABLE documents ADD COLUMN delivery_fee_enabled BOOLEAN DEFAULT 0 NOT NULL"))
        if "delivery_fee_cents" not in document_columns:
            connection.execute(text("ALTER TABLE documents ADD COLUMN delivery_fee_cents INTEGER DEFAULT 390 NOT NULL"))
        if "delivery_comment" not in document_columns:
            connection.execute(text("ALTER TABLE documents ADD COLUMN delivery_comment TEXT"))
        if "footer_text" not in document_columns:
            connection.execute(text("ALTER TABLE documents ADD COLUMN footer_text TEXT"))
        connection.execute(
            text("UPDATE documents SET document_type = 'Lieferschein' WHERE document_type = 'Lieferauftrag'")
        )
    if "orders" in table_names:
        order_columns = {column["name"] for column in inspector.get_columns("orders")}
        if "number_released" not in order_columns:
            connection.execute(text("ALTER TABLE orders ADD COLUMN number_released BOOLEAN DEFAULT 0 NOT NULL"))
    if "order_lines" in table_names:
        order_line_columns = {column["name"] for column in inspector.get_columns("order_lines")}
        if "price_is_override" not in order_line_columns:
            connection.execute(
                text("ALTER TABLE order_lines ADD COLUMN price_is_override BOOLEAN DEFAULT 0 NOT NULL")
            )
        if "vat_rate_percent" not in order_line_columns:
            connection.execute(
                text("ALTER TABLE order_lines ADD COLUMN vat_rate_percent FLOAT DEFAULT 19.0 NOT NULL")
            )
    if "document_lines" in table_names:
        document_line_columns = {column["name"] for column in inspector.get_columns("document_lines")}
        if "vat_rate_percent" not in document_line_columns:
            connection.execute(
                text("ALTER TABLE document_lines ADD COLUMN vat_rate_percent FLOAT DEFAULT 19.0 NOT NULL")
            )
    if "open_items" in table_names:
        open_item_columns = {column["name"] for column in inspector.get_columns("open_items")}
        if "document_date" not in open_item_columns:
            connection.execute(text("ALTER TABLE open_items ADD COLUMN document_date VARCHAR(20)"))
        if "due_date" not in open_item_columns:
            connection.execute(text("ALTER TABLE open_items ADD COLUMN due_date VARCHAR(20)"))
    if "customers" in table_names:
        customer_columns = {column["name"] for column in inspector.get_columns("customers")}
        if "is_active" not in customer_columns:
            connection.execute(text("ALTER TABLE customers ADD COLUMN is_active BOOLEAN DEFAULT 1 NOT NULL"))
        if "source_file" not in customer_columns:
            connection.execute(text("ALTER TABLE customers ADD COLUMN source_file VARCHAR(500)"))
        if "source_row" not in customer_columns:
            connection.execute(text("ALTER TABLE customers ADD COLUMN source_row INTEGER"))
        if "phone" not in customer_columns:
            connection.execute(text("ALTER TABLE customers ADD COLUMN phone VARCHAR(100)"))
        if "invoice_email" not in customer_columns:
            connection.execute(text("ALTER TABLE customers ADD COLUMN invoice_email VARCHAR(200)"))
    if "products" in table_names:
        product_columns = {column["name"] for column in inspector.get_columns("products")}
        if "default_deposit_cents" not in product_columns:
            connection.execute(text("ALTER TABLE products ADD COLUMN default_deposit_cents INTEGER DEFAULT 0 NOT NULL"))
        if "source_file" not in product_columns:
            connection.execute(text("ALTER TABLE products ADD COLUMN source_file VARCHAR(500)"))
        if "source_row" not in product_columns:
            connection.execute(text("ALTER TABLE products ADD COLUMN source_row INTEGER"))
    if "onboarding_issues" in table_names:
        issue_columns = {column["name"] for column in inspector.get_columns("onboarding_issues")}
        if "status" not in issue_columns:
            connection.execute(text("ALTER TABLE onboarding_issues ADD COLUMN status VARCHAR(30) DEFAULT 'offen' NOT NULL"))
    if "product_aliases" in table_names:
        alias_columns = {column["name"] for column in inspector.get_columns("product_aliases")}
        if "status" not in alias_columns:
            connection.execute(text("ALTER TABLE product_aliases ADD COLUMN status VARCHAR(30) DEFAULT 'offen' NOT NULL"))
    if "customer_assortment_items" in table_names:
        assortment_columns = {column["name"] for column in inspector.get_columns("customer_assortment_items")}
        if "is_active" not in assortment_columns:
            connection.execute(text("ALTER TABLE customer_assortment_items ADD COLUMN is_active BOOLEAN DEFAULT 1 NOT NULL"))
        if "source_file" not in assortment_columns:
            connection.execute(text("ALTER TABLE customer_assortment_items ADD COLUMN source_file VARCHAR(500)"))
        if "price_decision" not in assortment_columns:
            connection.execute(
                text("ALTER TABLE customer_assortment_items ADD COLUMN price_decision VARCHAR(30) DEFAULT 'offen' NOT NULL")
            )


def migration_2_eindeutige_nummern(connection) -> None:
    """Doppelte Beleg- und Auftragsnummern auch in der Datenbank verhindern.

    Die Services pruefen schon vorher und melden es verstaendlich; der Index ist
    die letzte Sicherung, falls ein Weg die Pruefung umgeht. Gibt es bereits
    Dubletten, wird der Index nicht angelegt, sondern ein Pruefpunkt erzeugt -
    nichts wird automatisch umbenannt oder geloescht.
    """
    tables = set(inspect(connection).get_table_names())
    if "documents" in tables:
        duplicates = connection.execute(
            text(
                "SELECT document_type, document_number FROM documents WHERE number_released = 0 "
                "GROUP BY document_type, document_number HAVING COUNT(*) > 1"
            )
        ).fetchall()
        if duplicates:
            _report_duplicates(connection, "Belegnummer", [f"{kind} {number}" for kind, number in duplicates])
        else:
            connection.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ux_documents_type_number "
                    "ON documents (document_type, document_number) WHERE number_released = 0"
                )
            )
    if "orders" in tables:
        duplicates = connection.execute(
            text(
                "SELECT order_number FROM orders WHERE number_released = 0 AND status != 'archiviert' "
                "GROUP BY order_number HAVING COUNT(*) > 1"
            )
        ).fetchall()
        if duplicates:
            _report_duplicates(connection, "Auftragsnummer", [number for (number,) in duplicates])
        else:
            connection.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS ux_orders_number "
                    "ON orders (order_number) WHERE number_released = 0 AND status != 'archiviert'"
                )
            )


def _report_duplicates(connection, field_name: str, values: list[str]) -> None:
    if "onboarding_issues" not in set(inspect(connection).get_table_names()):
        return
    connection.execute(
        text(
            "INSERT INTO onboarding_issues "
            "(customer_name, source_file, issue_type, field_name, list_value, folder_value, message, status, created_at) "
            "VALUES (:customer, :source, :kind, :field, :values, NULL, :message, 'offen', datetime('now'))"
        ),
        {
            "customer": "(Datenbank)",
            "source": "Datenbankpruefung",
            "kind": "doppelte_nummer",
            "field": field_name,
            "values": ", ".join(values),
            "message": f"Doppelte {field_name} gefunden: {', '.join(values)}. Bitte eine davon umbenennen.",
        },
    )


def migration_3_zahlungen(connection) -> None:
    """Bisher "bezahlt" markierte Posten bekommen eine Zahlung ueber den vollen Betrag.

    Teilzahlungen hatten bisher keinen Betrag - die werden nicht geraten, sondern
    als Pruefpunkt vorgelegt, damit der gezahlte Betrag nachgetragen werden kann.
    """
    tables = set(inspect(connection).get_table_names())
    if "open_items" not in tables or "payments" not in tables:
        return
    connection.execute(
        text(
            "INSERT INTO payments (open_item_id, payment_date, amount_cents, note, created_at) "
            "SELECT id, COALESCE(document_date, date('now')), amount_cents, "
            "'Aus bisheriger Markierung \"bezahlt\" übernommen', datetime('now') "
            "FROM open_items WHERE status = 'bezahlt' "
            "AND id NOT IN (SELECT open_item_id FROM payments)"
        )
    )
    partial = connection.execute(
        text("SELECT document_number FROM open_items WHERE status = 'teilbezahlt'")
    ).fetchall()
    if partial and "onboarding_issues" in tables:
        numbers = ", ".join(number for (number,) in partial)
        connection.execute(
            text(
                "INSERT INTO onboarding_issues "
                "(customer_name, source_file, issue_type, field_name, list_value, folder_value, message, status, created_at) "
                "VALUES ('(Rechnungen)', 'Datenbankpruefung', 'teilzahlung_ohne_betrag', 'Zahlung', :numbers, NULL, "
                ":message, 'offen', datetime('now'))"
            ),
            {
                "numbers": numbers,
                "message": f"Teilbezahlte Rechnungen ohne Betrag: {numbers}. "
                "Bitte unter Rechnungen den gezahlten Betrag über \"Zahlung erfassen\" nachtragen.",
            },
        )


def migration_4_gutschrift_bezug(connection) -> None:
    """Gutschriften verweisen auf die stornierte Rechnung."""
    if "documents" not in set(inspect(connection).get_table_names()):
        return
    columns = {column["name"] for column in inspect(connection).get_columns("documents")}
    if "reference_document_id" not in columns:
        connection.execute(text("ALTER TABLE documents ADD COLUMN reference_document_id INTEGER"))


def migration_5_kundenplanung(connection) -> None:
    """Rhythmus (Wochen), Prioritaet, letzte Lieferung und Abo aus der Lieferkunden-Liste."""
    _add_columns(
        connection,
        "customers",
        {
            "rhythm_weeks": "INTEGER",
            "priority": "INTEGER",
            "last_delivery_date": "VARCHAR(20)",
            "abo_note": "TEXT",
        },
    )


def migration_6_steuersatz_je_artikel(connection) -> None:
    """Steuersatz am Artikel. Ausdruecklich als 7 % gekennzeichnete Artikel bekommen 7 %;
    den Rest leitet der naechste Import aus der Artikelliste ab (1,07 / 1,19)."""
    _add_columns(connection, "products", {"vat_rate_percent": "FLOAT DEFAULT 19.0 NOT NULL"})
    if "products" in set(inspect(connection).get_table_names()):
        connection.execute(
            text(
                "UPDATE products SET vat_rate_percent = 7.0 "
                "WHERE replace(lower(name), ' ', '') LIKE '%7\\%mwst%' ESCAPE '\\'"
            )
        )


def migration_7_rechnungsdatum(connection) -> None:
    """Eigenes Beleg-/Rechnungsdatum; Altbelege behalten ihr bisheriges Datum (= Lieferdatum)."""
    _add_columns(connection, "documents", {"document_date": "VARCHAR(20)"})
    if "documents" in set(inspect(connection).get_table_names()):
        columns = {column["name"] for column in inspect(connection).get_columns("documents")}
        if "delivery_date" in columns:
            connection.execute(text("UPDATE documents SET document_date = delivery_date WHERE document_date IS NULL"))


def migration_8_belegausgabe(connection) -> None:
    """Erzeugungszeitpunkte fuer PDF/Excel und Kopfdaten-Snapshot am Beleg.

    Altbelege: Kopfdaten aus dem heutigen Kundenstamm bzw. offenen Posten. Ob ihre
    Dateien existieren, wird beim Anzeigen geprueft (relative Pfade haengen vom
    Ablageordner ab, der erst nach der Migration aktiv wird)."""
    _add_columns(
        connection,
        "documents",
        {
            "pdf_created_at": "VARCHAR(30)",
            "excel_created_at": "VARCHAR(30)",
            "customer_name": "VARCHAR(200)",
            "customer_address": "TEXT",
            "payment_method": "VARCHAR(50)",
            "due_date": "VARCHAR(20)",
        },
    )
    tables = set(inspect(connection).get_table_names())
    if {"documents", "customers"} <= tables:
        customer_columns = {column["name"] for column in inspect(connection).get_columns("customers")}
        assignments = [
            f"{target} = (SELECT {source} FROM customers WHERE customers.id = documents.customer_id)"
            for target, source in (("customer_name", "name"), ("customer_address", "address"), ("payment_method", "payment_method"))
            if source in customer_columns
        ]
        if assignments:
            connection.execute(text(f"UPDATE documents SET {', '.join(assignments)} WHERE customer_name IS NULL"))
    open_item_columns = (
        {column["name"] for column in inspect(connection).get_columns("open_items")} if "open_items" in tables else set()
    )
    if "documents" in tables and "due_date" in open_item_columns:
        connection.execute(
            text(
                "UPDATE documents SET due_date = "
                "(SELECT due_date FROM open_items WHERE open_items.document_id = documents.id) "
                "WHERE due_date IS NULL"
            )
        )


def migration_9_hinweis_bei_bestellung(connection) -> None:
    """Hinweis am Kunden, der bei jeder neuen Bestellung erscheint."""
    _add_columns(connection, "customers", {"order_hint": "TEXT"})


def migration_10_zahlungsart_und_ausbuchung(connection) -> None:
    """Zahlungsart je Zahlung, ausgebuchter Rest am offenen Posten."""
    _add_columns(connection, "payments", {"method": "VARCHAR(30)"})
    _add_columns(
        connection,
        "open_items",
        {"write_off_cents": "INTEGER DEFAULT 0 NOT NULL", "write_off_reason": "VARCHAR(50)"},
    )


def migration_11_kundennummer(connection) -> None:
    """Kundennummer; bestehende Kunden bekommen K-00001 ... in der Reihenfolge ihrer Anlage."""
    if "customers" not in set(inspect(connection).get_table_names()):
        return
    _add_columns(connection, "customers", {"customer_number": "VARCHAR(30)"})
    connection.execute(
        text("UPDATE customers SET customer_number = 'K-' || printf('%05d', id) WHERE customer_number IS NULL OR customer_number = ''")
    )
    connection.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_customers_customer_number "
            "ON customers (customer_number) WHERE customer_number IS NOT NULL"
        )
    )


def migration_12_artikelbezug_belegzeilen(connection) -> None:
    """Belegzeilen bekommen den Artikel; Altzeilen nur bei eindeutigem Namen."""
    if "document_lines" not in set(inspect(connection).get_table_names()):
        return
    _add_columns(connection, "document_lines", {"product_id": "INTEGER REFERENCES products(id)"})
    if "products" not in set(inspect(connection).get_table_names()):
        return
    connection.execute(
        text(
            "UPDATE document_lines SET product_id = ("
            "  SELECT MIN(products.id) FROM products WHERE products.name = document_lines.name"
            ") WHERE product_id IS NULL AND line_type = 'position' AND ("
            "  SELECT COUNT(*) FROM products WHERE products.name = document_lines.name"
            ") = 1"
        )
    )


def migration_13_teilbezahlt_ohne_zahlung(connection) -> None:
    """Altdaten: "teilbezahlt" ohne jede Zahlung (frueherer Weg ohne Betrag) -> "offen".

    Bedienbarkeits-Test 2026-10-17, A8: Die Liste zeigte "Teilbezahlt" bei vollem Restbetrag.
    """
    tables = set(inspect(connection).get_table_names())
    if not {"open_items", "payments"} <= tables:
        return
    connection.execute(
        text(
            "UPDATE open_items SET status = 'offen' WHERE status = 'teilbezahlt' "
            "AND COALESCE(write_off_cents, 0) = 0 "
            "AND NOT EXISTS (SELECT 1 FROM payments WHERE payments.open_item_id = open_items.id)"
        )
    )


def migration_14_selbstmelder_und_abo(connection) -> None:
    """Kunde meldet sich selbst (nicht anrufen) bzw. bekommt ein Abo."""
    _add_columns(
        connection,
        "customers",
        {"self_reporting": "BOOLEAN DEFAULT 0 NOT NULL", "abo_active": "BOOLEAN DEFAULT 0 NOT NULL"},
    )


def migration_15_kundenordner_windowstauglich(connection) -> None:
    """Gespeicherte Kundenordner ohne Zeichen, die Windows nicht zulaesst (">", "*" ...).

    Sonst scheitert nach dem Zurueckholen einer Mac-Sicherung jeder Beleg dieses Kunden.
    """
    if "customers" not in set(inspect(connection).get_table_names()):
        return
    rows = connection.execute(text("SELECT id, folder_path FROM customers")).fetchall()
    for customer_id, folder_path in rows:
        cleaned = windows_taugliche_pfadangabe(folder_path or "")
        if cleaned != (folder_path or ""):
            connection.execute(
                text("UPDATE customers SET folder_path = :folder WHERE id = :id"),
                {"folder": cleaned, "id": customer_id},
            )


def migration_16_rechnungsbezug(connection) -> None:
    """Referenzfelder fuer die E-Rechnung (BT-10/13/19/29/44/51) an Kunde, Bestellung, Beleg."""
    _add_columns(
        connection,
        "customers",
        {
            "invoice_recipient_name": "VARCHAR(200)",
            "invoice_recipient_line2": "VARCHAR(200)",
            "buyer_reference": "VARCHAR(100)",
            "cost_center": "VARCHAR(100)",
            "supplier_number": "VARCHAR(100)",
            "order_reference_required": "BOOLEAN DEFAULT 0 NOT NULL",
        },
    )
    _add_columns(connection, "orders", {"customer_order_reference": "VARCHAR(100)"})
    _add_columns(
        connection,
        "documents",
        {
            "invoice_recipient_name": "VARCHAR(200)",
            "invoice_recipient_line2": "VARCHAR(200)",
            "buyer_reference": "VARCHAR(100)",
            "customer_order_reference": "VARCHAR(100)",
            "cost_center": "VARCHAR(100)",
            "supplier_number": "VARCHAR(100)",
        },
    )


def migration_17_lieferanschrift(connection) -> None:
    """Abweichende Lieferanschrift und Lieferschein-Hinweis am Kunden, Snapshot am Beleg."""
    _add_columns(connection, "customers", {"delivery_address": "TEXT", "delivery_document_note": "TEXT"})
    _add_columns(connection, "documents", {"delivery_address": "TEXT"})


def migration_18_winklmeier_feedback(connection) -> None:
    """Feedback 30.11.2026: Pauschale, Netto-Preise, Zuschlag, Komm.-Nr. und Vermerk.

    Eigener Stand, weil Stand 17 auf echten Datenbanken schon lief, bevor diese
    Spalten dazukamen. ``_add_columns`` ueberspringt Vorhandenes.
    """
    _add_columns(
        connection,
        "customers",
        {
            "no_delivery_fee": "BOOLEAN DEFAULT 0 NOT NULL",
            "prices_net": "BOOLEAN DEFAULT 0 NOT NULL",
            "surcharge_label": "VARCHAR(100)",
            "surcharge_cents": "INTEGER DEFAULT 0 NOT NULL",
        },
    )
    _add_columns(connection, "document_lines", {"note": "TEXT"})
    _add_columns(connection, "documents", {"commission_number": "VARCHAR(100)", "prices_net": "BOOLEAN DEFAULT 0 NOT NULL"})
    _add_columns(connection, "orders", {"commission_number": "VARCHAR(100)"})


def migration_19_ein_feld_lieferhinweise(connection) -> None:
    """02.12.2026: "Hinweis auf Lieferschein" geht in den "Lieferhinweisen" auf.

    Beide Felder waren doppelt und verwirrend; es bleibt ein Feld, das gedruckt
    wird. Der alte Hinweis wird angehaengt (nichts doppelt) und danach geleert.
    Die Spalte bleibt stehen, damit aeltere Programmstaende die Datei lesen koennen.
    """
    from .kern.regeln.lieferanschrift import hinweise_zusammenfuegen

    if "customers" not in set(inspect(connection).get_table_names()):
        return
    columns = {column["name"] for column in inspect(connection).get_columns("customers")}
    if not {"delivery_notes", "delivery_document_note"} <= columns:
        return
    rows = connection.execute(
        text(
            "SELECT id, delivery_notes, delivery_document_note FROM customers "
            "WHERE delivery_document_note IS NOT NULL AND TRIM(delivery_document_note) != ''"
        )
    ).all()
    for customer_id, notes, document_note in rows:
        connection.execute(
            text("UPDATE customers SET delivery_notes = :notes, delivery_document_note = NULL WHERE id = :id"),
            {"notes": hinweise_zusammenfuegen(notes, document_note), "id": customer_id},
        )


def _add_columns(connection, table: str, columns: dict[str, str]) -> None:
    if table not in set(inspect(connection).get_table_names()):
        return
    existing = {column["name"] for column in inspect(connection).get_columns(table)}
    for name, definition in columns.items():
        if name not in existing:
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))


def migration_20_adresse_und_aboschutz(connection) -> None:
    """Strukturierte Adressfelder (Strasse/PLZ/Ort), Urlaubspause, Abo-Wochentag und feste Abo-Vorlage."""
    from .kern.regeln.adresse import zerlege_adresse

    _add_columns(
        connection,
        "customers",
        {
            "street": "VARCHAR(200)",
            "postal_code": "VARCHAR(20)",
            "city": "VARCHAR(120)",
            "pause_until": "VARCHAR(20)",
            "abo_weekday": "INTEGER",
        },
    )
    tables = set(inspect(connection).get_table_names())
    if "customers" in tables:
        customer_columns = {column["name"] for column in inspect(connection).get_columns("customers")}
        if "address" in customer_columns:
            rows = connection.execute(
                text(
                    "SELECT id, address FROM customers "
                    "WHERE address IS NOT NULL AND address != '' "
                    "AND (street IS NULL OR street = '') AND (postal_code IS NULL OR postal_code = '') "
                    "AND (city IS NULL OR city = '')"
                )
            ).fetchall()
            for customer_id, address in rows:
                street, postal_code, city = zerlege_adresse(address)
                connection.execute(
                    text(
                        "UPDATE customers SET street = :street, postal_code = :postal_code, city = :city "
                        "WHERE id = :customer_id"
                    ),
                    {"street": street, "postal_code": postal_code, "city": city, "customer_id": customer_id},
                )
    connection.execute(
        text(
            "CREATE TABLE IF NOT EXISTS customer_abo_items ("
            "id INTEGER NOT NULL PRIMARY KEY, "
            "customer_id INTEGER NOT NULL REFERENCES customers(id), "
            "product_id INTEGER REFERENCES products(id), "
            "product_name VARCHAR(200) NOT NULL, "
            "quantity INTEGER NOT NULL DEFAULT 1, "
            "sort_order INTEGER NOT NULL DEFAULT 0"
            ")"
        )
    )


MIGRATIONS = (
    migration_1_bisherige_spalten,
    migration_2_eindeutige_nummern,
    migration_3_zahlungen,
    migration_4_gutschrift_bezug,
    migration_5_kundenplanung,
    migration_6_steuersatz_je_artikel,
    migration_7_rechnungsdatum,
    migration_8_belegausgabe,
    migration_9_hinweis_bei_bestellung,
    migration_10_zahlungsart_und_ausbuchung,
    migration_11_kundennummer,
    migration_12_artikelbezug_belegzeilen,
    migration_13_teilbezahlt_ohne_zahlung,
    migration_14_selbstmelder_und_abo,
    migration_15_kundenordner_windowstauglich,
    migration_16_rechnungsbezug,
    migration_17_lieferanschrift,
    migration_18_winklmeier_feedback,
    migration_19_ein_feld_lieferhinweise,
    migration_20_adresse_und_aboschutz,
)


def current_schema_version(connection) -> int:
    connection.execute(text("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)"))
    version = connection.execute(text("SELECT MAX(version) FROM schema_version")).scalar()
    return int(version or 0)


class DatenbankZuNeu(RuntimeError):
    """Die Datenbank wurde schon von einer neueren Programmversion angepasst.

    Im Mehrplatzbetrieb (NAS) passiert das, wenn ein PC aktualisiert wurde und ein
    anderer noch nicht. Die alte Version darf dann nicht weiterarbeiten: Sie kennt
    neue Spalten und Regeln nicht und koennte Daten falsch schreiben.
    """

    def __init__(self, datenbank_version: int, programm_version: int) -> None:
        super().__init__(
            f"Die Datenbank hat Stand {datenbank_version}, dieses Programm kennt nur Stand {programm_version}. "
            "Bitte das Programm auf diesem PC aktualisieren."
        )
        self.datenbank_version = datenbank_version
        self.programm_version = programm_version


def latest_schema_version() -> int:
    return len(MIGRATIONS)


def check_schema_not_newer(connection) -> int:
    version = current_schema_version(connection)
    if version > latest_schema_version():
        raise DatenbankZuNeu(version, latest_schema_version())
    return version


def migrate(connection) -> int:
    """Fehlende Migrationen in der laufenden Transaktion ausfuehren."""
    version = check_schema_not_newer(connection)
    for number, migration in enumerate(MIGRATIONS, start=1):
        if number <= version:
            continue
        migration(connection)
        connection.execute(text("DELETE FROM schema_version"))
        connection.execute(text("INSERT INTO schema_version (version) VALUES (:version)"), {"version": number})
        version = number
    return version


def run_migrations(engine) -> int:
    with engine.begin() as connection:
        return migrate(connection)
