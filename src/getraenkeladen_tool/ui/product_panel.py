from PySide6.QtWidgets import (
    QComboBox,
    QCheckBox,
    QDialog,
    QTabBar,
    QFormLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt, Signal

from .components.search import passt, such_schluessel, trefferguete
from .components.message_bar import report
from .price_update_dialog import PriceUpdateDialog
from .components.screen_fit import fit_to_screen
from ..kern.regeln.betrag import parse_euro_cents
from ..models import Product
from ..schemas import ProductCreate
from ..services.price_update_service import apply_bulk_price_change
from ..services.product_service import (
    PRODUCT_FORM_FIELDS,
    find_duplicate_products,
    product_usage,
    create_product,
    deactivate_product,
    list_product_changes,
    list_products,
    revert_product_change,
    restore_product,
    update_product,
)
from .components.data_table import DataTable, configure_columns, connect_search_enter
from .components.list_export import export_list_button
from .components.format import datum, euro
from .components.object_card import CardSection, ObjectCard
from .components.flow_layout import FlowLayout
from ..kern.regeln.konflikt import geaenderte_felder
from .layouts import AdaptiveStack, ask_overwrite_foreign_change, ask_unsaved_changes, bind_table_height, ContentSurface, PageHeader, WorkspaceCard, configure_form_layout, set_button_role, set_equal_button_widths


PRODUCT_PANEL_ACTIONS = {
    "newProductButton": "Neuer Artikel",
    "saveProductButton": "Artikel speichern",
    "discardProductChangesButton": "Verwerfen",
    "undoProductChangeButton": "Änderungen anzeigen",
    "refreshProductsButton": "Liste aktualisieren",
    "loadProductButton": "Auswahl bearbeiten",
    "deactivateProductButton": "Artikel deaktivieren",
    "restoreProductButton": "Artikel wiederherstellen",
}
PRODUCT_BUTTON_ROLES = {
    "newProductButton": "quiet",
    "saveProductButton": "primary",
    "discardProductChangesButton": "quiet",
    "undoProductChangeButton": "quiet",
    "refreshProductsButton": "quiet",
    "loadProductButton": "secondary",
    "deactivateProductButton": "danger",
    "restoreProductButton": "secondary",
}
PRODUCT_COLUMNS = ("Artikel", "Artikelnummer", "Preis", "Pfand", "Status")
PRODUCT_PANEL_SECTIONS = ("Artikel erfassen", "Artikelliste")
PRODUCT_LIST_FILTERS = (("aktiv", "Aktiv"), ("archiviert", "Archiviert"), ("alle", "Alle"))
CHANGE_FIELD_LABELS = {
    "name": "Name",
    "standard_price_cents": "Preis",
    "default_deposit_cents": "Pfand",
    "article_number": "Artikelnummer",
    "is_active": "Status",
    "unit": "Einheit",
}
PRODUCT_PANEL_HELP_TEXT = (
    "Neuen Artikel mit \"Neuer Artikel\" beginnen, Felder ausfüllen und speichern. "
    "Preise gehen mit Komma oder Punkt (12,99 oder 12.99).\n\n"
    "Vorhandenen Artikel unten über die Suche finden, doppelklicken oder \"Auswahl "
    "bearbeiten\" wählen. Bei einer Preisänderung zeigt das Programm, wie viele offene "
    "Bestellungen und Kundensortimente betroffen sind. \"Änderungen anzeigen\" listet den "
    "Preisverlauf; einzelne Änderungen lassen sich dort zurücknehmen.\n\n"
    "Artikel werden nie gelöscht, sondern deaktiviert - über den Reiter \"Archiviert\" "
    "und \"Artikel wiederherstellen\" jederzeit zurückholbar."
)
PRODUCT_GUIDANCE_STEPS = (
    "Artikel mit Standardpreis pflegen.",
    "Vorhandene Artikel unten auswählen und zur Bearbeitung laden.",
    "Änderungen können vor dem Speichern verworfen werden.",
)
PRODUCT_CONTEXT_ACTIONS = {
    "edit": "Artikel bearbeiten",
    "deactivate": "Artikel deaktivieren",
    "restore": "Artikel wiederherstellen",
}


PRODUCT_FIELD_LABELS = {
    "name": "Artikel",
    "article_number": "Artikelnummer",
    "price_eur": "Preis",
    "deposit_eur": "Pfand",
    "vat_rate": "MwSt.",
    "is_active": "Aktiv",
}


class ProductPanel(QWidget):
    back_requested = Signal()

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.current_product_id = None
        self.product_ids_by_row = {}
        self.loaded_form_snapshot = None
        self.loaded_record_state = None
        self.has_loaded = False

        self.product_name = QLineEdit()
        self.product_name.setPlaceholderText("z. B. Wasser 0,7")
        self.article_number = QLineEdit()
        self.price_eur = QLineEdit()
        self.price_eur.setPlaceholderText("z. B. 12,99")
        self.deposit_eur = QLineEdit()
        # Steuersatz: H-Milch 7 %, alles andere 19 % (Import leitet ihn aus der Liste ab).
        self.vat_rate = QComboBox()
        self.vat_rate.addItem("19 %", 19.0)
        self.vat_rate.addItem("7 %", 7.0)
        self.deposit_eur.setPlaceholderText("z. B. 3,30")
        self.is_active = QCheckBox("Aktiv")
        self.is_active.setChecked(True)
        self.status_label = QLabel("Noch kein Artikel gespeichert.")
        self.status_label.setObjectName("muted")
        self.products_table = DataTable(0, len(PRODUCT_COLUMNS))
        self.products_table.setHorizontalHeaderLabels(PRODUCT_COLUMNS)
        bind_table_height(self.products_table, min_rows=8, max_rows=18)
        configure_columns(self.products_table, 0)
        self.products_table.set_status_column(4)
        self.products_table.bind_row_map(self.product_ids_by_row)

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
        layout.addWidget(PageHeader("Artikel", "", header_actions))

        # Liste -> Karte -> Formular (Dolibarr-Muster). Die Liste ist der Einstieg,
        # Doppelklick zeigt die Karte, "Neuer Artikel"/"Ändern" das Formular.
        self.pages = AdaptiveStack()
        layout.addWidget(self.pages, 1)

        self.new_button = self._button("newProductButton")
        self.save_button = self._button("saveProductButton")
        self.discard_button = self._button("discardProductChangesButton")
        self.undo_change_button = self._button("undoProductChangeButton")
        self.load_button = self._button("loadProductButton")
        self.refresh_button = self._button("refreshProductsButton")
        self.deactivate_button = self._button("deactivateProductButton")
        self.restore_button = self._button("restoreProductButton")
        self.cancel_edit_button = QPushButton("Abbrechen")
        set_button_role(self.cancel_edit_button, "quiet")

        # --- Liste ---
        list_page = QWidget()
        list_layout = QVBoxLayout(list_page)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(10)
        self.search_field = QLineEdit()
        self.search_field.setObjectName("tableSearchField")
        self.search_field.setPlaceholderText("Artikel oder Artikelnummer suchen")
        self.search_field.setClearButtonEnabled(True)
        self.filter_bar = QTabBar()
        self.filter_bar.setExpanding(False)
        for _key, label in PRODUCT_LIST_FILTERS:
            self.filter_bar.addTab(label)
        top_row = QHBoxLayout()
        top_row.addWidget(self.filter_bar)
        top_row.addStretch()
        top_row.addWidget(self.new_button)
        list_layout.addLayout(top_row)
        list_layout.addWidget(self.search_field)
        list_layout.addWidget(self.products_table)
        list_actions = QHBoxLayout()
        self.list_footer = QLabel("")
        self.products_table.attach_footer(self.list_footer, ("Artikel", "Artikel"))
        list_actions.addWidget(self.list_footer, 0, Qt.AlignmentFlag.AlignTop)
        self.export_list_button = export_list_button(self, self.products_table, "Artikel")
        # Die Knoepfe brechen bei wenig Platz um (grosse Schrift, 150 % Skalierung).
        list_buttons = QWidget()
        list_button_flow = FlowLayout(list_buttons, spacing=8, align_right=True)
        self.bulk_price_button = QPushButton("Preise anpassen …")
        set_button_role(self.bulk_price_button, "secondary")
        self.bulk_price_button.setToolTip("Preise mehrerer Artikel gesammelt erhöhen oder senken (mit Vorschau)")
        self.bulk_price_button.clicked.connect(self.open_bulk_price_dialog)
        for button in (
            self.export_list_button,
            self.bulk_price_button,
            self.refresh_button,
            self.load_button,
            self.deactivate_button,
            self.restore_button,
        ):
            list_button_flow.addWidget(button)
        list_actions.addWidget(list_buttons, 1)
        list_layout.addLayout(list_actions)
        # Freier Platz bleibt unten, statt Reiter, Suche und Tabelle auseinanderzuziehen.
        list_layout.addStretch()
        self.pages.addWidget(list_page)

        # --- Karte ---
        self.card = ProductCard()
        self.pages.addWidget(self.card)

        # --- Formular ---
        form_page = QWidget()
        form_page_layout = QVBoxLayout(form_page)
        form_page_layout.setContentsMargins(0, 0, 0, 0)
        edit_box = CardSection()
        self.form_title = QLabel("Neuer Artikel")
        self.form_title.setObjectName("cardSectionTitle")
        edit_box.layout.addWidget(self.form_title)
        form = QFormLayout()
        configure_form_layout(form)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        self.product_name.setMinimumWidth(360)
        self.article_number.setMaximumWidth(180)
        self.price_eur.setMaximumWidth(120)
        self.deposit_eur.setMaximumWidth(120)
        form.addRow("Artikel", self.product_name)
        form.addRow("Artikelnummer", self.article_number)
        form.addRow("Preis €", self.price_eur)
        form.addRow("Pfand €", self.deposit_eur)
        form.addRow("MwSt.", self.vat_rate)
        # Aktiv/archiviert wird nur ueber "Deaktivieren"/"Wiederherstellen" geaendert.
        self.is_active.setVisible(False)
        edit_box.layout.addLayout(form)
        form_actions = QHBoxLayout()
        form_actions.addWidget(self.undo_change_button)
        form_actions.addStretch()
        form_actions.addWidget(self.cancel_edit_button)
        form_actions.addWidget(self.discard_button)
        form_actions.addWidget(self.save_button)
        edit_box.layout.addLayout(form_actions)
        form_page_layout.addWidget(edit_box)
        form_page_layout.addStretch()
        self.pages.addWidget(form_page)
        self.list_page, self.form_page = list_page, form_page

        layout.addWidget(self.status_label)

        self.new_button.clicked.connect(self.new_product)
        self.save_button.clicked.connect(self.save_product)
        self.discard_button.clicked.connect(self.discard_changes)
        self.undo_change_button.clicked.connect(self.show_changes)
        self.refresh_button.clicked.connect(self.refresh_products)
        self.load_button.clicked.connect(self.load_selected_product)
        self.deactivate_button.clicked.connect(self.deactivate_current_product)
        self.restore_button.clicked.connect(self.restore_selected_product)
        self.products_table.itemDoubleClicked.connect(lambda _item: self.open_selected_card())
        self.cancel_edit_button.clicked.connect(self.cancel_edit)
        connect_search_enter(self.search_field, self.products_table, self.open_selected_card)
        self.card.back_requested.connect(self.show_list)
        self.card.open_requested.connect(self.open_card)
        self.card.edit_requested.connect(self.edit_card_product)
        self.card.deactivate_requested.connect(self._card_deactivate)
        self.card.restore_requested.connect(self._card_restore)
        self.card.history_requested.connect(self.show_changes)
        self.products_table.itemSelectionChanged.connect(self.update_list_actions)
        self.search_field.textChanged.connect(lambda _text: self.apply_list_filter())
        self.filter_bar.currentChanged.connect(lambda _index: self.apply_list_filter())
        self.update_list_actions()
        self.products_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.products_table.customContextMenuRequested.connect(self.show_product_context_menu)

    def ensure_loaded(self) -> None:
        if not self.has_loaded:
            self.refresh_products()

    def _button(self, object_name: str) -> QPushButton:
        button = QPushButton(PRODUCT_PANEL_ACTIONS[object_name])
        button.setObjectName(object_name)
        return set_button_role(button, PRODUCT_BUTTON_ROLES[object_name])

    def _guidance_box(self) -> QWidget:
        box = QWidget()
        box.setObjectName("guidanceBox")
        layout = QVBoxLayout(box)
        layout.setSpacing(8)
        title = QLabel("So pflegen Sie Artikel")
        title.setObjectName("stepTitle")
        layout.addWidget(title)
        for index, step in enumerate(PRODUCT_GUIDANCE_STEPS, start=1):
            label = QLabel(f"{index}. {step}")
            label.setObjectName("stepText")
            layout.addWidget(label)
        return box

    def _section(self, title: str, subtitle: str, tone: str = "default", kicker: str = "") -> tuple[QWidget, QVBoxLayout]:
        box = WorkspaceCard(title, subtitle, tone=tone, kicker=kicker)
        return box, box.layout

    def show_help(self) -> None:
        QMessageBox.information(self, "Hilfe: Artikel (Stammdaten)", PRODUCT_PANEL_HELP_TEXT)

    def save_product(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        if not self._validate_product_form():
            return

        amounts = {}
        for key, field in (("standard_price_cents", self.price_eur), ("default_deposit_cents", self.deposit_eur)):
            try:
                amounts[key] = self._parse_euro_cents(field.text())
                self._set_field_error(field, False)
            except ValueError as error:
                self._set_field_error(field, True)
                field.setFocus()
                self.status_label.setText(f"Nicht gespeichert: {error}")
                QMessageBox.warning(self, "Betrag prüfen", str(error))
                return

        payload = ProductCreate(
            name=self.product_name.text().strip(),
            unit="Menge",
            article_number=self.article_number.text().strip() or None,
            is_active=self.is_active.isChecked(),
            vat_rate_percent=self.vat_rate.currentData(),
            **amounts,
        )
        session = self.session_factory()
        try:
            if not self._confirm_duplicates_and_price(session, payload):
                return
            if self.current_product_id is None:
                product = create_product(session, payload)
            else:
                changed = self._foreign_changes(session)
                if changed and not self.confirm_foreign_change(changed):
                    self.status_label.setText(
                        "Nicht gespeichert. Den Artikel neu öffnen, dann steht der aktuelle Stand im Formular."
                    )
                    return
                product = update_product(session, self.current_product_id, payload, fields=PRODUCT_FORM_FIELDS)
            self.current_product_id = product.id
            self.loaded_form_snapshot = self._snapshot_from_product(product)
            self.loaded_record_state = self.loaded_form_snapshot
            report(self, f"Artikel gespeichert: {product.name}.")
            self.show_products(list_products(session))
            saved_id = product.id
        except Exception as error:
            session.rollback()
            self.status_label.setText(f"Artikel konnte nicht gespeichert werden: {error}")
            QMessageBox.warning(self, "Artikel nicht gespeichert", f"Der Artikel konnte nicht gespeichert werden.\n\nGrund: {error}")
            return
        finally:
            session.close()
        if "saved_id" in locals():
            self.open_card(saved_id)

    def refresh_products(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return

        session = self.session_factory()
        try:
            self.show_products(list_products(session))
            self.has_loaded = True
        finally:
            session.close()

    def show_products(self, products: list) -> None:
        self.product_ids_by_row.clear()
        self.products_table.setUpdatesEnabled(False)
        try:
            self.products_table.setRowCount(len(products))
            for row, product in enumerate(products):
                self.product_ids_by_row[row] = product.id
                values = (
                    product.name,
                    product.article_number or "",
                    euro(product.standard_price_cents),
                    euro(product.default_deposit_cents),
                    "Aktiv" if product.is_active else "Archiviert",
                )
                for column, value in enumerate(values):
                    self.products_table.setItem(row, column, QTableWidgetItem(value))
        finally:
            self.products_table.setUpdatesEnabled(True)
        self.apply_list_filter()
        self.status_label.setText(f"{len(products)} Artikel geladen.")

    def apply_list_filter(self) -> None:
        query = self.search_field.text()
        status_filter = PRODUCT_LIST_FILTERS[max(self.filter_bar.currentIndex(), 0)][0]
        ranks: dict[int, tuple] = {}
        for row in range(self.products_table.rowCount()):
            name = self.products_table.item(row, 0).text()
            number = self.products_table.item(row, 1).text()
            status = self.products_table.item(row, 4).text().casefold()
            matches_status = status_filter == "alle" or status == status_filter
            rank = trefferguete(query, name, number)
            if rank is not None:
                ranks[row] = (rank, such_schluessel(name))
            self.products_table.setRowHidden(row, not (matches_status and rank is not None))
        # Was mit dem Suchtext beginnt, steht oben (Rueckmeldung 2026-11-08).
        self.products_table.order_rows_by_relevance(ranks if query.strip() else None)
        self.update_list_actions()

    def update_list_actions(self) -> None:
        """Nur die passende Aktion zeigen: aktive Artikel deaktivieren, archivierte wiederherstellen."""
        row = self.products_table.currentRow()
        selected = row >= 0 and not self.products_table.isRowHidden(row) and row in self.product_ids_by_row
        archived = selected and self.products_table.item(row, 4).text().casefold() == "archiviert"
        self.deactivate_button.setVisible(not archived)
        self.restore_button.setVisible(archived)
        self.deactivate_button.setEnabled(selected)
        self.restore_button.setEnabled(selected)

    def load_selected_product(self) -> None:
        if not self.confirm_leave_form():
            return
        product_id = self._selected_product_id()
        if product_id is None or self.session_factory is None:
            self.status_label.setText("Bitte zuerst einen Artikel auswählen.")
            return

        session = self.session_factory()
        try:
            product = session.get(Product, product_id)
            if product is None:
                self.status_label.setText("Artikel wurde nicht gefunden.")
                return
            self.current_product_id = product.id
            self.product_name.setText(product.name)
            self.article_number.setText(product.article_number or "")
            self.price_eur.setText(f"{product.standard_price_cents / 100:.2f}".replace(".", ","))
            self.deposit_eur.setText(f"{product.default_deposit_cents / 100:.2f}".replace(".", ","))
            self._set_vat_rate(product.vat_rate_percent)
            self.is_active.setChecked(product.is_active)
            self.loaded_form_snapshot = self._snapshot_from_product(product)
            self.loaded_record_state = self.loaded_form_snapshot
            self.status_label.setText(f"Artikel geladen: {product.name}")
            self.form_title.setText(f"Artikel ändern: {product.name}")
            self.pages.setCurrentWidget(self.form_page)
        finally:
            session.close()

    def deactivate_current_product(self) -> None:
        product_id = self._target_product_id()
        if self.session_factory is None or product_id is None:
            self.status_label.setText("Kein Artikel zum Deaktivieren ausgewählt.")
            return

        session = self.session_factory()
        try:
            target = session.get(Product, product_id)
            if target is None:
                self.status_label.setText("Artikel wurde nicht gefunden.")
                return
            open_orders, assortments = product_usage(session, product_id)
            if not self.confirm_deactivation(target.name, open_orders, assortments):
                self.status_label.setText("Deaktivieren abgebrochen.")
                return
            product = deactivate_product(session, product_id)
            self.current_product_id = product.id
            self.is_active.setChecked(False)
            self.loaded_form_snapshot = self._form_snapshot()
            self.loaded_record_state = None
            self.show_products(list_products(session))
            report(self, f"Artikel deaktiviert: {product.name}")
        finally:
            session.close()

    def _confirm_duplicates_and_price(self, session, payload: ProductCreate) -> bool:
        same_name, same_number = find_duplicate_products(
            session, payload.name, payload.article_number, exclude_product_id=self.current_product_id
        )
        if same_number is not None:
            QMessageBox.warning(
                self,
                "Artikelnummer schon vergeben",
                f"Die Artikelnummer {payload.article_number} gehört schon zu \"{same_number.name}\".\n\n"
                "Bitte eine andere Nummer eintragen.",
            )
            self.status_label.setText("Nicht gespeichert: Artikelnummer schon vergeben.")
            return False
        if same_name is not None and not self.confirm_duplicate_name(same_name.name):
            self.status_label.setText("Nicht gespeichert.")
            return False
        if self.current_product_id is not None:
            stored = session.get(Product, self.current_product_id)
            if stored is not None and stored.standard_price_cents != payload.standard_price_cents:
                open_orders, assortments = product_usage(session, stored.id)
                if (open_orders or assortments) and not self.confirm_price_change(
                    stored.standard_price_cents, payload.standard_price_cents, open_orders, assortments
                ):
                    self.status_label.setText("Preisänderung nicht gespeichert.")
                    return False
        return True

    def confirm_duplicate_name(self, existing_name: str) -> bool:
        answer = QMessageBox.question(
            self,
            "Artikel gibt es schon",
            f"Es gibt schon einen Artikel \"{existing_name}\".\n\nTrotzdem speichern?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def confirm_price_change(self, old_cents: int, new_cents: int, open_orders: int, assortments: int) -> bool:
        def euro(cents: int) -> str:
            return euro(cents)

        answer = QMessageBox.question(
            self,
            "Preis ändern?",
            f"Neuer Preis {euro(new_cents)} (bisher {euro(old_cents)}) gilt für {open_orders} noch nicht berechnete "
            f"Bestellungen und {assortments} Kundensortimente.\n\nÜbernehmen?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        return answer == QMessageBox.StandardButton.Yes

    def confirm_deactivation(self, product_name: str, open_orders: int = 0, assortments: int = 0) -> bool:
        usage = ""
        if open_orders or assortments:
            usage = (
                f"\n\nSteht in {assortments} Kundensortimenten und {open_orders} noch nicht berechneten Bestellungen. "
                "Diese Bestellungen behalten die Position."
            )
        answer = QMessageBox.question(
            self,
            "Artikel deaktivieren?",
            f"Artikel \"{product_name}\" deaktivieren?\n\n"
            "Er erscheint dann nicht mehr in neuen Bestellungen. "
            "Über \"Artikel wiederherstellen\" lässt er sich jederzeit zurückholen." + usage,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def restore_selected_product(self) -> None:
        product_id = self._target_product_id()
        if self.session_factory is None or product_id is None:
            self.status_label.setText("Kein Artikel zum Wiederherstellen ausgewählt.")
            return

        session = self.session_factory()
        try:
            product = restore_product(session, product_id)
            self.current_product_id = product.id
            self.is_active.setChecked(True)
            self.loaded_form_snapshot = self._form_snapshot()
            self.loaded_record_state = None
            self.show_products(list_products(session))
            report(self, f"Artikel wiederhergestellt: {product.name}")
        finally:
            session.close()

    def show_changes(self) -> None:
        """Aenderungsverlauf des Artikels (Preis, Pfand, Name ...) mit gezieltem Zuruecknehmen."""
        product_id = self._target_product_id()
        if self.session_factory is None or product_id is None:
            self.status_label.setText("Bitte zuerst einen Artikel auswählen.")
            return
        session = self.session_factory()
        try:
            product = session.get(Product, product_id)
            changes = [change for change in list_product_changes(session, product_id) if change.action != "revert"]
            rows = [
                (
                    change.id,
                    (change.created_at or "")[:10],
                    CHANGE_FIELD_LABELS.get(change.field_name, change.field_name),
                    _format_change_value(change.field_name, change.old_value),
                    _format_change_value(change.field_name, change.new_value),
                )
                for change in changes
            ]
            product_name = product.name if product is not None else ""
        finally:
            session.close()
        if not rows:
            self.status_label.setText("Für dieses Artikel sind keine Änderungen gespeichert.")
            return
        change_id = self.choose_change_to_revert(product_name, rows)
        if change_id is None:
            return
        session = self.session_factory()
        try:
            product = revert_product_change(session, change_id)
            self.current_product_id = product.id
            self.show_products(list_products(session))
            self.loaded_form_snapshot = self._snapshot_from_product(product)
            self.loaded_record_state = self.loaded_form_snapshot
            self._apply_snapshot(self.loaded_form_snapshot)
            report(self, f"Änderung zurückgenommen: {product.name}")
        finally:
            session.close()

    def choose_change_to_revert(self, product_name: str, rows: list[tuple]) -> int | None:
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Änderungen: {product_name}")
        fit_to_screen(dialog, 640, 380)
        layout = QVBoxLayout(dialog)
        table = QTableWidget(len(rows), 4)
        table.setHorizontalHeaderLabels(("Datum", "Feld", "Vorher", "Nachher"))
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for row_index, (_change_id, *values) in enumerate(rows):
            for column, value in enumerate(values):
                table.setItem(row_index, column, QTableWidgetItem(value))
        layout.addWidget(table)
        buttons = QHBoxLayout()
        revert_button = QPushButton("Diese Änderung zurücknehmen")
        set_button_role(revert_button, "secondary")
        close_button = QPushButton("Schließen")
        set_button_role(close_button, "quiet")
        buttons.addWidget(revert_button)
        buttons.addStretch()
        buttons.addWidget(close_button)
        layout.addLayout(buttons)
        chosen: list[int] = []

        def revert() -> None:
            row = table.currentRow()
            if row >= 0:
                chosen.append(rows[row][0])
                dialog.accept()

        revert_button.clicked.connect(revert)
        close_button.clicked.connect(dialog.reject)
        dialog.exec()
        return chosen[0] if chosen else None

    def undo_last_change(self) -> None:
        product_id = self.current_product_id or self._selected_product_id()
        if self.session_factory is None or product_id is None:
            self.status_label.setText("Bitte zuerst einen Artikel auswählen.")
            return

        session = self.session_factory()
        try:
            changes = [change for change in list_product_changes(session, product_id) if change.action != "revert"]
            if not changes:
                self.status_label.setText("Keine Änderung zum Rückgängigmachen gefunden.")
                return
            product = revert_product_change(session, changes[0].id)
            self.current_product_id = product.id
            self.show_products(list_products(session))
            self.loaded_form_snapshot = self._snapshot_from_product(product)
            self.loaded_record_state = self.loaded_form_snapshot
            self.status_label.setText(f"Letzte Änderung rückgängig gemacht: {product.name}")
        finally:
            session.close()

    # --- Liste -> Karte -> Formular ------------------------------------------------------

    def show_list(self) -> None:
        if self.pages.currentWidget() is self.form_page and not self.confirm_leave_form():
            return
        self.pages.setCurrentWidget(self.list_page)

    def open_selected_card(self) -> None:
        product_id = self._selected_product_id()
        if product_id is not None:
            self.open_card(product_id)

    def open_card(self, product_id: int) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            product = session.get(Product, product_id)
            if product is None:
                return
            open_orders, assortments = product_usage(session, product_id)
            changes = [
                (
                    (change.created_at or "")[:10],
                    CHANGE_FIELD_LABELS.get(change.field_name, change.field_name),
                    _format_change_value(change.field_name, change.old_value),
                    _format_change_value(change.field_name, change.new_value),
                )
                for change in list_product_changes(session, product_id)
                if change.action != "revert"
            ]
            self.card.show_product(product, open_orders, assortments, changes)
        finally:
            session.close()
        self.current_product_id = product_id
        self._select_row_for(product_id)
        visible = [
            self.product_ids_by_row[row]
            for row in range(self.products_table.rowCount())
            if not self.products_table.isRowHidden(row) and row in self.product_ids_by_row
        ]
        self.card.set_navigation_ids(visible)
        self.pages.setCurrentWidget(self.card)

    def _select_row_for(self, product_id: int) -> None:
        for row, candidate in self.product_ids_by_row.items():
            if candidate == product_id:
                self.products_table.selectRow(row)
                return

    def edit_card_product(self, product_id: int) -> None:
        self._select_row_for(product_id)
        self.load_selected_product()

    def cancel_edit(self) -> None:
        if not self.confirm_leave_form():
            return
        self.loaded_form_snapshot = None
        self.loaded_record_state = None
        self.product_name.clear()
        if self.current_product_id is not None:
            self.open_card(self.current_product_id)
        else:
            self.pages.setCurrentWidget(self.list_page)

    def _card_deactivate(self, product_id: int) -> None:
        self._select_row_for(product_id)
        self.deactivate_current_product()
        self.open_card(product_id)

    def _card_restore(self, product_id: int) -> None:
        self._select_row_for(product_id)
        self.restore_selected_product()
        self.open_card(product_id)

    def _target_product_id(self) -> int | None:
        """Die markierte Listenzeile hat Vorrang vor dem zuletzt geladenen Artikel."""
        return self._selected_product_id() or self.current_product_id

    def _selected_product_id(self) -> int | None:
        row = self.products_table.currentRow()
        return self.product_ids_by_row.get(row)

    def new_product(self) -> None:
        if not self.confirm_leave_form():
            return
        self.current_product_id = None
        self._set_field_error(self.product_name, False)
        self.product_name.clear()
        self.article_number.clear()
        self.price_eur.clear()
        self.deposit_eur.clear()
        self._set_vat_rate(19.0)
        self.is_active.setChecked(True)
        self.loaded_form_snapshot = self._form_snapshot()
        self.loaded_record_state = None
        self.status_label.setText("Neuer Artikel. Erst Speichern übernimmt die Angaben.")
        self.form_title.setText("Neuer Artikel")
        self.pages.setCurrentWidget(self.form_page)
        self.product_name.setFocus()

    def discard_changes(self) -> None:
        if self.loaded_form_snapshot is None:
            self.new_product()
            return
        self._apply_snapshot(self.loaded_form_snapshot)
        report(self, "Änderungen verworfen. Der zuletzt geladene Stand ist wiederhergestellt.")

    def show_product_context_menu(self, position) -> None:
        if self.products_table.currentRow() < 0:
            return
        menu = QMenu(self)
        edit_action = menu.addAction(PRODUCT_CONTEXT_ACTIONS["edit"])
        deactivate_action = menu.addAction(PRODUCT_CONTEXT_ACTIONS["deactivate"])
        restore_action = menu.addAction(PRODUCT_CONTEXT_ACTIONS["restore"])
        selected = menu.exec(self.products_table.viewport().mapToGlobal(position))
        if selected == edit_action:
            self.load_selected_product()
        elif selected == deactivate_action:
            self.deactivate_current_product()
        elif selected == restore_action:
            self.restore_selected_product()

    def has_unsaved_changes(self) -> bool:
        if self.loaded_form_snapshot is None:
            return bool(self.product_name.text().strip())
        return self._form_snapshot() != self.loaded_form_snapshot

    def confirm_leave_form(self) -> bool:
        """Vor Laden/Neu/Zurueck: ungespeicherte Eingaben nicht still verlieren."""
        if not self.has_unsaved_changes():
            return True
        subject = self.product_name.text().strip() or "dem neuen Eintrag"
        choice = self.ask_unsaved_changes(f"„{subject}“" if self.product_name.text().strip() else subject)
        if choice == "save":
            self.save_product()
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

    def _foreign_changes(self, session) -> list[str]:
        """Felder, die ein anderer Arbeitsplatz seit dem Laden dieses Artikels gespeichert hat."""
        if self.loaded_record_state is None or self.current_product_id is None:
            return []
        current = session.get(Product, self.current_product_id)
        if current is None:
            return []
        session.refresh(current)
        changed = geaenderte_felder(self.loaded_record_state, self._snapshot_from_product(current))
        return [PRODUCT_FIELD_LABELS.get(field, field) for field in changed]

    def confirm_foreign_change(self, fields: list[str]) -> bool:
        return ask_overwrite_foreign_change(self, "Dieser Artikel", fields)

    def _form_snapshot(self) -> dict:
        return {
            "id": self.current_product_id,
            "name": self.product_name.text(),
            "article_number": self.article_number.text(),
            "price_eur": self.price_eur.text(),
            "deposit_eur": self.deposit_eur.text(),
            "vat_rate": self.vat_rate.currentData(),
            "is_active": self.is_active.isChecked(),
        }

    def _snapshot_from_product(self, product: Product) -> dict:
        return {
            "id": product.id,
            "name": product.name,
            "article_number": product.article_number or "",
            "price_eur": f"{product.standard_price_cents / 100:.2f}".replace(".", ","),
            "deposit_eur": f"{product.default_deposit_cents / 100:.2f}".replace(".", ","),
            "vat_rate": product.vat_rate_percent or 19.0,
            "is_active": product.is_active,
        }

    def _apply_snapshot(self, snapshot: dict) -> None:
        self.current_product_id = snapshot["id"]
        self._set_field_error(self.product_name, False)
        self.product_name.setText(snapshot["name"])
        self.article_number.setText(snapshot["article_number"])
        self.price_eur.setText(snapshot["price_eur"])
        self.deposit_eur.setText(snapshot["deposit_eur"])
        self._set_vat_rate(snapshot["vat_rate"])
        self.is_active.setChecked(snapshot["is_active"])

    def _set_vat_rate(self, rate: float | None) -> None:
        index = self.vat_rate.findData(float(rate or 19.0))
        self.vat_rate.setCurrentIndex(index if index >= 0 else 0)

    def _parse_euro_cents(self, value: str) -> int:
        return parse_euro_cents(value)

    def _validate_product_form(self) -> bool:
        if not self.product_name.text().strip():
            self._set_field_error(self.product_name, True)
            self.status_label.setText("Bitte Artikelnamen eintragen.")
            self.product_name.setFocus()
            return False
        self._set_field_error(self.product_name, False)
        return True

    def _set_field_error(self, field: QLineEdit, has_error: bool) -> None:
        if has_error:
            field.setProperty("state", "error")
        else:
            field.setProperty("state", "")
        field.style().unpolish(field)
        field.style().polish(field)

    def open_bulk_price_dialog(self) -> None:
        if self.session_factory is None:
            return
        dialog = PriceUpdateDialog(self, self.session_factory)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        chosen = dialog.selected_previews()
        if not chosen:
            return
        session = self.session_factory()
        try:
            changed = apply_bulk_price_change(session, chosen)
        except Exception as error:  # noqa: BLE001
            session.rollback()
            report(self, f"Preise konnten nicht angepasst werden: {error}", "error")
            return
        finally:
            session.close()
        self.refresh_products()
        report(
            self,
            f"{changed} Artikelpreis angepasst." if changed == 1 else f"{changed} Artikelpreise angepasst.",
        )


def _format_change_value(field_name: str, value: str | None) -> str:
    if value in (None, "", "None"):
        return "–"
    if field_name in {"standard_price_cents", "default_deposit_cents"}:
        try:
            return euro(int(value))
        except ValueError:
            return value
    if field_name == "is_active":
        return "aktiv" if value == "True" else "archiviert"
    return value


class ProductCard(ObjectCard):
    """Artikelkarte (Plan Q2.5): Preis, Pfand, Verwendung und Aenderungsverlauf."""

    edit_requested = Signal(int)
    deactivate_requested = Signal(int)
    restore_requested = Signal(int)
    history_requested = Signal()

    def __init__(self) -> None:
        super().__init__("artikel", "Artikelliste", ("Datum", "Feld", "Vorher", "Nachher"), stretch_column=1, embedded=True)
        self.lines_title.setText("Änderungsverlauf")
        self.lines_table.empty_text = "Noch keine Änderungen gespeichert."
        self.bottom_widget.setVisible(False)
        bar = self.action_bar
        bar.add_action("edit", "Ändern", lambda: self._emit(self.edit_requested), role="primary", icon_name="bearbeiten")
        bar.add_action("history", "Änderung zurücknehmen", self.history_requested.emit, icon_name="verlauf")
        bar.add_action("restore", "Wiederherstellen", lambda: self._emit(self.restore_requested), icon_name="wiederherstellen")
        bar.add_action("deactivate", "Deaktivieren", lambda: self._emit(self.deactivate_requested), role="danger", icon_name="archiv")

    def _emit(self, signal) -> None:
        if self.current_id is not None:
            signal.emit(self.current_id)

    def show_product(self, product, open_orders: int, assortments: int, changes: list[tuple[str, str, str, str]]) -> None:
        self.current_id = product.id
        status = "Aktiv" if product.is_active else "Archiviert"
        self.banner.set_object(
            product.name,
            f"Artikelnummer {product.article_number}" if product.article_number else "ohne Artikelnummer",
            status,
            "erledigt" if product.is_active else "neutral",
        )
        self.left_fields.set_rows(
            [
                ("Preis", euro(product.standard_price_cents)),
                ("Pfand", euro(product.default_deposit_cents)),
                ("Einheit", product.unit),
                ("MwSt.", f"{product.vat_rate_percent or 19:g} %"),
                ("Artikelnummer", product.article_number or ""),
            ]
        )
        self.right_fields.set_rows(
            [
                ("Noch nicht berechnete Bestellungen", str(open_orders), "right"),
                ("Kundensortimente", str(assortments), "right"),
            ]
        )
        self.fill_lines([(datum(when), field, old, new) for when, field, old, new in changes])
        bar = self.action_bar
        bar.button("deactivate").setVisible(product.is_active)
        bar.button("restore").setVisible(not product.is_active)
        bar.set_allowed("history", bool(changes), "Für diesen Artikel sind keine Änderungen gespeichert.")
        self._update_navigation()
