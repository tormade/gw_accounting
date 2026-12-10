from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QGridLayout,
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .components.format import LEER, euro
from ..kern.regeln import begriffe
from ..kern.regeln import status as status_regeln
from ..services.customer_assortment_service import CustomerAssortmentRow, list_customer_assortment_with_order_fallback
from ..services.automation_service import (
    CustomerFolderExcelPreview,
    CustomerQuickstart,
    get_customer_quickstart,
    list_customer_folder_excel_previews,
)
from ..services.customer_folder_service import CustomerFolderFile, get_customer_folder_snapshot
from ..services.customer_service import list_active_customers
from ..services.report_service import CustomerInvoiceWarning, get_customer_invoice_warning
from .background_task import BackgroundTask
from .customer_search_items import customer_search_items
from .date_input import to_display_date
from .file_open import open_in_file_manager
from .components.banner import ObjectBanner
from .components.busy import BusyIndicator
from .components.data_table import DataTable
from .components.object_card import CardSection
from ..kern.regeln.wiedervorlage import ERGEBNISSE
from ..services.contact_service import effective_rhythm_weeks, list_contacts, record_contact, suggest_next_contact
from .contact_dialog import ask_contact_result
from .components.message_bar import report
from .layouts import bind_table_height, ContentSurface, PageHeader, set_button_role
from .searchable_select import SearchableSelect


FOLDER_FILE_COLUMNS = ("Datei", "Art", "Aktion")
ORDER_COLUMNS = ("Bestellung", "Lieferdatum", "Status")
# "Preis aktuell" wie in der Bestellerfassung - "Neuer Preis" klang nach einer Preisaenderung.
ASSORTMENT_COLUMNS = ("Artikel", "Letzte Menge", "Preis aktuell", "Pfand", "Hinweis")
# Steht fuer alle Zeilen schon in der Zeile ueber der Tabelle.
HINT_SHOWN_ABOVE = "aus letzter Bestellung"
CONTACT_COLUMNS = ("Datum", "Ergebnis", "Notiz", "Nächster Kontakt")
CUSTOMER_FOLDER_HELP_TEXT = (
    "Oben suchen oder aus der Liste wählen - auch nach Adresse, Telefon oder Ansprechpartner.\n\n"
    "Übersicht: letzte Mengen als Vorlage für die nächste Bestellung, plus Kundenlage, "
    "Ablage und offene Rechnungen rechts.\n\n"
    "Frühere Bestellungen: bisherige Bestellungen dieses Kunden öffnen oder daraus Lieferschein/"
    "Rechnung erstellen.\n\n"
    "Dateien: Excel-/PDF-Dateien im Kundenordner ansehen.\n\n"
    "Fehlt der Kundenordner, lässt sich trotzdem eine leere Bestellung starten - nur die "
    "letzten Mengen als Vorlage fehlen dann."
)


@dataclass(frozen=True, slots=True)
class CustomerFolderCustomerData:
    id: int
    name: str
    address: str | None
    phone: str | None
    contact_name: str | None
    contact_email: str | None
    payment_method: str | None
    delivery_notes: str | None
    next_contact_date: str | None = None
    rhythm_weeks: int | None = None
    abo_active: bool = False
    self_reporting: bool = False
    pause_until: str | None = None


@dataclass(frozen=True, slots=True)
class CustomerContactData:
    contact_date: str
    result: str
    note: str | None
    next_contact_date: str | None


@dataclass(frozen=True, slots=True)
class CustomerFolderOrderData:
    id: int
    order_number: str
    delivery_date: str
    status: str


@dataclass(frozen=True, slots=True)
class CustomerFolderSnapshotData:
    customer: CustomerFolderCustomerData
    folder_path: Path
    folder_exists: bool
    files: tuple[CustomerFolderFile, ...]
    documents_count: int
    orders: tuple[CustomerFolderOrderData, ...]


@dataclass(frozen=True, slots=True)
class CustomerFolderLoadData:
    snapshot: CustomerFolderSnapshotData
    assortment_rows: tuple[CustomerAssortmentRow, ...]
    quickstart: CustomerQuickstart
    excel_previews: tuple[CustomerFolderExcelPreview, ...]
    invoice_warning: CustomerInvoiceWarning
    contacts: tuple[CustomerContactData, ...] = ()


