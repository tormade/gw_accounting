"""Verwaltung -> Einstellungen: Programmweite Vorgaben an einer Stelle.

Fenstergroesse beim Start, Standard-Rhythmus fuer die Wiedervorlage, Zahlungsziel
fuer Ueberweisungs-Rechnungen und der Ablageordner der Kundenordner. Werte sind
Konfiguration (AppSetting), kein Code.
"""

from pathlib import Path

from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..services.settings_service import (
    get_auto_backup_target,
    get_calls_per_day,
    get_fee_threshold,
    get_reminder_days,
    get_reminder_text,
    is_auto_fee_enabled,
    set_auto_backup_target,
    set_auto_fee_enabled,
    set_calls_per_day,
    set_fee_threshold,
    set_reminder_days,
    set_reminder_text,
    WINDOW_SIZE_OPTIONS,
    get_auto_outputs,
    get_default_rhythm_weeks,
    is_girocode_enabled,
    is_letterhead_paper,
    get_lock_date,
    get_payment_term_days,
    get_storage_root,
    get_window_size_option,
    set_auto_outputs,
    set_default_rhythm_weeks,
    set_girocode_enabled,
    set_letterhead_paper,
    set_lock_date,
    set_payment_term_days,
    set_storage_root,
    set_window_size_option,
)
from ..services.company_profile_service import get_company_profile
from ..services.girocode_service import konto_aus_firmendaten
from .components.message_bar import report
from .date_input import DateInput
from .update_bereich import UpdateBereich
from .layouts import ContentSurface, PageHeader, configure_form_layout, set_button_role


AUTO_OUTPUT_TYPES = ("Lieferschein", "Rechnung", "Gutschrift")


