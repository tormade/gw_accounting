"""Belege speichern ohne Dateien, PDF/Excel per Knopf oder Automatik (Vorschlag Belegausgabe).

Wie Odoo/Dolibarr: Der Beleg ist der Datensatz, die PDF eine Ausgabe davon.
"""

import os
from pathlib import Path

from getraenkeladen_tool.models import Customer, Document, Product
from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem, OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.belegausgabe_service import beleg_ausgeben
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.order_service import create_order
from getraenkeladen_tool.services.settings_service import get_auto_outputs, set_auto_outputs


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _customer(session, tmp_path):
    customer = Customer(
        name="Cafe Nord",
        folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        is_active=True,
        payment_method="Überweisung",
        address="Marktplatz 4, 85354 Freising",
    )
    session.add(customer)
    session.commit()
    return customer


def _invoice_without_files(session, customer):
    return create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-1",
            document_date="2026-10-11",
            delivery_date="2026-10-09",
            line_items=[DocumentLineItem(name="Wasser", quantity=2, unit_price_cents=1000)],
        ),
        assets=set(),
    )


def test_document_can_be_saved_without_any_file(session, tmp_path):
    customer = _customer(session, tmp_path)
    invoice = _invoice_without_files(session, customer)

    assert not Path(invoice.pdf_path).exists() and not Path(invoice.excel_path).exists()
    assert invoice.pdf_created_at is None and invoice.excel_created_at is None
    # Kopfdaten sind am Beleg gespeichert (fuer jede spaetere Ausgabe gleich).
    assert invoice.customer_name == "Cafe Nord"
    assert invoice.customer_address == "Marktplatz 4, 85354 Freising"
    assert invoice.payment_method == "Überweisung"
    assert invoice.due_date == "2026-10-18"


def test_pdf_is_created_on_demand_and_then_kept(session, tmp_path):
    from pypdf import PdfReader

    customer = _customer(session, tmp_path)
    invoice = _invoice_without_files(session, customer)
    customer.address = "Neue Str. 9, 85356 Freising"
    session.commit()

    path = beleg_ausgeben(session, invoice.id, "pdf")
    assert path == Path(invoice.pdf_path) and path.exists()
    session.refresh(invoice)
    assert invoice.pdf_created_at is not None
    with PdfReader(path) as reader:
        text = "".join(page.extract_text() for page in reader.pages)
    assert "Marktplatz 4" in text and "Neue Str." not in text  # Anschrift vom Rechnungstag

    first_mtime = path.stat().st_mtime_ns
    assert beleg_ausgeben(session, invoice.id, "pdf") == path
    assert path.stat().st_mtime_ns == first_mtime  # festgeschrieben, nicht neu erzeugt


def test_first_invoice_pdf_goes_to_datev(session, tmp_path):
    customer = _customer(session, tmp_path)
    invoice = _invoice_without_files(session, customer)
    datev = tmp_path / "datev"

    beleg_ausgeben(session, invoice.id, "pdf", datev_upload_dir=datev)

    session.refresh(invoice)
    assert invoice.datev_export_path is not None
    assert Path(invoice.datev_export_path).exists()
    assert "2026-10" in invoice.datev_export_path


def test_excel_on_demand(session, tmp_path):
    customer = _customer(session, tmp_path)
    invoice = _invoice_without_files(session, customer)
    path = beleg_ausgeben(session, invoice.id, "excel")
    assert path.exists() and path.suffix == ".xlsx"


def test_auto_output_settings_defaults(session):
    assert get_auto_outputs(session, "Rechnung") == {"pdf"}
    assert get_auto_outputs(session, "Gutschrift") == {"pdf"}
    assert get_auto_outputs(session, "Lieferschein") == set()
    set_auto_outputs(session, "Lieferschein", {"pdf", "excel"})
    assert get_auto_outputs(session, "Lieferschein") == {"pdf", "excel"}


def _order(session, tmp_path, number="AUF-1"):
    customer = session.query(Customer).first() or _customer(session, tmp_path)
    product = session.query(Product).first()
    if product is None:
        product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
        session.add(product)
        session.commit()
    return create_order(
        session,
        OrderCreate(order_number=number, customer_id=customer.id, order_date="2026-10-01",
                    delivery_date="2026-10-02", lines=[OrderLineCreate(product_id=product.id, quantity=1)]),
    )