def _load_customer_context_in_background(session_factory, customer_id: int) -> CustomerFolderLoadData:
    session = session_factory()
    try:
        snapshot = get_customer_folder_snapshot(session, customer_id)
        customer = snapshot.customer
        display_snapshot = CustomerFolderSnapshotData(
            customer=CustomerFolderCustomerData(
                id=customer.id,
                name=customer.name,
                address=customer.address,
                phone=customer.phone,
                contact_name=customer.contact_name,
                contact_email=customer.contact_email,
                payment_method=customer.payment_method,
                delivery_notes=customer.delivery_notes,
                next_contact_date=customer.next_contact_date,
                rhythm_weeks=effective_rhythm_weeks(session, customer),
                abo_active=bool(customer.abo_active),
                self_reporting=bool(customer.self_reporting),
                pause_until=customer.pause_until,
            ),
            folder_path=snapshot.folder_path,
            folder_exists=snapshot.folder_exists,
            files=tuple(snapshot.files),
            documents_count=len(snapshot.documents),
            orders=tuple(
                CustomerFolderOrderData(
                    id=order.id,
                    order_number=order.order_number,
                    delivery_date=order.delivery_date,
                    status=order.status,
                )
                for order in snapshot.orders
            ),
        )
        return CustomerFolderLoadData(
            snapshot=display_snapshot,
            assortment_rows=tuple(list_customer_assortment_with_order_fallback(session, customer_id)),
            quickstart=get_customer_quickstart(session, customer_id),
            excel_previews=tuple(list_customer_folder_excel_previews(session, customer_id)),
            invoice_warning=get_customer_invoice_warning(
                session,
                customer.id,
                target_date=date.today().isoformat(),
            ),
            contacts=tuple(
                CustomerContactData(
                    entry.contact_date, ERGEBNISSE.get(entry.result, entry.result), entry.note, entry.next_contact_date
                )
                for entry in list_contacts(session, customer.id)
            ),
        )
    finally:
        session.close()


