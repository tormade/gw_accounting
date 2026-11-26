import time

import pytest

from getraenkeladen_tool.ui.main_window import (
    CLAIM_PATH,
    LOGO_PATH,
    MAIN_TABS,
    MAIN_WINDOW_MINIMUM_SIZE,
    MAIN_WINDOW_PREFERRED_SIZE,
)
from getraenkeladen_tool.ui.theme import APP_STYLESHEET


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


# Obergrenze, nicht Wartezeit: Auf langsamen Windows-Testrechnern dauerte der
# Hintergrund-Import laenger als 2 s (Lauf 41869837722).
def _wait_until(predicate, timeout_seconds: float = 15.0) -> None:
    app = _app()
    deadline = time.monotonic() + timeout_seconds
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert predicate()


def test_main_window_navigates_by_objects():
    """Navigation nach Objekten: erst waehlen, womit gearbeitet wird."""
    assert MAIN_TABS == ("Übersicht", "Kunden", "Bestellungen", "Lieferscheine", "Rechnungen", "Verwaltung")


def test_start_page_opens_arbeiten_after_a_customer_is_selected():
    _app()
    from getraenkeladen_tool.ui.main_window import MainWindow

    window = MainWindow(session_factory=None)

    assert window.pages.count() == len(MAIN_TABS)
    assert window.navigation.currentRow() == MAIN_TABS.index("Übersicht")
    assert window.pages.currentWidget().widget() is window.work_start_panel


def test_start_navigation_clears_previous_customer_selection(session, tmp_path):
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import create_session_factory
    from getraenkeladen_tool.schemas import CustomerCreate
    from getraenkeladen_tool.services.customer_service import create_customer
    from getraenkeladen_tool.ui.main_window import MainWindow

    _app()
    customer = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Cafe Nord")))
    session_factory = create_session_factory(AppConfig(base_dir=tmp_path))
    window = MainWindow(session_factory=session_factory)

    window.work_start_panel.customer_select.select_value(customer.id)
    _wait_until(lambda: not window.customer_folder_panel._customer_load_task.is_running)

    assert window.navigation.currentRow() == MAIN_TABS.index("Kunden")

    window.navigation.setCurrentRow(MAIN_TABS.index("Übersicht"))

    assert window.navigation.currentRow() == MAIN_TABS.index("Übersicht")
    assert window.pages.currentWidget().widget() is window.work_start_panel
    assert window.work_start_panel.customer_select.current_value() is None
    assert window.work_start_panel.customer_select.search_input.text() == ""

    window.open_customer_folder_tab()

    assert window.navigation.currentRow() == MAIN_TABS.index("Kunden")
    assert window.pages.currentWidget().widget() is window.customer_folder_panel

    window.navigation.setCurrentRow(MAIN_TABS.index("Übersicht"))

    assert window.pages.currentWidget().widget() is window.work_start_panel


def test_main_window_uses_resizable_screen_friendly_size():
    assert MAIN_WINDOW_PREFERRED_SIZE == (1700, 1650)
    assert MAIN_WINDOW_MINIMUM_SIZE == (1100, 680)


def test_initial_geometry_uses_the_available_screen_instead_of_a_fixed_size():
    """Auf grossen Bildschirmen soll das Fenster nicht klein starten."""
    from PySide6.QtCore import QRect

    from getraenkeladen_tool.ui.main_window import initial_window_geometry

    grosser_bildschirm = QRect(0, 25, 2560, 1390)
    geometry = initial_window_geometry(grosser_bildschirm)

    assert geometry.width() == MAIN_WINDOW_PREFERRED_SIZE[0]
    assert geometry.height() == 1390  # volle nutzbare Hoehe, nicht die alten 860
    # zentriert, damit das Fenster nicht am Rand klebt
    assert geometry.x() == (2560 - MAIN_WINDOW_PREFERRED_SIZE[0]) // 2
    assert geometry.y() == 25


def test_initial_geometry_never_exceeds_a_small_screen():
    from PySide6.QtCore import QRect

    from getraenkeladen_tool.ui.main_window import initial_window_geometry

    kleiner_bildschirm = QRect(0, 0, 1024, 600)
    geometry = initial_window_geometry(kleiner_bildschirm)

    assert geometry.width() == 1024
    assert geometry.height() == 600
    assert geometry.x() == 0 and geometry.y() == 0


def test_minimum_size_is_capped_to_the_screen():
    """Sonst laesst sich das Fenster auf kleinen Bildschirmen nicht ganz anzeigen."""
    from PySide6.QtCore import QRect

    from getraenkeladen_tool.ui.main_window import window_minimum_size

    assert window_minimum_size(QRect(0, 0, 2560, 1390)) == MAIN_WINDOW_MINIMUM_SIZE
    assert window_minimum_size(QRect(0, 0, 1024, 600)) == (1024, 600)


def test_main_window_wraps_large_tabs_in_scroll_areas():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "QScrollArea" in source
    assert "setWidgetResizable(True)" in source
    assert "setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)" in source
    assert "self.pages.addWidget(self._scrollable_tab(" in source


def test_main_window_uses_sidebar_app_shell_instead_of_top_tabs():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "QStackedWidget" in source
    assert "AppSidebar" in source
    assert "self.sidebar = AppSidebar(MAIN_TABS)" in source
    assert "self.pages = QStackedWidget()" in source
    assert "self.navigation.currentRowChanged.connect(self.show_main_page)" in source
    assert "def show_main_page" in source
    assert "self.tabs = QTabWidget()" not in source


def test_management_uses_home_screen_instead_of_visible_admin_tabs():
    from pathlib import Path

    main_source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")
    home_source = Path("src/getraenkeladen_tool/ui/management_home_panel.py").read_text(encoding="utf-8")

    assert "ManagementHomePanel" in main_source
    assert "managementStateStack" in main_source
    assert "tabs.addTab(self.customer_panel" not in main_source
    assert "Kunden anlegen und bearbeiten" in home_source
    assert "Artikel und Preise" in home_source
    assert "Prüfpunkte" in home_source
    assert "Excel-Import" in home_source
    assert "Belegarchiv" in home_source


def test_arbeiten_shell_no_longer_wires_dashboard_as_workflow_entry():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "DashboardPanel" not in source
    assert "self.dashboard_panel" not in source
    assert "def open_customer_folder_tab" in source
    assert "def open_open_items_tab" in source
    assert "def open_checklist_tab" in source
    assert 'MAIN_TABS.index("Kunden")' in source
    assert 'MAIN_TABS.index("Bestellungen")' in source
    assert 'MAIN_TABS.index("Rechnungen")' in source
    assert 'MAIN_TABS.index("Verwaltung")' in source


