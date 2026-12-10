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


def test_main_window_shell_uses_sidebar_scroll_areas_and_management_home():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QScrollArea, QStackedWidget

    from getraenkeladen_tool.ui.checklist_panel import ChecklistPanel
    from getraenkeladen_tool.ui.layouts import AppSidebar
    from getraenkeladen_tool.ui.main_window import MainWindow
    from getraenkeladen_tool.ui.management_home_panel import ManagementHomePanel

    _app()
    window = MainWindow(session_factory=None)

    assert isinstance(window.sidebar, AppSidebar)
    assert isinstance(window.pages, QStackedWidget)
    assert not hasattr(window, "dashboard_panel")
    assert not hasattr(window, "tabs")
    assert isinstance(window.management_home_panel, ManagementHomePanel)
    assert isinstance(window.checklist_panel, ChecklistPanel)

    for index in range(window.pages.count()):
        page = window.pages.widget(index)
        assert isinstance(page, QScrollArea)
        assert page.widgetResizable() is True
        assert page.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff

    assert window.navigation.accessibleName() == "Hauptnavigation"
    assert window.navigation.focusPolicy() == Qt.FocusPolicy.StrongFocus
    labels = [window.navigation.item(i).text() for i in range(window.navigation.count())]
    assert labels == list(MAIN_TABS)
    for i, label in enumerate(MAIN_TABS):
        item = window.navigation.item(i)
        assert item.data(Qt.ItemDataRole.AccessibleTextRole) == label
        assert item.data(Qt.ItemDataRole.AccessibleDescriptionRole) == f"{label} öffnen"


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


def test_shared_layout_widgets_and_panels_expose_expected_controls():
    from getraenkeladen_tool.ui.checklist_panel import CHECKLIST_COLUMNS, ChecklistPanel
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel
    from getraenkeladen_tool.ui.layouts import (
        ActionCard,
        AdaptiveStack,
        ContentSurface,
        InspectorPanel,
        PageHeader,
        PageToolbar,
        ResponsiveSplitter,
        SidebarNavigation,
        WorkspaceCard,
    )
    from getraenkeladen_tool.ui.product_panel import PRODUCT_COLUMNS, ProductCard, ProductPanel

    _app()
    assert PageHeader("Titel").objectName() == "pageHeader"
    assert ActionCard("Aktion", "Text").objectName() == "actionCard"
    assert ResponsiveSplitter().objectName() == "workspaceSplitter"
    assert SidebarNavigation(["Übersicht"]).objectName() == "sidebarNavigation"
    assert PageToolbar().objectName() == "pageToolbar"
    assert ContentSurface().objectName() == "contentSurface"
    assert InspectorPanel("Detail").objectName() == "inspectorPanel"
    assert WorkspaceCard("Bereich").objectName() == "workspaceCard"

    checklist = ChecklistPanel(session_factory=None)
    assert CHECKLIST_COLUMNS == ("Priorität", "Kunde", "Problem", "Nächster Schritt")
    assert isinstance(checklist.issue_detail_panel, InspectorPanel)
    assert checklist.use_central_price_button.text() == "Zentralen Preis nutzen"
    assert checklist.keep_excel_price_button.text() == "Excel-Preis behalten"
    assert checklist.confirm_product_alias_button.text() == "Artikel zuordnen"
    assert checklist.use_list_value_button.text() == "Zentrale Liste nutzen"
    assert checklist.use_folder_value_button.text() == "Kunden-Excel nutzen"

    customer_panel = CustomerPanel(session_factory=None)
    product_panel = ProductPanel(session_factory=None)
    assert isinstance(customer_panel.pages, AdaptiveStack)
    assert isinstance(product_panel.pages, AdaptiveStack)
    assert PRODUCT_COLUMNS == ("Artikel", "Artikelnummer", "Preis", "Pfand", "Status")
    assert issubclass(ProductCard, object)
    assert customer_panel.has_loaded is False
    assert product_panel.has_loaded is False
    assert checklist.has_loaded is False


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


def test_main_window_navigation_wires_customer_orders_and_returns():
    from getraenkeladen_tool.ui.main_window import MainWindow

    _app()
    window = MainWindow(session_factory=None)

    # Kundenordner -> Neue Bestellung wechselt in den Bereich Bestellungen
    window.open_new_order_for_customer(1)
    assert window.navigation.currentRow() == MAIN_TABS.index("Bestellungen")
    assert window.orders_workspace.currentWidget() is window.order_panel

    # Pruefpunkte-Direktweg wechselt erst in Verwaltung, dann auf Pruefpunkte
    window.open_checklist_tab()
    assert window.navigation.currentRow() == MAIN_TABS.index("Verwaltung")
    assert window.management_workspace.currentWidget() is window.checklist_panel

    # Ruecklauf oeffnet ReturnInvoicePanel im Lieferscheine-Bereich
    window.open_return_for_order(1)
    assert window.navigation.currentRow() == MAIN_TABS.index("Lieferscheine")
    assert window.delivery_workspace.currentWidget() is window.return_invoice_panel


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


def test_settings_tab_uses_background_tasks_for_master_data_import():
    from getraenkeladen_tool.ui.background_task import BackgroundTask
    from getraenkeladen_tool.ui.settings_panel import SETTINGS_PANEL_ACTIONS, SETTINGS_PANEL_SECTIONS, SettingsPanel

    _app()
    assert SETTINGS_PANEL_ACTIONS == {
        "chooseCustomerFileButton": "Kundenliste wählen",
        "chooseArticleFileButton": "Artikelliste wählen",
        "previewMasterDataButton": "Import prüfen",
        "importMasterDataButton": "Import starten",
    }
    assert SETTINGS_PANEL_SECTIONS == ("Excel-Stammdaten importieren",)
    panel = SettingsPanel(session_factory=None)
    assert isinstance(panel._master_data_task, BackgroundTask)


def test_report_tab_is_a_list_that_opens_invoice_cards():
    from PySide6.QtWidgets import QComboBox

    from getraenkeladen_tool.ui.report_panel import REPORT_PANEL_ACTIONS, ReportPanel

    _app()
    assert REPORT_PANEL_ACTIONS == {
        "seedDemoDataButton": "Beispieldaten anlegen",
        "openInvoiceButton": "Öffnen",
        "refreshDeliveriesButton": "Lieferliste laden",
        "refreshContactsButton": "Kontaktliste laden",
        "exportOpenItemsButton": "Als CSV-Datei",
        "exportDeliveriesButton": "Lieferliste exportieren",
        "exportContactsButton": "Kontaktliste exportieren",
    }
    panel = ReportPanel(session_factory=None)
    assert isinstance(panel.invoice_status_filter, QComboBox)
    assert hasattr(panel, "invoice_open_requested")


def test_product_panel_marks_missing_required_name_inline():
    from getraenkeladen_tool.ui.product_panel import ProductPanel

    _app()
    panel = ProductPanel(session_factory=None)
    panel.product_name.setText("")
    assert panel._validate_product_form() is False
    assert panel.product_name.property("state") == "error"
    assert "Artikelnamen" in panel.status_label.text()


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
