import logging
from datetime import date, datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import QEvent, QMargins, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .checklist_panel import ChecklistPanel
from .company_profile_panel import CompanyProfilePanel
from .customer_folder_panel import CustomerFolderPanel
from .data_admin_panel import DataAdminPanel
from .customer_panel import CustomerPanel
from .document_archive_panel import DocumentArchivePanel
from .document_workflow_panel import DeliveryNotePanel, InvoicePanel, ReturnInvoicePanel
from .layouts import AdaptiveStack, AppSidebar, set_button_role
from .management_home_panel import ManagementHomePanel
from .theme import stylesheet_for_scale
from ..services.workload_service import get_workload_summary
from ..services.abo_service import abo_bestellungen_anlegen, faellige_abo_vorschlaege
from ..services.arbeitsplatz_service import database_change_token
from .abo_dialog import ask_abo_orders
from ..models import Document
from .cards.document_cards import DeliveryNoteCard, InvoiceCard
from .cards.order_card import OrderCard
from .components.banner import ObjectBanner
from .components.icons import app_icon
from .components.message_bar import MessageBar, notify
from .components.quick_search_dialog import QuickSearchDialog
from .components.screen_fit import fit_to_screen, scrollable
from .order_list_panel import OrderListPanel
from .order_panel import OrderPanel
from ..vorgaenge.programm_update import starte_setup
from .product_panel import ProductPanel
from .program_settings_panel import ProgramSettingsPanel
from ..services.backup_service import create_exit_backup
from ..services.settings_service import LAST_BACKUP_SETTING_KEY, get_auto_backup_target, set_lock_date, set_setting
from ..services.evaluation_service import export_invoice_register
from ..services.pruef_service import MONATSNAMEN, monatsabschluss_pruefungen, offener_monatsabschluss
from .components.list_export import export_folder
from .geld_dialogs import MonthEndDialog
from .date_input import to_display_date
from .file_open import open_in_file_manager
from .evaluation_panel import EvaluationPanel
from .datenpflege_panel import DatenpflegePanel
from ..services.settings_service import (
    WINDOW_SIZE_OPTIONS,
    font_scale_for,
    get_datev_folder,
    get_font_size_option,
    get_window_size_option,
)
from .report_panel import ReportPanel
from .settings_panel import SettingsPanel
from .work_start_panel import WorkStartPanel


# Navigation nach Objekten: Der Anwender waehlt zuerst, womit er arbeitet, und
# nicht, in welchem Arbeitsmodus er ist.
APP_TITLE = "Getränke Winklmeier"
MAIN_TABS = (
    "Übersicht",
    "Kunden",
    "Bestellungen",
    "Lieferscheine",
    "Rechnungen",
    "Verwaltung",
)
# Immer ueber den "Hilfe"-Button in der Seitenleiste erreichbar, nicht nur auf
# einzelnen Seiten (Bedienbarkeits-Audit 2026-09-02, Punkt A.2/B.3). Die
# ausfuehrlichere Fassung steht in docs/bedienhilfe.md.
GENERAL_HELP_TEXT = (
    "Sechs Bereiche in der Seitenleiste:\n"
    "Übersicht – Kunde suchen, Bestellung starten, Lieferscheine ohne Rechnung abrechnen.\n"
    "Kunden – Kundenakte: Adresse, Kontakt, letzte Mengen, frühere Bestellungen, Kundenordner.\n"
    "Bestellungen – Liste aller Bestellungen mit Zustand (Bestellt, Geliefert, Berechnet).\n"
    "Lieferscheine – erstellte Lieferscheine finden, Rücklauf abrechnen.\n"
    "Rechnungen – offene Posten, Zahlungen erfassen, Rechnungen stornieren.\n"
    "Verwaltung – seltener genutzte Pflegeaufgaben (Stammdaten, Excel-Import, Belegarchiv, "
    "Firmendaten & E-Rechnung, Einstellungen, Sicherung).\n\n"
    "Normaler Ablauf: Kunde suchen → Neue Bestellung → „Speichern und Lieferschein erstellen“ → "
    "Rücklauf abrechnen (Rechnung) → Zahlung erfassen.\n\n"
    "Jede Karte zeigt oben, wo der Vorgang steht: Bestellt → Geliefert → Berechnet → Bezahlt. "
    "Bestellt = gespeichert, noch ohne Lieferschein. Geliefert = Lieferschein erstellt, noch ohne "
    "Rechnung. Berechnet = Rechnung erstellt. „Offen“ heißt immer: noch nicht bezahlt.\n\n"
    "Graue Knöpfe unter einer Liste werden aktiv, sobald eine Zeile angeklickt ist.\n\n"
    "Heute zu klären (Übersicht) zeigt, was ansteht – Doppelklick führt hin.\n\n"
    "Tastatur: Strg+F springt ins Suchfeld, Strg+N beginnt etwas Neues (Bestellung, Kunde, Artikel), "
    "Strg+S speichert, Esc geht einen Schritt zurück. Strg+1 bis Strg+6 wechseln den Bereich "
    "(Strg+1 = Übersicht … Strg+6 = Verwaltung). Die Kürzel stehen auch als Hinweis an den Knöpfen, "
    "wenn die Maus kurz darauf stehen bleibt.\n\n"
    "Schrift zu klein? Verwaltung → Einstellungen → Schriftgröße „Groß“ oder „Sehr groß“.\n\n"
    "Drucken: Lieferschein oder Rechnung öffnen und „Drucken“ klicken – das PDF geht "
    "auf, dort wie gewohnt drucken. Es kommt ohne Briefkopf, weil das Briefbogenpapier "
    "im Drucker ihn schon hat (umstellbar unter Verwaltung → Einstellungen). „PDF“ "
    "öffnet die abgelegte Datei mit Briefbogen – die zum Mailen. Alle Lieferscheine eines "
    "Tages auf einmal: „Tagesdruck heute“ auf der Übersicht oder „Tagesdruck …“ bei den Lieferscheinen.\n\n"
    "Neuer Kunde: unter „Kunden“ oben rechts „Neuer Kunde“. Name und Zahlart reichen, "
    "der Kundenordner wird selbst angelegt.\n\n"
    "Begriffe: Rücklauf = der Lieferschein kommt vom Fahrer zurück, danach wird die "
    "Rechnung geschrieben. Rest ausbuchen = ein kleiner Restbetrag wird nicht mehr "
    "eingefordert (z. B. Skonto). Stornieren = eine falsche Rechnung wird durch eine "
    "Gutschrift aufgehoben.\n\n"
    "Eine berechnete Bestellung ist schreibgeschützt. Fehler auf einer Rechnung werden "
    "über \"Rechnung stornieren\" (Gutschrift) korrigiert.\n\n"
    "Kunden und Artikel werden nie hart gelöscht, sondern archiviert – über \"Wiederherstellen\" "
    "jederzeit zurückholbar. Nur unter Verwaltung → „Daten löschen & zurücksetzen“ lässt sich wirklich unwiderruflich "
    "löschen, extra abgesichert mit doppelter Bestätigung."
)
# Wunschgroesse beim Start. Sie ist bewusst so hoch, dass die laengsten Seiten
# (Bestellaufnahme, Stammdaten) auf grossen Bildschirmen ohne Scrollen passen,
# und wird auf die nutzbare Bildschirmflaeche begrenzt.
MAIN_WINDOW_PREFERRED_SIZE = (1700, 1650)
MAIN_WINDOW_MINIMUM_SIZE = (1100, 680)
BRAND_DIR = Path(__file__).resolve().parents[3] / "assets" / "brand"
LOGO_PATH = BRAND_DIR / "logo_winklmeier.png"
CLAIM_PATH = BRAND_DIR / "wir-bringens-einfach-schwarz.png"