def test_main_window_removes_global_header_toolbar_in_favor_of_page_headers():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "def _toolbar" not in source
    assert 'setObjectName("appToolbar")' not in source
    assert "toolbarSearch" not in source
    assert "Kunde, Rechnung oder Artikel suchen" not in source
    assert "handle_toolbar_search" not in source
    assert "show_toolbar_help" not in source
    assert "update_toolbar_primary_action" not in source
    assert "root_layout.addWidget(self._toolbar())" not in source
    assert "brandService" not in source


def test_theme_uses_winklmeier_work_tool_direction():
    assert "#f5f5f7" in APP_STYLESHEET
    assert "#0a84ff" in APP_STYLESHEET
    assert "#c4312f" in APP_STYLESHEET
    assert "guidanceBox" in APP_STYLESHEET
    assert "sectionBox" in APP_STYLESHEET
    assert "workTaskPanel" in APP_STYLESHEET
    assert "helpButton" in APP_STYLESHEET
    assert 'QPushButton[role="secondary"]' in APP_STYLESHEET
    assert "sectionTitle" in APP_STYLESHEET
    assert "documentHeaderCard" in APP_STYLESHEET
    assert 'QPushButton[role="primary"]' in APP_STYLESHEET
    assert "QWidget#heroSearchPanel" in APP_STYLESHEET
    assert "QWidget#dailyCockpitCard" in APP_STYLESHEET
    assert "QWidget#liveSummaryCard" in APP_STYLESHEET
    assert "pageHeader" in APP_STYLESHEET
    assert "actionCard" in APP_STYLESHEET
    assert "workspaceSplitter" in APP_STYLESHEET
    assert "appShell" in APP_STYLESHEET
    assert "sidebarNavigation" in APP_STYLESHEET
    assert "pageToolbar" in APP_STYLESHEET


def test_theme_uses_light_apple_like_shell_without_global_header_bar():
    assert "QWidget#appToolbar" not in APP_STYLESHEET
    assert "QLineEdit#toolbarSearch" not in APP_STYLESHEET
    assert "QWidget#appSidebar {\n    background: #ffffff;" in APP_STYLESHEET
    assert "QWidget#brandHeader" not in APP_STYLESHEET
    assert "QListWidget#sidebarNavigation::item:selected {\n    background: #f1f1f1;" in APP_STYLESHEET
    # Markenrot markiert den aktiven Bereich, wie die rote Linie auf der Website
    assert "border-left: 4px solid #d1050c;" in APP_STYLESHEET


def test_theme_uses_workshop_not_ai_card_geometry():
    assert "border-radius: 18px" not in APP_STYLESHEET
    assert "border-radius: 24px" not in APP_STYLESHEET
    assert "QWidget#workspaceCard" in APP_STYLESHEET
    assert "border-radius: 8px;" in APP_STYLESHEET
    assert "min-height: 38px" in APP_STYLESHEET


def test_layouts_support_apple_like_sidebar_labels_without_numbering():
    from pathlib import Path

    layouts = Path("src/getraenkeladen_tool/ui/layouts.py").read_text(encoding="utf-8")

    assert 'QListWidgetItem(label)' in layouts
    assert 'QListWidgetItem(f"{index:02d}  {label}")' not in layouts


def test_forms_and_tables_have_clean_work_area_treatment():
    assert "QWidget#contentSurface" in APP_STYLESHEET
    assert "QLineEdit#tableSearchField" in APP_STYLESHEET
    assert "QWidget#totalBar" in APP_STYLESHEET
    assert "QLineEdit:focus" in APP_STYLESHEET
    assert "QTableWidget::item:selected" in APP_STYLESHEET
    assert "selection-background-color: #d9ebff" in APP_STYLESHEET
    assert "selection-color: #1d1d1f" in APP_STYLESHEET
    assert "QTableWidget QLineEdit" in APP_STYLESHEET


def test_theme_modernizes_dropdown_buttons_and_calendar_popups():
    assert "QComboBox::drop-down" in APP_STYLESHEET
    assert "QDateEdit::drop-down" in APP_STYLESHEET
    assert "QComboBox::down-arrow" in APP_STYLESHEET
    assert "QDateEdit::down-arrow" in APP_STYLESHEET
    assert "QComboBox:on" in APP_STYLESHEET
    assert "QDateEdit:on" in APP_STYLESHEET
    assert "QCalendarWidget" in APP_STYLESHEET
    assert "QCalendarWidget QToolButton" in APP_STYLESHEET
    assert 'QPushButton[role="primary"]:disabled' in APP_STYLESHEET
    assert 'QPushButton[role="danger"]' in APP_STYLESHEET


def test_shared_layout_widgets_are_available():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/layouts.py").read_text(encoding="utf-8")

    assert "class PageHeader" in source
    assert "class ActionCard" in source
    assert "class ResponsiveSplitter" in source
    assert "class SidebarNavigation" in source
    assert "class PageToolbar" in source
    assert "class ContentSurface" in source
    assert "class InspectorPanel" in source
    assert 'setObjectName("pageHeader")' in source
    assert 'setObjectName("actionCard")' in source
    assert 'setObjectName("workspaceSplitter")' in source
    assert 'setObjectName("sidebarNavigation")' in source
    assert 'setObjectName("pageToolbar")' in source
    assert 'setObjectName("contentSurface")' in source
    assert 'setObjectName("inspectorPanel")' in source
    assert "class WorkspaceCard" in source
    assert 'setObjectName("workspaceCard")' in source


def test_sidebar_navigation_is_named_for_keyboard_and_accessibility():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/layouts.py").read_text(encoding="utf-8")

    assert 'self.setAccessibleName("Hauptnavigation")' in source
    assert "Qt.FocusPolicy.StrongFocus" in source
    assert 'item.setToolTip(f"{label} öffnen")' in source
    assert "item.setData(Qt.ItemDataRole.AccessibleTextRole, label)" in source
    assert "item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, f\"{label} öffnen\")" in source


def test_order_and_document_workspaces_use_named_layout_regions():
    from pathlib import Path

    order_source = Path("src/getraenkeladen_tool/ui/order_panel.py").read_text(encoding="utf-8")
    document_source = Path("src/getraenkeladen_tool/ui/document_workflow_panel.py").read_text(encoding="utf-8")

    assert "ContentSurface" in order_source
    assert "WorkspaceCard" in order_source
    assert "orderEditorWorkspace" in order_source
    assert 'setObjectName("pageFooter")' in order_source
    assert "ContentSurface" in document_source
    assert "WorkspaceCard" in document_source
    assert "tableSearchField" in document_source
    assert 'setObjectName("totalBar")' in document_source