class CustomerFolderPanel(QWidget):
    new_order_requested = Signal(int)
    order_open_requested = Signal(int)
    delivery_note_requested = Signal(int)
    invoice_requested = Signal(int)
    edit_customer_requested = Signal(int)
    new_customer_requested = Signal()

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.customers_by_id = {}
        self.files_by_row: dict[int, CustomerFolderFile] = {}
        self.order_ids_by_row: dict[int, int] = {}
        self.current_customer_id: int | None = None
        self.current_folder_path: Path | None = None
        self.current_folder_exists = False
        self.has_seed_quantities = False
        self._customer_load_task = BackgroundTask(self)
        self._is_customer_loading = False
        self._loading_customer_id: int | None = None
        self._pending_customer_id: int | None = None

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout
        self.help_button = QPushButton("?")
        self.help_button.setObjectName("helpButton")
        set_button_role(self.help_button, "quiet")
        self.help_button.clicked.connect(self.show_help)
        # Neue Kunden direkt hier anlegen, nicht erst ueber die Verwaltung suchen
        # (Bedienbarkeits-Test 2026-10-17, B5).
        self.new_customer_button = QPushButton("Neuer Kunde")
        set_button_role(self.new_customer_button, "secondary")
        self.new_customer_button.clicked.connect(lambda _checked=False: self.new_customer_requested.emit())
        header_actions = QWidget()
        header_actions_layout = QHBoxLayout(header_actions)
        header_actions_layout.setContentsMargins(0, 0, 0, 0)
        header_actions_layout.setSpacing(8)
        header_actions_layout.addWidget(self.new_customer_button)
        header_actions_layout.addWidget(self.help_button)
        layout.addWidget(
            PageHeader("Kunden", "", header_actions)
        )

        self.customer_select = SearchableSelect("Kunde suchen, z. B. Cafe oder Metzgerei",
            show_subtitle=True, group_alphabetically=True, list_height=340)
        self.open_folder_button = QPushButton("Kundenordner")
        self.open_file_button = QPushButton("Datei öffnen")
        self.call_done_button = QPushButton("Anruf erledigt")
        set_button_role(self.call_done_button, "secondary")
        self.edit_customer_button = QPushButton("Kundendaten bearbeiten")
        set_button_role(self.edit_customer_button, "quiet")
        self.new_order_button = QPushButton("Neue Bestellung")
        self.new_order_button.setObjectName("primaryAction")
        self.seed_file_hint = QLabel("Letzte Mengen erscheinen nach der Kundenauswahl.")
        self.seed_file_hint.setObjectName("sectionSubtitle")
        self.delivery_note_button = QPushButton("Lieferschein erstellen")
        self.invoice_button = QPushButton("Rechnung erstellen")
        self.open_order_button = QPushButton("Öffnen")
        self.open_order_button.setToolTip("Ausgewählte frühere Bestellung öffnen")
        set_button_role(self.new_order_button, "primary")
        set_button_role(self.open_order_button, "secondary")
        set_button_role(self.delivery_note_button, "secondary")
        set_button_role(self.invoice_button, "secondary")
        set_button_role(self.open_folder_button, "quiet")
        set_button_role(self.open_file_button, "quiet")
        self.status_label = QLabel("Noch kein Kunde ausgewählt.")
        self.status_label.setObjectName("muted")

        # Feldraster wie auf den anderen Karten: Beschriftung links, nur der Wert rechts.
        self.customer_address_label = QLabel(LEER)
        self.customer_contact_label = QLabel(LEER)
        self.customer_payment_label = QLabel(LEER)
        self.customer_delivery_notes_label = QLabel(LEER)
        self.customer_folder_label = QLabel(LEER)
        self.customer_documents_label = QLabel(LEER)
        self.customer_invoice_warning_label = QLabel(LEER)
        self.customer_follow_up_label = QLabel(LEER)
        self.customer_next_step_label = QLabel("Nächster Schritt: Kunde suchen.")
        self.customer_next_step_label.setObjectName("nextStepValue")
        self.customer_next_step_label.setMinimumHeight(72)
        for label in (
            self.customer_address_label,
            self.customer_contact_label,
            self.customer_payment_label,
            self.customer_delivery_notes_label,
            self.customer_folder_label,
            self.customer_documents_label,
            self.customer_invoice_warning_label,
            self.customer_follow_up_label,
        ):
            label.setObjectName("fieldValue")
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.customer_next_step_label.setWordWrap(True)

        # Suche oben (die "Liste"), darunter die Kundenkarte nach Dolibarr-Muster:
        # Kopfbanner, Felder, Aktionsleiste, Reiter.
        search_row = QHBoxLayout()
        search_row.setSpacing(10)
        search_row.addWidget(self.customer_select, 1)
        self.busy_indicator = BusyIndicator(20)
        search_row.addWidget(self.busy_indicator, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(search_row)
        self.banner = ObjectBanner("kunde", "")
        self.banner.show_navigation(False)
        self.banner.set_heading("Kunde auswählen", "Name eingeben und in der Trefferliste anklicken.")
        self.banner.status_pill.setVisible(False)
        # Bisheriger Name bleibt fuer bestehende Aufrufe (set_heading, title_label).
        self.inspector = self.banner
        layout.addWidget(self.banner)

        self.orders_table = self._table(ORDER_COLUMNS, 180)
        self.assortment_table = self._table(ASSORTMENT_COLUMNS, 260)
        self.files_table = self._table(FOLDER_FILE_COLUMNS, 180)
        self.orders_table.set_status_column(2)
        self.orders_table.bind_row_map(self.order_ids_by_row)
        self.files_table.bind_row_map(self.files_by_row)

        fields_section = CardSection()
        fields_grid = QGridLayout()
        fields_grid.setHorizontalSpacing(18)
        fields_grid.setVerticalSpacing(7)
        self.customer_field_titles = []
        for index, (title, label) in enumerate(
            (
                ("Adresse", self.customer_address_label),
                ("Kontakt", self.customer_contact_label),
                ("Zahlart", self.customer_payment_label),
                ("Lieferhinweise", self.customer_delivery_notes_label),
                ("Kundenordner", self.customer_folder_label),
                ("Belege", self.customer_documents_label),
                ("Offene Rechnungen", self.customer_invoice_warning_label),
                ("Wiedervorlage", self.customer_follow_up_label),
            )
        ):
            title_label = QLabel(title)
            title_label.setObjectName("fieldLabel")
            self.customer_field_titles.append(title_label)
            row, column = index % 4, (index // 4) * 2
            fields_grid.addWidget(title_label, row, column, Qt.AlignmentFlag.AlignTop)
            fields_grid.addWidget(label, row, column + 1, Qt.AlignmentFlag.AlignTop)
        fields_grid.setColumnStretch(1, 1)
        fields_grid.setColumnStretch(3, 1)
        fields_grid.setColumnMinimumWidth(2, 120)
        fields_section.layout.addLayout(fields_grid)
        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        action_row.addStretch()
        for button in (
            self.open_order_button,
            self.delivery_note_button,
            self.invoice_button,
            self.open_file_button,
            self.open_folder_button,
            self.call_done_button,
            self.edit_customer_button,
            self.new_order_button,
        ):
            action_row.addWidget(button)
        fields_section.layout.addLayout(action_row)
        layout.addWidget(fields_section)
        self.fields_section = fields_section

        self.customer_context_tabs = QTabWidget()
        self.customer_context_tabs.setUsesScrollButtons(False)
        overview_tab = QWidget()
        overview_layout = QVBoxLayout(overview_tab)
        overview_layout.setContentsMargins(0, 8, 0, 0)
        overview_layout.addWidget(self.assortment_table)
        overview_layout.addWidget(self.seed_file_hint)
        overview_layout.addStretch()
        self.customer_context_tabs.addTab(overview_tab, "Letzte Mengen")
        orders_tab = QWidget()
        orders_layout = QVBoxLayout(orders_tab)
        orders_layout.setContentsMargins(0, 8, 0, 0)
        orders_layout.addWidget(self.orders_table)
        orders_layout.addStretch()
        self.customer_context_tabs.addTab(orders_tab, "Bestellungen")
        files_tab = QWidget()
        files_layout = QVBoxLayout(files_tab)
        files_layout.setContentsMargins(0, 8, 0, 0)
        files_layout.addWidget(self.files_table)
        files_layout.addStretch()
        self.customer_context_tabs.addTab(files_tab, "Dateien")
        contacts_tab = QWidget()
        contacts_layout = QVBoxLayout(contacts_tab)
        contacts_layout.setContentsMargins(0, 8, 0, 0)
        self.contacts_table = self._table(CONTACT_COLUMNS, 180)
        self.contacts_table.empty_text = "Noch keine Anrufe protokolliert."
        contacts_layout.addWidget(self.contacts_table)
        contacts_layout.addStretch()
        self.customer_context_tabs.addTab(contacts_tab, "Kontakte")
        tabs_section = CardSection()
        tabs_section.layout.addWidget(self.customer_context_tabs)
        layout.addWidget(tabs_section, 1)
        self.tabs_section = tabs_section

        layout.addWidget(self.status_label)
        # Nimmt den freien Platz, solange die Kundendetails ausgeblendet sind.
        layout.addStretch()
        self._set_details_visible(False)

        self.customer_select.selection_changed.connect(self.load_selected_customer)
        self.files_table.itemSelectionChanged.connect(self.update_action_state)
        self.orders_table.itemSelectionChanged.connect(self.update_action_state)
        self.open_folder_button.clicked.connect(self.open_customer_folder)
        self.open_file_button.clicked.connect(self.open_selected_file)
        self.edit_customer_button.clicked.connect(
            lambda _checked=False: self.current_customer_id is not None
            and self.edit_customer_requested.emit(self.current_customer_id)
        )
        self.new_order_button.clicked.connect(self.request_new_order_for_customer)
        self.call_done_button.clicked.connect(self.call_done)
        self.open_order_button.clicked.connect(self.request_open_selected_order)
        self.orders_table.itemDoubleClicked.connect(lambda _item: self.request_open_selected_order())
        self.delivery_note_button.clicked.connect(self.request_delivery_note_for_selected_order)
        self.invoice_button.clicked.connect(self.request_invoice_for_selected_order)

        self.refresh_customers()
        self.update_action_state()

    def _table(self, columns: tuple[str, ...], minimum_height: int) -> QTableWidget:
        table = DataTable(0, len(columns))
        table.setHorizontalHeaderLabels(columns)
        # Waechst mit dem Inhalt statt eine feste Flaeche zu strecken.
        bind_table_height(table, min_rows=3, max_rows=12)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        return table

    def show_help(self) -> None:
        QMessageBox.information(self, "Hilfe: Kunden", CUSTOMER_FOLDER_HELP_TEXT)

    def refresh_customers(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        session = self.session_factory()
        try:
            customers = list_active_customers(session)
            self.customers_by_id = {customer.id: customer for customer in customers}
            self.customer_select.set_items(customer_search_items(customers))
        finally:
            session.close()
        self.status_label.setText(f"{len(self.customers_by_id)} Kunden geladen.")

    def load_selected_customer(self) -> None:
        customer_id = self.customer_select.current_value()
        if customer_id is None:
            self._pending_customer_id = None
            self.clear_customer_context("Bitte einen Kunden aus der Trefferliste anklicken.")
            return
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        customer_id = int(customer_id)
        if self._customer_load_task.is_running:
            if customer_id != self._loading_customer_id:
                self._pending_customer_id = customer_id
                self.status_label.setText("Auswahl wird nach dem aktuellen Laden übernommen.")
            return
        self._start_customer_loading(customer_id)

    def _start_customer_loading(self, customer_id: int) -> None:
        if self.current_customer_id is not None and self.current_customer_id != customer_id:
            # Beim Wechsel bleiben die Karten stehen, sonst flackert die Seite.
            self.clear_customer_context("Kundenwechsel wird vorbereitet.", keep_details=True)
        self._loading_customer_id = customer_id
        self._set_customer_loading(True)
        if not self._customer_load_task.start(
            partial(_load_customer_context_in_background, self.session_factory, customer_id),
            on_success=self._show_loaded_customer_context,
            on_error=self._show_customer_load_error,
            on_finished=self._customer_load_finished,
        ):
            self._pending_customer_id = customer_id

    def _show_loaded_customer_context(self, result: object) -> None:
        if not isinstance(result, CustomerFolderLoadData):
            self._show_customer_load_error("Kundenordner konnte nicht gelesen werden.")
            return
        if self.customer_select.current_value() != result.snapshot.customer.id:
            return
        self.show_snapshot(
            result.snapshot,
            result.assortment_rows,
            quickstart=result.quickstart,
            excel_previews=result.excel_previews,
            invoice_warning=result.invoice_warning,
        )
        self.show_contacts(result.contacts)

    def show_contacts(self, contacts) -> None:
        self.contacts_table.setRowCount(len(contacts))
        for row, contact in enumerate(contacts):
            values = (
                to_display_date(contact.contact_date),
                contact.result,
                contact.note or "",
                to_display_date(contact.next_contact_date) if contact.next_contact_date else "",
            )
            for column, value in enumerate(values):
                self.contacts_table.setItem(row, column, QTableWidgetItem(value))

    def call_done(self) -> None:
        """Anruf erledigt (wie auf der Uebersicht): Ergebnis, Wiedervorlage, Verlauf."""
        customer_id = self.current_customer_id
        if customer_id is None or self.session_factory is None:
            return

        def suggest(result: str) -> str:
            session = self.session_factory()
            try:
                return suggest_next_contact(session, customer_id, result)
            finally:
                session.close()

        answer = self.ask_contact_result(self.inspector.title_label.text(), suggest)
        if answer is None:
            return
        result, next_contact_date, note = answer
        session = self.session_factory()
        try:
            record_contact(session, customer_id, result, note=note, next_contact_date=next_contact_date)
        finally:
            session.close()
        report(self, "Anruf erledigt.")
        self._start_customer_loading(customer_id)

    def ask_contact_result(self, customer_name: str, suggest):
        return ask_contact_result(self, customer_name, suggest)

    def _show_customer_load_error(self, error: Exception | str) -> None:
        message = str(error).strip() or type(error).__name__
        self.status_label.setText(f"Kundenordner konnte nicht geladen werden: {message}")
        QMessageBox.warning(self, "Kundenordner", message)

    def _customer_load_finished(self) -> None:
        self._set_customer_loading(False)
        self._loading_customer_id = None
        pending_customer_id = self._pending_customer_id
        self._pending_customer_id = None
        if pending_customer_id is not None and self.customer_select.current_value() == pending_customer_id:
            self._start_customer_loading(pending_customer_id)

    def _set_customer_loading(self, is_loading: bool) -> None:
        self._is_customer_loading = is_loading
        if is_loading:
            self.busy_indicator.start()
        else:
            self.busy_indicator.stop()
        self.customer_select.setEnabled(not is_loading)
        if is_loading:
            self.status_label.setText("Kundenordner wird geladen...")
            # Der Kunde ist schon gewaehlt - "Kunde auswaehlen" waere hier irrefuehrend.
            self.inspector.set_heading("Wird geladen …", "Kundendaten und Kundenordner werden gelesen.")
        self.update_action_state()

    def _set_details_visible(self, visible: bool) -> None:
        """Felder und Reiter nur zeigen, wenn ein Kunde gewaehlt ist.

        Vorher standen vor der Auswahl acht Striche und eine leere Tabelle da
        (Pruefung 2026-11-14).
        """
        self.fields_section.setVisible(visible)
        self.tabs_section.setVisible(visible)

    def clear_customer_context(self, message: str, keep_details: bool = False) -> None:
        if not keep_details:
            self._set_details_visible(False)
        self.current_customer_id = None
        self.contacts_table.setRowCount(0)
        self.current_folder_path = None
        self.current_folder_exists = False
        self.has_seed_quantities = False
        self.files_by_row.clear()
        self.order_ids_by_row.clear()
        self.files_table.setRowCount(0)
        self.orders_table.setRowCount(0)
        self.assortment_table.setRowCount(0)
        self.inspector.set_heading("Kunde auswählen", "Name eingeben und in der Trefferliste anklicken.")
        self.banner.status_pill.setVisible(False)
        for label in (
            self.customer_address_label,
            self.customer_contact_label,
            self.customer_payment_label,
            self.customer_delivery_notes_label,
            self.customer_folder_label,
            self.customer_documents_label,
            self.customer_invoice_warning_label,
            self.customer_follow_up_label,
        ):
            label.setText(LEER)
            self._set_label_state(label, "")
        self.customer_next_step_label.setText("Nächster Schritt: Kunde suchen.")
        self.seed_file_hint.setText("Letzte Mengen erscheinen nach der Kundenauswahl.")
        self.status_label.setText(message)
        self.update_action_state()

    def show_snapshot(
        self,
        snapshot,
        assortment_rows=None,
        *,
        quickstart: CustomerQuickstart | None = None,
        excel_previews: tuple[CustomerFolderExcelPreview, ...] = (),
        invoice_warning: CustomerInvoiceWarning | None = None,
    ) -> None:
        self._set_details_visible(True)
        self.current_customer_id = snapshot.customer.id
        self.current_folder_path = snapshot.folder_path
        self.current_folder_exists = snapshot.folder_exists
        assortment_rows = assortment_rows or []
        self.has_seed_quantities = bool(assortment_rows)

        self.files_by_row.clear()
        self.files_table.setRowCount(len(snapshot.files))
        for row, folder_file in enumerate(snapshot.files):
            self.files_by_row[row] = folder_file
            action = "Excel ansehen" if folder_file.can_seed_order else "öffnen"
            self._set_row(self.files_table, row, (folder_file.label, folder_file.kind, action))

        self.order_ids_by_row.clear()
        self.orders_table.setRowCount(len(snapshot.orders))
        for row, order in enumerate(snapshot.orders):
            self.order_ids_by_row[row] = order.id
            self._set_row(
                self.orders_table,
                row,
                (order.order_number, to_display_date(order.delivery_date), status_regeln.anzeige(order.status)),
            )

        self.assortment_table.setRowCount(len(assortment_rows))
        self.customer_context_tabs.setCurrentIndex(0)
        hints = []
        for row, item in enumerate(assortment_rows):
            hint = item.price_warning_text or ("Prüfen" if item.needs_review else "")
            if hint == HINT_SHOWN_ABOVE:
                hint = "Prüfen" if item.needs_review else ""
            hints.append(hint)
            self._set_row(
                self.assortment_table,
                row,
                (
                    item.product_name or item.source_product_name,
                    str(item.last_quantity),
                    self._money(item.current_price_cents),
                    self._money(item.current_deposit_cents),
                    hint,
                ),
            )
        # Ohne Hinweis keine leere Spalte.
        self.assortment_table.setColumnHidden(len(ASSORTMENT_COLUMNS) - 1, not any(hints))

        folder_status = "vorhanden" if snapshot.folder_exists else "fehlt"
        customer = snapshot.customer
        contact_parts = [
            self._text(getattr(customer, "contact_name", "")),
            self._text(getattr(customer, "phone", "")),
            self._text(getattr(customer, "contact_email", "")),
        ]
        contact_text = " · ".join(part for part in contact_parts if part) or LEER
        heading_parts = [
            self._text(getattr(customer, "customer_number", "")),
            self._text(getattr(customer, "address", "")).replace("\n", ", "),
            self._text(getattr(customer, "phone", "")),
        ]
        self.inspector.set_heading(customer.name, " · ".join(part for part in heading_parts if part))
        self.customer_address_label.setText(self._text(getattr(customer, "address", "")) or LEER)
        self.customer_contact_label.setText(contact_text)
        self._show_payment_method(self._text(getattr(customer, "payment_method", "")))
        self.customer_delivery_notes_label.setText(self._text(getattr(customer, "delivery_notes", "")) or LEER)
        self.customer_folder_label.setText(folder_status)
        next_contact = getattr(customer, "next_contact_date", None)
        rhythm = getattr(customer, "rhythm_weeks", None)
        follow_up = [to_display_date(next_contact)] if next_contact else []
        if rhythm:
            follow_up.append(begriffe.rhythmus_text(rhythm))
        if getattr(customer, "abo_active", False):
            follow_up.append("Abo")
        if getattr(customer, "self_reporting", False):
            follow_up.append("meldet sich selbst")
        pause_until = getattr(customer, "pause_until", None)
        if pause_until:
            follow_up.append(f"pausiert bis {to_display_date(pause_until)}")
        self.customer_follow_up_label.setText(" · ".join(follow_up) or LEER)
        document_count = getattr(snapshot, "documents_count", len(getattr(snapshot, "documents", [])))
        self.customer_documents_label.setText(
            f"{_anzahl(document_count, 'Beleg', 'Belege')}, {_anzahl(len(snapshot.orders), 'Bestellung', 'Bestellungen')}"
        )
        if invoice_warning is not None:
            self.customer_invoice_warning_label.setText(self._invoice_warning_text(invoice_warning))
            self._set_label_state(self.customer_invoice_warning_label, "warning" if invoice_warning.overdue_count else "")
        if quickstart is not None and quickstart.suggestions:
            next_step = quickstart.suggestions[0]
        elif assortment_rows:
            next_step = "Neue Bestellung starten; die letzten Mengen sind vorbereitet."
        elif snapshot.folder_exists:
            next_step = "Neue Bestellung starten oder alte Datei zum Nachsehen öffnen."
        else:
            next_step = "Neue Bestellung starten und Artikel hinzufügen."
        if excel_previews:
            preview = excel_previews[0]
            document_bits = [
                preview.document_number or "ohne Nummer",
                to_display_date(preview.document_date) if preview.document_date else "",
                f"{preview.filled_quantity_rows} Mengenzeile(n)",
            ]
            preview_text = " · ".join(bit for bit in document_bits if bit)
            next_step = f"Neue Excel-Datei prüfen: {preview.path.name} ({preview_text}). " + next_step
        self.customer_next_step_label.setText(f"Nächster Schritt: {next_step}")
        self.status_label.setText(
            f"{snapshot.customer.name}: Kundenordner {folder_status}, "
            f"{_anzahl(len(snapshot.files), 'Datei', 'Dateien')}, {_anzahl(len(snapshot.orders), 'Bestellung', 'Bestellungen')}."
        )
        self._seed_from_last_order = bool(assortment_rows) and all(
            getattr(row, "price_warning_text", None) == HINT_SHOWN_ABOVE for row in assortment_rows
        )
        if self._seed_from_last_order:
            self.seed_file_hint.setText("Letzte Mengen aus letzter Bestellung. Mengen können in der neuen Bestellung geändert werden.")
        self.update_action_state()

    def open_customer_folder(self) -> None:
        if self.current_folder_path is None:
            self.status_label.setText("Bitte zuerst einen Kunden auswählen.")
            return
        if not self.current_folder_exists:
            self._show_missing_file("Der Kundenordner wurde nicht gefunden.")
            return
        self._open_url(self.current_folder_path, "Der Kundenordner konnte nicht geöffnet werden.")

    def open_selected_file(self) -> None:
        row = self.files_table.currentRow()
        folder_file = self.files_by_row.get(row)
        if folder_file is None:
            self.status_label.setText("Bitte zuerst eine Datei im Kundenordner auswählen.")
            return
        path = folder_file.path
        if not path.exists():
            self._show_missing_file("Die Datei wurde nicht gefunden.")
            return
        self._open_url(path, "Die Datei konnte nicht geöffnet werden.")

    def request_new_order_for_customer(self) -> None:
        if self.current_customer_id is None:
            self.status_label.setText("Bitte zuerst einen Kunden auswählen.")
            return
        self.new_order_requested.emit(self.current_customer_id)

    def request_new_order(self) -> None:
        self.request_new_order_for_customer()

    def _selected_order_id(self) -> int | None:
        return self.order_ids_by_row.get(self.orders_table.currentRow())

    def request_open_selected_order(self) -> None:
        order_id = self._selected_order_id()
        if order_id is None:
            self.status_label.setText("Bitte zuerst eine frühere Bestellung dieses Kunden auswählen.")
            return
        self.order_open_requested.emit(order_id)

    def request_delivery_note_for_selected_order(self) -> None:
        order_id = self._selected_order_id()
        if order_id is None:
            self.status_label.setText("Bitte zuerst eine Bestellung dieses Kunden auswählen.")
            return
        self.delivery_note_requested.emit(order_id)

    def request_invoice_for_selected_order(self) -> None:
        order_id = self._selected_order_id()
        if order_id is None:
            self.status_label.setText("Bitte zuerst eine Bestellung dieses Kunden auswählen.")
            return
        self.invoice_requested.emit(order_id)

    @staticmethod
    def _set_action_available(button, verfuegbar: bool) -> None:
        button.setEnabled(verfuegbar)
        button.setVisible(verfuegbar)

    def update_action_state(self) -> None:
        has_customer = self.current_customer_id is not None
        has_folder = self.current_folder_path is not None and self.current_folder_exists
        selected_file = self.files_by_row.get(self.files_table.currentRow())
        has_file = selected_file is not None
        has_order = self._selected_order_id() is not None
        can_act = not self._is_customer_loading
        # Nicht moegliche Aktionen werden ausgeblendet statt grau angezeigt.
        # Eine Spalte toter Schaltflaechen sagt nur, was gerade nicht geht.
        self._set_action_available(self.open_folder_button, can_act and has_folder)
        self._set_action_available(self.open_file_button, can_act and has_file)
        self._set_action_available(self.edit_customer_button, can_act and has_customer)
        self._set_action_available(self.call_done_button, can_act and has_customer)
        self._set_action_available(self.new_order_button, can_act and has_customer)
        self._set_action_available(self.open_order_button, can_act and has_order)
        # Ueberall derselbe Name fuer denselben Schritt (Bedienbarkeits-Test 2026-10-17, B4).
        self.new_order_button.setText("Neue Bestellung")
        self._set_action_available(self.delivery_note_button, can_act and has_order)
        self._set_action_available(self.invoice_button, can_act and has_order)
        if self._is_customer_loading:
            self.seed_file_hint.setText("Kundenordner wird geladen...")
            return
        if selected_file is None:
            if not has_customer:
                self.seed_file_hint.setText("Kunde suchen, dann erscheinen letzte Mengen und passende Aktionen.")
            elif self.has_seed_quantities and getattr(self, "_seed_from_last_order", False):
                # Statt "aus letzter Bestellung" in jeder Zeile der Tabelle.
                self.seed_file_hint.setText(
                    "Letzte Mengen aus letzter Bestellung. Mengen können in der neuen Bestellung geändert werden."
                )
            elif self.has_seed_quantities:
                self.seed_file_hint.setText("Letzte Mengen sind vorbereitet. Neue Bestellung starten und Mengen anpassen.")
            else:
                self.seed_file_hint.setText("Noch keine früheren Mengen. „Neue Bestellung“ starten und Artikel hinzufügen.")
        elif selected_file.can_seed_order:
            self.seed_file_hint.setText(f"Excel-Datei zum Nachsehen: {selected_file.label}")
        else:
            self.seed_file_hint.setText("PDF ist nur zum Nachsehen. Neue Mengen stehen rechts.")

    def _set_row(self, table: QTableWidget, row: int, values: tuple[str, ...]) -> None:
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setToolTip(value)
            table.setItem(row, column, item)

    def _money(self, cents: int | None) -> str:
        return euro(cents or 0)

    def _invoice_warning_text(self, warning: CustomerInvoiceWarning) -> str:
        if warning.open_count == 0:
            return "keine"
        parts = [f"{warning.open_count} offen"]
        if warning.overdue_count:
            parts.append(f"{warning.overdue_count} überfällig")
        if warning.due_count:
            parts.append(f"{warning.due_count} heute fällig")
        return f"{', '.join(parts)} · {self._money(warning.amount_cents)}"

    def _show_payment_method(self, payment_method: str) -> None:
        # Ohne Zahlart bekommt die Rechnung weder Lastschrift- noch Ueberweisungstext
        # und keine Faelligkeit - deshalb deutlich statt eines unauffaelligen "-".
        if payment_method:
            self.customer_payment_label.setText(payment_method)
            self._set_label_state(self.customer_payment_label, "")
            self.banner.status_pill.setVisible(False)
        else:
            self.customer_payment_label.setText("fehlt – bitte in den Kundendaten eintragen")
            self._set_label_state(self.customer_payment_label, "warning")
            self.banner.status_pill.set_status("Zahlart fehlt", "warnung")
            self.banner.status_pill.setVisible(True)

    @staticmethod
    def _set_label_state(label: QLabel, state: str) -> None:
        # Ton wie im Feldraster der Karten ("warning" = rot und fett).
        label.setProperty("tone", state)
        label.style().unpolish(label)
        label.style().polish(label)

    def _text(self, value: object) -> str:
        return str(value or "").strip()

    def _open_url(self, path: Path, error_message: str) -> None:
        if not open_in_file_manager(path):
            self._show_missing_file(f"{error_message} ({path})")

    def _show_missing_file(self, message: str) -> None:
        QMessageBox.warning(self, "Kundenordner", message)


def _anzahl(count: int, singular: str, plural: str) -> str:
    """ "1 Bestellung", "2 Bestellungen" (statt "1 Bestellungen")."""
    return f"{count} {singular if count == 1 else plural}"
