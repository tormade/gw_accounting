"""Dialog "Anruf erledigt": Ergebnis, naechster Kontakt (vorgeschlagen), Notiz.

Wird von der Uebersicht und der Kundenkarte benutzt; die Regel fuer den
Vorschlag liegt im Kern (kern/regeln/wiedervorlage.py).
"""

from datetime import date
from typing import Callable

from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from ..kern.regeln.wiedervorlage import ERGEBNISSE
from .date_input import DateInput
from .components.screen_fit import keep_on_screen
from .layouts import configure_form_layout, set_button_role


def ask_contact_result(
    parent: QWidget, customer_name: str, suggest: Callable[[str], str]
) -> tuple[str, str | None, str | None] | None:
    """Liefert (Ergebnis, naechster Kontakt ISO, Notiz) oder None bei Abbruch."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"Anruf erledigt – {customer_name}")
    # Breit genug fuer den Beispieltext im Notizfeld (war abgeschnitten).
    dialog.setMinimumWidth(500)
    layout = QVBoxLayout(dialog)
    form = QFormLayout()
    configure_form_layout(form)
    result = QComboBox()
    for key, label in ERGEBNISSE.items():
        result.addItem(label, key)
    next_contact = DateInput(suggest(result.currentData()) or date.today().isoformat())
    note = QLineEdit()
    note.setPlaceholderText("z. B. bestellt 4 Kisten, ruft nach dem Fest wieder an")
    form.addRow("Ergebnis", result)
    form.addRow("Nächster Kontakt", next_contact)
    form.addRow("Notiz", note)
    layout.addLayout(form)
    hint = QLabel("Der nächste Kontakt folgt aus dem Rhythmus des Kunden und lässt sich ändern.")
    hint.setObjectName("muted")
    hint.setWordWrap(True)
    layout.addWidget(hint)
    result.currentIndexChanged.connect(lambda _index: next_contact.set_iso_date(suggest(result.currentData())))

    buttons = QHBoxLayout()
    save = QPushButton("Speichern")
    set_button_role(save, "primary")
    cancel = QPushButton("Abbrechen")
    set_button_role(cancel, "quiet")
    buttons.addWidget(save)
    buttons.addStretch()
    buttons.addWidget(cancel)
    layout.addLayout(buttons)
    save.clicked.connect(dialog.accept)
    cancel.clicked.connect(dialog.reject)
    keep_on_screen(dialog)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return result.currentData(), next_contact.iso_date() or None, note.text().strip() or None
