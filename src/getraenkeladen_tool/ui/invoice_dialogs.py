"""Gemeinsame Dialoge fuer Rechnungen: Zahlung erfassen, Zahlung loeschen, Stornieren.

Werden von der Rechnungskarte benutzt; die Fachlogik liegt in den Services.
"""

from datetime import date

from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..kern.regeln.betrag import parse_euro_cents
from .components.format import euro as _euro
from .date_input import DateInput
from .layouts import configure_form_layout, set_button_role


def ask_payment(parent: QWidget, document_number: str, remaining_cents: int) -> tuple[int, str, str | None] | None:
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"Zahlung zu {document_number}")
    layout = QVBoxLayout(dialog)
    form = QFormLayout()
    configure_form_layout(form)
    amount = QLineEdit(f"{remaining_cents / 100:.2f}".replace(".", ","))
    payment_date = DateInput(date.today().isoformat())
    note = QLineEdit()
    note.setPlaceholderText("z. B. Überweisung, bar, Kontoauszug 12")
    form.addRow("Betrag €", amount)
    form.addRow("Datum", payment_date)
    form.addRow("Notiz", note)
    layout.addLayout(form)
    hint = QLabel(f"Noch offen: {_euro(remaining_cents)}")
    hint.setObjectName("muted")
    layout.addWidget(hint)
    buttons = QHBoxLayout()
    save = QPushButton("Zahlung speichern")
    set_button_role(save, "primary")
    cancel = QPushButton("Abbrechen")
    set_button_role(cancel, "quiet")
    buttons.addWidget(save)
    buttons.addStretch()
    buttons.addWidget(cancel)
    layout.addLayout(buttons)
    result: list[tuple[int, str, str | None]] = []

    def accept() -> None:
        try:
            cents = parse_euro_cents(amount.text())
        except ValueError as error:
            hint.setText(str(error))
            return
        if cents <= 0:
            hint.setText("Bitte einen Betrag größer 0 eingeben.")
            return
        result.append((cents, payment_date.iso_date() or date.today().isoformat(), note.text().strip() or None))
        dialog.accept()

    save.clicked.connect(accept)
    cancel.clicked.connect(dialog.reject)
    dialog.exec()
    return result[0] if result else None


def confirm_delete_payment(parent: QWidget, amount: str, payment_date: str) -> bool:
    answer = QMessageBox.question(
        parent,
        "Zahlung löschen?",
        f"Zahlung über {amount} vom {payment_date} löschen?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return answer == QMessageBox.StandardButton.Yes


def ask_credit_note_number(parent: QWidget, invoice_number: str, amount: str, customer_name: str, suggestion: str) -> str | None:
    dialog = QDialog(parent)
    dialog.setWindowTitle("Rechnung stornieren?")
    layout = QVBoxLayout(dialog)
    text = QLabel(
        f"Rechnung {invoice_number} über {amount} an {customer_name} stornieren?\n\n"
        "Es entsteht eine Gutschrift mit denselben Positionen (PDF laut Einstellungen im Kundenordner). "
        "Der offene Posten wird als storniert markiert, die Bestellung kann danach mit einer "
        "neuen Rechnungsnummer abgerechnet werden."
    )
    text.setWordWrap(True)
    layout.addWidget(text)
    form = QFormLayout()
    configure_form_layout(form)
    number_field = QLineEdit(suggestion)
    form.addRow("Gutschrift-Nummer", number_field)
    layout.addLayout(form)
    buttons = QHBoxLayout()
    confirm = QPushButton("Stornieren")
    set_button_role(confirm, "danger")
    cancel = QPushButton("Abbrechen")
    set_button_role(cancel, "quiet")
    buttons.addWidget(confirm)
    buttons.addStretch()
    buttons.addWidget(cancel)
    layout.addLayout(buttons)
    chosen: list[str] = []

    def accept() -> None:
        if number_field.text().strip():
            chosen.append(number_field.text().strip())
            dialog.accept()

    confirm.clicked.connect(accept)
    cancel.clicked.connect(dialog.reject)
    dialog.exec()
    return chosen[0] if chosen else None


def confirm_overpayment(parent: QWidget, overpaid_cents: int, remaining_cents: int) -> bool:
    answer = QMessageBox.question(
        parent,
        "Zahlung höher als offen",
        f"Die Zahlung ist {_euro(overpaid_cents)} höher als der offene Rest von {_euro(remaining_cents)}.\n\n"
        "Trotzdem so erfassen? (Der Mehrbetrag bleibt als Guthaben des Kunden stehen.)",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return answer == QMessageBox.StandardButton.Yes
