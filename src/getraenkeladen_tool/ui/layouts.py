import html
from shiboken6 import isValid

from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from collections.abc import Iterable

from PySide6.QtWidgets import (
    QMessageBox,
    QLineEdit,
    QApplication,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)


from .components.icons import icon

DEFAULT_ACTION_BUTTON_WIDTH = 190
# Untergrenze, damit sehr kurze Texte ("Neu") nicht winzig wirken.
COMPACT_BUTTON_MIN_WIDTH = 96
BUTTON_ROLES = frozenset({"primary", "secondary", "danger", "quiet", "critical"})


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
        self.headline_label = headline
        self.subtitle_label: QLabel | None = None
        if subtitle:
            muted = QLabel(subtitle)
            muted.setObjectName("muted")
            muted.setWordWrap(True)
            title_column.addWidget(muted)
            self.subtitle_label = muted
        # Die Titelspalte nimmt die freie Breite: Ein Untertitel brach sonst in eine
        # schmale Spalte mit fuenf Zeilen um (Windows-Pruefung 2026-11-04).
        layout.addLayout(title_column, 1)
        if action is not None:
            layout.addWidget(action, 0, Qt.AlignmentFlag.AlignTop)


    def set_title(self, title: str, subtitle: str | None = None) -> None:
        """Seitentitel wechseln, z. B. wenn dieselbe Seite zwei Aufgaben zeigt."""
        self.headline_label.setText(title)
        if subtitle is not None and self.subtitle_label is not None:
            self.subtitle_label.setText(subtitle)


class ContentSurface(QWidget):
    # Auf sehr breiten Fenstern liess ein ungebremst mitwachsender Inhalt eine
    # grosse Leerflaeche rechts stehen (Bedienbarkeits-Audit 2026-09-02, Punkt
    # C.7). Ein erster Versuch mit einem inneren, breitenbegrenzten Widget in
    # einem QHBoxLayout+addStretch ging schief: Ohne eigenen Stretch-Faktor
    # bekam das innere Widget trotz Expanding-Policy praktisch keinen Platz -
    # fast der gesamte verfuegbare Raum landete im Stretch, der Inhalt wurde
    # auf seine Minimalbreite zusammengedrueckt statt auf die gewuenschte
    # Maximalbreite begrenzt (an drei Fenstergroessen nachgemessen: 2000px
    # Fenster -> nur 113px Inhalt). Dieser Ansatz haengt stattdessen direkt an
    # der tatsaechlich gemessenen Breite in resizeEvent - deterministisch statt
    # von Qts Stretch-Verteilung zwischen konkurrierenden Layout-Items
    # abhaengig, an denselben drei Groessen verifiziert.
    MAX_CONTENT_WIDTH = 1400
    BASE_MARGIN = 28

    def __init__(self, base_margin: int = BASE_MARGIN, top_margin: int = 26, bottom_margin: int = 28) -> None:
        super().__init__()
        self.setObjectName("contentSurface")
        self.base_margin = base_margin
        self.top_margin = top_margin
        self.bottom_margin = bottom_margin
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(base_margin, top_margin, base_margin, bottom_margin)
        self.layout.setSpacing(20)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Die Raender duerfen nur Platz nehmen, den der Inhalt nicht braucht. Sonst
        # schaukelt sich die Breite auf: eine lange, nicht umbrechbare Zeile macht
        # die Seite breiter, breitere Seite -> breitere Raender -> noch breiter ...
        # (Bedienbarkeits-Test 2026-10-17, A2: Seite 1,5 Mio. Pixel breit und leer).
        margins = self.layout.contentsMargins()
        content_minimum = max(0, self.layout.minimumSize().width() - margins.left() - margins.right())
        free = self.width() - content_minimum - 2 * self.base_margin
        extra = max(0, min(self.width() - self.MAX_CONTENT_WIDTH, free))
        side_margin = self.base_margin + extra // 2
        # Setzen der Raender stoesst auch die Neuberechnung umbrechender Labels an.
        self.layout.setContentsMargins(side_margin, self.top_margin, side_margin, self.bottom_margin)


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
# Symbol je Bereich (assets/icons); unbekannte Bereiche bleiben ohne Symbol.
SIDEBAR_ICONS = {
    "Übersicht": "uebersicht",
    "Kunden": "kunde",
    "Bestellungen": "bestellung",
    "Lieferscheine": "lieferschein",
    "Rechnungen": "rechnung",
    "Verwaltung": "verwaltung",
}
BADGE_ROLE = Qt.ItemDataRole.UserRole + 20
BADGE_TONE_ROLE = Qt.ItemDataRole.UserRole + 21
BADGE_COLORS = {"neutral": ("#e6e6ea", "#3a3a3c"), "kritisch": ("#fde3e1", "#98211f")}


