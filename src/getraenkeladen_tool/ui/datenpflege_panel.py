"""Verwaltung -> Datenpflege: was in den Stammdaten fehlt, und Aufraeum-Helfer.

Jeder Helfer zeigt zuerst eine Vorschau; geaendert wird erst mit "Übernehmen"
(Vorschlag Automationen 2026-10-17, 2.2 und 3.1). Die Logik steckt in
``services/datenpflege_service.py``.
"""

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..services.datenpflege_service import (
    apply_follow_up_plan,
    apply_payment_methods,
    apply_self_reporting,
    data_gaps,
    deposit_stage_candidates,
    plan_overdue_follow_ups,
    self_reporting_candidates,
    suggest_payment_methods,
)
from ..services.settings_service import get_calls_per_day, get_deposit_stages, set_calls_per_day, set_deposit_stages
from .components.data_table import DataTable, configure_columns
from .components.message_bar import report
from .components.screen_fit import fit_to_screen
from .date_input import to_display_date
from .layouts import ContentSurface, PageHeader, WorkspaceCard, bind_table_height, set_button_role

GAP_COLUMNS = ("Was fehlt", "Anzahl", "Hinweis")
ENTRY_COLUMNS = ("Name", "Adresse")


class PreviewDialog(QDialog):
    """Vorschau vor jeder Aenderung: Tabelle + "Übernehmen" / "Abbrechen"."""

    def __init__(self, parent, title: str, intro: str, headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        fit_to_screen(self, 760, 520)
        layout = QVBoxLayout(self)
        label = QLabel(intro)
        label.setWordWrap(True)
        layout.addWidget(label)
        table = DataTable(len(rows), len(headers))
        table.setHorizontalHeaderLabels(headers)
        configure_columns(table, 0)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                table.setItem(row, column, QTableWidgetItem(value))
        layout.addWidget(table, 1)
        buttons = QDialogButtonBox()
        self.apply_button = buttons.addButton("Übernehmen", QDialogButtonBox.ButtonRole.AcceptRole)
        cancel_button = buttons.addButton("Abbrechen", QDialogButtonBox.ButtonRole.RejectRole)
        # Ohne Rolle wirkten die Knoepfe wie reiner Text (Windows-Pruefung 2026-11-04).
        set_button_role(self.apply_button, "primary")
        set_button_role(cancel_button, "quiet")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class DepositStagesDialog(QDialog):
    """Pfandstufen aus dem Artikelstamm abhaken."""

    def __init__(self, parent, candidates: list[tuple[int, int]], current: tuple[int, ...]) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pfandstufen festlegen")
        fit_to_screen(self, 460, 520)
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Diese Pfandbeträge kommen im Artikelstamm vor. Angehakte Beträge stehen bei "
            "„Leergut zurück“ zur Auswahl; ungewöhnliche Werte (z. B. Kiste + Flaschen) besser weglassen."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.stage_list = QListWidget()
        counts = dict(candidates)
        for cents in sorted(set(counts) | set(current), key=lambda value: (-counts.get(value, 0), value)):
            count = counts.get(cents, 0)
            item = QListWidgetItem(f"{cents / 100:.2f} €".replace(".", ",") + f"  ({count} Artikel)")
            item.setData(Qt.ItemDataRole.UserRole, cents)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if cents in current else Qt.CheckState.Unchecked)
            self.stage_list.addItem(item)
        layout.addWidget(self.stage_list, 1)
        buttons = QDialogButtonBox()
        set_button_role(buttons.addButton("Speichern", QDialogButtonBox.ButtonRole.AcceptRole), "primary")
        set_button_role(buttons.addButton("Abbrechen", QDialogButtonBox.ButtonRole.RejectRole), "quiet")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_stages(self) -> list[int]:
        return [
            self.stage_list.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(self.stage_list.count())
            if self.stage_list.item(row).checkState() == Qt.CheckState.Checked
        ]


