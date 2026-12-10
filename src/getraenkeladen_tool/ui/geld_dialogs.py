"""Dialoge fuer Kontoauszug, Zahlungserinnerungen und Monatsabschluss.

Vorschlag Automationen 2026-10-17, 3.3, 3.5, 3.6. Die Logik steckt in den
Diensten; hier wird nur gezeigt, ausgewaehlt und bestaetigt.
"""

from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..services.kontoauszug_service import STATUS_TEXT
from .components.data_table import DataTable, configure_columns
from .components.format import euro
from .components.screen_fit import fit_to_screen
from .layouts import set_button_role
from .date_input import to_display_date

BANK_COLUMNS = ("Übernehmen", "Datum", "Von", "Verwendungszweck", "Betrag", "Rechnung", "Ergebnis")
UNSELECTABLE = {"schon_erfasst", "schon_bezahlt", "kein_treffer"}


class BankImportDialog(QDialog):
    """Vorschlaege aus dem Kontoauszug: angehakte Zeilen werden als Zahlung eingetragen."""

    def __init__(self, parent, matches) -> None:
        super().__init__(parent)
        self.matches = matches
        self.setWindowTitle("Kontoauszug – Zahlungen zuordnen")
        fit_to_screen(self, 1080, 560)
        layout = QVBoxLayout(self)
        found = sum(1 for match in matches if match.open_item_id is not None and match.status not in UNSELECTABLE)
        intro = QLabel(
            f"{len(matches)} Zahlungseingänge gelesen, {found} passen zu offenen Rechnungen. Angehakte Zeilen werden "
            "beim Übernehmen als Zahlung eingetragen – mit Buchungsdatum und Verwendungszweck. „Vermutlich“ bitte prüfen."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.table = DataTable(len(matches), len(BANK_COLUMNS))
        self.table.setHorizontalHeaderLabels(BANK_COLUMNS)
        configure_columns(self.table, 3)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        # Ohne Zeilenmarkierung: Sie zeichnete neben dem Haken ein leeres Kaestchen, das wie
        # ein Darstellungsfehler aussah. Angehakt wird direkt im Kaestchen.
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        for row, match in enumerate(matches):
            check = QTableWidgetItem("")
            if match.status in UNSELECTABLE or match.open_item_id is None:
                check.setFlags(Qt.ItemFlag.ItemIsEnabled)
            else:
                check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                check.setCheckState(Qt.CheckState.Checked if match.selected else Qt.CheckState.Unchecked)
            self.table.setItem(row, 0, check)
            values = (
                to_display_date(match.umsatz.booking_date),
                match.umsatz.name,
                match.umsatz.purpose,
                euro(match.umsatz.amount_cents),
                f"{match.document_number} · {match.customer_name}" if match.document_number else "–",
                STATUS_TEXT.get(match.status, match.status),
            )
            for column, value in enumerate(values, start=1):
                item = QTableWidgetItem(value)
                if column == 6 and match.status in ("zu_viel", "vermutlich", "kein_treffer"):
                    item.setForeground(QColor("#98211f"))
                self.table.setItem(row, column, item)
        layout.addWidget(self.table, 1)
        buttons = QDialogButtonBox()
        self.apply_button = buttons.addButton("Ausgewählte übernehmen", QDialogButtonBox.ButtonRole.AcceptRole)
        set_button_role(self.apply_button, "primary")
        set_button_role(buttons.addButton("Abbrechen", QDialogButtonBox.ButtonRole.RejectRole), "quiet")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_matches(self):
        chosen = []
        for row, match in enumerate(self.matches):
            item = self.table.item(row, 0)
            if item is not None and item.flags() & Qt.ItemFlag.ItemIsUserCheckable and item.checkState() == Qt.CheckState.Checked:
                chosen.append(match)
        return chosen


class MonthEndDialog(QDialog):
    """Monatsabschluss in drei Schritten: pruefen, Rechnungsausgangsbuch, festschreiben."""

    def __init__(self, parent, month: str, month_name: str, checks: list[str], open_register, lock_month) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{month_name} abschließen")
        fit_to_screen(self, 720, 480)
        year, number = int(month[:4]), int(month[5:7])
        last_day = (date(year + number // 12, number % 12 + 1, 1) - timedelta(days=1)).isoformat()
        layout = QVBoxLayout(self)
        step1 = QLabel("<b>1. Prüfen</b>")
        layout.addWidget(step1)
        check_text = QLabel("\n".join(f"• {check}" for check in checks) if checks else "Alles erledigt – nichts offen.")
        check_text.setWordWrap(True)
        check_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(check_text)
        layout.addWidget(QLabel("<b>2. Rechnungsausgangsbuch</b> – für den Steuerberater oder die Voranmeldung."))
        self.register_button = QPushButton(f"Rechnungsausgangsbuch {month_name} öffnen")
        set_button_role(self.register_button, "secondary")
        self.register_button.clicked.connect(lambda _checked=False: open_register(year, number))
        layout.addWidget(self.register_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(
            QLabel(f"<b>3. Festschreiben</b> – Rechnungen bis {to_display_date(last_day)} lassen sich danach nur noch stornieren.")
        )
        self.lock_button = QPushButton(f"Festschreiben bis {to_display_date(last_day)}")
        set_button_role(self.lock_button, "primary")
        self.lock_button.clicked.connect(lambda _checked=False: (lock_month(last_day), self.accept()))
        layout.addWidget(self.lock_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()
        close = QPushButton("Schließen")
        set_button_role(close, "quiet")
        close.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(close)
        layout.addLayout(row)


REMINDER_COLUMNS = ("Auswahl", "Rechnung", "Kunde", "E-Mail", "Stufe", "überfällig", "offen")


class ErinnerungenDialog(QDialog):
    """Vorschau fuer faellige Zahlungserinnerungen: als PDF drucken oder per E-Mail vorbereiten."""

    def __init__(self, parent, reminders) -> None:
        super().__init__(parent)
        self.reminders = list(reminders)
        self.action: str = "print"
        self.setWindowTitle("Zahlungserinnerungen")
        fit_to_screen(self, 920, 520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        intro = QLabel(
            "Für die angehakten überfälligen Rechnungen können Sie ein PDF zum Drucken erzeugen "
            "oder direkt E-Mail-Entwürfe inkl. Rechnungs-PDF vorbereiten."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.table = DataTable(len(self.reminders), len(REMINDER_COLUMNS))
        self.table.setHorizontalHeaderLabels(REMINDER_COLUMNS)
        configure_columns(self.table, 2)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        for row, entry in enumerate(self.reminders):
            check = QTableWidgetItem("")
            check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Qt.CheckState.Checked)
            self.table.setItem(row, 0, check)
            values = (
                entry.document_number,
                entry.customer_name,
                entry.email or "–",
                f"{entry.level}. Erinnerung",
                f"{entry.days_overdue} Tage",
                euro(entry.remaining_cents),
            )
            for col, value in enumerate(values, start=1):
                item = QTableWidgetItem(value)
                if col == 6:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, col, item)
        layout.addWidget(self.table, 1)

        buttons = QHBoxLayout()
        self.print_button = QPushButton("Als PDF drucken")
        set_button_role(self.print_button, "primary")
        self.email_button = QPushButton("Per E-Mail vorbereiten")
        set_button_role(self.email_button, "secondary")
        cancel = QPushButton("Abbrechen")
        set_button_role(cancel, "quiet")
        buttons.addWidget(self.print_button)
        buttons.addWidget(self.email_button)
        buttons.addStretch()
        buttons.addWidget(cancel)
        layout.addLayout(buttons)

        self.print_button.clicked.connect(self._choose_print)
        self.email_button.clicked.connect(self._choose_email)
        cancel.clicked.connect(self.reject)
        self.table.itemChanged.connect(lambda _item: self._update_buttons())
        self._update_buttons()

    def selected_reminders(self) -> list:
        chosen = []
        for row, entry in enumerate(self.reminders):
            item = self.table.item(row, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                chosen.append(entry)
        return chosen

    def _choose_print(self) -> None:
        self.action = "print"
        self.accept()

    def _choose_email(self) -> None:
        self.action = "email"
        self.accept()

    def _update_buttons(self) -> None:
        chosen = self.selected_reminders()
        with_mail = sum(1 for entry in chosen if entry.email)
        self.print_button.setEnabled(bool(chosen))
        self.email_button.setEnabled(with_mail > 0)
        self.email_button.setText(
            f"Per E-Mail vorbereiten ({with_mail})" if with_mail else "Per E-Mail (keine E-Mail hinterlegt)"
        )