def test_invoice_dialog_follows_the_auto_settings(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import _create_document_in_background, InvoicePanel

    order = _order(session, tmp_path)
    panel = InvoicePanel(session_factory=lambda: session)
    panel.select_order(order.id)
    panel.document_number.setText("RE-77")
    request = panel._document_creation_request(panel.auto_assets())
    assert set(request.assets) == {"pdf"}

    result = _create_document_in_background(lambda: session, InvoicePanel._create_document_for_order, request)
    document = session.get(Document, result.document_id)
    assert Path(document.pdf_path).exists()
    assert not Path(document.excel_path).exists()
    assert result.output_warnings == ()


def test_delivery_note_saved_without_files_by_default(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import _create_document_in_background, DeliveryNotePanel

    order = _order(session, tmp_path, "AUF-2")
    panel = DeliveryNotePanel(session_factory=lambda: session)
    panel.select_order(order.id)
    panel.document_number.setText("LS-77")
    request = panel._document_creation_request(panel.auto_assets())
    assert set(request.assets) == set()

    result = _create_document_in_background(lambda: session, DeliveryNotePanel._create_document_for_order, request)
    document = session.get(Document, result.document_id)
    assert not Path(document.pdf_path).exists() and not Path(document.excel_path).exists()


def test_failing_output_keeps_the_saved_document(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.services import belegausgabe_service
    from getraenkeladen_tool.ui.document_workflow_panel import _create_document_in_background, InvoicePanel

    order = _order(session, tmp_path, "AUF-3")
    panel = InvoicePanel(session_factory=lambda: session)
    panel.select_order(order.id)
    panel.document_number.setText("RE-78")
    request = panel._document_creation_request({"pdf"})

    def broken(*_args, **_kwargs):
        raise ValueError("Die Datei „RE-78.pdf“ ist gerade geöffnet.")

    monkeypatch.setattr(belegausgabe_service, "regenerate_document_asset", broken)
    result = _create_document_in_background(lambda: session, InvoicePanel._create_document_for_order, request)

    assert session.get(Document, result.document_id).document_number == "RE-78"
    assert result.output_warnings and "geöffnet" in result.output_warnings[0]


def test_card_pdf_button_creates_and_opens(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.cards.document_cards import InvoiceCard

    customer = _customer(session, tmp_path)
    invoice = _invoice_without_files(session, customer)
    card = InvoiceCard(session_factory=lambda: session)
    opened = []
    monkeypatch.setattr(card, "_open_file", lambda path: opened.append(path))
    card.load(invoice.id)
    assert card.action_bar.button("pdf").isEnabled()

    card.open_pdf()
    assert opened == [invoice.pdf_path]
    assert Path(invoice.pdf_path).exists()


def test_archive_shows_which_files_exist(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_archive_panel import DocumentArchivePanel

    customer = _customer(session, tmp_path)
    invoice = _invoice_without_files(session, customer)
    panel = DocumentArchivePanel(session_factory=lambda: session)
    files = {panel.document_table.item(row, 2).text(): panel.document_table.item(row, 5).text()
             for row in range(panel.document_table.rowCount())}
    assert files["RE-1"] == "–"

    beleg_ausgeben(session, invoice.id, "pdf")
    panel.refresh_archive()
    files = {panel.document_table.item(row, 2).text(): panel.document_table.item(row, 5).text()
             for row in range(panel.document_table.rowCount())}
    assert files["RE-1"] == "PDF"


def test_settings_page_edits_the_auto_outputs(session):
    _app()
    from getraenkeladen_tool.ui.program_settings_panel import ProgramSettingsPanel

    panel = ProgramSettingsPanel(session_factory=lambda: session)
    panel.refresh()
    assert panel.auto_output_boxes[("Rechnung", "pdf")].isChecked()
    assert not panel.auto_output_boxes[("Rechnung", "excel")].isChecked()
    assert not panel.auto_output_boxes[("Lieferschein", "pdf")].isChecked()

    panel.auto_output_boxes[("Lieferschein", "pdf")].setChecked(True)
    panel.auto_output_boxes[("Rechnung", "excel")].setChecked(True)
    panel.save_button.click()
    assert get_auto_outputs(session, "Lieferschein") == {"pdf"}
    assert get_auto_outputs(session, "Rechnung") == {"pdf", "excel"}


def test_credit_note_follows_the_auto_settings(session, tmp_path):
    from getraenkeladen_tool.services.document_service import cancel_invoice

    customer = _customer(session, tmp_path)
    invoice = _invoice_without_files(session, customer)
    credit_note = cancel_invoice(session, invoice.id, "GS-1", assets=set())
    assert not Path(credit_note.pdf_path).exists()
    beleg_ausgeben(session, credit_note.id, "pdf")
    assert Path(credit_note.pdf_path).exists()


def test_archive_buttons_create_a_missing_file_and_filter_without_pdf(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.document_archive_panel import DocumentArchivePanel

    customer = _customer(session, tmp_path)
    invoice = _invoice_without_files(session, customer)
    panel = DocumentArchivePanel(session_factory=lambda: session)
    panel.document_filter.setCurrentIndex(panel.document_filter.findData("no_pdf"))
    visible = [row for row in range(panel.document_table.rowCount()) if not panel.document_table.isRowHidden(row)]
    assert [panel.document_table.item(row, 2).text() for row in visible] == ["RE-1"]

    opened = []
    monkeypatch.setattr(panel, "_open_url", lambda path, label: opened.append(Path(path)))
    panel.document_table.selectRow(visible[0])
    panel.open_selected_pdf(panel.document_table, panel.document_ids_by_row)
    assert opened == [Path(invoice.pdf_path)] and Path(invoice.pdf_path).exists()


def test_card_lists_only_existing_or_vanished_files(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.cards.document_cards import InvoiceCard

    customer = _customer(session, tmp_path)
    invoice = _invoice_without_files(session, customer)
    card = InvoiceCard(session_factory=lambda: session)
    card.load(invoice.id)
    assert "fehlt" not in card.files_label.text()
    assert "Noch keine Datei" in card.files_label.text()

    beleg_ausgeben(session, invoice.id, "pdf")
    Path(invoice.pdf_path).unlink()
    card.load(invoice.id)
    assert "Datei fehlt" in card.files_label.text()
