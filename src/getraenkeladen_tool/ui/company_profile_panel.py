from dataclasses import dataclass
from functools import partial

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .components.message_bar import report
from ..models import CompanyProfile
from ..schemas import CompanyProfileUpdate
from ..services.e_invoice_service import e_invoice_hints
from ..services.company_profile_service import company_profile_has_placeholders, get_company_profile, update_company_profile
from ..services.settings_service import is_e_invoice_enabled, set_e_invoice_enabled
from .background_task import BackgroundTask
from .layouts import ContentSurface, PageHeader, WorkspaceCard, configure_form_layout, set_button_role


COMPANY_PROFILE_FIELDS = (
    ("legal_name", "Firmenname"),
    ("street", "Straße, Hausnummer"),
    ("postal_code", "PLZ"),
    ("city", "Ort"),
    ("country_code", "Land (Code)"),
    ("ust_id_nr", "USt-IdNr."),
    ("steuernummer", "Steuernummer"),
    ("iban", "IBAN"),
    ("bic", "BIC"),
    ("bank_name", "Bank"),
    ("email", "E-Mail"),
    ("phone", "Telefon"),
    ("handelsregister_nr", "Handelsregister-Nr."),
    ("handelsregistergericht", "Registergericht"),
    ("geschaeftsfuehrer", "Geschäftsführer"),
)
COMPANY_PROFILE_HELP_TEXT = (
    "Diese Angaben stehen künftig auf jeder Rechnung und werden ab 01.01.2027 auch für die "
    "E-Rechnung gesetzlich benötigt (Wachstumschancengesetz).\n\n"
    "USt-IdNr., Steuernummer und IBAN sind Pflicht - erst wenn hier keine Platzhalter mehr "
    "stehen, lässt sich unten \"E-Rechnung für neue Rechnungen aktivieren\" einschalten.\n\n"
    "Solange der Schalter aus ist, ändert sich am gewohnten Rechnungs-PDF nichts - es wird "
    "einfach wie bisher erzeugt."
)


@dataclass(frozen=True, slots=True)
class CompanyProfileLoadResult:
    legal_name: str
    street: str
    postal_code: str
    city: str
    country_code: str
    ust_id_nr: str | None
    steuernummer: str | None
    iban: str | None
    bic: str | None
    bank_name: str | None
    email: str | None
    phone: str | None
    handelsregister_nr: str | None
    handelsregistergericht: str | None
    geschaeftsfuehrer: str | None
    has_placeholders: bool
    e_invoice_enabled: bool
    hints: tuple[str, ...] = ()


def _load_company_profile_in_background(session_factory) -> CompanyProfileLoadResult:
    session = session_factory()
    try:
        profile = get_company_profile(session)
        return CompanyProfileLoadResult(
            legal_name=profile.legal_name,
            street=profile.street,
            postal_code=profile.postal_code,
            city=profile.city,
            country_code=profile.country_code,
            ust_id_nr=profile.ust_id_nr,
            steuernummer=profile.steuernummer,
            iban=profile.iban,
            bic=profile.bic,
            bank_name=profile.bank_name,
            email=profile.email,
            phone=profile.phone,
            handelsregister_nr=profile.handelsregister_nr,
            handelsregistergericht=profile.handelsregistergericht,
            geschaeftsfuehrer=profile.geschaeftsfuehrer,
            has_placeholders=company_profile_has_placeholders(profile),
            e_invoice_enabled=is_e_invoice_enabled(session),
            hints=tuple(e_invoice_hints(profile, None)),
        )
    finally:
        session.close()


def _save_company_profile_in_background(session_factory, payload: CompanyProfileUpdate) -> CompanyProfile:
    session = session_factory()
    try:
        return update_company_profile(session, payload)
    finally:
        session.close()


def _set_e_invoice_enabled_in_background(session_factory, enabled: bool) -> bool:
    session = session_factory()
    try:
        set_e_invoice_enabled(session, enabled)
        return enabled
    finally:
        session.close()


