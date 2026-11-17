"""Fenster und Dialoge passen auf den Bildschirm, auch mit Taskleiste und Skalierung.

Unter Windows mit 125 % oder 150 % Anzeigeskalierung bleiben von einem
Full-HD-Bildschirm nur etwa 1536 x 824 bzw. 1280 x 680 Punkte nutzbar. Ein
Dialog mit fester Wunschgroesse (z. B. 1120 x 760) ragte dann samt Titelleiste
unter die Taskleiste, und die Knoepfe am unteren Rand waren nicht erreichbar.

Hier gilt deshalb:

* Die Wunschgroesse wird auf die nutzbare Flaeche begrenzt, Rahmen und
  Titelleiste eingerechnet.
* Beim ersten Anzeigen wird das Fenster vollstaendig auf den Bildschirm
  geschoben (Windows kennt den echten Rahmen erst dann).
* Langer Inhalt kommt in einen Rollbereich (``scrollable``). Ohne ihn erzwingt
  das Layout eine Mindestgroesse, und das Fenster laesst sich nicht kleiner
  ziehen bzw. springt wieder auf die alte Groesse.
"""

from PySide6.QtCore import QEvent, QMargins, QObject, QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QScrollArea, QWidget
from shiboken6 import isValid

# Rahmen, solange das System ihn noch nicht meldet (Titelleiste ~31 px unter Windows).
FALLBACK_FRAME = QMargins(8, 31, 8, 8)


def available_geometry(widget: QWidget | None = None) -> QRect:
    """Nutzbare Flaeche des Bildschirms, auf dem das Fenster bzw. sein Elternfenster liegt."""
    screen = None
    if widget is not None and isValid(widget):
        anchor = widget.parentWidget() or widget
        screen = anchor.window().screen() if anchor is not None else None
    if screen is None:
        screen = QGuiApplication.primaryScreen()
    if screen is None:
        return QRect(0, 0, 1280, 680)
    return screen.availableGeometry()


def fitted_geometry(preferred: QSize, center: QPoint, available: QRect, frame: QMargins) -> QRect:
    """Innenflaeche eines Fensters, deren Rahmen vollstaendig in ``available`` liegt.

    Die Groesse ist hoechstens ``preferred``; die Lage bleibt moeglichst um
    ``center`` und wird an den Bildschirmrand geschoben, wenn sie ueberstehen wuerde.
    """
    free_width = max(1, available.width() - frame.left() - frame.right())
    free_height = max(1, available.height() - frame.top() - frame.bottom())
    width = min(preferred.width(), free_width)
    height = min(preferred.height(), free_height)
    left = center.x() - width // 2
    top = center.y() - height // 2
    min_left = available.left() + frame.left()
    min_top = available.top() + frame.top()
    max_left = available.left() + frame.left() + free_width - width
    max_top = available.top() + frame.top() + free_height - height
    left = max(min_left, min(left, max_left))
    top = max(min_top, min(top, max_top))
    return QRect(left, top, width, height)


def scrollable(content: QWidget) -> QScrollArea:
    """Inhalt in einen senkrechten Rollbereich packen (keine Mindesthoehe mehr)."""
    area = QScrollArea()
    area.setObjectName("dialogScrollArea")
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    area.setWidget(content)
    return area


class _ScreenFitter(QObject):
    """Schiebt das Fenster beim ersten Anzeigen ganz auf den Bildschirm."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.fitted = False

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt-API
        if event.type() == QEvent.Type.Show and not self.fitted:
            self.fitted = True
            self.apply()
            # Unter Windows steht der echte Rahmen manchmal erst nach dem Anzeigen fest.
            QTimer.singleShot(0, self.apply)
        return False

    def apply(self) -> None:
        window = self.parent()
        if not isValid(window) or window.isMaximized() or window.isFullScreen():
            return
        handle = window.windowHandle()
        frame = handle.frameMargins() if handle is not None else QMargins()
        if frame.isNull():
            frame = FALLBACK_FRAME
        available = available_geometry(window)
        center = window.geometry().center()
        if not available.contains(center):
            center = available.center()
        # Nur verkleinern und verschieben, nie ueber die aktuelle Groesse hinaus vergroessern.
        target = fitted_geometry(window.size(), center, available, frame)
        if target != window.geometry():
            window.setGeometry(target)


def fit_to_screen(window: QWidget, width: int, height: int) -> None:
    """Wunschgroesse setzen, aber nie groesser als der Bildschirm (Rahmen eingerechnet)."""
    available = available_geometry(window)
    frame = FALLBACK_FRAME
    size = QSize(
        min(width, max(1, available.width() - frame.left() - frame.right())),
        min(height, max(1, available.height() - frame.top() - frame.bottom())),
    )
    window.resize(size)
    fitter = _ScreenFitter(window)
    window.installEventFilter(fitter)
    window._screen_fitter = fitter  # Referenz halten


def keep_on_screen(window: QWidget) -> None:
    """Fuer kleine Dialoge ohne Wunschgroesse: beim Anzeigen ganz auf den Bildschirm schieben."""
    fitter = _ScreenFitter(window)
    window.installEventFilter(fitter)
    window._screen_fitter = fitter  # Referenz halten


def overflowing_scroll_areas(root: QWidget) -> list[tuple[QScrollArea, int, int]]:
    """Rollbereiche, deren Inhalt breiter ist als die sichtbare Flaeche und rechts abgeschnitten wird.

    Betrifft nur Bereiche ohne waagerechte Leiste (die Seiten des Hauptfensters).
    Ergebnis je Fund: (Rollbereich, benoetigte Breite, vorhandene Breite). Wird von
    der Oberflaechen-Pruefung benutzt.
    """
    found = []
    for area in root.findChildren(QScrollArea):
        content = area.widget()
        if content is None or not area.isVisibleTo(root):
            continue
        if area.horizontalScrollBarPolicy() != Qt.ScrollBarPolicy.ScrollBarAlwaysOff:
            continue
        available = area.viewport().width()
        needed = max(content.width(), content.minimumSizeHint().width())
        if needed > available + 2:
            found.append((area, needed, available))
    return found
