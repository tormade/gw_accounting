"""Excel-artiges Tippen fuer Eingabetabellen (Bestellung, Lieferschein, Ruecklauf).

* Direktes Eintippen einer Zahl startet sofort die Bearbeitung (kein Doppelklick noetig).
* Nach Enter/Return springt die Markierung automatisch eine Zeile tiefer in derselben
  Spalte – genau wie in Excel.
"""

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QAbstractItemView, QTableWidget


class _ExcelNavigationFilter(QObject):
    def __init__(self, table: QTableWidget, editable_columns: frozenset[int]) -> None:
        super().__init__(table)
        self._table = table
        self._editable_columns = editable_columns

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt-API
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            row = self._table.currentRow()
            col = self._table.currentColumn()
            if row >= 0 and col in self._editable_columns:
                next_row = _next_editable_row(self._table, row, col)
                if next_row is not None:
                    QTimer.singleShot(0, lambda r=next_row, c=col: self._move_to(r, c))
        return False

    def _move_to(self, row: int, col: int) -> None:
        if 0 <= row < self._table.rowCount() and 0 <= col < self._table.columnCount():
            self._table.setCurrentCell(row, col)


def _next_editable_row(table: QTableWidget, current_row: int, col: int) -> int | None:
    for candidate in range(current_row + 1, table.rowCount()):
        if table.isRowHidden(candidate):
            continue
        item = table.item(candidate, col)
        if item is None or bool(item.flags() & Qt.ItemFlag.ItemIsEditable):
            return candidate
    return None


def configure_excel_typing(table: QTableWidget, editable_columns: set[int] | tuple[int, ...]) -> None:
    """Aktiviert direktes Tippen und Enter-Sprung zur naechsten Zeile auf ``table``."""
    table.setEditTriggers(
        QAbstractItemView.EditTrigger.DoubleClicked
        | QAbstractItemView.EditTrigger.EditKeyPressed
        | QAbstractItemView.EditTrigger.AnyKeyPressed
    )
    nav = _ExcelNavigationFilter(table, frozenset(editable_columns))
    table.installEventFilter(nav)
    # Referenz am Widget halten, damit der Event-Filter nicht vom GC entfernt wird.
    table._excel_nav_filter = nav  # type: ignore[attr-defined]
