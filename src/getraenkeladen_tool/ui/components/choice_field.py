"""Auswahlfeld mit festen Vorschlaegen, eigene Schreibweise bleibt moeglich.

Bedient sich wie ein QLineEdit (``text``/``setText``), damit Formulare und ihre
Aenderungserkennung unveraendert bleiben.
"""

from PySide6.QtWidgets import QComboBox


class ChoiceField(QComboBox):
    def __init__(self, choices: tuple[str, ...], placeholder: str = "") -> None:
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.addItems(list(choices))
        self.lineEdit().setPlaceholderText(placeholder)
        self.setText("")

    def text(self) -> str:
        return self.currentText()

    def setText(self, value: str) -> None:  # noqa: N802 - wie QLineEdit
        if not value:
            self.setCurrentIndex(-1)
        self.setEditText(value or "")
