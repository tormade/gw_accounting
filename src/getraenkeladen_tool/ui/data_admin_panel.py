from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .components.data_table import DataTable, configure_columns
from ..kern.regeln import status as status_regeln
from ..config import AppConfig
from ..models import Base
from ..services import data_admin_service
from ..services.backup_service import BackupError, create_manual_backup, restore_backup
from .background_task import run_with_progress
from ..services.arbeitsplatz_service import MehrplatzFehler, auf_nas_umziehen, mit_nas_verbinden, wieder_lokal
from ..services.settings_service import (
    BACKUP_TARGET_SETTING_KEY,
    LAST_BACKUP_SETTING_KEY,
    get_setting,
    get_storage_root,
    set_setting,
)
from .file_open import open_in_file_manager
from .date_input import to_display_date
from .components.message_bar import report
from .layouts import bind_table_height, ContentSurface, PageHeader, WorkspaceCard, set_button_role


ORDER_COLUMNS = ("Bestellnummer", "Kunde", "Bestelldatum", "Lieferdatum", "Status", "Positionen", "Belege")
DOCUMENT_COLUMNS = ("Art", "Belegnummer", "Kunde", "Lieferdatum", "Offene Posten")
RESET_CONFIRM_WORD = "LÖSCHEN"
# Seitentitel und Untertitel je Ansicht (Kachel "Sicherung" bzw. "Daten löschen").
MODE_TITLES = {
    "sicherung": (
        "Sicherung & mehrere PCs",
        "Datenbank sichern oder eine Sicherung zurückholen. Darunter: mehrere PCs mit einer "
        "gemeinsamen Datenbank auf der NAS.",
    ),
    "datenbank": (
        "Daten löschen & zurücksetzen",
        "Bestellungen, Rechnungen und Lieferscheine direkt aus der Datenbank löschen "
        "oder die Datenbank vollständig zurücksetzen. Diese Aktionen können nicht "
        "rückgängig gemacht werden.",
    ),
}
DATA_ADMIN_HELP_TEXT = (
    "Oben: eine einzelne Bestellung oder einen einzelnen Beleg markieren und löschen "
    "(zugehörige Rechnungen/Lieferscheine bzw. offene Posten werden mitgelöscht).\n\n"
    "Unten (rot umrandet): die zwei Aktionen, die nicht eine Zeile, sondern alles auf einmal "
    "unwiderruflich löschen. \"Bestell- und Belegdaten löschen\" lässt Kunden und Artikel "
    "stehen; \"Komplette Datenbank zurücksetzen\" löscht wirklich alles.\n\n"
    "Beide sind extra abgesichert: erst eine Rückfrage, dann muss \"LÖSCHEN\" eingetippt "
    "werden. Excel-/PDF-Dateien im Kundenordner bleiben in jedem Fall erhalten - nur die "
    "Datenbank wird geändert.\n\n"
    "Sicherung (eigene Kachel „Sicherung & mehrere PCs“): Bei jedem Start legt das Programm selbst eine Kopie an. \"Jetzt sichern …\" "
    "schreibt zusätzlich eine ZIP-Datei an einen Ort Ihrer Wahl, am besten auf einen "
    "USB-Stick oder ein anderes Laufwerk. \"Sicherung zurückholen …\" ersetzt die Datenbank "
    "durch eine solche Sicherung; der aktuelle Stand wird vorher gesichert.\n\n"
    "Ist unter Verwaltung → Einstellungen ein Zeitraum festgeschrieben, lassen sich "
    "Rechnungen und Gutschriften daraus nicht mehr löschen, nur stornieren."
)


