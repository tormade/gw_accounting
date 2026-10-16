"""Knopf "Liste als Excel" fuer jede DataTable.

Exportiert genau das, was die Liste zeigt (Suche, Filter, Sortierung), in den
Ordner "Listen" im Ablageordner und oeffnet die Datei sofort.
"""

from pathlib import Path

from PySide6.QtWidgets import QMessageBox, QPushButton, QWidget

from ...services.list_export_service import list_file_name, write_list_workbook
from ..file_open import open_in_file_manager
from ..layouts import set_button_role
from .data_table import DataTable


def export_folder() -> Path:
    # Das Programm arbeitet im Ablageordner (app.activate_storage_root).
    return Path.cwd() / "Listen"


def export_list_button(parent: QWidget, table: DataTable, title: str) -> QPushButton:
    button = QPushButton("Liste als Excel")
    set_button_role(button, "quiet")
    button.setToolTip("Was die Liste gerade zeigt, als Excel-Datei öffnen")
    button.clicked.connect(lambda _checked=False: export_table(parent, table, title))
    return button


def export_table(parent: QWidget, table: DataTable, title: str) -> Path | None:
    rows = table.visible_rows()
    try:
        path = write_list_workbook(export_folder() / list_file_name(title), title, table.header_labels(), rows)
    except OSError as error:
        QMessageBox.warning(parent, "Liste als Excel", f"Die Datei konnte nicht geschrieben werden.\n\nGrund: {error}")
        return None
    if not open_in_file_manager(path):
        QMessageBox.information(parent, "Liste als Excel", f"Gespeichert unter:\n{path}")
    return path