class CompanyProfilePanel(QWidget):
    """Firmenstammdaten fuer den Rechnungskopf und die E-Rechnung (ZUGFeRD/Factur-X).

    Die E-Rechnung bleibt bewusst ausgeschaltet, bis hier echte Werte statt der
    beim ersten Start angelegten Platzhalter stehen -- siehe
    ``company_profile_service.PLACEHOLDER_MARKER``.
    """

    back_requested = Signal()

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.has_loaded = False
        self._load_task = BackgroundTask(self)
        self._save_task = BackgroundTask(self)
        self._toggle_task = BackgroundTask(self)
        self._has_placeholders = True

        self.fields: dict[str, QLineEdit] = {}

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
                "Firmendaten",
                "Pflichtangaben für Rechnungskopf und E-Rechnung. Ohne echte Werte hier bleibt die "
                "E-Rechnung ausgeschaltet.",
                header_actions,
            )
        )

        data_box = WorkspaceCard(
            "Firmenstammdaten",
            "USt-IdNr., Steuernummer und IBAN sind für die E-Rechnung zwingend nötig.",
            tone="audit",
        )
        form = QFormLayout()
        configure_form_layout(form)
        for field_name, label in COMPANY_PROFILE_FIELDS:
            field = QLineEdit()
            self.fields[field_name] = field
            form.addRow(label, field)
        data_box.layout.addLayout(form)

        self.save_button = QPushButton("Firmendaten speichern")
        set_button_role(self.save_button, "primary")
        self.save_button.clicked.connect(self.save_company_profile)
        actions = QHBoxLayout()
        actions.addWidget(self.save_button)
        actions.addStretch()
        data_box.layout.addLayout(actions)
        layout.addWidget(data_box)

        e_invoice_box = WorkspaceCard(
            "E-Rechnung (ZUGFeRD/Factur-X)",
            "Ab 01.01.2027 gesetzlich vorgeschrieben. Erst aktivieren, wenn oben echte Firmendaten stehen.",
            tone="route",
        )
        self.e_invoice_toggle = QCheckBox("E-Rechnung für neue Rechnungen aktivieren")
        self.e_invoice_toggle.toggled.connect(self.toggle_e_invoice)
        e_invoice_box.layout.addWidget(self.e_invoice_toggle)
        self.e_invoice_hint_label = QLabel()
        self.e_invoice_hint_label.setObjectName("muted")
        self.e_invoice_hint_label.setWordWrap(True)
        e_invoice_box.layout.addWidget(self.e_invoice_hint_label)
        layout.addWidget(e_invoice_box)

        self.status_label = QLabel("Firmendaten werden geladen...")
        self.status_label.setObjectName("muted")
        layout.addWidget(self.status_label)
        layout.addStretch()

    def ensure_loaded(self) -> None:
        if self.has_loaded:
            return
        self.has_loaded = True
        self._reload()

    def _reload(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        self._load_task.start(
            partial(_load_company_profile_in_background, self.session_factory),
            on_success=self._show_loaded_profile,
            on_error=self._show_error,
        )

    def _show_loaded_profile(self, result: object) -> None:
        if not isinstance(result, CompanyProfileLoadResult):
            self._show_error("Firmendaten konnten nicht gelesen werden.")
            return
        for field_name, _label in COMPANY_PROFILE_FIELDS:
            self.fields[field_name].setText(getattr(result, field_name) or "")
        self._has_placeholders = result.has_placeholders
        self._profile_hints = list(result.hints)
        self.e_invoice_toggle.blockSignals(True)
        self.e_invoice_toggle.setChecked(result.e_invoice_enabled)
        self.e_invoice_toggle.blockSignals(False)
        self._update_e_invoice_hint()
        self.status_label.setText("Firmendaten geladen.")

    def _update_e_invoice_hint(self) -> None:
        hints = getattr(self, "_profile_hints", [])
        if hints:
            # Pruefziffern und Testdaten wie Odoo base_vat/base_iban - nur Hinweis.
            self.e_invoice_hint_label.setText("Bitte prüfen:\n" + "\n".join(f"• {hint}" for hint in hints))
            return
        if self._has_placeholders:
            self.e_invoice_hint_label.setText(
                "Es stehen noch Platzhalterwerte (\"TODO: ...\") in den Firmendaten. Bitte erst echte "
                "Werte eintragen und speichern, dann aktivieren."
            )
        else:
            self.e_invoice_hint_label.setText(
                "Firmendaten sind vollständig. Die E-Rechnung kann aktiviert werden."
            )

    def show_help(self) -> None:
        QMessageBox.information(self, "Hilfe: Firmendaten & E-Rechnung", COMPANY_PROFILE_HELP_TEXT)

    def save_company_profile(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        try:
            payload = CompanyProfileUpdate(
                **{field_name: self._field_value(field_name) for field_name, _label in COMPANY_PROFILE_FIELDS}
            )
        except ValueError as error:
            self.status_label.setText(f"Bitte Angaben prüfen: {error}")
            return
        self.save_button.setEnabled(False)
        self._save_task.start(
            partial(_save_company_profile_in_background, self.session_factory, payload),
            on_success=self._show_saved,
            on_error=self._show_error,
            on_finished=lambda: self.save_button.setEnabled(True),
        )

    def _field_value(self, field_name: str) -> str | None:
        text = self.fields[field_name].text().strip()
        return text or None

    def _show_saved(self, result: object) -> None:
        if not isinstance(result, CompanyProfile):
            self._show_error("Firmendaten konnten nicht gespeichert werden.")
            return
        self._has_placeholders = company_profile_has_placeholders(result)
        self._profile_hints = e_invoice_hints(result, None)
        self._update_e_invoice_hint()
        report(self, "Firmendaten gespeichert.")

    def toggle_e_invoice(self, checked: bool) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        if checked and self._has_placeholders:
            QMessageBox.warning(
                self,
                "Firmendaten unvollständig",
                "Es stehen noch Platzhalterwerte in den Firmendaten. Bitte erst echte Werte eintragen "
                "und speichern, bevor die E-Rechnung aktiviert wird.",
            )
            self.e_invoice_toggle.blockSignals(True)
            self.e_invoice_toggle.setChecked(False)
            self.e_invoice_toggle.blockSignals(False)
            return
        self._toggle_task.start(
            partial(_set_e_invoice_enabled_in_background, self.session_factory, checked),
            on_success=self._show_toggle_result,
            on_error=self._show_error,
        )

    def _show_toggle_result(self, enabled: object) -> None:
        report(self, "E-Rechnung aktiviert." if enabled else "E-Rechnung deaktiviert.")

    def _show_error(self, error: Exception | str) -> None:
        self.status_label.setText(f"Fehler: {str(error).strip() or type(error).__name__}")
