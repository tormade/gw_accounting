from datetime import datetime

from openpyxl import Workbook

from getraenkeladen_tool.models import Customer, Product
from getraenkeladen_tool.schemas import CustomerCreate, ProductCreate
from getraenkeladen_tool.services.customer_service import archive_customer, create_customer
from getraenkeladen_tool.services.master_data_import_service import (
    ARTICLE_FILE_NAME,
    CUSTOMER_FILE_NAME,
    get_linked_article_path,
    get_linked_customer_path,
    import_master_data,
    import_master_data_from_folder,
    preview_master_data,
    preview_master_data_from_folder,
    set_linked_article_path,
    set_linked_customer_path,
)
from getraenkeladen_tool.services.product_service import create_product, deactivate_product


def test_import_master_data_reads_excel_sources_without_modifying_files(session, tmp_path):
    input_dir = tmp_path / "Input"
    input_dir.mkdir()
    article_file = input_dir / "Artikel Liste Preise.xlsx"
    customer_file = input_dir / "Lieferkunden Liste.xlsx"
    _write_article_file(article_file, [["Wasser 12x1,0 PET", 12, 1, 5.11, 4.8, 10.3]])
    _write_customer_file(
        customer_file,
        [
            [
                1,
                "Metzgerei Karl",
                datetime(2026, 6, 22),
                "",
                12,
                datetime(2026, 7, 20),
                4,
                "Moosburger Str.",
                "55",
                "85406",
                "Zolling",
                "08167 9890720",
                "0151 11574740",
                "info@metzgerei-karl.de",
                "rechnung@metzgerei-karl.de",
                "Frau Karl",
                "bis13Uhr und ab 15 Uhr",
                "alle 2 Wochen",
                "x",
            ]
        ],
    )
    article_mtime = article_file.stat().st_mtime_ns
    customer_mtime = customer_file.stat().st_mtime_ns

    result = import_master_data_from_folder(session, input_dir)

    assert result.products_created == 1
    assert result.customers_created == 1
    assert article_file.stat().st_mtime_ns == article_mtime
    assert customer_file.stat().st_mtime_ns == customer_mtime

    product = result.products[0]
    assert product.name == "Wasser 12x1,0 PET"
    assert product.standard_price_cents == 1030
    assert product.default_deposit_cents == 480

    customer = result.customers[0]
    assert customer.name == "Metzgerei Karl"
    assert customer.address == "Moosburger Str. 55, 85406 Zolling"
    assert customer.next_contact_date == "2026-07-20"
    assert customer.contact_email == "info@metzgerei-karl.de"
    assert customer.payment_method is None
    assert "bis13Uhr" in customer.delivery_notes


def test_import_updates_existing_records_but_keeps_archived_status_and_tracks_changes(session, tmp_path):
    input_dir = tmp_path / "Input"
    input_dir.mkdir()
    _write_article_file(input_dir / "Artikel Liste Preise.xlsx", [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5]])
    _write_customer_file(
        input_dir / "Lieferkunden Liste.xlsx",
        [
            [
                2,
                "Cafe Nord",
                datetime(2026, 6, 1),
                "",
                "",
                datetime(2026, 7, 1),
                4,
                "Neue Str.",
                "7",
                "85354",
                "Freising",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ]
        ],
    )
    customer = create_customer(
        session,
        CustomerCreate(name="Cafe Nord", folder_path="Kunden/Cafe Nord", address="Alte Str. 1, 85354 Freising"),
    )
    product = create_product(session, ProductCreate(name="Cola 20x0,5", unit="Kiste", standard_price_cents=1499))
    archive_customer(session, customer.id)
    deactivate_product(session, product.id)

    result = import_master_data_from_folder(session, input_dir)

    assert result.customers_updated == 1
    assert result.products_updated == 1
    assert result.customers[0].is_active is False
    assert result.products[0].is_active is False

    address_changes = [change for change in result.changes if change.entity_type == "customer" and change.field_name == "address"]
    price_changes = [change for change in result.changes if change.entity_type == "product" and change.field_name == "standard_price_cents"]
    assert address_changes[0].old_value == "Alte Str. 1, 85354 Freising"
    assert address_changes[0].new_value == "Neue Str. 7, 85354 Freising"
    assert price_changes[0].old_value == "1499"
    assert price_changes[0].new_value == "1550"


