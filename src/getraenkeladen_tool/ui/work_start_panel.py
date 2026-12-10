from datetime import date, timedelta
from pathlib import Path

from PySide6.QtGui import QColor
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QBoxLayout,
    QHBoxLayout,
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .components.flow_layout import FlowLayout
from .components.format import euro
from .components.data_table import DataTable, configure_columns
from ..services.customer_service import list_active_customers
from ..kern.regeln import begriffe
from ..kern.regeln import status as status_regeln
from ..services.report_service import (
    DeliveryReturnWorkItem,
    list_contacts_due_until,
    list_open_delivery_returns,
    list_orders_for_delivery_date,
)
from ..services.workload_service import get_workload_summary
from ..services.contact_service import record_contact, suggest_next_contact
from .components.message_bar import report
from .contact_dialog import ask_contact_result
from .file_open import open_in_file_manager
from ..services.daily_print_service import build_daily_print
from ..services.pruef_service import RUECKLAUF_NACH_TAGEN, heute_zu_klaeren
from ..services.sammellieferschein_service import sammel_lieferschein_vorschau, sammel_lieferscheine_erstellen
from ..services.settings_service import get_auto_outputs
from .background_task import run_with_progress
from .customer_search_items import customer_search_items
from .date_input import to_display_date
from .layouts import bind_table_height, ContentSurface, MetricTile, PageHeader, SelectionHint, set_button_role
from .sammellieferschein_dialog import SammelLieferscheinDialog
from .searchable_select import SearchableSelect


# "Wartet" statt Zeitfenster: Beim Abrechnen zaehlt, wie lange der Lieferschein schon liegt.
RETURN_COLUMNS = ("Kunde", "Lieferschein", "Geliefert am", "Wartet")
# Heute zaehlt nur, ob der Lieferschein schon da ist - nicht der Stand des ganzen Vorgangs.
TODAY_DELIVERY_COLUMNS = ("Kunde", "Zeit", "Lieferschein")
DELIVERY_NOTE_MISSING = "fehlt noch"
DELIVERY_NOTE_READY = "erstellt"
# Diese Punkte zeigt die Liste "Lieferscheine ohne Rechnung" selbst (rot markiert);
# unter "Heute zu klaeren" standen sie sonst ein drittes Mal.
CLARIFY_KINDS_SHOWN_ELSEWHERE = frozenset({"ruecklauf_alt"})
TODAY_CONTACT_COLUMNS = ("Kunde", "Telefon", "Fällig")
CLARIFY_COLUMNS = ("Was", "Details")
# Wiedervorlagen, die laenger ueberfaellig sind, gehoeren nicht mehr in "Heute".
CONTACT_LOOKBACK_DAYS = 14
# Ab dieser Seitenbreite stehen die Aufgaben in zwei Spalten nebeneinander.
TWO_COLUMN_MIN_WIDTH = 1180


def _waiting_text(delivery_date: str | None, today: date) -> tuple[str, bool]:
    """("seit 3 Tagen", zu lange?) fuer einen Lieferschein ohne Rechnung."""
    try:
        days = (today - date.fromisoformat(delivery_date or "")).days
    except ValueError:
        return "", False
    if days < 0:
        return "noch nicht geliefert", False
    if days == 0:
        return "seit heute", False
    text = "seit gestern" if days == 1 else f"seit {days} Tagen"
    return text, days >= RUECKLAUF_NACH_TAGEN


