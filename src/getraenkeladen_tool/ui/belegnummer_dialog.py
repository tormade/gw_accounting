"""Einstellungen -> Belegnummern aendern: bewusst nicht im normalen Formular.

Das Format gilt fuer ein ganzes Geschaeftsjahr. Gibt es im laufenden Jahr schon
Belege, wirkt eine Aenderung erst ab dem 1. Januar des Folgejahres. Speichern geht
erst nach der Bestaetigung, dass die Buchhaltung Bescheid weiss.
"""

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
)

from ..kern.regeln.belegnummer import STELLEN_MAX, STELLEN_MIN, Nummernformat
from .layouts import configure_form_layout

TRENNER_OPTIONEN = (("-", "Bindestrich (RE-2027-000001)"), ("", "ohne (RE2027000001)"))


class BelegnummerFormatDialog(QDialog):
    def __init__(self, parent, aktuell: Nummernformat, gueltig_ab: int, aktuelles_jahr: int) -> None:
        super().__init__(parent)
        self.gueltig_ab = gueltig_ab
        self.setWindowTitle("Belegnummern ändern")
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Rechnungsnummern müssen einmalig und fortlaufend sein. Ein Wechsel des Formats sollte mit der "
            "Buchhaltung bzw. dem Steuerberater abgestimmt sein.\n\n"
            + (
                f"Im laufenden Jahr gibt es bereits Belege. Das neue Format gilt deshalb erst ab 1.1.{gueltig_ab} – "
                "bis dahin bleibt die bisherige Nummernreihe."
                if gueltig_ab > aktuelles_jahr
                else f"Im Jahr {gueltig_ab} gibt es noch keine Belege. Das neue Format gilt sofort."
            )
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        configure_form_layout(form)
        self.kuerzel: dict[str, QLineEdit] = {}
        for belegart, wert in (
            ("Rechnung", aktuell.rechnung),
            ("Lieferschein", aktuell.lieferschein),
            ("Gutschrift", aktuell.gutschrift),
        ):
            feld = QLineEdit(wert)
            feld.setMaxLength(4)
            feld.setMaximumWidth(90)
            feld.textChanged.connect(self._aktualisieren)
            self.kuerzel[belegart] = feld
            form.addRow(f"Kürzel {belegart}", feld)
        self.trenner = QComboBox()
        for wert, text in TRENNER_OPTIONEN:
            self.trenner.addItem(text, wert)
        self.trenner.setCurrentIndex(max(0, self.trenner.findData(aktuell.trenner)))
        self.trenner.currentIndexChanged.connect(self._aktualisieren)
        form.addRow("Trenner", self.trenner)
        self.stellen = QSpinBox()
        self.stellen.setRange(STELLEN_MIN, STELLEN_MAX)
        self.stellen.setValue(aktuell.stellen)
        self.stellen.setSuffix(" Stellen")
        self.stellen.valueChanged.connect(self._aktualisieren)
        form.addRow("Zähler", self.stellen)
        layout.addLayout(form)

        self.vorschau = QLabel("")
        self.vorschau.setObjectName("fieldValue")
        self.vorschau.setWordWrap(True)
        layout.addWidget(self.vorschau)
        self.bestaetigung = QCheckBox("Die Änderung ist mit der Buchhaltung abgestimmt.")
        self.bestaetigung.toggled.connect(self._aktualisieren)
        layout.addWidget(self.bestaetigung)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText(f"Ab {gueltig_ab} übernehmen")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self._aktualisieren()

    def format(self) -> Nummernformat:
        return Nummernformat(
            rechnung=self.kuerzel["Rechnung"].text(),
            lieferschein=self.kuerzel["Lieferschein"].text(),
            gutschrift=self.kuerzel["Gutschrift"].text(),
            trenner=self.trenner.currentData(),
            stellen=self.stellen.value(),
        ).bereinigt()

    def _aktualisieren(self, *_args) -> None:
        fmt = self.format()
        fehler = fmt.fehler()
        if fehler:
            self.vorschau.setText(" ".join(fehler))
        else:
            beispiele = "   ".join(fmt.nummer(art, self.gueltig_ab, 1) for art in ("Rechnung", "Lieferschein", "Gutschrift"))
            self.vorschau.setText(f"Erste Nummern {self.gueltig_ab}:   {beispiele}")
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(
            not fehler and self.bestaetigung.isChecked()
        )

