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
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..services.settings_service import (
    WINDOW_SIZE_OPTIONS,
    get_auto_outputs,
    get_default_rhythm_weeks,
    is_girocode_enabled,
    get_lock_date,
    get_payment_term_days,
    get_storage_root,
    get_window_size_option,
    set_auto_outputs,
    set_default_rhythm_weeks,
    set_girocode_enabled,
    set_lock_date,
    set_payment_term_days,
    set_storage_root,
    set_window_size_option,
)
from ..services.company_profile_service import get_company_profile
from ..services.girocode_service import konto_aus_firmendaten
from .components.message_bar import report
from .date_input import DateInput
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