class WorkStartPanel(QWidget):
    customer_search_requested = Signal()
    customer_selected = Signal(int)
    return_selected = Signal(int)
    order_selected = Signal(int)
    open_orders_requested = Signal()
    open_returns_requested = Signal()
    open_invoices_requested = Signal()
    # Anrufliste: Bestellung fuer den markierten Kunden vorbereiten (letzte Mengen)
    prepare_order_requested = Signal(int)
    # Ziel eines Punktes aus "Heute zu klaeren": (Art, ID oder -1)
    clarify_requested = Signal(str, int)

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.daily_print_dir = Path("Tagesdruck")  # relativ zum Ablageordner
        self.return_items: list[DeliveryReturnWorkItem] = []
        self._is_refreshing = False
        self.customer_select = SearchableSelect("Kundenname eingeben, z. B. Metzgerei oder Cafe",
            show_subtitle=True, group_alphabetically=True, list_height=340)
        self.customer_select.selection_changed.connect(self.open_selected_customer)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        # Volle Inhaltsbreite: Auf Full-HD blieb sonst die rechte Haelfte leer,
        # waehrend die Listen scrollen mussten (Pruefung 2026-11-14).
        work_column = QWidget()
        work_column.setObjectName("workStartColumn")
        work_column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        column_layout = QVBoxLayout(work_column)
        column_layout.setContentsMargins(0, 0, 0, 0)
        column_layout.setSpacing(20)
        layout.addWidget(work_column, 0, Qt.AlignmentFlag.AlignTop)

        column_layout.addWidget(
            PageHeader("Übersicht")
        )

        # Kennzahlen zuerst: Beim Blick auf den Bildschirm soll sofort klar sein,
        # wie viel Arbeit heute offen ist.
        self.metric_orders = MetricTile(begriffe.BESTELLUNGEN_OHNE_LIEFERSCHEIN, "0")
        self.metric_returns = MetricTile(begriffe.LIEFERSCHEINE_OHNE_RECHNUNG, "0")
        self.metric_invoices = MetricTile(begriffe.OFFENE_RECHNUNGEN, "0,00 €")
        metric_row = QHBoxLayout()
        metric_row.setSpacing(16)
        for tile in (self.metric_orders, self.metric_returns, self.metric_invoices):
            metric_row.addWidget(tile, 1)
        column_layout.addLayout(metric_row)
        self.metric_orders.make_clickable("Bestellt, aber noch kein Lieferschein – Liste anzeigen")
        self.metric_returns.make_clickable("Geliefert, aber noch keine Rechnung – Liste anzeigen")
        self.metric_invoices.make_clickable("Berechnet, aber noch nicht bezahlt – Liste anzeigen")
        self.metric_orders.clicked.connect(self.open_orders_requested.emit)
        self.metric_returns.clicked.connect(self.open_returns_requested.emit)
        self.metric_invoices.clicked.connect(self.open_invoices_requested.emit)

        # Breites Fenster: links der Tag (Heute, Klaeren), rechts die Arbeit
        # (Bestellung aufnehmen, Ruecklaeufe). Schmal: alles untereinander.
        self.work_flow = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self.work_flow.setSpacing(16)
        for tasks in ((self._today_task(), self._clarify_task()), (self._customer_task(), self._returns_task())):
            side = QWidget()
            side_layout = QVBoxLayout(side)
            side_layout.setContentsMargins(0, 0, 0, 0)
            side_layout.setSpacing(16)
            for task in tasks:
                side_layout.addWidget(task)
            side_layout.addStretch()
            self.work_flow.addWidget(side, 1)
        column_layout.addLayout(self.work_flow)
        layout.addStretch()

        self.refresh()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt-API
        super().resizeEvent(event)
        wide = self.width() >= TWO_COLUMN_MIN_WIDTH
        direction = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        if self.work_flow.direction() != direction:
            self.work_flow.setDirection(direction)
            self.today_lists.setDirection(
                QBoxLayout.Direction.TopToBottom if wide else QBoxLayout.Direction.LeftToRight
            )

    def _task_panel(self, title: str, subtitle: str, kicker: str) -> tuple[QWidget, QVBoxLayout]:
        panel = QWidget()
        panel.setObjectName("workTaskPanel")
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(18, 16, 18, 18)
        panel_layout.setSpacing(10)

        # Nur der Titel: Kicker und Erklaersatz entfallen (Plan Q4.1) - die Inhalte
        # (Listen, Suchfeld, Knoepfe) erklaeren sich selbst.
        title_label = QLabel(title)
        title_label.setObjectName("sectionTitle")
        panel_layout.addWidget(title_label)
        return panel, panel_layout

    def _today_task(self) -> QWidget:
        """Zielbild: morgens ohne Suchen sehen, was heute ansteht."""
        panel, panel_layout = self._task_panel(
            "Heute",
            "Heutige Lieferungen und fällige Anrufe. Doppelklick öffnet Bestellung bzw. Kunde.",
            "TAGESARBEIT",
        )
        # Nebeneinander, solange die Karte die ganze Breite hat; in der zweispaltigen
        # Ansicht untereinander, sonst werden die Kundennamen abgeschnitten.
        lists = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.today_lists = lists
        lists.setSpacing(16)
        self.today_deliveries_table = self._compact_table(TODAY_DELIVERY_COLUMNS)
        self.today_contacts_table = self._compact_table(TODAY_CONTACT_COLUMNS)
        self.today_deliveries_empty = QLabel("Heute steht keine Lieferung an.")
        self.today_contacts_empty = QLabel("Heute keine fälligen Anrufe.")
        for title, table, empty in (
            ("Heute zu liefern", self.today_deliveries_table, self.today_deliveries_empty),
            ("Heute anrufen", self.today_contacts_table, self.today_contacts_empty),
        ):
            column = QVBoxLayout()
            heading = QLabel(title)
            heading.setObjectName("stepTitle")
            empty.setObjectName("muted")
            column.addWidget(heading)
            column.addWidget(table)
            column.addWidget(empty)
            if table is self.today_deliveries_table:
                # Morgen-Stapel + Tagesdruck: fehlende Lieferscheine gesammelt anlegen, dann drucken.
                self.create_today_delivery_notes_button = QPushButton("Lieferscheine für heute …")
                self.create_today_delivery_notes_button.setToolTip(
                    "Für alle noch offenen Bestellungen von heute gesammelt Lieferscheine erstellen."
                )
                set_button_role(self.create_today_delivery_notes_button, "secondary")
                self.create_today_delivery_notes_button.setEnabled(False)
                self.create_today_delivery_notes_button.clicked.connect(
                    lambda _checked=False: self.create_today_delivery_notes()
                )
                self.print_today_button = QPushButton(f"{begriffe.TAGESDRUCK} heute")
                self.print_today_button.setToolTip("Ladeliste und alle Lieferscheine von heute als ein PDF.")
                set_button_role(self.print_today_button, "secondary")
                self.print_today_button.clicked.connect(lambda _checked=False: self.print_today())
                print_buttons = QWidget()
                print_flow = FlowLayout(print_buttons)
                print_flow.addWidget(self.create_today_delivery_notes_button)
                print_flow.addWidget(self.print_today_button)
                column.addWidget(print_buttons)
            if table is self.today_contacts_table:
                # Odoo "Erledigt und naechste planen": Ergebnis eintragen, Wiedervorlage folgt.
                self.call_done_button = QPushButton("Anruf erledigt")
                set_button_role(self.call_done_button, "secondary")
                self.call_done_button.setEnabled(False)
                self.call_done_button.clicked.connect(self.call_done)
                # Beim Anruf: Bestellung mit den letzten Mengen sofort bereit
                # (Vorschlag Automationen 3.2). Abo-Kunden: ohne Anruf vorbereiten.
                self.prepare_order_button = QPushButton("Bestellung vorbereiten")
                set_button_role(self.prepare_order_button, "primary")
                self.prepare_order_button.setEnabled(False)
                self.prepare_order_button.clicked.connect(lambda _checked=False: self.prepare_order())
                call_row = QHBoxLayout()
                self.call_hint = SelectionHint(
                    "Erst einen Kunden in der Liste anklicken.",
                    table,
                    (self.call_done_button, self.prepare_order_button),
                )
                call_row.addWidget(self.call_hint, 1)
                call_row.addWidget(self.call_done_button)
                call_row.addWidget(self.prepare_order_button)
                column.addLayout(call_row)
            column.addStretch()
            lists.addLayout(column, 1)
        panel_layout.addLayout(lists)
        self.today_contacts_table.itemSelectionChanged.connect(self._update_call_buttons)
        self.today_deliveries_table.doubleClicked.connect(
            lambda index: self._emit_row_id(self.today_deliveries_table, index.row(), self.order_selected)
        )
        self.today_contacts_table.doubleClicked.connect(
            lambda index: self._emit_row_id(self.today_contacts_table, index.row(), self.customer_selected)
        )
        return panel

    def _update_call_buttons(self) -> None:
        selected = bool(self.today_contacts_table.selectedItems())
        self.call_done_button.setEnabled(selected)
        self.prepare_order_button.setEnabled(selected)

    def prepare_order(self) -> None:
        row = self.today_contacts_table.currentRow()
        item = self.today_contacts_table.item(row, 0) if row >= 0 else None
        value = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if value is not None:
            self.prepare_order_requested.emit(int(value))

    def _clarify_task(self) -> QWidget:
        """Pruefautomatik: was heute zu klaeren ist, ein Doppelklick fuehrt hin
        (Vorschlag Automationen 2026-10-17, 2.1)."""
        panel, panel_layout = self._task_panel("Heute zu klären", "", "PRÜFUNG")
        self.clarify_table = self._compact_table(CLARIFY_COLUMNS)
        self.clarify_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.clarify_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.clarify_empty = QLabel("Nichts zu klären.")
        self.clarify_empty.setObjectName("muted")
        self.clarify_hint = QLabel("Doppelklick öffnet den Kunden oder Beleg.")
        self.clarify_hint.setObjectName("muted")
        panel_layout.addWidget(self.clarify_table)
        panel_layout.addWidget(self.clarify_empty)
        panel_layout.addWidget(self.clarify_hint)
        self.clarify_targets: list[tuple[str, int]] = []
        self.clarify_table.doubleClicked.connect(lambda index: self.open_clarify_point(index.row()))
        return panel

    def show_clarify_points(self, points) -> None:
        self.clarify_targets = [(point.target, point.target_id if point.target_id is not None else -1) for point in points]
        self.clarify_table.setRowCount(len(points))
        for row, point in enumerate(points):
            for column, value in enumerate((point.title, point.detail)):
                cell = QTableWidgetItem(value)
                if point.severity == "error" and column == 0:
                    cell.setForeground(QColor("#98211f"))
                self.clarify_table.setItem(row, column, cell)
        self.clarify_table.setVisible(bool(points))
        self.clarify_hint.setVisible(bool(points))
        self.clarify_empty.setVisible(not points)

    def open_clarify_point(self, row: int) -> None:
        if 0 <= row < len(self.clarify_targets):
            target, target_id = self.clarify_targets[row]
            self.clarify_requested.emit(target, target_id)

    def _compact_table(self, columns: tuple[str, ...]) -> QTableWidget:
        table = DataTable(0, len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        bind_table_height(table, min_rows=2, max_rows=6)
        return table

    def _emit_row_id(self, table: QTableWidget, row: int, signal) -> None:
        item = table.item(row, 0)
        value = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if value is not None:
            signal.emit(int(value))

    def _fill_compact_table(self, table: QTableWidget, empty: QLabel, rows: list[tuple[int, tuple[str, ...]]]) -> None:
        table.setRowCount(len(rows))
        for row_index, (row_id, values) in enumerate(rows):
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if column == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, row_id)
                table.setItem(row_index, column, cell)
        table.setVisible(bool(rows))
        empty.setVisible(not rows)

    def show_today(self, orders, contacts, today: str) -> None:
        self._fill_compact_table(
            self.today_deliveries_table,
            self.today_deliveries_empty,
            [
                (
                    order.id,
                    (
                        order.customer.name,
                        order.delivery_slot or "",
                        DELIVERY_NOTE_MISSING if order.status == status_regeln.GEPLANT else DELIVERY_NOTE_READY,
                    ),
                )
                for order in orders
            ],
        )
        has_missing_notes = any(order.status == status_regeln.GEPLANT for order in orders)
        self.create_today_delivery_notes_button.setEnabled(has_missing_notes)
        self._fill_compact_table(
            self.today_contacts_table,
            self.today_contacts_empty,
            [
                (
                    customer.id,
                    (
                        f"{customer.name} (Abo)" if getattr(customer, "abo_active", False) else customer.name,
                        customer.phone or "",
                        "heute" if customer.next_contact_date == today else f"seit {to_display_date(customer.next_contact_date)}",
                    ),
                )
                for customer in contacts
            ],
        )
        # Ueberfaellige Anrufe rot, damit sie nicht wie heutige aussehen
        # (Bedienbarkeits-Test 2026-10-17, B12).
        for row in range(self.today_contacts_table.rowCount()):
            cell = self.today_contacts_table.item(row, 2)
            if cell is not None and cell.text().startswith("seit "):
                cell.setForeground(QColor("#98211f"))

    def _customer_task(self) -> QWidget:
        panel, panel_layout = self._task_panel(
            "Bestellung aufnehmen",
            "Kunde suchen, Hinweise prüfen und direkt eine neue Bestellung starten.",
            "KUNDENSUCHE",
        )
        self.customer_empty_label = QLabel("Bitte erst Kunden importieren oder unter Verwaltung anlegen.")
        self.customer_empty_label.setObjectName("muted")
        self.customer_empty_label.setWordWrap(True)
        panel_layout.addWidget(self.customer_empty_label)
        panel_layout.addWidget(self.customer_select)

        self.customer_search_button = QPushButton("Alle Kunden öffnen")
        self.customer_search_button.setObjectName("secondaryActionButton")
        set_button_role(self.customer_search_button, "secondary")
        self.customer_search_button.setFixedWidth(max(170, self.customer_search_button.sizeHint().width()))
        self.customer_search_button.clicked.connect(lambda _checked=False: self.customer_search_requested.emit())
        panel_layout.addWidget(self.customer_search_button, 0, Qt.AlignmentFlag.AlignLeft)

        panel_layout.addStretch()
        return panel

    def _returns_task(self) -> QWidget:
        panel, panel_layout = self._task_panel(
            begriffe.LIEFERSCHEINE_OHNE_RECHNUNG,
            "Zurückgebrachte Lieferscheine auswählen, Mengen prüfen und Rechnung erstellen.",
            "RÜCKLAUF",
        )
        self.returns_table = DataTable(0, len(RETURN_COLUMNS))
        self.returns_table.setHorizontalHeaderLabels(RETURN_COLUMNS)
        self.returns_table.setMinimumWidth(320)
        bind_table_height(self.returns_table, min_rows=3, max_rows=8)
        self.returns_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.returns_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.returns_table.verticalHeader().setVisible(False)
        self.returns_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.returns_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.returns_table.itemSelectionChanged.connect(self.update_return_button)
        self.returns_table.doubleClicked.connect(self.open_selected_return)
        panel_layout.addWidget(self.returns_table)

        self.returns_empty_label = QLabel("Alle Lieferscheine sind berechnet.")
        self.returns_empty_label.setObjectName("muted")
        self.returns_empty_label.setWordWrap(True)
        panel_layout.addWidget(self.returns_empty_label)

        self.open_return_button = QPushButton(begriffe.RUECKLAUF_ABRECHNEN)
        set_button_role(self.open_return_button, "primary")
        self.open_return_button.setFixedWidth(max(190, self.open_return_button.sizeHint().width()))
        self.open_return_button.setEnabled(False)
        self.open_return_button.clicked.connect(self.open_selected_return)
        self.return_hint = SelectionHint(
            "Erst einen Lieferschein anklicken – Doppelklick öffnet ihn direkt.",
            self.returns_table,
            (self.open_return_button,),
        )
        return_row = QHBoxLayout()
        return_row.addWidget(self.open_return_button)
        return_row.addWidget(self.return_hint, 1)
        panel_layout.addLayout(return_row)
        return panel

    def refresh(self) -> None:
        self._is_refreshing = True
        session = None
        try:
            # Start is a fresh entry point. Retaining a selected customer here
            # would immediately reopen the work area while the list is rebuilt.
            self.customer_select.clear_selection()
            if self.session_factory is None:
                self.customer_empty_label.setText("Keine Datenbankverbindung vorhanden.")
                self.customer_empty_label.setVisible(True)
                self.show_returns([])
                return
            session = self.session_factory()
            customers = list_active_customers(session)
            self.customer_empty_label.setVisible(len(customers) == 0)
            self.customer_select.set_items(customer_search_items(customers))
            returns = list_open_delivery_returns(session)
            self.show_returns(returns)
            self._update_metrics(session, returns)
            today = date.today().isoformat()
            since = (date.today() - timedelta(days=CONTACT_LOOKBACK_DAYS)).isoformat()
            self.show_today(
                list_orders_for_delivery_date(session, today), list_contacts_due_until(session, today, since), today
            )
            self.show_clarify_points(
                [
                    point
                    for point in heute_zu_klaeren(session, date.today())
                    if point.kind not in CLARIFY_KINDS_SHOWN_ELSEWHERE
                ]
            )
        finally:
            if session is not None:
                session.close()
            self._is_refreshing = False

    def create_today_delivery_notes(self) -> None:
        if self.session_factory is None:
            return
        today = date.today().isoformat()
        session = self.session_factory()
        try:
            proposals = sammel_lieferschein_vorschau(session, today)
        finally:
            session.close()
        if not proposals:
            report(self, "Für heute sind keine offenen Bestellungen ohne Lieferschein vorhanden.", "info")
            return
        choice = self.confirm_today_delivery_notes(proposals, today)
        if choice is None:
            return
        selected, open_print = choice
        if not selected:
            return

        def _run() -> list[str]:
            work_session = self.session_factory()
            try:
                assets = get_auto_outputs(work_session, "Lieferschein")
                created = sammel_lieferscheine_erstellen(work_session, selected, assets)
                return [doc.document_number for doc in created]
            finally:
                work_session.close()

        try:
            numbers = run_with_progress(
                self,
                f"Erstelle {len(selected)} Lieferscheine …",
                _run,
                title="Lieferscheine erstellen",
            )
        except Exception as error:  # noqa: BLE001
            report(self, f"Lieferscheine konnten nicht erstellt werden: {error}", "error")
            return
        if numbers:
            summary = (
                f"{len(numbers)} Lieferscheine erstellt: {numbers[0]} bis {numbers[-1]}."
                if len(numbers) > 1
                else f"Lieferschein {numbers[0]} erstellt."
            )
            report(self, summary)
        self.refresh()
        if open_print and numbers:
            self.print_today()

    def confirm_today_delivery_notes(self, proposals, target_date: str):
        dialog = SammelLieferscheinDialog(self, proposals, target_date)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return None
        return dialog.selected_proposals(), dialog.wants_daily_print()

    def print_today(self) -> None:
        if self.session_factory is None:
            return

        def _run() -> Path:
            session = self.session_factory()
            try:
                return build_daily_print(session, date.today().isoformat(), self.daily_print_dir)
            finally:
                session.close()

        try:
            path = run_with_progress(
                self,
                "Tagesdruck (Ladeliste + Lieferscheine) wird erstellt …",
                _run,
                title="Tagesdruck",
            )
        except ValueError as error:
            report(self, str(error), "info")
            return
        except Exception as error:  # noqa: BLE001 - Meldung statt Absturz
            report(self, f"Tagesdruck nicht möglich: {error}", "error")
            return
        if not open_in_file_manager(path):
            report(self, f"Tagesdruck gespeichert: {path}", "info")

    def call_done(self) -> None:
        """Anruf erledigt: Ergebnis protokollieren, naechsten Kontakt setzen, Liste neu laden."""
        row = self.today_contacts_table.currentRow()
        item = self.today_contacts_table.item(row, 0) if row >= 0 else None
        customer_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if customer_id is None or self.session_factory is None:
            return
        customer_name = item.text().removesuffix(" (Abo)")

        def suggest(result: str) -> str:
            session = self.session_factory()
            try:
                return suggest_next_contact(session, int(customer_id), result)
            finally:
                session.close()

        answer = self.ask_contact_result(customer_name, suggest)
        if answer is None:
            return
        result, next_contact_date, note = answer
        session = self.session_factory()
        try:
            contact = record_contact(session, int(customer_id), result, note=note, next_contact_date=next_contact_date)
            next_text = to_display_date(contact.next_contact_date)
        finally:
            session.close()
        report(self, f"{customer_name}: Anruf erledigt, nächster Kontakt {next_text}.")
        self.refresh()

    def ask_contact_result(self, customer_name: str, suggest):
        return ask_contact_result(self, customer_name, suggest)

    def _update_metrics(self, session, returns) -> None:
        summary = get_workload_summary(session)
        self.metric_orders.set_value(str(summary.open_orders))
        self.metric_returns.set_value(str(len(returns)))
        self.metric_invoices.set_value(euro(summary.open_invoice_amount_cents))
        if summary.overdue_invoice_amount_cents > 0:
            self.metric_invoices.set_hint(f"davon {euro(summary.overdue_invoice_amount_cents)} überfällig", "kritisch")
        else:
            self.metric_invoices.set_hint("")

    def open_selected_customer(self) -> None:
        if self._is_refreshing:
            return
        customer_id = self.customer_select.current_value()
        if customer_id is not None:
            self.customer_selected.emit(int(customer_id))

    def show_returns(self, items: list[DeliveryReturnWorkItem], today: date | None = None) -> None:
        self.return_items = items
        today = today or date.today()
        self.returns_table.setRowCount(0)
        for row, item in enumerate(items):
            self.returns_table.insertRow(row)
            waiting, late = _waiting_text(item.delivery_date, today)
            for column, value in enumerate(
                (
                    item.customer_name,
                    item.delivery_note_number,
                    to_display_date(item.delivery_date),
                    waiting,
                )
            ):
                cell = QTableWidgetItem(value)
                if column == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, item.order_id)
                if late and column == 3:
                    # Liegt schon lange: rot, statt eines eigenen Punkts unter "Heute zu klaeren".
                    cell.setForeground(QColor("#98211f"))
                    cell.setToolTip(f"Seit über {RUECKLAUF_NACH_TAGEN} Tagen geliefert und noch nicht berechnet.")
                self.returns_table.setItem(row, column, cell)
        self.returns_empty_label.setVisible(not items)
        self.returns_table.setVisible(bool(items))
        self.open_return_button.setVisible(bool(items))
        self.update_return_button()

    def late_return_rows(self) -> list[int]:
        """Zeilen, deren Lieferschein schon lange auf die Rechnung wartet."""
        return [
            row
            for row in range(self.returns_table.rowCount())
            if self.returns_table.item(row, 3) is not None and self.returns_table.item(row, 3).toolTip()
        ]

    def update_return_button(self) -> None:
        self.open_return_button.setEnabled(self._selected_return_order_id() is not None)

    def open_selected_return(self) -> None:
        order_id = self._selected_return_order_id()
        if order_id is not None:
            self.return_selected.emit(order_id)

    def _selected_return_order_id(self) -> int | None:
        selected = self.returns_table.selectedItems()
        if not selected:
            return None
        row = selected[0].row()
        item = self.returns_table.item(row, 0)
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return int(value) if value is not None else None