def test_master_data_panels_use_modern_list_with_detail_layout():
    from pathlib import Path

    customer_source = Path("src/getraenkeladen_tool/ui/customer_panel.py").read_text(encoding="utf-8")
    product_source = Path("src/getraenkeladen_tool/ui/product_panel.py").read_text(encoding="utf-8")

    # Liste zuerst, Formular nur zum Anlegen/Aendern (Dolibarr-Muster Liste -> Karte).
    for source in (customer_source, product_source):
        assert "ContentSurface" in source
        assert "self.pages = AdaptiveStack()" in source
        assert "self.pages.addWidget(list_page)" in source
    assert "class ProductCard(ObjectCard)" in product_source


def test_dashboard_uses_guided_workflow_board():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/dashboard_panel.py").read_text(encoding="utf-8")

    assert "ContentSurface" in source
    assert "QGridLayout" in source
    assert "def _task_queue" in source
    assert "workflowStepButton" in source
    assert "Tagesliste" in source
    assert "setColumnStretch" in source
    assert "Demo-Beispiele" not in source


def test_order_form_gives_selection_fields_room_to_grow():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/order_panel.py").read_text(encoding="utf-8")

    assert "self.customer_select.setMinimumWidth(320)" in source
    assert "self.product_select.setMinimumWidth(320)" in source
    assert "self.order_number.setMaximumWidth(520)" in source


def test_target_state_navigation_prioritizes_customer_folder_path():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert MAIN_TABS == ("Übersicht", "Kunden", "Bestellungen", "Lieferscheine", "Rechnungen", "Verwaltung")
    assert "Heute" not in MAIN_TABS
    assert 'tabs.addTab(self.dashboard_panel, "Heute")' not in source
    assert 'tabs.addTab(self.customer_folder_panel, "Kunden")' not in source
    assert 'self.delivery_workspace = AdaptiveStack()' in source
    assert 'self.pages.addWidget(self._scrollable_tab(self.work_start_panel))' in source
    assert 'self.pages.addWidget(self._scrollable_tab(self.customer_folder_panel))' in source
    assert '"Kunde & Bestellung"' not in source
    assert '"Auftraege"' not in source
    assert 'MAIN_TABS.index("Kunden")' in source


def test_main_window_uses_real_checklist_panel_for_migration_conflicts():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "from .checklist_panel import ChecklistPanel" in source
    assert "self.checklist_panel = ChecklistPanel(session_factory=session_factory)" in source
    assert "from .management_home_panel import ManagementHomePanel" in source
    assert "self.management_home_panel = ManagementHomePanel()" in source
    assert "stack.addWidget(self.checklist_panel)" in source
    assert 'self._panel(\n            "Pruefliste"' not in source


def test_checklist_panel_exposes_concrete_resolution_actions():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/checklist_panel.py").read_text(encoding="utf-8")

    assert "resolve_price_mismatch" in source
    assert "confirm_product_alias" in source
    assert "self.product_select = SearchableSelect" in source
    assert '"useCentralPriceButton": "Zentralen Preis nutzen"' in source
    assert '"keepExcelPriceButton": "Excel-Preis behalten"' in source
    assert '"confirmProductAliasButton": "Artikel zuordnen"' in source
    assert '"useListValueButton": "Zentrale Liste nutzen"' in source
    assert '"useFolderValueButton": "Kunden-Excel nutzen"' in source
    assert 'CHECKLIST_COLUMNS = ("Priorität", "Kunde", "Problem", "Nächster Schritt")' in source
    assert "self.issue_detail_panel = InspectorPanel" in source
    assert "def update_issue_context" in source
    assert "def _set_issue_action_visibility" in source
    assert "def _priority_label" in source
    assert "def use_central_price_for_selected_issue" in source
    assert "def keep_excel_price_for_selected_issue" in source
    assert "def confirm_product_alias_for_selected_issue" in source
    assert "def use_list_value_for_selected_issue" in source
    assert "def use_folder_value_for_selected_issue" in source


def test_checklist_panel_explains_data_changing_actions_for_uncertain_users():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/checklist_panel.py").read_text(encoding="utf-8")

    assert "Prüfpunkt auswählen" in source
    assert "Nur die passenden Aktionen werden angezeigt." in source
    assert "Diese Entscheidung ändert Stammdaten oder Kundensortiment dauerhaft." in source


def test_date_fields_use_calendar_input():
    from getraenkeladen_tool.ui.customer_panel import DATE_FIELD_WIDGETS as CUSTOMER_DATE_FIELDS
    from getraenkeladen_tool.ui.order_panel import DATE_FIELD_WIDGETS as ORDER_DATE_FIELDS
    from getraenkeladen_tool.ui.report_panel import DATE_FIELD_WIDGETS as REPORT_DATE_FIELDS

    assert CUSTOMER_DATE_FIELDS == ("next_contact_date",)
    assert ORDER_DATE_FIELDS == ("delivery_date",)
    assert REPORT_DATE_FIELDS == ("target_date",)


def test_open_items_surface_shows_due_date_and_payment_method():
    from getraenkeladen_tool.ui.report_panel import OPEN_ITEMS_COLUMNS

    assert OPEN_ITEMS_COLUMNS == (
        "Kunde",
        "Rechnungsnr.",
        "Datum",
        "Fälligkeit",
        "Zahlart",
        "Betrag",
        "Offen",
        "Status",
    )


def test_brand_assets_are_available():
    assert LOGO_PATH.exists()
    assert CLAIM_PATH.exists()


def test_main_window_keeps_document_workflows_as_internal_helpers():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "DocumentPanel" not in source
    assert "self.document_workspace =" not in source
    assert "self.pages.addWidget(self._scrollable_tab(self.document_workspace))" not in source
    assert "DocumentArchivePanel" in source
    assert "DeliveryNotePanel" in source
    assert "InvoicePanel" in source


