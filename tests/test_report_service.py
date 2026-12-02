from pathlib import Path

from getraenkeladen_tool.schemas import CustomerCreate, DocumentCreate, DocumentLineItem, OrderCreate, OrderLineCreate, ProductCreate
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.order_service import create_order, create_order_delivery_order, create_order_invoice
from getraenkeladen_tool.services.product_service import create_product
from getraenkeladen_tool.services.report_service import (
    export_daily_deliveries_csv,
    export_due_contacts_csv,
    export_open_items_csv,
    get_dashboard_summary,
    list_daily_deliveries,
    list_due_contacts,
    get_customer_invoice_warning,
    list_invoice_worklist,
    list_open_delivery_returns,
    list_open_items,
    mark_open_item_partially_paid,
    mark_open_item_paid,
)


def test_list_open_items_and_mark_payment_received(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
            payment_method="Ueberweisung",
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RG-1004",
            line_items=[
                DocumentLineItem(
                    name="Wasser 0,7",
                    quantity=3,
                    unit_price_cents=1299,
                    deposit_cents=330,
                )
            ],
        ),
    )

    open_items = list_open_items(session)
    assert len(open_items) == 1
    assert open_items[0].customer_name == "Cafe Nord"
    assert open_items[0].document_number == "RG-1004"
    assert open_items[0].amount_cents == 4887
    assert open_items[0].status == "offen"

    paid_item = mark_open_item_paid(session, open_items[0].id)

    assert paid_item.status == "bezahlt"
    assert list_open_items(session) == []


def test_invoice_worklist_filters_due_overdue_paid_and_partial_status(session, tmp_path: Path):
    transfer = create_customer(
        session,
        CustomerCreate(
            name="Ueberweisung Kunde",
            folder_path=str(tmp_path / "Kunden" / "Ueberweisung Kunde"),
            payment_method="Ueberweisung",
        ),
    )
    sepa = create_customer(
        session,
        CustomerCreate(name="SEPA Kunde", folder_path=str(tmp_path / "Kunden" / "SEPA Kunde"), payment_method="SEPA"),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=transfer.id,
            document_type="Rechnung",
            document_number="RG-ALT",
            delivery_date="2026-06-20",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=transfer.id,
            document_type="Rechnung",
            document_number="RG-HEUTE",
            delivery_date="2026-06-28",
            line_items=[DocumentLineItem(name="Spezi", quantity=1, unit_price_cents=1200)],
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=sepa.id,
            document_type="Rechnung",
            document_number="RG-SEPA",
            delivery_date="2026-07-05",
            line_items=[DocumentLineItem(name="Limo", quantity=1, unit_price_cents=1400)],
        ),
    )
    partial_item = next(item for item in list_open_items(session) if item.document_number == "RG-SEPA")
    mark_open_item_partially_paid(session, partial_item.id)

    all_items = list_invoice_worklist(session, "alle", target_date="2026-07-05")
    overdue_items = list_invoice_worklist(session, "ueberfaellig", target_date="2026-07-05")
    due_items = list_invoice_worklist(session, "faellig", target_date="2026-07-05")
    partial_items = list_invoice_worklist(session, "teilbezahlt", target_date="2026-07-05")

    assert [(item.document_number, item.status_bucket) for item in all_items] == [
        ("RG-ALT", "ueberfaellig"),
        ("RG-HEUTE", "faellig"),
        ("RG-SEPA", "teilbezahlt"),
    ]
    assert [item.document_number for item in overdue_items] == ["RG-ALT"]
    assert [item.document_number for item in due_items] == ["RG-HEUTE"]
    assert [item.document_number for item in partial_items] == ["RG-SEPA"]


def test_customer_invoice_warning_counts_open_due_and_overdue_items(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Gasthof Süd",
            folder_path=str(tmp_path / "Kunden" / "Gasthof Sued"),
            payment_method="Ueberweisung",
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RG-ALT",
            delivery_date="2026-06-20",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RG-HEUTE",
            delivery_date="2026-06-28",
            line_items=[DocumentLineItem(name="Limo", quantity=1, unit_price_cents=1400)],
        ),
    )

    warning = get_customer_invoice_warning(session, customer.id, target_date="2026-07-05")

    assert warning.open_count == 2
    assert warning.overdue_count == 1
    assert warning.due_count == 1
    assert warning.amount_cents == 2400


