"""Zweispaltige Label/Wert-Darstellung zum Ansehen (Dolibarr: tableforfield)."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QLabel, QWidget

from .format import LEER


class FieldGrid(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("fieldGrid")
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(18)
        self._grid.setVerticalSpacing(7)
        self._grid.setColumnStretch(1, 1)
        self.value_labels: dict[str, QLabel] = {}

    def set_rows(self, rows: list[tuple]) -> None:
        """rows: (Beschriftung, Wert[, "right"|"left"[, Ton]]). Leere Werte werden "–".

        Ton "warning" faerbt den Wert rot (z. B. "Zahlart fehlt"), "strong" macht ihn fett.
        """
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.value_labels = {}
        # Ueberschuessige Hoehe nimmt eine leere Zeile unten auf, sonst ruecken die
        # Zeilen auseinander, wenn die Nachbarspalte hoeher ist.
        for row in range(self._grid.rowCount()):
            self._grid.setRowStretch(row, 0)
        self._grid.setRowStretch(len(rows), 1)
        for row, entry in enumerate(rows):
            label_text, value = entry[0], entry[1]
            align = entry[2] if len(entry) > 2 else "left"
            tone = entry[3] if len(entry) > 3 else ""
            label = QLabel(label_text)
            label.setObjectName("fieldLabel")
            value_label = QLabel(str(value) if value not in (None, "") else LEER)
            value_label.setObjectName("fieldValue")
            value_label.setProperty("tone", tone)
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            if align == "right":
                value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._grid.addWidget(label, row, 0, Qt.AlignmentFlag.AlignTop)
            self._grid.addWidget(value_label, row, 1)
            self.value_labels[label_text] = value_label

    def value(self, label_text: str) -> str:
        return self.value_labels[label_text].text()