def test_order_tab_exposes_guided_order_actions():
    from getraenkeladen_tool.ui.order_panel import (
        ORDER_CONTEXT_ACTIONS,
        ORDER_GUIDANCE_STEPS,
        ORDER_HELP_TEXT,
        ORDER_PANEL_ACTIONS,
        ORDER_PANEL_SECTIONS,
    )

    assert ORDER_PANEL_ACTIONS == {
        "orderHelpButton": "?",
        "newOrderButton": "Neue Bestellung",
        "copyOrderButton": "Als neue Bestellung kopieren",
        "refreshOrderDataButton": "Daten neu laden",
        "suggestOrderNumberButton": "Vorschlagen",
        "addOrderLineButton": "Hinzufügen",
        "removeOrderLineButton": "Markierten Artikel entfernen",
        "saveOrderButton": "Bestellung speichern",
        "createDeliveryNoteFromOrderButton": "Speichern und Lieferschein erstellen",
        "createInvoiceFromOrderButton": "Rechnung erstellen",
    }
    # Artikel und Leergut als getrennte Bereiche (Rueckmeldung 2026-11-08).
    assert ORDER_PANEL_SECTIONS == (
        "Kunde und Lieferdatum",
        "Artikel (Vollgut)",
        "↩ Leergut zurück",
    )
    assert "Kunde und Lieferdatum" in ORDER_HELP_TEXT
    assert "Artikel (Vollgut)" in ORDER_HELP_TEXT
    assert "Leergut zurück" in ORDER_HELP_TEXT
    assert ORDER_GUIDANCE_STEPS == (
        "Kunde suchen und letzte Mengen als Vorlage sehen.",
        "Neue Mengen und Artikel erfassen, Leergut getrennt darunter.",
        "Bestellung speichern und danach den Lieferschein erstellen.",
    )
    assert ORDER_CONTEXT_ACTIONS == {
        "open": "Bestellung öffnen",
        "copy": "Als neue Bestellung kopieren",
        "create_delivery_note": "Lieferschein erstellen",
        "create_invoice": "Rechnung erstellen",
        "archive": "Bestellung archivieren",
    }


def test_main_window_has_dedicated_delivery_and_invoice_tabs():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "DeliveryNotePanel" in source
    assert "InvoicePanel" in source
    assert "self.delivery_note_panel" in source


def test_main_window_embeds_customer_folder_as_second_page_and_wires_actions():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "from .customer_folder_panel import CustomerFolderPanel" in source
    assert "self.customer_folder_panel = CustomerFolderPanel(session_factory=session_factory)" in source
    assert "self.pages.addWidget(self._scrollable_tab(self.customer_folder_panel))" in source
    assert "self.pages.addWidget(self._scrollable_tab(self.customer_folder_panel))" in source
    assert "self.customer_folder_panel.new_order_requested.connect(self.open_new_order_for_customer)" in source
    assert "self.order_panel.open_new_order_for_customer(customer_id)" in source
    assert "self.customer_folder_panel.delivery_note_requested.connect(self.open_delivery_note_for_order)" in source
    assert "self.customer_folder_panel.invoice_requested.connect(self.open_invoice_for_order)" in source
    assert "self.customer_folder_panel.order_open_requested.connect(self.open_order_for_id)" in source
    assert "self.customer_folder_panel.new_order_requested.connect(self.open_new_order_for_customer)" in source
    assert '"Lieferscheine"' in source
    assert '"Rechnungen"' in source


def test_customer_folder_request_opens_order_tab_not_customer_tab():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "def open_new_order_for_customer" in source
    assert "self.open_orders_tab()" in source
    assert 'self.navigation.setCurrentRow(MAIN_TABS.index("Bestellungen"))' in source
    assert "self.order_panel.open_new_order_for_customer(customer_id)" in source
    assert "self.open_customer_folder_tab()\n        self.order_panel.open_new_order_for_customer(customer_id)" not in source


def test_main_window_embeds_order_intake_inside_arbeiten_workspace():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "self.pages.addWidget(self._scrollable_tab(self.orders_workspace))" in source
    assert '"Bestellungen"' not in MAIN_TABS
    assert '"Bestellungen": (self.order_panel.refresh_orders, self.order_list_panel.refresh)' in source
    assert "self.order_panel: (self.order_panel.refresh_orders,)" not in source


def test_main_window_opens_document_workflows_as_visible_dialogs_from_customer_folder():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "QDialog" in source
    assert "self.document_dialogs" in source
    assert "def _open_document_dialog" in source
    assert "dialog.show()" in source
    assert "panel.select_order(order_id)" in source
    assert "self._open_document_dialog(DeliveryNotePanel, order_id, \"Lieferschein erstellen\")" in source
    assert "self._open_document_dialog(InvoicePanel, order_id, \"Rechnung erstellen\")" in source


def test_main_window_opens_returns_inside_arbeiten_workspace():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "def open_return_for_order" in source
    assert "self.delivery_workspace.setCurrentWidget(self.return_invoice_panel)" in source
    assert "self.return_invoice_panel.select_order(order_id)" in source
    assert "self.return_invoice_panel.document_created.connect(self.open_created_document)" in source
    assert "self.return_invoice_panel.back_requested.connect(self.open_work_start_tab)" in source


def test_work_subscreens_can_return_to_work_overview():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "self.order_panel.back_requested.connect(self._order_editor_back)" in source
    assert "self.return_invoice_panel.back_requested.connect(self.open_work_start_tab)" in source


def test_work_subscreen_back_buttons_click_to_work_overview():
    _app()
    from getraenkeladen_tool.ui.main_window import MainWindow

    window = MainWindow(session_factory=None)

    window.open_order_list()
    assert window.pages.currentWidget().widget() is window.orders_workspace
    assert window.orders_workspace.currentWidget() is window.order_list_panel
    window.open_new_order_dialog()
    assert window.orders_workspace.currentWidget() is window.order_panel
    window.order_panel.back_button.click()
    assert window.navigation.currentRow() == MAIN_TABS.index("Bestellungen")
    assert window.orders_workspace.currentWidget() is window.order_list_panel

    window.delivery_workspace.setCurrentWidget(window.return_invoice_panel)
    assert window.delivery_workspace.currentWidget() is window.return_invoice_panel
    window.return_invoice_panel.back_button.click()
    assert window.navigation.currentRow() == MAIN_TABS.index("Übersicht")
    assert window.pages.currentWidget().widget() is window.work_start_panel


def test_management_subsections_are_wired_back_to_the_management_home():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "def open_management_home" in source
    assert "self.management_workspace.setCurrentWidget(self.management_home_panel)" in source
    # Kunden: zurueck zur Verwaltung, ausser man kam aus der Kundenakte (dann dorthin).
    assert "self.customer_panel.back_requested.connect(self._customer_panel_back)" in source
    for attribute in (
        "product_panel",
        "checklist_panel",
        "settings_panel",
        "document_archive_panel",
        "company_profile_panel",
        "data_admin_panel",
    ):
        assert f"self.{attribute}.back_requested.connect(self.open_management_home)" in source


