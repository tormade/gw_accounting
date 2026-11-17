"""Datenliste nach Dolibarr-Muster (myobject_list.php).

Ein ``QTableWidget`` mit den festen Bestandteilen professioneller Listen:
keine Zeilennummern, Sortieren per Klick auf den Spaltenkopf (Betraege und
Daten numerisch, nicht als Text), Betraege rechtsbuendig, Status als Plakette,
Enter/Doppelklick oeffnet, ein Leerzustand und eine Fusszeile mit Anzahl und
Summe.

Die Klasse bleibt API-kompatibel zu ``QTableWidget``. Panels, die Zeilen ueber
Woerterbuecher "Zeile -> ID" zuordnen, melden diese mit ``bind_row_map`` an;
beim Sortieren werden sie mit umsortiert, ebenso ausgeblendete Zeilen.
"""

import re

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
)

from ...kern.regeln.betrag import anzeige_betrag_cents
from .format import euro

ROW_HEIGHT = 30
SORT_ROLE = Qt.ItemDataRole.UserRole + 41
ROW_TAG_ROLE = Qt.ItemDataRole.UserRole + 42

_DATE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})(.*)$")
_INT = re.compile(r"^-?\d+$")

# Status-Plaketten: Textanfang -> Ton (Farben wie StatusPill im Theme).
STATUS_TONES = (
    ("überfällig", "kritisch"),
    ("fehlt", "kritisch"),
    ("storniert", "storniert"),
    ("teilbezahlt", "warnung"),
    ("heute fällig", "warnung"),
    ("bestellt", "neutral"),
    ("geliefert", "offen"),
    ("offen", "offen"),
    ("berechnet", "erledigt"),
    ("bezahlt", "erledigt"),
    ("abgerechnet", "erledigt"),
    ("aktiv", "erledigt"),
    ("erledigt", "erledigt"),
    ("bestätigt", "erledigt"),
    ("ok", "erledigt"),
    ("archiviert", "neutral"),
)
TONE_COLORS = {
    "offen": ("#e4edff", "#17427e"),
    "warnung": ("#fdf3d0", "#7a5300"),
    "kritisch": ("#ffe3e1", "#98211f"),
    "erledigt": ("#dff2e4", "#1d5a30"),
    "neutral": ("#ececea", "#4a4d50"),
    "storniert": ("#ececea", "#6e6e73"),
}


def euro_cents_from_text(value: str) -> int | None:
    return anzeige_betrag_cents(value)


def sort_key(value: str) -> tuple:
    """Sortierschluessel: Zahlen und Daten numerisch, Text ohne Gross/Klein."""
    text = (value or "").strip()
    cents = euro_cents_from_text(text)
    if cents is not None:
        return (0, cents, "")
    date_match = _DATE.match(text)
    if date_match:
        day, month, year, rest = date_match.groups()
        return (0, int(f"{year}{month}{day}"), rest.casefold())
    if _INT.match(text):
        return (0, int(text), "")
    if not text or text == "–":
        return (2, 0, "")
    return (1, 0, text.casefold())


def status_tone(value: str) -> str | None:
    lowered = (value or "").strip().casefold()
    for prefix, tone in STATUS_TONES:
        if lowered.startswith(prefix):
            return tone
    return None


class SortItem(QTableWidgetItem):
    def __lt__(self, other: QTableWidgetItem) -> bool:
        mine = self.data(SORT_ROLE) or sort_key(self.text())
        theirs = other.data(SORT_ROLE) or sort_key(other.text())
        return mine < theirs


