"""Globale Schnellsuche (Strg+K): Kunden, Bestellungen, Lieferscheine, Rechnungen & QR-Scan."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from ...services.quick_search_service import QuickSearchHit, quick_search
from .screen_fit import fit_to_screen


class QuickSearchDialog(QDialog):
    """Spotlight-artiger Suchdialog fuer schnelles Springen im ganzen Programm."""

    def __init__(self, parent, session_factory) -> None:
        super().__init__(parent)
        self.session_factory = session_factory
        self.selected_hit: QuickSearchHit | None = None
        self.setWindowTitle("Schnellsuche (Strg+K)")
        fit_to_screen(self, 660, 440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Kunde, Belegnummer, Bestellnummer oder Lieferschein-QR-Code scannen …"
        )
        self.search_input.setClearButtonEnabled(True)
        layout.addWidget(self.search_input)

        self.hint_label = QLabel("Tippen zum Suchen · ↑/↓ wählen · Enter öffnet · Esc schließt")
        self.hint_label.setObjectName("muted")
        layout.addWidget(self.hint_label)

        self.results_list = QListWidget()
        self.results_list.setAlternatingRowColors(False)
        layout.addWidget(self.results_list, 1)

        self.search_input.textChanged.connect(self._update_results)
        self.search_input.returnPressed.connect(self._accept_current)
        self.results_list.itemActivated.connect(lambda _item: self._accept_current())
        self.search_input.installEventFilter(self)
        self.search_input.setFocus()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt-API
        if watched is self.search_input and event.type() == event.Type.KeyPress:
            if event.key() == Qt.Key.Key_Down and self.results_list.count() > 0:
                row = min(self.results_list.currentRow() + 1, self.results_list.count() - 1)
                self.results_list.setCurrentRow(max(0, row))
                return True
            if event.key() == Qt.Key.Key_Up and self.results_list.count() > 0:
                row = max(self.results_list.currentRow() - 1, 0)
                self.results_list.setCurrentRow(row)
                return True
        return super().eventFilter(watched, event)

    def _update_results(self, text: str) -> None:
        self.results_list.clear()
        if self.session_factory is None or not text.strip():
            self.hint_label.setText("Tippen zum Suchen · ↑/↓ wählen · Enter öffnet · Esc schließt")
            return
        session = self.session_factory()
        try:
            hits = quick_search(session, text)
        finally:
            session.close()
        for hit in hits:
            item = QListWidgetItem(f"[{hit.badge}]  {hit.title}\n{hit.subtitle}")
            item.setData(Qt.ItemDataRole.UserRole, hit)
            self.results_list.addItem(item)
        if hits:
            self.results_list.setCurrentRow(0)
            self.hint_label.setText(f"{len(hits)} Treffer · Enter öffnet den markierten Eintrag")
        else:
            self.hint_label.setText("Keine passenden Einträge gefunden.")

    def _accept_current(self) -> None:
        item = self.results_list.currentItem()
        if item is None and self.results_list.count() > 0:
            item = self.results_list.item(0)
        if item is None:
            return
        self.selected_hit = item.data(Qt.ItemDataRole.UserRole)
        self.accept()
