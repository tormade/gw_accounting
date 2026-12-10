from pathlib import Path

from openpyxl import load_workbook

from getraenkeladen_tool.schemas import (
    CustomerCreate,
    DepositReturnCreate,
    DocumentCreate,
    DocumentLineItem,
    OrderCreate,
    OrderLineCreate,
    ProductCreate,
)
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.document_archive_service import list_documents_by_type
from getraenkeladen_tool.services.document_archive_service import regenerate_document_asset
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.order_service import create_order, create_order_invoice
from getraenkeladen_tool.services.product_service import create_product


def test_list_documents_by_type_returns_existing_invoices_with_customer_and_paths(session, tmp_path: Path):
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
            document_number="RG-1001",
            delivery_date="2026-06-21",
            line_items=[DocumentLineItem(name="Wasser", quantity=2, unit_price_cents=1299)],
        ),
    )
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Lieferschein",
            document_number="LS-1001",
            delivery_date="2026-06-21",
            line_items=[DocumentLineItem(name="Wasser", quantity=2, unit_price_cents=1299)],
        ),
    )

    invoices = list_documents_by_type(session, "Rechnung")

    assert len(invoices) == 1
    assert invoices[0].document_number == "RG-1001"
    assert invoices[0].customer.name == "Cafe Nord"
    assert Path(invoices[0].excel_path).exists()
    assert Path(invoices[0].pdf_path).exists()


def test_list_documents_by_type_hides_released_numbers_and_sorts_newest_first(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Gasthof Sued",
            folder_path=str(tmp_path / "Kunden" / "Gasthof Sued"),
        ),
    )
    older = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Lieferschein",
            document_number="LS-1001",
            delivery_date="2026-06-20",
            line_items=[DocumentLineItem(name="Limo", quantity=1, unit_price_cents=1200)],
        ),
    )
    newer = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Lieferschein",
            document_number="LS-1002",
            delivery_date="2026-06-22",
            line_items=[DocumentLineItem(name="Spezi", quantity=1, unit_price_cents=1400)],
        ),
    )
    released = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Lieferschein",
            document_number="LS-1003",
            delivery_date="2026-06-23",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
    )
    released.number_released = True
    session.commit()

    delivery_notes = list_documents_by_type(session, "Lieferschein")

    assert [document.document_number for document in delivery_notes] == [newer.document_number, older.document_number]


def test_regenerate_document_asset_recreates_missing_pdf_with_existing_document_number(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        ),
    )
    product = create_product(
        session,
        ProductCreate(name="Wasser", unit="Kiste", standard_price_cents=1299),
    )
    order = create_order(
        session,
        OrderCreate(
            customer_id=customer.id,
            order_number="AUF-2001",
            order_date="2026-06-21",
            delivery_date="2026-06-22",
            lines=[OrderLineCreate(product_id=product.id, quantity=1, unit_price_cents=1299)],
        ),
    )
    document = create_order_invoice(
        session,
        order.id,
        "RG-2001",
        assets={"excel"},
    )
    pdf_path = Path(document.pdf_path)
    assert not pdf_path.exists()

    regenerated = regenerate_document_asset(session, document.id, "pdf")

    assert regenerated.document_number == "RG-2001"
    assert pdf_path.exists()


def test_regenerate_document_asset_uses_existing_excel_snapshot_not_changed_order(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        ),
    )
    product = create_product(
        session,
        ProductCreate(name="Wasser Original", unit="Kiste", standard_price_cents=1299),
    )
    order = create_order(
        session,
        OrderCreate(
            customer_id=customer.id,
            order_number="AUF-2002",
            order_date="2026-06-21",
            delivery_date="2026-06-22",
            lines=[OrderLineCreate(product_id=product.id, quantity=1, unit_price_cents=1299)],
        ),
    )
    document = create_order_invoice(session, order.id, "RG-2002", assets={"excel"})
    order.lines[0].product_name = "Nachtraeglich geaendert"
    session.commit()

    regenerate_document_asset(session, document.id, "pdf")

    pdf_text = Path(document.pdf_path).read_bytes().decode("latin-1")
    assert "Wasser Original" in pdf_text
    assert "Nachtraeglich geaendert" not in pdf_text


def test_regenerate_document_asset_reads_first_deposit_return_row_from_excel_snapshot(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        ),
    )
    product = create_product(
        session,
        ProductCreate(name="Wasser Original", unit="Kiste", standard_price_cents=1299),
    )
    order = create_order(
        session,
        OrderCreate(
            customer_id=customer.id,
            order_number="AUF-2003",
            order_date="2026-06-21",
            delivery_date="2026-06-22",
            lines=[OrderLineCreate(product_id=product.id, quantity=1, unit_price_cents=1299, deposit_cents=330)],
            deposit_returns=[DepositReturnCreate(name="Leergut Kiste 3,30", quantity=1, deposit_cents=330)],
        ),
    )
    document = create_order_invoice(session, order.id, "RG-2003", assets={"excel"})

    regenerate_document_asset(session, document.id, "pdf")

    pdf_text = Path(document.pdf_path).read_bytes().decode("latin-1")
    assert "Leergut Kiste 3,30" in pdf_text
    assert "-3,30" in pdf_text