def test_preview_master_data_reports_changes_without_writing_to_database(session, tmp_path):
    input_dir = tmp_path / "Input"
    input_dir.mkdir()
    _write_article_file(input_dir / "Artikel Liste Preise.xlsx", [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5]])
    _write_customer_file(
        input_dir / "Lieferkunden Liste.xlsx",
        [
            [
                2,
                "Cafe Nord",
                datetime(2026, 6, 1),
                "",
                "",
                datetime(2026, 7, 1),
                4,
                "Neue Str.",
                "7",
                "85354",
                "Freising",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ]
        ],
    )
    create_customer(
        session,
        CustomerCreate(name="Cafe Nord", folder_path="Kunden/Cafe Nord", address="Alte Str. 1, 85354 Freising"),
    )

    preview = preview_master_data_from_folder(session, input_dir)

    assert preview.summary_text == "1 Produkt neu, 0 Produkte aktualisiert, 0 Kunden neu, 1 Kunden aktualisiert, 0 Zeilen unklar."
    assert [(item.entity_type, item.action, item.name) for item in preview.items] == [
        ("product", "create", "Cola 20x0,5"),
        ("customer", "update", "Cafe Nord"),
    ]
    assert session.query(Product).count() == 0
    assert session.query(Customer).one().address == "Alte Str. 1, 85354 Freising"


def test_preview_master_data_exposes_safety_groups_for_confirmation(session, tmp_path):
    input_dir = tmp_path / "Input"
    input_dir.mkdir()
    _write_article_file(input_dir / "Artikel Liste Preise.xlsx", [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5], ["", 20, 0.5, 8.0, 3.1, 15.5]])
    _write_customer_file(
        input_dir / "Lieferkunden Liste.xlsx",
        [
            [
                2,
                "Cafe Nord",
                datetime(2026, 6, 1),
                "",
                "",
                datetime(2026, 7, 1),
                4,
                "Neue Str.",
                "7",
                "85354",
                "Freising",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ],
            ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", ""],
        ],
    )
    create_customer(
        session,
        CustomerCreate(name="Cafe Nord", folder_path="Kunden/Cafe Nord", address="Alte Str. 1, 85354 Freising"),
    )

    preview = preview_master_data_from_folder(session, input_dir)

    assert preview.safety_groups == {
        "neu": 1,
        "geaendert": 1,
        "unsicher": 0,
        "uebersprungen": 2,
    }
    assert "Neu: 1" in preview.safety_report_text
    assert "Geaendert: 1" in preview.safety_report_text
    assert "Uebersprungen: 2" in preview.safety_report_text


def test_import_master_data_picks_up_new_articles_and_current_prices_from_a_linked_file(session, tmp_path):
    article_path = tmp_path / "Irgendwo" / "Meine Preise.xlsx"
    article_path.parent.mkdir()
    _write_article_file(article_path, [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5]])
    product = create_product(session, ProductCreate(name="Cola 20x0,5", unit="Kiste", standard_price_cents=1000))

    result = import_master_data(session, article_path=article_path, customer_path=None)

    assert result.products_updated == 1
    assert result.products_created == 0
    session.refresh(product)
    assert product.standard_price_cents == 1550

    _write_article_file(
        article_path,
        [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5], ["Fanta 20x0,5", 20, 0.5, 8.0, 3.1, 15.5]],
    )

    result = import_master_data(session, article_path=article_path, customer_path=None)

    assert result.products_created == 1
    assert {product.name for product in result.products} == {"Cola 20x0,5", "Fanta 20x0,5"}


def test_import_master_data_processes_each_linked_file_independently(session, tmp_path):
    article_path = tmp_path / "Artikel Liste Preise.xlsx"
    customer_path = tmp_path / "Lieferkunden Liste.xlsx"
    _write_article_file(article_path, [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5]])
    _write_customer_file(
        customer_path,
        [
            [
                2,
                "Cafe Nord",
                datetime(2026, 6, 1),
                "",
                "",
                datetime(2026, 7, 1),
                4,
                "Neue Str.",
                "7",
                "85354",
                "Freising",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ]
        ],
    )

    # Nur die Artikelliste ist verlinkt: Kundendaten bleiben unberuehrt.
    result = import_master_data(session, article_path=article_path, customer_path=None)
    assert result.products_created == 1
    assert result.customers_created == 0
    assert session.query(Customer).count() == 0

    # Wird die Kundenliste nachtraeglich verlinkt, kommen die Kunden dazu, ohne
    # dass die Artikelliste erneut angegeben werden muss.
    result = import_master_data(session, article_path=None, customer_path=customer_path)
    assert result.customers_created == 1
    assert session.query(Product).count() == 1


def test_import_master_data_does_nothing_when_no_file_is_linked(session):
    result = import_master_data(session, article_path=None, customer_path=None)

    assert result.products_created == 0
    assert result.customers_created == 0
    assert session.query(Product).count() == 0
    assert session.query(Customer).count() == 0


def test_preview_master_data_never_blocks_when_files_are_linked_independently(session, tmp_path):
    article_path = tmp_path / "Artikel Liste Preise.xlsx"
    _write_article_file(article_path, [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5]])

    preview = preview_master_data(session, article_path=article_path, customer_path=None)

    assert preview.can_import is True
    assert preview.missing_required_files == ()
    assert preview.products_created == 1


