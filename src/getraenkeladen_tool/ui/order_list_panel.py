"""Auftragsliste: Einstieg in den Bereich "Auftraege" (Dolibarr-Muster Liste -> Karte).

Vorher oeffnete "Auftraege" direkt eine leere Eingabemaske; eine Uebersicht aller
offenen Bestellungen gab es nicht. Neue Bestellungen beginnen weiterhin beim
Kunden (Hauptweg laut Zielbild) - der Knopf hier fuehrt deshalb zur Kundensuche.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .components.search import passt
from .components.data_table import DataTable, configure_columns, connect_search_enter
from .components.list_export import export_list_button
from ..kern.regeln import begriffe
from ..kern.regeln import status as status_regeln
from ..services.order_service import list_order_overview
from .components.format import euro
from .date_input import to_display_date
from .layouts import ContentSurface, PageHeader, SelectionHint, bind_empty_state_hint, bind_table_height, set_button_role

ORDER_LIST_COLUMNS = ("Lieferdatum", "Bestellung", "Kunde", "Positionen", "Summe", "Status")
ORDER_LIST_FILTERS = (
    ("offen", begriffe.BESTELLT),
    ("lieferschein", begriffe.GELIEFERT),
    ("berechnet", begriffe.BERECHNET),
    ("alle", "Alle"),
)
# Was der Reiter zeigt - als Tooltip, damit die Worte kurz bleiben.
ORDER_LIST_FILTER_HINTS = {
    "offen": "Gespeichert, noch ohne Lieferschein.",
    "lieferschein": "Lieferschein erstellt, noch ohne Rechnung.",
    "berechnet": "Rechnung erstellt.",
    "alle": "Alle nicht archivierten Bestellungen.",
}
ORDER_LIST_HELP_TEXT = (
    "Alle nicht archivierten Bestellungen. Oben nach Zustand filtern, im Suchfeld "
    "nach Kunde, Nummer oder Datum suchen. Doppelklick öffnet die Bestellung.\n\n"
    "Bestellt = gespeichert, noch ohne Lieferschein. Geliefert = Lieferschein erstellt, "
    "noch ohne Rechnung. Berechnet = Rechnung erstellt."
)


class OrderListPanel(QWidget):
    order_open_requested = Signal(int)
    new_order_requested = Signal()

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.order_ids_by_row: dict[int, int] = {}

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        self.new_order_button = QPushButton("Neue Bestellung")
        set_button_role(self.new_order_button, "primary")
        self.new_order_button.setToolTip("Neue Bestellungen beginnen beim Kunden: Kunde suchen, dann „Bestellung neu“.")
        header_actions = QWidget()
        header_actions_layout = QHBoxLayout(header_actions)
        header_actions_layout.setContentsMargins(0, 0, 0, 0)
        header_actions_layout.addWidget(self.new_order_button)
        layout.addWidget(PageHeader("Bestellungen", "", header_actions))

        self.filter_bar = QTabBar()
        self.filter_bar.setExpanding(False)
        for key, label in ORDER_LIST_FILTERS:
            index = self.filter_bar.addTab(label)
            self.filter_bar.setTabToolTip(index, ORDER_LIST_FILTER_HINTS[key])
        self.search_field = QLineEdit()
        self.search_field.setObjectName("tableSearchField")
        self.search_field.setPlaceholderText("Kunde, Bestellnummer oder Datum suchen")
        self.search_field.setClearButtonEnabled(True)
        layout.addWidget(self.filter_bar)
        layout.addWidget(self.search_field)

        self.table = DataTable(0, len(ORDER_LIST_COLUMNS))
        self.table.setHorizontalHeaderLabels(ORDER_LIST_COLUMNS)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        configure_columns(self.table, 2)
        self.table.set_status_column(5)
        self.table.bind_row_map(self.order_ids_by_row)
        self.table.empty_text = "Keine Bestellungen in dieser Ansicht."
        bind_table_height(self.table, min_rows=6, max_rows=18)
        layout.addWidget(self.table)

        action_row = QHBoxLayout()
        self.list_footer = QLabel("")
        self.table.attach_footer(self.list_footer, ("Bestellung", "Bestellungen"), sum_column=4)
        action_row.addWidget(self.list_footer)
        action_row.addStretch()
        self.export_list_button = export_list_button(self, self.table, "Bestellungen")
        action_row.addWidget(self.export_list_button)
        self.open_button = QPushButton("Öffnen")
        set_button_role(self.open_button, "secondary")
        self.open_button.setEnabled(False)
        action_row.addWidget(self.open_button)
        self.selection_hint = SelectionHint(
            "Bestellung anklicken, dann „Öffnen“ – oder Doppelklick.", self.table, (self.open_button,)
        )
        action_row.insertWidget(action_row.count() - 2, self.selection_hint)
        layout.addLayout(action_row)

        self.status_label = QLabel("")
        self.status_label.setObjectName("muted")
        layout.addWidget(self.status_label)
        layout.addStretch()

        self.filter_bar.currentChanged.connect(lambda _index: self.refresh())
        self.search_field.textChanged.connect(self.apply_search)
        self.table.itemSelectionChanged.connect(
            lambda: self.open_button.setEnabled(self.selected_order_id() is not None)
        )
        self.table.itemDoubleClicked.connect(lambda _item: self.open_selected())
        self.open_button.clicked.connect(self.open_selected)
        connect_search_enter(self.search_field, self.table, self.open_selected)
        self.new_order_button.clicked.connect(lambda _checked=False: self.new_order_requested.emit())

    def current_filter(self) -> str:
        return ORDER_LIST_FILTERS[max(self.filter_bar.currentIndex(), 0)][0]

    def set_filter(self, key: str) -> None:
        for index, (candidate, _label) in enumerate(ORDER_LIST_FILTERS):
            if candidate == key:
                self.filter_bar.setCurrentIndex(index)
                self.refresh()
                return

    def refresh(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            rows = list_order_overview(session, self.current_filter())
        finally:
            session.close()
        self.show_rows(rows)

    def show_rows(self, rows) -> None:
        self.order_ids_by_row.clear()
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(rows))
            for row_index, row in enumerate(rows):
                self.order_ids_by_row[row_index] = row.order_id
                slot = f" {row.delivery_slot}" if row.delivery_slot else ""
                values = (
                    f"{to_display_date(row.delivery_date)}{slot}",
                    row.order_number,
                    row.customer_name,
                    str(row.delivered_positions),
                    euro(row.total_cents),
                    status_regeln.anzeige(row.status),
                )
                for column, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    if column in (3, 4):
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.table.setItem(row_index, column, item)
        finally:
            self.table.setUpdatesEnabled(True)
        self.apply_search()
        # Die Anzahl steht in der Fusszeile der Liste; die Statuszeile bleibt fuer Meldungen.
        self.status_label.setText("")

    def apply_search(self, _text: str = "") -> None:
        query = self.search_field.text()
        for row in range(self.table.rowCount()):
            texts = [self.table.item(row, column).text() for column in range(self.table.columnCount())]
            self.table.setRowHidden(row, not passt(query, *texts))

    def visible_order_ids(self) -> list[int]:
        return [
            self.order_ids_by_row[row]
            for row in range(self.table.rowCount())
            if not self.table.isRowHidden(row) and row in self.order_ids_by_row
        ]

    def selected_order_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0 or self.table.isRowHidden(row):
            return None
        return self.order_ids_by_row.get(row)

    def open_selected(self) -> None:
        order_id = self.selected_order_id()
        if order_id is None:
            self.status_label.setText("Bitte zuerst eine Bestellung in der Liste anklicken.")
            return
        self.order_open_requested.emit(order_id)
