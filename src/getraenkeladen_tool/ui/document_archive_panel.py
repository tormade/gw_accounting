from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .components.search import passt
from .components.format import euro
from .components.data_table import DataTable, configure_columns, connect_search_enter
from .components.list_export import export_list_button
from ..services.belegausgabe_service import beleg_ausgeben, file_state
from ..services.daily_print_service import build_daily_print
from ..services.rechnungsmail_service import MAIL_ORDNER, sammel_rechnungsmail_entwuerfe
from ..services.sammelabrechnung_service import sammel_abrechnen, sammel_vorschau
from ..services.settings_service import get_auto_outputs
from ..services.tagesabschluss_service import tagesabschluss
from .background_task import run_with_progress
from .datenpflege_panel import PreviewDialog
from .date_input import ask_date
from ..services.document_archive_service import document_totals, list_documents_by_type, regenerate_document_asset
from ..services.document_event_service import describe_event, list_document_events
from ..services.order_service import latest_order_document_number
from ..kern.regeln import begriffe
from ..kern.regeln.scan import parse_lieferschein_scan
from .components.message_bar import report
from .components.screen_fit import fit_to_screen
from .date_input import to_display_date
from .file_open import open_in_file_manager
from .layouts import bind_table_height, ContentSurface, PageHeader, SelectionHint, set_button_role


DOCUMENT_ARCHIVE_COLUMNS = ("Art", "Datum", "Belegnummer", "Kunde", "Summe", "Dateien")
# Eigene, fachliche Spalten fuer den Bereich "Lieferscheine": statt dreier
# "vorhanden"-Spalten der Ruecklaufstatus; fehlende Dateien nur als Hinweis.
DELIVERY_NOTE_COLUMNS = ("Lieferdatum", "Lieferschein", "Kunde", "Summe", "Status", "Dateien")
DOCUMENT_ARCHIVE_ACTIONS = {
    "openExcelButton": "Excel öffnen",
    "openPdfButton": "PDF öffnen",
    "openFolderButton": "Ordner öffnen",
}
BELEGARCHIV_HELP_TEXT = (
    "Alle bisher erstellten Rechnungen und Lieferscheine an einem Ort, unabhängig vom Kunden.\n\n"
    "Oben suchen (Kunde, Nummer oder Datum) und über die Auswahl auf \"Nur Rechnungen\", "
    "\"Nur Lieferscheine\" oder \"Fehlende Dateien\" eingrenzen.\n\n"
    "Beleg anklicken, dann rechts Excel/PDF öffnen, in den Kundenordner springen oder direkt "
    "zur zugehörigen Bestellung wechseln."
)
LIEFERSCHEINE_HELP_TEXT = (
    "Alle bisher erstellten Lieferscheine, unabhängig vom Kunden. Die Spalte „Status“ "
    "zeigt „Geliefert“, solange die Rechnung fehlt, danach „Berechnet“ mit der Rechnungsnummer.\n\n"
    "Oben suchen (Kunde, Nummer oder Datum) oder auf „Ohne Rechnung“ eingrenzen.\n\n"
    "Zurückgebrachten Lieferschein anklicken und „Rücklauf abrechnen“ wählen: Die "
    "Mengen vom Lieferschein werden übernommen, Korrekturen eintragen, Rechnung erstellen.\n\n"
    "Kam alles so zurück wie geliefert? Mehrere Lieferscheine mit Strg-Klick markieren und "
    "„Mehrere wie geliefert abrechnen“ wählen – jeder bekommt seine Rechnung ohne Änderung.\n\n"
    "„Tagesdruck“ erzeugt Ladeliste und alle Lieferscheine eines Tages als ein PDF."
)


def _files_text(state: dict[str, bool]) -> str:
    """Belegausgabe: zeigt, was es gibt; "fehlt" nur fuer erzeugte, verschwundene Dateien."""
    missing = [label for label, key in (("PDF", "pdf_missing"), ("Excel", "excel_missing")) if state[key]]
    if missing:
        return "⚠ " + " und ".join(missing) + " fehlt"
    present = [label for label, key in (("PDF", "pdf"), ("Excel", "excel")) if state[key]]
    return " + ".join(present) if present else "–"