class DatenpflegePanel(QWidget):
    back_requested = Signal()
    customer_requested = Signal(int)
    product_requested = Signal(int)

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.gaps = []
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        self.back_button = QPushButton("Zurück zur Verwaltung")
        set_button_role(self.back_button, "quiet")
        self.back_button.clicked.connect(lambda _checked=False: self.back_requested.emit())
        layout.addWidget(
            PageHeader(
                "Datenpflege",
                "Was in den Stammdaten noch fehlt, und Helfer zum Aufräumen. Jeder Helfer zeigt zuerst eine Vorschau.",
                self.back_button,
            )
        )

        gaps_card = WorkspaceCard("Was fehlt noch?", "Zeile anklicken, dann Doppelklick auf einen Eintrag öffnet ihn zum Ergänzen.")
        self.gap_table = DataTable(0, len(GAP_COLUMNS))
        self.gap_table.setHorizontalHeaderLabels(GAP_COLUMNS)
        configure_columns(self.gap_table, 2)
        self.gap_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.gap_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        bind_table_height(self.gap_table, min_rows=3, max_rows=6)
        gaps_card.layout.addWidget(self.gap_table)
        self.entry_table = DataTable(0, len(ENTRY_COLUMNS))
        self.entry_table.setHorizontalHeaderLabels(ENTRY_COLUMNS)
        configure_columns(self.entry_table, 1)
        self.entry_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.entry_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.entry_table.empty_text = "Oben eine Zeile wählen."
        bind_table_height(self.entry_table, min_rows=4, max_rows=10)
        gaps_card.layout.addWidget(self.entry_table)
        layout.addWidget(gaps_card)
        self.gap_table.itemSelectionChanged.connect(self._show_selected_gap)
        self.entry_table.doubleClicked.connect(lambda index: self.open_entry(index.row()))

        helpers = WorkspaceCard("Start-Aufräumen", "Einmalig vor dem Echtbetrieb – oder nach einem neuen Import.")
        self.self_reporting_label = QLabel("–")
        self.self_reporting_button = self._helper_button("Vorschau …", self.take_over_self_reporting)
        helpers.layout.addLayout(self._helper_row("„Meldet sich selbst“ aus den Bemerkungen übernehmen", self.self_reporting_label,
                                                  self.self_reporting_button))
        self.follow_up_label = QLabel("–")
        self.calls_per_day = QSpinBox()
        self.calls_per_day.setRange(1, 300)
        self.calls_per_day.setSuffix(" pro Bürotag")
        self.follow_up_button = self._helper_button("Vorschau …", self.distribute_follow_ups)
        helpers.layout.addLayout(self._helper_row("Überfällige Wiedervorlagen verteilen", self.follow_up_label,
                                                  self.follow_up_button, extra=self.calls_per_day))
        self.payment_label = QLabel("Sucht in der neuesten Excel jedes Kundenordners nach Lastschrift oder Überweisung.")
        self.payment_label.setWordWrap(True)
        self.payment_button = self._helper_button("Kundenordner durchsuchen …", self.suggest_payments)
        helpers.layout.addLayout(self._helper_row("Zahlart aus den Kunden-Excel-Dateien", self.payment_label, self.payment_button))
        self.deposit_label = QLabel("–")
        self.deposit_button = self._helper_button("Pfandstufen …", self.choose_deposit_stages)
        helpers.layout.addLayout(self._helper_row("Pfandstufen für „Leergut zurück“", self.deposit_label, self.deposit_button))
        layout.addWidget(helpers)
        layout.addStretch()

    def _helper_button(self, text: str, slot) -> QPushButton:
        button = QPushButton(text)
        set_button_role(button, "secondary")
        button.clicked.connect(lambda _checked=False: slot())
        return button

    def _helper_row(self, title: str, info: QLabel, button: QPushButton, extra: QWidget | None = None) -> QHBoxLayout:
        row = QHBoxLayout()
        column = QVBoxLayout()
        title_label = QLabel(title)
        title_label.setObjectName("stepTitle")
        info.setObjectName("muted")
        column.addWidget(title_label)
        column.addWidget(info)
        row.addLayout(column, 1)
        if extra is not None:
            row.addWidget(extra)
        row.addWidget(button)
        return row

    # -- Laden --------------------------------------------------------------
    def ensure_loaded(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            self.gaps = data_gaps(session)
            self_reporting = len(self_reporting_candidates(session))
            overdue = len(plan_overdue_follow_ups(session, date.today(), 10_000))
            self.calls_per_day.setValue(get_calls_per_day(session))
            stages = get_deposit_stages(session)
        finally:
            session.close()
        self.gap_table.setRowCount(len(self.gaps))
        for row, gap in enumerate(self.gaps):
            for column, value in enumerate((gap.label, str(len(gap.entries)), gap.hint)):
                self.gap_table.setItem(row, column, QTableWidgetItem(value))
        self.entry_table.setRowCount(0)
        self.self_reporting_label.setText(f"{self_reporting} Kunden mit „meldet sich“ in den Bemerkungen, noch nicht markiert.")
        self.self_reporting_button.setEnabled(self_reporting > 0)
        self.follow_up_label.setText(f"{overdue} Wiedervorlagen liegen in der Vergangenheit (ohne Selbstmelder).")
        self.follow_up_button.setEnabled(overdue > 0)
        shown = ", ".join(f"{cents / 100:.2f} €".replace(".", ",") for cents in stages)
        self.deposit_label.setText(f"Zur Auswahl: {shown}")

    def _show_selected_gap(self) -> None:
        row = self.gap_table.currentRow()
        gap = self.gaps[row] if 0 <= row < len(self.gaps) else None
        entries = gap.entries if gap is not None else []
        self.entry_table.setRowCount(len(entries))
        for index, entry in enumerate(entries):
            self.entry_table.setItem(index, 0, QTableWidgetItem(entry.name))
            self.entry_table.setItem(index, 1, QTableWidgetItem(entry.detail))
        self.entry_table.empty_text = "Nichts – alles vollständig." if gap is not None else "Oben eine Zeile wählen."

    def open_entry(self, row: int) -> None:
        gap_row = self.gap_table.currentRow()
        if not 0 <= gap_row < len(self.gaps) or not 0 <= row < len(self.gaps[gap_row].entries):
            return
        entry = self.gaps[gap_row].entries[row]
        if entry.target == "customer":
            self.customer_requested.emit(entry.target_id)
        else:
            self.product_requested.emit(entry.target_id)

    # -- Helfer -------------------------------------------------------------
    def confirm_preview(self, title: str, intro: str, headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> bool:
        return PreviewDialog(self, title, intro, headers, rows).exec() == QDialog.DialogCode.Accepted

    def take_over_self_reporting(self) -> None:
        session = self.session_factory()
        try:
            candidates = self_reporting_candidates(session)
            rows = [(customer.name, customer.delivery_notes or customer.internal_notes or "") for customer in candidates]
            ids = [customer.id for customer in candidates]
        finally:
            session.close()
        if not rows or not self.confirm_preview(
            "„Meldet sich selbst“ übernehmen",
            f"{len(rows)} Kunden werden als „meldet sich selbst“ markiert und erscheinen nicht mehr auf der Anrufliste.",
            ("Kunde", "Bemerkung"),
            rows,
        ):
            return
        session = self.session_factory()
        try:
            count = apply_self_reporting(session, ids)
        finally:
            session.close()
        report(self, f"{count} Kunden als „meldet sich selbst“ markiert.")
        self.refresh()

    def distribute_follow_ups(self) -> None:
        per_day = self.calls_per_day.value()
        session = self.session_factory()
        try:
            set_calls_per_day(session, per_day)
            plan = plan_overdue_follow_ups(session, date.today(), per_day)
        finally:
            session.close()
        if not plan:
            return
        rows = [(entry.name, to_display_date(entry.old_date), to_display_date(entry.new_date)) for entry in plan]
        intro = (
            f"{len(plan)} überfällige Wiedervorlagen werden ab {to_display_date(plan[0].new_date)} auf die Bürotage "
            f"verteilt, höchstens {per_day} pro Tag (Priorität 1 zuerst). Letzter Tag: {to_display_date(plan[-1].new_date)}."
        )
        if not self.confirm_preview("Wiedervorlagen verteilen", intro, ("Kunde", "bisher", "neu"), rows):
            return
        session = self.session_factory()
        try:
            apply_follow_up_plan(session, plan)
        finally:
            session.close()
        report(self, f"{len(plan)} Wiedervorlagen verteilt.")
        self.refresh()

    def suggest_payments(self) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        session = self.session_factory()
        try:
            suggestions = suggest_payment_methods(session)
        finally:
            session.close()
            QApplication.restoreOverrideCursor()
        if not suggestions:
            report(self, "Keine Vorschläge – in den Kundenordnern wurde keine Zahlart erkannt.", "info")
            return
        rows = [(entry.name, entry.method, entry.source_file) for entry in suggestions]
        if not self.confirm_preview(
            "Zahlart übernehmen",
            f"Für {len(rows)} Kunden ohne Zahlart wurde sie in der Kunden-Excel erkannt.",
            ("Kunde", "Zahlart", "aus Datei"),
            rows,
        ):
            return
        session = self.session_factory()
        try:
            count = apply_payment_methods(session, [(entry.customer_id, entry.method) for entry in suggestions])
        finally:
            session.close()
        report(self, f"Zahlart bei {count} Kunden eingetragen.")
        self.refresh()

    def choose_deposit_stages(self) -> None:
        session = self.session_factory()
        try:
            candidates = deposit_stage_candidates(session)
            current = get_deposit_stages(session)
        finally:
            session.close()
        stages = self.ask_deposit_stages(candidates, current)
        if stages is None:
            return
        if not stages:
            report(self, "Mindestens eine Pfandstufe anhaken.", "warning")
            return
        session = self.session_factory()
        try:
            set_deposit_stages(session, stages)
        finally:
            session.close()
        report(self, "Pfandstufen gespeichert.")
        self.refresh()

    def ask_deposit_stages(self, candidates, current) -> list[int] | None:
        dialog = DepositStagesDialog(self, candidates, current)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.selected_stages()