class _SidebarItemDelegate(QStyledItemDelegate):
    """Zeichnet rechts im Menuepunkt einen Zaehler ("6"), wenn einer gesetzt ist."""

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802 - Qt-API
        super().paint(painter, option, index)
        text = index.data(BADGE_ROLE)
        if not text:
            return
        background, foreground = BADGE_COLORS.get(index.data(BADGE_TONE_ROLE) or "neutral", BADGE_COLORS["neutral"])
        font = QFont(option.font)
        font.setBold(True)
        font.setPointSizeF(max(8.0, font.pointSizeF() - 1.5)) if font.pointSizeF() > 0 else None
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        height = metrics.height() + 4
        width = max(height, metrics.horizontalAdvance(str(text)) + 14)
        rect = QRect(option.rect.right() - width - 12, option.rect.center().y() - height // 2, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(background))
        painter.drawRoundedRect(rect, height / 2, height / 2)
        painter.setPen(QColor(foreground))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(text))
        painter.restore()


class SidebarNavigation(QListWidget):
    def __init__(self, labels: Iterable[str]) -> None:
        super().__init__()
        self.setItemDelegate(_SidebarItemDelegate(self))
        self.setIconSize(QSize(18, 18))
        self.setObjectName("sidebarNavigation")
        self.setAccessibleName("Hauptnavigation")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSpacing(4)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for label in labels:
            item = QListWidgetItem(label)
            item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter)
            if label in SIDEBAR_ICONS:
                item.setIcon(icon(SIDEBAR_ICONS[label], "#3a3a3c", 18))
            item.setToolTip(f"{label} öffnen")
            item.setData(Qt.ItemDataRole.AccessibleTextRole, label)
            item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, f"{label} öffnen")
            self.addItem(item)
        self.setCurrentRow(0)
        self._fit_to_content()
        # Wird vor jedem Wechsel per Maus/Pfeiltaste gefragt; False = bleiben
        # (z. B. halb erfasste Bestellung, Bedienbarkeits-Test 2026-10-17, A1).
        self.leave_guard = None

    def set_badge(self, row: int, text: str, tone: str = "neutral") -> None:
        """Zaehler rechts am Menuepunkt; leerer Text entfernt ihn."""
        item = self.item(row)
        if item is None:
            return
        item.setData(BADGE_ROLE, text)
        item.setData(BADGE_TONE_ROLE, tone if text else "neutral")

    def badge(self, row: int) -> tuple[str, str]:
        item = self.item(row)
        if item is None:
            return "", "neutral"
        return item.data(BADGE_ROLE) or "", item.data(BADGE_TONE_ROLE) or "neutral"

    def _may_leave(self) -> bool:
        return self.leave_guard is None or self.leave_guard()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt-API
        if self.itemAt(event.position().toPoint()) is not None and not self._may_leave():
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt-API
        moving = event.key() in (
            Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Home, Qt.Key.Key_End, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
        )
        if moving and not self._may_leave():
            event.accept()
            return
        super().keyPressEvent(event)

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

    help_requested = Signal()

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

        # Von jedem Bereich aus erreichbar, nicht nur auf einzelnen Seiten -
        # bisher gab es nur bei der Bestellaufnahme ueberhaupt Kontexthilfe
        # (Bedienbarkeits-Audit 2026-09-02, Punkt A.2/B.3).
        self.help_button = QPushButton("Hilfe")
        self.help_button.setObjectName("sidebarHelpButton")
        set_button_role(self.help_button, "quiet")
        self.help_button.clicked.connect(lambda _checked=False: self.help_requested.emit())
        layout.addWidget(self.help_button)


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


class SelectionHint(QLabel):
    """Sagt, warum die Knoepfe neben einer Liste grau sind: erst eine Zeile anklicken.

    Graue Knoepfe ohne Erklaerung wirkten wie ein Fehler (Bedienbarkeits-Pruefung
    2026-11-15). Der Hinweis steht nur da, solange die Liste Zeilen hat und keine
    markiert ist; derselbe Satz steht dann als Tooltip an den Knoepfen.
    """

    def __init__(self, text: str, table=None, buttons=()) -> None:
        super().__init__(text)
        self.setObjectName("selectionHint")
        self.setWordWrap(True)
        self._table = None
        self._buttons: tuple = ()
        if table is not None:
            self.bind(table, buttons)

    def bind(self, table, buttons=()) -> None:
        self._table = table
        self._buttons = tuple(buttons)
        table.itemSelectionChanged.connect(self.refresh)
        model = table.model()
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
            signal.connect(self._rows_changed)
        self.refresh()

    def _rows_changed(self, *_args) -> None:
        self.refresh()

    def refresh(self) -> None:
        table = self._table
        # Beim Schliessen einer Seite meldet das Modell noch Aenderungen, wenn die
        # Tabelle schon abgebaut ist.
        if table is None or not isValid(table) or not isValid(self):
            return
        has_rows = any(not table.isRowHidden(row) for row in range(table.rowCount()))
        selected = bool(table.selectedItems())
        self.setVisible(has_rows and not selected)
        text = self.text()
        for button in self._buttons:
            if not selected and button.toolTip() in ("", text):
                button.setToolTip(text)
            elif selected and button.toolTip() == text:
                button.setToolTip("")