def test_list_open_delivery_returns_shows_delivery_notes_without_invoice(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(name="Metzgerei Karl", folder_path=str(tmp_path / "Kunden" / "Metzgerei Karl")),
    )
    product = create_product(session, ProductCreate(name="Wasser 12x0,7", unit="Kiste", standard_price_cents=1299))
    open_order = create_order(
        session,
        OrderCreate(
            order_number="B-1001",
            customer_id=customer.id,
            order_date="2026-07-06",
            delivery_date="2026-07-06",
            delivery_slot="vormittag",
            lines=[OrderLineCreate(product_id=product.id, quantity=4)],
        ),
    )
    invoiced_order = create_order(
        session,
        OrderCreate(
            order_number="B-1002",
            customer_id=customer.id,
            order_date="2026-07-06",
            delivery_date="2026-07-06",
            delivery_slot="nachmittag",
            lines=[OrderLineCreate(product_id=product.id, quantity=2)],
        ),
    )
    create_order_delivery_order(session, open_order.id, "LS-1001")
    create_order_delivery_order(session, invoiced_order.id, "LS-1002")
    create_order_invoice(session, invoiced_order.id, "RG-1002")

    returns = list_open_delivery_returns(session)

    assert [(item.order_number, item.customer_name, item.delivery_note_number, item.delivery_date) for item in returns] == [
        ("B-1001", "Metzgerei Karl", "LS-1001", "2026-07-06")
    ]


def test_list_due_contacts_filters_by_target_date(session, tmp_path: Path):
    due_customer = create_customer(
        session,
        CustomerCreate(
            name="Hotel Blau",
            folder_path=str(tmp_path / "Kunden" / "Hotel Blau"),
            next_contact_date="2026-06-21",
        ),
    )
    create_customer(
        session,
        CustomerCreate(
            name="Spaeter Kunde",
            folder_path=str(tmp_path / "Kunden" / "Spaeter Kunde"),
            next_contact_date="2026-06-22",
        ),
    )

    due_contacts = list_due_contacts(session, target_date="2026-06-21")

    assert due_contacts == [due_customer]


def test_list_daily_deliveries_filters_by_delivery_date_and_slot(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Gasthof Sued",
            folder_path=str(tmp_path / "Kunden" / "Gasthof Sued"),
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Lieferschein",
            document_number="LS-2001",
            delivery_date="2026-06-21",
            delivery_slot="vormittag",
            line_items=[
                DocumentLineItem(
                    name="Apfelschorle",
                    quantity=5,
                    unit_price_cents=1499,
                    deposit_cents=330,
                )
            ],
        ),
    )

    deliveries = list_daily_deliveries(session, target_date="2026-06-21")

    assert len(deliveries) == 1
    assert deliveries[0].customer.name == "Gasthof Sued"
    assert deliveries[0].document_number == "LS-2001"
    assert deliveries[0].delivery_slot == "vormittag"


def test_list_daily_deliveries_excludes_invoices_with_delivery_date(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RG-1007",
            delivery_date="2026-06-21",
            delivery_slot="vormittag",
            line_items=[
                DocumentLineItem(
                    name="Wasser 0,7",
                    quantity=1,
                    unit_price_cents=1299,
                    deposit_cents=330,
                )
            ],
        ),
    )

    assert list_daily_deliveries(session, target_date="2026-06-21") == []


def test_export_open_items_csv_writes_payment_overview(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
            payment_method="SEPA",
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RG-1005",
            line_items=[
                DocumentLineItem(
                    name="Wasser 0,7",
                    quantity=2,
                    unit_price_cents=1299,
                    deposit_cents=330,
                )
            ],
        ),
    )

    output_path = export_open_items_csv(session, tmp_path / "offene_posten.csv")

    assert output_path.exists()
    assert output_path.read_text(encoding="utf-8").splitlines() == [
        "Kunde;Rechnungsnr.;Rechnungsdatum;Faelligkeit;Zahlart;Betrag EUR;Bezahlt EUR;Rest EUR;Status",
        "Cafe Nord;RG-1005;;;SEPA;32,58;0,00;32,58;offen",
    ]


def test_export_open_items_csv_includes_due_date_for_bank_transfer(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Ueberweisung Kunde",
            folder_path=str(tmp_path / "Kunden" / "Ueberweisung Kunde"),
            payment_method="Ueberweisung",
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RG-UE-1",
            delivery_date="2026-06-24",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
    )

    output_path = export_open_items_csv(session, tmp_path / "offene_posten.csv")

    assert output_path.read_text(encoding="utf-8").splitlines() == [
        "Kunde;Rechnungsnr.;Rechnungsdatum;Faelligkeit;Zahlart;Betrag EUR;Bezahlt EUR;Rest EUR;Status",
        "Ueberweisung Kunde;RG-UE-1;2026-06-24;2026-07-01;Ueberweisung;10,00;0,00;10,00;offen",
    ]


