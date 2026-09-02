from shiboken6 import isValid

from PySide6.QtCore import QEvent, QSize, Qt
from collections.abc import Iterable

from PySide6.QtWidgets import (
    QApplication,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


DEFAULT_ACTION_BUTTON_WIDTH = 190
BUTTON_ROLES = frozenset({"primary", "secondary", "danger", "quiet"})


def _fix_label_height(label: QLabel) -> None:
    """Verhindert, dass Ueberschriften-Labels vertikalen Leerraum aufsaugen.

    QLabels haben standardmaessig eine dehnbare Hoehe. Wird eine Karte hoeher als
    ihr sizeHint, verteilt Qt den Leerraum sonst sichtbar zwischen Kicker, Titel
    und Untertitel.
    """
    policy = label.sizePolicy()
    policy.setVerticalPolicy(policy.Policy.Fixed)
    label.setSizePolicy(policy)


class PageHeader(QWidget):
    def __init__(
        self,
        title: str,
        subtitle: str = "",
        action: QWidget | None = None,
        kicker: str = "",
    ) -> None:
        super().__init__()
        self.setObjectName("pageHeader")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        title_column = QVBoxLayout()
        title_column.setSpacing(4)
        if kicker:
            kicker_label = QLabel(kicker)
            kicker_label.setObjectName("pageKicker")
            title_column.addWidget(kicker_label)
        headline = QLabel(title)
        headline.setObjectName("headline")
        title_column.addWidget(headline)
        if subtitle:
            muted = QLabel(subtitle)
            muted.setObjectName("muted")
            muted.setWordWrap(True)
            title_column.addWidget(muted)
        layout.addLayout(title_column)
        layout.addStretch()
        if action is not None:
            layout.addWidget(action)


class ContentSurface(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("contentSurface")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(28, 26, 28, 28)
        self.layout.setSpacing(20)


class InspectorPanel(QWidget):
    def __init__(self, title: str = "Kontext", subtitle: str = "") -> None:
        super().__init__()
        self.setObjectName("inspectorPanel")
        self.setMinimumWidth(260)
        self.setMaximumWidth(340)

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(20, 20, 20, 20)
        self.layout.setSpacing(14)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("inspectorTitle")
        self.title_label.setWordWrap(True)
        self.layout.addWidget(self.title_label)

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("inspectorSubtitle")
        self.subtitle_label.setWordWrap(True)
        self.layout.addWidget(self.subtitle_label)

        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        self.layout.addLayout(self.body)
        self.layout.addStretch()

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt-API
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt-API
        return max(super().heightForWidth(width), self.layout.heightForWidth(width))

    def sizeHint(self):  # noqa: N802 - Qt-API
        return self._hint_with_wrapped_text(super().sizeHint())

    def minimumSizeHint(self):  # noqa: N802 - Qt-API
        return self._hint_with_wrapped_text(super().minimumSizeHint())

    def _hint_with_wrapped_text(self, hint):
        """Rechnet die Hoehe umbrechender Texte bei der echten Breite ein.

        Der Inspector ist schmal, deshalb brauchen Hinweise wie "Ablage:
        Kundenordner fehlt" mehrere Zeilen. Die Standard-Groessenempfehlung wird
        aber an der breiteren Wunschbreite berechnet und faellt dadurch zu klein
        aus. Die Folge war zu wenig Platz: Qt hat die Texte gestaucht und die
        Schaltflaechen darunter haben sie ueberlappt.
        """
        width = self.width() or hint.width()
        return QSize(hint.width(), max(hint.height(), self.layout.heightForWidth(width)))

    def set_heading(self, title: str, subtitle: str = "") -> None:
        self.title_label.setText(title)
        self.subtitle_label.setText(subtitle)

    def add_section_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("inspectorSection")
        self.body.addWidget(label)
        return label

    def add_value_label(self, label: str, value: str = "-") -> QLabel:
        value_label = QLabel(f"{label}: {value}")
        value_label.setObjectName("inspectorValue")
        value_label.setWordWrap(True)
        self.body.addWidget(value_label)
        return value_label


class ActionCard(QWidget):
    def __init__(self, title: str, subtitle: str, button_text: str = "", kicker: str = "", tone: str = "default") -> None:
        super().__init__()
        self.setObjectName("actionCard")
        self.setProperty("tone", tone)
        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        if kicker:
            kicker_label = QLabel(kicker)
            kicker_label.setObjectName("cardKicker")
            layout.addWidget(kicker_label)

        title_label = QLabel(title)
        title_label.setObjectName("actionCardTitle")
        title_label.setWordWrap(True)
        layout.addWidget(title_label)

        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("actionCardSubtitle")
        subtitle_label.setWordWrap(True)
        layout.addWidget(subtitle_label)
        layout.addStretch()

        self.button = QPushButton(button_text or title)
        self.button.setObjectName("actionCardButton")
        set_button_role(self.button, "secondary")
        layout.addWidget(self.button)


class AdaptiveStack(QStackedWidget):
    """Stapel, der nur die aktuell sichtbare Seite für die Größenberechnung nutzt.

    Der Standard-``QStackedWidget`` meldet als sizeHint/minimumSizeHint das Maximum
    aller (auch unsichtbarer) Seiten. In einem Scrollbereich erzwingt das für jede
    Seite die Breite und Höhe der größten Seite: kleine Seiten scrollen ins Leere
    und breite Seiten schneiden schmale ab. Dieser Stapel misst nur die aktive Seite.
    """

    def __init__(self) -> None:
        super().__init__()
        self.currentChanged.connect(self._relayout_for_current_page)

    def _relayout_for_current_page(self, _index: int) -> None:
        self.updateGeometry()
        current = self.currentWidget()
        if current is not None:
            current.updateGeometry()
        # Ein umgebender QScrollArea passt die Widget-Groesse nur bei einem
        # LayoutRequest an. Ohne eigenes Layout im Stapel muss das Event explizit
        # gesendet werden, sonst behaelt die Seite die Groesse der Vorgaengerseite.
        QApplication.postEvent(self, QEvent(QEvent.Type.LayoutRequest))

    def sizeHint(self):  # noqa: N802 - Qt-API
        current = self.currentWidget()
        if current is not None:
            return current.sizeHint()
        return super().sizeHint()

    def minimumSizeHint(self):  # noqa: N802 - Qt-API
        current = self.currentWidget()
        if current is not None:
            return current.minimumSizeHint()
        return super().minimumSizeHint()

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt-API
        current = self.currentWidget()
        if current is not None:
            return current.hasHeightForWidth()
        return super().hasHeightForWidth()

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt-API
        # QStackedLayout liefert hier das Maximum ueber alle Seiten; fuer den
        # Scrollbereich zaehlt aber nur die sichtbare Seite.
        current = self.currentWidget()
        if current is not None:
            return current.heightForWidth(width)
        return super().heightForWidth(width)


class ResponsiveSplitter(QSplitter):
    def __init__(self, orientation: Qt.Orientation = Qt.Orientation.Horizontal) -> None:
        super().__init__(orientation)
        self.setObjectName("workspaceSplitter")
        self.setChildrenCollapsible(False)


SIDEBAR_WIDTH = 248


class SidebarNavigation(QListWidget):
    def __init__(self, labels: Iterable[str]) -> None:
        super().__init__()
        self.setObjectName("sidebarNavigation")
        self.setAccessibleName("Hauptnavigation")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSpacing(4)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for label in labels:
            item = QListWidgetItem(label)
            item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter)
            item.setToolTip(f"{label} öffnen")
            item.setData(Qt.ItemDataRole.AccessibleTextRole, label)
            item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, f"{label} öffnen")
            self.addItem(item)
        self.setCurrentRow(0)
        self._fit_to_content()

    def _fit_to_content(self) -> None:
        """Gibt der Liste genau die Hoehe ihres Inhalts.

        Ein Menue, das scrollt, verdeckt Eintraege und wirkt wie ein Fehler.
        Die Zeilenhoehe steht erst fest, wenn das Stylesheet angewendet wurde,
        deshalb wird die Hoehe auch bei Anzeige und Stilwechsel neu berechnet.
        """
        hoehe = 2 * self.frameWidth()
        for row in range(self.count()):
            hoehe += self.sizeHintForRow(row) + 2 * self.spacing()
        self.setFixedHeight(hoehe)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt-API
        super().showEvent(event)
        self._fit_to_content()

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt-API
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self._fit_to_content()