class StatusBadgeDelegate(QStyledItemDelegate):
    """Zeichnet den Zellentext als farbige Plakette (Dolibarr: badge-status)."""

    def paint(self, painter: QPainter, option, index) -> None:
        text = index.data() or ""
        tone = status_tone(text)
        if tone is None:
            super().paint(painter, option, index)
            return
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, option.palette.highlight())
        background, foreground = TONE_COLORS[tone]
        font = QFont(option.font)
        font.setPointSizeF(max(font.pointSizeF() - 1, 8))
        font.setBold(True)
        font.setStrikeOut(tone == "storniert")
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(text) + 18
        height = metrics.height() + 6
        rect = QRect(option.rect.left() + 6, option.rect.center().y() - height // 2, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(background))
        painter.drawRoundedRect(rect, height / 2, height / 2)
        painter.setPen(QColor(foreground))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()


class DataTable(QTableWidget):
    def __init__(self, rows: int = 0, columns: int = 0, parent=None) -> None:
        super().__init__(rows, columns, parent)
        self.setObjectName("dataTable")
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(False)
        self.setShowGrid(False)
        self.setWordWrap(False)
        header = self.horizontalHeader()
        header.setSectionsClickable(True)
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.sectionClicked.connect(self._toggle_sort)
        self.empty_text = "Keine Einträge gefunden."
        self._row_maps: list[dict] = []
        self._sort_column: int | None = None
        self._sort_order = Qt.SortOrder.AscendingOrder
        self._footer: QLabel | None = None
        self._footer_nouns = ("Eintrag", "Einträge")
        self._sum_column: int | None = None
        self._sum_title = "Summe"
        self._footer_timer = QTimer(self)
        self._footer_timer.setSingleShot(True)
        self._footer_timer.timeout.connect(self.refresh_footer)
        self._resort_timer = QTimer(self)
        self._resort_timer.setSingleShot(True)
        self._resort_timer.timeout.connect(self._reapply_sort)

    # --- Befuellen -----------------------------------------------------------------

    def setItem(self, row: int, column: int, item: QTableWidgetItem) -> None:  # noqa: N802 - Qt-Name
        if not isinstance(item, SortItem):
            item = SortItem(item)
        text = item.text()
        item.setData(SORT_ROLE, sort_key(text))
        if euro_cents_from_text(text) is not None and not item.data(Qt.ItemDataRole.TextAlignmentRole):
            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if text and not item.toolTip():
            item.setToolTip(text)
        super().setItem(row, column, item)
        self._schedule_footer()

    def setRowCount(self, rows: int) -> None:  # noqa: N802 - Qt-Name
        self.order_rows_by_relevance(None)
        super().setRowCount(rows)
        if self._sort_column is not None:
            # Nach dem Neuaufbau die gewaehlte Sortierung wiederherstellen (Q3.2).
            self._resort_timer.start(0)
        self._schedule_footer()

    def setRowHidden(self, row: int, hide: bool) -> None:  # noqa: N802 - Qt-Name
        super().setRowHidden(row, hide)
        self._schedule_footer()

    def set_status_column(self, column: int) -> None:
        self.setItemDelegateForColumn(column, StatusBadgeDelegate(self))

    def bind_row_map(self, *row_maps: dict) -> None:
        """Woerterbuecher "Zeile -> Wert", die beim Sortieren mitwandern sollen."""
        self._row_maps.extend(row_maps)

    def visible_rows(self) -> list[list[str]]:
        """Was die Liste gerade zeigt: sichtbare Zeilen in angezeigter Reihenfolge."""
        rows = []
        header = self.verticalHeader()
        for visual in range(self.rowCount()):
            row = header.logicalIndex(visual)
            if self.isRowHidden(row):
                continue
            rows.append(
                [self.item(row, column).text() if self.item(row, column) is not None else "" for column in range(self.columnCount())]
            )
        return rows

    def header_labels(self) -> list[str]:
        return [
            self.horizontalHeaderItem(column).text() if self.horizontalHeaderItem(column) is not None else ""
            for column in range(self.columnCount())
        ]

    def visible_row_count(self) -> int:
        return sum(1 for row in range(self.rowCount()) if not self.isRowHidden(row))

    # --- Sortieren ------------------------------------------------------------------

    def _toggle_sort(self, column: int) -> None:
        if self._sort_column == column:
            order = (
                Qt.SortOrder.DescendingOrder
                if self._sort_order == Qt.SortOrder.AscendingOrder
                else Qt.SortOrder.AscendingOrder
            )
        else:
            order = Qt.SortOrder.AscendingOrder
        self.sort_by(column, order)

    def order_rows_by_relevance(self, keys: dict[int, tuple] | None) -> None:
        """Angezeigte Reihenfolge nach Suchtreffer (z. B. "Ver" -> was mit "Ver" beginnt oben).

        Nur die Anzeige wird umgestellt (Zeilenkopf-Abschnitte); die Zeilennummern
        bleiben, damit Zuordnungen "Zeile -> Kunde/Artikel" weiter stimmen.
        ``None`` stellt die normale Reihenfolge wieder her.
        """
        header = self.verticalHeader()
        count = self.rowCount()
        if keys is None:
            order = list(range(count))
        else:
            order = sorted(range(count), key=lambda row: (*keys.get(row, (99, "")), row))
        if all(header.visualIndex(logical) == visual for visual, logical in enumerate(order)):
            return
        self.setUpdatesEnabled(False)
        try:
            for visual, logical in enumerate(order):
                current = header.visualIndex(logical)
                if current != visual:
                    header.moveSection(current, visual)
        finally:
            self.setUpdatesEnabled(True)

    def sort_by(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        # Klick auf einen Spaltenkopf sortiert die Zeilen selbst - Suchreihenfolge zuruecksetzen.
        self.order_rows_by_relevance(None)
        self._sort_column = column
        self._sort_order = order
        header = self.horizontalHeader()
        header.setSortIndicatorShown(True)
        header.setSortIndicator(column, order)
        self._sort_rows(column, order)

    def _reapply_sort(self) -> None:
        if self._sort_column is not None and self._sort_column < self.columnCount():
            self._sort_rows(self._sort_column, self._sort_order)

    def _sort_rows(self, column: int, order: Qt.SortOrder) -> None:
        row_count = self.rowCount()
        if row_count < 2:
            return
        hidden = {}
        for row in range(row_count):
            anchor = self.item(row, 0)
            if anchor is None:
                anchor = SortItem("")
                super().setItem(row, 0, anchor)
            anchor.setData(ROW_TAG_ROLE, row)
            hidden[row] = self.isRowHidden(row)
        current_row = self.currentRow()
        self.sortItems(column, order)
        new_order = [self.item(row, 0).data(ROW_TAG_ROLE) for row in range(row_count)]
        for row_map in self._row_maps:
            snapshot = dict(row_map)
            row_map.clear()
            for new_row, old_row in enumerate(new_order):
                if old_row in snapshot:
                    row_map[new_row] = snapshot[old_row]
        for new_row, old_row in enumerate(new_order):
            super().setRowHidden(new_row, hidden[old_row])
        if current_row in new_order:
            self.selectRow(new_order.index(current_row))

    # --- Bedienung ------------------------------------------------------------------

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem() is not None:
            self.itemDoubleClicked.emit(self.currentItem())
            return
        super().keyPressEvent(event)

    # --- Leerzustand und Fusszeile -----------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        super().paintEvent(event)
        if self.empty_text and self.visible_row_count() == 0:
            painter = QPainter(self.viewport())
            painter.setPen(QColor("#8e8e93"))
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, self.empty_text)

    def attach_footer(
        self,
        label: QLabel,
        nouns: tuple[str, str] = ("Eintrag", "Einträge"),
        sum_column: int | None = None,
        sum_title: str = "Summe",
    ) -> None:
        self._footer = label
        self._footer.setObjectName("tableFooter")
        self._footer_nouns = nouns
        self._sum_column = sum_column
        self._sum_title = sum_title
        self.refresh_footer()

    def _schedule_footer(self) -> None:
        if self._footer is not None:
            self._footer_timer.start(0)

    def refresh_footer(self) -> None:
        if self._footer is None:
            return
        visible = [row for row in range(self.rowCount()) if not self.isRowHidden(row)]
        noun = self._footer_nouns[0] if len(visible) == 1 else self._footer_nouns[1]
        text = f"{len(visible)} {noun}"
        if self._sum_column is not None:
            total = 0
            for row in visible:
                item = self.item(row, self._sum_column)
                cents = euro_cents_from_text(item.text()) if item is not None else None
                total += cents or 0
            text += f"  ·  {self._sum_title}: {euro(total)}"
        self._footer.setText(text)


def configure_columns(table: QTableWidget, stretch_column: int) -> None:
    """Alle Spalten nach Inhalt, eine Spalte bekommt den Rest (Dolibarr: keine erzwungenen Breiten)."""
    header = table.horizontalHeader()
    for column in range(table.columnCount()):
        header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(stretch_column, QHeaderView.ResizeMode.Stretch)


def connect_search_enter(search_field, table: QTableWidget, open_selected) -> None:
    """Enter im Suchfeld: genau ein Treffer -> direkt oeffnen (Dolibarr: MAIN_SEARCH_DIRECT_OPEN_IF_ONLY_ONE),
    mehrere Treffer -> erster Treffer markiert, Fokus in die Liste (Pfeiltasten + Enter)."""

    def on_enter() -> None:
        visible = [row for row in range(table.rowCount()) if not table.isRowHidden(row)]
        if not visible:
            return
        table.selectRow(visible[0])
        table.setCurrentCell(visible[0], 0)
        if len(visible) == 1:
            open_selected()
        else:
            table.setFocus()

    search_field.returnPressed.connect(on_enter)