class NumberSuggestionHint(QLabel):
    """Gelber Hinweis, wenn eine eingetippte Nummer vom Vorschlag abweicht.

    Leitplanke: Nummern bleiben frei ueberschreibbar - der Hinweis blockiert
    nichts, er macht eine Luecke oder einen Tippfehler nur sichtbar.
    """

    def __init__(self, field: QLineEdit) -> None:
        super().__init__("")
        self.setObjectName("numberHint")
        self.setWordWrap(True)
        self.setVisible(False)
        self.suggestion: str | None = None
        self._field = field
        field.textChanged.connect(self.refresh)

    def set_suggestion(self, suggestion: str | None) -> None:
        self.suggestion = suggestion
        self.refresh()

    def refresh(self, _text: str = "") -> None:
        entered = self._field.text().strip()
        differs = bool(self.suggestion) and bool(entered) and entered != self.suggestion
        self.setVisible(differs)
        if differs:
            self.setText(f"Vorschlag wäre {self.suggestion}. Ihre Nummer wird trotzdem verwendet.")


class LinkedDocumentsLabel(QLabel):
    """Zeile "Gehoert zu: Bestellung ... · Lieferschein ... · Rechnung ...".

    Jede Belegnummer ist ein Link; ein Klick meldet den PDF-Pfad ueber
    ``document_requested``, die Seite entscheidet, wie sie ihn oeffnet.
    """

    document_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__("")
        self.setObjectName("inspectorValue")
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.linkActivated.connect(self.document_requested.emit)
        self.setVisible(False)

    def set_links(self, order_number: str | None, documents) -> None:
        """``documents``: Objekte mit document_type, document_number, pdf_path."""
        parts = [f"Bestellung {html.escape(order_number)}"] if order_number else []
        for document in documents:
            label = html.escape(f"{document.document_type} {document.document_number}")
            parts.append(f'<a href="{html.escape(document.pdf_path, quote=True)}">{label}</a>')
        self.setText("Gehört zu: " + " · ".join(parts) if parts else "")
        self.setVisible(bool(documents))


class MetricTile(QWidget):
    """Kennzahl-Kachel fuer die Uebersicht: Beschriftung oben, Zahl gross darunter."""

    clicked = Signal()

    def __init__(self, label: str, value: str = "-", highlighted: bool = False) -> None:
        super().__init__()
        self.setObjectName("metricTile")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("highlighted", highlighted)
        # Verhindert, dass die Beschriftung umbricht, wenn mehrere Kacheln sich
        # eine Zeile teilen. Ein umbrechendes Label in fester Hoehe (siehe
        # _fix_label_height) ueberlappt sonst den Wert darunter, sobald die
        # Kachel schmaler wird als die laengste Beschriftung ("Offene
        # Rechnungen") - Qt berechnet heightForWidth in dieser verschachtelten
        # Kombination aus QHBoxLayout und wortumbrechendem Label unzuverlaessig.
        self.setMinimumWidth(200)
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

        # Zusatzzeile unter der Zahl, z. B. "davon 174,72 € ueberfaellig".
        self.hint_label = QLabel("")
        self.hint_label.setObjectName("metricHint")
        _fix_label_height(self.hint_label)
        self.hint_label.setVisible(False)
        layout.addWidget(self.hint_label)
        # Inhalt bleibt oben, auch wenn die Nachbarkachel durch ihre Zusatzzeile hoeher ist.
        layout.addStretch()

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)

    def set_hint(self, text: str, tone: str = "neutral") -> None:
        """Zusatzzeile setzen; leerer Text blendet sie aus. ``tone``: neutral oder kritisch."""
        self.hint_label.setText(text)
        self.hint_label.setProperty("tone", tone)
        self.hint_label.style().unpolish(self.hint_label)
        self.hint_label.style().polish(self.hint_label)
        self.hint_label.setVisible(bool(text))

    def make_clickable(self, tooltip: str) -> None:
        """Kachel fuehrt per Klick zur passend gefilterten Liste."""
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)
        self._clickable = True

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt-Name
        if getattr(self, "_clickable", False) and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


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
        # Ohne dieses Attribut zeichnet eine eigene Unterklasse den Stylesheet-
        # Hintergrund nicht: Die Abschnitte lagen flach auf Grau, waehrend Kunden-
        # und Belegkarte weisse Karten hatten (Pruefung 2026-11-14).
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("tone", tone)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(18, 16, 18, 16)
        self.layout.setSpacing(12)

        # Kicker (Grossbuchstaben-Zeile ueber dem Titel) werden nicht mehr angezeigt:
        # sie wiederholten nur den Titel und machten die Flaechen unruhig (Plan Q4.1).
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


