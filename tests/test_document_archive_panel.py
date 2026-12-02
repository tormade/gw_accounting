from pathlib import Path


def test_document_archive_panel_exposes_one_combined_document_list_and_actions():
    source = Path("src/getraenkeladen_tool/ui/document_archive_panel.py").read_text(encoding="utf-8")

    assert "class DocumentArchivePanel" in source
    assert "Alle Belege" in source
    assert "self.document_table" in source
    assert "self.document_filter = QComboBox()" in source
    assert "WorkspaceCard" not in source  # Q4.5: Liste ohne Rahmenkarten und Erklaersaetze
    assert "Kunde, Nummer oder Datum suchen" in source
    assert "Excel öffnen" in source
    assert "PDF öffnen" in source
    assert "Ordner öffnen" in source
    assert "Im Belegbereich öffnen" in source
    assert "Zugehörige Bestellung" in source
    assert "Die Excel-Datei wurde nicht gefunden." in source
    assert "Die PDF-Datei wurde nicht gefunden." in source
    assert "Der Kundenordner wurde nicht gefunden." in source
    assert "setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)" in source
    assert "setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)" in source
    assert "update_action_buttons" in source
    assert "button.setEnabled(False)" in source
    assert "clearSelection()" in source
    assert "Belege gefunden" in source
    assert "Keine Belege gefunden." in source
    assert "konnte nicht geöffnet werden" in source
    assert "customContextMenuRequested.connect" in source
    assert "show_document_context_menu" in source
    assert "PDF neu erzeugen" in source
    assert "Excel neu erzeugen" in source
    assert "Alle Aktionen stehen auch als Buttons bereit" not in source  # Q4.1: keine Bedienhinweis-Saetze
    assert "table.indexAt(position).row()" in source
    assert "table.setCurrentCell(clicked_row, 0)" in source
    assert "Zugehörige Bestellung öffnen" in source
    assert "document_open_requested = Signal(str, int)" in source
    assert "order_open_requested = Signal(int)" in source
    assert 'empty_text = "Keine Belege gefunden."' in source


def test_main_window_wires_document_archive_workspace_for_users():
    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "self.management_home_panel = ManagementHomePanel()" in source
    assert "stack.addWidget(self.document_archive_panel)" in source
    assert '"Belegarchiv": self.document_archive_panel' in source
    assert '"Belege"' not in source
    assert "from .document_archive_panel import DocumentArchivePanel" in source
    assert "self.document_archive_panel = DocumentArchivePanel" in source
    assert "self.pages.addWidget(self._scrollable_tab(self.document_archive_panel))" not in source
    assert "self.document_archive_panel.document_open_requested.connect(self.open_document_from_archive)" in source
    assert "self.document_archive_panel.order_open_requested.connect(self.open_order_for_id)" in source


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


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
