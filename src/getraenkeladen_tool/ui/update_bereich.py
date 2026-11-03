"""Verwaltung -> Einstellungen: Programm-Update suchen, laden und anstossen."""

from functools import partial
import logging
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton

from .. import __version__
from ..vorgaenge.programm_update import (
    UpdateAngebot,
    UpdateFehler,
    ist_windows_installation,
    lade_update,
    raeume_updates_auf,
    standard_quelle,
    suche_update,
)
from .background_task import BackgroundTask
from .layouts import WorkspaceCard, set_button_role


def _suche_im_hintergrund(aktuell: str, ordner: Path, quelle) -> UpdateAngebot | None:
    raeume_updates_auf(ordner)
    return suche_update(aktuell, quelle)


class UpdateBereich(WorkspaceCard):
    neue_version_gefunden = Signal(str)
    installation_angefordert = Signal(Path)
    _fortschritt = Signal(int)

    def __init__(self, aktuell: str = __version__, update_ordner: Path | None = None, quelle=None) -> None:
        super().__init__("Programm-Update", "Neue Versionen holt sich das Programm aus dem Internet. Ihre Daten bleiben dabei erhalten.")
        self.aktuell = aktuell
        self.update_ordner = update_ordner or Path.home() / ".getraenkeladen_tool" / "updates"
        self.quelle = quelle or standard_quelle()
        self.angebot: UpdateAngebot | None = None
        self.geladenes_setup: Path | None = None
        self.kann_installieren = ist_windows_installation()
        self._such_task = BackgroundTask(self)
        self._lade_task = BackgroundTask(self)

        self.version_label = QLabel(f"Installiert: Version {aktuell}")
        self.version_label.setObjectName("fieldValue")
        self.status_label = QLabel("")
        self.status_label.setObjectName("muted")
        self.status_label.setWordWrap(True)
        self.beschreibung_label = QLabel("")
        self.beschreibung_label.setWordWrap(True)
        self.beschreibung_label.setVisible(False)
        self.suchen_button = QPushButton("Nach Update suchen")
        set_button_role(self.suchen_button, "secondary")
        self.suchen_button.clicked.connect(lambda _checked=False: self.suche_von_hand())
        self.installieren_button = QPushButton("Jetzt aktualisieren")
        set_button_role(self.installieren_button, "primary")
        self.installieren_button.clicked.connect(lambda _checked=False: self.installieren())
        self.installieren_button.setVisible(False)
        knoepfe = QHBoxLayout()
        knoepfe.addWidget(self.suchen_button)
        knoepfe.addWidget(self.installieren_button)
        knoepfe.addStretch()
        self.layout.addWidget(self.version_label)
        self.layout.addWidget(self.beschreibung_label)
        self.layout.addLayout(knoepfe)
        self.layout.addWidget(self.status_label)

        self._fortschritt.connect(lambda prozent: self.status_label.setText(f"Update wird geladen: {prozent} %"))
        if not self.kann_installieren:
            self.suchen_button.setEnabled(False)
            self.status_label.setText("Updates gibt es nur im installierten Programm unter Windows.")

    @property
    def laeuft(self) -> bool:
        return self._such_task.is_running or self._lade_task.is_running

    def suche_beim_start(self) -> None:
        """Beim Start still suchen: ohne Internet soll niemand eine Fehlermeldung sehen."""
        self._suche(still=True)

    def suche_von_hand(self) -> None:
        self.status_label.setText("Suche nach Update ...")
        self._suche(still=False)

    def _suche(self, *, still: bool) -> None:
        if not self.kann_installieren or self.laeuft:
            return
        self.suchen_button.setEnabled(False)
        self._such_task.start(
            partial(_suche_im_hintergrund, self.aktuell, self.update_ordner, self.quelle),
            on_success=lambda angebot: self._zeige_ergebnis(angebot, still=still),
            on_error=lambda fehler: self._zeige_suchfehler(fehler, still=still),
            on_finished=lambda: self.suchen_button.setEnabled(True),
        )

    def _zeige_ergebnis(self, angebot: UpdateAngebot | None, *, still: bool) -> None:
        self.angebot = angebot
        self.geladenes_setup = None
        self.installieren_button.setVisible(angebot is not None)
        self.beschreibung_label.setVisible(angebot is not None and bool(angebot.beschreibung))
        if angebot is None:
            if not still:
                self.status_label.setText("Das Programm ist aktuell.")
            return
        self.beschreibung_label.setText(angebot.beschreibung)
        self.status_label.setText(f"Neue Version {angebot.version} verfügbar.")
        self.neue_version_gefunden.emit(angebot.version)

    def _zeige_suchfehler(self, fehler: Exception, *, still: bool) -> None:
        if still:
            logging.getLogger("getraenkeladen_tool").info("Update-Suche beim Start: %s", fehler)
            return
        self.status_label.setText(str(fehler))

    def installieren(self) -> None:
        if self.laeuft or self.angebot is None:
            return
        if self.geladenes_setup is not None:
            self._frage_nach_installation()
            return
        self.installieren_button.setEnabled(False)
        self.suchen_button.setEnabled(False)
        self.status_label.setText("Update wird geladen ...")
        self._lade_task.start(
            partial(lade_update, self.angebot, self.update_ordner, self.quelle, self._fortschritt.emit),
            on_success=self._nach_download,
            on_error=self._zeige_ladefehler,
            on_finished=self._knoepfe_freigeben,
        )

    def _knoepfe_freigeben(self) -> None:
        self.installieren_button.setEnabled(True)
        self.suchen_button.setEnabled(True)

    def _nach_download(self, setup: Path) -> None:
        self.geladenes_setup = setup
        self.status_label.setText("Update geladen und geprüft.")
        self._frage_nach_installation()

    def _zeige_ladefehler(self, fehler: Exception) -> None:
        self.status_label.setText(str(fehler) if isinstance(fehler, UpdateFehler) else f"Update fehlgeschlagen: {fehler}")

    def _frage_nach_installation(self) -> None:
        antwort = QMessageBox.question(
            self,
            "Update installieren",
            f"Version {self.angebot.version} jetzt installieren?\n\n"
            "Das Programm schließt sich, das Update dauert etwa eine Minute. "
            "Danach startet das Programm von selbst neu.",
        )
        if antwort == QMessageBox.StandardButton.Yes:
            self.installation_angefordert.emit(self.geladenes_setup)
