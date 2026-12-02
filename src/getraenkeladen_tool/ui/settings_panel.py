from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..services.master_data_import_service import (
    MasterDataImportPreview,
    count_master_data,
    get_linked_article_path,
    get_linked_customer_path,
    import_master_data,
    preview_master_data,
    set_linked_article_path,
    set_linked_customer_path,
)
from .background_task import BackgroundTask
from .layouts import ContentSurface, PageHeader, WorkspaceCard, configure_form_layout, set_button_role


SETTINGS_PANEL_ACTIONS = {
    "chooseCustomerFileButton": "Kundenliste wählen",
    "chooseArticleFileButton": "Artikelliste wählen",
    "previewMasterDataButton": "Import prüfen",
    "importMasterDataButton": "Import starten",
}
SETTINGS_BUTTON_ROLES = {
    "chooseCustomerFileButton": "quiet",
    "chooseArticleFileButton": "quiet",
    "previewMasterDataButton": "secondary",
    "importMasterDataButton": "primary",
}
SETTINGS_PANEL_SECTIONS = ("Excel-Stammdaten importieren",)
AUTO_SYNC_DEFAULT_MINUTES = 30
SETTINGS_HELP_TEXT = (
    "Kundenliste und Artikelliste (die zwei führenden Excel-Dateien) hier einmal auswählen - "
    "die App liest sie sofort ein und danach regelmäßig automatisch neu, aktuellste Preise und "
    "neue Kunden/Artikel eingeschlossen.\n\n"
    "\"Import prüfen\" zeigt, was sich seit dem letzten Einlesen in den Listen geändert hat, "
    "\"Import starten\" übernimmt es von Hand, ohne auf den nächsten Abgleich zu warten.\n\n"
    "Die Originaldateien werden dabei nur gelesen, nie verändert. Bereits vorhandene Kunden/"
    "Artikel werden anhand des Namens aktualisiert, nicht doppelt angelegt."
)
PREVIEW_ACTION_LABELS = {
    "create": "neu",
    "update": "geändert",
    "unclear": "mehrfach in der Liste",
    "skip": "übersprungen",
}
AUTO_SYNC_MIN_MINUTES = 5
AUTO_SYNC_MAX_MINUTES = 240


@dataclass(frozen=True, slots=True)
class MasterDataImportSummary:
    products_created: int
    products_updated: int
    customers_created: int
    customers_updated: int
    products_total: int = 0
    customers_total: int = 0

    @property
    def has_changes(self) -> bool:
        return any((self.products_created, self.products_updated, self.customers_created, self.customers_updated))

    @property
    def in_program_text(self) -> str:
        return f"Im Programm jetzt: {self.products_total} Artikel, {self.customers_total} Kunden."


@dataclass(frozen=True, slots=True)
class LinkedMasterDataPaths:
    article_path: Path | None
    customer_path: Path | None


def _preview_master_data_in_background(
    session_factory, article_path: Path | None, customer_path: Path | None
) -> MasterDataImportPreview:
    session = session_factory()
    try:
        return preview_master_data(session, article_path=article_path, customer_path=customer_path)
    finally:
        session.close()


def _import_master_data_in_background(
    session_factory, article_path: Path | None, customer_path: Path | None
) -> MasterDataImportSummary:
    session = session_factory()
    try:
        result = import_master_data(session, article_path=article_path, customer_path=customer_path)
        products_total, customers_total = count_master_data(session)
        return MasterDataImportSummary(
            products_total=products_total,
            customers_total=customers_total,
            products_created=result.products_created,
            products_updated=result.products_updated,
            customers_created=result.customers_created,
            customers_updated=result.customers_updated,
        )
    finally:
        session.close()


def _load_linked_master_data_paths_in_background(session_factory) -> LinkedMasterDataPaths:
    session = session_factory()
    try:
        return LinkedMasterDataPaths(
            article_path=get_linked_article_path(session),
            customer_path=get_linked_customer_path(session),
        )
    finally:
        session.close()


