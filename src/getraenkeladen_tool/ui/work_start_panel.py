from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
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

from ..services.customer_service import list_active_customers
from ..services.report_service import DeliveryReturnWorkItem, list_open_delivery_returns
from ..services.workload_service import get_workload_summary
from .date_input import to_display_date
from .layouts import ContentSurface, MetricTile, PageHeader, set_button_role
from .searchable_select import SearchableSelect


RETURN_COLUMNS = ("Kunde", "Lieferschein", "Datum", "Zeit")


class WorkStartPanel(QWidget):
    customer_search_requested = Signal()
    customer_selected = Signal(int)
    return_selected = Signal(int)

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.return_items: list[DeliveryReturnWorkItem] = []
        self._is_refreshing = False
        self.customer_select = SearchableSelect("Kundenname eingeben, z. B. Metzgerei oder Cafe")
        self.customer_select.selection_changed.connect(self.open_selected_customer)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        work_column = QWidget()
        work_column.setObjectName("workStartColumn")
        work_column.setMaximumWidth(980)
        work_column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        column_layout = QVBoxLayout(work_column)
        column_layout.setContentsMargins(0, 0, 0, 0)
        column_layout.setSpacing(20)
        layout.addWidget(work_column, 0, Qt.AlignmentFlag.AlignTop)

        column_layout.addWidget(
            PageHeader(
                "Übersicht",
                "Kunde auswählen oder zurückgebrachte Lieferscheine abrechnen.",
                kicker="BETRIEBSZENTRALE",
            )
        )

        # Kennzahlen zuerst: Beim Blick auf den Bildschirm soll sofort klar sein,
        # wie viel Arbeit heute offen ist.
        self.metric_orders = MetricTile("Offene Aufträge", "0")
        self.metric_returns = MetricTile("Offene Rückläufe", "0")
        self.metric_invoices = MetricTile("Offene Rechnungen", "0,00 EUR")
        metric_row = QHBoxLayout()
        metric_row.setSpacing(16)
        for tile in (self.metric_orders, self.metric_returns, self.metric_invoices):
            metric_row.addWidget(tile, 1)
        column_layout.addLayout(metric_row)

        work_flow = QVBoxLayout()
        work_flow.setSpacing(16)
        work_flow.addWidget(self._customer_task())
        work_flow.addWidget(self._returns_task())
        column_layout.addLayout(work_flow)
        layout.addStretch()

        self.refresh()

    def _task_panel(self, title: str, subtitle: str, kicker: str) -> tuple[QWidget, QVBoxLayout]:
        panel = QWidget()
        panel.setObjectName("workTaskPanel")
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(18, 16, 18, 18)
        panel_layout.setSpacing(10)

        kicker_label = QLabel(kicker)
        kicker_label.setObjectName("cardKicker")
        panel_layout.addWidget(kicker_label)

        title_label = QLabel(title)
        title_label.setObjectName("sectionTitle")
        panel_layout.addWidget(title_label)

        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("sectionSubtitle")
        subtitle_label.setWordWrap(True)
        panel_layout.addWidget(subtitle_label)
        return panel, panel_layout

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
        self.customer_search_button.setFixedWidth(170)
        self.customer_search_button.clicked.connect(lambda _checked=False: self.customer_search_requested.emit())
        panel_layout.addWidget(self.customer_search_button, 0, Qt.AlignmentFlag.AlignLeft)
        panel_layout.addStretch()
        return panel

    def _returns_task(self) -> QWidget:
        panel, panel_layout = self._task_panel(
            "Offene Lieferschein-Rückläufe",
            "Zurückgebrachte Lieferscheine auswählen, Mengen prüfen und Rechnung erstellen.",
            "RÜCKLAUF",
        )
        self.returns_table = QTableWidget(0, len(RETURN_COLUMNS))
        self.returns_table.setHorizontalHeaderLabels(RETURN_COLUMNS)
        self.returns_table.setMinimumWidth(320)
        self.returns_table.setMinimumHeight(210)
        self.returns_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.returns_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.returns_table.verticalHeader().setVisible(False)
        self.returns_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.returns_table.setColumnWidth(1, 118)
        self.returns_table.setColumnWidth(2, 94)
        self.returns_table.setColumnWidth(3, 72)
        self.returns_table.itemSelectionChanged.connect(self.update_return_button)
        self.returns_table.doubleClicked.connect(self.open_selected_return)
        panel_layout.addWidget(self.returns_table)

        self.returns_empty_label = QLabel("Keine offenen Rückläufe.")
        self.returns_empty_label.setObjectName("muted")
        self.returns_empty_label.setWordWrap(True)
        panel_layout.addWidget(self.returns_empty_label)

        self.open_return_button = QPushButton("Rücklauf bearbeiten")
        set_button_role(self.open_return_button, "primary")
        self.open_return_button.setFixedWidth(190)
        self.open_return_button.setEnabled(False)
        self.open_return_button.clicked.connect(self.open_selected_return)
        panel_layout.addWidget(self.open_return_button, 0, Qt.AlignmentFlag.AlignLeft)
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
            self.customer_select.set_items(
                (
                    customer.name,
                    customer.id,
                    " | ".join(
                        value
                        for value in (
                            customer.address or "",
                            customer.delivery_notes or "",
                        )
                        if value
                    ),
                )
                for customer in customers
            )
            returns = list_open_delivery_returns(session)
            self.show_returns(returns)
            self._update_metrics(session, returns)
        finally:
            if session is not None:
                session.close()
            self._is_refreshing = False

    def _update_metrics(self, session, returns) -> None:
        summary = get_workload_summary(session)
        self.metric_orders.set_value(str(summary.open_orders))
        self.metric_returns.set_value(str(len(returns)))
        self.metric_invoices.set_value(f"{summary.open_invoice_amount_cents / 100:.2f} EUR".replace(".", ","))

    def open_selected_customer(self) -> None:
        if self._is_refreshing:
            return
        customer_id = self.customer_select.current_value()
        if customer_id is not None:
            self.customer_selected.emit(int(customer_id))

    def show_returns(self, items: list[DeliveryReturnWorkItem]) -> None:
        self.return_items = items
        self.returns_table.setRowCount(0)
        for row, item in enumerate(items):
            self.returns_table.insertRow(row)
            for column, value in enumerate(
                (
                    item.customer_name,
                    item.delivery_note_number,
                    to_display_date(item.delivery_date),
                    item.delivery_slot or "",
                )
            ):
                cell = QTableWidgetItem(value)
                if column == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, item.order_id)
                self.returns_table.setItem(row, column, cell)
        self.returns_empty_label.setVisible(not items)
        self.returns_table.setVisible(bool(items))
        self.open_return_button.setVisible(bool(items))
        self.update_return_button()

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
