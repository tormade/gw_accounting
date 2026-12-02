"""Verwaltung -> Einstellungen: Programmweite Vorgaben an einer Stelle.

Fenstergroesse beim Start, Standard-Rhythmus fuer die Wiedervorlage, Zahlungsziel
fuer Ueberweisungs-Rechnungen, der Ablageordner der Kundenordner und der Ordner
fuer die DATEV-Kopien der Rechnungen. Werte sind Konfiguration (AppSetting), kein Code.
"""

from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..services.settings_service import (
    get_auto_backup_target,
    get_calls_per_day,
    get_datev_folder,
    set_datev_folder,
    get_fee_cents,
    get_sepa_folder,
    get_fee_threshold,
    get_reminder_days,
    get_reminder_text,
    is_auto_fee_enabled,
    set_auto_backup_target,
    set_auto_fee_enabled,
    set_calls_per_day,
    set_fee_cents,
    set_sepa_folder,
    set_fee_threshold,
    set_reminder_days,
    set_reminder_text,
    FONT_SIZE_OPTIONS,
    WINDOW_SIZE_OPTIONS,
    get_font_size_option,
    set_font_size_option,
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
from ..services.number_suggestion_service import (
    aendere_belegnummer_format,
    current_number_format,
    gueltig_ab_bei_aenderung,
    pending_number_format,
)
from .belegnummer_dialog import BelegnummerFormatDialog
from ..services.girocode_service import konto_aus_firmendaten
from ..services.belegausgabe_service import datev_ordner_auffuellen
from .components.message_bar import report
from .file_open import open_in_file_manager
from .date_input import DateInput
from .update_bereich import UpdateBereich
from .components.screen_fit import scrollable
from .layouts import ContentSurface, PageHeader, WorkspaceCard, configure_form_layout, set_button_role


AUTO_OUTPUT_TYPES = ("Lieferschein", "Rechnung", "Gutschrift")
# Abschnitte der Seite in Anzeigereihenfolge (Pruefung 2026-11-14: vorher eine
# lange Liste mit 17 Punkten und "Speichern" ganz unten).
SETTINGS_SECTIONS = (
    "Darstellung",
    "Ablage und Sicherung",
    "Rechnung und Zahlung",
    "Lieferung und Anrufe",
    "Drucken und Belegausgabe",
)
SECTION_HINTS = {
    "Darstellung": "Fenstergröße und Schriftgröße werden sofort übernommen.",
    "Ablage und Sicherung": "Der Ablageordner gilt nach dem nächsten Programmstart.",
    "Rechnung und Zahlung": (
        "Festgeschriebene Rechnungen und Gutschriften lassen sich nicht mehr löschen, nur stornieren "
        "(z. B. nach Abgabe der Umsatzsteuer-Voranmeldung)."
    ),
}
# Gleiche Breite der Beschriftungen in allen Abschnitten, damit die Felder fluchten.
LABEL_WIDTH = 280


class ProgramSettingsPanel(QWidget):
    back_requested = Signal()
    window_size_changed = Signal(str)
    font_size_changed = Signal(str)
    datev_folder_changed = Signal(object)

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self._storage_root: Path | None = None
        # Gespeicherter DATEV-Ordner (None = Standard) und der im Formular gewaehlte.
        self._datev_folder: Path | None = None
        self._datev_folder_saved: Path | None = None
        self.default_datev_folder: Path | None = None

        # Inhalt rollt, "Speichern" bleibt in der Fussleiste sichtbar.
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        surface = ContentSurface()
        root_layout.addWidget(scrollable(surface), 1)
        layout = surface.layout

        self.back_button = QPushButton("Zurück zur Verwaltung")
        set_button_role(self.back_button, "quiet")
        self.back_button.clicked.connect(lambda _checked=False: self.back_requested.emit())
        layout.addWidget(PageHeader("Einstellungen", "", self.back_button))
        self.section_cards: dict[str, WorkspaceCard] = {}
        self._section_forms: dict[str, QFormLayout] = {}
        for title in SETTINGS_SECTIONS:
            card = WorkspaceCard(title)
            section_form = QFormLayout()
            configure_form_layout(section_form)
            card.layout.addLayout(section_form)
            self.section_cards[title] = card
            self._section_forms[title] = section_form
            layout.addWidget(card)
        self.update_bereich = UpdateBereich()
        layout.addWidget(self.update_bereich)

        self.window_size = QComboBox()
        for key, label, _size in WINDOW_SIZE_OPTIONS:
            self.window_size.addItem(label, key)
        self.font_size = QComboBox()
        for key, label, _scale in FONT_SIZE_OPTIONS:
            self.font_size.addItem(label, key)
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

        # Kurze Auswahl- und Zahlenfelder nicht ueber die ganze Seitenbreite ziehen.
        for field in (self.window_size, self.font_size, self.default_rhythm, self.payment_term):
            field.setMaximumWidth(380)
        self._row("Darstellung", "Fenstergröße beim Start", self.window_size)
        self._row("Darstellung", "Schriftgröße", self.font_size)
        self._row("Lieferung und Anrufe", "Rhythmus, wenn beim Kunden keiner steht", self.default_rhythm)
        self._row("Rechnung und Zahlung", "Zahlungsziel bei Überweisung", self.payment_term)
        self._row("Ablage und Sicherung", "Ablageordner (enthält „Kunden“)", root_row)
        # DATEV: Jede Rechnungs-/Gutschrift-PDF wird zusaetzlich hierher kopiert
        # (Unterordner je Monat), damit die Buchhaltung sie gesammelt nach DATEV gibt.
        self.datev_folder_label = QLabel("–")
        self.datev_folder_label.setObjectName("fieldValue")
        self.datev_folder_label.setWordWrap(True)
        self.choose_datev_button = QPushButton("Ändern …")
        set_button_role(self.choose_datev_button, "secondary")
        self.choose_datev_button.clicked.connect(self.choose_datev_folder)
        self.open_datev_button = QPushButton("Öffnen")
        set_button_role(self.open_datev_button, "quiet")
        self.open_datev_button.clicked.connect(self.open_datev_folder)
        self.fill_datev_button = QPushButton("Fehlende Rechnungen kopieren")
        set_button_role(self.fill_datev_button, "quiet")
        self.fill_datev_button.clicked.connect(self.fill_datev_folder)
        datev_row = QHBoxLayout()
        datev_row.addWidget(self.datev_folder_label, 1)
        datev_row.addWidget(self.choose_datev_button)
        datev_row.addWidget(self.open_datev_button)
        datev_hint = QLabel(
            "Jede Rechnung und Storno-Gutschrift wird beim Erstellen zusätzlich als PDF hierher kopiert, "
            "sortiert nach Monat (z. B. 2026-11). Lieferscheine nicht. Mit mehreren PCs einen Ordner auf der NAS wählen."
        )
        datev_hint.setObjectName("muted")
        datev_hint.setWordWrap(True)
        datev_fill_row = QHBoxLayout()
        datev_fill_row.addWidget(self.fill_datev_button)
        datev_fill_row.addStretch()
        datev_column = QVBoxLayout()
        datev_column.setSpacing(4)
        datev_column.addLayout(datev_row)
        datev_column.addWidget(datev_hint)
        datev_column.addLayout(datev_fill_row)
        self._row("Ablage und Sicherung", "DATEV-Ordner (nur Rechnungen)", datev_column)
        # SEPA-Ordner (Christiane, 30.11.2026): Rechnungen mit Lastschrift zusaetzlich hierher.
        self._sepa_folder: Path | None = None
        self.sepa_folder_label = QLabel("–")
        self.sepa_folder_label.setObjectName("fieldValue")
        self.sepa_folder_label.setWordWrap(True)
        self.choose_sepa_button = QPushButton("Ändern …")
        set_button_role(self.choose_sepa_button, "secondary")
        self.choose_sepa_button.clicked.connect(self.choose_sepa_folder)
        self.clear_sepa_button = QPushButton("Keine Kopie")
        set_button_role(self.clear_sepa_button, "quiet")
        self.clear_sepa_button.clicked.connect(lambda _checked=False: self._set_sepa_folder(None))
        sepa_row = QHBoxLayout()
        sepa_row.addWidget(self.sepa_folder_label, 1)
        sepa_row.addWidget(self.choose_sepa_button)
        sepa_row.addWidget(self.clear_sepa_button)
        sepa_hint = QLabel(
            "Rechnungen von Kunden mit Zahlart SEPA-Lastschrift werden beim Erstellen zusätzlich hierher kopiert, "
            "sortiert nach Monat – als Grundlage für den Lastschrifteinzug."
        )
        sepa_hint.setObjectName("muted")
        sepa_hint.setWordWrap(True)
        sepa_column = QVBoxLayout()
        sepa_column.setSpacing(4)
        sepa_column.addLayout(sepa_row)
        sepa_column.addWidget(sepa_hint)
        self._row("Ablage und Sicherung", "SEPA-Ordner (Lastschrift)", sepa_column)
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
        self._row("Rechnung und Zahlung", "Abgeschlossener Zeitraum", lock_row)
        # Belegnummern: nur Anzeige; Aendern ueber einen eigenen Dialog mit Bestaetigung,
        # wirksam erst zum naechsten Geschaeftsjahr, sobald es Belege gibt.
        self.number_format_label = QLabel("–")
        self.number_format_label.setObjectName("fieldValue")
        self.number_format_label.setWordWrap(True)
        self.change_number_format_button = QPushButton("Ändern …")
        set_button_role(self.change_number_format_button, "quiet")
        self.change_number_format_button.clicked.connect(self.change_number_format)
        number_format_row = QHBoxLayout()
        number_format_row.addWidget(self.number_format_label, 1)
        number_format_row.addWidget(self.change_number_format_button)
        self._row("Rechnung und Zahlung", "Belegnummern", number_format_row)
        # GiroCode: Standard aus; erscheint nur mit echten Firmendaten und gueltiger IBAN.
        self.girocode_box = QCheckBox("GiroCode (QR-Code zum Bezahlen) auf Überweisungs-Rechnungen")
        self.girocode_hint = QLabel("")
        self.girocode_hint.setObjectName("muted")
        self.girocode_hint.setWordWrap(True)
        girocode_column = QVBoxLayout()
        girocode_column.setSpacing(2)
        girocode_column.addWidget(self.girocode_box)
        girocode_column.addWidget(self.girocode_hint)
        self._row("Rechnung und Zahlung", "Rechnung", girocode_column)
        # Druckpapier: Die abgelegten PDFs tragen immer den Briefbogen (Mail, Archiv).
        self.letterhead_paper_box = QCheckBox("Im Drucker liegt Briefbogenpapier – ohne Briefkopf drucken")
        self._row("Drucken und Belegausgabe", "Drucken", self.letterhead_paper_box)
        # Automationen (Vorschlag 2026-10-17) - Standardwerte, hier aenderbar.
        self.auto_fee_box = QCheckBox("Lieferpauschale automatisch vorschlagen – entfällt ab")
        self.fee_threshold = QSpinBox()
        self.fee_threshold.setRange(1, 99)
        self.fee_threshold.setSuffix(" Trägern")
        # Betrag der Pauschale (Christiane, 30.11.2026: 5,90 EUR); am Beleg weiter aenderbar.
        self.fee_amount = QDoubleSpinBox()
        self.fee_amount.setRange(0.01, 99.99)
        self.fee_amount.setDecimals(2)
        self.fee_amount.setSuffix(" €")
        self.fee_amount.setAccessibleName("Betrag der Lieferpauschale")
        fee_row = QHBoxLayout()
        fee_row.addWidget(QLabel("Betrag"))
        fee_row.addWidget(self.fee_amount)
        fee_row.addWidget(self.auto_fee_box)
        fee_row.addWidget(self.fee_threshold)
        fee_row.addStretch()
        self._row("Lieferung und Anrufe", "Lieferpauschale", fee_row)
        self.calls_per_day = QSpinBox()
        self.calls_per_day.setRange(1, 300)
        self.calls_per_day.setSuffix(" pro Bürotag")
        self.calls_per_day.setMaximumWidth(380)
        self._row("Lieferung und Anrufe", "Wiedervorlagen verteilen", self.calls_per_day)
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
        self._row("Rechnung und Zahlung", "Zahlungserinnerung", reminder_row)
        self.reminder_text = QPlainTextEdit()
        self.reminder_text.setFixedHeight(90)
        self._row("Rechnung und Zahlung", "Text der Erinnerung", self.reminder_text)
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
        self._row("Ablage und Sicherung", "Beim Beenden sichern nach", backup_row)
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
            self._row("Drucken und Belegausgabe", f"{document_type}: automatisch erzeugen", row)
        for title, text in SECTION_HINTS.items():
            hint = QLabel(text)
            hint.setObjectName("muted")
            hint.setWordWrap(True)
            self.section_cards[title].layout.addWidget(hint)
        layout.addStretch()

        footer = QWidget()
        footer.setObjectName("pageFooter")
        footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        footer_outer = QVBoxLayout(footer)
        footer_outer.setContentsMargins(0, 0, 0, 0)
        footer_surface = ContentSurface(top_margin=10, bottom_margin=10)
        footer_outer.addWidget(footer_surface)
        actions = QHBoxLayout()
        self.status_label = QLabel("")
        self.status_label.setObjectName("muted")
        actions.addWidget(self.status_label, 1)
        self.save_button = QPushButton("Speichern")
        set_button_role(self.save_button, "primary")
        self.save_button.setToolTip("Strg+S")
        self.save_button.clicked.connect(self.save)
        actions.addWidget(self.save_button)
        footer_surface.layout.addLayout(actions)
        root_layout.addWidget(footer)

    def _row(self, section: str, label: str, field) -> None:
        """Zeile in den Abschnitt ``section`` einfuegen; ``field`` ist ein Widget oder Layout."""
        caption = QLabel(label)
        caption.setFixedWidth(LABEL_WIDTH)
        caption.setWordWrap(True)
        self._section_forms[section].addRow(caption, field)

    def refresh(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            self.window_size.setCurrentIndex(max(0, self.window_size.findData(get_window_size_option(session))))
            self.font_size.setCurrentIndex(max(0, self.font_size.findData(get_font_size_option(session))))
            self.default_rhythm.setValue(get_default_rhythm_weeks(session))
            self.payment_term.setValue(get_payment_term_days(session))
            self._storage_root = get_storage_root(session)
            self._datev_folder_saved = get_datev_folder(session)
            self._datev_folder = self._datev_folder_saved
            self.girocode_box.setChecked(is_girocode_enabled(session))
            self.letterhead_paper_box.setChecked(is_letterhead_paper(session))
            self.auto_fee_box.setChecked(is_auto_fee_enabled(session))
            self.fee_threshold.setValue(get_fee_threshold(session))
            self.fee_amount.setValue(get_fee_cents(session) / 100)
            self._set_sepa_folder(get_sepa_folder(session))
            self.calls_per_day.setValue(get_calls_per_day(session))
            first, second = get_reminder_days(session)
            self.reminder_first.setValue(first)
            self.reminder_second.setValue(second)
            self.reminder_text.setPlainText(get_reminder_text(session))
            self._auto_backup_target = get_auto_backup_target(session)
            konto = konto_aus_firmendaten(get_company_profile(session))
            self.number_format_label.setText(self._number_format_text(session))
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
        self._show_datev_folder()
        self.auto_backup_label.setText(
            str(self._auto_backup_target) if self._auto_backup_target else "aus – z. B. USB-Stick oder NAS-Ordner wählen"
        )
        self.girocode_hint.setText(
            "Erscheint erst, wenn unter Verwaltung → Firmendaten echte Angaben und eine IBAN mit gültiger "
            "Prüfziffer stehen."
            if konto is None
            else f"Konto im Code: {konto.name}, IBAN {konto.iban} – muss zur Bankverbindung auf dem Briefbogen passen."
        )

    @staticmethod
    def _number_format_text(session) -> str:
        today = date.today()
        fmt = current_number_format(session, today)
        text = "   ".join(fmt.nummer(art, today.year, 1) for art in ("Rechnung", "Lieferschein", "Gutschrift"))
        pending = pending_number_format(session, today)
        if pending is not None:
            text += f"\nAb 1.1.{pending.ab_jahr}: " + "   ".join(
                pending.format.nummer(art, pending.ab_jahr, 1) for art in ("Rechnung", "Lieferschein", "Gutschrift")
            )
        return text

    def change_number_format(self) -> None:
        if self.session_factory is None:
            return
        today = date.today()
        session = self.session_factory()
        try:
            pending = pending_number_format(session, today)
            aktuell = pending.format if pending is not None else current_number_format(session, today)
            gueltig_ab = gueltig_ab_bei_aenderung(session, today)
        finally:
            session.close()
        dialog = BelegnummerFormatDialog(self, aktuell, gueltig_ab, today.year)
        if not self._exec_number_format_dialog(dialog):
            return
        fmt = dialog.format()
        if not self._confirm_number_format(fmt, gueltig_ab, today.year):
            return
        session = self.session_factory()
        try:
            ab_jahr = aendere_belegnummer_format(session, fmt, today)
            self.number_format_label.setText(self._number_format_text(session))
        except ValueError as error:
            report(self, str(error), "error")
            return
        finally:
            session.close()
        report(self, f"Belegnummern-Format gespeichert, gilt ab {ab_jahr}.", "ok")

    def _exec_number_format_dialog(self, dialog) -> bool:
        return dialog.exec() == BelegnummerFormatDialog.DialogCode.Accepted

    def _confirm_number_format(self, fmt, gueltig_ab: int, current_year: int) -> bool:
        wann = f"ab 1.1.{gueltig_ab}" if gueltig_ab > current_year else "ab sofort"
        answer = QMessageBox.question(
            self,
            "Belegnummern ändern",
            f"Die nächste Rechnung {wann} trägt die Nummer {fmt.nummer('Rechnung', gueltig_ab, 1)}.\n\n"
            "Bereits vergebene Nummern bleiben unverändert. Wirklich ändern?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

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

    # --- SEPA-Ordner ---------------------------------------------------------------------
    def _set_sepa_folder(self, folder: Path | None) -> None:
        self._sepa_folder = folder
        self.sepa_folder_label.setText(str(folder) if folder else "– (keine Kopie)")

    def choose_sepa_folder(self) -> None:
        start = str(self._sepa_folder or Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "SEPA-Ordner wählen (Rechnungen mit Lastschrift)", start)
        if chosen:
            self._set_sepa_folder(Path(chosen))

    # --- DATEV-Ordner --------------------------------------------------------------------
    def effective_datev_folder(self) -> Path | None:
        return self._datev_folder or self.default_datev_folder

    def _show_datev_folder(self) -> None:
        folder = self.effective_datev_folder()
        text = str(folder) if folder else "–"
        if self._datev_folder is None and folder is not None:
            text += "  (Standard)"
        self.datev_folder_label.setText(text)

    def choose_datev_folder(self) -> None:
        start = str(self.effective_datev_folder() or Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "DATEV-Ordner wählen (nur Rechnungen)", start)
        if chosen:
            self._datev_folder = Path(chosen)
            self._show_datev_folder()

    def open_datev_folder(self) -> None:
        folder = self.effective_datev_folder()
        if folder is None:
            return
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            report(self, f"DATEV-Ordner nicht erreichbar: {error}", "error")
            return
        open_in_file_manager(folder)

    def fill_datev_folder(self) -> None:
        folder = self.effective_datev_folder()
        if folder is None or self.session_factory is None:
            return
        session = self.session_factory()
        try:
            result = datev_ordner_auffuellen(session, folder)
        except OSError as error:
            report(self, f"DATEV-Ordner nicht erreichbar: {error}", "error")
            return
        finally:
            session.close()
        if result.fehler:
            report(self, f"{result.kopiert} kopiert, {len(result.fehler)} nicht möglich: {result.fehler[0]}", "warning")
        else:
            report(
                self,
                f"DATEV-Ordner vollständig: {result.kopiert} Rechnungen neu kopiert, {result.schon_da} waren schon da.",
                "ok",
            )

    def ask_fill_datev_folder(self) -> bool:
        answer = QMessageBox.question(
            self,
            "DATEV-Ordner geändert",
            "Sollen auch alle bisherigen Rechnungen in den neuen DATEV-Ordner kopiert werden?\n\n"
            "Neue Rechnungen landen ab jetzt automatisch dort.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        return answer == QMessageBox.StandardButton.Yes

    def save(self) -> None:
        if self.session_factory is None:
            return
        datev_changed = self._datev_folder != self._datev_folder_saved
        session = self.session_factory()
        try:
            set_window_size_option(session, self.window_size.currentData())
            set_font_size_option(session, self.font_size.currentData())
            set_datev_folder(session, self._datev_folder)
            set_default_rhythm_weeks(session, self.default_rhythm.value())
            set_payment_term_days(session, self.payment_term.value())
            if self._storage_root is not None:
                set_storage_root(session, self._storage_root)
            set_lock_date(session, self.lock_date.iso_date() if self.lock_enabled_box.isChecked() else None)
            set_girocode_enabled(session, self.girocode_box.isChecked())
            set_letterhead_paper(session, self.letterhead_paper_box.isChecked())
            set_auto_fee_enabled(session, self.auto_fee_box.isChecked())
            set_fee_threshold(session, self.fee_threshold.value())
            set_fee_cents(session, round(self.fee_amount.value() * 100))
            set_sepa_folder(session, self._sepa_folder)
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
        self.font_size_changed.emit(self.font_size.currentData())
        report(self, "Einstellungen gespeichert.", "ok")
        if datev_changed:
            self._datev_folder_saved = self._datev_folder
            self.datev_folder_changed.emit(self.effective_datev_folder())
            if self.ask_fill_datev_folder():
                self.fill_datev_folder()