def test_regenerate_document_asset_recreates_excel_from_stored_snapshot(session, tmp_path: Path):
    """Excel kann jetzt sicher neu erzeugt werden, weil der Snapshot die Quelle ist."""
    customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        ),
    )
    document = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Lieferschein",
            document_number="LS-2001",
            delivery_date="2026-06-22",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1299)],
        ),
        assets={"excel"},
    )
    excel_path = Path(document.excel_path)
    excel_path.unlink()

    regenerate_document_asset(session, document.id, "excel")

    assert excel_path.exists()
    workbook = load_workbook(excel_path, data_only=False)
    names = [row[1].value for row in workbook.active.iter_rows(min_row=13, max_row=30)]
    assert "Wasser" in names


def test_regenerate_pdf_without_excel_file_uses_snapshot(session, tmp_path: Path):
    """Der verbindliche Beleg haengt nicht mehr an der editierbaren Excel-Datei."""
    customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        ),
    )
    document = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RG-2010",
            delivery_date="2026-06-22",
            line_items=[DocumentLineItem(name="Apfelschorle Original", quantity=2, unit_price_cents=1499)],
        ),
    )
    Path(document.excel_path).unlink()
    Path(document.pdf_path).unlink()

    regenerate_document_asset(session, document.id, "pdf")

    pdf_path = Path(document.pdf_path)
    assert pdf_path.exists()
    assert "Apfelschorle Original" in pdf_path.read_bytes().decode("latin-1")


def test_regenerate_document_asset_prefers_snapshot_over_manually_changed_excel(session, tmp_path: Path):
    """Eine von Hand geaenderte Excel darf den verbindlichen Belegstand nicht kippen."""
    customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        ),
    )
    document = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RG-2011",
            delivery_date="2026-06-22",
            line_items=[DocumentLineItem(name="Original Position", quantity=1, unit_price_cents=1000)],
        ),
    )
    excel_path = Path(document.excel_path)
    workbook = load_workbook(excel_path)
    workbook.active.cell(row=13, column=2).value = "Von Hand veraendert"
    workbook.save(excel_path)

    regenerate_document_asset(session, document.id, "pdf")

    pdf_text = Path(document.pdf_path).read_bytes().decode("latin-1")
    assert "Original Position" in pdf_text
    assert "Von Hand veraendert" not in pdf_text


def test_regenerating_keeps_the_individual_delivery_fee(session, tmp_path, monkeypatch):
    """Vorher fiel ein frei gesetzter Betrag beim Neu-Erzeugen auf 3,90 EUR zurueck."""
    from getraenkeladen_tool.models import Customer, Product
    from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
    from getraenkeladen_tool.services import document_archive_service
    from getraenkeladen_tool.services.order_service import create_order, create_order_invoice

    customer = Customer(name="Cafe Fee", folder_path=str(tmp_path / "Kunden" / "Cafe Fee"), is_active=True)
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1299, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-FEE",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=1)],
        ),
    )
    invoice = create_order_invoice(session, order.id, "RE-FEE", delivery_fee_enabled=True, delivery_fee_cents=500)

    from getraenkeladen_tool.adapter import beleg_ausgabe

    captured = {}
    monkeypatch.setattr(
        beleg_ausgabe, "build_document_pdf", lambda *args, **kwargs: captured.setdefault("pdf", kwargs)
    )
    monkeypatch.setattr(
        beleg_ausgabe, "build_invoice_workbook", lambda *args, **kwargs: captured.setdefault("excel", kwargs)
    )
    document_archive_service.regenerate_document_asset(session, invoice.id, "pdf")
    document_archive_service.regenerate_document_asset(session, invoice.id, "excel")

    assert captured["pdf"]["delivery_fee_cents"] == 500
    assert captured["excel"]["delivery_fee_cents"] == 500


def test_regenerate_pdf_with_active_e_invoice(session, tmp_path: Path):
    # Der Weg "PDF neu erzeugen" mit aktiver E-Rechnung war ungetestet (falsch platzierter
    # Parameter lieferdatum). Jetzt: PDF entsteht, XML traegt Rechnungs- und Lieferdatum.
    from facturx import get_xml_from_pdf

    from getraenkeladen_tool.schemas import CompanyProfileUpdate
    from getraenkeladen_tool.services.company_profile_service import ensure_company_profile_seeded, update_company_profile
    from getraenkeladen_tool.services.settings_service import set_e_invoice_enabled

    ensure_company_profile_seeded(session)
    update_company_profile(
        session,
        CompanyProfileUpdate(
            legal_name="Getraenke Winklmeier GmbH", street="Hauptstr. 1", postal_code="85368", city="Moosburg",
            ust_id_nr="DE136695976", iban="DE89370400440532013000", bic="COBADEFFXXX",
        ),
    )
    set_e_invoice_enabled(session, True)
    customer = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
                                                       address="Marktplatz 4, 85354 Freising", payment_method="SEPA"))
    document = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id, document_type="Rechnung", document_number="RG-EINV",
            document_date="2026-10-11", delivery_date="2026-10-09",
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
        assets={"excel"},
    )
    regenerate_document_asset(session, document.id, "pdf")
    _name, xml_bytes = get_xml_from_pdf(Path(document.pdf_path).read_bytes(), check_xsd=True)
    xml_text = xml_bytes.decode("utf-8")
    assert ">20261011<" in xml_text and ">20261009<" in xml_text
    assert "<ram:TypeCode>59</ram:TypeCode>" in xml_text
