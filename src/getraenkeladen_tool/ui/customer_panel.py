from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QTabBar,
    QFileDialog,
    QFormLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt, Signal

from .components.search import passt, such_schluessel, trefferguete
from .components.message_bar import report
from ..models import Customer
from ..schemas import CustomerCreate
from ..services.file_naming_service import default_customer_folder
from ..services.customer_service import (
    CUSTOMER_FIELD_LABELS,
    similar_customers,
    suggest_customer_number,
    archive_customer,
    create_customer,
    list_customer_changes,
    list_customers,
    revert_customer_change,
    restore_customer,
    update_customer,
)
from ..services.kunden_zusammenfuehren_service import merge_customers
from .kunden_zusammenfuehren_dialog import ask_merge_target
from .date_input import DateInput, to_display_date
from .components.data_table import DataTable, configure_columns, connect_search_enter
from .components.choice_field import ChoiceField
from .components.list_export import export_list_button
from .components.object_card import CardSection
from .components.flow_layout import FlowLayout
from ..kern.regeln.adresse import fasse_adresse_zusammen, zerlege_adresse
from ..kern.regeln.konflikt import geaenderte_felder
from ..services.abo_service import (
    ABO_WEEKDAY_LABELS,
    copy_last_order_to_abo_items,
    list_abo_items,
    save_abo_items,
)
from .layouts import AdaptiveStack, ask_overwrite_foreign_change, ask_unsaved_changes, bind_table_height, ContentSurface, PageHeader, WorkspaceCard, configure_form_layout, set_button_role, set_equal_button_widths


CUSTOMER_PANEL_ACTIONS = {
    "newCustomerButton": "Neu",
    "saveCustomerButton": "Kunde speichern",
    "discardCustomerChangesButton": "Verwerfen",
    "undoCustomerChangeButton": "Rückgängig",
    "refreshCustomersButton": "Kundenliste laden",
    "loadCustomerButton": "Auswahl bearbeiten",
    "archiveCustomerButton": "Kunde archivieren",
    "restoreCustomerButton": "Kunde wiederherstellen",
    "mergeCustomerButton": "Zusammenführen …",
    "chooseCustomerFolderButton": "Ordner wählen",
}
CUSTOMER_COLUMNS = ("Name", "Adresse", "Nächster Kontakt", "Status")
# Diese Schreibweisen erkennen Fusstext und Faelligkeit sicher (kern/regeln/zahlung.py).
PAYMENT_METHOD_CHOICES = ("SEPA-Lastschrift", "Überweisung", "Bar")
CUSTOMER_LIST_FILTERS = (("aktiv", "Aktiv"), ("archiviert", "Archiviert"), ("alle", "Alle"))
CUSTOMER_PANEL_SECTIONS = ("1. Kunden erfassen", "2. Bestehende Kunden prüfen")
CUSTOMER_PANEL_HELP_TEXT = (
    "Neuen Kunden oben im Formular anlegen und speichern.\n\n"
    "Vorhandenen Kunden unten in der Liste anklicken (oder Rechtsklick) und \"Auswahl "
    "bearbeiten\" wählen - lädt ihn zurück ins Formular. Vor dem Speichern lassen sich "
    "Eingaben mit \"Verwerfen\" zurücknehmen.\n\n"
    "Kunden werden nie hart gelöscht, sondern über \"Kunde archivieren\" aus dem Alltag "
    "entfernt - über \"Wiederherstellen\" jederzeit zurückholbar.\n\n"
    "Doppelt angelegt? Den überzähligen Kunden anklicken und \"Zusammenführen …\" wählen: "
    "Bestellungen, Belege und Kontakte wandern zum bleibenden Kunden, der doppelte wird archiviert."
)
CUSTOMER_GUIDANCE_STEPS = (
    "Neuen Kunden links eintragen oder unten einen Kunden auswählen.",
    "Mit Auswahl bearbeiten Stammdaten in das Formular laden.",
    "Änderungen können vor dem Speichern verworfen werden.",
)
CUSTOMER_CONTEXT_ACTIONS = {
    "edit": "Kunde bearbeiten",
    "archive": "Kunde archivieren",
    "restore": "Kunde wiederherstellen",
}
DATE_FIELD_WIDGETS = ("next_contact_date",)
CUSTOMER_BUTTON_ROLES = {
    "newCustomerButton": "quiet",
    "saveCustomerButton": "primary",
    "discardCustomerChangesButton": "quiet",
    "undoCustomerChangeButton": "quiet",
    "refreshCustomersButton": "quiet",
    "loadCustomerButton": "secondary",
    "archiveCustomerButton": "danger",
    "restoreCustomerButton": "secondary",
    "mergeCustomerButton": "quiet",
    "chooseCustomerFolderButton": "secondary",
}


