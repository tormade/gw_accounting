"""Fortschrittsanzeige auf den Karten: Bestellt -> Geliefert -> Berechnet -> Bezahlt.

Erledigte Schritte tragen einen gruenen Haken, der naechste ist hervorgehoben,
spaetere sind grau. Darunter steht in einem Satz, was als Naechstes zu tun ist.
Die Regel dazu liegt im Kern (kern/regeln/fortschritt.py); hier wird nur gezeichnet.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ...kern.regeln.fortschritt import ERLEDIGT


class ProgressSteps(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("progressSteps")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 10, 18, 10)
        root.setSpacing(6)
        self._row = QHBoxLayout()
        self._row.setSpacing(8)
        root.addLayout(self._row)
        self.next_label = QLabel("")
        self.next_label.setObjectName("progressNext")
        self.next_label.setWordWrap(True)
        root.addWidget(self.next_label)
        self.step_labels: list[QLabel] = []
        self.setVisible(False)

    def set_steps(self, steps, next_text: str = "") -> None:
        """steps: Folge von kern.regeln.fortschritt.Schritt; leer blendet die Anzeige aus."""
        while self._row.count():
            item = self._row.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.step_labels = []
        for index, step in enumerate(steps):
            if index:
                line = QFrame()
                line.setObjectName("progressLine")
                # Die Linie zum Schritt ist gruen, wenn der Schritt erreicht ist.
                line.setProperty("state", step.zustand if step.zustand == ERLEDIGT else "offen")
                line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                line.setMinimumWidth(16)
                self._row.addWidget(line, 1)
            marker = QLabel("✓" if step.zustand == ERLEDIGT else str(index + 1))
            marker.setObjectName("progressMarker")
            marker.setAlignment(Qt.AlignmentFlag.AlignCenter)
            marker.setProperty("state", step.zustand)
            name = QLabel(step.name)
            name.setObjectName("progressName")
            name.setProperty("state", step.zustand)
            for widget in (marker, name):
                widget.setToolTip(step.erklaerung)
                self._row.addWidget(widget)
            self.step_labels.append(name)
        self.next_label.setText(next_text)
        self.next_label.setVisible(bool(next_text))
        self.setVisible(bool(steps))

    def states(self) -> list[tuple[str, str]]:
        """(Name, Zustand) je Schritt - fuer Tests und Barrierefreiheit."""
        return [(label.text(), label.property("state")) for label in self.step_labels]
