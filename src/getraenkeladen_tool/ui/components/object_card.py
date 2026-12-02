"""Rahmen einer Objekt-Karte in der festen Dolibarr-Reihenfolge.

Kopfbanner -> Felder (links Stammdaten, rechts Betraege) -> Positionen ->
Aktionsleiste -> unten links Dateien und "Gehoert zu", rechts Verlauf.
Alle Karten (Bestellung, Lieferschein, Rechnung, Artikel) bauen darauf auf.
"""

import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..layouts import ContentSurface
from .action_bar import ActionBar
from .banner import ObjectBanner
from .data_table import DataTable, configure_columns
from .field_grid import FieldGrid
from .fortschritt import ProgressSteps


def _section_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("cardSectionTitle")
    return label


def _link_list_label() -> QLabel:
    label = QLabel("")
    label.setObjectName("cardLinks")
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
    return label


class CardSection(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("cardSection")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(18, 14, 18, 14)
        self.layout.setSpacing(10)


class ObjectCard(QWidget):
    """Basis fuer Karten. Unterklassen fuellen die Bereiche in ``load``."""

    back_requested = Signal()
    file_requested = Signal(str)
    link_requested = Signal(str)
    open_requested = Signal(int)

    def __init__(
        self,
        icon_name: str,
        back_label: str,
        line_columns: tuple[str, ...] = (),
        stretch_column: int = 0,
        embedded: bool = False,
    ) -> None:
        super().__init__()
        self.current_id: int | None = None
        self.navigation_ids: list[int] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        # Steckt die Karte in einer Seite mit eigenem Rand (z. B. Verwaltung > Artikel),
        # bekommt sie keinen zweiten Rand - sonst wirkt sie eingerueckt.
        surface = ContentSurface(0, 0, 0) if embedded else ContentSurface()
        root.addWidget(surface)
        self.surface = surface
        layout = surface.layout
        layout.setSpacing(14)

        self.banner = ObjectBanner(icon_name, back_label)
        layout.addWidget(self.banner)
        # Wo steht der Vorgang? Bestellt -> Geliefert -> Berechnet -> Bezahlt.
        self.progress = ProgressSteps()
        layout.addWidget(self.progress)

        fields = CardSection()
        columns = QHBoxLayout()
        columns.setSpacing(32)
        self.left_fields = FieldGrid()
        right_column = QVBoxLayout()
        right_column.setSpacing(10)
        self.right_fields = FieldGrid()
        right_column.addWidget(self.right_fields)
        self.right_extra = QVBoxLayout()
        self.right_extra.setSpacing(6)
        right_column.addLayout(self.right_extra)
        right_column.addStretch()
        columns.addWidget(self.left_fields, 1)
        columns.addLayout(right_column, 1)
        fields.layout.addLayout(columns)
        layout.addWidget(fields)

        self.lines_section = CardSection()
        self.lines_title = _section_title("Positionen")
        self.lines_table = DataTable(0, len(line_columns))
        if line_columns:
            self.lines_table.setHorizontalHeaderLabels(line_columns)
            configure_columns(self.lines_table, stretch_column)
        self.lines_table.empty_text = "Keine Positionen."
        self.lines_section.layout.addWidget(self.lines_title)
        self.lines_section.layout.addWidget(self.lines_table)
        layout.addWidget(self.lines_section)
        self.lines_section.setVisible(bool(line_columns))

        self.action_bar = ActionBar()
        layout.addWidget(self.action_bar)

        bottom = QGridLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setHorizontalSpacing(14)
        files_section = CardSection()
        self.files_title = _section_title("Dateien")
        files_section.layout.addWidget(self.files_title)
        self.files_label = _link_list_label()
        files_section.layout.addWidget(self.files_label)
        files_section.layout.addWidget(_section_title("Gehört zu"))
        self.links_label = _link_list_label()
        files_section.layout.addWidget(self.links_label)
        files_section.layout.addStretch()
        history_section = CardSection()
        history_section.layout.addWidget(_section_title("Verlauf"))
        self.history_label = QLabel("")
        self.history_label.setObjectName("cardHistory")
        self.history_label.setWordWrap(True)
        history_section.layout.addWidget(self.history_label)
        history_section.layout.addStretch()
        bottom.addWidget(files_section, 0, 0)
        bottom.addWidget(history_section, 0, 1)
        bottom.setColumnStretch(0, 1)
        bottom.setColumnStretch(1, 1)
        self.bottom_widget = QWidget()
        self.bottom_widget.setLayout(bottom)
        layout.addWidget(self.bottom_widget)

        self.status_label = QLabel("")
        self.status_label.setObjectName("muted")
        layout.addWidget(self.status_label)
        layout.addStretch()

        self.banner.back_requested.connect(self.back_requested.emit)
        self.banner.previous_requested.connect(lambda: self._step(-1))
        self.banner.next_requested.connect(lambda: self._step(1))
        self.banner.link_activated.connect(self.link_requested.emit)
        self.files_label.linkActivated.connect(self.file_requested.emit)
        self.links_label.linkActivated.connect(self.link_requested.emit)

    # --- Navigation zwischen Datensaetzen der zuletzt gezeigten Liste ---------------

    def set_navigation_ids(self, ids: list[int]) -> None:
        self.navigation_ids = list(ids)
        self._update_navigation()

    def _update_navigation(self) -> None:
        if self.current_id in self.navigation_ids:
            self.banner.set_navigation(self.navigation_ids.index(self.current_id), len(self.navigation_ids))
        else:
            self.banner.set_navigation(None, 0)

    def _step(self, delta: int) -> None:
        if self.current_id not in self.navigation_ids:
            return
        index = self.navigation_ids.index(self.current_id) + delta
        if 0 <= index < len(self.navigation_ids):
            self.open_requested.emit(self.navigation_ids[index])

    # --- Bereiche fuellen -------------------------------------------------------------

    def set_progress(self, stand) -> None:
        """stand: VorgangsStand oder None (dann bleibt die Anzeige weg)."""
        if stand is None:
            self.progress.set_steps((), "")
        else:
            self.progress.set_steps(stand.schritte, stand.naechster_schritt)

    def set_files(self, files: list[tuple[str, str, bool]]) -> None:
        """files: (Beschriftung, Pfad, existiert)."""
        parts = []
        for label, path, exists in files:
            if exists:
                parts.append(f'<a href="{html.escape(path, quote=True)}">{html.escape(label)}</a>')
            else:
                parts.append(f'<span style="color:#98211f">{html.escape(label)} (Datei fehlt)</span>')
        self.files_label.setText("<br>".join(parts) if parts else "–")

    def set_links(self, links: list[tuple[str, str]]) -> None:
        """links: (Beschriftung, Schluessel wie "order:5" oder "document:7")."""
        parts = [f'<a href="{html.escape(key, quote=True)}">{html.escape(label)}</a>' for label, key in links]
        self.links_label.setText("<br>".join(parts) if parts else "–")

    def set_history(self, entries: list[str]) -> None:
        self.history_label.setText("<br>".join(html.escape(entry) for entry in entries) if entries else "Noch keine Einträge.")
        self.history_label.setTextFormat(Qt.TextFormat.RichText)

    def fill_lines(self, rows: list[tuple[str, ...]]) -> None:
        from PySide6.QtWidgets import QTableWidgetItem

        self.lines_table.setRowCount(len(rows))
        for row_index, values in enumerate(rows):
            for column, value in enumerate(values):
                self.lines_table.setItem(row_index, column, QTableWidgetItem(value))