def bind_empty_state_hint(table, hint_label: QLabel) -> None:
    """Blendet ``hint_label`` nur ein, solange die Tabelle keine Zeile hat.

    Eine leere Tabelle ist sonst nur Kopfzeile plus weisse Flaeche - fuer
    jemanden, der nicht weiss, ob das Programm noch laedt oder wirklich nichts
    zu zeigen hat, ein Moment der Unsicherheit (Bedienbarkeits-Audit
    2026-09-02, Punkt B.4). Der Text von ``hint_label`` bleibt Sache des
    Aufrufers, hier wird nur die Sichtbarkeit an die Zeilenzahl gekoppelt.
    """

    def anpassen(*_args) -> None:
        if not isValid(table) or not isValid(hint_label):
            return
        hint_label.setVisible(table.rowCount() == 0)

    modell = table.model()
    modell.rowsInserted.connect(anpassen)
    modell.rowsRemoved.connect(anpassen)
    modell.modelReset.connect(anpassen)
    table.__dict__["_leerhinweis_anpassen"] = anpassen
    anpassen()


def configure_form_layout(form: QFormLayout) -> None:
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
    form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)


def set_equal_button_widths(buttons: Iterable[QPushButton], width: int = DEFAULT_ACTION_BUTTON_WIDTH) -> None:
    """Knoepfe einer Gruppe gleich breit machen - so breit wie der laengste Text.

    Frueher galt ``width`` als Mindestbreite (170-220 px); das machte jede Reihe
    breit und schwerfaellig. Nach dem Dolibarr-Prinzip "Breite nach Inhalt" wird
    der Wert nur noch als Obergrenze fuer kurze Texte genutzt (nie breiter als
    noetig, nie abgeschnitten).
    """
    button_list = list(buttons)
    required = max((button.sizeHint().width() for button in button_list), default=0)
    target_width = max(required, min(width, COMPACT_BUTTON_MIN_WIDTH))
    for button in button_list:
        button.setFixedWidth(target_width)


def set_button_role(button: QPushButton, role: str) -> QPushButton:
    if role not in BUTTON_ROLES:
        raise ValueError(f"Unbekannte Button-Rolle: {role}")
    button.setProperty("role", role)
    button.style().unpolish(button)
    button.style().polish(button)
    return button


def ask_overwrite_foreign_change(parent: QWidget, subject: str, fields: list[str]) -> bool:
    """Rueckfrage, wenn ein anderer Arbeitsplatz den Datensatz inzwischen gespeichert hat.

    True = die eigene Fassung trotzdem speichern. Vorgabe ist "Abbrechen", damit
    ein schnelles Enter nichts ueberschreibt.
    """
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle("Inzwischen geändert")
    box.setText(f"{subject} wurde inzwischen an einem anderen Arbeitsplatz geändert.")
    box.setInformativeText(
        f"Dort geändert: {', '.join(fields)}.\n\n"
        "„Trotzdem speichern“ ersetzt diese Änderungen durch Ihre Eingaben. "
        "„Abbrechen“ speichert nichts – danach bitte neu öffnen, dann steht der aktuelle Stand im Formular."
    )
    overwrite = box.addButton("Trotzdem speichern", QMessageBox.ButtonRole.DestructiveRole)
    cancel = box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    box.exec()
    return box.clickedButton() == overwrite


def ask_unsaved_changes(parent: QWidget, subject: str) -> str:
    """Fragt bei ungespeicherten Aenderungen: "save", "discard" oder "cancel"."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle("Änderungen speichern?")
    box.setText(f"Die Änderungen an {subject} sind noch nicht gespeichert.")
    save_button = box.addButton("Speichern", QMessageBox.ButtonRole.AcceptRole)
    discard_button = box.addButton("Verwerfen", QMessageBox.ButtonRole.DestructiveRole)
    box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(save_button)
    box.exec()
    clicked = box.clickedButton()
    if clicked == save_button:
        return "save"
    if clicked == discard_button:
        return "discard"
    return "cancel"
