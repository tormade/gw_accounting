"""Icons aus assets/icons, in der gewuenschten Farbe eingefaerbt."""

from functools import lru_cache
from pathlib import Path
import sys

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

DEFAULT_COLOR = "#3a3a3c"


def icons_dir() -> Path:
    # Im gepackten Programm (PyInstaller) liegen die Assets unter sys._MEIPASS.
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        return Path(bundle_root) / "assets" / "icons"
    return Path(__file__).resolve().parents[4] / "assets" / "icons"


def icon_path(name: str) -> Path:
    return icons_dir() / f"{name}.svg"


@lru_cache(maxsize=256)
def pixmap(name: str, size: int = 18, color: str = DEFAULT_COLOR) -> QPixmap:
    svg = icon_path(name).read_text(encoding="utf-8").replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    # In doppelter Aufloesung zeichnen (scharf auf HiDPI) - mit ausdruecklichem
    # Zielrechteck in logischen Pixeln, sonst wird nur eine Ecke sichtbar.
    image = QPixmap(QSize(size, size) * 2)
    image.setDevicePixelRatio(2)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


def icon(name: str, color: str = DEFAULT_COLOR, size: int = 18) -> QIcon:
    return QIcon(pixmap(name, size, color))


def app_icon() -> QIcon:
    return QIcon(str(icons_dir() / "app.svg"))
