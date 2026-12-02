"""Kopfbanner einer Karte wie Dolibarrs dol_banner_tab.

Links: "Zurueck zur Liste" und Vor/Zurueck-Pfeile. Darunter Symbol, Nummer
(gross) und Untertitel (z. B. Kunde, Datum). Rechts die Status-Plakette.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..layouts import StatusPill
from .icons import icon, pixmap


class ObjectBanner(QWidget):
    back_requested = Signal()
    previous_requested = Signal()
    next_requested = Signal()
    link_activated = Signal(str)
    title_changed = Signal(str)

    def __init__(self, icon_name: str, back_label: str) -> None:
        super().__init__()
        self.setObjectName("objectBanner")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 12, 18, 14)
        root.setSpacing(8)

        nav = QHBoxLayout()
        nav.setSpacing(4)
        self.back_button = QPushButton(back_label)
        self.back_button.setObjectName("bannerBack")
        self.back_button.setIcon(icon("zurueck", "#6e6e73", 14))
        self.back_button.setFlat(True)
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.previous_button = QPushButton()
        self.previous_button.setObjectName("bannerNav")
        self.previous_button.setIcon(icon("zurueck", "#3a3a3c", 14))
        self.previous_button.setToolTip("Vorheriger Eintrag der Liste")
        self.next_button = QPushButton()
        self.next_button.setObjectName("bannerNav")
        self.next_button.setIcon(icon("weiter", "#3a3a3c", 14))
        self.next_button.setToolTip("Nächster Eintrag der Liste")
        for button in (self.back_button, self.previous_button, self.next_button):
            button.setProperty("role", "quiet")
        self.position_label = QLabel("")
        self.position_label.setObjectName("bannerPosition")
        nav.addWidget(self.back_button)
        nav.addStretch()
        nav.addWidget(self.position_label)
        nav.addWidget(self.previous_button)
        nav.addWidget(self.next_button)
        root.addLayout(nav)

        head = QHBoxLayout()
        head.setSpacing(12)
        self.icon_label = QLabel()
        self.icon_label.setPixmap(pixmap(icon_name, 28, "#d1050c"))
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignTop)
        title_column = QVBoxLayout()
        title_column.setSpacing(2)
        self.title_label = QLabel("")
        self.title_label.setObjectName("bannerTitle")
        self.title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.subtitle_label = QLabel("")
        self.subtitle_label.setObjectName("bannerSubtitle")
        self.subtitle_label.setTextFormat(Qt.TextFormat.RichText)
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.linkActivated.connect(self.link_activated.emit)
        title_column.addWidget(self.title_label)
        title_column.addWidget(self.subtitle_label)
        self.status_pill = StatusPill()
        head.addWidget(self.icon_label)
        head.addLayout(title_column, 1)
        head.addWidget(self.status_pill, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(head)

        self.back_button.clicked.connect(lambda _checked=False: self.back_requested.emit())
        self.previous_button.clicked.connect(lambda _checked=False: self.previous_requested.emit())
        self.next_button.clicked.connect(lambda _checked=False: self.next_requested.emit())
        self.set_navigation(None, 0)

    def set_object(self, title: str, subtitle_html: str, status_text: str, status_tone: str) -> None:
        self.title_label.setText(title)
        self.title_changed.emit(title)
        self.subtitle_label.setText(subtitle_html)
        self.status_pill.setVisible(bool(status_text))
        if status_text:
            self.status_pill.set_status(status_text, status_tone)

    def set_heading(self, title: str, subtitle: str = "") -> None:
        """Nur Titel/Untertitel setzen (z. B. waehrend ein Datensatz laedt)."""
        self.title_label.setText(title)
        self.title_changed.emit(title)
        self.subtitle_label.setText(subtitle)

    def show_navigation(self, visible: bool) -> None:
        for widget in (self.back_button, self.previous_button, self.next_button, self.position_label):
            widget.setVisible(visible)

    def set_navigation(self, index: int | None, total: int) -> None:
        """index: Position in der zuletzt gezeigten Liste (0-basiert) oder None."""
        has_position = index is not None and total > 0
        self.position_label.setText(f"{index + 1} von {total}" if has_position else "")
        self.previous_button.setEnabled(has_position and index > 0)
        self.next_button.setEnabled(has_position and index < total - 1)
