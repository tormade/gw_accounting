from dataclasses import dataclass
from datetime import date
from pathlib import Path

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QHeaderView,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt, QTimer, Signal

from .components.format import euro
from .components.message_bar import report
from ..kern.regeln import status as status_regeln
from ..kern.regeln.betrag import parse_euro_cents, parse_euro_cents_or_zero
from ..schemas import DepositReturnCreate, OrderCreate, OrderLineCreate
from ..services.automation_service import validate_order_before_save
from ..services.customer_service import list_active_customers
from ..services.customer_assortment_service import list_customer_assortment
from ..services.deposit_service import validate_deposit_returns
from ..services.settings_service import get_deposit_stages
from ..services.number_suggestion_service import suggest_order_number
from ..services.order_service import (
    latest_order_document_number,
    linked_documents,
    archive_order,
    create_order,
    get_order,
    latest_order_for_customer,
    list_active_orders,
    resolve_line_unit_price,
    update_order,
)
from ..services.product_service import list_active_products
from .customer_search_items import customer_search_items
from .date_input import DateInput, to_display_date
from .deposit_return_presets import DEPOSIT_RETURN_PRESETS, fill_deposit_choices
from .file_open import open_in_file_manager
from .layouts import (
    ask_unsaved_changes,
    LinkedDocumentsLabel,
    NumberSuggestionHint,
    StatusPill,
    bind_empty_state_hint,
    bind_table_height,
    ContentSurface,
    PageHeader,
    WorkspaceCard,
    configure_form_layout,
    set_button_role,
    set_equal_button_widths,
)
from .searchable_select import SearchableSelect


ORDER_PANEL_ACTIONS = {
    "orderHelpButton": "?",
    "newOrderButton": "Neue Bestellung",
    "copyOrderButton": "Als neue Bestellung kopieren",
    "refreshOrderDataButton": "Daten neu laden",
    "suggestOrderNumberButton": "Vorschlagen",
    "addOrderLineButton": "Position hinzufügen",
    "removeOrderLineButton": "Position entfernen",
    "addDepositReturnButton": "Pfand-Rückgabe eintragen",
    "removeDepositReturnButton": "Pfand-Rückgabe entfernen",
    "saveOrderButton": "Bestellung speichern",
    "createDeliveryNoteFromOrderButton": "Lieferschein erstellen",
    "createInvoiceFromOrderButton": "Rechnung erstellen",
}
ORDER_BUTTON_ROLES = {
    "newOrderButton": "secondary",
    "copyOrderButton": "quiet",
    "refreshOrderDataButton": "quiet",
    "suggestOrderNumberButton": "quiet",
    "addOrderLineButton": "secondary",
    "removeOrderLineButton": "danger",
    "addDepositReturnButton": "secondary",
    "removeDepositReturnButton": "danger",
    "saveOrderButton": "primary",
    "createDeliveryNoteFromOrderButton": "secondary",
    "createInvoiceFromOrderButton": "secondary",
}

ORDER_LINE_COLUMNS = ("Artikel", "Menge", "Preis €", "Pfand €", "Summe €")
# Merkt je Bestellzeile, ob der Preis ein bewusster Sonderpreis ist. Ohne dieses
# Kennzeichen gilt beim Beleg der aktuelle zentrale Artikelpreis.
PRICE_OVERRIDE_ROLE = Qt.ItemDataRole.UserRole + 1
ASSORTMENT_COLUMNS = ("Artikel", "Letzte Menge", "Preis aktuell", "Preis Excel", "Hinweis")
DEPOSIT_RETURN_COLUMNS = ("Pfandart", "Menge", "Pfand €", "Gutschrift €")
ORDER_COLUMNS = ("Bestellung", "Kunde", "Lieferdatum", "Zeitfenster", "Status")
ORDER_PANEL_SECTIONS = (
    "Kunde und Lieferdatum",
    "Mengen erfassen",
    "Abschluss",
)
ORDER_HELP_TEXT = (
    "Kunde und Lieferdatum: Kunde, Lieferdatum, Zeitfenster und Bestellnummer prüfen.\n\n"
    "Mengen erfassen: letzte Mengen sehen, neue Mengen eintragen und Artikel hinzufügen.\n\n"
    "Abschluss: Bestellung speichern und anschließend den Lieferschein erstellen. Frühere Bestellungen stehen im Kundenbereich."
)
ORDER_GUIDANCE_STEPS = (
    "Kunde suchen und letzte Mengen als Vorlage sehen.",
    "Neue Mengen, neue Artikel und Pfand-Rückgabe erfassen.",
    "Bestellung speichern und danach den Lieferschein erstellen.",
)
ORDER_CONTEXT_ACTIONS = {
    "open": "Bestellung öffnen",
    "copy": "Als neue Bestellung kopieren",
    "create_delivery_note": "Lieferschein erstellen",
    "create_invoice": "Rechnung erstellen",
    "archive": "Bestellung archivieren",
}
DATE_FIELD_WIDGETS = ("delivery_date",)


@dataclass(frozen=True, slots=True)
class PreviousOrderSuggestionRow:
    product_id: int | None
    source_product_name: str
    product_name: str | None
    last_quantity: int
    excel_price_cents: int
    excel_deposit_cents: int
    current_price_cents: int
    current_deposit_cents: int
    price_decision: str = "letzte_bestellung"
    price_differs_from_central: bool = False
    needs_review: bool = False
    price_is_override: bool = False


