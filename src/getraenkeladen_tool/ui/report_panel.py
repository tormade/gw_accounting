"""Rechnungen: Liste aller Rechnungen mit Filter, Restbetrag und Summe.

Dolibarr-Muster Liste -> Karte: Doppelklick oder Enter oeffnet die
Rechnungskarte (ui/cards/document_cards.InvoiceCard). Zahlungen, PDF und
Stornierung sind Aktionen der Karte, nicht mehr einer Seitenleiste.
"""

from datetime import date
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QDialog,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .components.search import passt
from ..services.report_service import (
    export_daily_deliveries_csv,
    export_due_contacts_csv,
    export_open_items_csv,
    list_daily_deliveries,
    list_due_contacts,
    list_invoice_worklist,
)
from ..services.sample_data_service import seed_demo_workflow
from .components.data_table import DataTable, configure_columns, connect_search_enter
from .components.list_export import export_list_button
from .components.format import euro as _euro
from .components.message_bar import report
from ..services.druck_service import DRUCK_ORDNER, druckfassung
from ..services.erinnerung_service import (
    erinnerungen_als_mail_entwuerfe,
    erinnerungen_drucken,
    faellige_erinnerungen,
)
from ..services.kontoauszug_service import read_bank_csv, uebernehmen, zuordnen
from ..services.rechnungsmail_service import MAIL_ORDNER
from .datenpflege_panel import PreviewDialog
from .file_open import open_in_file_manager
from .geld_dialogs import BankImportDialog, ErinnerungenDialog
from .date_input import DateInput, to_display_date
from .layouts import (
    ContentSurface,
    PageHeader,
    SelectionHint,
    WorkspaceCard,
    bind_table_height,
    configure_form_layout,
    set_button_role,
)

REPORT_PANEL_ACTIONS = {
    "seedDemoDataButton": "Beispieldaten anlegen",
    "openInvoiceButton": "Öffnen",
    "refreshDeliveriesButton": "Lieferliste laden",
    "refreshContactsButton": "Kontaktliste laden",
    "exportOpenItemsButton": "Als CSV-Datei",
    "exportDeliveriesButton": "Lieferliste exportieren",
    "exportContactsButton": "Kontaktliste exportieren",
}
REPORT_BUTTON_ROLES = {
    "seedDemoDataButton": "quiet",
    "openInvoiceButton": "secondary",
    "refreshDeliveriesButton": "quiet",
    "refreshContactsButton": "quiet",
    "exportOpenItemsButton": "quiet",
    "exportDeliveriesButton": "secondary",
    "exportContactsButton": "secondary",
}

OPEN_ITEMS_COLUMNS = ("Kunde", "Rechnungsnr.", "Datum", "Fälligkeit", "Zahlart", "Betrag", "Offen", "Status")
INVOICE_STATUS_LABELS = {
    "offen": "Offen",
    "faellig": "Heute fällig",
    "ueberfaellig": "Überfällig",
    "teilbezahlt": "Teilbezahlt",
    "bezahlt": "Bezahlt",
    "storniert": "Storniert",
}
REPORT_PANEL_HELP_TEXT = (
    "Alle Rechnungen mit Fälligkeit, Zahlart, Betrag und Restbetrag. Über die Auswahl auf "
    "\"Überfällig\", \"Heute fällig\", \"Teilbezahlt\" oder \"Bezahlt\" eingrenzen; ein Klick auf "
    "einen Spaltenkopf sortiert.\n\n"
    "Doppelklick (oder Enter) öffnet die Rechnung: Dort werden Zahlungen erfasst, das PDF "
    "geöffnet und Rechnungen storniert (Gutschrift). Rechnungen werden nicht geändert oder "
    "gelöscht.\n\n"
    "Darunter zwei Nebenlisten: Tageslieferungen und Kontaktliste, beide als CSV exportierbar."
)
DELIVERY_COLUMNS = ("Datum", "Zeitfenster", "Belegnr.", "Kunde", "Adresse", "Hinweise")
CONTACT_COLUMNS = ("Kontakttermin", "Kunde", "E-Mail", "Hinweise")
DATE_FIELD_WIDGETS = ("target_date",)


