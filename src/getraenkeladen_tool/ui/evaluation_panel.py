"""Verwaltung -> Auswertungen: Umsatz je Monat, Kunden nach Umsatz, Mengen je Artikel
und das Rechnungsausgangsbuch als Excel (fuer Steuerberater/Voranmeldung).

Die Zahlen kommen aus ``evaluation_service``; hier wird nur angezeigt.
"""

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..services.evaluation_service import (
    MONTH_NAMES,
    export_invoice_register,
    quantities_by_article,
    revenue_by_month,
    top_customers,
)
from .components.data_table import DataTable, configure_columns
from .components.format import euro
from .components.list_export import export_folder, export_list_button
from .file_open import open_in_file_manager
from .layouts import ContentSurface, PageHeader, WorkspaceCard, bind_table_height, set_button_role

MONTH_COLUMNS = ("Monat", "Rechnungen", "Gutschriften", "Netto", "MwSt.", "Brutto")
CUSTOMER_COLUMNS = ("Kunde", "Rechnungen", "Netto", "Brutto")
ARTICLE_COLUMNS = ("Artikel", "Menge", "Netto (ohne Pfand)")


class EvaluationPanel(QWidget):
    back_requested = Signal()

    def __init__(self, session_factory=None) -> None:
        super().__init__()
        self.session_factory = session_factory

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        self.back_button = QPushButton("Zurück zur Verwaltung")
        set_button_role(self.back_button, "quiet")
        self.back_button.clicked.connect(lambda _checked=False: self.back_requested.emit())
        layout.addWidget(
            PageHeader(
                "Auswertungen",
                "Umsatz aus den erstellten Rechnungen (nach Rechnungsdatum); Gutschriften ziehen ab.",
                self.back_button,
            )
        )

        year_row = QHBoxLayout()
        year_row.addWidget(QLabel("Jahr"))
        self.year = QSpinBox()
        self.year.setRange(2000, 2100)
        self.year.setValue(date.today().year)
        self.year.valueChanged.connect(lambda _value: self.refresh())
        year_row.addWidget(self.year)
        year_row.addStretch()
        layout.addLayout(year_row)

        month_card = WorkspaceCard("Umsatz je Monat")
        self.month_table = self._table(MONTH_COLUMNS, stretch=0, rows=12)
        month_card.layout.addWidget(self.month_table)
        month_footer = QHBoxLayout()
        self.year_total_label = QLabel("")
        self.year_total_label.setObjectName("tableFooter")
        month_footer.addWidget(self.year_total_label)
        month_footer.addStretch()
        self.export_list_button = export_list_button(self, self.month_table, "Umsatz je Monat")
        month_footer.addWidget(self.export_list_button)
        month_card.layout.addLayout(month_footer)
        layout.addWidget(month_card)

        register_card = WorkspaceCard(
            "Rechnungsausgangsbuch",
            "Alle Rechnungen und Gutschriften eines Monats mit Netto und MwSt. je Steuersatz - "
            "für den Steuerberater oder die Umsatzsteuer-Voranmeldung.",
        )
        register_row = QHBoxLayout()
        self.register_month = QComboBox()
        self.register_month.addItem("Ganzes Jahr", None)
        for number, name in enumerate(MONTH_NAMES, start=1):
            self.register_month.addItem(name, number)
        self.register_month.setCurrentIndex(self.register_month.findData(date.today().month))
        register_row.addWidget(self.register_month)
        self.register_button = QPushButton("Als Excel öffnen")
        set_button_role(self.register_button, "secondary")
        self.register_button.clicked.connect(self.export_register)
        register_row.addWidget(self.register_button)
        register_row.addStretch()
        register_card.layout.addLayout(register_row)
        layout.addWidget(register_card)

        lists_row = QHBoxLayout()
        lists_row.setSpacing(14)
        customer_card = WorkspaceCard("Kunden nach Umsatz", "Die 25 umsatzstärksten Kunden im Jahr.")
        self.customer_table = self._table(CUSTOMER_COLUMNS, stretch=0)
        customer_card.layout.addWidget(self.customer_table)
        customer_card.layout.addLayout(self._right(export_list_button(self, self.customer_table, "Kunden nach Umsatz")))
        article_card = WorkspaceCard("Mengen je Artikel", "Berechnete Mengen im Jahr.")
        self.article_table = self._table(ARTICLE_COLUMNS, stretch=0)
        article_card.layout.addWidget(self.article_table)
        article_card.layout.addLayout(self._right(export_list_button(self, self.article_table, "Mengen je Artikel")))
        lists_row.addWidget(customer_card, 1)
        lists_row.addWidget(article_card, 1)
        layout.addLayout(lists_row)
        self._sections_layout = layout
        layout.addStretch()

    def add_section(self, section: QWidget) -> None:
        """Weiteren Abschnitt unten anhaengen (z. B. "Listen zum Stichtag" der Rechnungsseite)."""
        self._sections_layout.insertWidget(self._sections_layout.count() - 1, section)

    def _right(self, widget: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(widget)
        return row

    def _table(self, columns: tuple[str, ...], stretch: int, rows: int = 0) -> DataTable:
        table = DataTable(rows, len(columns))
        table.setHorizontalHeaderLabels(columns)
        configure_columns(table, stretch)
        table.empty_text = "Keine Rechnungen in diesem Jahr."
        bind_table_height(table, min_rows=4, max_rows=12)
        return table

    def ensure_loaded(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        if self.session_factory is None:
            return
        year = self.year.value()
        session = self.session_factory()
        try:
            months = revenue_by_month(session, year)
            customers = top_customers(session, f"{year}-01-01", f"{year}-12-31")
            articles = quantities_by_article(session, f"{year}-01-01", f"{year}-12-31")
        finally:
            session.close()
        self._fill(
            self.month_table,
            [
                (MONTH_NAMES[row.month - 1], str(row.count), str(row.credit_count), euro(row.netto_cents),
                 euro(row.mwst_cents), euro(row.brutto_cents))
                for row in months
            ],
        )
        self._fill(
            self.customer_table,
            [(row.name, str(row.count), euro(row.netto_cents), euro(row.brutto_cents)) for row in customers],
        )
        self._fill(self.article_table, [(row.name, str(row.quantity), euro(row.netto_cents)) for row in articles])
        brutto = sum(row.brutto_cents for row in months)
        netto = sum(row.netto_cents for row in months)
        count = sum(row.count for row in months)
        self.year_total_label.setText(
            f"{year}: {count} Rechnungen · {euro(netto)} netto · {euro(brutto)} brutto"
        )

    def _fill(self, table: DataTable, rows: list[tuple[str, ...]]) -> None:
        table.setRowCount(len(rows))
        for row_index, values in enumerate(rows):
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if value.isdigit():
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                table.setItem(row_index, column, item)

    def export_register(self) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            path = export_invoice_register(
                session, self.year.value(), self.register_month.currentData(), export_folder()
            )
        except OSError as error:
            QMessageBox.warning(self, "Rechnungsausgangsbuch", f"Die Datei konnte nicht geschrieben werden.\n\nGrund: {error}")
            return
        finally:
            session.close()
        if not open_in_file_manager(path):
            QMessageBox.information(self, "Rechnungsausgangsbuch", f"Gespeichert unter:\n{path}")