class DataAdminPanel(QWidget):
    """Verwaltungsbereich zum Loeschen von Bestellungen/Belegen und Zuruecksetzen der Datenbank."""

    back_requested = Signal()

    master_data_changed = Signal()
    cancel_invoice_requested = Signal(int)

    def __init__(self, session_factory=None, config: AppConfig | None = None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.config = config
        self.order_ids_by_row: dict[int, int] = {}
        self.document_ids_by_row: dict[int, int] = {}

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
        self.page_header = PageHeader(*MODE_TITLES["datenbank"], header_actions)
        layout.addWidget(self.page_header)

        self.info_card = self._info_card()
        self.backup_card = self._backup_card()
        self.mehrplatz_card = self._mehrplatz_card()
        layout.addWidget(self.info_card)
        # Sicherung zuerst: das braucht man regelmaessig, den Umzug auf die NAS einmal.
        layout.addWidget(self.backup_card)
        layout.addWidget(self.mehrplatz_card)

        refresh_button = QPushButton("Aktualisieren")
        refresh_button.setObjectName("refreshDataAdminButton")
        set_button_role(refresh_button, "secondary")
        refresh_button.clicked.connect(self.refresh)

        orders_card = WorkspaceCard(
            "Bestellungen",
            "Bestellung markieren und löschen. Zugehörige Rechnungen/Lieferscheine und offene "
            "Posten werden mitgelöscht.",
        )
        self.order_table = self._table(ORDER_COLUMNS)
        self.order_table.bind_row_map(self.order_ids_by_row)
        orders_card.layout.addWidget(self.order_table)
        self.delete_order_button = self._danger_button("Ausgewählte Bestellung löschen")
        self.delete_order_button.clicked.connect(self.delete_selected_order)
        order_actions = QHBoxLayout()
        order_actions.addWidget(self.delete_order_button)
        order_actions.addStretch()
        orders_card.layout.addLayout(order_actions)
        layout.addWidget(orders_card)
        self.orders_card = orders_card

        documents_card = WorkspaceCard(
            "Rechnungen & Lieferscheine",
            "Einzelnen Beleg markieren und aus der Datenbank löschen. Die Excel-/PDF-Datei im "
            "Kundenordner bleibt erhalten.",
        )
        self.document_table = self._table(DOCUMENT_COLUMNS)
        self.document_table.bind_row_map(self.document_ids_by_row)
        documents_card.layout.addWidget(self.document_table)
        self.delete_document_button = self._danger_button("Ausgewählten Beleg löschen")
        self.delete_document_button.clicked.connect(self.delete_selected_document)
        document_actions = QHBoxLayout()
        document_actions.addWidget(self.delete_document_button)
        document_actions.addStretch()
        documents_card.layout.addLayout(document_actions)
        layout.addWidget(documents_card)
        self.documents_card = documents_card

        danger_card = WorkspaceCard(
            "Datenbank zurücksetzen",
            "Alles auf einmal löschen. Zur Sicherheit muss der Vorgang doppelt bestätigt werden.",
            tone="danger",
        )
        self.reset_transactions_button = self._critical_button(
            "Bestell- und Belegdaten löschen"
        )
        self.reset_transactions_button.clicked.connect(self.reset_transactional_data)
        self.reset_all_button = self._critical_button("Komplette Datenbank zurücksetzen")
        self.reset_all_button.clicked.connect(self.reset_all_data)
        danger_card.layout.addWidget(
            self._hint(
                "„Bestell- und Belegdaten löschen“ entfernt alle Bestellungen, Rechnungen, "
                "Lieferscheine und offenen Posten. Kunden und Artikel bleiben erhalten."
            )
        )
        danger_card.layout.addWidget(self.reset_transactions_button)
        danger_card.layout.addWidget(
            self._hint(
                "„Komplette Datenbank zurücksetzen“ löscht zusätzlich alle Kunden, Artikel "
                "und Prüfpunkte. Danach ist die Datenbank leer wie bei einer neuen Installation."
            )
        )
        danger_card.layout.addWidget(self.reset_all_button)
        layout.addWidget(danger_card)
        self.danger_card = danger_card
        self.refresh_button = refresh_button

        refresh_row = QHBoxLayout()
        refresh_row.addWidget(refresh_button)
        refresh_row.addStretch()
        layout.addLayout(refresh_row)

        self.status_label = QLabel("Noch keine Daten geladen.")
        self.status_label.setObjectName("muted")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        layout.addStretch()

        self.order_table.itemSelectionChanged.connect(self._update_buttons)
        self.document_table.itemSelectionChanged.connect(self._update_buttons)
        self._update_buttons()
        self.mode = "datenbank"
        self.show_mode("datenbank")

    def show_mode(self, mode: str) -> None:
        """Dieselbe Seite fuer zwei Kacheln: "sicherung" oder "datenbank" (Loeschen).

        Die Sicherung lag hinter der roten Kachel zum Loeschen - wer sichern wollte,
        musste an den gefaehrlichsten Knoepfen vorbei (Pruefung 2026-11-14).
        """
        self.mode = mode if mode in MODE_TITLES else "datenbank"
        backup = self.mode == "sicherung"
        self.page_header.set_title(*MODE_TITLES[self.mode])
        for card in (self.backup_card, self.mehrplatz_card):
            card.setVisible(backup)
        for widget in (self.orders_card, self.documents_card, self.danger_card, self.refresh_button):
            widget.setVisible(not backup)

    # -- Aufbau ------------------------------------------------------------
    def _info_card(self) -> WorkspaceCard:
        card = WorkspaceCard(
            "Diese Datenbank wird bearbeitet",
            "Das Programm arbeitet mit einer SQLite-Datei. Alle Bestellungen, Belege "
            "und Stammdaten liegen dort in Tabellen.",
        )
        db_path = str(self.config.database_path) if self.config is not None else "unbekannt"
        path_label = QLabel(f"Speicherort: {db_path}")
        path_label.setObjectName("sectionSubtitle")
        path_label.setWordWrap(True)
        path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card.layout.addWidget(path_label)
        tables_label = QLabel(f"Tabellen: {', '.join(sorted(Base.metadata.tables))}.")
        tables_label.setObjectName("sectionSubtitle")
        tables_label.setWordWrap(True)
        card.layout.addWidget(tables_label)
        return card

    def _mehrplatz_card(self) -> WorkspaceCard:
        card = WorkspaceCard(
            "Mehrere Arbeitsplätze (NAS)",
            "Mehrere PCs arbeiten mit denselben Daten, wenn die Datenbank zentral auf der NAS liegt. "
            "Am ersten PC einmal „Auf die NAS umziehen“, an jedem weiteren PC „Mit gemeinsamer "
            "Datenbank verbinden“. Danach startet das Programm neu.",
        )
        shared = self.config is not None and self.config.shared
        self.mehrplatz_status_label = QLabel(
            "Dieser PC arbeitet mit der <b>gemeinsamen Datenbank</b> auf der NAS."
            if shared
            else "Dieser PC arbeitet mit seiner <b>eigenen Datenbank</b> (nur hier)."
        )
        self.mehrplatz_status_label.setWordWrap(True)
        card.layout.addWidget(self.mehrplatz_status_label)
        self.move_to_nas_button = QPushButton("Auf die NAS umziehen …")
        set_button_role(self.move_to_nas_button, "primary")
        self.move_to_nas_button.clicked.connect(self.move_to_nas)
        self.connect_nas_button = QPushButton("Mit gemeinsamer Datenbank verbinden …")
        set_button_role(self.connect_nas_button, "secondary")
        self.connect_nas_button.clicked.connect(self.connect_to_nas)
        self.back_to_local_button = QPushButton("Wieder nur auf diesem PC arbeiten …")
        set_button_role(self.back_to_local_button, "quiet")
        self.back_to_local_button.clicked.connect(self.back_to_local)
        self.move_to_nas_button.setVisible(not shared)
        self.connect_nas_button.setVisible(not shared)
        self.back_to_local_button.setVisible(shared)
        actions = QHBoxLayout()
        actions.addWidget(self.move_to_nas_button)
        actions.addWidget(self.connect_nas_button)
        actions.addWidget(self.back_to_local_button)
        actions.addStretch()
        card.layout.addLayout(actions)
        card.layout.addWidget(
            self._hint(
                "Wichtig: Den Ordner als Netzwerkpfad wählen (z. B. \\\\NAS\\Getraenke\\Daten), nicht über einen "
                "Laufwerksbuchstaben, der nicht auf jedem PC gleich ist. Auch der Ablageordner mit den "
                "Kundenordnern (Verwaltung → Einstellungen) muss auf der NAS liegen, damit alle PCs die "
                "Excel- und PDF-Dateien sehen. Alle PCs immer auf dieselbe Programmversion aktualisieren."
            )
        )
        return card

    def ask_nas_folder(self, title: str) -> Path | None:
        folder = QFileDialog.getExistingDirectory(self, title, str(Path.home()))
        return Path(folder) if folder else None

    def move_to_nas(self) -> None:
        if self.config is None:
            return
        folder = self.ask_nas_folder("Leeren Ordner auf der NAS wählen")
        if folder is None:
            return
        message = (
            f"Die Datenbank dieses PCs wird in diesen Ordner kopiert:\n\n{folder}\n\n"
            "Danach arbeitet dieser PC nur noch mit der Datenbank dort. Die weiteren PCs anschließend "
            "mit „Mit gemeinsamer Datenbank verbinden“ auf denselben Ordner zeigen lassen.\n\n"
            "Das Programm wird danach beendet und muss neu gestartet werden."
        )
        if not self._confirm("Auf die NAS umziehen", message):
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            target = auf_nas_umziehen(self.config, folder)
        except MehrplatzFehler as error:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Umzug nicht möglich", str(error))
            return
        QApplication.restoreOverrideCursor()
        self._restart_after_switch(f"Die Datenbank liegt jetzt hier:\n{target}")

    def connect_to_nas(self) -> None:
        if self.config is None:
            return
        folder = self.ask_nas_folder("Ordner mit der gemeinsamen Datenbank wählen")
        if folder is None:
            return
        message = (
            f"Diesen PC mit der gemeinsamen Datenbank verbinden?\n\n{folder}\n\n"
            "Die eigene Datenbank dieses PCs wird danach nicht mehr benutzt (sie bleibt als Datei erhalten). "
            "Das Programm wird beendet und muss neu gestartet werden."
        )
        if not self._confirm("Mit gemeinsamer Datenbank verbinden", message):
            return
        try:
            target = mit_nas_verbinden(self.config.base_dir, folder)
        except MehrplatzFehler as error:
            QMessageBox.warning(self, "Verbinden nicht möglich", str(error))
            return
        self._restart_after_switch(f"Dieser PC arbeitet jetzt mit:\n{target}")

    def back_to_local(self) -> None:
        if self.config is None:
            return
        message = (
            "Den aktuellen Stand der gemeinsamen Datenbank auf diesen PC kopieren und ab dann nur hier arbeiten?\n\n"
            "Gedacht für den Notfall (NAS defekt) oder zum Rückbau. Die anderen PCs arbeiten weiter mit der NAS – "
            "was dort danach erfasst wird, fehlt auf diesem PC.\n\n"
            "Das Programm wird danach beendet und muss neu gestartet werden."
        )
        if not self._confirm("Wieder nur auf diesem PC arbeiten", message):
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            target = wieder_lokal(self.config)
        except MehrplatzFehler as error:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Nicht möglich", str(error))
            return
        QApplication.restoreOverrideCursor()
        self._restart_after_switch(f"Dieser PC arbeitet jetzt wieder mit seiner eigenen Datenbank:\n{target}")

    def _restart_after_switch(self, text: str) -> None:
        QMessageBox.information(self, "Neu starten", f"{text}\n\nDas Programm wird jetzt beendet – bitte neu starten.")
        window = self.window()
        app = QApplication.instance()
        # Bricht jemand das Schliessen ab (ungespeicherte Bestellung), nicht hart beenden.
        if window is not None and window is not self and not window.close():
            report(self, "Bitte die offene Arbeit speichern und das Programm dann neu starten.", "warning")
            return
        if app is not None:
            app.quit()

    def _backup_card(self) -> WorkspaceCard:
        card = WorkspaceCard(
            "Sicherung",
            "Bei jedem Start sichert das Programm die Datenbank selbst (heute alle Starts, "
            "je Tag eine für 30 Tage, je Monat eine für 12 Monate). Für den Ernstfall "
            "zusätzlich regelmäßig auf einen USB-Stick oder ein anderes Laufwerk sichern.",
        )
        self.include_customer_folders_box = QCheckBox("Kundenordner (Excel/PDF) mitsichern")
        self.include_customer_folders_box.setChecked(True)
        card.layout.addWidget(self.include_customer_folders_box)
        self.backup_now_button = QPushButton("Jetzt sichern …")
        set_button_role(self.backup_now_button, "primary")
        self.backup_now_button.clicked.connect(self.backup_now)
        self.restore_button = QPushButton("Sicherung zurückholen …")
        set_button_role(self.restore_button, "secondary")
        self.restore_button.clicked.connect(self.restore_from_backup)
        self.open_backups_button = QPushButton("Automatische Sicherungen zeigen")
        set_button_role(self.open_backups_button, "quiet")
        self.open_backups_button.clicked.connect(self.open_automatic_backups)
        actions = QHBoxLayout()
        actions.addWidget(self.backup_now_button)
        actions.addWidget(self.restore_button)
        actions.addWidget(self.open_backups_button)
        actions.addStretch()
        card.layout.addLayout(actions)
        self.backup_status_label = self._hint("Noch keine Sicherung von Hand.")
        card.layout.addWidget(self.backup_status_label)
        return card

    def _table(self, columns: tuple[str, ...]) -> QTableWidget:
        table = DataTable(0, len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        bind_table_height(table, min_rows=3, max_rows=10)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(90)
        return table

    def _danger_button(self, text: str) -> QPushButton:
        button = QPushButton(text)
        set_button_role(button, "danger")
        return button

    def _critical_button(self, text: str) -> QPushButton:
        # Kraeftiger als _danger_button: nur fuer die zwei Aktionen, die nicht
        # eine Zeile, sondern alles auf einmal unwiderruflich loeschen.
        button = QPushButton(text)
        set_button_role(button, "critical")
        return button

    def _hint(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("sectionSubtitle")
        label.setWordWrap(True)
        return label

    # -- Laden -------------------------------------------------------------
    def ensure_loaded(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        session = self.session_factory()
        try:
            orders = data_admin_service.list_orders_overview(session)
            documents = data_admin_service.list_documents_overview(session)
        finally:
            session.close()
        self._fill_orders(orders)
        self._fill_documents(documents)
        self._update_buttons()
        self._show_backup_status()
        self.status_label.setText(
            f"{len(orders)} Bestellungen und {len(documents)} Belege in der Datenbank."
        )

    def _fill_orders(self, orders: list) -> None:
        self.order_ids_by_row.clear()
        self.order_table.setRowCount(len(orders))
        for row, order in enumerate(orders):
            self.order_ids_by_row[row] = order.id
            values = (
                order.order_number,
                order.customer_name,
                to_display_date(order.order_date),
                to_display_date(order.delivery_date),
                status_regeln.anzeige(order.status),
                str(order.line_count),
                str(order.document_count),
            )
            self._set_row(self.order_table, row, values)

    def _fill_documents(self, documents: list) -> None:
        self.document_ids_by_row.clear()
        self.document_table.setRowCount(len(documents))
        for row, document in enumerate(documents):
            self.document_ids_by_row[row] = document.id
            values = (
                document.document_type,
                document.document_number,
                document.customer_name,
                to_display_date(document.delivery_date) if document.delivery_date else "",
                str(document.open_item_count),
            )
            self._set_row(self.document_table, row, values)

    def _set_row(self, table: QTableWidget, row: int, values: tuple[str, ...]) -> None:
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setToolTip(value)
            table.setItem(row, column, item)

    def _update_buttons(self) -> None:
        self.delete_order_button.setEnabled(self._selected_id(self.order_table, self.order_ids_by_row) is not None)
        self.delete_document_button.setEnabled(
            self._selected_id(self.document_table, self.document_ids_by_row) is not None
        )

    def _selected_id(self, table: QTableWidget, row_map: dict[int, int]) -> int | None:
        row = table.currentRow()
        if row < 0 or not table.selectedItems():
            return None
        return row_map.get(row)

    def _row_text(self, table: QTableWidget, row: int, column: int) -> str:
        item = table.item(row, column)
        return item.text() if item is not None else ""

    # -- Loeschen ----------------------------------------------------------
    def delete_selected_order(self) -> None:
        order_id = self._selected_id(self.order_table, self.order_ids_by_row)
        if order_id is None:
            return
        row = self.order_table.currentRow()
        order_number = self._row_text(self.order_table, row, 0)
        customer = self._row_text(self.order_table, row, 1)
        document_count = self._row_text(self.order_table, row, 6)
        message = (
            f"Bestellung {order_number} ({customer}) endgültig aus der Datenbank löschen?\n\n"
            f"Zugehörige Belege ({document_count}) und offene Posten werden ebenfalls gelöscht.\n"
            "Bereits erzeugte Excel-/PDF-Dateien im Kundenordner bleiben erhalten.\n\n"
            "Diese Aktion kann nicht rückgängig gemacht werden."
        )
        if not self._invoice_delete_allowed(order_id=order_id):
            return
        if not self._confirm("Bestellung löschen", message):
            return
        self._run_delete(
            lambda session: data_admin_service.delete_order(session, order_id),
            f"Bestellung {order_number} gelöscht.",
        )

    def delete_selected_document(self) -> None:
        document_id = self._selected_id(self.document_table, self.document_ids_by_row)
        if document_id is None:
            return
        row = self.document_table.currentRow()
        document_type = self._row_text(self.document_table, row, 0)
        document_number = self._row_text(self.document_table, row, 1)
        customer = self._row_text(self.document_table, row, 2)
        message = (
            f"{document_type} {document_number} ({customer}) endgültig aus der Datenbank löschen?\n\n"
            "Zugehörige offene Posten werden ebenfalls gelöscht.\n"
            "Die Excel-/PDF-Datei im Kundenordner bleibt erhalten.\n\n"
            "Diese Aktion kann nicht rückgängig gemacht werden."
        )
        if not self._invoice_delete_allowed(document_id=document_id):
            return
        if not self._confirm("Beleg löschen", message):
            return
        self._run_delete(
            lambda session: data_admin_service.delete_document(session, document_id),
            f"{document_type} {document_number} gelöscht.",
        )

    def _invoice_delete_allowed(self, *, order_id: int | None = None, document_id: int | None = None) -> bool:
        """Vor dem Loeschen einer Rechnung auf das Stornieren hinweisen (Entscheidung E1).

        Loeschen bleibt moeglich; der Hinweis bietet den sauberen Weg an.
        """
        if self.session_factory is None:
            return True
        session = self.session_factory()
        try:
            invoice_ids = data_admin_service.active_invoice_ids(session, order_id=order_id, document_id=document_id)
            locked = data_admin_service.locked_document_numbers(session, order_id=order_id, document_id=document_id)
        finally:
            session.close()
        if locked:
            # Festgeschrieben: Loeschen wird gar nicht erst angeboten, nur Stornieren.
            if self.ask_cancel_locked(locked) and invoice_ids:
                self.cancel_invoice_requested.emit(invoice_ids[0])
            return False
        if not invoice_ids:
            return True
        choice = self.ask_cancel_instead()
        if choice == "cancel_invoice":
            self.cancel_invoice_requested.emit(invoice_ids[0])
            return False
        return choice == "delete"

    def ask_cancel_instead(self) -> str:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Rechnung besser stornieren")
        box.setText("Rechnungen sollten normalerweise storniert werden (Rechnungen → Rechnung stornieren).")
        box.setInformativeText(
            "Löschen entfernt die Rechnung und den offenen Posten endgültig; "
            "die Rechnungsnummer fehlt danach in der Reihe."
        )
        cancel_button = box.addButton("Stattdessen stornieren", QMessageBox.ButtonRole.AcceptRole)
        delete_button = box.addButton("Trotzdem löschen", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_button)
        box.exec()
        if box.clickedButton() == cancel_button:
            return "cancel_invoice"
        if box.clickedButton() == delete_button:
            return "delete"
        return "abort"

    def ask_cancel_locked(self, numbers: list[str]) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Festgeschrieben")
        box.setText(f"{', '.join(numbers)}: festgeschrieben – kann nicht gelöscht werden.")
        box.setInformativeText(
            "Rechnungen bis zum Datum unter Verwaltung → Einstellungen sind abgeschlossen. "
            "Eine falsche Rechnung wird storniert (Gutschrift)."
        )
        cancel_button = box.addButton("Stattdessen stornieren", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() == cancel_button

    def _refuse_reset_if_locked(self) -> bool:
        if self.session_factory is None:
            return False
        session = self.session_factory()
        try:
            locked = data_admin_service.locked_document_numbers(session)
        finally:
            session.close()
        if locked:
            QMessageBox.information(
                self,
                "Festgeschrieben",
                f"Es gibt festgeschriebene Rechnungen ({len(locked)}), deshalb wird nichts gelöscht. "
                "Die Festschreibung lässt sich unter Verwaltung → Einstellungen aufheben.",
            )
        return bool(locked)

    def show_help(self) -> None:
        QMessageBox.information(self, f"Hilfe: {MODE_TITLES[self.mode][0]}", DATA_ADMIN_HELP_TEXT)

    def reset_transactional_data(self) -> None:
        if self._refuse_reset_if_locked():
            return
        message = (
            "Wirklich ALLE Bestellungen, Rechnungen, Lieferscheine und offenen Posten löschen?\n\n"
            "Kunden und Artikel bleiben erhalten. Bereits erzeugte Dateien im Kundenordner "
            "bleiben erhalten.\n\nDiese Aktion kann nicht rückgängig gemacht werden."
        )
        if not self._confirm("Bestell- und Belegdaten löschen", message):
            return
        if not self._confirm_reset_word():
            return
        self._run_delete(
            data_admin_service.reset_transactional_data,
            "Alle Bestell- und Belegdaten wurden gelöscht.",
            summary=True,
        )

    def reset_all_data(self) -> None:
        if self._refuse_reset_if_locked():
            return
        message = (
            "Wirklich die KOMPLETTE Datenbank zurücksetzen?\n\n"
            "Alle Bestellungen, Belege, offenen Posten, Kunden, Artikel und Prüfpunkte werden "
            "gelöscht. Danach ist die Datenbank leer wie bei einer neuen Installation.\n\n"
            "Bereits erzeugte Dateien in den Kundenordnern bleiben erhalten.\n\n"
            "Diese Aktion kann nicht rückgängig gemacht werden."
        )
        if not self._confirm("Komplette Datenbank zurücksetzen", message):
            return
        if not self._confirm_reset_word():
            return
        self._run_delete(
            data_admin_service.reset_all_data,
            "Die komplette Datenbank wurde zurückgesetzt.",
            summary=True,
        )

    def _run_delete(self, action, success_message: str, summary: bool = False) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        session = self.session_factory()
        try:
            result = action(session)
        except Exception as error:  # noqa: BLE001 - Anwender bekommt verstaendlichen Dialog
            session.rollback()
            QMessageBox.critical(
                self,
                "Löschen fehlgeschlagen",
                f"Der Vorgang konnte nicht abgeschlossen werden.\n\nGrund: {error}\n\n"
                "Es wurden keine Daten verändert.",
            )
            self.status_label.setText(f"Löschen fehlgeschlagen: {error}")
            return
        finally:
            session.close()
        self.refresh()
        self.master_data_changed.emit()
        if summary and hasattr(result, "orders"):
            success_message = (
                f"{success_message}\n\n"
                f"Bestellungen: {result.orders}, Belege: {result.documents}, "
                f"offene Posten: {result.open_items}, Kunden: {result.customers}, "
                f"Artikel: {result.products}."
            )
        report(self, " ".join(line for line in success_message.splitlines() if line))

    # -- Sicherung ---------------------------------------------------------
    def _setting(self, key: str) -> str | None:
        if self.session_factory is None:
            return None
        session = self.session_factory()
        try:
            return get_setting(session, key)
        finally:
            session.close()

    def _show_backup_status(self) -> None:
        last = self._setting(LAST_BACKUP_SETTING_KEY)
        if last:
            stamp, _sep, target = last.partition("|")
            target_path = Path(target)
            self.backup_status_label.setText(
                f"Letzte Sicherung von Hand: {stamp} – {target_path.name} im Ordner „{target_path.parent.name}“"
            )
            self.backup_status_label.setToolTip(target)
        else:
            self.backup_status_label.setText("Noch keine Sicherung von Hand.")

    def backup_now(self) -> None:
        if self.session_factory is None or self.config is None:
            return
        remembered = self._setting(BACKUP_TARGET_SETTING_KEY)
        target = self.ask_backup_target(Path(remembered) if remembered else Path.home())
        if target is None:
            return
        session = self.session_factory()
        try:
            root = get_storage_root(session)
        finally:
            session.close()
        customer_root = (root or Path.cwd()) / "Kunden" if self.include_customer_folders_box.isChecked() else None
        try:
            archive = run_with_progress(
                self,
                "Sicherung wird erstellt …",
                lambda: create_manual_backup(self.config.database_path, Path(target), customer_root=customer_root),
                title="Datensicherung",
            )
        except (BackupError, OSError) as error:
            QMessageBox.critical(self, "Sicherung fehlgeschlagen", f"Die Sicherung konnte nicht geschrieben werden.\n\nGrund: {error}")
            return
        session = self.session_factory()
        try:
            set_setting(session, BACKUP_TARGET_SETTING_KEY, str(target))
            set_setting(session, LAST_BACKUP_SETTING_KEY, f"{datetime.now():%d.%m.%Y %H:%M}|{archive}")
        finally:
            session.close()
        self._show_backup_status()
        report(self, f"Sicherung gespeichert: {archive.name} im Ordner „{archive.parent.name}“.")

    def ask_backup_target(self, start: Path) -> Path | None:
        folder = QFileDialog.getExistingDirectory(self, "Wohin soll gesichert werden?", str(start))
        return Path(folder) if folder else None

    def restore_from_backup(self) -> None:
        if self.config is None:
            return
        source = self.ask_backup_source()
        if source is None:
            return
        message = (
            f"Die Datenbank durch diese Sicherung ersetzen?\n\n{source}\n\n"
            "Alles, was seit dieser Sicherung erfasst wurde, ist danach nicht mehr in der Datenbank. "
            "Der aktuelle Stand wird vorher automatisch gesichert. Die Dateien in den Kundenordnern "
            "werden nicht verändert.\n\nDanach muss das Programm neu gestartet werden."
        )
        if self.config.shared:
            message += "\n\nGemeinsame Datenbank: Vorher das Programm auf allen anderen PCs schließen!"
        if not self._confirm("Sicherung zurückholen", message):
            return
        try:
            safety_copy = restore_backup(self.config.database_path, Path(source))
        except (BackupError, OSError) as error:
            QMessageBox.critical(
                self, "Zurückholen nicht möglich", f"Die Datenbank wurde nicht verändert.\n\nGrund: {error}"
            )
            return
        self.request_restart(safety_copy)

    def ask_backup_source(self) -> Path | None:
        path, _filter = QFileDialog.getOpenFileName(
            self, "Sicherung auswählen", str(Path.home()), "Sicherungen (*.zip *.db)"
        )
        return Path(path) if path else None

    def request_restart(self, safety_copy: Path) -> None:
        QMessageBox.information(
            self,
            "Sicherung zurückgeholt",
            "Die Sicherung ist eingespielt. Der vorherige Stand liegt hier:\n"
            f"{safety_copy}\n\nDas Programm wird jetzt beendet - bitte neu starten.",
        )
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def open_automatic_backups(self) -> None:
        if self.config is None:
            return
        folder = self.config.database_path.parent / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        open_in_file_manager(folder)

    # -- Bestaetigung ------------------------------------------------------
    def _confirm(self, title: str, message: str) -> bool:
        answer = QMessageBox.question(
            self,
            title,
            message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _confirm_reset_word(self) -> bool:
        text, ok = QInputDialog.getText(
            self,
            "Löschen bestätigen",
            f"Zur Sicherheit bitte {RESET_CONFIRM_WORD} eingeben, um das Löschen zu bestätigen:",
        )
        if not ok:
            return False
        if text.strip().upper() != RESET_CONFIRM_WORD:
            report(self, "Es wurde nichts gelöscht, weil die Bestätigung nicht übereinstimmt.", "warning")
            return False
        return True
