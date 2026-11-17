"""Gemeinsame Dialoge fuer Rechnungen: Zahlung erfassen, Zahlung loeschen, Stornieren.

Werden von der Rechnungskarte benutzt; die Fachlogik liegt in den Services.
"""

from datetime import date

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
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
from ..kern.regeln.zahlung import ist_sepa, ist_ueberweisung
from ..services.report_service import PAYMENT_METHODS, WRITE_OFF_REASONS
from .components.format import euro as _euro
from .date_input import DateInput
from .components.screen_fit import keep_on_screen
from .layouts import configure_form_layout, set_button_role


def ask_payment(
    parent: QWidget,
    document_number: str,
    remaining_cents: int,
    default_method: str | None = None,
    customer_name: str | None = None,
) -> tuple[int, str, str | None, str | None, str | None] | None:
    """(Betrag, Datum, Notiz, Zahlungsart, Grund fuer ausgebuchten Rest oder None)."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"Zahlung zu {document_number}")
    # Nicht zu schmal, und oben steht, worum es geht: Rechnung, Kunde, offener Betrag.
    dialog.setMinimumWidth(440)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 20, 22, 18)
    layout.setSpacing(12)
    title = QLabel(f"Zahlung zu Rechnung {document_number}")
    title.setObjectName("sectionTitle")
    layout.addWidget(title)
    context = QLabel(" · ".join(part for part in (customer_name, f"noch offen {_euro(remaining_cents)}") if part))
    context.setObjectName("sectionSubtitle")
    context.setWordWrap(True)
    layout.addWidget(context)
    form = QFormLayout()
    configure_form_layout(form)
    amount = QLineEdit(f"{remaining_cents / 100:.2f}".replace(".", ","))
    payment_date = DateInput(date.today().isoformat())
    method = QComboBox()
    method.addItems(PAYMENT_METHODS)
    preselect = _method_for(default_method)
    if preselect:
        method.setCurrentText(preselect)
    note = QLineEdit()
    note.setPlaceholderText("z. B. Kontoauszug 12")
    form.addRow("Betrag €", amount)
    form.addRow("Datum", payment_date)
    form.addRow("Zahlungsart", method)
    form.addRow("Notiz", note)
    layout.addLayout(form)
    # Zeile fuer Eingabefehler; der offene Betrag steht schon oben.
    hint = QLabel("")
    hint.setObjectName("muted")
    hint.setVisible(False)
    layout.addWidget(hint)
    # Differenz-Behandlung wie Odoo: Rest offen lassen oder mit Grund ausbuchen.
    difference_row = QHBoxLayout()
    write_off = QCheckBox("Rest ausbuchen:")
    reason = QComboBox()
    reason.addItems(WRITE_OFF_REASONS)
    difference_row.addWidget(write_off)
    difference_row.addWidget(reason)
    difference_row.addStretch()
    difference_box = QWidget()
    difference_box.setLayout(difference_row)
    difference_box.setVisible(False)
    layout.addWidget(difference_box)

    def update_difference() -> None:
        try:
            cents = parse_euro_cents(amount.text())
        except ValueError:
            difference_box.setVisible(False)
            return
        rest = remaining_cents - cents
        difference_box.setVisible(0 < rest < remaining_cents)
        write_off.setText(f"Rest {_euro(max(rest, 0))} ausbuchen:")

    amount.textChanged.connect(lambda _text: update_difference())
    buttons = QHBoxLayout()
    save = QPushButton("Zahlung speichern")
    set_button_role(save, "primary")
    cancel = QPushButton("Abbrechen")
    set_button_role(cancel, "quiet")
    # Reihenfolge wie in den anderen Dialogen: Hauptaktion links, Abbrechen rechts.
    buttons.addWidget(save)
    buttons.addStretch()
    buttons.addWidget(cancel)
    save.setDefault(True)
    layout.addLayout(buttons)
    result: list[tuple] = []

    def accept() -> None:
        try:
            cents = parse_euro_cents(amount.text())
        except ValueError as error:
            hint.setText(str(error))
            hint.setVisible(True)
            return
        if cents <= 0:
            hint.setText("Bitte einen Betrag größer 0 eingeben.")
            hint.setVisible(True)
            return
        result.append(
            (
                cents,
                payment_date.iso_date() or date.today().isoformat(),
                note.text().strip() or None,
                method.currentText(),
                reason.currentText() if difference_box.isVisible() and write_off.isChecked() else None,
            )
        )
        dialog.accept()

    save.clicked.connect(accept)
    cancel.clicked.connect(dialog.reject)
    keep_on_screen(dialog)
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
    keep_on_screen(dialog)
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


def _method_for(payment_method: str | None) -> str | None:
    """Zahlart des Kunden -> vorbelegte Zahlungsart im Dialog."""
    if ist_sepa(payment_method):
        return "Lastschrift"
    if ist_ueberweisung(payment_method):
        return "Überweisung"
    if "bar" in (payment_method or "").lower():
        return "Bar"
    return None
