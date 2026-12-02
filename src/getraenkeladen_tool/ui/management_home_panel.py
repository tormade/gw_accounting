from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .components.icons import pixmap
from .layouts import ContentSurface, PageHeader, set_button_role


MANAGEMENT_ROUTES = (
    ("Kunden", "Kunden anlegen und bearbeiten", "Neue Kunden, Adressen, Zahlart und Lieferhinweise."),
    ("Artikel", "Artikel und Preise", "Preise, Pfand und Artikelnummern pflegen."),
    ("Prüfpunkte", "Prüfpunkte", "Import-Konflikte und Preisabweichungen klären."),
    ("Import", "Excel-Import", "Stammdaten aus Excel prüfen und übernehmen."),
    ("Belegarchiv", "Belegarchiv", "Erstellte Rechnungen und Lieferscheine finden."),
    ("Firmendaten", "Firmendaten & E-Rechnung", "USt-IdNr, IBAN, Bankdaten – Pflichtangaben für die E-Rechnung."),
    ("Datenpflege", "Datenpflege & Aufräumen", "Was fehlt noch? Zahlart, Wiedervorlagen, Pfandstufen."),
    ("Auswertungen", "Auswertungen", "Umsatz je Monat, Kunden, Mengen und Rechnungsausgangsbuch."),
    ("Einstellungen", "Einstellungen", "Schriftgröße, Ablage, Zahlungsziel, Drucken und Programm-Update."),
    ("Sicherung", "Sicherung & mehrere PCs", "Jetzt sichern, Sicherung zurückholen, gemeinsame Datenbank (NAS)."),
    ("Datenbank", "Daten löschen & zurücksetzen", "Bestellungen/Belege löschen oder alles zurücksetzen."),
)
ROUTE_ICONS = {
    "Kunden": "kunde",
    "Artikel": "artikel",
    "Prüfpunkte": "warnung",
    "Import": "excel",
    "Belegarchiv": "archiv",
    "Firmendaten": "rechnung",
    "Datenpflege": "bearbeiten",
    "Auswertungen": "uebersicht",
    "Einstellungen": "verwaltung",
    "Sicherung": "wiederherstellen",
    "Datenbank": "loeschen",
}


class RouteTile(QPushButton):
    """Kachel der Verwaltung: Symbol links, Titel fett, Beschreibung grau darunter.

    Vorher ein Knopf mit zwei gleich fetten, zentrierten Textzeilen - Titel und
    Beschreibung waren nicht zu unterscheiden (Pruefung 2026-11-14).
    """

    def __init__(self, route_id: str, title: str, subtitle: str) -> None:
        super().__init__()
        self.setObjectName("managementRouteButton")
        set_button_role(self, "secondary")
        self.setProperty("routeId", route_id)
        self.setAccessibleName(title)
        self.setAccessibleDescription(subtitle)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        critical = route_id == "Datenbank"
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(14)
        icon_label = QLabel()
        icon_label.setObjectName("managementRouteIcon")
        icon_label.setPixmap(pixmap(ROUTE_ICONS.get(route_id, "verwaltung"), 24, "#a1201e" if critical else "#3a3a3c"))
        icon_label.setFixedSize(QSize(28, 28))
        row.addWidget(icon_label, 0, Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName("managementRouteTitle")
        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("managementRouteSubtitle")
        subtitle_label.setWordWrap(True)
        texts.addWidget(title_label)
        texts.addWidget(subtitle_label)
        row.addLayout(texts, 1)
        # Klicks gehoeren der Kachel, nicht den Beschriftungen darin.
        for label in (icon_label, title_label, subtitle_label):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setMinimumHeight(68)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt-API
        return self.layout().sizeHint().expandedTo(QSize(260, 68))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt-API
        return self.layout().minimumSize().expandedTo(QSize(220, 68))


class ManagementHomePanel(QWidget):
    route_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        layout.addWidget(
            PageHeader(
                "Verwaltung",
                "Seltener genutzte Pflegeaufgaben. Für die tägliche Arbeit zuerst „Übersicht“ nutzen.",
            )
        )

        route_grid = QGridLayout()
        route_grid.setSpacing(14)
        for index, (route_id, title, subtitle) in enumerate(MANAGEMENT_ROUTES):
            route_grid.addWidget(self._route_button(route_id, title, subtitle), index // 2, index % 2)
        route_grid.setColumnStretch(0, 1)
        route_grid.setColumnStretch(1, 1)
        layout.addLayout(route_grid)
        layout.addStretch()

    def _route_button(self, route_id: str, title: str, subtitle: str) -> QPushButton:
        button = RouteTile(route_id, title, subtitle)
        # Einzige Kachel mit unwiderruflichem Loeschen dahinter - optisch von den
        # harmlosen Pflegeaufgaben abheben, statt erst nach dem Klick zu warnen
        # (Bedienbarkeits-Audit 2026-09-02, Punkt B.5).
        if route_id == "Datenbank":
            button.setProperty("tone", "critical")
            button.style().unpolish(button)
            button.style().polish(button)
        button.clicked.connect(lambda _checked=False, selected_route=route_id: self.route_requested.emit(selected_route))
        return button
