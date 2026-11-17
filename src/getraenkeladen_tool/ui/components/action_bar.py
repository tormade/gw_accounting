"""Aktionsleiste wie Dolibarrs dolGetButtonAction.

Knoepfe in fester Reihenfolge, rechtsbuendig. Reicht die Breite nicht (kleiner
Bildschirm, Windows-Skalierung), bricht die Leiste in eine zweite Zeile um,
statt die Knopftexte abzuschneiden. Eine gesperrte
Aktion verschwindet nicht, sondern bleibt grau sichtbar und nennt im Tooltip
den Grund. Destruktive Aktionen sind rot und stehen am Ende. Trennstriche
(``add_separator``) gliedern lange Leisten in Gruppen, z. B. Zahlung | Ausgabe |
Loeschen - acht gleich grosse Knoepfe in einer Reihe las niemand (Pruefung 2026-11-14).
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from .flow_layout import FlowLayout

from .icons import icon

ROLES = ("primary", "secondary", "danger")


class ActionButton(QPushButton):
    def __init__(self, key: str, label: str, role: str = "secondary", icon_name: str | None = None) -> None:
        super().__init__(label)
        if role not in ROLES:
            raise ValueError(f"Unbekannte Rolle: {role}")
        self.key = key
        self.setObjectName(f"action_{key}")
        self.setProperty("role", role)
        self.setProperty("actionButton", True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.icon_name = icon_name
        self._apply_icon(role)
        self.reason = ""

    def _apply_icon(self, role: str) -> None:
        if self.icon_name:
            color = "#ffffff" if role == "primary" else ("#a1201e" if role == "danger" else "#3a3a3c")
            self.setIcon(icon(self.icon_name, color, 16))

    def set_role(self, role: str) -> None:
        """Hauptaktion wechseln, z. B. je nach Status den naechsten Schritt rot hervorheben."""
        if role not in ROLES or self.property("role") == role:
            return
        self.setProperty("role", role)
        self._apply_icon(role)
        self.style().unpolish(self)
        self.style().polish(self)

    def set_allowed(self, allowed: bool, reason: str = "") -> None:
        """Erlaubt: klickbar. Gesperrt: grau, sichtbar, Grund im Tooltip."""
        self.setEnabled(allowed)
        self.reason = "" if allowed else reason
        self.setToolTip(self.reason)
        self.setProperty("refused", not allowed)
        self.style().unpolish(self)
        self.style().polish(self)


class ActionBar(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("actionBar")
        self._layout = FlowLayout(self, spacing=8, align_right=True)
        self.buttons: dict[str, ActionButton] = {}
        self._danger: list[ActionButton] = []

    def add_action(self, key: str, label: str, callback=None, role: str = "secondary", icon_name: str | None = None) -> ActionButton:
        button = ActionButton(key, label, role, icon_name)
        if callback is not None:
            button.clicked.connect(lambda _checked=False: callback())
        self.buttons[key] = button
        if role == "danger":
            self._danger.append(button)
            self._layout.addWidget(button)
        else:
            # Vor den destruktiven Aktionen einreihen, damit "Loeschen/Stornieren" am Ende bleibt.
            index = self._layout.count() - len(self._danger)
            self._layout.insertWidget(index, button)
        return button

    def add_separator(self) -> QFrame:
        """Duenner Trennstrich nach der zuletzt eingereihten normalen Aktion."""
        line = QFrame()
        line.setObjectName("actionSeparator")
        line.setFixedSize(1, 26)
        self._layout.insertWidget(self._layout.count() - len(self._danger), line)
        return line

    def set_allowed(self, key: str, allowed: bool, reason: str = "") -> None:
        self.buttons[key].set_allowed(allowed, reason)

    def button(self, key: str) -> ActionButton:
        return self.buttons[key]