class AppSidebar(QWidget):
    """Dunkle Seitenleiste mit Marke oben, Navigation und Benutzerblock unten."""

    def __init__(self, labels: Iterable[str], product_name: str = "Winklmeier") -> None:
        super().__init__()
        self.setObjectName("appSidebar")
        # Ein einfaches QWidget zeichnet seinen Stylesheet-Hintergrund nur mit
        # diesem Attribut. Ohne es bleibt die Seitenleiste hell.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(SIDEBAR_WIDTH)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 20, 14, 18)
        layout.setSpacing(16)

        brand = QWidget()
        brand.setObjectName("sidebarBrand")
        brand_layout = QHBoxLayout(brand)
        brand_layout.setContentsMargins(8, 0, 8, 0)
        brand_layout.setSpacing(8)
        self.brand_label = QLabel(product_name)
        self.brand_label.setObjectName("sidebarBrandName")
        brand_layout.addWidget(self.brand_label, 1)
        self.brand_badge = QLabel("BÜRO")
        self.brand_badge.setObjectName("sidebarBrandBadge")
        brand_layout.addWidget(self.brand_badge, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(brand)

        self.navigation = SidebarNavigation(labels)
        layout.addWidget(self.navigation)
        layout.addStretch()


STATUS_TONES = frozenset({"offen", "warnung", "kritisch", "erledigt", "neutral"})


class StatusPill(QLabel):
    """Kurzer Statustext als farbige Pille, z. B. offen, faellig, bezahlt."""

    def __init__(self, text: str = "", tone: str = "neutral") -> None:
        super().__init__(text)
        self.setObjectName("statusPill")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        if tone not in STATUS_TONES:
            raise ValueError(f"Unbekannter Status-Ton: {tone}")
        self.setProperty("tone", tone)
        self.style().unpolish(self)
        self.style().polish(self)

    def set_status(self, text: str, tone: str) -> None:
        self.setText(text)
        self.set_tone(tone)


class MetricTile(QWidget):
    """Kennzahl-Kachel fuer die Uebersicht: Beschriftung oben, Zahl gross darunter."""

    def __init__(self, label: str, value: str = "-", highlighted: bool = False) -> None:
        super().__init__()
        self.setObjectName("metricTile")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("highlighted", highlighted)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        self.label = QLabel(label)
        self.label.setObjectName("metricLabel")
        self.label.setWordWrap(True)
        _fix_label_height(self.label)
        layout.addWidget(self.label)

        self.value_label = QLabel(value)
        self.value_label.setObjectName("metricValue")
        _fix_label_height(self.value_label)
        layout.addWidget(self.value_label)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)