def _link_article_file_in_background(session_factory, path: Path) -> Path:
    session = session_factory()
    try:
        set_linked_article_path(session, path)
        return path
    finally:
        session.close()


def _link_customer_file_in_background(session_factory, path: Path) -> Path:
    session = session_factory()
    try:
        set_linked_customer_path(session, path)
        return path
    finally:
        session.close()


class SettingsPanel(QWidget):
    """Verlinkt die zwei fuehrenden Excel-Dateien (Kunden, Artikel) und holt von dort die Daten.

    Ueberarbeitet wird vorerst nur in Excel selbst: Das Programm liest die
    verlinkten Dateien regelmaessig im Hintergrund neu ein (aktuellste Preise,
    neu angelegte Artikel/Kunden), zusaetzlich lassen sich Vorschau und Import
    auch jederzeit von Hand anstossen.
    """

    back_requested = Signal()
    master_data_changed = Signal()

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.article_path: Path | None = None
        self.customer_path: Path | None = None
        self.has_loaded = False
        self._preview_task = BackgroundTask(self)
        self._master_data_task = BackgroundTask(self)
        self._auto_sync_task = BackgroundTask(self)
        self._settings_load_task = BackgroundTask(self)
        self._article_link_task = BackgroundTask(self)
        self._customer_link_task = BackgroundTask(self)
        self._auto_sync_timer = QTimer(self)
        self._auto_sync_timer.timeout.connect(self._run_auto_sync)

        self.status_label = QLabel("Kunden- und Artikelliste auswählen, sie werden dann sofort eingelesen.")
        self.status_label.setObjectName("muted")
        self.preview_label = QLabel("Nach „Import prüfen“ erscheint hier eine kurze Vorschau der Änderungen.")
        self.preview_label.setObjectName("sectionSubtitle")
        self.preview_label.setWordWrap(True)

        self.customer_file_field = QLineEdit()
        self.customer_file_field.setReadOnly(True)
        self.customer_file_field.setPlaceholderText("Keine Kundenliste verknüpft")
        self.article_file_field = QLineEdit()
        self.article_file_field.setReadOnly(True)
        self.article_file_field.setPlaceholderText("Keine Artikelliste verknüpft")

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        self.back_button = QPushButton("Zurück zur Verwaltung")
        set_button_role(self.back_button, "quiet")
        self.back_button.clicked.connect(lambda _checked=False: self.back_requested.emit())
        self.help_button = QPushButton("?")
        self.help_button.setObjectName("helpButton")
        set_button_role(self.help_button, "quiet")
        self.help_button.clicked.connect(self.show_help)
        header_actions = QWidget()
        header_actions_layout = QHBoxLayout(header_actions)
        header_actions_layout.setContentsMargins(0, 0, 0, 0)
        header_actions_layout.setSpacing(8)
        header_actions_layout.addWidget(self.back_button)
        header_actions_layout.addWidget(self.help_button)
        layout.addWidget(
            PageHeader(
                "Excel-Import",
                "Die Excel-Tabellen sind führend. Einmal verlinken, überarbeitet wird vorerst nur in Excel.",
                header_actions,
            )
        )

        import_box = WorkspaceCard(
            SETTINGS_PANEL_SECTIONS[0],
            "Die Excel-Dateien werden nur gelesen. Änderungen landen in der Datenbank und werden protokolliert.",
            tone="audit",
        )
        import_layout = import_box.layout
        import_form = QFormLayout()
        configure_form_layout(import_form)
        import_form.addRow("Kundenliste (Stammdaten)", self._customer_file_row())
        import_form.addRow("Artikelliste (Preise)", self._article_file_row())
        import_layout.addLayout(import_form)
        self.preview_master_data_button = self._button("previewMasterDataButton")
        self.import_master_data_button = self._button("importMasterDataButton")
        import_actions = QHBoxLayout()
        import_actions.addWidget(self.preview_master_data_button)
        import_actions.addWidget(self.import_master_data_button)
        import_actions.addStretch()
        import_layout.addLayout(import_actions)
        layout.addWidget(import_box)
        layout.addWidget(self.preview_label)
        layout.addWidget(self.status_label)

        auto_box = WorkspaceCard(
            "Automatischer Datenabgleich",
            "Liest die verlinkten Excel-Dateien im Hintergrund regelmäßig neu ein: aktuellste Preise werden "
            "übernommen, neu angelegte Artikel und Kunden kommen automatisch ins Programm.",
            tone="audit",
        )
        auto_layout = auto_box.layout
        self.auto_sync_toggle = QCheckBox("Automatisch regelmäßig abgleichen")
        self.auto_sync_toggle.setChecked(True)
        auto_layout.addWidget(self.auto_sync_toggle)
        interval_row = QHBoxLayout()
        interval_row.addWidget(QLabel("Intervall"))
        self.auto_sync_interval = QSpinBox()
        self.auto_sync_interval.setRange(AUTO_SYNC_MIN_MINUTES, AUTO_SYNC_MAX_MINUTES)
        self.auto_sync_interval.setValue(AUTO_SYNC_DEFAULT_MINUTES)
        self.auto_sync_interval.setSuffix(" Min.")
        interval_row.addWidget(self.auto_sync_interval)
        interval_row.addStretch()
        auto_layout.addLayout(interval_row)
        self.auto_sync_status_label = QLabel("Automatischer Abgleich noch nicht gelaufen.")
        self.auto_sync_status_label.setObjectName("muted")
        self.auto_sync_status_label.setWordWrap(True)
        auto_layout.addWidget(self.auto_sync_status_label)
        layout.addWidget(auto_box)
        layout.addStretch()

        self.preview_master_data_button.clicked.connect(self.preview_master_data)
        self.import_master_data_button.clicked.connect(self.import_master_data)
        self.auto_sync_toggle.toggled.connect(self._apply_auto_sync_schedule)
        self.auto_sync_interval.valueChanged.connect(self._apply_auto_sync_schedule)
        self._apply_auto_sync_schedule()

    def ensure_loaded(self) -> None:
        """Erstladen erst, wenn der Bereich tatsaechlich geoeffnet wird (siehe MainWindow).

        Die Konstruktion des Panels findet schon beim Programmstart statt, noch
        bevor der Anwender die Verwaltung ueberhaupt oeffnet. Wuerde hier schon
        ein Hintergrund-Laden angestossen, liefe es fuer jedes Panel unnoetig
        mit -- und in Tests, die viele Panels ohne laufende Ereignisschleife
        anlegen, bliebe der Hintergrund-Thread unbeaufsichtigt zurueck.
        """
        if not self.has_loaded:
            self.has_loaded = True
            self._load_linked_paths()

    def _button(self, object_name: str) -> QPushButton:
        button = QPushButton(SETTINGS_PANEL_ACTIONS[object_name])
        button.setObjectName(object_name)
        return set_button_role(button, SETTINGS_BUTTON_ROLES[object_name])

    def _customer_file_row(self) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.customer_file_field)
        self.choose_customer_file_button = self._button("chooseCustomerFileButton")
        self.choose_customer_file_button.clicked.connect(self.choose_customer_file)
        layout.addWidget(self.choose_customer_file_button)
        return row

    def _article_file_row(self) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.article_file_field)
        self.choose_article_file_button = self._button("chooseArticleFileButton")
        self.choose_article_file_button.clicked.connect(self.choose_article_file)
        layout.addWidget(self.choose_article_file_button)
        return row

    def choose_customer_file(self) -> None:
        path = self._choose_excel_file("Kundenliste wählen", self.customer_path)
        if path is not None:
            self._link_customer_file(path)

    def choose_article_file(self) -> None:
        path = self._choose_excel_file("Artikelliste wählen", self.article_path)
        if path is not None:
            self._link_article_file(path)

    def _choose_excel_file(self, title: str, current_path: Path | None) -> Path | None:
        start_dir = str(current_path.parent) if current_path is not None else str(Path.home())
        file_name, _ = QFileDialog.getOpenFileName(self, title, start_dir, "Excel-Dateien (*.xlsx)")
        return Path(file_name) if file_name else None

    def _link_customer_file(self, path: Path) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        self.customer_path = path
        self.customer_file_field.setText(str(path))
        self._customer_link_task.start(
            partial(_link_customer_file_in_background, self.session_factory, path),
            on_success=lambda _path: self._after_link("Kundenliste"),
            on_error=self._show_import_error,
        )

    def _link_article_file(self, path: Path) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        self.article_path = path
        self.article_file_field.setText(str(path))
        self._article_link_task.start(
            partial(_link_article_file_in_background, self.session_factory, path),
            on_success=lambda _path: self._after_link("Artikelliste"),
            on_error=self._show_import_error,
        )

    def _after_link(self, label: str) -> None:
        self.status_label.setText(f"{label} verknüpft. Hole aktuelle Daten...")
        self._run_auto_sync()

    def _load_linked_paths(self) -> None:
        if self.session_factory is None:
            return
        self._settings_load_task.start(
            partial(_load_linked_master_data_paths_in_background, self.session_factory),
            on_success=self._show_linked_paths,
            on_error=lambda _error: None,
        )

    def _show_linked_paths(self, result: object) -> None:
        if not isinstance(result, LinkedMasterDataPaths):
            return
        # Nur befuellen, was noch nicht gesetzt ist: Falls der Anwender waehrend
        # dieses (langsamen) Erstladens bereits selbst eine Datei verlinkt hat,
        # soll dieser veraltete Ladevorgang die frischere Auswahl nicht ueberschreiben.
        if self.article_path is None and result.article_path is not None:
            self.article_path = result.article_path
            self.article_file_field.setText(str(self.article_path))
        if self.customer_path is None and result.customer_path is not None:
            self.customer_path = result.customer_path
            self.customer_file_field.setText(str(self.customer_path))

    def import_master_data(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        self._start_preview(confirm_import=True)

    def show_help(self) -> None:
        QMessageBox.information(self, "Hilfe: Excel-Import", SETTINGS_HELP_TEXT)

    def preview_master_data(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        self._start_preview(confirm_import=False)

    def _start_preview(self, *, confirm_import: bool) -> None:
        if self.article_path is None and self.customer_path is None:
            self.status_label.setText("Bitte zuerst mindestens eine Excel-Datei verknüpfen.")
            return
        if self._master_data_task.is_running or self._auto_sync_task.is_running:
            self.status_label.setText("Ein Excel-Vorgang läuft bereits.")
            return
        self._set_import_running(True)
        if not self._preview_task.start(
            partial(_preview_master_data_in_background, self.session_factory, self.article_path, self.customer_path),
            on_success=lambda preview: self._show_preview(preview, confirm_import=confirm_import),
            on_error=self._show_import_error,
            on_finished=self._refresh_import_running_state,
        ):
            self.status_label.setText("Ein Excel-Vorgang läuft bereits.")
            self._refresh_import_running_state()

    def _show_preview(self, preview: object, *, confirm_import: bool) -> None:
        if not isinstance(preview, MasterDataImportPreview):
            self._show_import_error("Import-Vorschau konnte nicht gelesen werden.")
            return
        examples = "\n".join(
            f"- {item.name or 'Zeile ' + str(item.source_row)}: {PREVIEW_ACTION_LABELS[item.action]}"
            for item in preview.items[:8]
        )
        details = f"\n\nBeispiele:\n{examples}" if examples else ""
        self.preview_label.setText(preview.safety_report_text + details)
        self.status_label.setText(f"Import-Vorschau: {preview.summary_text} {preview.in_program_text}")
        if not confirm_import:
            return
        answer = QMessageBox.question(
            self,
            "Import bestätigen",
            "Diese Änderungen wurden gefunden:\n\n"
            f"{preview.safety_report_text}\n\n"
            "Import jetzt ausführen?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            self.status_label.setText(f"Import nicht ausgeführt. Vorschau: {preview.summary_text}")
            return
        self._start_import()

    def _start_import(self) -> None:
        if self._auto_sync_task.is_running:
            self.status_label.setText("Ein Excel-Vorgang läuft bereits.")
            return
        self._set_import_running(True)
        if not self._master_data_task.start(
            partial(_import_master_data_in_background, self.session_factory, self.article_path, self.customer_path),
            on_success=self._show_import_result,
            on_error=self._show_import_error,
            on_finished=self._refresh_import_running_state,
        ):
            self.status_label.setText("Ein Excel-Vorgang läuft bereits.")
            self._refresh_import_running_state()

    def _show_import_result(self, result: object) -> None:
        if not isinstance(result, MasterDataImportSummary):
            self._show_import_error("Import-Ergebnis konnte nicht gelesen werden.")
            return
        self.status_label.setText(
            "Import abgeschlossen: "
            f"{result.customers_created} Kunden neu, {result.customers_updated} Kunden aktualisiert, "
            f"{result.products_created} Produkte neu, {result.products_updated} Produkte aktualisiert. "
            f"{result.in_program_text}"
        )
        if result.has_changes:
            self.master_data_changed.emit()

    def _show_import_error(self, error: Exception | str) -> None:
        self.status_label.setText(f"Excel-Vorgang fehlgeschlagen: {str(error).strip() or type(error).__name__}")

    def _refresh_import_running_state(self) -> None:
        self._set_import_running(
            self._preview_task.is_running or self._master_data_task.is_running or self._auto_sync_task.is_running
        )

    def _set_import_running(self, is_running: bool) -> None:
        self.choose_customer_file_button.setEnabled(not is_running)
        self.choose_article_file_button.setEnabled(not is_running)
        self.preview_master_data_button.setEnabled(not is_running)
        self.import_master_data_button.setEnabled(not is_running)
        if is_running:
            self.status_label.setText("Excel-Dateien werden verarbeitet...")

    def _apply_auto_sync_schedule(self) -> None:
        self._auto_sync_timer.stop()
        if self.auto_sync_toggle.isChecked():
            self._auto_sync_timer.start(self.auto_sync_interval.value() * 60_000)

    def _run_auto_sync(self) -> None:
        if self.session_factory is None:
            return
        if self._preview_task.is_running or self._master_data_task.is_running or self._auto_sync_task.is_running:
            return  # Naechster Timer-Durchlauf versucht es erneut, laesst laufende Vorgaenge in Ruhe.
        if self.article_path is None and self.customer_path is None:
            return
        self._set_import_running(True)
        self._auto_sync_task.start(
            partial(_import_master_data_in_background, self.session_factory, self.article_path, self.customer_path),
            on_success=self._show_auto_sync_result,
            on_error=self._show_auto_sync_error,
            on_finished=self._refresh_import_running_state,
        )

    def _show_auto_sync_result(self, result: object) -> None:
        if not isinstance(result, MasterDataImportSummary):
            self._show_auto_sync_error("Automatischer Abgleich: Ergebnis konnte nicht gelesen werden.")
            return
        timestamp = datetime.now().strftime("%d.%m.%Y %H:%M")
        self.auto_sync_status_label.setText(
            f"Letzter Abgleich ({timestamp}): "
            f"{result.products_created} Artikel neu, {result.products_updated} Artikel/Preise aktualisiert, "
            f"{result.customers_created} Kunden neu, {result.customers_updated} Kunden aktualisiert."
        )
        self.status_label.setText(f"Eingelesen. {result.in_program_text}")
        if result.has_changes:
            self.master_data_changed.emit()

    def _show_auto_sync_error(self, error: Exception | str) -> None:
        message = f"Automatischer Abgleich fehlgeschlagen: {str(error).strip() or type(error).__name__}"
        self.auto_sync_status_label.setText(message)
        self.status_label.setText(message)