def test_export_daily_deliveries_csv_includes_customer_notes(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Gasthof Sued",
            folder_path=str(tmp_path / "Kunden" / "Gasthof Sued"),
            address="Dorfstr. 1",
            delivery_notes="Hofeinfahrt nutzen",
            opening_hours="ab 9 Uhr",
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Lieferschein",
            document_number="LS-2002",
            delivery_date="2026-06-21",
            delivery_slot="vormittag",
            line_items=[
                DocumentLineItem(
                    name="Apfelschorle",
                    quantity=4,
                    unit_price_cents=1499,
                    deposit_cents=330,
                )
            ],
        ),
    )

    output_path = export_daily_deliveries_csv(session, "2026-06-21", tmp_path / "lieferliste.csv")

    assert output_path.exists()
    assert output_path.read_text(encoding="utf-8").splitlines() == [
        "Datum;Zeitfenster;Belegnr.;Kunde;Adresse;Hinweise;Oeffnungszeiten",
        "2026-06-21;vormittag;LS-2002;Gasthof Sued;Dorfstr. 1;Hofeinfahrt nutzen;ab 9 Uhr",
    ]


def test_export_due_contacts_csv_writes_contact_request_list(session, tmp_path: Path):
    create_customer(
        session,
        CustomerCreate(
            name="Hotel Blau",
            folder_path=str(tmp_path / "Kunden" / "Hotel Blau"),
            contact_email="bestellung@hotel-blau.test",
            next_contact_date="2026-06-21",
            delivery_notes="Bestellung per Mail anfragen",
        ),
    )

    output_path = export_due_contacts_csv(session, "2026-06-21", tmp_path / "kontakte.csv")

    assert output_path.exists()
    assert output_path.read_text(encoding="utf-8").splitlines() == [
        "Kontakttermin;Kunde;E-Mail;Hinweise",
        "2026-06-21;Hotel Blau;bestellung@hotel-blau.test;Bestellung per Mail anfragen",
    ]


def test_dashboard_summary_counts_daily_work(session, tmp_path: Path):
    delivery_customer = create_customer(
        session,
        CustomerCreate(
            name="Gasthof Sued",
            folder_path=str(tmp_path / "Kunden" / "Gasthof Sued"),
            next_contact_date="2026-06-21",
        ),
    )
    invoice_customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
            payment_method="SEPA",
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=delivery_customer.id,
            document_type="Lieferschein",
            document_number="LS-3001",
            delivery_date="2026-06-21",
            delivery_slot="vormittag",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=invoice_customer.id,
            document_type="Rechnung",
            document_number="RG-3001",
            line_items=[DocumentLineItem(name="Limo", quantity=2, unit_price_cents=1200)],
        ),
    )

    summary = get_dashboard_summary(session, "2026-06-21")

    assert summary.delivery_count == 1
    assert summary.open_item_count == 1
    assert summary.due_contact_count == 1
    assert summary.next_steps == (
        "Lieferliste fuer 2026-06-21 pruefen.",
        "Offene Posten kontrollieren und Zahlungseingaenge markieren.",
        "Faellige Kundenkontakte abarbeiten.",
    )


