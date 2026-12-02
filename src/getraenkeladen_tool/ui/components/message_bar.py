"""Meldungsleiste wie Dolibarrs setEventMessages.

Erfolg erscheint gruen oben und verschwindet nach 3 Sekunden (Klick schliesst
sofort). Warnungen und Fehler bleiben stehen, bis man sie schliesst. Kein
Popup, das man wegklicken muss.
"""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ...services.fehlertexte import mit_verstaendlichem_text
from .icons import pixmap

KINDS = {
    "ok": ("ok", "#1e7a3c"),
    "warning": ("warnung", "#8a5a00"),
    "error": ("fehler", "#a1201e"),
    "info": ("info", "#1f4f8f"),
}
# 6 s: Erfolgsmeldungen waren nach 3 s weg, bevor man sie gelesen hatte
# (Bedienbarkeits-Test 2026-10-17).
AUTO_HIDE_MS = 6000


class MessageBar(QWidget):
    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("messageBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 8, 8)
        layout.setSpacing(10)
        self.icon_label = QLabel()
        self.text_label = QLabel()
        self.text_label.setObjectName("messageText")
        self.text_label.setWordWrap(True)
        self.close_button = QPushButton("×")
        self.close_button.setObjectName("messageClose")
        self.close_button.setFlat(True)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setToolTip("Meldung schließen")
        self.close_button.setProperty("role", "quiet")
        layout.addWidget(self.icon_label)
        layout.addWidget(self.text_label, 1)
        layout.addWidget(self.close_button)
        self.kind = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)
        self.close_button.clicked.connect(self.dismiss)
        self.setVisible(False)

    def show_message(self, text: str, kind: str = "ok", persistent: bool = False) -> None:
        """``persistent``: auch ein Hinweis bleibt stehen, bis man ihn schliesst."""
        icon_name, _color = KINDS.get(kind, KINDS["info"])
        self.kind = kind
        self.setProperty("kind", kind)
        self.style().unpolish(self)
        self.style().polish(self)
        self.icon_label.setPixmap(pixmap(icon_name, 18, KINDS.get(kind, KINDS["info"])[1]))
        self.text_label.setText(text)
        self._place()
        self.setVisible(True)
        self.raise_()
        if kind in ("ok", "info") and not persistent:
            self._timer.start(AUTO_HIDE_MS)
        else:
            self._timer.stop()

    def _place(self) -> None:
        """Oben mittig ueber dem Fenster schweben, ohne das Layout zu verschieben."""
        parent = self.parentWidget()
        if parent is None:
            return
        width = min(640, max(320, parent.width() - 80))
        self.setFixedWidth(width)
        self.adjustSize()
        self.move((parent.width() - width) // 2, 14)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        if self.kind in ("ok", "info"):
            self.dismiss()
        super().mousePressEvent(event)

    def dismiss(self) -> None:
        self._timer.stop()
        self.setVisible(False)
        self.closed.emit()


def notify(source: QWidget | None, text: str, kind: str = "ok") -> bool:
    """Zeigt eine Meldung in der Meldungsleiste des Hauptfensters von ``source``.

    Gibt False zurueck, wenn kein Hauptfenster mit Meldungsleiste erreichbar ist
    (z. B. ein Panel allein im Test) - dann bleibt nur die Statuszeile.
    """
    window = source.window() if source is not None else None
    # Dialoge (z. B. "Rechnung erstellen") haben das Hauptfenster als Eltern.
    while window is not None and not isinstance(getattr(window, "message_bar", None), MessageBar):
        parent = window.parentWidget()
        window = parent.window() if parent is not None else None
    if window is None:
        return False
    window.message_bar.show_message(text, kind)
    return True


def report(panel: QWidget, text: str, kind: str = "ok") -> None:
    """Statuszeile des Panels setzen und die Meldung oben anzeigen."""
    if kind == "error":
        # "database is locked [SQL: ...]" -> verstaendlicher Satz (Mehrplatzbetrieb auf der NAS).
        text = mit_verstaendlichem_text(text)
    status_label = getattr(panel, "status_label", None)
    if status_label is not None:
        # Lange Meldungen (z. B. mit Dateipfad) duerfen die Seite nicht verbreitern
        # (Bedienbarkeits-Test 2026-10-17, A2).
        status_label.setWordWrap(True)
        status_label.setText(text)
    notify(panel, text, kind)