def test_management_subsection_back_buttons_return_to_the_tile_overview():
    _app()
    from getraenkeladen_tool.ui.main_window import MainWindow

    window = MainWindow(session_factory=None)

    sections_and_panels = (
        ("Kunden", window.customer_panel),
        ("Artikel", window.product_panel),
        ("Prüfpunkte", window.checklist_panel),
        ("Import", window.settings_panel),
        ("Belegarchiv", window.document_archive_panel),
        ("Firmendaten", window.company_profile_panel),
        ("Datenbank", window.data_admin_panel),
    )
    for section, panel in sections_and_panels:
        window.open_management_section(section)
        assert window.management_workspace.currentWidget() is panel
        panel.back_button.click()
        assert window.management_workspace.currentWidget() is window.management_home_panel

    # Die Lieferscheine-Instanz von DocumentArchivePanel ist ein eigener
    # Hauptbereich, kein Verwaltungs-Unterbereich - bekommt bewusst keinen Button.
    assert not hasattr(window.delivery_notes_panel, "back_button")


def test_reselecting_verwaltung_in_the_sidebar_also_returns_to_the_tile_overview():
    _app()
    from getraenkeladen_tool.ui.main_window import MainWindow

    window = MainWindow(session_factory=None)

    window.navigation.setCurrentRow(MAIN_TABS.index("Verwaltung"))
    window.open_management_section("Kunden")
    assert window.management_workspace.currentWidget() is window.customer_panel

    # currentRowChanged feuert hier nicht (die Zeile ist schon "Verwaltung") -
    # itemClicked feuert aber immer, auch beim erneuten Klick auf dieselbe Zeile.
    verwaltung_item = window.navigation.item(MAIN_TABS.index("Verwaltung"))
    window.open_navigation_item(verwaltung_item)

    assert window.management_workspace.currentWidget() is window.management_home_panel