class CustomerPanel(QWidget):
    back_requested = Signal()
    customer_card_requested = Signal(int)
    # Kundenbestand hat sich geaendert (z. B. zusammengefuehrt): andere Seiten laden neu.
    customers_changed = Signal()

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.current_customer_id = None
        self.customer_ids_by_row = {}
        self.loaded_form_snapshot = None
        self.loaded_record_state = None
        self.has_loaded = False

        self.customer_name = QLineEdit()
        self.customer_name.setPlaceholderText("z. B. Cafe Nord")
        self.customer_number = QLineEdit()
        self.customer_number.setPlaceholderText("wird vorgeschlagen, z. B. K-00012")
        self.folder_path = QLineEdit()
        self.folder_path.setPlaceholderText("leer lassen = Kunden/<Name> im Ablageordner")
        self.folder_path.setMinimumWidth(0)
        self.address = QLineEdit()
        self._syncing_address = False
        self.street = QLineEdit()
        self.street.setPlaceholderText("Straße und Hausnummer")
        self.postal_code = QLineEdit()
        self.postal_code.setPlaceholderText("PLZ")
        self.postal_code.setMaximumWidth(95)
        self.city = QLineEdit()
        self.city.setPlaceholderText("Ort")
        self.address.textChanged.connect(self._on_address_text_changed)
        for field in (self.street, self.postal_code, self.city):
            field.textChanged.connect(self._on_structured_address_changed)
        self.next_contact_date = DateInput()
        self.delivery_notes = QLineEdit()
        self.delivery_notes.setPlaceholderText("wird auf den Lieferschein gedruckt, z. B. 7.30-16 Uhr, Kellerabgang links")
        self.phone = QLineEdit()
        self.phone.setPlaceholderText("z. B. 089 123456")
        self.contact_name = QLineEdit()
        self.contact_name.setPlaceholderText("Ansprechperson")
        self.contact_email = QLineEdit()
        self.contact_email.setPlaceholderText("kontakt@kunde.de")
        self.invoice_email = QLineEdit()
        self.invoice_email.setPlaceholderText("rechnung@kunde.de (falls abweichend)")
        # Rechnungsbezug (E-Rechnung, BT-44/51/10/19/29): nur fuer Kunden, die das verlangen.
        self.invoice_recipient_name = QLineEdit()
        self.invoice_recipient_name.setPlaceholderText("Firmierung laut Handelsregister, leer = Kundenname")
        self.invoice_recipient_line2 = QLineEdit()
        self.invoice_recipient_line2.setPlaceholderText("z. B. Rest der Firmierung oder Niederlassung")
        self.buyer_reference = QLineEdit()
        self.buyer_reference.setPlaceholderText("nur die Nummer, z. B. Kostenstelle 1234567890")
        self.cost_center = QLineEdit()
        self.cost_center.setPlaceholderText("nur die Nummer, ohne Leerzeichen")
        self.supplier_number = QLineEdit()
        self.supplier_number.setPlaceholderText("unsere Kreditoren-/Lieferantennummer beim Kunden")
        self.order_reference_required = QCheckBox("Bestellnummer muss auf jeder Rechnung stehen")
        # Feste Auswahl, damit Fusstext und Faelligkeit sicher erkannt werden;
        # eine eigene Schreibweise (z. B. aus dem Import) bleibt erhalten.
        self.payment_method = ChoiceField(PAYMENT_METHOD_CHOICES, "Zahlart wählen")
        self.opening_hours = QLineEdit()
        self.opening_hours.setPlaceholderText("z. B. Mo-Fr 08:00-16:00")
        # Abweichende Lieferanschrift: steht auf dem Lieferschein und der Ladeliste,
        # die Rechnung geht weiter an die Adresse oben (kern/regeln/lieferanschrift).
        self.delivery_address = QLineEdit()
        self.delivery_address.setPlaceholderText("nur falls abweichend, z. B. Gutenbergstr. 5, 85716 Unterschleißheim")
        self.no_delivery_fee = QCheckBox("Zahlt keine Lieferpauschale")
        # Gewerbekunde: Rechnung mit Netto-Preisen, MwSt. obendrauf (Beispiel Scott).
        self.prices_net = QCheckBox("Preise netto, MwSt. obendrauf (Gewerbekunde)")
        # Fester Zuschlag je Lieferung (z. B. Stockwerk) - kommt als aenderbare Belegzeile.
        self.surcharge_label = QLineEdit()
        self.surcharge_label.setPlaceholderText("z. B. Stockwerkszuschlag")
        self.surcharge_amount = QDoubleSpinBox()
        self.surcharge_amount.setRange(0, 999.99)
        self.surcharge_amount.setDecimals(2)
        self.surcharge_amount.setSuffix(" €")
        self.surcharge_amount.setSpecialValueText("kein Zuschlag")
        self.surcharge_amount.setAccessibleName("Betrag des Zuschlags je Lieferung")
        self.internal_notes = QLineEdit()
        self.internal_notes.setPlaceholderText("Interner Hinweis, nicht auf Belegen")
        # Rhythmus in Wochen wie in der Lieferkunden-Liste; 0 = Standard aus den Einstellungen.
        self.rhythm_weeks = QSpinBox()
        self.rhythm_weeks.setRange(0, 104)
        self.rhythm_weeks.setSuffix(" Wochen")
        self.rhythm_weeks.setSpecialValueText("Standard (Einstellungen)")
        self.priority = QSpinBox()
        self.priority.setRange(0, 9)
        self.priority.setSpecialValueText("–")
        self.order_hint = QLineEdit()
        self.order_hint.setPlaceholderText("erscheint bei jeder neuen Bestellung, z. B. Nur vormittags liefern")
        # Anrufliste: Selbstmelder fallen raus, Abo-Kunden bekommen ihre Bestellung
        # vorbereitet statt eines Anrufs (Vorschlag Automationen 3.1 b, 3.2).
        self.self_reporting = QCheckBox("meldet sich selbst – nicht auf die Anrufliste")
        self.abo_active = QCheckBox("Abo – im Rhythmus liefern, Bestellung wird vorbereitet")
        self.abo_note = QLineEdit()
        self.abo_note.setPlaceholderText("z. B. alle 2 Wochen 4 Kisten Adelholzener")
        self.pause_until = DateInput()
        self.abo_weekday = QComboBox()
        self.abo_weekday.addItem("kein fester Tag", None)
        for idx, day_name in enumerate(ABO_WEEKDAY_LABELS):
            self.abo_weekday.addItem(day_name, idx)
        self.abo_template_label = QLabel("Keine feste Abo-Vorlage gespeichert (es gilt die letzte Bestellung).")
        self.abo_template_label.setObjectName("muted")
        self.abo_template_label.setWordWrap(True)
        self.copy_abo_template_button = QPushButton("Letzte Bestellung als feste Abo-Vorlage speichern")
        set_button_role(self.copy_abo_template_button, "secondary")
        self.copy_abo_template_button.clicked.connect(self.save_last_order_as_abo_template)
        self.clear_abo_template_button = QPushButton("Abo-Vorlage löschen")
        set_button_role(self.clear_abo_template_button, "quiet")
        self.clear_abo_template_button.clicked.connect(self.clear_abo_template)
        self.clear_abo_template_button.setVisible(False)
        self.status_label = QLabel("Noch kein Kunde gespeichert.")
        self.status_label.setObjectName("muted")
        self.customers_table = DataTable(0, len(CUSTOMER_COLUMNS))
        self.customers_table.setHorizontalHeaderLabels(CUSTOMER_COLUMNS)
        bind_table_height(self.customers_table, min_rows=8, max_rows=18)
        configure_columns(self.customers_table, 0)
        self.customers_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.customers_table.set_status_column(3)
        self.customers_table.bind_row_map(self.customer_ids_by_row)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        self.back_button = QPushButton("Zurück zur Verwaltung")
        set_button_role(self.back_button, "quiet")
        self.back_button.clicked.connect(lambda _checked=False: self._request_back())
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
        layout.addWidget(PageHeader("Kunden", "", header_actions))

        # Liste zuerst; Doppelklick oeffnet die Kundenkarte (Bereich "Kunden"),
        # das Formular erscheint nur zum Anlegen oder Aendern.
        self.pages = AdaptiveStack()
        layout.addWidget(self.pages, 1)
        edit_box = CardSection()
        edit_layout = edit_box.layout
        self.form_title = QLabel("Neuer Kunde")
        self.form_title.setObjectName("cardSectionTitle")
        edit_layout.addWidget(self.form_title)
        form = QFormLayout()
        configure_form_layout(form)
        form.addRow("Kunde", self.customer_name)
        form.addRow("Kundennummer", self.customer_number)
        form.addRow("Kundenordner", self._folder_row())
        address_row = QHBoxLayout()
        address_row.setSpacing(6)
        address_row.addWidget(self.street, 3)
        address_row.addWidget(self.postal_code, 1)
        address_row.addWidget(self.city, 2)
        form.addRow("Adresse", address_row)
        # Telefon und Zahlart braucht man fast immer (Zahlart steuert jede Rechnung) -
        # nicht im zugeklappten Bereich verstecken (Bedienbarkeits-Test 2026-10-17, B6).
        form.addRow("Telefon", self.phone)
        form.addRow("Zahlart", self.payment_method)
        form.addRow("Nächster Kontakt", self.next_contact_date)
        form.addRow("Rhythmus", self.rhythm_weeks)
        anruf_column = QVBoxLayout()
        anruf_column.setSpacing(2)
        anruf_column.addWidget(self.self_reporting)
        anruf_column.addWidget(self.abo_active)
        form.addRow("Anrufliste", anruf_column)
        form.addRow("Hinweis bei Bestellung", self.order_hint)
        # Beide Lieferanweisungen zusammen, benannt wie im Lieferschein-Fenster.
        form.addRow("Lieferhinweise (auf Lieferschein gedruckt)", self.delivery_notes)
        edit_layout.addLayout(form)

        self.additional_details_button = QPushButton("Weitere Kundendaten")
        self.additional_details_button.setObjectName("disclosureButton")
        set_button_role(self.additional_details_button, "quiet")
        self.additional_details_button.setCheckable(True)
        self.additional_details_button.setChecked(False)
        self.additional_details_button.setAccessibleName("Weitere Kundendaten ein- oder ausblenden")
        edit_layout.addWidget(self.additional_details_button)
        self.additional_details_content = QWidget()
        self.additional_details_content.setObjectName("disclosurePanel")
        self.additional_details_content.setVisible(False)
        additional_details_form = QFormLayout(self.additional_details_content)
        configure_form_layout(additional_details_form)
        additional_details_form.addRow("Kontaktperson", self.contact_name)
        additional_details_form.addRow("Kontakt-E-Mail", self.contact_email)
        additional_details_form.addRow("Rechnungs-E-Mail", self.invoice_email)
        additional_details_form.addRow("Öffnungszeiten", self.opening_hours)
        delivery_title = QLabel("Lieferung")
        delivery_title.setObjectName("cardSectionTitle")
        additional_details_form.addRow(delivery_title)
        additional_details_form.addRow("Lieferanschrift", self.delivery_address)
        additional_details_form.addRow("Lieferpauschale", self.no_delivery_fee)
        additional_details_form.addRow("Preise", self.prices_net)
        surcharge_row = QHBoxLayout()
        surcharge_row.addWidget(self.surcharge_label, 1)
        surcharge_row.addWidget(self.surcharge_amount)
        additional_details_form.addRow("Zuschlag je Lieferung", surcharge_row)
        additional_details_form.addRow("Interne Notizen", self.internal_notes)
        additional_details_form.addRow("Priorität", self.priority)
        additional_details_form.addRow("Abo", self.abo_note)
        additional_details_form.addRow("Abo-Liefertag", self.abo_weekday)
        additional_details_form.addRow("Urlaub / Pause bis", self.pause_until)
        abo_template_box = QVBoxLayout()
        abo_template_box.setSpacing(4)
        abo_template_box.addWidget(self.abo_template_label)
        abo_template_buttons = QHBoxLayout()
        abo_template_buttons.setSpacing(8)
        abo_template_buttons.addWidget(self.copy_abo_template_button)
        abo_template_buttons.addWidget(self.clear_abo_template_button)
        abo_template_buttons.addStretch()
        abo_template_box.addLayout(abo_template_buttons)
        additional_details_form.addRow("Feste Abo-Vorlage", abo_template_box)
        invoice_reference_title = QLabel("Angaben auf der Rechnung (E-Rechnung)")
        invoice_reference_title.setObjectName("cardSectionTitle")
        additional_details_form.addRow(invoice_reference_title)
        additional_details_form.addRow("Rechnungsempfänger", self.invoice_recipient_name)
        additional_details_form.addRow("Empfänger Zusatzzeile", self.invoice_recipient_line2)
        additional_details_form.addRow("Käuferreferenz", self.buyer_reference)
        additional_details_form.addRow("Kostenstelle", self.cost_center)
        additional_details_form.addRow("Unsere Lieferantennr.", self.supplier_number)
        additional_details_form.addRow("Bestellnummer", self.order_reference_required)
        edit_layout.addWidget(self.additional_details_content)

        self.new_button = self._button("newCustomerButton")
        self.save_button = self._button("saveCustomerButton")
        self.discard_button = self._button("discardCustomerChangesButton")
        self.undo_change_button = self._button("undoCustomerChangeButton")
        self.load_button = self._button("loadCustomerButton")
        self.cancel_edit_button = QPushButton("Abbrechen")
        set_button_role(self.cancel_edit_button, "quiet")
        form_actions = QHBoxLayout()
        form_actions.addWidget(self.undo_change_button)
        form_actions.addStretch()
        form_actions.addWidget(self.cancel_edit_button)
        form_actions.addWidget(self.discard_button)
        form_actions.addWidget(self.save_button)
        edit_layout.addLayout(form_actions)

        list_page = QWidget()
        list_layout = QVBoxLayout(list_page)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(10)
        list_actions = QHBoxLayout()
        self.refresh_button = self._button("refreshCustomersButton")
        self.archive_button = self._button("archiveCustomerButton")
        self.restore_button = self._button("restoreCustomerButton")
        self.merge_button = self._button("mergeCustomerButton")
        self.merge_button.setToolTip("Doppelt angelegten Kunden in einen anderen überführen und archivieren")
        self.list_footer = QLabel("")
        self.customers_table.attach_footer(self.list_footer, ("Kunde", "Kunden"))
        list_actions.addWidget(self.list_footer, 0, Qt.AlignmentFlag.AlignTop)
        self.export_list_button = export_list_button(self, self.customers_table, "Kunden")
        # Die Knoepfe brechen bei wenig Platz um (grosse Schrift, 150 % Skalierung).
        list_buttons = QWidget()
        list_button_flow = FlowLayout(list_buttons, spacing=8, align_right=True)
        for button in (
            self.export_list_button,
            self.refresh_button,
            self.merge_button,
            self.load_button,
            self.archive_button,
            self.restore_button,
        ):
            list_button_flow.addWidget(button)
        list_actions.addWidget(list_buttons, 1)
        self.search_field = QLineEdit()
        self.search_field.setObjectName("tableSearchField")
        self.search_field.setPlaceholderText("Name oder Adresse suchen")
        self.search_field.setClearButtonEnabled(True)
        self.filter_bar = QTabBar()
        self.filter_bar.setExpanding(False)
        for _key, label in CUSTOMER_LIST_FILTERS:
            self.filter_bar.addTab(label)
        top_row = QHBoxLayout()
        top_row.addWidget(self.filter_bar)
        top_row.addStretch()
        top_row.addWidget(self.new_button)
        list_layout.addLayout(top_row)
        list_layout.addWidget(self.search_field)
        list_layout.addWidget(self.customers_table)
        list_layout.addLayout(list_actions)
        # Freier Platz bleibt unten, statt Reiter, Suche und Tabelle auseinanderzuziehen.
        list_layout.addStretch()
        form_page = QWidget()
        form_page_layout = QVBoxLayout(form_page)
        form_page_layout.setContentsMargins(0, 0, 0, 0)
        form_page_layout.addWidget(edit_box)
        form_page_layout.addStretch()
        self.pages.addWidget(list_page)
        self.pages.addWidget(form_page)
        self.list_page, self.form_page = list_page, form_page

        layout.addWidget(self.status_label)

        self.new_button.clicked.connect(self.new_customer)
        self.save_button.clicked.connect(self.save_customer)
        self.discard_button.clicked.connect(self.discard_changes)
        self.undo_change_button.clicked.connect(self.undo_last_change)
        self.refresh_button.clicked.connect(self.refresh_customers)
        self.load_button.clicked.connect(self.load_selected_customer)
        self.archive_button.clicked.connect(self.archive_selected_customer)
        self.restore_button.clicked.connect(self.restore_selected_customer)
        self.merge_button.clicked.connect(self.merge_selected_customer)
        self.additional_details_button.toggled.connect(self.additional_details_content.setVisible)
        self.customers_table.itemDoubleClicked.connect(lambda _item: self.request_card_for_selected())
        self.cancel_edit_button.clicked.connect(self.cancel_edit)
        connect_search_enter(self.search_field, self.customers_table, self.request_card_for_selected)
        self.search_field.textChanged.connect(lambda _text: self.apply_list_filter())
        self.filter_bar.currentChanged.connect(lambda _index: self.apply_list_filter())
        self.customers_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customers_table.customContextMenuRequested.connect(self.show_customer_context_menu)

    def ensure_loaded(self) -> None:
        if not self.has_loaded:
            self.refresh_customers()

    def _folder_row(self) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.folder_path)
        self.choose_folder_button = self._button("chooseCustomerFolderButton")
        self.choose_folder_button.setFixedWidth(max(150, self.choose_folder_button.sizeHint().width()))
        self.choose_folder_button.clicked.connect(self.choose_folder)
        layout.addWidget(self.choose_folder_button)
        return row

    def _button(self, object_name: str) -> QPushButton:
        button = QPushButton(CUSTOMER_PANEL_ACTIONS[object_name])
        button.setObjectName(object_name)
        return set_button_role(button, CUSTOMER_BUTTON_ROLES[object_name])

    def _guidance_box(self) -> QWidget:
        box = QWidget()
        box.setObjectName("guidanceBox")
        layout = QVBoxLayout(box)
        layout.setSpacing(8)
        title = QLabel("So pflegen Sie Kunden")
        title.setObjectName("stepTitle")
        layout.addWidget(title)
        for index, step in enumerate(CUSTOMER_GUIDANCE_STEPS, start=1):
            label = QLabel(f"{index}. {step}")
            label.setObjectName("stepText")
            layout.addWidget(label)
        return box

    def _section(self, title: str, subtitle: str, tone: str = "default", kicker: str = "") -> tuple[QWidget, QVBoxLayout]:
        box = WorkspaceCard(title, subtitle, tone=tone, kicker=kicker)
        return box, box.layout

    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Kundenordner wählen")
        if folder:
            self.folder_path.setText(folder)

    def show_help(self) -> None:
        QMessageBox.information(self, "Hilfe: Kunden (Stammdaten)", CUSTOMER_PANEL_HELP_TEXT)

    def save_customer(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return

        if self.customer_name.text().strip() and not self.folder_path.text().strip():
            # Wie bei allen uebernommenen Kunden: "Kunden/<Name>" im Ablageordner.
            # Ohne Vorschlag kam niemand ueber "Bitte Kundenordner eintragen" hinaus
            # (Bedienbarkeits-Test 2026-10-17, A6).
            self.folder_path.setText(default_customer_folder(self.customer_name.text()))
        if not self.customer_name.text().strip() or not self.folder_path.text().strip():
            missing = "Kundenname" if not self.customer_name.text().strip() else "Kundenordner"
            report(self, f"Nicht gespeichert: Bitte {missing} eintragen.", "error")
            (self.customer_name if missing == "Kundenname" else self.folder_path).setFocus()
            return
        payload = self._payload_from_form()
        session = self.session_factory()
        try:
            if self.current_customer_id is None:
                # Aehnliche Kunden vor dem Anlegen zeigen (Vorschlag Automationen 2.1).
                similar = [
                    f"{customer.name} ({(customer.address or '').splitlines()[0] if customer.address else 'ohne Adresse'})"
                    for customer in similar_customers(session, payload.name)
                ]
                if similar and not self.confirm_possible_duplicate(similar):
                    report(self, "Nicht gespeichert – bitte den vorhandenen Kunden verwenden.", "info")
                    return
                customer = create_customer(session, payload)
            else:
                changed = self._foreign_changes(session)
                if changed and not self.confirm_foreign_change(changed):
                    report(self, "Nicht gespeichert. Den Kunden neu öffnen, dann steht der aktuelle Stand im Formular.", "info")
                    return
                customer = update_customer(session, self.current_customer_id, payload)
            self.current_customer_id = customer.id
            self.loaded_form_snapshot = self._snapshot_from_customer(customer)
            self.loaded_record_state = self.loaded_form_snapshot
            report(self, f"Kunde gespeichert: {customer.name}")
            self.show_customers(list_customers(session))
            saved_id = customer.id
        except Exception as error:
            session.rollback()
            report(self, f"Kunde konnte nicht gespeichert werden: {error}", "error")
            return
        finally:
            session.close()
        self.pages.setCurrentWidget(self.list_page)
        # Wie in Dolibarr: nach dem Speichern die Karte des Kunden zeigen.
        self.customer_card_requested.emit(saved_id)

    def refresh_customers(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return

        session = self.session_factory()
        try:
            self.show_customers(list_customers(session))
            self.has_loaded = True
        finally:
            session.close()

    def show_customers(self, customers: list) -> None:
        self.customer_ids_by_row.clear()
        self.customers_table.setUpdatesEnabled(False)
        try:
            self.customers_table.setRowCount(len(customers))
            for row, customer in enumerate(customers):
                self.customer_ids_by_row[row] = customer.id
                values = (
                    customer.name,
                    customer.address or "",
                    to_display_date(customer.next_contact_date),
                    "Aktiv" if customer.is_active else "Archiviert",
                )
                for column, value in enumerate(values):
                    self.customers_table.setItem(row, column, QTableWidgetItem(value))
        finally:
            self.customers_table.setUpdatesEnabled(True)
        self.apply_list_filter()
        self.status_label.setText(f"{len(customers)} Kunden geladen.")

    def apply_list_filter(self) -> None:
        query = self.search_field.text()
        status_filter = CUSTOMER_LIST_FILTERS[max(self.filter_bar.currentIndex(), 0)][0]
        ranks: dict[int, tuple] = {}
        for row in range(self.customers_table.rowCount()):
            name = self.customers_table.item(row, 0).text()
            address = self.customers_table.item(row, 1).text()
            status = self.customers_table.item(row, 3).text().casefold()
            matches_status = status_filter == "alle" or status == status_filter
            rank = trefferguete(query, name, address)
            if rank is not None:
                ranks[row] = (rank, such_schluessel(name))
            self.customers_table.setRowHidden(row, not (matches_status and rank is not None))
        # Was mit dem Suchtext beginnt, steht oben (Rueckmeldung 2026-11-08).
        self.customers_table.order_rows_by_relevance(ranks if query.strip() else None)

    def load_customer_by_id(self, customer_id: int) -> None:
        """Springt aus der Kundenakte direkt zum Bearbeiten dieses Kunden."""
        self.ensure_loaded()
        self.filter_bar.setCurrentIndex(len(CUSTOMER_LIST_FILTERS) - 1)
        self.search_field.clear()
        for row, candidate in self.customer_ids_by_row.items():
            if candidate == customer_id:
                self.customers_table.selectRow(row)
                self.customers_table.scrollToItem(self.customers_table.item(row, 0))
                self.load_selected_customer()
                return
        self.status_label.setText("Kunde wurde nicht gefunden.")

    def set_back_target(self, label: str) -> None:
        self.back_button.setText(label)

    def load_selected_customer(self) -> None:
        if not self.confirm_leave_form():
            return
        customer_id = self._selected_customer_id()
        if customer_id is None or self.session_factory is None:
            self.status_label.setText("Bitte zuerst einen Kunden auswählen.")
            return

        session = self.session_factory()
        try:
            customer = session.get(Customer, customer_id)
            if customer is None:
                self.status_label.setText("Kunde wurde nicht gefunden.")
                return
            self.current_customer_id = customer.id
            self.customer_name.setText(customer.name)
            self.customer_number.setText(customer.customer_number or "")
            self.folder_path.setText(customer.folder_path)
            self._set_address_fields(customer.address, customer.street, customer.postal_code, customer.city)
            self.phone.setText(customer.phone or "")
            self.contact_name.setText(customer.contact_name or "")
            self.contact_email.setText(customer.contact_email or "")
            self.invoice_email.setText(customer.invoice_email or "")
            self._set_invoice_reference_fields(customer)
            self.payment_method.setText(customer.payment_method or "")
            self.next_contact_date.set_iso_date(customer.next_contact_date)
            self.delivery_notes.setText(customer.delivery_notes or "")
            self.opening_hours.setText(customer.opening_hours or "")
            self.delivery_address.setText(customer.delivery_address or "")
            self.no_delivery_fee.setChecked(bool(customer.no_delivery_fee))
            self.prices_net.setChecked(bool(customer.prices_net))
            self.surcharge_label.setText(customer.surcharge_label or "")
            self.surcharge_amount.setValue((customer.surcharge_cents or 0) / 100)
            self.internal_notes.setText(customer.internal_notes or "")
            self.rhythm_weeks.setValue(customer.rhythm_weeks or 0)
            self.priority.setValue(customer.priority or 0)
            self.abo_note.setText(customer.abo_note or "")
            self.order_hint.setText(customer.order_hint or "")
            self.self_reporting.setChecked(bool(customer.self_reporting))
            self.abo_active.setChecked(bool(customer.abo_active))
            self.pause_until.set_iso_date(customer.pause_until)
            self._set_abo_weekday(customer.abo_weekday)
            self._refresh_abo_template_label(session, customer.id)
            self._set_additional_details_expanded(self._has_additional_details(customer))
            self.loaded_form_snapshot = self._snapshot_from_customer(customer)
            self.loaded_record_state = self.loaded_form_snapshot
            self.status_label.setText(f"Kunde geladen: {customer.name}")
            self.form_title.setText(f"Kunde ändern: {customer.name}")
            self.pages.setCurrentWidget(self.form_page)
        finally:
            session.close()

    def archive_selected_customer(self) -> None:
        self._set_selected_customer_active(False)

    def restore_selected_customer(self) -> None:
        self._set_selected_customer_active(True)

    def undo_last_change(self) -> None:
        customer_id = self.current_customer_id or self._selected_customer_id()
        if customer_id is None or self.session_factory is None:
            self.status_label.setText("Bitte zuerst einen Kunden auswählen.")
            return

        session = self.session_factory()
        try:
            changes = [change for change in list_customer_changes(session, customer_id) if change.action != "revert"]
            if not changes:
                self.status_label.setText("Keine Änderung zum Rückgängigmachen gefunden.")
                return
            customer = revert_customer_change(session, changes[0].id)
            self.current_customer_id = customer.id
            self.show_customers(list_customers(session))
            self.loaded_form_snapshot = self._snapshot_from_customer(customer)
            self.loaded_record_state = self.loaded_form_snapshot
            self.status_label.setText(f"Letzte Änderung rückgängig gemacht: {customer.name}")
        finally:
            session.close()

    def _set_selected_customer_active(self, active: bool) -> None:
        customer_id = self._selected_customer_id()
        if customer_id is None or self.session_factory is None:
            self.status_label.setText("Bitte zuerst einen Kunden auswählen.")
            return

        session = self.session_factory()
        try:
            if not active:
                target = session.get(Customer, customer_id)
                if target is not None and not self.confirm_archive(target.name):
                    self.status_label.setText("Archivieren abgebrochen.")
                    return
            customer = restore_customer(session, customer_id) if active else archive_customer(session, customer_id)
            self.show_customers(list_customers(session))
            self.loaded_form_snapshot = self._snapshot_from_customer(customer)
            self.loaded_record_state = self.loaded_form_snapshot
            action = "wiederhergestellt" if active else "archiviert"
            self.status_label.setText(f"Kunde {action}: {customer.name}")
        finally:
            session.close()

    def merge_selected_customer(self) -> None:
        """Doppelt angelegten Kunden in einen anderen ueberfuehren (Dolibarr D17)."""
        customer_id = self._selected_customer_id()
        if customer_id is None or self.session_factory is None:
            self.status_label.setText("Bitte zuerst den doppelten Kunden in der Liste anklicken.")
            return
        session = self.session_factory()
        try:
            remove = session.get(Customer, customer_id)
            remove_name = remove.name if remove is not None else ""
        finally:
            session.close()
        keep_id = self.ask_merge_target(customer_id, remove_name)
        if keep_id is None:
            self.status_label.setText("Zusammenführen abgebrochen.")
            return
        session = self.session_factory()
        try:
            preview = merge_customers(session, keep_id, customer_id)
            self.show_customers(list_customers(session))
        except Exception as error:  # noqa: BLE001 - Meldung statt Absturz
            report(self, f"Zusammenführen nicht möglich: {error}", "error")
            return
        finally:
            session.close()
        message = f"„{preview.remove_name}“ wurde mit „{preview.keep_name}“ zusammengeführt und archiviert."
        report(self, message)
        self.status_label.setText(message)
        self.customers_changed.emit()

    def ask_merge_target(self, remove_id: int, remove_name: str) -> int | None:
        return ask_merge_target(self, self.session_factory, remove_id, remove_name)

    def confirm_archive(self, customer_name: str) -> bool:
        answer = QMessageBox.question(
            self,
            "Kunde archivieren?",
            f"Kunde \"{customer_name}\" archivieren?\n\n"
            "Er verschwindet aus Suche und Tagesarbeit. "
            "Über \"Kunde wiederherstellen\" lässt er sich jederzeit zurückholen.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _selected_customer_id(self) -> int | None:
        row = self.customers_table.currentRow()
        return self.customer_ids_by_row.get(row)

    def _foreign_changes(self, session) -> list[str]:
        """Felder, die ein anderer Arbeitsplatz seit dem Laden dieses Kunden gespeichert hat."""
        if self.loaded_record_state is None or self.current_customer_id is None:
            return []
        current = session.get(Customer, self.current_customer_id)
        if current is None:
            return []
        session.refresh(current)
        changed = geaenderte_felder(
            self.loaded_record_state, self._snapshot_from_customer(current), ignorieren=("additional_details_expanded",)
        )
        return [CUSTOMER_FIELD_LABELS.get(field, field) for field in changed]

    def confirm_foreign_change(self, fields: list[str]) -> bool:
        return ask_overwrite_foreign_change(self, "Dieser Kunde", fields)

    def _payload_from_form(self) -> CustomerCreate:
        return CustomerCreate(
            name=self.customer_name.text().strip(),
            customer_number=self.customer_number.text().strip() or None,
            folder_path=self.folder_path.text().strip(),
            address=self.address.text().strip() or None,
            street=self.street.text().strip() or None,
            postal_code=self.postal_code.text().strip() or None,
            city=self.city.text().strip() or None,
            phone=self.phone.text().strip() or None,
            contact_name=self.contact_name.text().strip() or None,
            contact_email=self.contact_email.text().strip() or None,
            invoice_email=self.invoice_email.text().strip() or None,
            invoice_recipient_name=self.invoice_recipient_name.text().strip() or None,
            invoice_recipient_line2=self.invoice_recipient_line2.text().strip() or None,
            buyer_reference=self.buyer_reference.text().strip() or None,
            cost_center=self.cost_center.text().strip() or None,
            supplier_number=self.supplier_number.text().strip() or None,
            order_reference_required=self.order_reference_required.isChecked(),
            payment_method=self.payment_method.text().strip() or None,
            next_contact_date=self.next_contact_date.iso_date() or None,
            delivery_notes=self.delivery_notes.text().strip() or None,
            opening_hours=self.opening_hours.text().strip() or None,
            delivery_address=self.delivery_address.text().strip() or None,
            no_delivery_fee=self.no_delivery_fee.isChecked(),
            prices_net=self.prices_net.isChecked(),
            surcharge_label=self.surcharge_label.text().strip() or None,
            surcharge_cents=round(self.surcharge_amount.value() * 100),
            internal_notes=self.internal_notes.text().strip() or None,
            rhythm_weeks=self.rhythm_weeks.value() or None,
            priority=self.priority.value() or None,
            abo_note=self.abo_note.text().strip() or None,
            order_hint=self.order_hint.text().strip() or None,
            self_reporting=self.self_reporting.isChecked(),
            abo_active=self.abo_active.isChecked(),
            pause_until=self.pause_until.iso_date() or None,
            abo_weekday=self.abo_weekday.currentData(),
        )

    def confirm_possible_duplicate(self, names: list[str]) -> bool:
        shown = "\n".join(f"• {name}" for name in names[:5])
        more = f"\n… und {len(names) - 5} weitere" if len(names) > 5 else ""
        answer = QMessageBox.question(
            self,
            "Ähnlichen Kunden gefunden",
            f"Diesen Kunden gibt es vielleicht schon:\n\n{shown}{more}\n\nTrotzdem neu anlegen?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _suggested_customer_number(self) -> str:
        if self.session_factory is None:
            return ""
        session = self.session_factory()
        try:
            return suggest_customer_number(session)
        finally:
            session.close()

    def new_customer(self) -> None:
        if not self.confirm_leave_form():
            return
        self.current_customer_id = None
        self.customer_name.clear()
        self.customer_number.setText(self._suggested_customer_number())
        self.folder_path.clear()
        self._set_address_fields(None, None, None, None)
        self.phone.clear()
        self.contact_name.clear()
        self.contact_email.clear()
        self.invoice_email.clear()
        self._set_invoice_reference_fields(None)
        self.payment_method.setText("")
        self.next_contact_date.set_iso_date(None)
        self.delivery_notes.clear()
        self.opening_hours.clear()
        self.delivery_address.clear()
        self.no_delivery_fee.setChecked(False)
        self.prices_net.setChecked(False)
        self.surcharge_label.clear()
        self.surcharge_amount.setValue(0)
        self.internal_notes.clear()
        self.rhythm_weeks.setValue(0)
        self.priority.setValue(0)
        self.abo_note.clear()
        self.order_hint.clear()
        self.self_reporting.setChecked(False)
        self.abo_active.setChecked(False)
        self.pause_until.set_iso_date(None)
        self._set_abo_weekday(None)
        self.abo_template_label.setText("Feste Abo-Vorlage kann nach dem Speichern aus einer Bestellung übernommen werden.")
        self.copy_abo_template_button.setEnabled(False)
        self.clear_abo_template_button.setVisible(False)
        self._set_additional_details_expanded(False)
        self.loaded_form_snapshot = self._form_snapshot()
        self.loaded_record_state = None
        self.status_label.setText("Neuer Kunde. Erst Speichern übernimmt die Angaben.")
        self.form_title.setText("Neuer Kunde")
        self.pages.setCurrentWidget(self.form_page)
        self.customer_name.setFocus()

    def request_card_for_selected(self) -> None:
        customer_id = self._selected_customer_id()
        if customer_id is not None:
            self.customer_card_requested.emit(customer_id)

    def cancel_edit(self) -> None:
        if not self.confirm_leave_form():
            return
        self.loaded_form_snapshot = None
        self.loaded_record_state = None
        self.customer_name.clear()
        self.pages.setCurrentWidget(self.list_page)

    def discard_changes(self) -> None:
        if self.loaded_form_snapshot is None:
            self.new_customer()
            return
        self._apply_snapshot(self.loaded_form_snapshot)
        report(self, "Änderungen verworfen. Der zuletzt geladene Stand ist wiederhergestellt.")

    def show_customer_context_menu(self, position) -> None:
        if self.customers_table.currentRow() < 0:
            return
        menu = QMenu(self)
        edit_action = menu.addAction(CUSTOMER_CONTEXT_ACTIONS["edit"])
        archive_action = menu.addAction(CUSTOMER_CONTEXT_ACTIONS["archive"])
        restore_action = menu.addAction(CUSTOMER_CONTEXT_ACTIONS["restore"])
        selected = menu.exec(self.customers_table.viewport().mapToGlobal(position))
        if selected == edit_action:
            self.load_selected_customer()
        elif selected == archive_action:
            self.archive_selected_customer()
        elif selected == restore_action:
            self.restore_selected_customer()

    def has_unsaved_changes(self) -> bool:
        if self.loaded_form_snapshot is None:
            return bool(self.customer_name.text().strip())
        return self._form_snapshot() != self.loaded_form_snapshot

    def confirm_leave_form(self) -> bool:
        """Vor Laden/Neu/Zurueck: ungespeicherte Eingaben nicht still verlieren."""
        if not self.has_unsaved_changes():
            return True
        subject = self.customer_name.text().strip() or "dem neuen Eintrag"
        choice = self.ask_unsaved_changes(f"„{subject}“" if self.customer_name.text().strip() else subject)
        if choice == "save":
            self.save_customer()
            return not self.has_unsaved_changes()
        if choice == "discard":
            if self.loaded_form_snapshot is not None:
                self._apply_snapshot(self.loaded_form_snapshot)
            return True
        return False

    def ask_unsaved_changes(self, subject: str) -> str:
        return ask_unsaved_changes(self, subject)

    def _request_back(self) -> None:
        if self.confirm_leave_form():
            self.back_requested.emit()

    def _form_snapshot(self) -> dict:
        return {
            "id": self.current_customer_id,
            "name": self.customer_name.text(),
            "customer_number": self.customer_number.text(),
            "folder_path": self.folder_path.text(),
            "address": self.address.text(),
            "phone": self.phone.text(),
            "contact_name": self.contact_name.text(),
            "contact_email": self.contact_email.text(),
            "invoice_email": self.invoice_email.text(),
            "invoice_recipient_name": self.invoice_recipient_name.text(),
            "invoice_recipient_line2": self.invoice_recipient_line2.text(),
            "buyer_reference": self.buyer_reference.text(),
            "cost_center": self.cost_center.text(),
            "supplier_number": self.supplier_number.text(),
            "order_reference_required": self.order_reference_required.isChecked(),
            "payment_method": self.payment_method.text(),
            "next_contact_date": self.next_contact_date.iso_date(),
            "delivery_notes": self.delivery_notes.text(),
            "opening_hours": self.opening_hours.text(),
            "delivery_address": self.delivery_address.text(),
            "no_delivery_fee": self.no_delivery_fee.isChecked(),
            "prices_net": self.prices_net.isChecked(),
            "surcharge_label": self.surcharge_label.text(),
            "surcharge_cents": round(self.surcharge_amount.value() * 100),
            "internal_notes": self.internal_notes.text(),
            "rhythm_weeks": self.rhythm_weeks.value(),
            "priority": self.priority.value(),
            "abo_note": self.abo_note.text(),
            "order_hint": self.order_hint.text(),
            "self_reporting": self.self_reporting.isChecked(),
            "abo_active": self.abo_active.isChecked(),
            "pause_until": self.pause_until.iso_date(),
            "abo_weekday": self.abo_weekday.currentData(),
            "additional_details_expanded": self.additional_details_button.isChecked(),
        }

    def _snapshot_from_customer(self, customer: Customer) -> dict:
        return {
            "id": customer.id,
            "name": customer.name,
            "customer_number": customer.customer_number or "",
            "folder_path": customer.folder_path,
            "address": customer.address or "",
            "phone": customer.phone or "",
            "contact_name": customer.contact_name or "",
            "contact_email": customer.contact_email or "",
            "invoice_email": customer.invoice_email or "",
            "invoice_recipient_name": customer.invoice_recipient_name or "",
            "invoice_recipient_line2": customer.invoice_recipient_line2 or "",
            "buyer_reference": customer.buyer_reference or "",
            "cost_center": customer.cost_center or "",
            "supplier_number": customer.supplier_number or "",
            "order_reference_required": bool(customer.order_reference_required),
            "payment_method": customer.payment_method or "",
            "next_contact_date": customer.next_contact_date or "",
            "delivery_notes": customer.delivery_notes or "",
            "opening_hours": customer.opening_hours or "",
            "delivery_address": customer.delivery_address or "",
            "no_delivery_fee": bool(customer.no_delivery_fee),
            "prices_net": bool(customer.prices_net),
            "surcharge_label": customer.surcharge_label or "",
            "surcharge_cents": customer.surcharge_cents or 0,
            "internal_notes": customer.internal_notes or "",
            "rhythm_weeks": customer.rhythm_weeks or 0,
            "priority": customer.priority or 0,
            "abo_note": customer.abo_note or "",
            "order_hint": customer.order_hint or "",
            "self_reporting": bool(customer.self_reporting),
            "abo_active": bool(customer.abo_active),
            "pause_until": customer.pause_until or "",
            "abo_weekday": customer.abo_weekday,
            "additional_details_expanded": self._has_additional_details(customer),
        }

    def _apply_snapshot(self, snapshot: dict) -> None:
        self.current_customer_id = snapshot["id"]
        self.customer_name.setText(snapshot["name"])
        self.customer_number.setText(snapshot.get("customer_number", ""))
        self.folder_path.setText(snapshot["folder_path"])
        self.address.setText(snapshot["address"])
        self.phone.setText(snapshot["phone"])
        self.contact_name.setText(snapshot["contact_name"])
        self.contact_email.setText(snapshot["contact_email"])
        self.invoice_email.setText(snapshot["invoice_email"])
        self.invoice_recipient_name.setText(snapshot.get("invoice_recipient_name", ""))
        self.invoice_recipient_line2.setText(snapshot.get("invoice_recipient_line2", ""))
        self.buyer_reference.setText(snapshot.get("buyer_reference", ""))
        self.cost_center.setText(snapshot.get("cost_center", ""))
        self.supplier_number.setText(snapshot.get("supplier_number", ""))
        self.order_reference_required.setChecked(snapshot.get("order_reference_required", False))
        self.payment_method.setText(snapshot["payment_method"])
        self.next_contact_date.set_iso_date(snapshot["next_contact_date"])
        self.delivery_notes.setText(snapshot["delivery_notes"])
        self.opening_hours.setText(snapshot["opening_hours"])
        self.delivery_address.setText(snapshot.get("delivery_address", ""))
        self.no_delivery_fee.setChecked(snapshot.get("no_delivery_fee", False))
        self.prices_net.setChecked(snapshot.get("prices_net", False))
        self.surcharge_label.setText(snapshot.get("surcharge_label", ""))
        self.surcharge_amount.setValue(snapshot.get("surcharge_cents", 0) / 100)
        self.internal_notes.setText(snapshot["internal_notes"])
        self.rhythm_weeks.setValue(snapshot["rhythm_weeks"])
        self.priority.setValue(snapshot["priority"])
        self.abo_note.setText(snapshot["abo_note"])
        self.order_hint.setText(snapshot["order_hint"])
        self.self_reporting.setChecked(snapshot.get("self_reporting", False))
        self.abo_active.setChecked(snapshot.get("abo_active", False))
        self.pause_until.set_iso_date(snapshot.get("pause_until") or None)
        self._set_abo_weekday(snapshot.get("abo_weekday"))
        self._set_additional_details_expanded(snapshot["additional_details_expanded"])

    def _set_invoice_reference_fields(self, customer: Customer | None) -> None:
        self.invoice_recipient_name.setText((customer.invoice_recipient_name if customer else None) or "")
        self.invoice_recipient_line2.setText((customer.invoice_recipient_line2 if customer else None) or "")
        self.buyer_reference.setText((customer.buyer_reference if customer else None) or "")
        self.cost_center.setText((customer.cost_center if customer else None) or "")
        self.supplier_number.setText((customer.supplier_number if customer else None) or "")
        self.order_reference_required.setChecked(bool(customer.order_reference_required) if customer else False)

    def _set_additional_details_expanded(self, expanded: bool) -> None:
        self.additional_details_button.setChecked(expanded)
        self.additional_details_content.setVisible(expanded)

    @staticmethod
    def _has_additional_details(customer: Customer) -> bool:
        return any(
            (
                customer.contact_name,
                customer.contact_email,
                customer.invoice_email,
                customer.invoice_recipient_name,
                customer.invoice_recipient_line2,
                customer.buyer_reference,
                customer.cost_center,
                customer.supplier_number,
                customer.order_reference_required,
                customer.opening_hours,
                customer.delivery_address,
                customer.no_delivery_fee,
                customer.prices_net,
                customer.surcharge_cents,
                customer.internal_notes,
                customer.pause_until,
                customer.abo_weekday is not None,
            )
        )

    def _on_address_text_changed(self, text: str) -> None:
        if self._syncing_address:
            return
        self._syncing_address = True
        try:
            street, postal_code, city = zerlege_adresse(text)
            self.street.setText(street or "")
            self.postal_code.setText(postal_code or "")
            self.city.setText(city or "")
        finally:
            self._syncing_address = False

    def _on_structured_address_changed(self, _text: str) -> None:
        if self._syncing_address:
            return
        self._syncing_address = True
        try:
            combined = fasse_adresse_zusammen(self.street.text(), self.postal_code.text(), self.city.text())
            self.address.setText(combined or "")
        finally:
            self._syncing_address = False

    def _set_address_fields(
        self,
        address: str | None,
        street: str | None,
        postal_code: str | None,
        city: str | None,
    ) -> None:
        self._syncing_address = True
        try:
            if not any((street, postal_code, city)) and address:
                street, postal_code, city = zerlege_adresse(address)
            self.street.setText(street or "")
            self.postal_code.setText(postal_code or "")
            self.city.setText(city or "")
            combined = address or fasse_adresse_zusammen(street, postal_code, city) or ""
            self.address.setText(combined)
        finally:
            self._syncing_address = False

    def _set_abo_weekday(self, weekday: int | None) -> None:
        index = self.abo_weekday.findData(weekday)
        self.abo_weekday.setCurrentIndex(index if index >= 0 else 0)

    def _refresh_abo_template_label(self, session, customer_id: int | None) -> None:
        if customer_id is None:
            self.abo_template_label.setText("Feste Abo-Vorlage kann nach dem Speichern übernommen werden.")
            self.copy_abo_template_button.setEnabled(False)
            self.clear_abo_template_button.setVisible(False)
            return
        self.copy_abo_template_button.setEnabled(True)
        items = list_abo_items(session, customer_id)
        if items:
            summary = ", ".join(f"{item.quantity} × {item.product.name if item.product else item.product_name}" for item in items)
            self.abo_template_label.setText(f"Aktiv: {summary}")
            self.clear_abo_template_button.setVisible(True)
        else:
            self.abo_template_label.setText("Keine feste Abo-Vorlage gespeichert (es gilt die letzte Bestellung).")
            self.clear_abo_template_button.setVisible(False)

    def save_last_order_as_abo_template(self) -> None:
        if self.session_factory is None or self.current_customer_id is None:
            return
        session = self.session_factory()
        try:
            items = copy_last_order_to_abo_items(session, self.current_customer_id)
            self._refresh_abo_template_label(session, self.current_customer_id)
            report(self, f"Feste Abo-Vorlage gespeichert ({len(items)} Artikel).")
        except Exception as error:  # noqa: BLE001
            session.rollback()
            report(self, f"Abo-Vorlage nicht gespeichert: {error}", "error")
        finally:
            session.close()

    def clear_abo_template(self) -> None:
        if self.session_factory is None or self.current_customer_id is None:
            return
        session = self.session_factory()
        try:
            save_abo_items(session, self.current_customer_id, [])
            self._refresh_abo_template_label(session, self.current_customer_id)
            report(self, "Feste Abo-Vorlage entfernt – es gilt wieder die letzte Bestellung.", "info")
        finally:
            session.close()
