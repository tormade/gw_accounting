def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_document_archive_panel_exposes_one_combined_document_list_and_actions():
    from PySide6.QtWidgets import QAbstractItemView, QComboBox, QPushButton

    from getraenkeladen_tool.ui.document_archive_panel import DocumentArchivePanel
    from getraenkeladen_tool.ui.main_window import MainWindow

    _app()
    panel = DocumentArchivePanel(session_factory=None)
    assert isinstance(panel.document_filter, QComboBox)
    assert panel.document_table.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers
    assert panel.document_table.selectionBehavior() == QAbstractItemView.SelectionBehavior.SelectRows
    excel_btn = panel.findChild(QPushButton, "openExcelButton")
    pdf_btn = panel.findChild(QPushButton, "openPdfButton")
    folder_btn = panel.findChild(QPushButton, "openFolderButton")
    assert excel_btn is not None and excel_btn.text() == "Excel öffnen" and excel_btn.isEnabled() is False
    assert pdf_btn is not None and pdf_btn.text() == "PDF öffnen" and pdf_btn.isEnabled() is False
    assert folder_btn is not None and folder_btn.text() == "Ordner öffnen"

    window = MainWindow(session_factory=None)
    window.open_management_section("Belegarchiv")
    assert window.management_workspace.currentWidget() is window.document_archive_panel


def test_document_archive_panel_back_button_only_for_the_belegarchiv_instance():
    _app()
    from unittest.mock import Mock
    from getraenkeladen_tool.ui.document_archive_panel import DocumentArchivePanel

    belegarchiv = DocumentArchivePanel(session_factory=None)
    spy = Mock()
    belegarchiv.back_requested.connect(spy)
    belegarchiv.back_button.click()
    spy.assert_called_once()

    lieferscheine = DocumentArchivePanel(
        session_factory=None,
        document_type_filter="Lieferschein",
        page_title="Lieferscheine",
    )
    assert not hasattr(lieferscheine, "back_button")


def test_document_archive_lists_sum_and_file_state_in_compact_columns(session, tmp_path):
    _app()
    from getraenkeladen_tool.models import Customer, Product
    from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
    from getraenkeladen_tool.services.order_service import create_order, create_order_delivery_order, create_order_invoice
    from getraenkeladen_tool.ui.document_archive_panel import DOCUMENT_ARCHIVE_COLUMNS, DocumentArchivePanel

    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True)
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-1",
            customer_id=customer.id,
            order_date="2026-07-01",
            delivery_date="2026-07-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=2, deposit_cents=300)],
        ),
    )
    create_order_delivery_order(session, order.id, "LS-1", assets={"excel"})
    create_order_invoice(session, order.id, "RE-1", assets={"excel"})

    panel = DocumentArchivePanel(session_factory=lambda: session)
    table = panel.document_table

    assert DOCUMENT_ARCHIVE_COLUMNS == ("Art", "Datum", "Belegnummer", "Kunde", "Summe", "Dateien")
    assert table.verticalHeader().isVisible() is False
    rows = {table.item(row, 2).text(): (table.item(row, 4).text(), table.item(row, 5).text()) for row in range(table.rowCount())}
    # Nur Excel erzeugt: Seit der Belegausgabe ist eine nie erzeugte PDF kein Fehler,
    # die Spalte zeigt, was es gibt ("fehlt" nur fuer erzeugte, verschwundene Dateien).
    assert rows["RE-1"] == ("26,00 €", "Excel")
    assert rows["LS-1"][1] == "Excel"
    app = _app()
    app.processEvents()
    assert panel.list_footer.text() == "2 Belege"

    panel.document_filter.setCurrentIndex(panel.document_filter.findData("Rechnung"))
    app.processEvents()
    assert panel.list_footer.text() == "1 Beleg"