def initial_window_geometry(available: QRect, size_option: str = "automatisch") -> QRect:
    """Startgroesse und -position aus der nutzbaren Bildschirmflaeche.

    Eine fest verdrahtete Groesse laesst auf grossen Bildschirmen viel Platz
    ungenutzt und zwingt zum Vergroessern. Das Fenster nimmt deshalb so viel
    Flaeche, wie der Bildschirm hergibt, hoechstens aber die Wunschgroesse. Es
    wird zentriert, damit es nicht am Rand klebt.
    """
    sizes = {key: size for key, _label, size in WINDOW_SIZE_OPTIONS}
    preferred = sizes.get(size_option) or MAIN_WINDOW_PREFERRED_SIZE
    width = min(preferred[0], available.width())
    height = min(preferred[1], available.height())
    left = available.x() + (available.width() - width) // 2
    top = available.y() + (available.height() - height) // 2
    return QRect(left, top, width, height)


def window_geometry_with_frame(wanted: QRect, frame: QMargins, available: QRect) -> QRect:
    """Fensterflaeche so, dass auch Titelleiste und Rand auf den Bildschirm passen.

    Qt rechnet die Groesse ohne Rahmen. Bei "so gross wie moeglich" laege der untere
    Fensterrand sonst um die Titelleiste hoeher als der Bildschirm: hinter der Taskleiste.
    """
    free_width = available.width() - frame.left() - frame.right()
    free_height = available.height() - frame.top() - frame.bottom()
    width = min(wanted.width(), free_width)
    height = min(wanted.height(), free_height)
    left = available.x() + frame.left() + (free_width - width) // 2
    top = available.y() + frame.top() + (free_height - height) // 2
    return QRect(left, top, width, height)


def window_minimum_size(available: QRect) -> tuple[int, int]:
    """Mindestgroesse, begrenzt auf den Bildschirm.

    Auf kleinen oder stark skalierten Bildschirmen darf die Mindestgroesse nicht
    groesser als die nutzbare Flaeche sein, sonst laesst sich das Fenster nicht
    mehr vollstaendig anzeigen.
    """
    return (
        min(MAIN_WINDOW_MINIMUM_SIZE[0], available.width()),
        min(MAIN_WINDOW_MINIMUM_SIZE[1], available.height()),
    )


def _available_screen_geometry() -> QRect:
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return QRect(0, 0, *MAIN_WINDOW_PREFERRED_SIZE)
    return screen.availableGeometry()