class PageToolbar(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("pageToolbar")
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(10)
        self.layout.addStretch()

    def add_action(self, button: QPushButton) -> None:
        self.layout.insertWidget(max(0, self.layout.count() - 1), button)


class WorkspaceCard(QWidget):
    def __init__(self, title: str, subtitle: str = "", tone: str = "default", kicker: str = "") -> None:
        super().__init__()
        self.setObjectName("workspaceCard")
        self.setProperty("tone", tone)
        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(12)

        if kicker:
            kicker_label = QLabel(kicker)
            kicker_label.setObjectName("cardKicker")
            _fix_label_height(kicker_label)
            self.layout.addWidget(kicker_label)

        title_label = QLabel(title)
        title_label.setObjectName("sectionTitle")
        _fix_label_height(title_label)
        self.layout.addWidget(title_label)

        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setObjectName("sectionSubtitle")
            subtitle_label.setWordWrap(True)
            _fix_label_height(subtitle_label)
            self.layout.addWidget(subtitle_label)


def bind_table_height(table, min_rows: int = 3, max_rows: int = 12) -> None:
    """Laesst eine Tabelle mit ihrem Inhalt wachsen statt Leerflaeche zu strecken.

    Gestreckte Tabellen sind der auffaelligste Mangel der bisherigen Flaechen: Zwei
    Zeilen standen in einem 700 px hohen Kasten. Die Tabelle bekommt jetzt die
    Hoehe ihrer Zeilen, mit einer Untergrenze fuer leere Listen und einer
    Obergrenze, ab der sie selbst scrollt.
    """

    def anpassen(*_args) -> None:
        # Das Modell ueberlebt die Tabelle kurz. Ohne diese Pruefung meldet Qt
        # beim Schliessen "Internal C++ object already deleted".
        if not isValid(table):
            return
        kopf = table.horizontalHeader().height()
        zeilenhoehe = table.verticalHeader().defaultSectionSize() or 34
        sichtbar = max(min_rows, min(table.rowCount(), max_rows))
        table.setFixedHeight(kopf + sichtbar * zeilenhoehe + 2 * table.frameWidth() + 4)

    modell = table.model()
    modell.rowsInserted.connect(anpassen)
    modell.rowsRemoved.connect(anpassen)
    modell.modelReset.connect(anpassen)
    table.__dict__["_hoehe_anpassen"] = anpassen
    anpassen()


def configure_form_layout(form: QFormLayout) -> None:
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
    form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)


def set_equal_button_widths(buttons: Iterable[QPushButton], width: int = DEFAULT_ACTION_BUTTON_WIDTH) -> None:
    # ``width`` ist eine Mindestbreite, keine feste Vorgabe: Ein laengerer Buttontext
    # darf die Reihe nie kleiner schneiden, als er tatsaechlich braucht. Sonst wird
    # der Text lautlos abgeschnitten, ohne Auslassungspunkte (bekannter Qt-Fallstrick).
    button_list = list(buttons)
    required = max((button.sizeHint().width() for button in button_list), default=0)
    target_width = max(width, required)
    for button in button_list:
        button.setFixedWidth(target_width)


def set_button_role(button: QPushButton, role: str) -> QPushButton:
    if role not in BUTTON_ROLES:
        raise ValueError(f"Unbekannte Button-Rolle: {role}")
    button.setProperty("role", role)
    button.style().unpolish(button)
    button.style().polish(button)
    return button