class ProgramSettingsPanel(QWidget):
    back_requested = Signal()
    window_size_changed = Signal(str)

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self._storage_root: Path | None = None

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        self.back_button = QPushButton("Zurück zur Verwaltung")
        set_button_role(self.back_button, "quiet")
        self.back_button.clicked.connect(lambda _checked=False: self.back_requested.emit())
        layout.addWidget(PageHeader("Einstellungen", "", self.back_button))
        self.update_bereich = UpdateBereich()
        layout.addWidget(self.update_bereich)

        self.window_size = QComboBox()
        for key, label, _size in WINDOW_SIZE_OPTIONS:
            self.window_size.addItem(label, key)
        self.default_rhythm = QSpinBox()
        self.default_rhythm.setRange(1, 52)
        self.default_rhythm.setSuffix(" Wochen")
        self.payment_term = QSpinBox()
        self.payment_term.setRange(0, 90)
        self.payment_term.setSuffix(" Tage")
        self.storage_root_label = QLabel("–")
        self.storage_root_label.setObjectName("fieldValue")
        self.storage_root_label.setWordWrap(True)
        self.choose_root_button = QPushButton("Ändern …")
        set_button_role(self.choose_root_button, "secondary")
        self.choose_root_button.clicked.connect(self.choose_storage_root)
        root_row = QHBoxLayout()
        root_row.addWidget(self.storage_root_label, 1)
        root_row.addWidget(self.choose_root_button)

        form = QFormLayout()
        configure_form_layout(form)
        form.addRow("Fenstergröße beim Start", self.window_size)
        form.addRow("Rhythmus, wenn beim Kunden keiner steht", self.default_rhythm)
        form.addRow("Zahlungsziel bei Überweisung", self.payment_term)
        form.addRow("Ablageordner (enthält „Kunden“)", root_row)
        # Festschreibung (Odoo-Sperrdatum): Rechnungen/Gutschriften bis zu diesem Datum
        # lassen sich nicht mehr loeschen, nur stornieren. Ohne Haekchen: wie bisher.
        self.lock_enabled_box = QCheckBox("Rechnungen festschreiben bis")
        self.lock_date = DateInput()
        self.lock_date.setMaximumDate(QDate.currentDate())
        self.lock_date.setEnabled(False)
        self.lock_enabled_box.toggled.connect(self._lock_toggled)
        lock_row = QHBoxLayout()
        lock_row.addWidget(self.lock_enabled_box)
        lock_row.addWidget(self.lock_date)
        lock_row.addStretch()
        form.addRow("Abgeschlossener Zeitraum", lock_row)
        # GiroCode: Standard aus; erscheint nur mit echten Firmendaten und gueltiger IBAN.
        self.girocode_box = QCheckBox("GiroCode (QR-Code zum Bezahlen) auf Überweisungs-Rechnungen")
        self.girocode_hint = QLabel("")
        self.girocode_hint.setObjectName("muted")
        self.girocode_hint.setWordWrap(True)
        girocode_column = QVBoxLayout()
        girocode_column.setSpacing(2)
        girocode_column.addWidget(self.girocode_box)
        girocode_column.addWidget(self.girocode_hint)
        form.addRow("Rechnung", girocode_column)
        # Druckpapier: Die abgelegten PDFs tragen immer den Briefbogen (Mail, Archiv).
        self.letterhead_paper_box = QCheckBox("Im Drucker liegt Briefbogenpapier – ohne Briefkopf drucken")
        form.addRow("Drucken", self.letterhead_paper_box)
        # Automationen (Vorschlag 2026-10-17) - Standardwerte, hier aenderbar.
        self.auto_fee_box = QCheckBox("Lieferpauschale automatisch vorschlagen – entfällt ab")
        self.fee_threshold = QSpinBox()
        self.fee_threshold.setRange(1, 99)
        self.fee_threshold.setSuffix(" Trägern")
        fee_row = QHBoxLayout()
        fee_row.addWidget(self.auto_fee_box)
        fee_row.addWidget(self.fee_threshold)
        fee_row.addStretch()
        form.addRow("Lieferpauschale", fee_row)
        self.calls_per_day = QSpinBox()
        self.calls_per_day.setRange(1, 300)
        self.calls_per_day.setSuffix(" pro Bürotag")
        form.addRow("Wiedervorlagen verteilen", self.calls_per_day)
        self.reminder_first = QSpinBox()
        self.reminder_first.setRange(1, 120)
        self.reminder_first.setSuffix(" Tage nach Fälligkeit")
        self.reminder_second = QSpinBox()
        self.reminder_second.setRange(1, 120)
        self.reminder_second.setSuffix(" Tage danach")
        reminder_row = QHBoxLayout()
        reminder_row.addWidget(QLabel("1. nach"))
        reminder_row.addWidget(self.reminder_first)
        reminder_row.addWidget(QLabel("2. nach weiteren"))
        reminder_row.addWidget(self.reminder_second)
        reminder_row.addStretch()
        form.addRow("Zahlungserinnerung", reminder_row)
        self.reminder_text = QPlainTextEdit()
        self.reminder_text.setFixedHeight(90)
        form.addRow("Text der Erinnerung", self.reminder_text)
        self.auto_backup_label = QLabel("–")
        self.auto_backup_label.setObjectName("fieldValue")
        self.auto_backup_label.setWordWrap(True)
        self.auto_backup_button = QPushButton("Ordner wählen …")
        set_button_role(self.auto_backup_button, "secondary")
        self.auto_backup_button.clicked.connect(self.choose_auto_backup_target)
        self.auto_backup_clear = QPushButton("Aus")
        set_button_role(self.auto_backup_clear, "quiet")
        self.auto_backup_clear.clicked.connect(self.clear_auto_backup_target)
        backup_row = QHBoxLayout()
        backup_row.addWidget(self.auto_backup_label, 1)
        backup_row.addWidget(self.auto_backup_button)
        backup_row.addWidget(self.auto_backup_clear)
        form.addRow("Beim Beenden sichern nach", backup_row)
        self._auto_backup_target = None
        # Belegausgabe: was beim Erstellen automatisch entsteht; alles andere per Knopf
        # "PDF" / "Als Excel" auf der Belegkarte.
        self.auto_output_boxes: dict[tuple[str, str], QCheckBox] = {}
        for document_type in AUTO_OUTPUT_TYPES:
            row = QHBoxLayout()
            for asset, label in (("pdf", "PDF"), ("excel", "Excel")):
                box = QCheckBox(label)
                self.auto_output_boxes[(document_type, asset)] = box
                row.addWidget(box)
            row.addStretch()
            form.addRow(f"{document_type}: automatisch erzeugen", row)
        layout.addLayout(form)

        hint = QLabel(
            "Der Ablageordner gilt nach dem nächsten Programmstart. Die Fenstergröße wird sofort übernommen. "
            "Festgeschriebene Rechnungen und Gutschriften lassen sich nicht mehr löschen, nur stornieren "
            "(z. B. nach Abgabe der Umsatzsteuer-Voranmeldung)."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        actions = QHBoxLayout()
        actions.addStretch()
        self.save_button = QPushButton("Speichern")
        set_button_role(self.save_button, "primary")
        self.save_button.clicked.connect(self.save)
        actions.addWidget(self.save_button)
        layout.addLayout(actions)

        self.status_label = QLabel("")
        self.status_label.setObjectName("muted")
        layout.addWidget(self.status_label)
        layout.addStretch()

    def refresh(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            self.window_size.setCurrentIndex(max(0, self.window_size.findData(get_window_size_option(session))))
            self.default_rhythm.setValue(get_default_rhythm_weeks(session))
            self.payment_term.setValue(get_payment_term_days(session))
            self._storage_root = get_storage_root(session)
            self.girocode_box.setChecked(is_girocode_enabled(session))
            self.letterhead_paper_box.setChecked(is_letterhead_paper(session))
            self.auto_fee_box.setChecked(is_auto_fee_enabled(session))
            self.fee_threshold.setValue(get_fee_threshold(session))
            self.calls_per_day.setValue(get_calls_per_day(session))
            first, second = get_reminder_days(session)
            self.reminder_first.setValue(first)
            self.reminder_second.setValue(second)
            self.reminder_text.setPlainText(get_reminder_text(session))
            self._auto_backup_target = get_auto_backup_target(session)
            konto = konto_aus_firmendaten(get_company_profile(session))
            lock_date = get_lock_date(session)
            self.lock_enabled_box.setChecked(lock_date is not None)
            self.lock_date.setEnabled(lock_date is not None)
            if lock_date is not None:
                self.lock_date.set_iso_date(lock_date)
            for document_type in AUTO_OUTPUT_TYPES:
                assets = get_auto_outputs(session, document_type)
                for asset in ("pdf", "excel"):
                    self.auto_output_boxes[(document_type, asset)].setChecked(asset in assets)
        finally:
            session.close()
        self.storage_root_label.setText(str(self._storage_root) if self._storage_root else "–")
        self.auto_backup_label.setText(
            str(self._auto_backup_target) if self._auto_backup_target else "aus – z. B. USB-Stick oder NAS-Ordner wählen"
        )
        self.girocode_hint.setText(
            "Erscheint erst, wenn unter Verwaltung → Firmendaten echte Angaben und eine IBAN mit gültiger "
            "Prüfziffer stehen."
            if konto is None
            else f"Konto im Code: {konto.name}, IBAN {konto.iban} – muss zur Bankverbindung auf dem Briefbogen passen."
        )

    def _lock_toggled(self, checked: bool) -> None:
        self.lock_date.setEnabled(checked)
        if checked and not self.lock_date.iso_date():
            # Vorschlag: Ende des Vormonats (typisch nach der Voranmeldung).
            today = QDate.currentDate()
            self.lock_date.setDate(QDate(today.year(), today.month(), 1).addDays(-1))

    def choose_auto_backup_target(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Wohin soll beim Beenden gesichert werden?", str(Path.home()))
        if chosen:
            self._auto_backup_target = Path(chosen)
            self.auto_backup_label.setText(chosen)

    def clear_auto_backup_target(self) -> None:
        self._auto_backup_target = None
        self.auto_backup_label.setText("aus – z. B. USB-Stick oder NAS-Ordner wählen")

    def choose_storage_root(self) -> None:
        start = str(self._storage_root or Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Ablageordner wählen", start)
        if chosen:
            self._storage_root = Path(chosen)
            self.storage_root_label.setText(chosen)

    def save(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            set_window_size_option(session, self.window_size.currentData())
            set_default_rhythm_weeks(session, self.default_rhythm.value())
            set_payment_term_days(session, self.payment_term.value())
            if self._storage_root is not None:
                set_storage_root(session, self._storage_root)
            set_lock_date(session, self.lock_date.iso_date() if self.lock_enabled_box.isChecked() else None)
            set_girocode_enabled(session, self.girocode_box.isChecked())
            set_letterhead_paper(session, self.letterhead_paper_box.isChecked())
            set_auto_fee_enabled(session, self.auto_fee_box.isChecked())
            set_fee_threshold(session, self.fee_threshold.value())
            set_calls_per_day(session, self.calls_per_day.value())
            set_reminder_days(session, self.reminder_first.value(), self.reminder_second.value())
            set_reminder_text(session, self.reminder_text.toPlainText())
            set_auto_backup_target(session, self._auto_backup_target)
            for document_type in AUTO_OUTPUT_TYPES:
                set_auto_outputs(
                    session,
                    document_type,
                    {asset for asset in ("pdf", "excel") if self.auto_output_boxes[(document_type, asset)].isChecked()},
                )
        finally:
            session.close()
        self.window_size_changed.emit(self.window_size.currentData())
        report(self, "Einstellungen gespeichert.", "ok")