class DocumentArchivePanel(QWidget):
    document_open_requested = Signal(str, int)
    document_card_requested = Signal(int)
    order_open_requested = Signal(int)
    return_requested = Signal(int)
    back_requested = Signal()

    def __init__(
        self,
        session_factory=None,
        document_type_filter: str | None = None,
        page_title: str = "Belegarchiv",
        page_subtitle: str = (
            "Bisher erstellte Rechnungen und Lieferscheine finden, Excel/PDF öffnen "
            "oder direkt in den Kundenordner springen."
        ),
    ) -> None:
        super().__init__()
        self.session_factory = session_factory
        # Fest eingestellter Belegtyp fuer eigene Bereiche wie "Lieferscheine".
        self.document_type_filter = document_type_filter
        self.document_ids_by_row = {}
        self.documents_by_id = {}
        # Fachliche Merkmale je Tabellenzeile fuer die Filter (nicht aus Spaltentexten raten).
        self.row_flags: dict[int, dict] = {}
        self.document_action_buttons = []

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout
        # Nur die Verwaltung/Belegarchiv-Instanz (document_type_filter is None) ist ein
        # Unterbereich mit Weg zurueck - die Lieferscheine-Instanz (document_type_filter
        # gesetzt) ist selbst ein Hauptbereich in der Seitenleiste, braucht also keinen.
        # Kontexthilfe bekommen beide, ihr Text unterscheidet sich je Instanz.
        self.help_button = QPushButton("?")
        self.help_button.setObjectName("helpButton")
        set_button_role(self.help_button, "quiet")
        self.help_button.clicked.connect(self.show_help)
        if self.document_type_filter is None:
            self.back_button = QPushButton("Zurück zur Verwaltung")
            set_button_role(self.back_button, "quiet")
            self.back_button.clicked.connect(lambda _checked=False: self.back_requested.emit())
            header_actions = QWidget()
            header_actions_layout = QHBoxLayout(header_actions)
            header_actions_layout.setContentsMargins(0, 0, 0, 0)
            header_actions_layout.setSpacing(8)
            header_actions_layout.addWidget(self.back_button)
            header_actions_layout.addWidget(self.help_button)
            header_action = header_actions
        else:
            # Lieferscheine: Tagesdruck (Ladeliste + alle Lieferscheine eines Tages).
            self.print_day_button = QPushButton(f"{begriffe.TAGESDRUCK} …")
            self.print_day_button.setToolTip("Ladeliste und alle Lieferscheine eines Tages als ein PDF.")
            set_button_role(self.print_day_button, "secondary")
            self.print_day_button.clicked.connect(lambda _checked=False: self.print_day())
            header_actions = QWidget()
            header_actions_layout = QHBoxLayout(header_actions)
            header_actions_layout.setContentsMargins(0, 0, 0, 0)
            header_actions_layout.setSpacing(8)
            # Tagesabschluss: zurueck? abgerechnet? bezahlt? (Branchenvergleich Nr. 2)
            self.day_close_button = QPushButton("Tagesabschluss")
            set_button_role(self.day_close_button, "secondary")
            self.day_close_button.clicked.connect(lambda _checked=False: self.show_day_close())
            header_actions_layout.addWidget(self.day_close_button)
            header_actions_layout.addWidget(self.print_day_button)
            header_actions_layout.addWidget(self.help_button)
            header_action = header_actions
        # Ablage fuer den Tagesdruck, relativ zum Ablageordner (Einstellungen).
        self.daily_print_dir = Path("Tagesdruck")
        layout.addWidget(PageHeader(page_title, "", header_action))

        self.search_field = QLineEdit()
        self.search_field.setObjectName("tableSearchField")
        self.search_field.setPlaceholderText("Kunde, Nummer oder Datum suchen")
        self.document_filter = QComboBox()
        if self.document_type_filter is None:
            self.document_filter.addItem("Alle Belege", "all")
            self.document_filter.addItem("Nur Rechnungen", "Rechnung")
            self.document_filter.addItem("Nur Lieferscheine", "Lieferschein")
            self.document_filter.addItem("Nur Gutschriften", "Gutschrift")
        else:
            self.document_filter.addItem("Alle Lieferscheine", "all")
            self.document_filter.addItem("Ohne Rechnung", "return_open")
        self.document_filter.addItem("Ohne PDF", "no_pdf")
        self.document_filter.addItem("Fehlende Dateien", "missing")
        self.search_field.setClearButtonEnabled(True)
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)
        filter_row.addWidget(self.document_filter)
        filter_row.addWidget(self.search_field, 1)
        layout.addLayout(filter_row)

        self.document_table = self._document_table()
        self.document_table.bind_row_map(self.document_ids_by_row, self.row_flags)
        self.document_table.customContextMenuRequested.connect(
            lambda position: self.show_document_context_menu(self.document_table, self.document_ids_by_row, position)
        )
        # Liste ohne Rahmenkarte und Erklaersatz: Filter, Tabelle, Fusszeile mit Aktionen.
        self.document_table.empty_text = "Keine Belege gefunden."
        layout.addWidget(self.document_table)
        footer_row = QHBoxLayout()
        self.list_footer = QLabel("")
        self.document_table.attach_footer(
            self.list_footer,
            ("Lieferschein", "Lieferscheine") if self.is_delivery_note_list else ("Beleg", "Belege"),
            sum_column=3 if self.is_delivery_note_list else None,
        )
        footer_row.addWidget(self.list_footer)
        footer_row.addStretch()
        self.export_list_button = export_list_button(
            self, self.document_table, "Lieferscheine" if self.is_delivery_note_list else "Belege"
        )
        footer_row.addWidget(self.export_list_button)
        layout.addLayout(footer_row)
        # Aktionen in eigener Zeile - mit dem Sammelknopf passte alles in eine
        # Zeile nicht mehr auf ein Laptop-Fenster.
        action_row = self._action_row(self.document_table, self.document_ids_by_row, self.document_action_buttons)
        layout.addLayout(action_row)
        self.history_label = QLabel("")
        self.history_label.setObjectName("sectionSubtitle")
        self.history_label.setWordWrap(True)
        self.history_label.setVisible(False)
        layout.addWidget(self.history_label)

        self.status_label = QLabel("Noch keine Belege geladen.")
        self.status_label.setObjectName("muted")
        layout.addWidget(self.status_label)
        layout.addStretch()

        self.search_field.textChanged.connect(self.apply_search)
        self.document_filter.currentIndexChanged.connect(self.apply_search)
        self.document_table.itemSelectionChanged.connect(self.update_action_buttons)
        self.document_table.itemDoubleClicked.connect(lambda _item: self.request_card_for_selected())
        connect_search_enter(self.search_field, self.document_table, self._open_from_search_enter)
        self.refresh_archive()

    def _open_from_search_enter(self) -> None:
        """Bei QR-Scan (GW-LS:...) sofort in den offenen Ruecklauf springen; sonst Karte oeffnen."""
        scanned = parse_lieferschein_scan(self.search_field.text())
        if scanned is not None:
            row = self.document_table.currentRow()
            is_open_return = bool(self.row_flags.get(row, {}).get("return_open"))
            self.search_field.clear()
            if is_open_return:
                self.request_return_for_selected()
                return
        self.request_card_for_selected()

    def print_day(self) -> None:
        """Ladeliste + alle Lieferscheine eines Tages als ein PDF erzeugen und oeffnen."""
        target_date = self.ask_print_date()
        if not target_date or self.session_factory is None:
            return

        def _run() -> Path:
            session = self.session_factory()
            try:
                return build_daily_print(session, target_date, self.daily_print_dir)
            finally:
                session.close()

        try:
            path = run_with_progress(
                self,
                f"Tagesdruck für {to_display_date(target_date)} wird erstellt …",
                _run,
                title="Tagesdruck",
            )
        except ValueError as error:
            report(self, str(error), "info")
            return
        except Exception as error:  # noqa: BLE001 - Meldung statt Absturz
            report(self, f"Tagesdruck nicht möglich: {error}", "error")
            return
        self._open_url(path, path.name)
        self.refresh_archive()

    def ask_print_date(self) -> str | None:
        return ask_date(self, "Tagesdruck", "Lieferscheine vom")

    def request_card_for_selected(self) -> None:
        document_id = self._selected_document_id(self.document_table, self.document_ids_by_row, warn=False)
        if document_id is not None:
            self.document_card_requested.emit(document_id)

    def visible_document_ids(self) -> list[int]:
        return [
            self.document_ids_by_row[row]
            for row in range(self.document_table.rowCount())
            if not self.document_table.isRowHidden(row) and row in self.document_ids_by_row
        ]

    @property
    def is_delivery_note_list(self) -> bool:
        return self.document_type_filter == "Lieferschein"

    def _document_table(self) -> QTableWidget:
        if self.is_delivery_note_list:
            return self._delivery_note_table()
        table = DataTable(0, len(DOCUMENT_ARCHIVE_COLUMNS))
        table.setHorizontalHeaderLabels(DOCUMENT_ARCHIVE_COLUMNS)
        configure_columns(table, 3)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        bind_table_height(table, min_rows=4, max_rows=14)
        return table

    def _delivery_note_table(self) -> QTableWidget:
        table = DataTable(0, len(DELIVERY_NOTE_COLUMNS))
        table.set_status_column(4)
        table.setHorizontalHeaderLabels(DELIVERY_NOTE_COLUMNS)
        header = table.horizontalHeader()
        for column in range(len(DELIVERY_NOTE_COLUMNS)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        # Mehrere markieren (Strg/Umschalt) fuer das Abrechnen wie geliefert.
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        bind_table_height(table, min_rows=4, max_rows=14)
        return table

    def _action_row(self, table: QTableWidget, row_map: dict[int, int], buttons: list[QPushButton]) -> QHBoxLayout:
        row = QHBoxLayout()
        if self.is_delivery_note_list:
            self.return_button = QPushButton(begriffe.RUECKLAUF_ABRECHNEN)
            self.return_button.setObjectName("returnButton")
            set_button_role(self.return_button, "primary")
            self.return_button.setEnabled(False)
            self.return_button.clicked.connect(self.request_return_for_selected)
            row.addWidget(self.return_button)
            # Unveraendert zurueckgekommene Lieferscheine in einem Lauf abrechnen
            # (Vorschlag Automationen 3.4 b).
            self.batch_return_button = QPushButton(f"{begriffe.WIE_GELIEFERT_ABRECHNEN} …")
            set_button_role(self.batch_return_button, "secondary")
            self.batch_return_button.setEnabled(False)
            self.batch_return_button.setToolTip("Mehrere Lieferscheine mit Strg-Klick markieren; jeder bekommt seine Rechnung genau wie geliefert.")
            self.batch_return_button.clicked.connect(lambda _checked=False: self.bill_returns_as_delivered())
            row.addWidget(self.batch_return_button)
        excel_button = self._button("openExcelButton")
        pdf_button = self._button("openPdfButton")
        folder_button = self._button("openFolderButton")
        buttons.extend((excel_button, pdf_button, folder_button))
        # Sagt, warum die Knoepfe grau sind (vorher fuenf graue Knoepfe ohne Erklaerung).
        self.selection_hint = SelectionHint(
            "Erst einen Lieferschein anklicken – Doppelklick öffnet ihn."
            if self.is_delivery_note_list
            else "Erst einen Beleg anklicken – Doppelklick öffnet ihn.",
            table,
            (excel_button, pdf_button, folder_button)
            + ((self.return_button,) if self.is_delivery_note_list else ()),
        )
        row.addWidget(self.selection_hint, 1)
        excel_button.clicked.connect(lambda: self.open_selected_excel(table, row_map))
        pdf_button.clicked.connect(lambda: self.open_selected_pdf(table, row_map))
        folder_button.clicked.connect(lambda: self.open_selected_folder(table, row_map))
        row.addWidget(excel_button)
        row.addWidget(pdf_button)
        row.addWidget(folder_button)
        return row

    def _button(self, object_name: str) -> QPushButton:
        button = QPushButton(DOCUMENT_ARCHIVE_ACTIONS[object_name])
        button.setObjectName(object_name)
        set_button_role(button, "secondary")
        button.setEnabled(False)
        return button

    def show_help(self) -> None:
        title = "Hilfe: Belegarchiv" if self.document_type_filter is None else "Hilfe: Lieferscheine"
        text = BELEGARCHIV_HELP_TEXT if self.document_type_filter is None else LIEFERSCHEINE_HELP_TEXT
        QMessageBox.information(self, title, text)

    def refresh_archive(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        session = self.session_factory()
        try:
            if self.document_type_filter == "Lieferschein":
                invoices = []
                delivery_notes = list_documents_by_type(session, "Lieferschein")
            elif self.document_type_filter == "Rechnung":
                invoices = list_documents_by_type(session, "Rechnung")
                delivery_notes = []
            else:
                # Gutschriften erscheinen im Archiv zusammen mit den Rechnungen.
                invoices = [*list_documents_by_type(session, "Rechnung"), *list_documents_by_type(session, "Gutschrift")]
                delivery_notes = list_documents_by_type(session, "Lieferschein")
            invoice_numbers = {
                document.order_id: latest_order_document_number(session, document.order_id, "Rechnung")
                for document in delivery_notes
                if document.order_id is not None
            }
            totals = document_totals(session, [document.id for document in [*invoices, *delivery_notes]])
            self.documents_by_id = {
                document.id: {
                    "excel_path": Path(document.excel_path),
                    "pdf_path": Path(document.pdf_path),
                    "customer_name": document.customer.name,
                    "document_number": document.document_number,
                    "document_type": document.document_type,
                    "order_id": document.order_id,
                    "invoice_number": invoice_numbers.get(document.order_id),
                    "order_status": document.order.status if document.order is not None else None,
                    "total_cents": totals.get(document.id),
                }
                for document in [*invoices, *delivery_notes]
            }
            documents = sorted(
                [*invoices, *delivery_notes],
                key=lambda document: (document.delivery_date, document.document_type, document.document_number),
                reverse=True,
            )
            self._show_documents(self.document_table, self.document_ids_by_row, documents)
        finally:
            session.close()
        self.apply_search()
        if self.is_delivery_note_list:
            open_returns = sum(1 for flags in self.row_flags.values() if flags["return_open"])
            # Die Anzahl steht schon in der Fusszeile der Liste.
            self.status_label.setText(f"{open_returns} ohne Rechnung – noch abzurechnen." if open_returns else "")
        else:
            self.status_label.setText(f"{len(invoices)} Rechnungen und {len(delivery_notes)} Lieferscheine geladen.")

    def _show_documents(self, table: QTableWidget, row_map: dict[int, int], documents: list) -> None:
        row_map.clear()
        self.row_flags.clear()
        table.setRowCount(len(documents))
        for row, document in enumerate(documents):
            row_map[row] = document.id
            excel_path = Path(document.excel_path)
            pdf_path = Path(document.pdf_path)
            folder_path = excel_path.parent
            info = self.documents_by_id.get(document.id, {})
            return_open = (
                document.document_type == "Lieferschein"
                and info.get("invoice_number") is None
                and info.get("order_status") == "lieferauftrag_erstellt"
            )
            state = file_state(document)
            files_text = _files_text(state)
            self.row_flags[row] = {
                "type": document.document_type,
                # "Fehlend" heisst seit der Belegausgabe: schon erzeugt, aber verschwunden.
                "missing": state["pdf_missing"] or state["excel_missing"],
                "no_pdf": not state["pdf"],
                "return_open": return_open,
            }
            if self.is_delivery_note_list:
                total = info.get("total_cents")
                if info.get("invoice_number"):
                    return_text = f"{begriffe.BERECHNET} ({info['invoice_number']})"
                elif return_open:
                    return_text = begriffe.GELIEFERT
                else:
                    return_text = "–"
                self._set_row(
                    table,
                    row,
                    (
                        to_display_date(document.delivery_date),
                        document.document_number,
                        document.customer.name,
                        euro(total) if total is not None else "",
                        return_text,
                        files_text,
                    ),
                )
                continue
            total = info.get("total_cents")
            values = (
                document.document_type,
                to_display_date(document.delivery_date),
                document.document_number,
                document.customer.name,
                euro(total) if total is not None else "",
                files_text,
            )
            self._set_row(table, row, values)

    def _set_row(self, table: QTableWidget, row: int, values: tuple[str, ...]) -> None:
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setToolTip(value)
            table.setItem(row, column, item)

    def _status_text(self, excel_path: Path, pdf_path: Path, folder_path: Path) -> str:
        if excel_path.exists() and pdf_path.exists():
            return "Excel und PDF vorhanden"
        if not folder_path.exists():
            return "Ordner fehlt"
        missing = []
        if not excel_path.exists():
            missing.append("Excel fehlt")
        if not pdf_path.exists():
            missing.append("PDF fehlt")
        return ", ".join(missing)

    def apply_search(self) -> None:
        raw_query = self.search_field.text().strip()
        scanned = parse_lieferschein_scan(raw_query)
        query = (scanned or raw_query).lower()
        filter_value = self.document_filter.currentData()
        table = self.document_table
        table.clearSelection()
        visible_count = 0
        for row in range(table.rowCount()):
            row_matches = self._row_matches_query(table, row, query) and self._row_matches_filter(table, row, filter_value)
            table.setRowHidden(row, not row_matches)
            if row_matches:
                visible_count += 1
        self.update_action_buttons()
        if query:
            self.status_label.setText(f"{visible_count} Belege gefunden.")
        elif visible_count == 0:
            self.status_label.setText("Keine Belege gefunden. Filter oder Suche prüfen.")

    def _row_matches_filter(self, table: QTableWidget, row: int, filter_value: str) -> bool:
        flags = self.row_flags.get(row, {})
        if filter_value == "all":
            return True
        if filter_value == "missing":
            return bool(flags.get("missing"))
        if filter_value == "return_open":
            return bool(flags.get("return_open"))
        if filter_value == "no_pdf":
            return bool(flags.get("no_pdf"))
        return flags.get("type") == filter_value

    def _row_matches_query(self, table: QTableWidget, row: int, query: str) -> bool:
        texts = [table.item(row, column).text() for column in range(table.columnCount()) if table.item(row, column)]
        return passt(query, *texts)

    def _item_text(self, table: QTableWidget, row: int, column: int) -> str:
        item = table.item(row, column)
        return item.text() if item is not None else ""

    def open_selected_excel(self, table: QTableWidget, row_map: dict[int, int]) -> None:
        self._open_selected_path(table, row_map, "excel_path", "Die Excel-Datei wurde nicht gefunden.")

    def open_selected_pdf(self, table: QTableWidget, row_map: dict[int, int]) -> None:
        self._open_selected_path(table, row_map, "pdf_path", "Die PDF-Datei wurde nicht gefunden.")

    def open_selected_folder(self, table: QTableWidget, row_map: dict[int, int]) -> None:
        document = self._selected_document(table, row_map)
        if document is None:
            return
        folder_path = document["excel_path"].parent
        if not folder_path.exists():
            self._show_missing_file("Der Kundenordner wurde nicht gefunden.")
            return
        self._open_url(folder_path, "Ordner")

    def show_document_context_menu(self, table: QTableWidget, row_map: dict[int, int], position) -> None:
        clicked_row = table.indexAt(position).row()
        if clicked_row >= 0:
            table.setCurrentCell(clicked_row, 0)
        document = self._selected_document(table, row_map, warn=False)
        if document is None:
            return
        menu = QMenu(self)
        pdf_action = menu.addAction("PDF öffnen")
        excel_action = menu.addAction("Excel öffnen")
        folder_action = menu.addAction("Kundenordner öffnen")
        menu.addSeparator()
        regenerate_pdf_action = menu.addAction("PDF neu erzeugen")
        regenerate_excel_action = menu.addAction("Excel neu erzeugen")
        regenerate_pdf_action.setEnabled(not document["pdf_path"].exists())
        regenerate_excel_action.setEnabled(not document["excel_path"].exists())
        regenerate_pdf_action.setToolTip("Nur aktiv, wenn die PDF-Datei fehlt.")
        regenerate_excel_action.setToolTip("Nur aktiv, wenn die Excel-Datei fehlt.")
        menu.addSeparator()
        document_label = "Im Belegbereich öffnen"
        open_document_action = menu.addAction(document_label)
        open_order_action = menu.addAction("Zugehörige Bestellung öffnen")
        open_order_action.setEnabled(document["order_id"] is not None)
        selected = menu.exec(table.viewport().mapToGlobal(position))
        if selected == pdf_action:
            self.open_selected_pdf(table, row_map)
        elif selected == excel_action:
            self.open_selected_excel(table, row_map)
        elif selected == folder_action:
            self.open_selected_folder(table, row_map)
        elif selected == regenerate_pdf_action:
            self.regenerate_selected_asset(table, row_map, "pdf")
        elif selected == regenerate_excel_action:
            self.regenerate_selected_asset(table, row_map, "excel")
        elif selected == open_document_action:
            self.open_selected_document_workflow(document)
        elif selected == open_order_action and document["order_id"] is not None:
            self.order_open_requested.emit(document["order_id"])

    def regenerate_selected_asset(self, table: QTableWidget, row_map: dict[int, int], asset: str) -> None:
        document_id = self._selected_document_id(table, row_map)
        if document_id is None:
            return
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        session = self.session_factory()
        try:
            document = regenerate_document_asset(session, document_id, asset)
            document_number = document.document_number
        except Exception as error:
            QMessageBox.critical(
                self,
                "Datei konnte nicht neu erstellt werden",
                f"Die Datei konnte nicht neu erstellt werden.\n\nGrund: {error}\n\n"
                "Die vorhandenen Belegdaten wurden nicht verändert.",
            )
            self.status_label.setText(f"Neu-Erzeugung fehlgeschlagen: {error}")
            return
        finally:
            session.close()
        asset_label = "PDF" if asset == "pdf" else "Excel"
        self.refresh_archive()
        report(self, f"{asset_label} für {document_number} neu erstellt und im Kundenordner abgelegt.")

    def open_selected_document_workflow(self, document: dict) -> None:
        order_id = document.get("order_id")
        if order_id is None:
            QMessageBox.warning(
                self,
                "Bestellung nicht gefunden",
                "Die ursprüngliche Bestellung wurde nicht gefunden. Bitte Datei manuell prüfen.",
            )
            return
        self.document_open_requested.emit(document["document_type"], order_id)

    def _open_selected_path(self, table: QTableWidget, row_map: dict[int, int], path_key: str, error_message: str) -> None:
        """Belegausgabe: vorhandene Datei oeffnen, sonst aus dem gespeicherten Beleg erzeugen."""
        document_id = self._selected_document_id(table, row_map)
        if document_id is None:
            return
        asset = "pdf" if path_key == "pdf_path" else "excel"
        session = self.session_factory()
        try:
            path = beleg_ausgeben(session, document_id, asset, datev_upload_dir=getattr(self, "datev_upload_dir", None))
        except Exception as error:  # noqa: BLE001 - Meldung statt Absturz
            self._show_missing_file(f"{error_message} {error}")
            return
        finally:
            session.close()
        self._open_url(path, path.name)
        self.refresh_archive()

    def _selected_open_return_ids(self) -> list[int]:
        table = self.document_table
        rows = sorted({index.row() for index in table.selectionModel().selectedRows()})
        return [
            self.document_ids_by_row[row]
            for row in rows
            if not table.isRowHidden(row) and row in self.document_ids_by_row and self.row_flags.get(row, {}).get("return_open")
        ]

    def bill_returns_as_delivered(self) -> None:
        ids = self._selected_open_return_ids()
        if not ids or self.session_factory is None:
            return
        document_date = date.today().isoformat()
        session = self.session_factory()
        try:
            preview = sammel_vorschau(session, ids)
        finally:
            session.close()
        if not any(entry.ok for entry in preview):
            reasons = "; ".join(f"{entry.delivery_note_number}: {entry.reason}" for entry in preview)
            report(self, f"Nichts abzurechnen – {reasons}", "info")
            return
        self._batch_create_mail_drafts = False
        if not self.confirm_batch(preview, document_date):
            return
        create_mails = bool(getattr(self, "_batch_create_mail_drafts", False))
        datev_dir = getattr(self, "datev_upload_dir", None)

        def _run() -> tuple[list[str], int, int]:
            work_session = self.session_factory()
            try:
                invoices = sammel_abrechnen(
                    work_session,
                    preview,
                    document_date,
                    assets=get_auto_outputs(work_session, "Rechnung"),
                    datev_upload_dir=datev_dir,
                )
                numbers = [invoice.document_number for invoice in invoices]
                mail_count = 0
                mail_skipped = 0
                if create_mails and invoices:
                    mail_res = sammel_rechnungsmail_entwuerfe(
                        work_session,
                        [invoice.id for invoice in invoices],
                        ziel_ordner=MAIL_ORDNER,
                        datev_upload_dir=datev_dir,
                    )
                    mail_count = len(mail_res.erstellt)
                    mail_skipped = len(mail_res.ohne_mail)
                return numbers, mail_count, mail_skipped
            finally:
                work_session.close()

        try:
            numbers, mail_count, mail_skipped = run_with_progress(
                self,
                f"Erstelle {sum(1 for e in preview if e.ok)} Rechnungen …",
                _run,
                title=begriffe.WIE_GELIEFERT_ABRECHNEN,
            )
        except Exception as error:  # noqa: BLE001 - verstaendliche Meldung statt Absturz
            report(self, f"Abrechnung abgebrochen: {error}", "error")
            return
        msg = (
            f"{len(numbers)} Rechnungen erstellt: {numbers[0]} bis {numbers[-1]}."
            if len(numbers) > 1
            else f"Rechnung {numbers[0]} erstellt."
        )
        if mail_count:
            msg += f" {mail_count} Mail-Entwürfe vorbereitet"
            if mail_skipped:
                msg += f" ({mail_skipped} ohne E-Mail)"
            msg += "."
            open_in_file_manager(MAIL_ORDNER)
        report(self, msg)
        self.refresh_archive()

    def confirm_batch(self, preview, document_date: str) -> bool:
        rows = [
            (
                entry.delivery_note_number,
                entry.customer_name,
                euro(entry.total_cents),
                "wird berechnet" if entry.ok else entry.reason,
                entry.hint,
            )
            for entry in preview
        ]
        count = sum(1 for entry in preview if entry.ok)
        intro = (
            f"{count} Rechnungen mit Rechnungsdatum {to_display_date(document_date)} – Positionen, Pfand und "
            "Lieferpauschale genau wie auf dem Lieferschein. Nummern werden fortlaufend vergeben."
        )
        dialog = PreviewDialog(
            self,
            begriffe.WIE_GELIEFERT_ABRECHNEN,
            intro,
            ("Lieferschein", "Kunde", "Summe", "Ergebnis", "Hinweis"),
            rows,
        )
        mail_box = QCheckBox("Danach für Kunden mit Rechnungs-E-Mail direkt Mail-Entwürfe (.eml) anlegen")
        mail_box.setChecked(False)
        dialog.layout().insertWidget(dialog.layout().count() - 1, mail_box)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        self._batch_create_mail_drafts = accepted and mail_box.isChecked()
        return accepted

    def show_day_close(self) -> None:
        if self.session_factory is None:
            return
        target_date = ask_date(self, "Tagesabschluss", "Welcher Liefertag?", date.today().isoformat())
        if not target_date:
            return
        session = self.session_factory()
        try:
            rows = tagesabschluss(session, target_date)
        finally:
            session.close()
        DayCloseDialog(self, target_date, rows).exec()

    def _selected_document_id(self, table: QTableWidget, row_map: dict[int, int], warn: bool = True) -> int | None:
        row = table.currentRow()
        document_id = row_map.get(row)
        if document_id is None or not table.selectedItems() or table.isRowHidden(row):
            if warn:
                QMessageBox.warning(self, "Beleg auswählen", "Bitte zuerst einen Beleg in der Tabelle auswählen.")
            return None
        return document_id

    def _selected_document(self, table: QTableWidget, row_map: dict[int, int], warn: bool = True) -> dict | None:
        document_id = self._selected_document_id(table, row_map, warn=warn)
        if document_id is None:
            return None
        document = self.documents_by_id.get(document_id)
        if document is None:
            QMessageBox.warning(self, "Beleg nicht gefunden", "Der Beleg wurde nicht gefunden. Bitte die Liste aktualisieren.")
            return None
        return document

    def update_action_buttons(self) -> None:
        has_selection = self._has_visible_selection(self.document_table, self.document_ids_by_row)
        self._show_history(self.document_ids_by_row.get(self.document_table.currentRow()) if has_selection else None)
        self._set_action_buttons_enabled(self.document_action_buttons, has_selection)
        if self.is_delivery_note_list:
            row = self.document_table.currentRow()
            return_open = has_selection and bool(self.row_flags.get(row, {}).get("return_open"))
            self.return_button.setEnabled(return_open)
            if not has_selection:
                self.return_button.setToolTip(self.selection_hint.text())
            else:
                self.return_button.setToolTip("" if return_open else "Für diesen Lieferschein gibt es schon eine Rechnung.")
            open_count = len(self._selected_open_return_ids())
            self.batch_return_button.setEnabled(open_count > 0)
            self.batch_return_button.setText(
                f"{begriffe.WIE_GELIEFERT_ABRECHNEN} ({open_count}) …" if open_count > 1
                else f"{begriffe.WIE_GELIEFERT_ABRECHNEN} …"
            )

    def _show_history(self, document_id: int | None) -> None:
        if document_id is None or self.session_factory is None:
            self.history_label.setVisible(False)
            return
        session = self.session_factory()
        try:
            events = [describe_event(event) for event in list_document_events(session, document_id)]
        finally:
            session.close()
        self.history_label.setText("Verlauf: " + " · ".join(events) if events else "Verlauf: keine Einträge (Altbeleg).")
        self.history_label.setVisible(True)

    def request_return_for_selected(self) -> None:
        document = self._selected_document(self.document_table, self.document_ids_by_row)
        if document is None or document.get("order_id") is None:
            return
        self.return_requested.emit(document["order_id"])

    def _has_visible_selection(self, table: QTableWidget, row_map: dict[int, int]) -> bool:
        row = table.currentRow()
        return bool(table.selectedItems()) and row in row_map and not table.isRowHidden(row)

    def _set_action_buttons_enabled(self, buttons: list[QPushButton], enabled: bool) -> None:
        for button in buttons:
            button.setEnabled(enabled)

    def _open_url(self, path: Path, label: str) -> None:
        if not open_in_file_manager(path):
            self._show_missing_file(f"{label} konnte nicht geöffnet werden.")
            return
        self.status_label.setText(f"Geöffnet: {label}")

    def _show_missing_file(self, message: str) -> None:
        self.status_label.setText(message)
        QMessageBox.warning(
            self,
            "Datei nicht gefunden",
            f"{message}\n\nBitte prüfen, ob der Kundenordner verschoben wurde oder die Datei neu erstellt werden muss.",
        )


class DayCloseDialog(QDialog):
    """Tagesabschluss: alle Lieferscheine eines Tages, Fehlendes rot."""

    def __init__(self, parent, target_date: str, rows) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Tagesabschluss {to_display_date(target_date)}")
        fit_to_screen(self, 760, 460)
        layout = QVBoxLayout(self)
        done = sum(1 for row in rows if row.returned and row.paid)
        summary = QLabel(
            f"{len(rows)} Lieferscheine · {sum(1 for row in rows if row.returned)} berechnet · {done} bezahlt"
            if rows else "An diesem Tag gibt es keine Lieferscheine."
        )
        layout.addWidget(summary)
        self.table = DataTable(len(rows), 5)
        self.table.setHorizontalHeaderLabels(("Lieferschein", "Kunde", begriffe.BERECHNET, "Rechnung", begriffe.BEZAHLT))
        configure_columns(self.table, 1)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        red = QColor("#98211f")
        for index, row in enumerate(rows):
            values = (
                row.delivery_note_number,
                row.customer_name,
                "ja" if row.returned else "fehlt",
                row.invoice_number or "–",
                "ja" if row.paid else ("offen" if row.returned else "–"),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if value in ("fehlt", "offen"):
                    item.setForeground(red)
                self.table.setItem(index, column, item)
        layout.addWidget(self.table, 1)
        close = QPushButton("Schließen")
        set_button_role(close, "secondary")
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(close)
        layout.addLayout(row)
