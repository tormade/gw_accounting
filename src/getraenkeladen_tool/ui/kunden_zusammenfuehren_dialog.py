"""Dialog "Kunden zusammenfuehren": bleibenden Kunden waehlen, Vorschau lesen, bestaetigen."""

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..services.customer_service import list_active_customers
from ..services.kunden_zusammenfuehren_service import MergePreview, preview_merge
from .components.screen_fit import keep_on_screen
from .customer_search_items import customer_search_items
from .layouts import set_button_role
from .searchable_select import SearchableSelect


def preview_text(preview: MergePreview) -> str:
    """Vorschau in Saetzen: was umgehaengt, was ergaenzt wird und was unterschiedlich bleibt."""
    moved = [
        text
        for count, text in (
            (preview.orders, "Bestellung" if preview.orders == 1 else "Bestellungen"),
            (preview.documents, "Beleg" if preview.documents == 1 else "Belege"),
            (preview.contacts, "Kontakteintrag" if preview.contacts == 1 else "Kontakteinträge"),
            (preview.assortment_items, "Artikel der letzten Mengen"),
        )
        if count
        for text in (f"{count} {text}",)
    ]
    lines = [f"Es bleibt: {preview.keep_name}.", f"Archiviert wird: {preview.remove_name}."]
    lines.append("Umgehängt werden: " + (", ".join(moved) if moved else "nichts – der Kunde hat keine Vorgänge") + ".")
    if preview.filled_fields:
        lines.append("Ergänzt wird beim bleibenden Kunden: " + ", ".join(preview.filled_fields) + ".")
    for label, keep_value, remove_value in preview.differences:
        lines.append(f"Unterschiedlich – es gilt der bleibende Kunde: {label} „{keep_value}“ (statt „{remove_value}“).")
    lines.append("Gedruckte Rechnungen und Lieferscheine bleiben unverändert.")
    return "\n".join(lines)


def ask_merge_target(parent: QWidget, session_factory, remove_id: int, remove_name: str) -> int | None:
    """Fragt, in welchen Kunden ``remove_id`` ueberfuehrt wird. None = abgebrochen."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Kunden zusammenführen")
    dialog.setMinimumWidth(620)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 20, 22, 18)
    layout.setSpacing(12)
    title = QLabel(f"„{remove_name}“ mit einem anderen Kunden zusammenführen")
    title.setObjectName("sectionTitle")
    title.setWordWrap(True)
    layout.addWidget(title)
    intro = QLabel(
        "Für doppelt angelegte Kunden. Wählen Sie den Kunden, der bleiben soll. Bestellungen, Belege und "
        "Kontakte wandern zu ihm; der hier gewählte Kunde wird archiviert und lässt sich wiederherstellen."
    )
    intro.setObjectName("sectionSubtitle")
    intro.setWordWrap(True)
    layout.addWidget(intro)

    session = session_factory()
    try:
        customers = [customer for customer in list_active_customers(session) if customer.id != remove_id]
    finally:
        session.close()
    target = SearchableSelect("Bleibenden Kunden suchen", show_subtitle=True, list_height=220)
    target.set_items(customer_search_items(customers))
    layout.addWidget(target)
    preview_label = QLabel("")
    preview_label.setWordWrap(True)
    preview_label.setVisible(False)
    layout.addWidget(preview_label)

    buttons = QHBoxLayout()
    confirm = QPushButton("Zusammenführen")
    set_button_role(confirm, "primary")
    confirm.setEnabled(False)
    cancel = QPushButton("Abbrechen")
    set_button_role(cancel, "quiet")
    buttons.addWidget(confirm)
    buttons.addStretch()
    buttons.addWidget(cancel)
    layout.addLayout(buttons)

    def refresh_preview() -> None:
        keep_id = target.current_value()
        confirm.setEnabled(keep_id is not None)
        preview_label.setVisible(keep_id is not None)
        if keep_id is None:
            return
        preview_session = session_factory()
        try:
            preview_label.setText(preview_text(preview_merge(preview_session, int(keep_id), remove_id)))
        except ValueError as error:
            preview_label.setText(str(error))
            confirm.setEnabled(False)
        finally:
            preview_session.close()

    target.selection_changed.connect(refresh_preview)
    confirm.clicked.connect(dialog.accept)
    cancel.clicked.connect(dialog.reject)
    keep_on_screen(dialog)
    if dialog.exec() != QDialog.DialogCode.Accepted or target.current_value() is None:
        return None
    return int(target.current_value())
