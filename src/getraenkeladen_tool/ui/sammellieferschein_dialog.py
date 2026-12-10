"""Vorschau-Dialog fuer den Morgen-Stapel "Alle Lieferscheine fuer heute erstellen"."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..services.sammellieferschein_service import SammelLieferscheinVorschlag
from .components.data_table import DataTable, configure_columns
from .components.format import euro
from .components.screen_fit import fit_to_screen
from .date_input import to_display_date
from .layouts import set_button_role

COLUMNS = ("Erstellen", "Bestellung", "Kunde", "Zeitfenster", "Gebinde", "Summe", "Hinweis")


class SammelLieferscheinDialog(QDialog):
    """Zeigt alle geplanten Bestellungen eines Liefertages zur gesammelten Lieferschein-Erstellung."""

    def __init__(self, parent, proposals: list[SammelLieferscheinVorschlag], target_date: str) -> None:
        super().__init__(parent)
        self.proposals = proposals
        self.setWindowTitle(f"Lieferscheine für {to_display_date(target_date)} erstellen")
        fit_to_screen(self, 960, 540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        title = QLabel(f"Lieferscheine für {to_display_date(target_date)} vorbereiten")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        ok_count = sum(1 for item in proposals if item.ok)
        intro = QLabel(
            f"{ok_count} geplante Bestellungen sind bereit. Lieferscheinnummern werden fortlaufend "
            "vergeben, aktuelle Artikelpreise und Lieferpauschale automatisch übernommen."
        )
        intro.setObjectName("sectionSubtitle")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.table = DataTable(len(proposals), len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        configure_columns(self.table, 2)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        for row, proposal in enumerate(proposals):
            check = QTableWidgetItem("")
            if proposal.ok:
                check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                check.setCheckState(Qt.CheckState.Checked)
            else:
                check.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(row, 0, check)
            values = (
                proposal.order_number,
                proposal.customer_name,
                proposal.delivery_slot or "–",
                str(proposal.carrier_count) if proposal.carrier_count else "–",
                euro(proposal.total_cents),
                proposal.hint if proposal.ok else proposal.reason,
            )
            for col, value in enumerate(values, start=1):
                item = QTableWidgetItem(value)
                if col in (4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if not proposal.ok and col == 6:
                    item.setForeground(QColor("#98211f"))
                self.table.setItem(row, col, item)
        layout.addWidget(self.table, 1)

        self.open_daily_print_checkbox = QCheckBox("Danach direkt Tagesdruck (Ladeliste + Lieferscheine) öffnen")
        self.open_daily_print_checkbox.setChecked(True)
        layout.addWidget(self.open_daily_print_checkbox)

        buttons = QHBoxLayout()
        self.create_button = QPushButton("Lieferscheine erstellen")
        set_button_role(self.create_button, "primary")
        cancel = QPushButton("Abbrechen")
        set_button_role(cancel, "quiet")
        buttons.addWidget(self.create_button)
        buttons.addStretch()
        buttons.addWidget(cancel)
        layout.addLayout(buttons)

        self.create_button.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        self.table.itemChanged.connect(lambda _item: self._update_button())
        self._update_button()

    def selected_proposals(self) -> list[SammelLieferscheinVorschlag]:
        selected: list[SammelLieferscheinVorschlag] = []
        for row, proposal in enumerate(self.proposals):
            item = self.table.item(row, 0)
            if (
                item is not None
                and item.flags() & Qt.ItemFlag.ItemIsUserCheckable
                and item.checkState() == Qt.CheckState.Checked
            ):
                selected.append(proposal)
        return selected

    def wants_daily_print(self) -> bool:
        return self.open_daily_print_checkbox.isChecked()

    def _update_button(self) -> None:
        count = len(self.selected_proposals())
        self.create_button.setEnabled(count > 0)
        self.create_button.setText(
            "1 Lieferschein erstellen" if count == 1 else f"{count} Lieferscheine erstellen"
        )