class ReportPanel(QWidget):
    invoice_open_requested = Signal(int)
    order_open_requested = Signal(int)

    def __init__(self, session_factory=None, datev_upload_dir: Path | None = None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.datev_upload_dir = datev_upload_dir
        self.open_item_ids_by_row: dict[int, int] = {}
        self.open_items_by_row: dict[int, object] = {}

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        self.help_button = QPushButton("?")
        self.help_button.setObjectName("helpButton")
        set_button_role(self.help_button, "quiet")
        self.help_button.clicked.connect(self.show_help)
        # Geld-Automationen (Vorschlag 2026-10-17): Kontoauszug zuordnen, Erinnerungen drucken.
        self.bank_import_button = QPushButton("Kontoauszug einlesen …")
        set_button_role(self.bank_import_button, "secondary")
        self.bank_import_button.clicked.connect(lambda _checked=False: self.import_bank_statement())
        self.reminders_button = QPushButton("Zahlungserinnerungen …")
        set_button_role(self.reminders_button, "secondary")
        self.reminders_button.clicked.connect(lambda _checked=False: self.print_reminders())
        header_actions = QWidget()
        header_actions_layout = QHBoxLayout(header_actions)
        header_actions_layout.setContentsMargins(0, 0, 0, 0)
        header_actions_layout.setSpacing(8)
        header_actions_layout.addWidget(self.bank_import_button)
        header_actions_layout.addWidget(self.reminders_button)
        header_actions_layout.addWidget(self.help_button)
        layout.addWidget(PageHeader("Rechnungen", "", header_actions))

        self.target_date = DateInput(date.today().isoformat())
        self.invoice_status_filter = QComboBox()
        for label, key in (
            ("Alle offenen", "alle"),
            ("Überfällig", "ueberfaellig"),
            ("Heute fällig", "faellig"),
            ("Teilbezahlt", "teilbezahlt"),
            ("Bezahlt", "bezahlt"),
            ("Alle Rechnungen", "gesamt"),
        ):
            self.invoice_status_filter.addItem(label, key)
        self.search_field = QLineEdit()
        self.search_field.setObjectName("tableSearchField")
        self.search_field.setPlaceholderText("Kunde oder Rechnungsnummer suchen")
        self.search_field.setClearButtonEnabled(True)
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)
        filter_row.addWidget(self.invoice_status_filter)
        filter_row.addWidget(self.search_field, 1)
        layout.addLayout(filter_row)

        self.open_items_table = DataTable(0, len(OPEN_ITEMS_COLUMNS))
        self.open_items_table.setHorizontalHeaderLabels(OPEN_ITEMS_COLUMNS)
        configure_columns(self.open_items_table, 0)
        self.open_items_table.set_status_column(7)
        self.open_items_table.bind_row_map(self.open_item_ids_by_row, self.open_items_by_row)
        self.open_items_table.empty_text = "Keine Rechnungen in dieser Ansicht."
        bind_table_height(self.open_items_table, min_rows=6, max_rows=18)
        layout.addWidget(self.open_items_table)
        list_footer = QHBoxLayout()
        self.list_footer = QLabel("")
        self.open_items_table.attach_footer(self.list_footer, ("Rechnung", "Rechnungen"), sum_column=6, sum_title="Offen")
        self.open_invoice_button = self._button("openInvoiceButton")
        self.open_invoice_button.setEnabled(False)
        self.export_open_items_button = self._button("exportOpenItemsButton")
        # Neben "Liste als Excel" war "Exportieren" unklar (Bedienbarkeits-Test 2026-10-17, B8).
        self.export_open_items_button.setToolTip(
            "Offene Rechnungen als CSV-Datei speichern (z. B. für den Steuerberater). Zum Ansehen „Liste als Excel“ nehmen."
        )
        list_footer.addWidget(self.list_footer)
        list_footer.addStretch()
        self.export_list_button = export_list_button(self, self.open_items_table, "Rechnungen")
        self.selection_hint = SelectionHint(
            "Rechnung anklicken, dann „Öffnen“ – oder Doppelklick.", self.open_items_table, (self.open_invoice_button,)
        )
        list_footer.addWidget(self.selection_hint)
        list_footer.addWidget(self.export_list_button)
        list_footer.addWidget(self.export_open_items_button)
        list_footer.addWidget(self.open_invoice_button)
        layout.addLayout(list_footer)

        self.secondary_lists_tabs = QTabWidget()
        self.secondary_lists_tabs.setUsesScrollButtons(False)
        self.deliveries_table = DataTable(0, len(DELIVERY_COLUMNS))
        self.deliveries_table.setHorizontalHeaderLabels(DELIVERY_COLUMNS)
        configure_columns(self.deliveries_table, 3)
        self.deliveries_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        deliveries_box, deliveries_layout = self._plain_box()
        deliveries_layout.addWidget(self.deliveries_table)
        self.contacts_table = DataTable(0, len(CONTACT_COLUMNS))
        self.contacts_table.setHorizontalHeaderLabels(CONTACT_COLUMNS)
        configure_columns(self.contacts_table, 1)
        contacts_box, contacts_layout = self._plain_box()
        contacts_layout.addWidget(self.contacts_table)
        self.seed_button = self._button("seedDemoDataButton")
        self.seed_button.setVisible(False)
        self.refresh_deliveries_button = self._button("refreshDeliveriesButton")
        self.refresh_contacts_button = self._button("refreshContactsButton")
        self.export_deliveries_button = self._button("exportDeliveriesButton")
        self.export_contacts_button = self._button("exportContactsButton")
        for box_layout, buttons in (
            (deliveries_layout, (self.refresh_deliveries_button, self.export_deliveries_button)),
            (contacts_layout, (self.refresh_contacts_button, self.export_contacts_button)),
        ):
            row = QHBoxLayout()
            for button in buttons:
                row.addWidget(button)
            row.addStretch()
            box_layout.addLayout(row)
        self.secondary_lists_tabs.addTab(deliveries_box, "Tageslieferungen")
        self.secondary_lists_tabs.addTab(contacts_box, "Kontaktliste")

        # Die Listen zum Stichtag stehen nicht mehr auf der Rechnungsseite: Dort wirkte
        # der Knopf fehl am Platz (Pruefung 2026-11-14). Das Hauptfenster haengt den
        # Abschnitt unter Verwaltung -> Auswertungen ein; die Logik bleibt hier.
        self.day_lists_section = WorkspaceCard(
            "Listen zum Stichtag",
            "Lieferungen und fällige Kontakte eines Tages – zum Nachsehen oder als CSV-Datei.",
        )
        date_form = QFormLayout()
        configure_form_layout(date_form)
        self.target_date.setMaximumWidth(320)
        date_form.addRow("Stichtag", self.target_date)
        self.day_lists_section.layout.addLayout(date_form)
        self.day_lists_section.layout.addWidget(self.secondary_lists_tabs)

        self.status_label = QLabel("")
        self.status_label.setObjectName("muted")
        layout.addWidget(self.status_label)
        layout.addStretch()

        self.seed_button.clicked.connect(self.seed_demo_data)
        self.open_invoice_button.clicked.connect(self.open_selected_invoice)
        self.open_items_table.itemDoubleClicked.connect(lambda _item: self.open_selected_invoice())
        self.open_items_table.itemSelectionChanged.connect(
            lambda: self.open_invoice_button.setEnabled(self.selected_document_id() is not None)
        )
        self.refresh_deliveries_button.clicked.connect(self.refresh_deliveries)
        # Neuer Stichtag: beide Listen sofort neu laden, ohne Extra-Klick.
        self.target_date.dateChanged.connect(lambda _date: (self.refresh_deliveries(), self.refresh_contacts()))
        self.refresh_contacts_button.clicked.connect(self.refresh_contacts)
        self.export_open_items_button.clicked.connect(self.export_open_items)
        self.export_deliveries_button.clicked.connect(self.export_deliveries)
        self.export_contacts_button.clicked.connect(self.export_contacts)
        self.invoice_status_filter.currentIndexChanged.connect(self.refresh_open_items)
        self.search_field.textChanged.connect(lambda _text: self.apply_search())
        connect_search_enter(self.search_field, self.open_items_table, self.open_selected_invoice)
        self.refresh_all_lists()

    @staticmethod
    def _plain_box() -> tuple[QWidget, QVBoxLayout]:
        box = QWidget()
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(0, 10, 0, 0)
        return box, box_layout

    def _button(self, object_name: str) -> QPushButton:
        button = QPushButton(REPORT_PANEL_ACTIONS[object_name])
        button.setObjectName(object_name)
        return set_button_role(button, REPORT_BUTTON_ROLES[object_name])

    # --- Rechnungsliste ------------------------------------------------------------------

    def show_open_items(self, open_items: list) -> None:
        self.open_item_ids_by_row.clear()
        self.open_items_by_row.clear()
        self.open_items_table.setRowCount(len(open_items))
        for row, item in enumerate(open_items):
            self.open_item_ids_by_row[row] = item.id
            self.open_items_by_row[row] = item
            remaining = getattr(item, "remaining_cents", item.amount_cents)
            values = (
                item.customer_name,
                item.document_number,
                to_display_date(item.document_date),
                to_display_date(item.due_date),
                item.payment_method,
                _euro(item.amount_cents),
                _euro(remaining),
                INVOICE_STATUS_LABELS.get(getattr(item, "status_bucket", item.status), item.status),
            )
            for column, value in enumerate(values):
                self.open_items_table.setItem(row, column, QTableWidgetItem(value))
        self.apply_search()

    def apply_search(self) -> None:
        query = self.search_field.text()
        for row in range(self.open_items_table.rowCount()):
            texts = [self.open_items_table.item(row, column).text() for column in (0, 1)]
            self.open_items_table.setRowHidden(row, not passt(query, *texts))

    def selected_document_id(self) -> int | None:
        row = self.open_items_table.currentRow()
        if row < 0 or self.open_items_table.isRowHidden(row):
            return None
        return getattr(self.open_items_by_row.get(row), "document_id", None)

    def visible_document_ids(self) -> list[int]:
        ids = []
        for row in range(self.open_items_table.rowCount()):
            if self.open_items_table.isRowHidden(row):
                continue
            document_id = getattr(self.open_items_by_row.get(row), "document_id", None)
            if document_id is not None:
                ids.append(document_id)
        return ids

    def open_selected_invoice(self) -> None:
        document_id = self.selected_document_id()
        if document_id is not None:
            self.invoice_open_requested.emit(document_id)

    def refresh_open_items(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            self.show_open_items(list_invoice_worklist(session, self._invoice_status_filter(), date.today().isoformat()))
        finally:
            session.close()

    # --- Nebenlisten -------------------------------------------------------------------

    def show_deliveries(self, deliveries: list) -> None:
        self.deliveries_table.setRowCount(len(deliveries))
        for row, document in enumerate(deliveries):
            values = (
                to_display_date(document.delivery_date),
                document.delivery_slot or "",
                document.document_number,
                document.customer.name,
                document.customer.address or "",
                document.customer.delivery_notes or "",
            )
            self._set_row(self.deliveries_table, row, values)

    def show_contacts(self, contacts: list) -> None:
        self.contacts_table.setRowCount(len(contacts))
        for row, customer in enumerate(contacts):
            values = (
                to_display_date(customer.next_contact_date),
                customer.name,
                customer.contact_email or "",
                customer.delivery_notes or "",
            )
            self._set_row(self.contacts_table, row, values)

    def refresh_deliveries(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            self.show_deliveries(list_daily_deliveries(session, self._target_date()))
        finally:
            session.close()

    def refresh_contacts(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            self.show_contacts(list_due_contacts(session, self._target_date()))
        finally:
            session.close()

    def seed_demo_data(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            result = seed_demo_workflow(session, self._outputs_dir(), self._target_date())
            self.status_label.setText(
                "Beispieldaten angelegt: "
                f"{result.created_customers} Kunden, {result.created_products} Produkte, "
                f"{result.created_orders} Bestellungen, {result.created_documents} Belege."
            )
        finally:
            session.close()
        self.refresh_all_lists()

    def export_open_items(self) -> None:
        if self.session_factory is None:
            return
        output_path = self._list_path("offene_posten.csv")
        session = self.session_factory()
        try:
            export_open_items_csv(session, output_path)
            report(self, f"Rechnungen exportiert: {output_path}")
        finally:
            session.close()

    def export_deliveries(self) -> None:
        if self.session_factory is None:
            return
        output_path = self._list_path(f"lieferliste_{self._target_date()}.csv")
        session = self.session_factory()
        try:
            export_daily_deliveries_csv(session, self._target_date(), output_path)
            report(self, f"Lieferliste exportiert: {output_path}")
        finally:
            session.close()

    def export_contacts(self) -> None:
        if self.session_factory is None:
            return
        output_path = self._list_path(f"kontaktliste_{self._target_date()}.csv")
        session = self.session_factory()
        try:
            export_due_contacts_csv(session, self._target_date(), output_path)
            report(self, f"Kontaktliste exportiert: {output_path}")
        finally:
            session.close()

    def _set_row(self, table: QTableWidget, row: int, values: tuple[str, ...]) -> None:
        for column, value in enumerate(values):
            table.setItem(row, column, QTableWidgetItem(value))

    # -- Kontoauszug ------------------------------------------------------------------
    def import_bank_statement(self) -> None:
        if self.session_factory is None:
            return
        path = self.ask_bank_file()
        if path is None:
            return
        session = self.session_factory()
        try:
            try:
                matches = zuordnen(session, read_bank_csv(path))
            except (ValueError, OSError) as error:
                report(self, f"Kontoauszug nicht lesbar: {error}", "error")
                return
            if not matches:
                report(self, "In der Datei sind keine Zahlungseingänge.", "info")
                return
            chosen = self.choose_matches(matches)
            if chosen is None:
                return
            count = uebernehmen(session, chosen)
        finally:
            session.close()
        report(self, f"{count} Zahlungen aus dem Kontoauszug eingetragen.")
        self.refresh_open_items()

    def ask_bank_file(self) -> Path | None:
        path, _filter = QFileDialog.getOpenFileName(
            self, "Kontoauszug (CSV aus dem Online-Banking)", str(Path.home()), "Kontoauszug (*.csv *.txt)"
        )
        return Path(path) if path else None

    def choose_matches(self, matches):
        dialog = BankImportDialog(self, matches)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.selected_matches()

    # -- Zahlungserinnerungen -----------------------------------------------------------
    def print_reminders(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            due = faellige_erinnerungen(session)
            if not due:
                report(self, "Keine Zahlungserinnerung fällig.", "info")
                return
            self._reminders_due = due
            self._reminders_action = "print"
            self._reminders_selected = list(due)
            rows = [
                (entry.document_number, entry.customer_name, f"{entry.level}. Erinnerung", f"{entry.days_overdue} Tage",
                 _euro(entry.remaining_cents))
                for entry in due
            ]
            if not self.confirm_reminders(rows):
                return
            selected = self._reminders_selected or due
            action = self._reminders_action
            if action == "email":
                result = erinnerungen_als_mail_entwuerfe(
                    session,
                    selected,
                    ziel_ordner=MAIL_ORDNER,
                    datev_upload_dir=getattr(self, "datev_upload_dir", None),
                )
                target_to_open = MAIL_ORDNER if result.erstellt else None
            else:
                archived = erinnerungen_drucken(session, selected, self._outputs_dir() / "Erinnerungen")
                # Abgelegt mit Briefbogen; geoeffnet wird die Fassung fuer das Druckerpapier.
                path = druckfassung(session, archived, DRUCK_ORDNER / f"{archived.stem}_Druck.pdf")
                target_to_open = path
        finally:
            session.close()
        if self._reminders_action == "email":
            created = len(result.erstellt)
            skipped = len(result.ohne_mail)
            msg = f"{created} Erinnerungs-Mail-Entwürfe vorbereitet"
            if skipped:
                msg += f" ({skipped} ohne E-Mail-Adresse übersprungen)"
            if target_to_open is not None:
                open_in_file_manager(target_to_open)
            report(self, msg + ".")
            return
        if not open_in_file_manager(target_to_open):
            report(self, f"Erinnerungen gespeichert: {target_to_open.name}", "info")
        else:
            report(self, f"{len(selected)} Zahlungserinnerungen erstellt – im PDF drucken.")

    def confirm_reminders(self, rows) -> bool:
        due = getattr(self, "_reminders_due", None)
        if due:
            dialog = ErinnerungenDialog(self, due)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return False
            self._reminders_action = dialog.action
            self._reminders_selected = dialog.selected_reminders()
            return bool(self._reminders_selected)
        intro = "Für diese überfälligen Rechnungen wird je ein Brief erstellt (ein PDF zum Drucken) und im Verlauf vermerkt."
        return PreviewDialog(self, "Zahlungserinnerungen", intro, ("Rechnung", "Kunde", "Stufe", "überfällig", "offen"),
                             rows).exec() == QDialog.DialogCode.Accepted

    def _outputs_dir(self) -> Path:
        return Path.cwd() / "outputs"

    def _list_path(self, filename: str) -> Path:
        return self._outputs_dir() / "listen" / filename

    def show_help(self) -> None:
        QMessageBox.information(self, "Hilfe: Rechnungen", REPORT_PANEL_HELP_TEXT)

    def refresh_all_lists(self) -> None:
        self.refresh_deliveries()
        self.refresh_contacts()
        self.refresh_open_items()

    def _target_date(self) -> str:
        return self.target_date.iso_date() or date.today().isoformat()

    def _invoice_status_filter(self) -> str:
        return self.invoice_status_filter.currentData() or "alle"
