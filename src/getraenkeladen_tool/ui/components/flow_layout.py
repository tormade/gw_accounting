"""Layout, das Knoepfe bei Platzmangel in die naechste Zeile umbricht.

Eine einfache Reihe (QHBoxLayout) quetscht Knoepfe unter ihre Textbreite, sobald
das Fenster schmal ist - unter Windows mit 150 % Skalierung stand dann
"Zahlung erfasse", "Drucke" oder "PD" auf den Knoepfen. Hier behaelt jeder
Knopf seine volle Breite; was nicht mehr passt, rutscht in eine neue Zeile.
"""

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QWidget, QWidgetItem


class FlowLayout(QLayout):
    def __init__(self, parent: QWidget | None = None, spacing: int = 8, align_right: bool = False) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._spacing = spacing
        self._align_right = align_right
        self.setContentsMargins(0, 0, 0, 0)

    # --- QLayout-Schnittstelle ---------------------------------------------------------
    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802 - Qt-API
        self._items.append(item)

    def insertWidget(self, index: int, widget: QWidget) -> None:  # noqa: N802 - Qt-API
        self.addChildWidget(widget)
        self._items.insert(max(0, min(index, len(self._items))), QWidgetItem(widget))
        self.invalidate()

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 - Qt-API
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 - Qt-API
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def spacing(self) -> int:
        return self._spacing

    def setSpacing(self, spacing: int) -> None:  # noqa: N802 - Qt-API
        self._spacing = spacing
        self.invalidate()

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802 - Qt-API
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt-API
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt-API
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 - Qt-API
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-API
        visible = self._visible_items()
        margins = self.contentsMargins()
        width = sum(item.sizeHint().width() for item in visible) + self._spacing * max(0, len(visible) - 1)
        height = max((item.sizeHint().height() for item in visible), default=0)
        return QSize(width + margins.left() + margins.right(), height + margins.top() + margins.bottom())

    def minimumSize(self) -> QSize:  # noqa: N802 - Qt-API
        # Mindestens der breiteste einzelne Knopf - nie schmaler als sein Text.
        size = QSize()
        for item in self._visible_items():
            size = size.expandedTo(item.sizeHint())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    # --- Anordnung ---------------------------------------------------------------------
    def _visible_items(self) -> list[QLayoutItem]:
        return [item for item in self._items if not item.isEmpty()]

    def _arrange(self, rect: QRect, apply: bool) -> int:
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        rows: list[tuple[list[QLayoutItem], int]] = []
        row: list[QLayoutItem] = []
        row_width = 0
        for item in self._visible_items():
            width = item.sizeHint().width()
            needed = width if not row else row_width + self._spacing + width
            if row and needed > area.width():
                rows.append((row, row_width))
                row, row_width = [item], width
            else:
                row.append(item)
                row_width = needed
        if row:
            rows.append((row, row_width))

        y = area.y()
        for items, width in rows:
            x = area.x() + (max(0, area.width() - width) if self._align_right else 0)
            height = max(item.sizeHint().height() for item in items)
            for item in items:
                hint = item.sizeHint()
                item_width = min(hint.width(), max(area.width(), 1))
                if apply:
                    item.setGeometry(QRect(QPoint(x, y), QSize(item_width, height)))
                x += item_width + self._spacing
            y += height + self._spacing
        content = (y - self._spacing - area.y()) if rows else 0
        return content + margins.top() + margins.bottom()