def test_customer_tab_exposes_master_data_actions():
    from getraenkeladen_tool.ui.customer_panel import (
        CUSTOMER_COLUMNS,
        CUSTOMER_CONTEXT_ACTIONS,
        CUSTOMER_GUIDANCE_STEPS,
        CUSTOMER_PANEL_ACTIONS,
        CUSTOMER_PANEL_SECTIONS,
    )

    assert CUSTOMER_PANEL_ACTIONS == {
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
    assert CUSTOMER_PANEL_SECTIONS == ("1. Kunden erfassen", "2. Bestehende Kunden prüfen")
    assert CUSTOMER_GUIDANCE_STEPS == (
        "Neuen Kunden links eintragen oder unten einen Kunden auswählen.",
        "Mit Auswahl bearbeiten Stammdaten in das Formular laden.",
        "Änderungen können vor dem Speichern verworfen werden.",
    )
    assert CUSTOMER_CONTEXT_ACTIONS == {
        "edit": "Kunde bearbeiten",
        "archive": "Kunde archivieren",
        "restore": "Kunde wiederherstellen",
    }
    assert CUSTOMER_COLUMNS == ("Name", "Adresse", "Nächster Kontakt", "Status")


def test_product_tab_exposes_price_list_actions():
    from getraenkeladen_tool.ui.product_panel import (
        PRODUCT_CONTEXT_ACTIONS,
        PRODUCT_GUIDANCE_STEPS,
        PRODUCT_PANEL_ACTIONS,
        PRODUCT_PANEL_SECTIONS,
    )

    assert PRODUCT_PANEL_ACTIONS == {
        "newProductButton": "Neuer Artikel",
        "saveProductButton": "Artikel speichern",
        "discardProductChangesButton": "Verwerfen",
        "undoProductChangeButton": "Änderungen anzeigen",
        "refreshProductsButton": "Liste aktualisieren",
        "loadProductButton": "Auswahl bearbeiten",
        "deactivateProductButton": "Artikel deaktivieren",
        "restoreProductButton": "Artikel wiederherstellen",
    }
    assert PRODUCT_PANEL_SECTIONS == ("Artikel erfassen", "Artikelliste")
    assert PRODUCT_GUIDANCE_STEPS == (
        "Artikel mit Standardpreis pflegen.",
        "Vorhandene Artikel unten auswählen und zur Bearbeitung laden.",
        "Änderungen können vor dem Speichern verworfen werden.",
    )
    assert PRODUCT_CONTEXT_ACTIONS == {
        "edit": "Artikel bearbeiten",
        "deactivate": "Artikel deaktivieren",
        "restore": "Artikel wiederherstellen",
    }


def test_settings_tab_focuses_on_master_data_import_without_number_sequences():
    from pathlib import Path

    from getraenkeladen_tool.ui.settings_panel import SETTINGS_PANEL_ACTIONS, SETTINGS_PANEL_SECTIONS

    assert SETTINGS_PANEL_ACTIONS == {
        "chooseCustomerFileButton": "Kundenliste wählen",
        "chooseArticleFileButton": "Artikelliste wählen",
        "previewMasterDataButton": "Import prüfen",
        "importMasterDataButton": "Import starten",
    }
    assert SETTINGS_PANEL_SECTIONS == ("Excel-Stammdaten importieren",)
    source = Path("src/getraenkeladen_tool/ui/settings_panel.py").read_text(encoding="utf-8")
    assert "preview_master_data" in source
    assert "Import bestätigen" in source
    assert "preview.safety_report_text" in source
    assert '"Excel-Import",' in source
    assert "get_linked_article_path" in source
    assert "get_linked_customer_path" in source


def test_settings_panel_import_uses_a_background_task():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/settings_panel.py").read_text(encoding="utf-8")

    assert "from .background_task import BackgroundTask" in source
    assert "self._master_data_task = BackgroundTask(self)" in source
    assert "def _preview_master_data_in_background" in source
    assert "def _import_master_data_in_background" in source
    assert "def _set_import_running" in source
    assert "self._master_data_task.start(" in source


def test_master_data_panels_drop_instruction_boxes_but_keep_empty_states():
    """Q4.1: keine Anleitungskaesten mehr - die Struktur erklaert sich; Leerzustaende bleiben."""
    from pathlib import Path

    customer_source = Path("src/getraenkeladen_tool/ui/customer_panel.py").read_text(encoding="utf-8")
    product_source = Path("src/getraenkeladen_tool/ui/product_panel.py").read_text(encoding="utf-8")
    checklist_source = Path("src/getraenkeladen_tool/ui/checklist_panel.py").read_text(encoding="utf-8")

    assert "layout.addWidget(self._guidance_box())" not in customer_source
    assert "layout.addWidget(self._guidance_box())" not in product_source
    assert "Keine Prüfpunkte vorhanden." in checklist_source


def test_product_panel_hides_unit_maintenance_from_user():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/product_panel.py").read_text(encoding="utf-8")

    assert 'form.addRow("Einheit", self.unit)' not in source
    assert 'PRODUCT_COLUMNS = ("Artikel", "Artikelnummer", "Preis", "Pfand", "Status")' in source


def test_dashboard_tab_exposes_daily_guidance():
    from getraenkeladen_tool.ui.dashboard_panel import DASHBOARD_ACTIONS, DASHBOARD_CARDS, DASHBOARD_GUIDANCE_STEPS

    assert DASHBOARD_ACTIONS == {
        "dashboardHelpButton": "?",
        "newDeliveryButton": "Kunden öffnen",
        "refreshDashboardButton": "Heute aktualisieren",
    }
    assert DASHBOARD_CARDS == ("Lieferungen", "Rechnungen", "Kontakte")
    assert DASHBOARD_GUIDANCE_STEPS == (
        "Fällige Aufgabe auswählen.",
        "Kunde oder Rechnung im Kontext prüfen.",
        "Nächste Aktion direkt ausführen.",
    )


def test_dashboard_uses_cockpit_quick_actions_without_calendar():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/dashboard_panel.py").read_text(encoding="utf-8")

    assert "QCalendarWidget" not in source
    assert "ActionCard" not in source
    assert "self.quick_action_buttons" in source
    assert "Kunde oder Lieferung starten" in source
    assert "Bestellung weiterbearbeiten" in source
    assert "Rechnung oder Zahlung prüfen" in source
    assert "Blocker klären" in source
    assert "heroSearchPanel" not in source
    assert "todayContactList" not in source
    assert "Heute starten" not in source
    assert "Im Kundenordner suchen Sie den Kunden" not in source
    assert "Metz..." not in source
    assert "heroSearchQuery" not in source
    assert "Kunde & Bestellung" not in source
    assert "Zu Belegen" not in source


def test_dashboard_uses_compact_summary_rows_instead_of_tall_metric_cards():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/dashboard_panel.py").read_text(encoding="utf-8")

    assert "def _summary_panel" in source
    assert "todaySummaryPanel" in source
    assert "Überblick" in source
    assert "metricHint" in source
    assert "addLayout(self._cards_grid()" not in source


def test_dashboard_copy_matches_customer_folder_workflow():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/dashboard_panel.py").read_text(encoding="utf-8")

    assert "Kundenordner öffnen: Startet den normalen Arbeitsablauf" not in source
    assert "Kundenordner öffnen: Startet den normalen Arbeitsablauf" not in source
    assert "Kunden suchen, Hinweise sehen, Bestellung beginnen." in source
    assert "Kundenordner" not in source
    assert "Heute: Hier stehen die Aufgaben" in source


def test_work_start_primary_actions_open_customer_folder_or_customer_focus():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "customer_search_requested.connect(self.open_customer_folder_tab)" in source
    assert "customer_selected.connect(self.open_customer_focus)" in source
    assert 'MAIN_TABS.index("Kunden")' in source


def test_dashboard_quick_actions_open_customer_folder_workspace_signals():
    from pathlib import Path

    dashboard_source = Path("src/getraenkeladen_tool/ui/dashboard_panel.py").read_text(encoding="utf-8")
    main_source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "open_items_requested = Signal()" in dashboard_source
    assert "checklist_requested = Signal()" in dashboard_source
    assert "button.clicked.connect(signal.emit)" in dashboard_source
    assert "manage_orders_requested" not in dashboard_source
    assert "invoice_requested = Signal()" not in dashboard_source
    assert "open_items_requested.connect(self.open_open_items_tab)" not in main_source
    assert "checklist_requested.connect(self.open_checklist_tab)" not in main_source
    assert 'MAIN_TABS.index("Kunden")' in main_source


def test_order_manage_actions_open_delivery_or_invoice_with_selected_order():
    from pathlib import Path

    order_source = Path("src/getraenkeladen_tool/ui/order_panel.py").read_text(encoding="utf-8")
    main_source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")
    document_source = Path("src/getraenkeladen_tool/ui/document_workflow_panel.py").read_text(encoding="utf-8")

    assert "delivery_note_requested = Signal(int)" in order_source
    assert "invoice_requested = Signal(int)" in order_source
    assert '"createDeliveryNoteFromOrderButton": begriffe.SPEICHERN_UND_LIEFERSCHEIN' in order_source
    assert '"createInvoiceFromOrderButton": "Rechnung erstellen"' in order_source
    assert "self.create_delivery_note_button.clicked.connect(self.request_delivery_note_for_selected_order)" in order_source
    assert "self.create_invoice_button.clicked.connect(self.request_invoice_for_selected_order)" in order_source
    assert "delivery_note_requested.connect(self.open_delivery_note_for_order)" in main_source
    assert "invoice_requested.connect(self.open_invoice_for_order)" in main_source
    assert "def open_delivery_note_for_order" in main_source
    assert "def open_invoice_for_order" in main_source
    assert "def select_order" in document_source


def test_main_window_refreshes_tab_data_when_user_switches_tabs():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert "currentRowChanged.connect(self.refresh_current_tab)" in source
    assert "def refresh_current_tab" in source
    assert "refresh_products" in source
    assert "refresh_customers" in source


def test_main_window_refreshes_only_active_management_panel():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")

    assert '"Verwaltung": (self.refresh_active_management_panel,)' in source
    assert "self.management_workspace.currentChanged.connect(self.refresh_active_management_panel)" in source
    assert "def refresh_active_management_panel" in source
    assert '"Verwaltung": (self.customer_panel.refresh_customers, self.product_panel.refresh_products)' not in source


def test_management_panels_load_lazily_once_to_keep_tab_switch_fast():
    import ast
    from pathlib import Path

    def init_calls_refresh(source: str, class_name: str, refresh_name: str) -> bool:
        tree = ast.parse(source)
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == class_name:
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                        for call in ast.walk(item):
                            if (
                                isinstance(call, ast.Call)
                                and isinstance(call.func, ast.Attribute)
                                and call.func.attr == refresh_name
                            ):
                                return True
        return False

    main_source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")
    customer_source = Path("src/getraenkeladen_tool/ui/customer_panel.py").read_text(encoding="utf-8")
    product_source = Path("src/getraenkeladen_tool/ui/product_panel.py").read_text(encoding="utf-8")
    checklist_source = Path("src/getraenkeladen_tool/ui/checklist_panel.py").read_text(encoding="utf-8")

    assert "self._loaded_management_panels: set[QWidget] = set()" in main_source
    assert "if current_panel in self._loaded_management_panels:" in main_source
    assert "current_panel.ensure_loaded()" in main_source
    assert "self._loaded_management_panels.add(current_panel)" in main_source

    assert "self.has_loaded = False" in customer_source
    assert "def ensure_loaded" in customer_source
    assert not init_calls_refresh(customer_source, "CustomerPanel", "refresh_customers")

    assert "self.has_loaded = False" in product_source
    assert "def ensure_loaded" in product_source
    assert not init_calls_refresh(product_source, "ProductPanel", "refresh_products")

    assert "self.has_loaded = False" in checklist_source
    assert "def ensure_loaded" in checklist_source
    assert not init_calls_refresh(checklist_source, "ChecklistPanel", "refresh_products")
    assert not init_calls_refresh(checklist_source, "ChecklistPanel", "refresh_issues")


def test_checklist_shortcut_selects_subtab_before_management_refresh():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/main_window.py").read_text(encoding="utf-8")
    method_start = source.index("    def open_checklist_tab")
    method_end = source.index("    def open_orders_tab", method_start)
    method_source = source[method_start:method_end]

    assert method_source.index('self.navigation.setCurrentRow(MAIN_TABS.index("Verwaltung"))') < method_source.index(
        "self.management_workspace.setCurrentWidget(self.checklist_panel)"
    )


def test_master_data_tables_pause_repaints_during_bulk_fill():
    from pathlib import Path

    customer_source = Path("src/getraenkeladen_tool/ui/customer_panel.py").read_text(encoding="utf-8")
    product_source = Path("src/getraenkeladen_tool/ui/product_panel.py").read_text(encoding="utf-8")
    checklist_source = Path("src/getraenkeladen_tool/ui/checklist_panel.py").read_text(encoding="utf-8")

    assert "self.customers_table.setUpdatesEnabled(False)" in customer_source
    assert "self.customers_table.setUpdatesEnabled(True)" in customer_source
    assert "finally:" in customer_source

    assert "self.products_table.setUpdatesEnabled(False)" in product_source
    assert "self.products_table.setUpdatesEnabled(True)" in product_source
    assert "finally:" in product_source

    assert "self.issue_table.setUpdatesEnabled(False)" in checklist_source
    assert "self.issue_table.setUpdatesEnabled(True)" in checklist_source
    assert "finally:" in checklist_source


def test_report_tab_is_a_list_that_opens_invoice_cards():
    from pathlib import Path

    from getraenkeladen_tool.ui.report_panel import REPORT_PANEL_ACTIONS

    assert REPORT_PANEL_ACTIONS == {
        "seedDemoDataButton": "Beispieldaten anlegen",
        "openInvoiceButton": "Öffnen",
        "refreshDeliveriesButton": "Lieferliste laden",
        "refreshContactsButton": "Kontaktliste laden",
        "exportOpenItemsButton": "Als CSV-Datei",
        "exportDeliveriesButton": "Lieferliste exportieren",
        "exportContactsButton": "Kontaktliste exportieren",
    }
    source = Path("src/getraenkeladen_tool/ui/report_panel.py").read_text(encoding="utf-8")
    assert "self.invoice_status_filter = QComboBox()" in source
    assert "list_invoice_worklist" in source
    assert "invoice_open_requested = Signal(int)" in source
    assert "InspectorPanel" not in source


def test_product_panel_marks_missing_required_name_inline():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/product_panel.py").read_text(encoding="utf-8")

    assert "def _validate_product_form" in source
    assert 'setProperty("state", "error")' in source
    assert "Bitte Artikelnamen eintragen." in source
    assert "self.product_name.setFocus()" in source


@pytest.mark.stilwechsel
def test_customer_card_fields_do_not_overlap(session, tmp_path):
    """Kundenkarte: Felder im Raster duerfen sich mit echtem Stylesheet nicht ueberlagern."""
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import create_session_factory
    from getraenkeladen_tool.schemas import CustomerCreate
    from getraenkeladen_tool.services.customer_service import create_customer
    from getraenkeladen_tool.ui.main_window import MainWindow

    app = _app()
    customer = create_customer(
        session,
        CustomerCreate(
            name="Metzgerei Karl",
            folder_path=str(tmp_path / "fehlt" / "Metzgerei Karl"),
            address="Hauptstraße 4, 85354 Freising",
            delivery_notes="Hintereingang benutzen, vor 9 Uhr klingeln, Leergut im Hof abstellen",
        ),
    )
    session_factory = create_session_factory(AppConfig(base_dir=tmp_path))
    previous_stylesheet = app.styleSheet()
    app.setStyleSheet(APP_STYLESHEET)
    try:
        window = MainWindow(session_factory=session_factory)
        window.resize(1440, 860)
        window.show()
        window.open_customer_focus(customer.id)
        _wait_until(lambda: not window.customer_folder_panel._customer_load_task.is_running)
        panel = window.customer_folder_panel
        assert panel.banner.title_label.text() == "Metzgerei Karl"
        assert "Hauptstraße 4" in panel.banner.subtitle_label.text()
        assert panel.banner.status_pill.text() == "Zahlart fehlt"

        labels = [
            panel.customer_address_label,
            panel.customer_contact_label,
            panel.customer_payment_label,
            panel.customer_delivery_notes_label,
            panel.customer_folder_label,
            panel.customer_documents_label,
            panel.customer_invoice_warning_label,
        ]
        boxes = sorted((label.geometry().left(), label.geometry().top(), label.geometry().bottom()) for label in labels)
        same_column = [(a, b) for a, b in zip(boxes, boxes[1:]) if a[0] == b[0] and a[2] >= b[1]]
        assert same_column == []
    finally:
        app.setStyleSheet(previous_stylesheet)


def test_sidebar_help_button_is_reachable_from_every_area():
    # Bedienbarkeits-Audit 2026-09-02, Punkt A.2/B.3: bisher gab es
    # Kontexthilfe nur bei der Bestellaufnahme. Der Hilfe-Button in der
    # Seitenleiste ist von jedem der sechs Bereiche aus sichtbar.
    _app()
    from unittest.mock import patch
    from getraenkeladen_tool.ui.main_window import MainWindow

    window = MainWindow(session_factory=None)

    assert hasattr(window.sidebar, "help_button")

    with patch("getraenkeladen_tool.ui.main_window.QMessageBox.information") as info:
        window.sidebar.help_button.click()

    info.assert_called_once()
    args = info.call_args[0]
    assert "Übersicht" in args[2]
    assert "Verwaltung" in args[2]


def test_window_with_title_bar_stays_above_the_taskbar():
    """Windows-Test 2026-11-01: Die Titelleiste kommt zur Fenstergroesse hinzu; ohne
    Abzug verschwand der untere Fensterrand samt "Hilfe" hinter der Taskleiste."""
    from PySide6.QtCore import QMargins, QRect

    from getraenkeladen_tool.ui.main_window import window_geometry_with_frame

    bildschirm = QRect(0, 0, 1920, 1040)
    rahmen = QMargins(8, 31, 8, 8)

    geometry = window_geometry_with_frame(QRect(110, 0, 1700, 1040), rahmen, bildschirm)

    assert bildschirm.contains(geometry.adjusted(-8, -31, 8, 8))
    assert geometry.width() == 1700  # Breite passt, sie bleibt
    assert geometry.height() == 1040 - 31 - 8


def test_window_smaller_than_the_screen_keeps_its_size_and_stays_centered():
    from PySide6.QtCore import QMargins, QRect

    from getraenkeladen_tool.ui.main_window import window_geometry_with_frame

    geometry = window_geometry_with_frame(QRect(320, 120, 1280, 800), QMargins(8, 31, 8, 8), QRect(0, 0, 1920, 1040))

    assert geometry.size().toTuple() == (1280, 800)
    assert geometry.center().x() == QRect(0, 0, 1920, 1040).center().x()


def test_imported_articles_show_up_in_a_list_that_was_already_open_and_in_the_order_form(tmp_path):
    from openpyxl import Workbook

    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import bootstrap_database, create_session_factory
    from getraenkeladen_tool.ui.main_window import MainWindow

    _app()
    config = AppConfig(base_dir=tmp_path / "db")
    bootstrap_database(config)
    window = MainWindow(session_factory=create_session_factory(config))
    window.navigation.setCurrentRow(MAIN_TABS.index("Verwaltung"))
    # So ist es beim ersten Start: Erst sieht man die leere Liste, dann importiert man.
    window.open_management_section("Artikel")
    assert window.product_panel.products_table.rowCount() == 0

    article_path = tmp_path / "Artikel Liste Preise.xlsx"
    workbook = Workbook()
    workbook.active.title = "Tabelle1"
    workbook.active.append(["Prudukt Bezeichnung", "Pfand", "Liefer Preis"])
    workbook.active.append(["Cola 20x0,5", 3.1, 15.5])
    workbook.save(article_path)

    window.open_management_section("Import")
    panel = window.settings_panel
    panel._link_article_file(article_path)
    _wait_until(lambda: not panel._article_link_task.is_running)
    _wait_until(lambda: not panel._auto_sync_task.is_running)

    window.open_management_section("Artikel")
    assert window.product_panel.products_table.rowCount() == 1
    assert [product.name for product in window.order_panel.products_by_id.values()] == ["Cola 20x0,5"]



def test_full_reset_empties_lists_that_were_already_open(tmp_path, monkeypatch):
    import getraenkeladen_tool.ui.data_admin_panel as data_admin_module
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import bootstrap_database, create_session_factory
    from getraenkeladen_tool.schemas import ProductCreate
    from getraenkeladen_tool.services.product_service import create_product
    from getraenkeladen_tool.ui.main_window import MainWindow

    _app()
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    session_factory = create_session_factory(config)
    session = session_factory()
    create_product(session, ProductCreate(name="Cola 20x0,5", unit="Kiste", standard_price_cents=1550))
    session.close()
    window = MainWindow(session_factory=session_factory)
    window.navigation.setCurrentRow(MAIN_TABS.index("Verwaltung"))
    window.open_management_section("Artikel")
    assert window.product_panel.products_table.rowCount() == 1

    panel = window.data_admin_panel
    monkeypatch.setattr(panel, "_confirm", lambda *_args: True)
    monkeypatch.setattr(panel, "_confirm_reset_word", lambda: True)
    monkeypatch.setattr(data_admin_module, "report", lambda *_args: None)
    panel.reset_all_data()

    window.open_management_section("Artikel")
    assert window.product_panel.products_table.rowCount() == 0
    assert window.order_panel.products_by_id == {}


def _fenster_fuer_update(monkeypatch):
    import getraenkeladen_tool.ui.main_window as modul

    _app()
    window = modul.MainWindow(session_factory=None)
    gestartet = []
    monkeypatch.setattr(modul, "starte_setup", gestartet.append)
    return modul, window, gestartet


def test_update_startet_das_setup_und_schliesst_das_programm_ohne_zweite_nachfrage(monkeypatch, tmp_path):
    _modul, window, gestartet = _fenster_fuer_update(monkeypatch)
    nachfragen = []
    monkeypatch.setattr(window, "confirm_leave_current_work", lambda: nachfragen.append(True) or True)
    window.show()

    window.installiere_update(tmp_path / "Setup.exe")

    assert gestartet == [tmp_path / "Setup.exe"]
    assert len(nachfragen) == 1
    assert window.isVisible() is False


def test_update_wartet_wenn_ungespeicherte_arbeit_nicht_verlassen_wird(monkeypatch, tmp_path):
    _modul, window, gestartet = _fenster_fuer_update(monkeypatch)
    monkeypatch.setattr(window, "confirm_leave_current_work", lambda: False)
    window.show()

    window.installiere_update(tmp_path / "Setup.exe")

    assert gestartet == []
    assert window.isVisible() is True
    window.hide()


def test_programm_bleibt_offen_wenn_das_setup_nicht_startet(monkeypatch, tmp_path):
    modul, window, _gestartet = _fenster_fuer_update(monkeypatch)

    def scheitert(_setup):
        raise OSError("gesperrt")

    monkeypatch.setattr(modul, "starte_setup", scheitert)
    monkeypatch.setattr(window, "confirm_leave_current_work", lambda: True)
    window.show()

    window.installiere_update(tmp_path / "Setup.exe")

    assert window.isVisible() is True
    assert "gesperrt" in window.message_bar.text_label.text()
    window.hide()


def test_einstellungen_zeigen_den_update_bereich_und_melden_neue_versionen(monkeypatch):
    _modul, window, _gestartet = _fenster_fuer_update(monkeypatch)

    window.program_settings_panel.update_bereich.neue_version_gefunden.emit("0.1.3")

    assert "0.1.3" in window.message_bar.text_label.text()
    # Der Hinweis bleibt stehen, bis man ihn wegklickt (verschwand frueher nach 6 Sekunden).
    assert not window.message_bar._timer.isActive()
    window.message_bar.show_message("Gespeichert.", "info")
    assert window.message_bar._timer.isActive()