class MainWindow(QMainWindow):
    def __init__(self, session_factory=None, config=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.config = config
        self.setWindowTitle(APP_TITLE)
        available = _available_screen_geometry()
        self.setMinimumSize(*window_minimum_size(available))
        self.window_size_option = self._stored_window_size_option()
        # "Ganzer Bildschirm" wird beim Anzeigen maximiert (siehe app.main).
        self.start_maximized = self.window_size_option == "maximiert"
        self.setGeometry(initial_window_geometry(available, self.window_size_option))
        self._frame_fitted = False
        self.document_dialogs: list[QDialog] = []

        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.work_start_panel = WorkStartPanel(session_factory=session_factory)
        self.customer_folder_panel = CustomerFolderPanel(session_factory=session_factory)
        self.order_panel = OrderPanel(session_factory=session_factory)
        self.order_list_panel = OrderListPanel(session_factory=session_factory)
        self.order_card = OrderCard(session_factory=session_factory)
        self.delivery_note_panel = DeliveryNotePanel(session_factory=session_factory)
        self.invoice_panel = InvoicePanel(session_factory=session_factory, datev_upload_dir=self.datev_upload_dir())
        self.return_invoice_panel = ReturnInvoicePanel(
            session_factory=session_factory, datev_upload_dir=self.datev_upload_dir()
        )
        self.customer_panel = CustomerPanel(session_factory=session_factory)
        self.product_panel = ProductPanel(session_factory=session_factory)
        self.open_items_panel = ReportPanel(session_factory=session_factory, datev_upload_dir=self.datev_upload_dir())
        self.invoice_card = InvoiceCard(session_factory=session_factory, datev_upload_dir=self.datev_upload_dir())
        self.delivery_note_card = DeliveryNoteCard(session_factory=session_factory)
        self.document_archive_panel = DocumentArchivePanel(session_factory=session_factory)
        # Eigene Instanz: Der Lieferschein-Bereich zeigt dieselbe Liste, aber
        # dauerhaft auf Lieferscheine gefiltert. Ein Widget kann nur in einem
        # Stapel gleichzeitig haengen.
        self.delivery_notes_panel = DocumentArchivePanel(
            session_factory=session_factory,
            document_type_filter="Lieferschein",
            page_title="Lieferscheine",
            page_subtitle="Erstellte Lieferscheine finden, Datei öffnen oder den Rücklauf abrechnen.",
        )
        self.settings_panel = SettingsPanel(session_factory=session_factory)
        self.checklist_panel = ChecklistPanel(session_factory=session_factory)
        self.company_profile_panel = CompanyProfilePanel(session_factory=session_factory)
        self.data_admin_panel = DataAdminPanel(session_factory=session_factory, config=config)
        self.program_settings_panel = ProgramSettingsPanel(session_factory=session_factory)
        self.evaluation_panel = EvaluationPanel(session_factory=session_factory)
        self.datenpflege_panel = DatenpflegePanel(session_factory=session_factory)
        self.management_home_panel = ManagementHomePanel()
        self.orders_workspace = self._orders_workspace()
        self.invoices_workspace = AdaptiveStack()
        self.invoices_workspace.setObjectName("invoicesStateStack")
        self.invoices_workspace.addWidget(self.open_items_panel)
        self.invoices_workspace.addWidget(self.invoice_card)
        self.delivery_workspace = self._delivery_workspace()
        self.management_workspace = self._management_workspace()
        self._loaded_management_panels: set[QWidget] = set()
        self.refreshable_panels = {
            "Übersicht": (self.work_start_panel.refresh,),
            "Kunden": (self.customer_folder_panel.refresh_customers,),
            "Bestellungen": (self.order_panel.refresh_orders, self.order_list_panel.refresh),
            "Lieferscheine": (self.refresh_active_delivery_panel,),
            "Rechnungen": (self.open_items_panel.refresh_all_lists,),
            "Verwaltung": (self.refresh_active_management_panel,),
        }

        self.customer_folder_panel.new_order_requested.connect(self.open_new_order_for_customer)
        self.customer_folder_panel.order_open_requested.connect(self.open_order_for_id)
        self.customer_folder_panel.delivery_note_requested.connect(self.open_delivery_note_for_order)
        self.customer_folder_panel.invoice_requested.connect(self.open_invoice_for_order)
        self.order_panel.back_requested.connect(self._order_editor_back)
        self.order_panel.order_saved.connect(self.open_order_for_id)
        self.order_card.back_requested.connect(self.open_order_list)
        self.order_card.edit_requested.connect(self.edit_order)
        self.order_card.copy_requested.connect(self.copy_order_as_new)
        self.order_card.delivery_note_requested.connect(self.open_delivery_note_for_order)
        self.order_card.invoice_requested.connect(self.open_invoice_for_order)
        self.order_card.return_requested.connect(self.open_return_for_order)
        self.order_card.document_requested.connect(self.open_document_card)
        self.order_card.customer_requested.connect(self.open_customer_focus)
        self.order_card.changed.connect(self.order_list_panel.refresh)
        self.order_list_panel.order_open_requested.connect(self.open_order_for_id)
        self.order_list_panel.new_order_requested.connect(self.choose_customer_for_new_order)
        self.order_panel.delivery_note_requested.connect(self.open_delivery_note_for_order)
        self.order_panel.invoice_requested.connect(self.open_invoice_for_order)
        self.document_archive_panel.document_open_requested.connect(self.open_document_from_archive)
        self.document_archive_panel.order_open_requested.connect(self.open_order_for_id)
        self.delivery_notes_panel.document_open_requested.connect(self.open_document_from_archive)
        self.delivery_notes_panel.order_open_requested.connect(self.open_order_for_id)
        self.delivery_notes_panel.return_requested.connect(self.open_return_for_order)
        self.delivery_notes_panel.document_card_requested.connect(self.open_document_card)
        self.document_archive_panel.document_card_requested.connect(self.open_document_card)
        self.open_items_panel.invoice_open_requested.connect(self.open_document_card)
        for card in (self.invoice_card, self.delivery_note_card):
            card.order_requested.connect(self.open_order_for_id)
            card.document_requested.connect(self.open_document_card)
            card.customer_requested.connect(self.open_customer_focus)
        self.invoice_card.back_requested.connect(self.show_invoice_list)
        self.invoice_card.changed.connect(self.open_items_panel.refresh_open_items)
        self.delivery_note_card.back_requested.connect(self.show_delivery_note_list)
        self.delivery_note_card.return_requested.connect(self.open_return_for_order)
        self.work_start_panel.customer_search_requested.connect(self.open_customer_folder_tab)
        self.work_start_panel.customer_selected.connect(self.open_customer_focus)
        self.work_start_panel.return_selected.connect(self.open_return_for_order)
        self.work_start_panel.order_selected.connect(self.open_order_for_id)
        self.open_items_panel.order_open_requested.connect(self.open_order_for_id)
        self.data_admin_panel.cancel_invoice_requested.connect(self.cancel_invoice_from_admin)
        self.work_start_panel.open_orders_requested.connect(lambda: self.open_order_list("offen"))
        self.work_start_panel.open_returns_requested.connect(self.open_open_returns)
        self.work_start_panel.open_invoices_requested.connect(self.open_open_items_tab)
        self.return_invoice_panel.back_requested.connect(self.open_work_start_tab)
        self.return_invoice_panel.document_created.connect(self.open_created_document)
        self.management_home_panel.route_requested.connect(self.open_management_section)
        self.customer_panel.back_requested.connect(self._customer_panel_back)
        self.customer_panel.customer_card_requested.connect(self._open_customer_card_from_admin)
        self.customer_panel.customers_changed.connect(self.refresh_after_master_data_import)
        self.customer_folder_panel.edit_customer_requested.connect(self.edit_customer_from_folder)
        self.customer_folder_panel.new_customer_requested.connect(self.new_customer_from_folder)
        self.work_start_panel.clarify_requested.connect(self.open_clarify_target)
        self.work_start_panel.prepare_order_requested.connect(self.open_new_order_for_customer)
        self._return_to_customer_id: int | None = None
        self._return_to_customer_page = False
        self.product_panel.back_requested.connect(self.open_management_home)
        self.checklist_panel.back_requested.connect(self.open_management_home)
        self.settings_panel.back_requested.connect(self.open_management_home)
        self.settings_panel.master_data_changed.connect(self.refresh_after_master_data_import)
        self._update_wird_installiert = False
        update_bereich = self.program_settings_panel.update_bereich
        update_bereich.neue_version_gefunden.connect(self._zeige_neue_version)
        update_bereich.installation_angefordert.connect(self.installiere_update)
        self.document_archive_panel.back_requested.connect(self.open_management_home)
        self.company_profile_panel.back_requested.connect(self.open_management_home)
        self.data_admin_panel.back_requested.connect(self.open_management_home)
        self.data_admin_panel.master_data_changed.connect(self.refresh_after_master_data_import)
        self.program_settings_panel.back_requested.connect(self.open_management_home)
        self.evaluation_panel.back_requested.connect(self.open_management_home)
        self.evaluation_panel.add_section(self.open_items_panel.day_lists_section)
        self.datenpflege_panel.back_requested.connect(self.open_management_home)
        self.datenpflege_panel.customer_requested.connect(self.open_customer_form_from_admin)
        self.datenpflege_panel.product_requested.connect(self.open_product_card_from_admin)
        self.program_settings_panel.window_size_changed.connect(self.apply_window_size)
        self.program_settings_panel.font_size_changed.connect(self.apply_font_size)
        # Beim Start nur anfassen, wenn groessere Schrift gewaehlt ist.
        if self._stored_font_size_option() != "normal":
            self.apply_font_size(self._stored_font_size_option())
        self.program_settings_panel.default_datev_folder = self.default_datev_upload_dir()
        self.program_settings_panel.datev_folder_changed.connect(self.apply_datev_folder)
        # Auch die Sammelabrechnung ("wie geliefert") legt Rechnungen an - bisher ohne DATEV-Kopie.
        self.apply_datev_folder()

        app_shell = QWidget()
        app_shell.setObjectName("appShell")
        shell_layout = QHBoxLayout(app_shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        self.sidebar = AppSidebar(MAIN_TABS)
        self.sidebar.help_requested.connect(self.show_general_help)
        self.navigation = self.sidebar.navigation
        self.navigation.leave_guard = self.confirm_leave_current_work
        self.pages = QStackedWidget()
        self.pages.addWidget(self._scrollable_tab(self.work_start_panel))
        self.pages.addWidget(self._scrollable_tab(self.customer_folder_panel))
        self.pages.addWidget(self._scrollable_tab(self.orders_workspace))
        self.pages.addWidget(self._scrollable_tab(self.delivery_workspace))
        self.pages.addWidget(self._scrollable_tab(self.invoices_workspace))
        self.pages.addWidget(self._scrollable_tab(self.management_workspace))
        self.navigation.currentRowChanged.connect(self.show_main_page)
        self.navigation.currentRowChanged.connect(self.refresh_current_tab)
        self.navigation.itemClicked.connect(self.open_navigation_item)
        self.management_workspace.currentChanged.connect(self.refresh_active_management_panel)
        shell_layout.addWidget(self.sidebar)
        shell_layout.addWidget(self.pages, 1)
        root_layout.addWidget(app_shell, 1)
        # Meldungsleiste schwebt oben ueber dem Inhalt (Dolibarr: setEventMessages).
        self.message_bar = MessageBar(self)
        self._install_shortcuts()
        self.setWindowIcon(app_icon())
        self._connect_window_title()
        # Mehrplatz-Live-Sync: prueft leise auf fremde Aenderungen (NAS / zweiter PC).
        self._last_db_token = database_change_token(self.config.database_path if self.config is not None else None)
        self._live_sync_timer = QTimer(self)
        self._live_sync_timer.setInterval(15_000)
        self._live_sync_timer.timeout.connect(self.check_external_database_changes)
        app_instance = QApplication.instance()
        if self.config is not None and (app_instance is None or app_instance.platformName() != "offscreen"):
            self._live_sync_timer.start()
        self.setCentralWidget(root)
        # Erst jetzt gehoeren alle Seiten zum Fenster und werden gefunden.
        self._install_shortcut_hints()

    def default_datev_upload_dir(self) -> Path | None:
        """Standardordner fuer die DATEV-Kopien, solange unter Einstellungen keiner gewaehlt ist."""
        if self.config is None:
            return None
        return self.config.datev_upload_dir

    def datev_upload_dir(self) -> Path | None:
        """Ablage fuer die DATEV-Kopien der Rechnungs-PDFs (Verwaltung -> Einstellungen)."""
        if self.session_factory is not None:
            session = self.session_factory()
            try:
                chosen = get_datev_folder(session)
            except Exception:  # noqa: BLE001 - Standardordner statt Startabbruch
                chosen = None
            finally:
                session.close()
            if chosen is not None:
                return chosen
        return self.default_datev_upload_dir()

    def apply_datev_folder(self, _folder=None) -> None:
        """Neuen DATEV-Ordner sofort ueberall verwenden, wo Rechnungen entstehen."""
        folder = self.datev_upload_dir()
        for panel in (
            self.invoice_panel,
            self.return_invoice_panel,
            self.open_items_panel,
            self.invoice_card,
            self.delivery_notes_panel,
            self.document_archive_panel,
        ):
            panel.datev_upload_dir = folder

    # --- Fenstertitel (Plan Q4.4) -------------------------------------------------------

    def _connect_window_title(self) -> None:
        """Titel nennt den Bereich bzw. den geoeffneten Beleg, z. B. "Rechnung RE-1 – Getränke Winklmeier"."""
        self._title_timer = QTimer(self)
        self._title_timer.setSingleShot(True)
        self._title_timer.timeout.connect(self.update_window_title)
        schedule = lambda *_args: self._title_timer.start(0)  # noqa: E731
        self.navigation.currentRowChanged.connect(schedule)
        for stack in (
            self.orders_workspace,
            self.invoices_workspace,
            self.delivery_workspace,
            self.management_workspace,
            self.product_panel.pages,
            self.customer_panel.pages,
        ):
            stack.currentChanged.connect(schedule)
        for banner in self.findChildren(ObjectBanner):
            banner.title_changed.connect(schedule)
        self.update_window_title()

    def update_window_title(self) -> None:
        row = self.navigation.currentRow()
        title = MAIN_TABS[row] if 0 <= row < len(MAIN_TABS) else ""
        for banner in self.pages.currentWidget().findChildren(ObjectBanner):
            text = banner.title_label.text().strip()
            if banner.isVisibleTo(self) and text and text not in ("Kunde auswählen", "Wird geladen …"):
                title = text
                break
        self.setWindowTitle(f"{title} – {APP_TITLE}" if title else APP_TITLE)

    # --- Tastatur (Plan Q4.3) -------------------------------------------------------------

    def _install_shortcuts(self) -> None:
        self.shortcuts: list[QShortcut] = []
        bindings = [
            ("Ctrl+F", self.focus_search),
            ("Ctrl+K", self.open_quick_search),
            ("Ctrl+N", self.new_in_current_area),
            ("Ctrl+S", self.save_in_current_editor),
        ]
        bindings += [(f"Ctrl+{index + 1}", partial(self.go_to_main_tab, index)) for index in range(len(MAIN_TABS))]
        for keys, handler in bindings:
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(handler)
            self.shortcuts.append(shortcut)

    def _install_shortcut_hints(self) -> None:
        """Tastenkuerzel sichtbar machen: als Tooltip an Menue, Suchfeldern und Knoepfen.

        Die Kuerzel gab es schon, aber nichts wies darauf hin (Pruefung 2026-11-14).
        """
        for index, label in enumerate(MAIN_TABS):
            self.navigation.item(index).setToolTip(f"{label} öffnen (Strg+{index + 1})")
        for field in self.findChildren(QLineEdit):
            if field.toolTip():
                continue
            if field.objectName() == "tableSearchField" or "such" in field.placeholderText().casefold():
                field.setToolTip("Suchen (Strg+F)")
        hints = (
            (self.customer_folder_panel.new_order_button, "Neue Bestellung für diesen Kunden (Strg+N)"),
            (self.order_list_panel.new_order_button, "Neue Bestellung: zuerst den Kunden wählen (Strg+N)"),
            (self.product_panel.new_button, "Neuer Artikel (Strg+N)"),
            (self.customer_panel.new_button, "Neuer Kunde (Strg+N)"),
            (self.product_panel.save_button, "Speichern (Strg+S)"),
            (self.customer_panel.save_button, "Speichern (Strg+S)"),
            (self.company_profile_panel.save_button, "Speichern (Strg+S)"),
            (self.program_settings_panel.save_button, "Speichern (Strg+S)"),
            (self.order_panel.back_button, "Zurück (Esc)"),
        )
        for button, text in hints:
            if not button.toolTip() or button.toolTip() in ("Strg+S", "Esc"):
                button.setToolTip(text)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        # Esc ist bewusst kein globales Kuerzel: Felder, die Esc selbst nutzen (z. B. die
        # Kundensuche zum Zuklappen der Treffer), bekommen die Taste zuerst. Nur wenn
        # niemand sie verwendet, geht es eine Ebene zurueck.
        if event.key() == Qt.Key.Key_Escape and self.go_back():
            event.accept()
            return
        super().keyPressEvent(event)

    def _shown(self, widget: QWidget) -> bool:
        return widget is not None and widget.isVisibleTo(self)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt-API
        """Beim Beenden: Ungespeichertes nicht verlieren, Zweitsicherung anlegen."""
        if not self._update_wird_installiert and not self.confirm_leave_current_work():
            event.ignore()
            return
        if hasattr(self, "_live_sync_timer"):
            self._live_sync_timer.stop()
        self.create_exit_backup()
        super().closeEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt-API
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.check_external_database_changes()

    def _has_open_unsaved_editor(self) -> bool:
        return bool(
            (self.orders_workspace.currentWidget() is self.order_panel and self.order_panel.has_unsaved_order_changes())
            or (self.management_workspace.currentWidget() is self.customer_panel and self.customer_panel.has_unsaved_changes())
            or (self.management_workspace.currentWidget() is self.product_panel and self.product_panel.has_unsaved_changes())
        )

    def check_external_database_changes(self) -> bool:
        """Prueft, ob ein anderer PC die Datenbank geaendert hat, und laedt die aktuelle Liste nach."""
        if self.config is None:
            return False
        token = database_change_token(self.config.database_path)
        if token is None or token == self._last_db_token:
            return False
        self._last_db_token = token
        if self._has_open_unsaved_editor():
            return False
        self.refresh_current_tab(self.navigation.currentRow())
        return True

    def open_quick_search(self) -> None:
        """Globale Schnellsuche (Strg+K): springt zu Kunde, Bestellung, Ruecklauf oder Beleg."""
        if self.session_factory is None:
            return
        dialog = QuickSearchDialog(self, self.session_factory)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.selected_hit is None:
            return
        self.navigate_to_quick_search_hit(dialog.selected_hit)

    def navigate_to_quick_search_hit(self, hit) -> None:
        if not self.confirm_leave_current_work():
            return
        if hit.kind == "customer":
            self.open_customer_focus(hit.entity_id)
        elif hit.kind == "order":
            self.open_order_for_id(hit.entity_id)
        elif hit.kind == "return_open":
            self.open_return_for_order(hit.entity_id)
        elif hit.kind in ("delivery_note", "invoice"):
            self.open_document_card(hit.entity_id)

    def _zeige_neue_version(self, version: str) -> None:
        # Bleibt stehen: Nach 6 Sekunden war der Hinweis weg, bevor man ihn bemerkt hatte.
        self.message_bar.show_message(
            f"Neue Programmversion {version} verfügbar – unter Verwaltung → Einstellungen installieren.",
            "info",
            persistent=True,
        )

    def installiere_update(self, setup: Path) -> None:
        """Erst fragen und das Setup starten, dann schliessen: Scheitert der Start, bleibt das Programm offen."""
        if not self.confirm_leave_current_work():
            return
        try:
            starte_setup(setup)
        except OSError as fehler:
            self.message_bar.show_message(f"Das Update konnte nicht gestartet werden: {fehler}", "error")
            return
        self._update_wird_installiert = True
        self.close()

    def create_exit_backup(self) -> None:
        """Automatische Zweitkopie (Verwaltung -> Einstellungen); Fehler halten das Beenden nicht auf."""
        if self.session_factory is None or self.config is None:
            return
        session = self.session_factory()
        try:
            target = get_auto_backup_target(session)
        finally:
            session.close()
        if target is None:
            return
        try:
            archive = create_exit_backup(self.config.database_path, target)
        except Exception:  # noqa: BLE001 - nur protokollieren
            logging.getLogger("getraenkeladen_tool").exception("Zweitsicherung beim Beenden fehlgeschlagen")
            return
        if archive is not None:
            session = self.session_factory()
            try:
                set_setting(session, LAST_BACKUP_SETTING_KEY, f"{datetime.now():%d.%m.%Y %H:%M}|{archive}")
            finally:
                session.close()

    def confirm_leave_current_work(self) -> bool:
        """Vor einem Bereichswechsel: Ungespeichertes nicht still verwerfen.

        Bisher fragten Bestellung, Kunden- und Artikelformular nur bei ihrem eigenen
        "Zurueck"; ein Klick in die Seitenleiste verwarf eine halb erfasste
        Bestellung ohne Rueckfrage (Bedienbarkeits-Test 2026-10-17, A1).
        """
        if self._shown(self.order_panel) and not self.order_panel.confirm_leave_order_form():
            return False
        if self._shown(self.customer_panel.form_page) and not self.customer_panel.confirm_leave_form():
            return False
        if self._shown(self.product_panel.form_page) and not self.product_panel.confirm_leave_form():
            return False
        return True

    def go_to_main_tab(self, index: int) -> None:
        if index != self.navigation.currentRow() and not self.confirm_leave_current_work():
            return
        self.navigation.setCurrentRow(index)

    def focus_search(self) -> bool:
        """Strg+F: in das Suchfeld der aktuell sichtbaren Seite springen."""
        page = self.pages.currentWidget()
        for field in page.findChildren(QLineEdit):
            if not self._shown(field) or not field.isEnabled():
                continue
            if field.objectName() == "tableSearchField" or "such" in field.placeholderText().casefold():
                field.setFocus(Qt.FocusReason.ShortcutFocusReason)
                field.selectAll()
                return True
        return False

    def new_in_current_area(self) -> None:
        """Strg+N: "Neu" im aktuellen Bereich. Bestellungen beginnen beim Kunden (Hauptweg)."""
        area = MAIN_TABS[self.navigation.currentRow()]
        if area == "Verwaltung":
            if self._shown(self.product_panel):
                self.product_panel.new_product()
            elif self._shown(self.customer_panel):
                self.customer_panel.new_customer()
            return
        if area == "Kunden" and self.customer_folder_panel.current_customer_id is not None:
            self.customer_folder_panel.request_new_order_for_customer()
            return
        if area in ("Übersicht", "Kunden", "Bestellungen"):
            self.open_customer_folder_tab()
            self.focus_search()
            notify(self, "Neue Bestellung: Kunde suchen und auswählen.", "info")
            return
        notify(self, "Lieferscheine und Rechnungen entstehen aus einer Bestellung.", "info")

    def save_in_current_editor(self) -> bool:
        """Strg+S: im sichtbaren Formular speichern."""
        if self._shown(self.order_panel):
            self.order_panel.save_order()
        elif self._shown(self.product_panel.form_page):
            self.product_panel.save_product()
        elif self._shown(self.customer_panel.form_page):
            self.customer_panel.save_customer()
        elif self._shown(self.company_profile_panel):
            self.company_profile_panel.save_company_profile()
        elif self._shown(self.program_settings_panel):
            self.program_settings_panel.save()
        else:
            return False
        return True

    def go_back(self) -> bool:
        """Esc: eine Ebene zurueck - Formular -> Karte -> Liste."""
        if self.message_bar.isVisible():
            self.message_bar.dismiss()
            return True
        if self._shown(self.order_panel):
            self.order_panel._request_back()
        elif self._shown(self.return_invoice_panel):
            self.return_invoice_panel.back_requested.emit()
        elif self._shown(self.product_panel.form_page):
            self.product_panel.cancel_edit()
        elif self._shown(self.customer_panel.form_page):
            self.customer_panel.cancel_edit()
        else:
            for card in (self.order_card, self.invoice_card, self.delivery_note_card, self.product_panel.card):
                if self._shown(card):
                    card.back_requested.emit()
                    return True
            return False
        return True

    def open_customer_folder_tab(self) -> None:
        self.navigation.setCurrentRow(MAIN_TABS.index("Kunden"))

    def choose_customer_for_new_order(self) -> None:
        """"Neue Bestellung" aus der Liste: zuerst den Kunden waehlen - mit leerer Suche.

        Vorher stand noch der alte Suchtext da, die Karte sagte nur "Kunde auswaehlen"
        (Bedienbarkeits-Test 2026-10-17, B9).
        """
        self.open_customer_folder_tab()
        panel = self.customer_folder_panel
        panel.customer_select.clear_selection("Kunden für die neue Bestellung suchen und anklicken.")
        panel.clear_customer_context("Für welchen Kunden ist die neue Bestellung?")
        panel.inspector.set_heading("Neue Bestellung: Kunde wählen", "Namen eingeben und in der Trefferliste anklicken.")
        panel.customer_select.search_input.setFocus()

    def open_customer_focus(self, customer_id: int) -> None:
        self.navigation.setCurrentRow(MAIN_TABS.index("Kunden"))
        self.customer_folder_panel.customer_select.select_value(customer_id)
        self.customer_folder_panel.load_selected_customer()

    def open_work_start_tab(self) -> None:
        self.work_start_panel.refresh()
        start_index = MAIN_TABS.index("Übersicht")
        self.pages.setCurrentIndex(start_index)
        if self.navigation.currentRow() != start_index:
            self.navigation.setCurrentRow(start_index)

    def open_navigation_item(self, item) -> None:
        row = self.navigation.row(item)
        if row == MAIN_TABS.index("Übersicht"):
            self.open_work_start_tab()
        elif row == MAIN_TABS.index("Bestellungen"):
            # Klick auf den Auftragsbereich fuehrt immer zur Liste, auch aus dem Editor heraus.
            self.open_order_list()
        elif row == MAIN_TABS.index("Rechnungen"):
            self.show_invoice_list()
        elif row == MAIN_TABS.index("Lieferscheine"):
            self.show_delivery_note_list()
        elif row == MAIN_TABS.index("Verwaltung"):
            # Erneutes Klicken auf "Verwaltung", waehrend man schon in einem
            # Unterbereich ist, feuert kein currentRowChanged (Zeile bleibt
            # gleich) - ohne diesen Zweig kaeme man so nicht zur Kachel-Startseite
            # zurueck. Der explizite Zurueck-Button in jedem Unterbereich ist der
            # Hauptweg, das hier ist der zusaetzliche, aus der Seitenleiste.
            self.open_management_home()

    def open_open_items_tab(self) -> None:
        self.navigation.setCurrentRow(MAIN_TABS.index("Rechnungen"))

    def open_checklist_tab(self) -> None:
        self.navigation.setCurrentRow(MAIN_TABS.index("Verwaltung"))
        self.management_workspace.setCurrentWidget(self.checklist_panel)

    def open_orders_tab(self) -> None:
        self.navigation.setCurrentRow(MAIN_TABS.index("Bestellungen"))

    def show_main_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        if index == MAIN_TABS.index("Verwaltung"):
            self.management_workspace.setCurrentWidget(self.management_home_panel)

    def open_management_section(self, section: str) -> None:
        panels = {
            "Kunden": self.customer_panel,
            "Artikel": self.product_panel,
            "Prüfpunkte": self.checklist_panel,
            "Import": self.settings_panel,
            "Belegarchiv": self.document_archive_panel,
            "Firmendaten": self.company_profile_panel,
            "Einstellungen": self.program_settings_panel,
            "Auswertungen": self.evaluation_panel,
            "Datenpflege": self.datenpflege_panel,
            "Sicherung": self.data_admin_panel,
            "Datenbank": self.data_admin_panel,
        }
        panel = panels.get(section)
        if panel is None:
            return
        if panel is self.data_admin_panel:
            self.data_admin_panel.show_mode("sicherung" if section == "Sicherung" else "datenbank")
        self.management_workspace.setCurrentWidget(panel)
        self.refresh_active_management_panel()

    def edit_customer_from_folder(self, customer_id: int) -> None:
        """Kundenakte -> Stammdaten dieses Kunden, mit Rueckweg zur Kundenakte."""
        self._return_to_customer_id = customer_id
        self.navigation.setCurrentRow(MAIN_TABS.index("Verwaltung"))
        self.management_workspace.setCurrentWidget(self.customer_panel)
        self._loaded_management_panels.add(self.customer_panel)
        self.customer_panel.set_back_target("Zurück zur Kundenakte")
        self.customer_panel.load_customer_by_id(customer_id)

    def open_customer_form_from_admin(self, customer_id: int) -> None:
        """Aus der Datenpflege: Kundenformular zum Ergaenzen, zurueck zur Verwaltung."""
        self._return_to_customer_id = None
        self.management_workspace.setCurrentWidget(self.customer_panel)
        self._loaded_management_panels.add(self.customer_panel)
        self.customer_panel.set_back_target("Zurück zur Verwaltung")
        self.customer_panel.load_customer_by_id(customer_id)

    def open_product_card_from_admin(self, product_id: int) -> None:
        self.management_workspace.setCurrentWidget(self.product_panel)
        self._loaded_management_panels.add(self.product_panel)
        self.product_panel.open_card(product_id)

    def open_abo_orders(self) -> None:
        """Faellige Abo-Kunden: Bestellungen mit den letzten Mengen vorschlagen und nach Bestaetigung anlegen."""
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            vorschlaege = faellige_abo_vorschlaege(session)
        finally:
            session.close()
        if not vorschlaege:
            notify(self, "Keine Abo-Bestellungen fällig.", "info")
            return
        answer = self.ask_abo_orders(vorschlaege)
        if answer is None:
            return
        customer_ids, delivery_date = answer
        session = self.session_factory()
        try:
            orders = abo_bestellungen_anlegen(session, customer_ids, delivery_date)
            count = len(orders)
        except Exception as error:  # noqa: BLE001 - Meldung statt Absturz
            notify(self, f"Abo-Bestellungen konnten nicht angelegt werden: {error}", "error")
            return
        finally:
            session.close()
        notify(
            self,
            ("1 Abo-Bestellung angelegt" if count == 1 else f"{count} Abo-Bestellungen angelegt")
            + " – zu finden unter Bestellungen (Offen).",
            "ok",
        )
        self.work_start_panel.refresh()
        self.refresh_sidebar_counts()

    def ask_abo_orders(self, vorschlaege):
        return ask_abo_orders(self, vorschlaege, date.today().isoformat())

    def open_clarify_target(self, target: str, target_id: int) -> None:
        """Punkt aus "Heute zu klaeren" oeffnen."""
        if target == "customer" and target_id >= 0:
            self.open_customer_focus(target_id)
        elif target == "document" and target_id >= 0:
            self.open_document_card(target_id)
        elif target == "order" and target_id >= 0:
            self.open_order_for_id(target_id)
        elif target == "checklist":
            self.open_checklist_tab()
        elif target == "abo":
            self.open_abo_orders()
        elif target == "invoices":
            self.go_to_main_tab(MAIN_TABS.index("Rechnungen"))
            self.show_invoice_list()
        elif target == "reminders":
            self.go_to_main_tab(MAIN_TABS.index("Rechnungen"))
            self.show_invoice_list()
            self.open_items_panel.print_reminders()
        elif target == "backup":
            self.go_to_main_tab(MAIN_TABS.index("Verwaltung"))
            self.open_management_section("Sicherung")
        elif target == "month_end":
            self.open_month_end()
        elif target == "returns":
            self.open_open_returns()
        elif target == "archive_no_pdf":
            self.go_to_main_tab(MAIN_TABS.index("Verwaltung"))
            self.open_management_section("Belegarchiv")
            archive = self.document_archive_panel
            archive.document_filter.setCurrentIndex(max(0, archive.document_filter.findData("no_pdf")))

    def open_month_end(self) -> None:
        """Monatsabschluss-Assistent: pruefen, Rechnungsausgangsbuch, festschreiben."""
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            month = offener_monatsabschluss(session, date.today())
            checks = monatsabschluss_pruefungen(session, month) if month else []
        finally:
            session.close()
        if month is None:
            self.message_bar.show_message("Kein Monat offen – alles festgeschrieben.", "ok")
            return
        name = MONATSNAMEN[int(month[5:7]) - 1]
        self.ask_month_end(month, name, checks)
        self.work_start_panel.refresh()

    def ask_month_end(self, month: str, name: str, checks: list[str]) -> None:
        MonthEndDialog(self, month, name, checks, self._open_invoice_register, self._lock_until).exec()

    def _open_invoice_register(self, year: int, month: int) -> None:
        session = self.session_factory()
        try:
            path = export_invoice_register(session, year, month, export_folder())
        finally:
            session.close()
        open_in_file_manager(path)

    def _lock_until(self, iso_date: str) -> None:
        session = self.session_factory()
        try:
            set_lock_date(session, iso_date)
        finally:
            session.close()
        self.message_bar.show_message(f"Rechnungen bis {to_display_date(iso_date)} festgeschrieben.", "ok")

    def new_customer_from_folder(self) -> None:
        """Kundenseite -> "Neuer Kunde": Formular, Rueckweg zur Kundenseite."""
        self._return_to_customer_id = None
        self._return_to_customer_page = True
        self.navigation.setCurrentRow(MAIN_TABS.index("Verwaltung"))
        self.management_workspace.setCurrentWidget(self.customer_panel)
        self._loaded_management_panels.add(self.customer_panel)
        self.customer_panel.set_back_target("Zurück zu den Kunden")
        self.customer_panel.new_customer()

    def _open_customer_card_from_admin(self, customer_id: int) -> None:
        self._return_to_customer_id = None
        self.customer_panel.set_back_target("Zurück zur Verwaltung")
        self.open_customer_focus(customer_id)

    def _customer_panel_back(self) -> None:
        customer_id, self._return_to_customer_id = self._return_to_customer_id, None
        back_to_customer_page, self._return_to_customer_page = self._return_to_customer_page, False
        self.customer_panel.set_back_target("Zurück zur Verwaltung")
        if customer_id is not None:
            self.open_customer_focus(customer_id)
        elif back_to_customer_page:
            self.open_customer_folder_tab()
        else:
            self.open_management_home()

    def open_management_home(self) -> None:
        self.management_workspace.setCurrentWidget(self.management_home_panel)

    def show_general_help(self) -> None:
        QMessageBox.information(self, "Hilfe: Getränke Winklmeier", GENERAL_HELP_TEXT)

    def open_order_list(self, status_filter: str | None = None) -> None:
        self.open_orders_tab()
        self.orders_workspace.setCurrentWidget(self.order_list_panel)
        if status_filter is not None:
            self.order_list_panel.set_filter(status_filter)
        else:
            self.order_list_panel.refresh()

    def _open_order_editor(self) -> None:
        self.open_orders_tab()
        self.orders_workspace.setCurrentWidget(self.order_panel)

    def open_new_order_dialog(self) -> None:
        self._open_order_editor()
        self.order_panel.open_new_order_dialog()

    def open_new_order_for_customer(self, customer_id: int) -> None:
        self._open_order_editor()
        self.order_panel.open_new_order_for_customer(customer_id)

    def open_order_for_id(self, order_id: int) -> None:
        """Bestehende Bestellung als Karte zeigen (Ansehen); "Aendern" fuehrt in den Editor."""
        self.open_orders_tab()
        self.order_card.load(order_id)
        self.order_card.set_navigation_ids(self.order_list_panel.visible_order_ids())
        self.orders_workspace.setCurrentWidget(self.order_card)

    def edit_order(self, order_id: int) -> None:
        self._open_order_editor()
        self.order_panel.load_order_by_id(order_id)

    def copy_order_as_new(self, order_id: int) -> None:
        self._open_order_editor()
        self.order_panel.start_copy_of(order_id)

    def _order_editor_back(self) -> None:
        if self.order_panel.current_order_id is not None:
            self.open_order_for_id(self.order_panel.current_order_id)
        else:
            self.open_order_list()

    def open_invoices_tab(self) -> None:
        self.open_open_items_tab()

    def open_delivery_note_for_order(self, order_id: int) -> None:
        self.open_orders_tab()
        self._open_document_dialog(DeliveryNotePanel, order_id, "Lieferschein erstellen")

    def open_invoice_for_order(self, order_id: int) -> None:
        self.open_orders_tab()
        self._open_document_dialog(InvoicePanel, order_id, "Rechnung erstellen")

    def cancel_invoice_from_admin(self, invoice_document_id: int) -> None:
        """Aus "Verwaltung -> Datenbank": statt Loeschen die Rechnungskarte oeffnen und stornieren."""
        self.open_document_card(invoice_document_id)
        self.invoice_card.cancel_invoice()

    def open_document_card(self, document_id: int) -> None:
        """Beleg als Karte oeffnen: Rechnung/Gutschrift unter Rechnungen, Lieferschein unter Lieferscheine."""
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            document = session.get(Document, document_id)
            document_type = document.document_type if document is not None else None
        finally:
            session.close()
        if document_type in ("Rechnung", "Gutschrift"):
            self.navigation.setCurrentRow(MAIN_TABS.index("Rechnungen"))
            self.invoice_card.load(document_id)
            self.invoice_card.set_navigation_ids(self.open_items_panel.visible_document_ids())
            self.invoices_workspace.setCurrentWidget(self.invoice_card)
        elif document_type is not None:
            self.navigation.setCurrentRow(MAIN_TABS.index("Lieferscheine"))
            self.delivery_note_card.load(document_id)
            self.delivery_note_card.set_navigation_ids(self.delivery_notes_panel.visible_document_ids())
            self.delivery_workspace.setCurrentWidget(self.delivery_note_card)

    def show_invoice_list(self) -> None:
        self.invoices_workspace.setCurrentWidget(self.open_items_panel)
        self.open_items_panel.refresh_open_items()

    def show_delivery_note_list(self) -> None:
        self.delivery_workspace.setCurrentWidget(self.delivery_notes_panel)
        self.delivery_notes_panel.refresh_archive()

    def open_open_returns(self) -> None:
        self.delivery_workspace.setCurrentWidget(self.delivery_notes_panel)
        self.navigation.setCurrentRow(MAIN_TABS.index("Lieferscheine"))
        filter_index = self.delivery_notes_panel.document_filter.findData("return_open")
        self.delivery_notes_panel.document_filter.setCurrentIndex(filter_index)

    def open_return_for_order(self, order_id: int) -> None:
        self.delivery_workspace.setCurrentWidget(self.return_invoice_panel)
        self.navigation.setCurrentRow(MAIN_TABS.index("Lieferscheine"))
        self.return_invoice_panel.select_order(order_id)

    def _open_document_dialog(self, panel_class, order_id: int, title: str) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        panel = panel_class(session_factory=self.session_factory, datev_upload_dir=self.datev_upload_dir())
        # Der Dialog gehoert zu genau dieser Bestellung.
        panel.allow_order_change = False
        # Inhalt rollt, Summe + "Erstellen" bleiben unten sichtbar. Ohne Rollbereich
        # erzwang die Artikeltabelle eine Mindesthoehe ueber Bildschirmhoehe: Das
        # Fenster ragte unter die Taskleiste und liess sich nicht kleiner ziehen.
        footer = panel.detach_footer()
        layout.addWidget(scrollable(panel), 1)
        layout.addWidget(footer)
        fit_to_screen(dialog, 1120, 860)
        panel.select_order(order_id)
        panel.document_created.connect(
            lambda document_id, active_dialog=dialog: self._document_created(active_dialog, document_id)
        )
        dialog.finished.connect(lambda _result, active_dialog=dialog: self._forget_document_dialog(active_dialog))
        self.document_dialogs.append(dialog)
        dialog.show()

    def _document_created(self, dialog: QDialog, document_id: int) -> None:
        """Beleg fertig: Dialog schliessen und den neuen Beleg zeigen (mit "Drucken")."""
        dialog.close()
        self.open_created_document(document_id)

    def open_created_document(self, document_id: int) -> None:
        """Nach dem Erstellen direkt die Belegkarte - dort wird gedruckt.

        Vorher landete man auf der Bestellung (ohne Druck-Knopf) bzw. nach der
        Rechnung auf der Uebersicht ohne sichtbare Bestaetigung
        (Bedienbarkeits-Test 2026-10-17, B1).
        """
        self.open_document_card(document_id)
        card = self.invoice_card if self._shown(self.invoice_card) else self.delivery_note_card
        title = card.banner.title_label.text() if hasattr(card, "banner") else "Beleg"
        self.message_bar.show_message(f"{title} erstellt. Zum Ausdrucken auf „Drucken“ klicken.", "ok")

    def _forget_document_dialog(self, dialog: QDialog) -> None:
        if dialog in self.document_dialogs:
            self.document_dialogs.remove(dialog)

    def open_document_from_archive(self, document_type: str, order_id: int) -> None:
        if document_type == "Gutschrift":
            self.open_order_for_id(order_id)
        elif document_type == "Rechnung":
            self.open_invoice_for_order(order_id)
        else:
            self.open_delivery_note_for_order(order_id)

    def refresh_current_tab(self, index: int) -> None:
        if index < 0:
            return
        tab_name = MAIN_TABS[index]
        for refresh in self.refreshable_panels.get(tab_name, ()):
            refresh()
        self.refresh_sidebar_counts()

    def refresh_sidebar_counts(self) -> None:
        """Zaehler in der Seitenleiste: offene Bestellungen, offene Ruecklaeufe, ueberfaellige Rechnungen.

        Nur wo etwas zu tun ist, steht eine Zahl - so sieht man ohne Klick, wo Arbeit liegt.
        """
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            summary = get_workload_summary(session)
        except Exception:  # noqa: BLE001 - Zaehler duerfen die Arbeit nie stoeren
            return
        finally:
            session.close()
        counts = {
            "Bestellungen": (summary.open_orders, "neutral", "ohne Lieferschein"),
            "Lieferscheine": (summary.open_returns, "neutral", "ohne Rechnung"),
            "Rechnungen": (summary.overdue_invoices, "kritisch", "überfällig"),
        }
        for label, (count, tone, meaning) in counts.items():
            row = MAIN_TABS.index(label)
            self.navigation.set_badge(row, str(count) if count else "", tone)
            hint = f"{label} öffnen (Strg+{row + 1})"
            self.navigation.item(row).setToolTip(f"{hint} – {count} {meaning}" if count else hint)
        self.navigation.viewport().update()

    def refresh_active_delivery_panel(self, _index: int | None = None) -> None:
        current_panel = self.delivery_workspace.currentWidget()
        refresh_handlers = {
            self.delivery_notes_panel: (self.delivery_notes_panel.refresh_archive,),
            self.return_invoice_panel: (self.return_invoice_panel.refresh_orders,),
        }
        for refresh in refresh_handlers.get(current_panel, ()):
            refresh()

    def _stored_window_size_option(self) -> str:
        if self.session_factory is None:
            return "automatisch"
        session = self.session_factory()
        try:
            return get_window_size_option(session)
        except Exception:
            return "automatisch"
        finally:
            session.close()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt-Name)
        super().showEvent(event)
        # Der Rahmen ist erst bekannt, wenn das Fenster existiert.
        if not self._frame_fitted:
            self._frame_fitted = True
            self._fit_frame_to_screen()

    def _fit_frame_to_screen(self) -> None:
        handle = self.windowHandle()
        if handle is None or self.isMaximized() or self.isFullScreen():
            return
        geometry = window_geometry_with_frame(self.geometry(), handle.frameMargins(), _available_screen_geometry())
        self.setMinimumSize(
            min(self.minimumWidth(), geometry.width()),
            min(self.minimumHeight(), geometry.height()),
        )
        self.setGeometry(geometry)

    def _stored_font_size_option(self) -> str:
        if self.session_factory is None:
            return "normal"
        session = self.session_factory()
        try:
            return get_font_size_option(session)
        except Exception:  # noqa: BLE001 - Darstellung darf den Start nie verhindern
            return "normal"
        finally:
            session.close()

    def apply_font_size(self, option: str) -> None:
        """Schriftgroesse der ganzen Oberflaeche umstellen (Verwaltung -> Einstellungen)."""
        app = QApplication.instance()
        sheet = stylesheet_for_scale(font_scale_for(option))
        if app is not None and app.styleSheet() != sheet:
            app.setStyleSheet(sheet)

    def apply_window_size(self, option: str) -> None:
        """Gewaehlte Startgroesse sofort uebernehmen (Verwaltung -> Einstellungen)."""
        self.window_size_option = option
        self.start_maximized = option == "maximiert"
        if self.start_maximized:
            self.showMaximized()
            return
        if self.isMaximized():
            self.showNormal()
        self.setGeometry(initial_window_geometry(_available_screen_geometry(), option))
        self._fit_frame_to_screen()

    def refresh_after_master_data_import(self) -> None:
        """Nach Import oder Zuruecksetzen den neuen Stand zeigen, wo die alte Liste schon geladen ist."""
        if self.product_panel.has_loaded:
            self.product_panel.refresh_products()
        if self.customer_panel.has_loaded:
            self.customer_panel.refresh_customers()
        if self.checklist_panel.has_loaded:
            self.checklist_panel.refresh_products()
        # Eine angefangene Bestellung bleibt unberuehrt; dort holt "Daten aktualisieren" nach.
        if not self.order_panel.has_unsaved_order_changes():
            self.order_panel.refresh_master_data()

    def refresh_active_management_panel(self, _index: int | None = None) -> None:
        current_panel = self.management_workspace.currentWidget()
        if current_panel in (self.program_settings_panel, self.evaluation_panel, self.datenpflege_panel):
            # Einstellungen und Auswertungen immer frisch zeigen, sie aendern sich auch von aussen.
            current_panel.refresh()
            return
        if current_panel in self._loaded_management_panels:
            return
        if hasattr(current_panel, "ensure_loaded"):
            current_panel.ensure_loaded()
            self._loaded_management_panels.add(current_panel)
            return
        refresh_handlers = {
            self.customer_panel: (self.customer_panel.refresh_customers,),
            self.product_panel: (self.product_panel.refresh_products,),
            self.checklist_panel: (self.checklist_panel.refresh_products, self.checklist_panel.refresh_issues),
            self.document_archive_panel: (self.document_archive_panel.refresh_archive,),
        }
        for refresh in refresh_handlers.get(current_panel, ()):
            refresh()
        self._loaded_management_panels.add(current_panel)

    def _scrollable_tab(self, panel: QWidget) -> QScrollArea:
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setWidget(panel)
        return scroll_area

    def _orders_workspace(self) -> QStackedWidget:
        """Auftraege: Liste als Einstieg, der Bestelleditor als zweite Seite."""
        stack = AdaptiveStack()
        stack.setObjectName("ordersStateStack")
        stack.addWidget(self.order_list_panel)
        stack.addWidget(self.order_card)
        stack.addWidget(self.order_panel)
        return stack

    def _delivery_workspace(self) -> QStackedWidget:
        """Lieferscheine: Liste der Belege und daneben die Ruecklauf-Werkstatt."""
        self.delivery_workspace = AdaptiveStack()
        self.delivery_workspace.setObjectName("deliveryStateStack")
        self.delivery_workspace.addWidget(self.delivery_notes_panel)
        self.delivery_workspace.addWidget(self.return_invoice_panel)
        self.delivery_workspace.addWidget(self.delivery_note_card)
        self.delivery_workspace.currentChanged.connect(self.refresh_active_delivery_panel)
        return self.delivery_workspace

    def _management_workspace(self) -> QStackedWidget:
        stack = AdaptiveStack()
        stack.setObjectName("managementStateStack")
        stack.addWidget(self.management_home_panel)
        stack.addWidget(self.customer_panel)
        stack.addWidget(self.product_panel)
        stack.addWidget(self.checklist_panel)
        stack.addWidget(self.settings_panel)
        stack.addWidget(self.document_archive_panel)
        stack.addWidget(self.company_profile_panel)
        stack.addWidget(self.program_settings_panel)
        stack.addWidget(self.evaluation_panel)
        stack.addWidget(self.datenpflege_panel)
        stack.addWidget(self.data_admin_panel)
        return stack

    def _panel(self, title: str, subtitle: str) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)

        headline = QLabel(title)
        headline.setObjectName("headline")
        layout.addWidget(headline)

        muted = QLabel(subtitle)
        muted.setObjectName("muted")
        layout.addWidget(muted)

        action = QPushButton("Neu anlegen")
        action.setObjectName("primaryAction")
        set_button_role(action, "primary")
        action.setFixedWidth(160)
        layout.addWidget(action)

        layout.addStretch()

        return widget