def test_linked_file_paths_are_persisted_and_read_back(session, tmp_path):
    article_path = tmp_path / "Preise.xlsx"
    customer_path = tmp_path / "Kunden.xlsx"

    assert get_linked_article_path(session) is None
    assert get_linked_customer_path(session) is None

    set_linked_article_path(session, article_path)
    set_linked_customer_path(session, customer_path)

    assert get_linked_article_path(session) == article_path
    assert get_linked_customer_path(session) == customer_path

    # Erneutes Verlinken ersetzt den bisherigen Pfad statt einen zweiten Eintrag anzulegen.
    new_article_path = tmp_path / "Neue Preise.xlsx"
    set_linked_article_path(session, new_article_path)
    assert get_linked_article_path(session) == new_article_path


def test_preview_blocks_import_when_a_required_source_file_is_missing(session, tmp_path):
    input_dir = tmp_path / "Input"
    input_dir.mkdir()
    _write_article_file(input_dir / ARTICLE_FILE_NAME, [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5]])

    preview = preview_master_data_from_folder(session, input_dir)

    assert preview.missing_required_files == (CUSTOMER_FILE_NAME,)
    assert preview.can_import is False
    assert f"Fehlt: {CUSTOMER_FILE_NAME}" in preview.safety_report_text


def test_article_listed_twice_counts_once_and_the_last_row_wins(session, tmp_path):
    article_path = tmp_path / "Artikel Liste Preise.xlsx"
    _write_article_file(
        article_path,
        [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5], ["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 16.5]],
    )

    preview = preview_master_data(session, article_path=article_path, customer_path=None)
    assert preview.products_created == 1
    assert preview.safety_groups["unsicher"] == 1
    assert "Cola 20x0,5" in preview.safety_report_text

    result = import_master_data(session, article_path=article_path, customer_path=None)
    assert (result.products_created, result.products_updated) == (1, 0)
    assert result.products[0].standard_price_cents == 1650

    # Ein zweiter Lauf hat nichts zu tun: keine Scheinaenderung durch die doppelte Zeile.
    preview = preview_master_data(session, article_path=article_path, customer_path=None)
    assert (preview.products_created, preview.products_updated) == (0, 0)
    result = import_master_data(session, article_path=article_path, customer_path=None)
    assert (result.products_created, result.products_updated) == (0, 0)
    assert result.changes == []


def test_preview_says_how_many_articles_are_already_in_the_program(session, tmp_path):
    article_path = tmp_path / "Artikel Liste Preise.xlsx"
    _write_article_file(article_path, [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5]])
    import_master_data(session, article_path=article_path, customer_path=None)

    preview = preview_master_data(session, article_path=article_path, customer_path=None)

    assert preview.products_created == 0
    assert "Im Programm schon vorhanden: 1 Artikel, 0 Kunden" in preview.safety_report_text


def test_reimport_keeps_a_manually_entered_article_number(session, tmp_path):
    article_path = tmp_path / "Artikel Liste Preise.xlsx"
    _write_article_file(article_path, [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5]])
    product = create_product(
        session,
        ProductCreate(name="Cola 20x0,5", unit="Kiste", standard_price_cents=1000, article_number="A-17"),
    )

    import_master_data(session, article_path=article_path, customer_path=None)

    session.refresh(product)
    assert product.standard_price_cents == 1550
    assert product.article_number == "A-17"