def test_day_lists_are_a_separate_section_and_follow_the_chosen_date():
    """Die Listen zum Stichtag stehen nicht mehr auf der Rechnungsseite (dort verdraengten sie die Arbeit)."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.report_panel import ReportPanel

    panel = ReportPanel(session_factory=None)

    assert not panel.isAncestorOf(panel.secondary_lists_tabs)
    assert panel.day_lists_section.isAncestorOf(panel.secondary_lists_tabs)
    assert panel.day_lists_section.isAncestorOf(panel.target_date)

    refreshed: list[str] = []
    panel.refresh_deliveries = lambda: refreshed.append("deliveries")
    panel.refresh_contacts = lambda: refreshed.append("contacts")
    panel.target_date.setDate(QDate(2026, 1, 2))
    assert refreshed == ["deliveries", "contacts"]


def test_payments_drive_status_and_remaining_amount(session, tmp_path):
    import pytest

    from getraenkeladen_tool.models import Customer, Document, OpenItem
    from getraenkeladen_tool.services.report_service import (
        delete_payment,
        list_payments,
        mark_open_item_paid,
        record_payment,
    )
    from getraenkeladen_tool.services.workload_service import get_workload_summary

    customer = Customer(name="Cafe Zahl", folder_path=str(tmp_path), is_active=True)
    session.add(customer)
    session.flush()
    document = Document(customer_id=customer.id, document_type="Rechnung", document_number="RE-Z1",
                        excel_path="a", pdf_path="b")
    session.add(document)
    session.flush()
    item = OpenItem(document_id=document.id, customer_name="Cafe Zahl", document_number="RE-Z1",
                    amount_cents=10000, payment_method="Ueberweisung", status="offen", due_date="2026-01-01")
    session.add(item)
    session.commit()

    record_payment(session, item.id, 3000, "2026-07-01", "Bar")
    assert item.status == "teilbezahlt"
    assert get_workload_summary(session).open_invoice_amount_cents == 7000
    work = list_invoice_worklist(session, "alle", "2026-07-02")[0]
    assert (work.paid_cents, work.remaining_cents) == (3000, 7000)
    assert work.status_bucket == "ueberfaellig"  # teilbezahlt, aber ueberfaellig

    mark_open_item_paid(session, item.id)
    assert item.status == "bezahlt"
    assert [p.amount_cents for p in list_payments(session, item.id)] == [3000, 7000]
    assert list_invoice_worklist(session, "alle", "2026-07-02") == []
    assert [w.document_number for w in list_invoice_worklist(session, "bezahlt", "2026-07-02")] == ["RE-Z1"]

    delete_payment(session, list_payments(session, item.id)[-1].id)
    assert item.status == "teilbezahlt"

    with pytest.raises(ValueError):
        record_payment(session, item.id, 0)


def test_overdue_filter_value_matches_service_bucket():
    """Vorher filterte die Oberflaeche nach "überfällig", der Dienst liefert "ueberfaellig"."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.report_panel import ReportPanel

    panel = ReportPanel(session_factory=None)
    values = [panel.invoice_status_filter.itemData(i) for i in range(panel.invoice_status_filter.count())]
    assert "ueberfaellig" in values
    assert "überfällig" not in values


def test_customer_invoice_warning_ignores_cancelled_and_counts_only_the_remainder(session, tmp_path: Path):
    # Gesamtpruefung 2026-10-11, F5: Stornierte Rechnungen zaehlten mit, Teilzahlungen nicht,
    # und nach dem Umbenennen des Kunden war die Warnung leer.
    from getraenkeladen_tool.models import Customer, OpenItem
    from getraenkeladen_tool.services.document_service import cancel_invoice
    from getraenkeladen_tool.services.report_service import record_payment

    customer = create_customer(
        session,
        CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), payment_method="Überweisung"),
    )
    first = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-1",
            delivery_date="2026-10-01",
            line_items=[DocumentLineItem(name="Wasser", quantity=10, unit_price_cents=1000)],
        ),
        assets={"excel"},
    )
    second = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-2",
            delivery_date="2026-10-01",
            line_items=[DocumentLineItem(name="Limo", quantity=5, unit_price_cents=1000)],
        ),
        assets={"excel"},
    )
    cancel_invoice(session, second.id, "GS-1")
    open_item = session.query(OpenItem).filter_by(document_id=first.id).one()
    record_payment(session, open_item.id, 9000)

    warning = get_customer_invoice_warning(session, customer.id)
    assert (warning.open_count, warning.amount_cents) == (1, 1000)

    session.get(Customer, customer.id).name = "Cafe Nord GmbH"
    session.commit()
    assert get_customer_invoice_warning(session, customer.id).open_count == 1


def test_record_payment_refuses_overpayment_unless_confirmed(session, tmp_path: Path):
    # Gesamtpruefung F6 / Dolibarr "Zahlungsbetrag uebersteigt ...": nicht still annehmen.
    import pytest

    from getraenkeladen_tool.models import OpenItem
    from getraenkeladen_tool.services.report_service import OverpaymentError, paid_cents, record_payment

    customer = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord")))
    invoice = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-1",
            delivery_date="2026-10-01",
            line_items=[DocumentLineItem(name="Wasser", quantity=10, unit_price_cents=1000)],
        ),
        assets={"excel"},
    )
    open_item = session.query(OpenItem).filter_by(document_id=invoice.id).one()

    with pytest.raises(OverpaymentError) as error:
        record_payment(session, open_item.id, 14000)
    assert error.value.overpaid_cents == 4000
    assert "40,00" in str(error.value)
    assert paid_cents(session, open_item.id) == 0

    record_payment(session, open_item.id, 14000, allow_overpayment=True)
    assert paid_cents(session, open_item.id) == 14000
