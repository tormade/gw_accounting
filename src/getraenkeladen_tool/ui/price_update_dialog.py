"""Dialog "Preise anpassen": Gruppen-Preisaenderung mit Live-Vorschau auf Sonderpreise & Bestellungen."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..kern.regeln.suche import passt
from ..services.price_update_service import PriceChangePreview, preview_bulk_price_change
from ..services.product_service import list_active_products
from .components.data_table import DataTable, configure_columns
from .components.format import euro
from .components.screen_fit import fit_to_screen
from .layouts import set_button_role

COLUMNS = ("Übernehmen", "Artikel", "Alt", "Neu", "Änderung", "Sonderpreise", "Offene Best.")


class PriceUpdateDialog(QDialog):
    """Vorschau- und Bestaetigungsdialog fuer Brauerei-/Gruppen-Preisanpassungen."""

    def __init__(self, parent, session_factory) -> None:
        super().__init__(parent)
        self.session_factory = session_factory
        self._all_products: list[tuple[int, str, str]] = []
        self._previews: list[PriceChangePreview] = []
        self.setWindowTitle("Preise gesammelt anpassen")
        fit_to_screen(self, 1020, 600)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        title = QLabel("Preise gesammelt anpassen")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        intro = QLabel(
            "Artikel filtern (z. B. Brauerei oder Sorte), Erhöhung/Senkung eingeben und die Vorschau prüfen. "
            "Kunden-Sonderpreise bleiben unberührt; offene Bestellungen ziehen beim Lieferschein automatisch "
            "den neuen Preis. Jede Änderung lässt sich im Artikel-Verlauf rückgängig machen."
        )
        intro.setObjectName("sectionSubtitle")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("Artikel filtern, z. B. Weißbier, Helles oder leer = alle")
        self.filter_input.setClearButtonEnabled(True)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Betrag (+/- €)", "euro")
        self.mode_combo.addItem("Prozent (+/- %)", "percent")
        self.value_spin = QDoubleSpinBox()
        self.value_spin.setRange(-999.0, 999.0)
        self.value_spin.setDecimals(2)
        self.value_spin.setSingleStep(0.50)
        self.value_spin.setValue(0.50)
        self.value_spin.setSuffix(" €")
        controls.addWidget(self.filter_input, 2)
        controls.addWidget(self.mode_combo)
        controls.addWidget(self.value_spin)
        layout.addLayout(controls)

        self.table = DataTable(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        configure_columns(self.table, 1)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        layout.addWidget(self.table, 1)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("muted")
        layout.addWidget(self.summary_label)

        buttons = QHBoxLayout()
        self.apply_button = QPushButton("Preise übernehmen")
        set_button_role(self.apply_button, "primary")
        cancel = QPushButton("Abbrechen")
        set_button_role(cancel, "quiet")
        buttons.addWidget(self.apply_button)
        buttons.addStretch()
        buttons.addWidget(cancel)
        layout.addLayout(buttons)

        self.filter_input.textChanged.connect(lambda _t: self.refresh_preview())
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.value_spin.valueChanged.connect(lambda _v: self.refresh_preview())
        self.table.itemChanged.connect(lambda _item: self._update_apply_button())
        self.apply_button.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)

        self._load_products()
        self.refresh_preview()

    def _load_products(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            self._all_products = [
                (product.id, product.name, product.article_number or "")
                for product in list_active_products(session)
            ]
        finally:
            session.close()

    def _on_mode_changed(self) -> None:
        is_percent = self.mode_combo.currentData() == "percent"
        self.value_spin.blockSignals(True)
        self.value_spin.setSuffix(" %" if is_percent else " €")
        self.value_spin.setSingleStep(1.0 if is_percent else 0.50)
        self.value_spin.setValue(5.0 if is_percent else 0.50)
        self.value_spin.blockSignals(False)
        self.refresh_preview()

    def refresh_preview(self) -> None:
        if self.session_factory is None:
            return
        query = self.filter_input.text().strip()
        matching_ids = [
            pid for pid, name, art_no in self._all_products if not query or passt(query, name, art_no)
        ]
        is_percent = self.mode_combo.currentData() == "percent"
        delta_cents = 0 if is_percent else round(self.value_spin.value() * 100)
        percent = self.value_spin.value() if is_percent else 0.0

        session = self.session_factory()
        try:
            self._previews = preview_bulk_price_change(
                session,
                matching_ids,
                delta_cents=delta_cents,
                percent=percent,
            )
        finally:
            session.close()

        self.table.blockSignals(True)
        self.table.setRowCount(len(self._previews))
        for row, entry in enumerate(self._previews):
            check = QTableWidgetItem("")
            changed = entry.diff_cents != 0
            if changed:
                check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                check.setCheckState(Qt.CheckState.Checked)
            else:
                check.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(row, 0, check)

            sign = "+" if entry.diff_cents > 0 else ""
            override_text = (
                f"{len(entry.custom_price_customers)} ({', '.join(entry.custom_price_customers[:2])}"
                + (" …)" if len(entry.custom_price_customers) > 2 else ")")
                if entry.custom_price_customers
                else "–"
            )
            values = (
                entry.product_name,
                euro(entry.old_price_cents),
                euro(entry.new_price_cents),
                f"{sign}{euro(entry.diff_cents)}" if entry.diff_cents else "0,00 €",
                override_text,
                str(entry.open_order_count) if entry.open_order_count else "–",
            )
            for col, value in enumerate(values, start=1):
                item = QTableWidgetItem(value)
                if col in (2, 3, 4, 6):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if col == 5 and entry.custom_price_customers:
                    item.setForeground(QColor("#98211f"))
                    item.setToolTip("Kunden mit festem Sonderpreis: " + ", ".join(entry.custom_price_customers))
                self.table.setItem(row, col, item)
        self.table.blockSignals(False)
        self._update_apply_button()

    def selected_previews(self) -> list[PriceChangePreview]:
        chosen: list[PriceChangePreview] = []
        for row, entry in enumerate(self._previews):
            item = self.table.item(row, 0)
            if (
                item is not None
                and item.flags() & Qt.ItemFlag.ItemIsUserCheckable
                and item.checkState() == Qt.CheckState.Checked
            ):
                chosen.append(entry)
        return chosen

    def _update_apply_button(self) -> None:
        chosen = self.selected_previews()
        overrides = sum(len(entry.custom_price_customers) for entry in chosen)
        open_orders = sum(entry.open_order_count for entry in chosen)
        self.apply_button.setEnabled(bool(chosen))
        self.apply_button.setText(
            f"{len(chosen)} Artikelpreis übernehmen" if len(chosen) == 1 else f"{len(chosen)} Artikelpreise übernehmen"
        )
        parts = [f"{len(chosen)} von {len(self._previews)} Artikeln gewählt"]
        if overrides:
            parts.append(f"{overrides} Kunden-Sonderpreise bleiben unverändert")
        if open_orders:
            parts.append(f"{open_orders} offene Bestellpositionen übernehmen den neuen Preis beim Beleg")
        self.summary_label.setText(" · ".join(parts))
