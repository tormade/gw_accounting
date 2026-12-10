"""Dialog "Abo-Bestellungen vorbereiten": faellige Abo-Kunden abhaken und Bestellungen anlegen."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..services.abo_service import ABO_WEEKDAY_LABELS, AboVorschlag, suggest_abo_delivery_date
from .components.data_table import DataTable, configure_columns
from .components.format import euro
from .components.screen_fit import fit_to_screen
from .date_input import DateInput, to_display_date
from .layouts import configure_form_layout, set_button_role

ABO_COLUMNS = ("Kunde", "Fällig seit", "Quelle", "Mengen", "Summe")


class AboOrdersDialog(QDialog):
    def __init__(self, parent, vorschlaege: list[AboVorschlag], delivery_date: str) -> None:
        super().__init__(parent)
        self.setWindowTitle("Abo-Bestellungen vorbereiten")
        fit_to_screen(self, 900, 560)
        self.vorschlaege = vorschlaege
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        title = QLabel("Abo-Bestellungen vorbereiten")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        intro = QLabel(
            "Diese Abo-Kunden sind fällig. Für die angehakten Kunden wird eine offene Bestellung mit den Mengen "
            "der letzten Lieferung und den aktuellen Preisen angelegt. Lieferschein und Rechnung entstehen wie "
            "immer erst von Hand; jede Bestellung lässt sich vorher noch ändern."
        )
        intro.setObjectName("sectionSubtitle")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.table = DataTable(len(vorschlaege), len(ABO_COLUMNS))
        self.table.setHorizontalHeaderLabels(ABO_COLUMNS)
        configure_columns(self.table, 3)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for row, vorschlag in enumerate(vorschlaege):
            name = QTableWidgetItem(vorschlag.customer_name)
            name.setData(Qt.ItemDataRole.UserRole, vorschlag.customer_id)
            usable = vorschlag.total_cents > 0
            name.setFlags(
                (name.flags() | Qt.ItemFlag.ItemIsUserCheckable) if usable else (name.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            )
            name.setCheckState(Qt.CheckState.Checked if usable else Qt.CheckState.Unchecked)
            summary = vorschlag.summary
            if vorschlag.skipped:
                summary += f" (ohne {', '.join(vorschlag.skipped)} – archiviert)"
            source = vorschlag.source_label
            if vorschlag.abo_weekday is not None and 0 <= vorschlag.abo_weekday <= 6:
                source += f" ({ABO_WEEKDAY_LABELS[vorschlag.abo_weekday][:2]})"
            elif vorschlag.last_delivery_date:
                source += f" ({to_display_date(vorschlag.last_delivery_date)})"
            values = (
                to_display_date(vorschlag.due_date),
                source,
                summary,
                euro(vorschlag.total_cents),
            )
            self.table.setItem(row, 0, name)
            for column, value in enumerate(values, start=1):
                cell = QTableWidgetItem(value)
                if column == 4:
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if vorschlag.abo_note:
                    cell.setToolTip(f"Abo: {vorschlag.abo_note}")
                self.table.setItem(row, column, cell)
        layout.addWidget(self.table, 1)

        form = QFormLayout()
        configure_form_layout(form)
        weekdays = {v.abo_weekday for v in vorschlaege if v.abo_weekday is not None}
        suggested_date = (
            suggest_abo_delivery_date(next(iter(weekdays))) if len(weekdays) == 1 else delivery_date
        )
        self.delivery_date = DateInput(suggested_date)
        self.delivery_date.setMaximumWidth(320)
        form.addRow("Lieferdatum der neuen Bestellungen", self.delivery_date)
        layout.addLayout(form)

        buttons = QHBoxLayout()
        self.create_button = QPushButton("Bestellungen anlegen")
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

    def selected_customer_ids(self) -> list[int]:
        ids = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                ids.append(int(item.data(Qt.ItemDataRole.UserRole)))
        return ids

    def _update_button(self) -> None:
        count = len(self.selected_customer_ids())
        self.create_button.setEnabled(count > 0)
        self.create_button.setText("1 Bestellung anlegen" if count == 1 else f"{count} Bestellungen anlegen")


def ask_abo_orders(parent, vorschlaege: list[AboVorschlag], delivery_date: str) -> tuple[list[int], str] | None:
    """(gewaehlte Kunden, Lieferdatum) oder None bei Abbruch."""
    dialog = AboOrdersDialog(parent, vorschlaege, delivery_date)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.selected_customer_ids(), dialog.delivery_date.iso_date() or delivery_date