class OrderPanel(QWidget):
    back_requested = Signal()
    order_saved = Signal(int)
    delivery_note_requested = Signal(int)
    invoice_requested = Signal(int)

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.customers_by_id = {}
        self.products_by_id = {}
        self.customer_rows = []
        self.order_ids_by_row = {}
        self.assortment_rows_by_row = {}
        self.current_order_id = None
        self.current_order_status = "geplant"

        self.order_mode_label = QLabel("Neue Bestellung")
        self.order_mode_label.setObjectName("stepTitle")
        # Hinweis bei berechneten Bestellungen: Felder sind dann schreibgeschuetzt.
        self.order_lock_banner = QLabel("")
        self.order_lock_banner.setObjectName("lockBanner")
        self.order_lock_banner.setWordWrap(True)
        self.order_lock_banner.setVisible(False)
        self.current_invoice_number: str | None = None
        self.order_status_pill = StatusPill()
        self.order_status_pill.setVisible(False)
        self.linked_documents_label = LinkedDocumentsLabel()
        self.linked_documents_label.document_requested.connect(self._open_linked_document)
        self.customer_select = SearchableSelect("Kunde suchen, z. B. Cafe oder Hotel",
            show_subtitle=True, group_alphabetically=True, list_height=340)
        self.customer_select.setMinimumWidth(320)
        self.customer_summary = QLabel("Noch kein Kunde ausgewählt.")
        # Hinweis bei Bestellung (am Kunden gepflegt), gelb wie der Sperrhinweis.
        self.order_hint_band = QLabel("")
        self.order_hint_band.setObjectName("lockBanner")
        self.order_hint_band.setWordWrap(True)
        self.order_hint_band.setVisible(False)
        self.customer_summary.setObjectName("sectionSubtitle")
        self.customer_summary.setWordWrap(True)
        self.product_select = SearchableSelect("Artikel suchen, z. B. Spezi oder Wasser")
        self.product_select.setMinimumWidth(320)
        self.product_select.help_label.setText("Erst Empfehlungen dieses Kunden, darunter alle Artikel.")
        self.assortment_table = QTableWidget(0, len(ASSORTMENT_COLUMNS))
        self.assortment_table.setHorizontalHeaderLabels(ASSORTMENT_COLUMNS)
        bind_table_height(self.assortment_table, min_rows=3, max_rows=12)
        self.assortment_table.setVisible(False)
        self.assortment_table.verticalHeader().setVisible(False)
        self.assortment_table.setAccessibleName("Interne Vorschlagsliste bisher bestellter Artikel")
        self.assortment_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.assortment_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.assortment_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.assortment_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.assortment_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.assortment_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.assortment_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.order_number = QLineEdit()
        self.order_number_hint = NumberSuggestionHint(self.order_number)
        self.order_number.setPlaceholderText("z. B. 2606196 oder LS-3001")
        self.order_number.setMaximumWidth(520)
        self.suggest_order_number_button = self._button("suggestOrderNumberButton")
        self.suggest_order_number_button.setFixedWidth(
            max(130, self.suggest_order_number_button.sizeHint().width())
        )
        self.delivery_date = DateInput(date.today().isoformat())
        self.delivery_date.setMaximumWidth(320)
        self.delivery_slot = QComboBox()
        self.delivery_slot.addItems(["", "vormittag", "nachmittag", "ganztags"])
        self.delivery_slot.setMaximumWidth(320)
        self.quantity = QSpinBox()
        self.quantity.setRange(0, 999)
        self.unit_price_eur = QLineEdit()
        self.deposit_eur = QLineEdit()
        self.deposit_eur.setPlaceholderText("z. B. 3,30")
        self.deposit_return_select = QComboBox()
        for label, cents in DEPOSIT_RETURN_PRESETS:
            self.deposit_return_select.addItem(label, cents)
        self.deposit_return_quantity = QSpinBox()
        self.deposit_return_quantity.setRange(1, 999)
        self.deposit_return_eur = QLineEdit()
        self.deposit_return_eur.setPlaceholderText("z. B. 4,80")
        self.order_lines_table = QTableWidget(0, len(ORDER_LINE_COLUMNS))
        self.order_lines_table.setHorizontalHeaderLabels(ORDER_LINE_COLUMNS)
        bind_table_height(self.order_lines_table, min_rows=4, max_rows=14)
        order_lines_header = self.order_lines_table.horizontalHeader()
        order_lines_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 74), (2, 92), (3, 92), (4, 108)):
            order_lines_header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.order_lines_table.setColumnWidth(column, width)
        self.order_lines_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.order_lines_table.verticalHeader().setVisible(False)
        self.deposit_returns_table = QTableWidget(0, len(DEPOSIT_RETURN_COLUMNS))
        self.deposit_returns_table.setHorizontalHeaderLabels(DEPOSIT_RETURN_COLUMNS)
        bind_table_height(self.deposit_returns_table, min_rows=2, max_rows=6)
        self.deposit_returns_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.deposit_returns_table.verticalHeader().setVisible(False)
        self.order_total_label = QLabel("Bestellsumme: 0,00 €")
        self.order_total_label.setObjectName("totalAmount")
        self.status_label = QLabel("Kunde suchen, letzte Mengen prüfen, Bestellung speichern.")
        self.status_label.setObjectName("muted")

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        header_actions = QWidget()
        header_actions_layout = QHBoxLayout(header_actions)
        header_actions_layout.setContentsMargins(0, 0, 0, 0)
        header_actions_layout.setSpacing(8)
        self.back_button = QPushButton("Zurück")
        self.back_button.setObjectName("secondaryActionButton")
        set_button_role(self.back_button, "quiet")
        self.help_button = QPushButton(ORDER_PANEL_ACTIONS["orderHelpButton"])
        self.help_button.setObjectName("helpButton")
        set_button_role(self.help_button, "quiet")
        header_actions_layout.addWidget(self.back_button)
        header_actions_layout.addWidget(self.help_button)
        layout.addWidget(
            PageHeader("Bestellung erfassen", "", header_actions)
        )

        self.refresh_data_button = self._button("refreshOrderDataButton")
        self.add_line_button = self._button("addOrderLineButton")
        self.remove_line_button = self._button("removeOrderLineButton")
        self.add_deposit_return_button = self._button("addDepositReturnButton")
        self.remove_deposit_return_button = self._button("removeDepositReturnButton")
        self.save_order_button = self._button("saveOrderButton")
        self.cancel_order_dialog_button = QPushButton("Eingabe zurücksetzen")
        set_button_role(self.cancel_order_dialog_button, "quiet")
        self.new_order_button = self._button("newOrderButton")
        self.copy_order_button = self._button("copyOrderButton")
        self.create_delivery_note_button = self._button("createDeliveryNoteFromOrderButton")
        self.create_delivery_note_button.setObjectName("primaryAction")
        self.create_invoice_button = self._button("createInvoiceFromOrderButton")
        self.create_invoice_button.setObjectName("secondaryAction")
        self.use_assortment_button = QPushButton("Aus Sortiment übernehmen")
        set_button_role(self.use_assortment_button, "secondary")
        set_equal_button_widths(
            (
                self.refresh_data_button,
                self.save_order_button,
                self.cancel_order_dialog_button,
                self.add_line_button,
                self.remove_line_button,
                self.add_deposit_return_button,
                self.remove_deposit_return_button,
                self.new_order_button,
                self.copy_order_button,
                self.create_delivery_note_button,
                self.create_invoice_button,
                self.use_assortment_button,
            ),
            190,
        )
        self.orders_table = QTableWidget(0, len(ORDER_COLUMNS))
        self.orders_table.setHorizontalHeaderLabels(ORDER_COLUMNS)
        self.orders_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.order_table_search = QLineEdit()

        self.order_dialog: QDialog | None = None
        self.order_editor_scroll: QScrollArea | None = None
        self.order_editor_widget = QWidget()
        self.order_editor_widget.setObjectName("orderEditorWorkspace")
        new_order_layout = QVBoxLayout(self.order_editor_widget)
        new_order_layout.setContentsMargins(0, 0, 0, 0)
        new_order_layout.setSpacing(14)

        customer_box, customer_layout = self._section(
            ORDER_PANEL_SECTIONS[0],
            "Oben stehen die Angaben, die beim Telefonat und für den Beleg wichtig sind.",
            tone="route",
        )
        mode_row = QHBoxLayout()
        mode_row.addWidget(self.order_mode_label)
        mode_row.addWidget(self.order_status_pill)
        mode_row.addStretch()
        customer_layout.addLayout(mode_row)
        customer_layout.addWidget(self.order_lock_banner)
        customer_layout.addWidget(self.linked_documents_label)
        customer_form = QFormLayout()
        configure_form_layout(customer_form)
        customer_form.addRow("Kunde", self.customer_select)
        order_number_row = QHBoxLayout()
        order_number_row.addWidget(self.order_number)
        order_number_row.addWidget(self.suggest_order_number_button)
        customer_form.addRow("Bestellnummer", order_number_row)
        customer_form.addRow("", self.order_number_hint)
        customer_form.addRow("Lieferdatum", self.delivery_date)
        customer_form.addRow("Zeitfenster", self.delivery_slot)
        customer_layout.addLayout(customer_form)
        customer_layout.addWidget(self.order_hint_band)
        customer_layout.addWidget(self.customer_summary)
        customer_actions = QHBoxLayout()
        customer_actions.addWidget(self.refresh_data_button)
        customer_actions.addWidget(self.cancel_order_dialog_button)
        customer_actions.addStretch()
        customer_layout.addLayout(customer_actions)
        new_order_layout.addWidget(customer_box)

        quantity_box, quantity_layout = self._section(
            "Mengenliste bearbeiten",
            "Alle bekannten Artikel stehen direkt in der Liste. In der Spalte Menge tragen Sie nur ein, was heute geliefert werden soll. 0 bleibt auf dem Beleg sichtbar.",
            tone="document",
        )
        quantity_hint = QLabel("Die Liste wird nach Kundenauswahl automatisch mit den letzten Artikeln gefüllt.")
        quantity_hint.setObjectName("sectionSubtitle")
        quantity_hint.setWordWrap(True)
        quantity_layout.addWidget(quantity_hint)
        quantity_layout.addWidget(self.assortment_table)
        quantity_layout.addWidget(self.order_lines_table)
        self.order_lines_empty_hint = QLabel(
            "Noch keine Artikel in der Liste. Unten mit „+ Artikel hinzufügen“ beginnen."
        )
        self.order_lines_empty_hint.setObjectName("sectionSubtitle")
        self.order_lines_empty_hint.setWordWrap(True)
        bind_empty_state_hint(self.order_lines_table, self.order_lines_empty_hint)
        quantity_layout.addWidget(self.order_lines_empty_hint)
        self.add_product_toggle = QPushButton("+ Artikel hinzufügen")
        set_button_role(self.add_product_toggle, "quiet")
        self.add_product_toggle.setObjectName("disclosureButton")
        self.add_product_toggle.setCheckable(True)
        self.add_product_toggle.setChecked(False)
        # Pfand-Rueckgabe wird bei der Bestellaufnahme selten gebraucht; geprueft
        # wird sie im Ruecklauf. Der Block ist deshalb zugeklappt und oeffnet sich
        # automatisch, sobald es tatsaechlich Rueckgaben gibt.
        self.deposit_return_toggle = QPushButton("+ Pfand zurück erfassen")
        set_button_role(self.deposit_return_toggle, "quiet")
        self.deposit_return_toggle.setObjectName("disclosureButton")
        self.deposit_return_toggle.setCheckable(True)
        self.deposit_return_toggle.setChecked(False)
        # Alle Positions-Knoepfe in einer Reihe unter der Tabelle; Entfernen rechts.
        self.position_actions_row = QHBoxLayout()
        self.position_actions_row.setSpacing(8)
        self.position_actions_row.addWidget(self.add_product_toggle)
        self.position_actions_row.addWidget(self.deposit_return_toggle)
        self.position_actions_row.addStretch()
        self.position_actions_row.addWidget(self.remove_line_button)
        quantity_layout.addLayout(self.position_actions_row)
        self.add_product_content = QWidget()
        self.add_product_content.setObjectName("disclosurePanel")
        self.add_product_content.setVisible(False)
        add_product_layout = QVBoxLayout(self.add_product_content)
        position_form = QFormLayout()
        configure_form_layout(position_form)
        position_form.addRow("Artikel", self.product_select)
        position_form.addRow("Menge", self.quantity)
        position_form.addRow("Preis €", self.unit_price_eur)
        position_form.addRow("Pfand je Einheit €", self.deposit_eur)
        add_product_layout.addLayout(position_form)
        position_actions = QHBoxLayout()
        position_actions.addWidget(self.add_line_button)
        position_actions.addStretch()
        add_product_layout.addLayout(position_actions)
        quantity_layout.addWidget(self.add_product_content)

        self.deposit_return_content = QWidget()
        self.deposit_return_content.setObjectName("disclosurePanel")
        self.deposit_return_content.setVisible(False)
        deposit_return_layout = QVBoxLayout(self.deposit_return_content)
        deposit_return_form = QFormLayout()
        configure_form_layout(deposit_return_form)
        deposit_return_form.addRow("Pfandart", self.deposit_return_select)
        # Nicht noch ein "Menge" direkt unter der Artikel-Eingabe (Bedienbarkeits-Test 2026-10-17, B7).
        deposit_return_form.addRow("Kisten zurück", self.deposit_return_quantity)
        deposit_return_form.addRow("Pfandwert €", self.deposit_return_eur)
        deposit_return_layout.addLayout(deposit_return_form)
        deposit_return_actions = QHBoxLayout()
        deposit_return_actions.addWidget(self.add_deposit_return_button)
        deposit_return_actions.addWidget(self.remove_deposit_return_button)
        deposit_return_actions.addStretch()
        deposit_return_layout.addLayout(deposit_return_actions)
        
        deposit_return_layout.addWidget(self.deposit_returns_table)
        quantity_layout.addWidget(self.deposit_return_content)
        total_bar = QWidget()
        total_bar.setObjectName("totalBar")
        total_bar.setMinimumHeight(58)
        total_layout = QHBoxLayout(total_bar)
        total_layout.setContentsMargins(16, 10, 16, 10)
        total_layout.addStretch()
        total_layout.addWidget(self.order_total_label)
        new_order_layout.addWidget(quantity_box)

        finish_box, finish_layout = self._section(
            "Abschluss",
            "Erst speichern. Danach ist der Lieferschein der normale nächste Schritt.",
            tone="cash",
        )
        self.order_next_step_label = QLabel("Nach dem Speichern kann direkt der Lieferschein erstellt werden.")
        self.order_next_step_label.setObjectName("sectionSubtitle")
        self.order_next_step_label.setWordWrap(True)
        finish_layout.addWidget(self.order_next_step_label)
        finish_layout.addWidget(total_bar)
        finish_actions = QHBoxLayout()
        finish_actions.addWidget(self.save_order_button)
        finish_actions.addWidget(self.create_delivery_note_button)
        finish_actions.addWidget(self.create_invoice_button)
        finish_actions.addWidget(self.copy_order_button)
        self.copy_order_button.setVisible(False)
        finish_actions.addStretch()
        finish_layout.addLayout(finish_actions)
        new_order_layout.addWidget(finish_box)
        layout.addWidget(self.order_editor_widget, 1)

        layout.addWidget(self.status_label)

        self.help_button.clicked.connect(self.show_help)
        self.back_button.clicked.connect(lambda _checked=False: self._request_back())
        self.back_button.setToolTip("Esc")
        self.save_order_button.setToolTip("Strg+S")
        # Telefonbestellung ohne Maus: Kunde -> Nummer -> Lieferdatum -> Zeitfenster -> Positionen -> Speichern.
        QWidget.setTabOrder(self.customer_select.search_input, self.order_number)
        QWidget.setTabOrder(self.order_number, self.delivery_date)
        QWidget.setTabOrder(self.delivery_date, self.delivery_slot)
        QWidget.setTabOrder(self.delivery_slot, self.order_lines_table)
        QWidget.setTabOrder(self.order_lines_table, self.save_order_button)
        self.refresh_data_button.clicked.connect(self.refresh_master_data)
        self.suggest_order_number_button.clicked.connect(self.apply_suggested_order_number)
        self.new_order_button.clicked.connect(self.open_new_order_dialog)
        self.cancel_order_dialog_button.clicked.connect(self.reset_order_form)
        self.copy_order_button.clicked.connect(self.copy_selected_order_as_new)
        self.create_delivery_note_button.clicked.connect(self.request_delivery_note_for_selected_order)
        self.create_invoice_button.clicked.connect(self.request_invoice_for_selected_order)
        self.use_assortment_button.clicked.connect(self.add_selected_assortment_item)
        self.add_line_button.clicked.connect(self.add_order_line)
        self.remove_line_button.clicked.connect(self.remove_selected_order_line)
        self.add_deposit_return_button.clicked.connect(self.add_deposit_return)
        self.remove_deposit_return_button.clicked.connect(self.remove_selected_deposit_return)
        self.save_order_button.clicked.connect(self.save_order)
        self.order_lines_table.itemChanged.connect(self.update_order_total)
        self.order_lines_table.itemChanged.connect(self._mark_price_override_on_edit)
        self.deposit_returns_table.itemChanged.connect(self.update_order_total)
        self.deposit_return_select.currentIndexChanged.connect(self.apply_selected_deposit_return)
        self.customer_select.selection_changed.connect(self.apply_selected_customer)
        self.add_product_toggle.toggled.connect(self.add_product_content.setVisible)
        self.deposit_return_toggle.toggled.connect(self.deposit_return_content.setVisible)
        self.add_product_toggle.clicked.connect(self._after_add_product_clicked)
        self.deposit_return_toggle.clicked.connect(self._after_deposit_return_clicked)
        self.product_select.selection_changed.connect(self.apply_selected_product)
        self.order_lines_table.customContextMenuRequested.connect(self.show_order_line_context_menu)
        self.refresh_master_data()
        self.apply_selected_deposit_return()
        self.update_document_action_state()

    def _button(self, object_name: str) -> QPushButton:
        button = QPushButton(ORDER_PANEL_ACTIONS[object_name])
        button.setObjectName(object_name)
        return set_button_role(button, ORDER_BUTTON_ROLES[object_name])

    def _guidance_box(self) -> QWidget:
        box = QWidget()
        box.setObjectName("guidanceBox")
        layout = QVBoxLayout(box)
        layout.setSpacing(8)

        title = QLabel("So erfassen Sie eine Bestellung")
        title.setObjectName("stepTitle")
        layout.addWidget(title)

        for index, step in enumerate(ORDER_GUIDANCE_STEPS, start=1):
            label = QLabel(f"{index}. {step}")
            label.setObjectName("stepText")
            layout.addWidget(label)

        return box

    def _section(self, title: str, subtitle: str = "", tone: str = "default", kicker: str = "") -> tuple[QWidget, QVBoxLayout]:
        # Abschnitte nur mit Titel - Erklaersaetze stehen in der "?"-Hilfe (Plan Q4.1).
        box = WorkspaceCard(title, "", tone=tone)
        return box, box.layout

    def show_help(self) -> None:
        QMessageBox.information(self, "Hilfe: Bestellung erfassen", ORDER_HELP_TEXT)

    def open_new_order_dialog(self) -> None:
        if not self.confirm_leave_order_form():
            return
        self.reset_order_form()
        self._prefill_order_number()
        self.open_order_dialog("Neue Bestellung")
        self.mark_order_form_clean()

    def open_new_order_for_customer(self, customer_id: int) -> None:
        if not self.confirm_leave_order_form():
            return
        self.reset_order_form()
        self._prefill_order_number()
        self.customer_select.select_value(customer_id)
        self.apply_selected_customer()
        self.order_mode_label.setText("Neue Bestellung für diesen Kunden")
        self.open_order_dialog("Neue Bestellung für diesen Kunden")
        self.prefill_order_lines_from_customer_assortment()
        self.mark_order_form_clean()

    def open_order_dialog(self, title: str = "Bestellung bearbeiten") -> None:
        self.order_mode_label.setText(title)
        self.status_label.setText(f"{title}: Angaben oben prüfen, Mengen erfassen und speichern.")

    def _restore_order_editor_parent(self) -> None:
        if self.order_editor_scroll is not None:
            self.order_editor_scroll.takeWidget()
            self.order_editor_scroll = None
        self.order_editor_widget.setParent(self)
        self.order_dialog = None

    def close_order_dialog(self) -> None:
        if self.order_dialog is not None:
            self.order_dialog.close()

    def close_order_dialog_after_success(self, order_number: str) -> None:
        self.close_order_dialog()
        self.update_document_action_state()
        self.status_label.setText(f"Bestellung {order_number} gespeichert. Lieferschein kann jetzt erstellt werden.")

    def confirm_instant_invoice(self) -> bool:
        answer = QMessageBox.question(
            self,
            "Sofort-Rechnung erstellen?",
            "Diese Rechnung überspringt den Rücklauf. Bitte nur fortfahren, wenn Mengen und Pfand-Rückgabe bereits final sind.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            self.status_label.setText("Sofort-Rechnung abgebrochen. Standardweg: Lieferschein erstellen.")
            return False
        return True

    def reset_order_form(self) -> None:
        self.current_order_id = None
        self.current_order_status = "geplant"
        self.current_invoice_number = None
        self.linked_documents_label.set_links(None, [])
        self.order_mode_label.setText("Neue Bestellung")
        self.order_number.clear()
        self.order_number_hint.set_suggestion(None)
        self.delivery_date.set_iso_date(date.today().isoformat())
        self.delivery_slot.setCurrentText("")
        self.order_lines_table.setRowCount(0)
        self.deposit_returns_table.setRowCount(0)
        self.deposit_return_quantity.setValue(1)
        self.deposit_return_eur.clear()
        self.apply_selected_deposit_return()
        self.update_order_total()
        self.status_label.setText("Neue Bestellung gestartet. Bitte Bestellnummer eintragen.")
        self.update_document_action_state()

    def confirm_documented_order_change(self) -> bool:
        if self.current_order_status == "geplant":
            return True
        answer = QMessageBox.question(
            self,
            "Bestellung wurde bereits verwendet",
            "Aus dieser Bestellung wurde bereits ein Lieferschein oder eine Rechnung erstellt. "
            "Wenn Sie die Bestellung ändern, bitte die Dateien danach neu erstellen. Fortfahren?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            self.status_label.setText("Änderung abgebrochen. Belege bleiben unverändert.")
            return False
        self.status_label.setText("Bestellung geändert. Dateien bitte neu erstellen.")
        return True

    def confirm_price_mismatch(
        self,
        product_name: str,
        excel_price_cents: int,
        central_price_cents: int,
        excel_deposit_cents: int = 0,
        central_deposit_cents: int = 0,
    ) -> bool:
        message = (
            f"Beim Artikel {product_name} weicht der Preis aus der Excel-Datei vom zentral gepflegten Preis ab.\n\n"
            f"Preis aus Excel: {self._format_euro_cents(excel_price_cents)}"
            f" | Pfand: {self._format_euro_cents(excel_deposit_cents)}\n"
            f"Zentral gepflegter Preis: {self._format_euro_cents(central_price_cents)}"
            f" | Pfand: {self._format_euro_cents(central_deposit_cents)}\n\n"
            "Ja = zentral gepflegten Preis übernehmen.\n"
            "Nein = Preis aus Excel für diesen Vorgang behalten."
        )
        answer = QMessageBox.question(
            self,
            "Preisabweichung gefunden",
            message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        return answer == QMessageBox.StandardButton.Yes

    def refresh_master_data(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        session = self.session_factory()
        try:
            fill_deposit_choices(self.deposit_return_select, get_deposit_stages(session))
            customers = list_active_customers(session)
            products = list_active_products(session)
        finally:
            session.close()

        self.customers_by_id = {customer.id: customer for customer in customers}
        self.customer_rows = customers
        self.products_by_id = {product.id: product for product in products}
        self.customer_select.set_items(customer_search_items(customers))
        self.refresh_product_picker_items()
        self.apply_selected_customer()
        self.status_label.setText(f"{len(customers)} Kunden und {len(products)} Artikel geladen.")

    def refresh_product_picker_items(self) -> None:
        recommended_rows = [
            row
            for row in self.assortment_rows_by_row.values()
            if row.product_id is not None and row.product_id in self.products_by_id
        ]
        recommended_ids = {row.product_id for row in recommended_rows}
        items = []
        for row in recommended_rows:
            product_name = row.product_name or row.source_product_name
            detail = f"Letzte Menge {row.last_quantity} | {self._format_euro_cents(row.current_price_cents)}"
            items.append((product_name, row.product_id, detail, "Empfohlen für diesen Kunden"))
        for product in sorted(self.products_by_id.values(), key=lambda product: product.name.casefold()):
            if product.id in recommended_ids:
                continue
            items.append(
                (
                    product.name,
                    product.id,
                    " | ".join(
                        value
                        for value in (
                            product.article_number or "",
                            product.unit,
                            euro(product.standard_price_cents),
                        )
                        if value
                    ),
                    "Alle Artikel" if recommended_rows else "",
                )
            )
        self.product_select.set_items(items)
        if recommended_rows:
            self.product_select.help_label.setText("Oben: Empfehlungen dieses Kunden. Darunter: alle weiteren Artikel.")

    def apply_selected_customer(self) -> None:
        customer_id = self.customer_select.current_value()
        customer = self.customers_by_id.get(customer_id)
        if customer is None:
            self.customer_summary.setText("Noch kein Kunde ausgewählt.")
            self.order_hint_band.setVisible(False)
            self.show_customer_assortment([])
            return
        hint = (getattr(customer, "order_hint", None) or "").strip()
        self.order_hint_band.setText(f"Hinweis: {hint}")
        self.order_hint_band.setVisible(bool(hint))
        details = [
            f"Adresse: {customer.address or 'nicht gepflegt'}",
            f"Hinweis: {customer.delivery_notes or 'kein Lieferhinweis'}",
        ]
        self.customer_summary.setText(" | ".join(details))
        self.refresh_customer_assortment(customer.id)
        if self.current_order_id is None and self.order_lines_table.rowCount() == 0:
            self.prefill_order_lines_from_customer_assortment()

    def refresh_customer_assortment(self, customer_id: int) -> None:
        if self.session_factory is None:
            self.show_customer_assortment([])
            return
        session = self.session_factory()
        try:
            rows = list_customer_assortment(session, customer_id)
        finally:
            session.close()
        self.show_customer_assortment(rows)

    def show_customer_assortment(self, rows: list) -> None:
        self.assortment_rows_by_row = {}
        self.assortment_table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            self.assortment_rows_by_row[row_index] = row
            hint = ""
            if row.product_id is None:
                hint = "Artikel prüfen"
            elif row.price_differs_from_central:
                hint = "Preis prüfen"
            values = (
                row.product_name or row.source_product_name,
                str(row.last_quantity),
                self._format_euro_cents(row.current_price_cents),
                self._format_euro_cents(row.excel_price_cents),
                hint,
            )
            for column, value in enumerate(values):
                self.assortment_table.setItem(row_index, column, QTableWidgetItem(value))
        self.refresh_product_picker_items()

    def prefill_order_lines_from_customer_assortment(self) -> None:
        self.order_lines_table.setRowCount(0)
        added_count = 0
        skipped_count = 0
        skipped_price_count = 0
        for row in self.assortment_rows_by_row.values():
            if row.product_id is None:
                skipped_count += 1
                continue
            if row.price_differs_from_central and row.price_decision == "offen":
                skipped_price_count += 1
                continue
            self._append_order_line_to_table(
                row.product_name or row.source_product_name,
                row.last_quantity,
                row.current_price_cents,
                row.current_deposit_cents,
                row.product_id,
                price_is_override=self._row_uses_special_price(row),
            )
            added_count += 1
        self.update_order_total()
        if added_count:
            message = f"{added_count} Positionen aus den letzten Mengen übernommen."
            if skipped_count:
                message += " Ungeklärte Artikel wurden ausgelassen."
            if skipped_price_count:
                message += " Preisabweichungen wurden ausgelassen."
            self.status_label.setText(message)
        else:
            self.prefill_order_lines_from_latest_order()

    def _row_uses_special_price(self, row) -> bool:
        """Erkennt eine bewusst abweichende Preisvereinbarung in einer Vorschlagszeile.

        Zwei Quellen gelten als dokumentierte Ausnahme: eine fruehere Bestellposition,
        die bereits als Sonderpreis gespeichert war, und eine Prueflisten-Entscheidung
        zugunsten des Excel-Preises.
        """
        if getattr(row, "price_is_override", False):
            return True
        return getattr(row, "price_decision", "") == "excel_preis"

    def prefill_order_lines_from_latest_order(self) -> None:
        customer_id = self.customer_select.current_value()
        if customer_id is None or self.session_factory is None:
            self.status_label.setText("Keine letzten Mengen zum Übernehmen gefunden. Bitte Positionen manuell erfassen.")
            return
        session = self.session_factory()
        try:
            latest_order = latest_order_for_customer(session, int(customer_id))
            if latest_order is None:
                self.status_label.setText("Keine letzten Mengen zum Übernehmen gefunden. Bitte Positionen manuell erfassen.")
                return
            self.show_previous_order_suggestions(latest_order.lines)
            for line in latest_order.lines:
                # Nicht den alten Preis uebernehmen: Sonst wandern veraltete
                # Preise aus frueheren Bestellungen in die neue Rechnung.
                self._append_order_line_to_table(
                    line.product_name,
                    line.quantity,
                    resolve_line_unit_price(line),
                    line.deposit_cents,
                    line.product_id,
                    price_is_override=line.price_is_override,
                )
        finally:
            session.close()
        if self.order_lines_table.rowCount():
            self.status_label.setText("Positionen aus letzter Bestellung übernommen.")
        else:
            self.status_label.setText("Letzte Bestellung hatte keine Mengen. Bitte Positionen manuell erfassen.")

    def show_previous_order_suggestions(self, lines: list) -> None:
        rows = [
            PreviousOrderSuggestionRow(
                product_id=line.product_id,
                source_product_name=line.product_name,
                product_name=line.product_name,
                last_quantity=line.quantity,
                excel_price_cents=line.unit_price_cents,
                excel_deposit_cents=line.deposit_cents,
                current_price_cents=resolve_line_unit_price(line),
                current_deposit_cents=line.deposit_cents,
                price_differs_from_central=resolve_line_unit_price(line) != line.unit_price_cents,
                price_is_override=line.price_is_override,
            )
            for line in lines
        ]
        self.show_customer_assortment(rows)

    def add_selected_assortment_item(self) -> None:
        row = self.assortment_rows_by_row.get(self.assortment_table.currentRow())
        if row is None:
            self.status_label.setText("Bitte zuerst einen Artikel aus dem Kundensortiment auswählen.")
            return
        if row.product_id is None:
            self.status_label.setText("Artikel ist noch nicht sicher zugeordnet. Bitte zuerst in der Prüfliste klären.")
            return
        unit_price_cents = row.current_price_cents
        deposit_cents = row.current_deposit_cents
        price_is_override = False
        if row.price_differs_from_central and row.price_decision == "offen":
            use_central_price = self.confirm_price_mismatch(
                row.product_name or row.source_product_name,
                row.excel_price_cents,
                row.current_price_cents,
                row.excel_deposit_cents,
                row.current_deposit_cents,
            )
            if not use_central_price:
                unit_price_cents = row.excel_price_cents
                deposit_cents = row.excel_deposit_cents
                price_is_override = True
        self._append_order_line_to_table(
            row.product_name or row.source_product_name,
            row.last_quantity if row.last_quantity > 0 else self.quantity.value(),
            unit_price_cents,
            deposit_cents,
            row.product_id,
            price_is_override=price_is_override,
        )
        self.status_label.setText("Position aus Kundensortiment übernommen.")

    def apply_selected_product(self) -> None:
        product_id = self.product_select.current_value()
        if product_id is None:
            return
        product = self.products_by_id.get(product_id)
        if product is None:
            return
        self.unit_price_eur.setText(f"{product.standard_price_cents / 100:.2f}".replace(".", ","))
        self.deposit_eur.setText(f"{product.default_deposit_cents / 100:.2f}".replace(".", ","))

    def add_order_line(self) -> None:
        product_id = self.product_select.current_value()
        product = self.products_by_id.get(product_id)
        if product is None:
            self.status_label.setText("Bitte zuerst einen Artikel auswählen.")
            return
        if self.quantity.value() <= 0:
            # Bedienbarkeits-Test 2026-10-17, A5: Position mit Menge 0 rutschte still durch.
            self.status_label.setText("Position nicht hinzugefügt: Bitte eine Menge eintragen.")
            report(self, f"Bitte bei „{product.name}“ eine Menge eintragen.", "warning")
            self.quantity.setFocus()
            self.quantity.selectAll()
            return
        try:
            # Leeres Preisfeld heisst: zentraler Preis bzw. Standardpfand.
            unit_price_text = self.unit_price_eur.text().strip()
            deposit_text = self.deposit_eur.text().strip()
            unit_price_cents = (
                self._parse_euro_cents(unit_price_text) if unit_price_text else product.standard_price_cents
            )
            deposit_cents = self._parse_euro_cents(deposit_text) if deposit_text else product.default_deposit_cents
        except ValueError as error:
            self.status_label.setText(f"Position nicht hinzugefügt: {error}")
            QMessageBox.warning(self, "Betrag prüfen", str(error))
            return
        price_is_override = False
        if unit_price_cents != product.standard_price_cents or deposit_cents != product.default_deposit_cents:
            use_central_price = self.confirm_price_mismatch(
                product.name,
                unit_price_cents,
                product.standard_price_cents,
                deposit_cents,
                product.default_deposit_cents,
            )
            if use_central_price:
                unit_price_cents = product.standard_price_cents
                deposit_cents = product.default_deposit_cents
                self.unit_price_eur.setText(f"{unit_price_cents / 100:.2f}".replace(".", ","))
                self.deposit_eur.setText(f"{deposit_cents / 100:.2f}".replace(".", ","))
            else:
                price_is_override = unit_price_cents != product.standard_price_cents
        self._append_order_line_to_table(
            product.name,
            self.quantity.value(),
            unit_price_cents,
            deposit_cents,
            product.id,
            price_is_override=price_is_override,
        )
        self.product_select.clear_selection("Nächsten Artikel aus der Liste anklicken.")
        self.quantity.setValue(0)
        self.unit_price_eur.clear()
        self.deposit_eur.clear()
        self.status_label.setText("Position hinzugefügt. Weitere Positionen erfassen oder Bestellung speichern.")

    def apply_suggested_order_number(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        session = self.session_factory()
        try:
            suggestion = suggest_order_number(session, fallback_date=self.delivery_date.iso_date() or None)
        finally:
            session.close()
        self.order_number_hint.set_suggestion(suggestion)
        self.order_number.setText(suggestion)
        self.status_label.setText(f"Vorschlag übernommen: {suggestion}. Die Nummer kann frei geändert werden.")

    def _prefill_order_number(self) -> None:
        """Neue Bestellung startet mit Nummernvorschlag; frei ueberschreibbar (UX-Leitlinie 3)."""
        if self.session_factory is None or self.order_number.text().strip():
            return
        session = self.session_factory()
        try:
            suggestion = suggest_order_number(session, fallback_date=self.delivery_date.iso_date() or None)
        except Exception:
            return
        finally:
            session.close()
        self.order_number_hint.set_suggestion(suggestion)
        self.order_number.setText(suggestion)

    def add_deposit_return(self) -> None:
        name = self.deposit_return_select.currentText().strip()
        if not name:
            self.status_label.setText("Bitte eine Pfandart für die Rückgabe eintragen.")
            return
        deposit_cents = self._parse_euro_cents_or_zero(self.deposit_return_eur.text())
        if deposit_cents <= 0:
            self.status_label.setText("Bitte einen Pfandwert größer 0 eintragen.")
            return
        self._append_deposit_return_to_table(
            name,
            self.deposit_return_quantity.value(),
            deposit_cents,
        )
        self.status_label.setText("Pfandrückgabe hinzugefügt.")

    def apply_selected_deposit_return(self) -> None:
        cents = self.deposit_return_select.currentData()
        if cents is None:
            return
        self.deposit_return_eur.setText(f"{int(cents) / 100:.2f}".replace(".", ","))

    def remove_selected_order_line(self) -> None:
        row = self.order_lines_table.currentRow()
        if row >= 0:
            self.order_lines_table.removeRow(row)
            self.update_order_total()

    def remove_selected_deposit_return(self) -> None:
        row = self.deposit_returns_table.currentRow()
        if row >= 0:
            self.deposit_returns_table.removeRow(row)
            self.update_order_total()

    def save_order(self) -> None:
        if self.session_factory is None:
            self.warn_invalid_order_save("Keine Datenbankverbindung vorhanden.")
            return
        customer_id = self.customer_select.current_value()
        if customer_id is None:
            self.warn_invalid_order_save("Bitte zuerst einen Kunden auswählen.")
            return
        if not self.order_number.text().strip():
            self.warn_invalid_order_save("Bitte eine Bestellnummer eintragen.")
            return
        problems = self._invalid_table_rows()
        if problems:
            self.warn_invalid_order_save(
                "Diese Zeilen können so nicht gespeichert werden:\n\n"
                + "\n".join(f"• {problem}" for problem in problems)
                + "\n\nBitte korrigieren oder die Zeile entfernen."
            )
            return
        order_lines = self._order_lines_from_table()
        if not order_lines:
            self.warn_invalid_order_save("Bitte mindestens eine Position hinzufügen.")
            return
        if self.current_order_id is not None and not self.confirm_documented_order_change():
            return

        session = self.session_factory()
        try:
            payload = OrderCreate(
                order_number=self.order_number.text().strip(),
                customer_id=customer_id,
                order_date=self.delivery_date.iso_date() or "ohne-datum",
                delivery_date=self.delivery_date.iso_date() or "ohne-datum",
                delivery_slot=self.delivery_slot.currentText() or None,
                lines=order_lines,
                deposit_returns=self._deposit_returns_from_table(),
            )
            warnings = [
                *validate_order_before_save(session, payload, exclude_order_id=self.current_order_id),
                *validate_deposit_returns(payload, get_deposit_stages(session)),
            ]
            if warnings and not self.confirm_automation_warnings(warnings):
                self.status_label.setText("Speichern abgebrochen. Hinweise bitte prüfen.")
                return
            if self.current_order_id is None:
                order = create_order(session, payload)
                report(self, f"Bestellung {order.order_number} gespeichert.")
            else:
                order = update_order(session, self.current_order_id, payload)
                report(self, f"Bestellung {order.order_number} gespeichert.")
            self.current_order_id = order.id
            self.current_order_status = order.status
            self.order_mode_label.setText(f"Bestellung bearbeiten: {order.order_number}")
            self.close_order_dialog_after_success(order.order_number)
            self.mark_order_form_clean()
            # Nach dem Speichern zeigt die Bestellkarte die naechsten Schritte (Lieferschein,
            # Rechnung) als Aktionsleiste - kein Popup mehr, das man wegklicken muss.
            self.order_saved.emit(order.id)
        except Exception as error:
            self.status_label.setText(f"Bestellung konnte nicht gespeichert werden: {error}")
            QMessageBox.warning(
                self,
                "Bestellung nicht gespeichert",
                f"Die Bestellung konnte nicht gespeichert werden.\n\nGrund: {error}",
            )
        finally:
            session.close()

    def confirm_automation_warnings(self, warnings) -> bool:
        grouped = {
            "Blocker": [warning for warning in warnings if getattr(warning, "severity", "") == "error"],
            "Warnungen": [warning for warning in warnings if getattr(warning, "severity", "warning") == "warning"],
            "Hinweise": [
                warning
                for warning in warnings
                if getattr(warning, "severity", "") not in {"error", "warning"}
            ],
        }
        message = "Prüfung vor dem Speichern:\n\n"
        for title, entries in grouped.items():
            if not entries:
                continue
            message += f"{title}:\n"
            message += "\n".join(f"- {warning.message}" for warning in entries)
            message += "\n\n"
        message += "\n\nTrotzdem speichern?"
        answer = QMessageBox.question(
            self,
            "Bestellung prüfen",
            message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def warn_invalid_order_save(self, message: str) -> None:
        self.status_label.setText(message)
        QMessageBox.warning(self, "Bestellung noch nicht gespeichert", message)

    def refresh_orders(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        session = self.session_factory()
        try:
            self.show_orders(list_active_orders(session))
        finally:
            session.close()

    def show_orders(self, orders: list) -> None:
        self.order_ids_by_row = {}
        self.orders_table.setRowCount(len(orders))
        for row, order in enumerate(orders):
            self.order_ids_by_row[row] = order.id
            values = (
                order.order_number,
                order.customer.name,
                to_display_date(order.delivery_date),
                order.delivery_slot or "",
                status_regeln.anzeige(order.status),
            )
            for column, value in enumerate(values):
                self.orders_table.setItem(row, column, QTableWidgetItem(value))
        self.apply_order_table_search()
        self._select_order_row(self.current_order_id)
        self.status_label.setText(f"{len(orders)} Bestellungen geladen.")

    def apply_order_table_search(self) -> None:
        query = self.order_table_search.text().strip().lower()
        for row in range(self.orders_table.rowCount()):
            self.orders_table.setRowHidden(row, not self._row_matches_query(self.orders_table, row, query))

    def _row_matches_query(self, table: QTableWidget, row: int, query: str) -> bool:
        if not query:
            return True
        for column in range(table.columnCount()):
            item = table.item(row, column)
            if item is not None and query in item.text().lower():
                return True
        return False

    def load_selected_order_id(self) -> None:
        row = self.orders_table.currentRow()
        self.current_order_id = self.order_ids_by_row.get(row)
        if self.current_order_id is None or self.session_factory is None:
            return
        self.load_order_by_id(self.current_order_id)

    def load_order_by_id(self, order_id: int) -> None:
        if self.session_factory is None:
            return
        if order_id != self.current_order_id and not self.confirm_leave_order_form():
            return
        session = self.session_factory()
        try:
            order = get_order(session, order_id)
            self.current_order_id = order.id
            self.current_invoice_number = latest_order_document_number(session, order.id, "Rechnung")
            self.linked_documents_label.set_links(order.order_number, linked_documents(session, order.id))
            self.populate_order_form(order)
            self.open_order_dialog(f"Bestellung bearbeiten: {order.order_number}")
            self.status_label.setText("Bestellung geladen. Positionen anpassen und Bestellung speichern.")
        finally:
            session.close()

    def _order_form_signature(self) -> tuple:
        def table_rows(table) -> tuple:
            return tuple(
                tuple(table.item(row, column).text() if table.item(row, column) else "" for column in range(4))
                for row in range(table.rowCount())
            )

        return (
            self.order_number.text().strip(),
            self.customer_select.current_value(),
            self.delivery_date.iso_date(),
            self.delivery_slot.currentText(),
            table_rows(self.order_lines_table),
            table_rows(self.deposit_returns_table),
        )

    def mark_order_form_clean(self) -> None:
        self._clean_order_signature = self._order_form_signature()

    def has_unsaved_order_changes(self) -> bool:
        baseline = getattr(self, "_clean_order_signature", None)
        if baseline is None:
            return False
        return self._order_form_signature() != baseline

    def confirm_leave_order_form(self) -> bool:
        """Vor Neu/Laden/Zurueck: eine halb erfasste Bestellung nicht still verwerfen."""
        if not self.has_unsaved_order_changes():
            return True
        number = self.order_number.text().strip()
        choice = self.ask_unsaved_changes(f"Bestellung {number}" if number else "der neuen Bestellung")
        if choice == "save":
            self.save_order()
            return not self.has_unsaved_order_changes()
        if choice == "discard":
            self._clean_order_signature = None
            return True
        return False

    def ask_unsaved_changes(self, subject: str) -> str:
        return ask_unsaved_changes(self, subject)

    def _request_back(self) -> None:
        if self.confirm_leave_order_form():
            self.back_requested.emit()

    def populate_order_form(self, order) -> None:
        self.order_mode_label.setText(f"Bestellung bearbeiten: {order.order_number}")
        self.current_order_status = order.status
        self.order_number.setText(order.order_number)
        self.customer_select.select_value(order.customer_id)
        self.delivery_date.set_iso_date(order.delivery_date)
        self.delivery_slot.setCurrentText(order.delivery_slot or "")
        self.order_lines_table.setRowCount(0)
        self.deposit_returns_table.setRowCount(0)
        for line in order.lines:
            # Zeigt den Preis, der beim Beleg tatsaechlich gilt.
            self._append_order_line_to_table(
                line.product_name,
                line.quantity,
                resolve_line_unit_price(line),
                line.deposit_cents,
                line.product_id,
                price_is_override=line.price_is_override,
            )
        for deposit_return in order.deposit_returns:
            self._append_deposit_return_to_table(
                deposit_return.name,
                deposit_return.quantity,
                deposit_return.deposit_cents,
            )
        self.update_document_action_state()
        self.mark_order_form_clean()

    def start_copy_of(self, order_id: int) -> None:
        """Bestellkarte -> "Als neue Bestellung kopieren"."""
        self.load_order_by_id(order_id)
        if self.current_order_id == order_id:
            self.copy_selected_order_as_new()

    def copy_selected_order_as_new(self) -> None:
        selected_order_id = self._selected_order_id()
        if selected_order_id is not None and selected_order_id != self.current_order_id:
            self.load_order_by_id(selected_order_id)
        if self.current_order_id is None:
            self.status_label.setText("Bitte zuerst eine frühere Bestellung im Kundenbereich öffnen.")
            return
        original_number = self.order_number.text().strip()
        self.current_order_id = None
        self.current_order_status = "geplant"
        self.current_invoice_number = None
        self.linked_documents_label.set_links(None, [])
        self.update_document_action_state()
        self.order_mode_label.setText(f"Kopie aus Bestellung {original_number}")
        self.order_number.clear()
        self.delivery_date.set_iso_date(date.today().isoformat())
        self._prefill_order_number()
        self.open_order_dialog(f"Bestellung aus {original_number} kopieren")
        self.mark_order_form_clean()
        self.status_label.setText("Bestellung kopiert. Bitte neue Bestellnummer und Datum prüfen.")

    def request_delivery_note_for_selected_order(self) -> None:
        order_id = self._selected_or_loaded_order_id()
        if order_id is None:
            self.status_label.setText("Bitte zuerst die Bestellung speichern.")
            return
        self.delivery_note_requested.emit(order_id)

    def request_invoice_for_selected_order(self) -> None:
        order_id = self._selected_or_loaded_order_id()
        if order_id is None:
            self.status_label.setText("Bitte zuerst die Bestellung speichern.")
            return
        if self.current_order_status != status_regeln.LIEFERSCHEIN_RAUS and not self.confirm_instant_invoice():
            return
        self.invoice_requested.emit(order_id)

    def update_document_action_state(self) -> None:
        has_saved_order = self.current_order_id is not None
        status = self.current_order_status if has_saved_order else status_regeln.GEPLANT
        for button, action in (
            (self.create_delivery_note_button, status_regeln.LIEFERSCHEIN_ERSTELLEN),
            (self.create_invoice_button, status_regeln.RECHNUNG_ERSTELLEN),
        ):
            allowed = has_saved_order and status_regeln.ist_erlaubt(status, action)
            button.setEnabled(allowed)
            button.setToolTip(status_regeln.sperrgrund(status, action) or "" if has_saved_order else "")
        self._apply_edit_lock(has_saved_order and not status_regeln.ist_erlaubt(status, status_regeln.BEARBEITEN))
        self.order_status_pill.setVisible(has_saved_order)
        self.order_status_pill.set_status(status_regeln.anzeige(status), status_regeln.ton(status))
        if not has_saved_order:
            self.order_next_step_label.setText("Nach dem Speichern kann direkt der Lieferschein erstellt werden.")
        elif status == status_regeln.LIEFERSCHEIN_RAUS:
            self.order_next_step_label.setText(
                "Lieferschein ist erstellt. Nach dem Rücklauf die Rechnung erstellen."
            )
        elif status_regeln.ist_erlaubt(status, status_regeln.BEARBEITEN):
            self.order_next_step_label.setText("Bestellung ist gespeichert. Der nächste normale Schritt ist der Lieferschein.")
        else:
            self.order_next_step_label.setText("Diese Bestellung ist abgeschlossen.")

    def _open_linked_document(self, pdf_path: str) -> None:
        path = Path(pdf_path)
        if not path.exists():
            self.status_label.setText(f"Die PDF-Datei wurde nicht gefunden: {path.name}")
            return
        if not open_in_file_manager(path):
            self.status_label.setText(f"Die PDF-Datei konnte nicht geöffnet werden: {path.name}")

    def _apply_edit_lock(self, locked: bool) -> None:
        """Berechnete Bestellungen nur ansehen: sonst laufen Bestellung und Rechnung auseinander."""
        for widget in (
            self.order_number,
            self.suggest_order_number_button,
            self.customer_select,
            self.delivery_date,
            self.delivery_slot,
            self.save_order_button,
            self.add_line_button,
            self.remove_line_button,
            self.add_deposit_return_button,
            self.remove_deposit_return_button,
            self.add_product_toggle,
            self.deposit_return_toggle,
            self.use_assortment_button,
            self.cancel_order_dialog_button,
        ):
            widget.setEnabled(not locked)
        for table in (self.order_lines_table, self.deposit_returns_table):
            if table.property("unlockedEditTriggers") is None:
                table.setProperty("unlockedEditTriggers", table.editTriggers())
            table.setEditTriggers(
                QAbstractItemView.EditTrigger.NoEditTriggers if locked else table.property("unlockedEditTriggers")
            )
        self.save_order_button.setToolTip(
            status_regeln.sperrgrund(self.current_order_status, status_regeln.BEARBEITEN) or "" if locked else ""
        )
        self.copy_order_button.setVisible(locked)
        self.order_lock_banner.setVisible(locked)
        if locked:
            invoice = f" mit Rechnung {self.current_invoice_number}" if self.current_invoice_number else ""
            self.order_lock_banner.setText(
                f"{status_regeln.anzeige(self.current_order_status)}{invoice}. "
                "Die Bestellung kann nur noch angesehen werden. Änderungen nur über Stornierung der Rechnung; "
                "für eine neue Lieferung „Als neue Bestellung kopieren“."
            )

    def archive_selected_order(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        if self.current_order_id is None:
            self.current_order_id = self._selected_order_id()
        if self.current_order_id is None:
            self.status_label.setText("Bitte zuerst eine Bestellung auswählen.")
            return

        session = self.session_factory()
        try:
            target = get_order(session, self.current_order_id)
            if not self.confirm_archive_order(target.order_number, target.customer.name, target.status):
                self.status_label.setText("Archivieren abgebrochen.")
                return
            order = archive_order(session, self.current_order_id)
            self.current_order_id = None
            self.show_orders(list_active_orders(session))
            report(self, f"Bestellung archiviert: {order.order_number}")
            self.update_document_action_state()
        finally:
            session.close()

    def confirm_archive_order(self, order_number: str, customer_name: str, status: str) -> bool:
        text = (
            f"Bestellung {order_number} ({customer_name}, {status_regeln.anzeige(status)}) archivieren?\n\n"
            "Sie verschwindet aus den offenen Listen."
        )
        if status == status_regeln.LIEFERSCHEIN_RAUS:
            text += "\n\nAchtung: Der Rücklauf ist noch nicht abgerechnet."
        answer = QMessageBox.question(
            self,
            "Bestellung archivieren?",
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def show_order_context_menu(self, position) -> None:
        if self.orders_table.currentRow() < 0:
            return
        menu = QMenu(self)
        open_action = menu.addAction(ORDER_CONTEXT_ACTIONS["open"])
        copy_action = menu.addAction(ORDER_CONTEXT_ACTIONS["copy"])
        delivery_note_action = menu.addAction(ORDER_CONTEXT_ACTIONS["create_delivery_note"])
        invoice_action = menu.addAction(ORDER_CONTEXT_ACTIONS["create_invoice"])
        archive_action = menu.addAction(ORDER_CONTEXT_ACTIONS["archive"])
        selected = menu.exec(self.orders_table.viewport().mapToGlobal(position))
        if selected == open_action:
            self.load_selected_order_id()
        elif selected == copy_action:
            self.load_selected_order_id()
            self.copy_selected_order_as_new()
        elif selected == delivery_note_action:
            self.request_delivery_note_for_selected_order()
        elif selected == invoice_action:
            self.request_invoice_for_selected_order()
        elif selected == archive_action:
            self.current_order_id = self._selected_order_id()
            self.archive_selected_order()

    def show_order_line_context_menu(self, position) -> None:
        clicked_row = self.order_lines_table.indexAt(position).row()
        if clicked_row >= 0:
            self.order_lines_table.setCurrentCell(clicked_row, 0)
        if self.order_lines_table.currentRow() < 0:
            return
        menu = QMenu(self)
        copy_action = menu.addAction("Position in neue Bestellung übernehmen")
        remove_action = menu.addAction("Position entfernen")
        selected = menu.exec(self.order_lines_table.viewport().mapToGlobal(position))
        if selected == copy_action:
            self.copy_selected_order_line()
        elif selected == remove_action:
            self.remove_selected_order_line()

    def copy_selected_order_line(self) -> None:
        row = self.order_lines_table.currentRow()
        if row < 0:
            self.status_label.setText("Bitte zuerst eine Position auswählen.")
            return
        product_item = self.order_lines_table.item(row, 0)
        quantity_item = self.order_lines_table.item(row, 1)
        price_item = self.order_lines_table.item(row, 2)
        deposit_item = self.order_lines_table.item(row, 3)
        if product_item is None:
            self.status_label.setText("Diese Position kann nicht übernommen werden.")
            return
        product_name = product_item.text().strip()
        product_id = product_item.data(Qt.ItemDataRole.UserRole) or self._product_id_for_name(product_name)
        try:
            quantity = int(quantity_item.text()) if quantity_item is not None else 0
        except ValueError:
            quantity = 0
        self._append_order_line_to_table(
            product_name,
            quantity,
            self._parse_euro_cents_or_zero(price_item.text() if price_item is not None else "0"),
            self._parse_euro_cents_or_zero(deposit_item.text() if deposit_item is not None else "0"),
            product_id,
        )
        self.status_label.setText("Position in die neue Bestellung übernommen. Menge kann angepasst werden.")

    def _selected_order_id(self) -> int | None:
        row = self.orders_table.currentRow()
        return self.order_ids_by_row.get(row)

    def _select_order_row(self, order_id: int | None) -> None:
        if order_id is None:
            return
        for row, candidate_order_id in self.order_ids_by_row.items():
            if candidate_order_id == order_id and not self.orders_table.isRowHidden(row):
                self.orders_table.setCurrentCell(row, 0)
                item = self.orders_table.item(row, 0)
                if item is not None:
                    self.orders_table.scrollToItem(item)
                return

    def _selected_or_loaded_order_id(self) -> int | None:
        return self._selected_order_id() or self.current_order_id

    def _invalid_table_rows(self) -> list[str]:
        """Zeilen, die beim Speichern sonst still wegfallen oder abbrechen wuerden."""
        problems = []
        for row in range(self.order_lines_table.rowCount()):
            product_item = self.order_lines_table.item(row, 0)
            name = product_item.text().strip() if product_item is not None else ""
            label = name or f"Zeile {row + 1}"
            if not name:
                problems.append(f"{label}: kein Artikel eingetragen.")
                continue
            if (product_item.data(Qt.ItemDataRole.UserRole) or self._product_id_for_name(name)) is None:
                problems.append(f"{label}: Artikel ist nicht in der Artikelliste. Bitte neu auswählen.")
            quantity_item = self.order_lines_table.item(row, 1)
            if quantity_item is not None and not self._is_quantity(quantity_item.text(), allow_zero=True):
                problems.append(f"{label}: Menge \"{quantity_item.text()}\" ist keine ganze Zahl.")
            for column, field in ((2, "Preis"), (3, "Pfand")):
                item = self.order_lines_table.item(row, column)
                try:
                    self._parse_euro_cents(item.text() if item is not None else "")
                except ValueError:
                    problems.append(f"{label}: {field} \"{item.text()}\" ist kein gültiger Betrag.")
        for row in range(self.deposit_returns_table.rowCount()):
            name_item = self.deposit_returns_table.item(row, 0)
            if name_item is None or not name_item.text().strip():
                continue
            label = f"Pfand zurück {name_item.text().strip()}"
            quantity_item = self.deposit_returns_table.item(row, 1)
            if quantity_item is not None and not self._is_quantity(quantity_item.text(), allow_zero=False):
                problems.append(f"{label}: Menge \"{quantity_item.text()}\" muss eine ganze Zahl größer 0 sein.")
            deposit_item = self.deposit_returns_table.item(row, 2)
            try:
                self._parse_euro_cents(deposit_item.text() if deposit_item is not None else "")
            except ValueError:
                problems.append(f"{label}: Pfand \"{deposit_item.text()}\" ist kein gültiger Betrag.")
        return problems

    @staticmethod
    def _is_quantity(text: str, *, allow_zero: bool) -> bool:
        value = text.strip()
        if not value.isdigit():
            return False
        return allow_zero or int(value) > 0

    def _order_lines_from_table(self) -> list[OrderLineCreate]:
        order_lines = []
        for row in range(self.order_lines_table.rowCount()):
            product_item = self.order_lines_table.item(row, 0)
            quantity_item = self.order_lines_table.item(row, 1)
            price_item = self.order_lines_table.item(row, 2)
            deposit_item = self.order_lines_table.item(row, 3)
            if product_item is None:
                continue
            product_id = product_item.data(Qt.ItemDataRole.UserRole) or self._product_id_for_name(product_item.text())
            if product_id is None:
                continue
            order_lines.append(
                OrderLineCreate(
                    product_id=product_id,
                    quantity=int(quantity_item.text()) if quantity_item is not None else 1,
                    unit_price_cents=self._parse_euro_cents(price_item.text() if price_item is not None else "0"),
                    deposit_cents=self._parse_euro_cents(deposit_item.text() if deposit_item is not None else "0"),
                    price_is_override=self._row_price_is_override(row),
                )
            )
        return order_lines

    def _deposit_returns_from_table(self) -> list[DepositReturnCreate]:
        deposit_returns = []
        for row in range(self.deposit_returns_table.rowCount()):
            name_item = self.deposit_returns_table.item(row, 0)
            quantity_item = self.deposit_returns_table.item(row, 1)
            deposit_item = self.deposit_returns_table.item(row, 2)
            if name_item is None or not name_item.text().strip():
                continue
            deposit_returns.append(
                DepositReturnCreate(
                    name=name_item.text().strip(),
                    quantity=int(quantity_item.text()) if quantity_item is not None else 1,
                    deposit_cents=self._parse_euro_cents(deposit_item.text() if deposit_item is not None else "0"),
                )
            )
        return deposit_returns

    def _append_order_line_to_table(
        self,
        product_name: str,
        quantity: int,
        unit_price_cents: int,
        deposit_cents: int,
        product_id: int | None = None,
        price_is_override: bool = False,
    ) -> None:
        line_total_cents = (unit_price_cents + deposit_cents) * quantity
        row = self.order_lines_table.rowCount()
        self.order_lines_table.blockSignals(True)
        self.order_lines_table.insertRow(row)
        values = (
            product_name,
            str(quantity),
            f"{unit_price_cents / 100:.2f}".replace(".", ","),
            f"{deposit_cents / 100:.2f}".replace(".", ","),
            self._format_euro_cents(line_total_cents),
        )
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            if column == 0:
                item.setData(Qt.ItemDataRole.UserRole, product_id)
                item.setData(PRICE_OVERRIDE_ROLE, price_is_override)
            if column == 4:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.order_lines_table.setItem(row, column, item)
        self.order_lines_table.blockSignals(False)
        self._show_price_source(row, price_is_override)
        self.update_order_total()

    def _row_price_is_override(self, row: int) -> bool:
        item = self.order_lines_table.item(row, 0)
        return bool(item is not None and item.data(PRICE_OVERRIDE_ROLE))

    def _show_price_source(self, row: int, price_is_override: bool) -> None:
        """Macht sichtbar, ob eine Zeile den zentralen Preis oder einen Sonderpreis nutzt.

        Tooltip und Schriftschnitt sind selbst Item-Aenderungen. Ohne blockierte
        Signale wuerde diese Anzeige die Sonderpreis-Erkennung erneut ausloesen.
        """
        price_item = self.order_lines_table.item(row, 2)
        if price_item is None:
            return
        self.order_lines_table.blockSignals(True)
        try:
            if price_is_override:
                price_item.setToolTip("Sonderpreis: Dieser Preis bleibt auch bei zentraler Preisänderung stehen.")
                font = price_item.font()
                font.setBold(True)
                price_item.setFont(font)
            else:
                price_item.setToolTip("Zentraler Artikelpreis. Beim Beleg gilt der dann aktuelle Preis.")
        finally:
            self.order_lines_table.blockSignals(False)

    def _mark_price_override_on_edit(self, item: QTableWidgetItem) -> None:
        """Ein von Hand geänderter Preis ist eine bewusste Ausnahme und bleibt stehen."""
        if item.column() != 2:
            return
        row = item.row()
        if self._row_price_is_override(row):
            return
        product_item = self.order_lines_table.item(row, 0)
        if product_item is None:
            return
        self.order_lines_table.blockSignals(True)
        product_item.setData(PRICE_OVERRIDE_ROLE, True)
        self.order_lines_table.blockSignals(False)
        self._show_price_source(row, True)
        self.status_label.setText(
            "Preis von Hand geändert. Diese Position gilt als Sonderpreis und behält den Wert."
        )

    def _append_deposit_return_to_table(
        self,
        name: str,
        quantity: int,
        deposit_cents: int,
    ) -> None:
        credit_cents = deposit_cents * quantity
        row = self.deposit_returns_table.rowCount()
        self.deposit_returns_table.blockSignals(True)
        self.deposit_returns_table.insertRow(row)
        values = (
            name,
            str(quantity),
            f"{deposit_cents / 100:.2f}".replace(".", ","),
            self._format_euro_cents(-credit_cents),
        )
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            if column == 3:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.deposit_returns_table.setItem(row, column, item)
        self.deposit_returns_table.blockSignals(False)
        # Sobald es echte Rueckgaben gibt, darf der Block nicht versteckt bleiben.
        self.show_deposit_returns()
        self.update_order_total()

    def _after_add_product_clicked(self, checked: bool) -> None:
        """Eingabe aufgeklappt: hinscrollen und Cursor ins Suchfeld.

        Sie oeffnete sich bisher unterhalb des Bildschirmrands, die Trefferliste
        blieb unsichtbar (Bedienbarkeits-Test 2026-10-17, B7).
        """
        if checked:
            QTimer.singleShot(0, lambda: _scroll_into_view(self.add_product_content))
            self.product_select.search_input.setFocus()

    def _after_deposit_return_clicked(self, checked: bool) -> None:
        if checked:
            # Artikel sind erfasst, jetzt Leergut: nur eine Eingabe offen.
            self.add_product_toggle.setChecked(False)
            QTimer.singleShot(0, lambda: _scroll_into_view(self.deposit_return_content))
            self.deposit_return_select.setFocus()

    def show_deposit_returns(self) -> None:
        """Klappt den Pfand-Rueckgabe-Block auf, damit erfasste Zeilen sichtbar sind."""
        if not self.deposit_return_toggle.isChecked():
            self.deposit_return_toggle.setChecked(True)

    def update_order_total(self, _item=None) -> None:
        total_cents = 0
        self.order_lines_table.blockSignals(True)
        self.deposit_returns_table.blockSignals(True)
        try:
            for row in range(self.order_lines_table.rowCount()):
                line_total_cents = self._line_total_cents_for_row(row)
                total_cents += line_total_cents
                total_item = self.order_lines_table.item(row, 4)
                if total_item is None:
                    total_item = QTableWidgetItem()
                    total_item.setFlags(total_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.order_lines_table.setItem(row, 4, total_item)
                total_item.setText(self._format_euro_cents(line_total_cents))
            for row in range(self.deposit_returns_table.rowCount()):
                return_total_cents = self._deposit_return_total_cents_for_row(row)
                total_cents -= return_total_cents
                total_item = self.deposit_returns_table.item(row, 3)
                if total_item is None:
                    total_item = QTableWidgetItem()
                    total_item.setFlags(total_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.deposit_returns_table.setItem(row, 3, total_item)
                total_item.setText(self._format_euro_cents(-return_total_cents))
        finally:
            self.order_lines_table.blockSignals(False)
            self.deposit_returns_table.blockSignals(False)
        self.order_total_label.setText(f"Bestellsumme: {self._format_euro_cents(total_cents)}")

    def _line_total_cents_for_row(self, row: int) -> int:
        quantity_item = self.order_lines_table.item(row, 1)
        price_item = self.order_lines_table.item(row, 2)
        deposit_item = self.order_lines_table.item(row, 3)
        try:
            quantity = int(quantity_item.text()) if quantity_item is not None else 0
        except ValueError:
            quantity = 0
        return (
            self._parse_euro_cents_or_zero(price_item.text() if price_item is not None else "")
            + self._parse_euro_cents_or_zero(deposit_item.text() if deposit_item is not None else "")
        ) * quantity

    def _deposit_return_total_cents_for_row(self, row: int) -> int:
        quantity_item = self.deposit_returns_table.item(row, 1)
        deposit_item = self.deposit_returns_table.item(row, 2)
        try:
            quantity = int(quantity_item.text()) if quantity_item is not None else 0
        except ValueError:
            quantity = 0
        return self._parse_euro_cents_or_zero(deposit_item.text() if deposit_item is not None else "") * quantity

    def _product_id_for_name(self, product_name: str) -> int | None:
        for product_id, product in self.products_by_id.items():
            if product.name == product_name:
                return product_id
        return None

    def _parse_euro_cents(self, value: str) -> int:
        return parse_euro_cents(value)

    def _parse_euro_cents_or_zero(self, value: str) -> int:
        return parse_euro_cents_or_zero(value)

    def _format_euro_cents(self, cents: int) -> str:
        return euro(cents)


def _scroll_into_view(widget: QWidget) -> None:
    """Naechsten umgebenden Scrollbereich so verschieben, dass ``widget`` sichtbar ist."""
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QScrollArea):
            parent.ensureWidgetVisible(widget, 20, 40)
            return
        parent = parent.parentWidget()