def _write_article_file(path, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tabelle1"
    sheet.append(
        [
            "Prudukt Bezeichnung",
            "Fl.",
            "Menge",
            "Re.-Preis",
            "EK 2",
            "H&F",
            "Abschlag",
            "Netto EK",
            "Pfand",
            "Pf. Fl.",
            "Laden VK",
            "Fl. Laden",
            "Netto VK",
            "Erlös €",
            "Erlös %",
            "Liefer Preis",
        ]
    )
    for row in rows:
        name, bottles, amount, invoice_price, deposit, delivery_price = row
        sheet.append([name, bottles, amount, invoice_price, "", "", "", "", deposit, "", "", "", "", "", "", delivery_price])
    workbook.save(path)


def _write_customer_file(path, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tabelle1"
    sheet.append(
        [
            "Priorität",
            "Name",
            "Lieferung",
            "Druck",
            "Menge",
            "nächster Kontakt",
            "Rhythmus",
            "Straße",
            "Hausnummer",
            "PLZ",
            "Ort",
            "Festnetz ",
            "Handy",
            "e-mail (Kontakt)",
            "e-mail (Re Versand)",
            "Ansprechpartner",
            "Bemerkungen",
            "ABO ",
            "Vormittag",
        ]
    )
    for row in rows:
        sheet.append(row)
    workbook.save(path)


def _customer_row(**overrides):
    """Eine Zeile im Aufbau der echten Lieferkunden-Liste (Kopf siehe _write_customer_file)."""
    row = {
        "Priorität": 2,
        "Name": "Cafe Nord",
        "Lieferung": datetime(2026, 9, 1),
        "Druck": "",
        "Menge": "",
        "nächster Kontakt": datetime(2026, 9, 29),
        "Rhythmus": 4,
        "Straße": "Hauptstr.",
        "Hausnummer": "1",
        "PLZ": "85354",
        "Ort": "Freising",
        "Festnetz ": "08161 12345",
        "Handy": "0170 1234567",
        "e-mail (Kontakt)": "kontakt@example.org",
        "e-mail (Re Versand)": "rechnung@example.org",
        "Ansprechpartner": "Frau Muster",
        "Bemerkungen": "Hof hinten",
        "ABO ": "alle 2 Wochen 4 Kisten",
        "Vormittag": "",
    }
    row.update(overrides)
    return list(row.values())


def test_import_takes_phone_invoice_mail_abo_rhythm_and_priority_from_the_list(session, tmp_path):
    # Gesamtpruefung 2026-10-11, F4: Telefon, Rechnungs-Mail und ABO gingen verloren,
    # Rhythmus/Prioritaet/letzte Lieferung hatten kein Feld.
    path = tmp_path / CUSTOMER_FILE_NAME
    _write_customer_file(path, [_customer_row()])

    import_master_data(session, article_path=None, customer_path=path)

    customer = session.query(Customer).filter_by(name="Cafe Nord").one()
    assert customer.phone == "08161 12345 / 0170 1234567"
    assert customer.contact_email == "kontakt@example.org"
    assert customer.invoice_email == "rechnung@example.org"
    assert customer.abo_note == "alle 2 Wochen 4 Kisten"
    assert customer.rhythm_weeks == 4
    assert customer.priority == 2
    assert customer.last_delivery_date == "2026-09-01"
    assert customer.delivery_notes == "Hof hinten"


def test_reimport_keeps_fields_that_are_not_in_the_list(session, tmp_path):
    # Zahlart, Ordner und eigene Notizen stehen nicht in der Liste und duerfen
    # beim erneuten Import nicht geloescht werden.
    path = tmp_path / CUSTOMER_FILE_NAME
    _write_customer_file(path, [_customer_row()])
    import_master_data(session, article_path=None, customer_path=path)
    customer = session.query(Customer).filter_by(name="Cafe Nord").one()
    customer.payment_method = "SEPA"
    customer.folder_path = "/Ablage/Kunden/Cafe Nord"
    customer.internal_notes = "Schluessel beim Nachbarn"
    session.commit()

    import_master_data(session, article_path=None, customer_path=path)

    session.refresh(customer)
    assert customer.payment_method == "SEPA"
    assert customer.folder_path == "/Ablage/Kunden/Cafe Nord"
    assert customer.internal_notes == "Schluessel beim Nachbarn"


def test_reimport_does_not_clear_values_when_the_list_cell_is_empty(session, tmp_path):
    path = tmp_path / CUSTOMER_FILE_NAME
    _write_customer_file(path, [_customer_row()])
    import_master_data(session, article_path=None, customer_path=path)
    customer = session.query(Customer).filter_by(name="Cafe Nord").one()
    customer.invoice_email = "buchhaltung@example.org"
    session.commit()

    _write_customer_file(path, [_customer_row(**{"e-mail (Re Versand)": "", "Festnetz ": "", "Handy": ""})])
    import_master_data(session, article_path=None, customer_path=path)

    session.refresh(customer)
    assert customer.invoice_email == "buchhaltung@example.org"
    assert customer.phone == "08161 12345 / 0170 1234567"


def test_reimport_keeps_the_later_next_contact_date(session, tmp_path):
    # Nach dem Onboarding schreibt das Programm die Wiedervorlage fort ("Anruf erledigt").
    # Ein alter Stand aus der Liste darf sie nicht zurueckdrehen, ein neuerer gewinnt.
    path = tmp_path / CUSTOMER_FILE_NAME
    _write_customer_file(path, [_customer_row()])
    import_master_data(session, article_path=None, customer_path=path)
    customer = session.query(Customer).filter_by(name="Cafe Nord").one()
    customer.next_contact_date = "2026-11-10"
    session.commit()

    import_master_data(session, article_path=None, customer_path=path)
    session.refresh(customer)
    assert customer.next_contact_date == "2026-11-10"

    _write_customer_file(path, [_customer_row(**{"nächster Kontakt": datetime(2026, 12, 1)})])
    import_master_data(session, article_path=None, customer_path=path)
    session.refresh(customer)
    assert customer.next_contact_date == "2026-12-01"
