"""Leergut zurueck: je Pfandstufe eine feste Zeile, nur die Anzahl eintippen.

Vorher waehlte man eine "Pfandart" aus einer Liste, tippte Anzahl und
Pfandwert und klickte "Pfand-Rueckgabe eintragen" - in einem Formular, das
genauso aussah wie das zum Artikel-Hinzufuegen und das ebenfalls ein Feld
"Pfand" hatte. Das verwechselte man leicht (Rueckmeldung Thomas 2026-11-08).

Vorbild sind Programme fuer den Getraenkehandel: Leergut wird getrennt vom
Vollgut ueber eine Schnellerfassung je Auftrag gebucht, an der Kasse ueber feste
Tasten je Gebinde. Hier: Jede Pfandstufe aus den Einstellungen steht als Zeile
da, man traegt nur ein, wie viele zurueckkamen. Seltene Betraege kommen ueber
"anderer Betrag" als eigene Zeile dazu. Zeilen mit 0 werden nicht gespeichert.

Die Tabelle hat dieselben Spalten wie die fruehere Rueckgabe-Tabelle (Name,
Anzahl, Pfand, Gutschrift), damit Speichern und Vergleichen unveraendert bleiben.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...kern.regeln.betrag import parse_euro_cents
from ...services.deposit_service import deposit_presets
from ..layouts import bind_table_height, set_button_role
from .excel_table import configure_excel_typing

NAME, ANZAHL, PFAND, GUTSCHRIFT = range(4)
# "Summe" statt "Gutschrift": Gutschrift heisst im Programm nur der Storno-Beleg.
LEERGUT_COLUMNS = ("Leergut", "Anzahl zurück", "Pfand je Stück €", "Summe €")
CENTS_ROLE = Qt.ItemDataRole.UserRole + 7
STUFE_ROLE = Qt.ItemDataRole.UserRole + 8  # True: feste Zeile aus den Pfandstufen
STANDARD_STUFEN = (150, 310, 450)
_GRAU = QColor("#8e8e93")
_DUNKEL = QColor("#1d1d1f")


def _euro(cents: int) -> str:
    return f"{cents / 100:.2f}".replace(".", ",")


class _AnzahlDelegate(QStyledItemDelegate):
    """Anzahl als Zahlenfeld: nur ganze Zahlen ab 0, Pfeile fuer +1/-1."""

    def createEditor(self, parent, option, index):  # noqa: N802 - Qt-API
        if index.column() != ANZAHL:
            return None
        editor = QSpinBox(parent)
        editor.setRange(0, 999)
        editor.setFrame(False)
        editor.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return editor

    def setEditorData(self, editor, index) -> None:  # noqa: N802 - Qt-API
        try:
            editor.setValue(int(index.data() or 0))
        except (TypeError, ValueError):
            editor.setValue(0)
        editor.selectAll()

    def setModelData(self, editor, model, index) -> None:  # noqa: N802 - Qt-API
        editor.interpretText()
        model.setData(index, str(editor.value()))


class LeergutErfassung(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._stufen: tuple[int, ...] = STANDARD_STUFEN
        self._read_only = False

        self.table = QTableWidget(0, len(LEERGUT_COLUMNS))
        self.table.setObjectName("leergutTable")
        self.table.setHorizontalHeaderLabels(LEERGUT_COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setItemDelegateForColumn(ANZAHL, _AnzahlDelegate(self.table))
        configure_excel_typing(self.table, {ANZAHL})
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.CurrentChanged
            | QAbstractItemView.EditTrigger.SelectedClicked
            | QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self.table.setAccessibleName("Leergut zurück: je Pfandstufe die Anzahl eintragen")
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(NAME, QHeaderView.ResizeMode.Stretch)
        for column in (ANZAHL, PFAND, GUTSCHRIFT):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        bind_table_height(self.table, min_rows=2, max_rows=8)

        self.other_amount = QLineEdit()
        self.other_amount.setPlaceholderText("z. B. 0,15")
        self.other_amount.setMaximumWidth(110)
        self.other_amount.setAccessibleName("Anderer Pfandbetrag in Euro")
        self.other_quantity = QSpinBox()
        self.other_quantity.setRange(1, 999)
        self.other_quantity.setMaximumWidth(90)
        self.other_quantity.setAccessibleName("Anzahl zum anderen Pfandbetrag")
        self.other_button = QPushButton("Zeile hinzufügen")
        set_button_role(self.other_button, "quiet")
        self.other_hint = QLabel("")
        self.other_hint.setObjectName("muted")
        self.total_label = QLabel("Leergut zurück: 0,00 €")
        self.total_label.setObjectName("leergutTotal")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.table)
        other_row = QHBoxLayout()
        other_row.setSpacing(8)
        other_label = QLabel("Anderer Betrag €")
        other_label.setObjectName("muted")
        other_row.addWidget(other_label)
        other_row.addWidget(self.other_amount)
        quantity_label = QLabel("Anzahl")
        quantity_label.setObjectName("muted")
        other_row.addWidget(quantity_label)
        other_row.addWidget(self.other_quantity)
        other_row.addWidget(self.other_button)
        other_row.addWidget(self.other_hint)
        other_row.addStretch()
        other_row.addWidget(self.total_label)
        layout.addLayout(other_row)

        self.other_button.clicked.connect(lambda _checked=False: self.add_other_amount())
        self.other_amount.returnPressed.connect(self.add_other_amount)
        self.table.itemChanged.connect(self._item_changed)
        self.set_stages(self._stufen)

    # --- Aufbau ------------------------------------------------------------------------
    def set_stages(self, stufen) -> None:
        """Feste Zeilen aus den Pfandstufen (Reihenfolge wie uebergeben, wie auf dem
        Lieferschein); eingetragene Anzahlen bleiben erhalten."""
        stufen = tuple(dict.fromkeys(int(cents) for cents in stufen if int(cents) > 0)) or STANDARD_STUFEN
        current = self.returns()
        self._stufen = stufen
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for cents in stufen:
            preset = deposit_presets((cents,))[0]
            self._insert_row(preset.label, 0, preset.deposit_cents, stufe=True)
        self.table.blockSignals(False)
        for name, quantity, cents in current:
            self.add_return(name, quantity, cents, emit=False)
        self._recalculate()

    def clear(self) -> None:
        """Neue Bestellung: alle Anzahlen 0, Zusatzzeilen weg, Bezeichnungen wie in den Stufen."""
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.blockSignals(False)
        self.set_stages(self._stufen)

    def add_return(self, name: str, quantity: int, cents: int, emit: bool = True) -> None:
        """Rueckgabe eintragen: zur passenden Pfandstufe addieren, sonst eigene Zeile."""
        if quantity <= 0 or cents <= 0:
            return
        row = self._row_for_cents(cents)
        self.table.blockSignals(True)
        try:
            if row is None:
                self._insert_row(name or f"Pfand {_euro(cents)} EUR", quantity, cents, stufe=False)
            else:
                before = self._quantity(row)
                if before == 0 and name:
                    # Gespeicherte Bezeichnung (z. B. "Kiste 3,10") bleibt erhalten.
                    self.table.item(row, NAME).setText(name)
                self.table.item(row, ANZAHL).setText(str(before + quantity))
        finally:
            self.table.blockSignals(False)
        self._recalculate(emit=emit)

    def add_other_amount(self) -> None:
        if self._read_only:
            return
        try:
            cents = parse_euro_cents(self.other_amount.text())
        except ValueError as error:
            self.other_hint.setText(str(error))
            return
        if cents <= 0:
            self.other_hint.setText("Bitte einen Betrag größer 0 eintragen.")
            return
        self.other_hint.setText("")
        self.add_return("", self.other_quantity.value(), cents)
        self.other_amount.clear()
        self.other_quantity.setValue(1)

    def set_read_only(self, read_only: bool) -> None:
        self._read_only = read_only
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
            if read_only
            else QAbstractItemView.EditTrigger.CurrentChanged
            | QAbstractItemView.EditTrigger.SelectedClicked
            | QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        for widget in (self.other_amount, self.other_quantity, self.other_button):
            widget.setEnabled(not read_only)

    # --- Werte ---------------------------------------------------------------------------
    def returns(self) -> list[tuple[str, int, int]]:
        """(Bezeichnung, Anzahl, Pfand in Cent) aller Zeilen mit Anzahl > 0."""
        result = []
        for row in range(self.table.rowCount()):
            quantity = self._quantity(row)
            if quantity > 0:
                result.append((self.table.item(row, NAME).text().strip(), quantity, self._cents(row)))
        return result

    def total_cents(self) -> int:
        return sum(quantity * cents for _name, quantity, cents in self.returns())

    def count(self) -> int:
        return sum(quantity for _name, quantity, _cents in self.returns())

    # --- intern --------------------------------------------------------------------------
    def _insert_row(self, name: str, quantity: int, cents: int, stufe: bool) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        values = (name, str(quantity), _euro(cents), _euro(-quantity * cents))
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            if column != ANZAHL:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if column in (ANZAHL, PFAND, GUTSCHRIFT):
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, column, item)
        self.table.item(row, NAME).setData(CENTS_ROLE, cents)
        self.table.item(row, NAME).setData(STUFE_ROLE, stufe)

    def _row_for_cents(self, cents: int) -> int | None:
        for row in range(self.table.rowCount()):
            if self._cents(row) == cents:
                return row
        return None

    def _cents(self, row: int) -> int:
        item = self.table.item(row, NAME)
        return int(item.data(CENTS_ROLE) or 0) if item is not None else 0

    def _quantity(self, row: int) -> int:
        item = self.table.item(row, ANZAHL)
        try:
            return max(0, int((item.text() if item is not None else "0").strip() or 0))
        except ValueError:
            return 0

    def _item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == ANZAHL:
            self._recalculate()

    def _recalculate(self, emit: bool = True) -> None:
        self.table.blockSignals(True)
        try:
            for row in range(self.table.rowCount()):
                quantity = self._quantity(row)
                cents = self._cents(row)
                self.table.item(row, ANZAHL).setText(str(quantity))
                self.table.item(row, GUTSCHRIFT).setText(_euro(-quantity * cents) if quantity else "–")
                color = _DUNKEL if quantity else _GRAU
                for column in range(self.table.columnCount()):
                    self.table.item(row, column).setForeground(color)
                font = self.table.item(row, ANZAHL).font()
                font.setBold(quantity > 0)
                self.table.item(row, ANZAHL).setFont(font)
        finally:
            self.table.blockSignals(False)
        total = self.total_cents()
        self.total_label.setText(f"Leergut zurück: {_euro(-total) if total else '0,00'} €")
        if emit:
            self.changed.emit()
