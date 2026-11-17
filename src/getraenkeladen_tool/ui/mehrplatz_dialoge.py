"""Startdialoge fuer den Mehrplatzbetrieb: NAS nicht erreichbar, Programm zu alt, Datenbank belegt.

Die Dialoge erscheinen vor dem Hauptfenster. Sie lassen nie mit einer falschen
oder leeren Datenbank weiterarbeiten - entweder es geht mit der richtigen
weiter, oder das Programm wird beendet.
"""

from pathlib import Path

from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .components.screen_fit import keep_on_screen
from .layouts import set_button_role

ERNEUT = "erneut"
ANDERER_ORDNER = "ordner"
BEENDEN = "beenden"


def _dialog(title: str, text: str, buttons: list[tuple[str, str, str]], extra: QWidget | None = None) -> str:
    dialog = QDialog()
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(520)
    layout = QVBoxLayout(dialog)
    label = QLabel(text)
    label.setWordWrap(True)
    layout.addWidget(label)
    if extra is not None:
        layout.addWidget(extra)
    row = QHBoxLayout()
    chosen: list[str] = []
    for index, (key, caption, role) in enumerate(buttons):
        button = QPushButton(caption)
        set_button_role(button, role)
        button.clicked.connect(lambda _checked=False, value=key: (chosen.append(value), dialog.accept()))
        row.addWidget(button)
        if index == 0:
            row.addStretch()
    layout.addLayout(row)
    keep_on_screen(dialog)
    dialog.exec()
    return chosen[0] if chosen else BEENDEN


def frage_nicht_erreichbar(pfad: Path, detail: str = "") -> str:
    text = (
        "<b>Die gemeinsame Datenbank ist nicht erreichbar.</b><br><br>"
        f"Gesucht wird: {pfad}<br><br>"
        "Bitte prüfen:<br>"
        "• Ist die NAS eingeschaltet und im Netzwerk?<br>"
        "• Ist dieser PC mit dem Netzwerk verbunden?<br>"
        "• Lässt sich der Ordner im Explorer öffnen?<br><br>"
        "Das Programm arbeitet bewusst nicht ohne die gemeinsame Datenbank weiter, "
        "damit keine Daten getrennt voneinander entstehen."
    )
    if detail:
        text += f"<br><br><small>Technisch: {detail}</small>"
    return _dialog(
        "Datenbank nicht erreichbar",
        text,
        [(ERNEUT, "Erneut versuchen", "primary"), (ANDERER_ORDNER, "Anderen Ordner wählen …", "secondary"),
         (BEENDEN, "Beenden", "quiet")],
    )


def waehle_datenordner(start: Path | None = None) -> Path | None:
    chosen = QFileDialog.getExistingDirectory(None, "Ordner mit der gemeinsamen Datenbank wählen", str(start or Path.home()))
    return Path(chosen) if chosen else None


def frage_belegt(detail: str) -> str:
    return _dialog(
        "Datenbank gerade belegt",
        "<b>Ein anderer Arbeitsplatz schreibt gerade sehr lange in die Datenbank.</b><br><br>"
        "Bitte einen Moment warten und dann erneut versuchen."
        f"<br><br><small>Technisch: {detail}</small>",
        [(ERNEUT, "Erneut versuchen", "primary"), (BEENDEN, "Beenden", "quiet")],
    )


def zeige_zu_alt(fehler, starte_setup) -> None:
    """Datenbank ist neuer als dieses Programm: nur Aktualisieren oder Beenden."""
    from .update_bereich import UpdateBereich

    bereich = UpdateBereich()

    def installieren(setup: Path) -> None:
        try:
            starte_setup(setup)
        except OSError as error:
            bereich.status_label.setText(f"Das Update konnte nicht gestartet werden: {error}")
            return
        dialog = bereich.window()
        if isinstance(dialog, QDialog):
            dialog.accept()

    bereich.installation_angefordert.connect(installieren)
    bereich.suche_von_hand()
    _dialog(
        "Programm aktualisieren",
        "<b>Auf einem anderen PC wurde das Programm schon aktualisiert.</b><br><br>"
        "Die gemeinsame Datenbank wurde dabei auf den neuen Stand gebracht. Mit dieser älteren Version "
        "kann hier nicht weitergearbeitet werden. Bitte jetzt aktualisieren – die Daten bleiben erhalten."
        f"<br><br><small>{fehler}</small>",
        [(BEENDEN, "Schließen", "quiet")],
        extra=bereich,
    )
