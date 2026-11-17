import re
from .components.icons import icons_dir

APP_STYLESHEET = """
QMainWindow {
    background: #f1f1f1;
    color: #1d1d1f;
    font-family: "Open Sans", "Segoe UI", "Helvetica Neue", "Arial", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #1d1d1f;
}

QWidget#appShell,
QScrollArea,
QWidget#contentSurface {
    background: #f1f1f1;
}

QWidget#contentSurface {
    padding: 0;
}

QWidget#inspectorPanel {
    background: #ffffff;
    border-left: 1px solid #d2d2d7;
}

QLabel#inspectorTitle {
    color: #1d1d1f;
    font-size: 17px;
    font-weight: 760;
}

QLabel#inspectorSubtitle,
QLabel#inspectorValue {
    color: #6e6e73;
    font-size: 14px;
}

QLabel#inspectorValue[state="warning"] {
    color: #b42318;
    font-weight: 650;
}

QLabel#numberHint {
    color: #7a5300;
    font-size: 13px;
}

QLabel#lockBanner {
    background: #fff8e6;
    border: 1px solid #f0d58a;
    border-radius: 8px;
    color: #5c4400;
    font-size: 14px;
    font-weight: 600;
    padding: 8px 10px;
}

QLabel#nextStepValue {
    background: #f5f5f7;
    border: 1px solid #e1e1e6;
    border-radius: 8px;
    color: #1d1d1f;
    font-size: 14px;
    font-weight: 650;
    padding: 10px;
}

QLabel#inspectorSection {
    color: #1d1d1f;
    font-size: 13px;
    font-weight: 760;
    padding-top: 8px;
}

QWidget#pageHeader {
    background: transparent;
    border: 0;
    padding: 0;
}

QLabel#pageKicker,
QLabel#cardKicker {
    color: #7a7f76;
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 1px;
}

QLabel#headline {
    color: #000000;
    font-size: 22px;
    font-weight: 750;
}

QLabel#muted,
QLabel#sectionSubtitle {
    color: #6e6e73;
    font-size: 13px;
}

QLabel#sectionTitle,
QLabel#workflowBoardTitle {
    color: #1d1d1f;
    font-size: 15px;
    font-weight: 750;
}

QLabel#stepTitle {
    color: #1d1d1f;
    font-size: 15px;
    font-weight: 750;
}

QLabel#stepText {
    color: #515154;
    font-size: 14px;
}

QWidget#appSidebar {
    background: #ffffff;
    border: 0;
    border-right: 1px solid #dcdcdc;
}

QLabel#sidebarBrandName {
    color: #000000;
    font-size: 19px;
    font-weight: 800;
}

QLabel#sidebarBrandBadge {
    background: #d1050c;
    border-radius: 4px;
    color: #ffffff;
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 1px;
    padding: 3px 7px;
}

QLabel#sidebarFooter {
    color: #8b8f94;
    font-size: 13px;
    padding: 0 8px;
}

QListWidget#sidebarNavigation {
    background: transparent;
    border: 0;
    color: #191e23;
    font-size: 14px;
    font-weight: 650;
    outline: 0;
    padding: 4px 0;
}

QListWidget#sidebarNavigation::item {
    border: 0;
    border-radius: 8px;
    margin: 2px 0;
    min-height: 30px;
    padding: 6px 12px;
}

QListWidget#sidebarNavigation::item:selected {
    background: #f1f1f1;
    border-left: 4px solid #d1050c;
    color: #000000;
}

QListWidget#sidebarNavigation::item:hover:!selected {
    background: #f7f7f7;
    color: #000000;
}

QLabel#selectionHint {
    color: #6e6e73;
    font-size: 13px;
}

QLabel#statusPill {
    border-radius: 11px;
    font-size: 13px;
    font-weight: 700;
    padding: 4px 12px;
}

QLabel#statusPill[tone="offen"] {
    background: #e4edff;
    color: #17427e;
}

QLabel#statusPill[tone="warnung"] {
    background: #fdf3d0;
    color: #7a5300;
}

QLabel#statusPill[tone="kritisch"] {
    background: #ffe3e1;
    color: #98211f;
}

QLabel#statusPill[tone="erledigt"] {
    background: #dff2e4;
    color: #1d5a30;
}

QLabel#statusPill[tone="neutral"] {
    background: #ececea;
    color: #4a4d50;
}

QWidget#metricTile {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 10px;
}

QWidget#metricTile[highlighted="true"] {
    background: #191e23;
    border-color: #191e23;
}

QLabel#metricLabel {
    color: #6e6e73;
    font-size: 13px;
    font-weight: 650;
}

QWidget#metricTile[highlighted="true"] QLabel#metricLabel {
    color: #c9ccd0;
}

QLabel#metricValue {
    color: #000000;
    font-size: 26px;
    font-weight: 800;
}

QWidget#metricTile[highlighted="true"] QLabel#metricValue {
    color: #ffffff;
}

QWidget#workspaceCard,
QWidget#workTaskPanel,
QWidget#sectionBox,
QWidget#documentHeaderCard,
QWidget#actionCard,
QWidget#metricCard,
QWidget#dailyCockpitCard,
QWidget#todayContactList,
QWidget#liveSummaryCard,
QWidget#guidanceBox,
QWidget#workflowBoard,
QWidget#workflowStep,
QWidget#todayTaskQueue,
QWidget#todayTaskRow {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 10px;
    padding: 14px;
}

QWidget#workspaceCard[tone="route"],
QWidget#actionCard[tone="route"],
QWidget#dailyCockpitCard[tone="route"],
QWidget#workspaceCard[tone="cash"],
QWidget#actionCard[tone="cash"],
QWidget#dailyCockpitCard[tone="cash"],
QWidget#workspaceCard[tone="audit"],
QWidget#actionCard[tone="audit"],
QWidget#dailyCockpitCard[tone="audit"],
QWidget#workspaceCard[tone="document"] {
    border-top: 1px solid #d2d2d7;
    border-left: 1px solid #d2d2d7;
}

QWidget#workTaskPanel {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 10px;
    padding: 0;
}

QWidget#workspaceCard:hover,
QWidget#actionCard:hover {
    background: #ffffff;
    border-color: #b9b9bf;
}

/* Leergut zurueck: eigener, gruenlicher Bereich - klar getrennt vom Vollgut
   (Rueckmeldung 2026-11-08: Artikel und Pfand waren optisch nicht abgrenzbar). */
QWidget#workspaceCard[tone="leergut"],
QWidget#workspaceCard[tone="leergut"]:hover {
    background: #f1f8f4;
    border: 1px solid #a9d3b9;
}

QWidget#workspaceCard[tone="leergut"] QLabel#sectionTitle {
    color: #1e6b3c;
}

QLabel#leergutTotal {
    color: #1e6b3c;
    font-size: 14px;
    font-weight: 750;
}

QLabel#subsectionTitle {
    color: #1d1d1f;
    font-size: 13px;
    font-weight: 750;
}

QLabel#totalBreakdown {
    color: #6e6e73;
    font-size: 13px;
    font-weight: 600;
}

/* Artikel hinzufuegen: hellgrauer Kasten unter der Artikeltabelle. */
QWidget#disclosurePanel {
    background: #f7f7f9;
}

QWidget#pageToolbar {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 10px;
    padding: 10px;
}

/* Belegdialog: fester Fuss mit Summe und "Erstellen" unter dem rollenden Inhalt. */
QWidget#documentDialogFooter {
    background: #f5f5f7;
    border-top: 1px solid #d2d2d7;
}

/* Seiten mit langem Formular: feste Fussleiste mit Summe und Hauptaktion. */
QWidget#pageFooter {
    background: #ffffff;
    border-top: 1px solid #d2d2d7;
}

QScrollArea#dialogScrollArea,
QScrollArea#dialogScrollArea > QWidget > QWidget {
    background: transparent;
}

QWidget#totalBar,
QWidget#documentFinishBar,
QLabel#statusBox {
    background: #f7f7f7;
    border: 1px solid #d2d2d7;
    border-radius: 10px;
    color: #000000;
    padding: 10px;
    font-size: 14px;
    font-weight: 700;
}

QLabel#totalAmount {
    color: #1d1d1f;
    font-size: 17px;
    font-weight: 800;
}

QPushButton#disclosureButton {
    border-radius: 8px;
    font-size: 13px;
    font-weight: 700;
    min-height: 30px;
    padding: 4px 12px;
    text-align: left;
}

QPushButton[role="quiet"]:checked {
    background: #f5f5f7;
    border-color: #b9b9bf;
    color: #1d1d1f;
}

QWidget#disclosurePanel {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 8px;
    padding: 12px;
}

QGroupBox {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 8px;
    color: #1d1d1f;
    font-weight: 700;
    margin-top: 12px;
    padding: 14px 10px 10px 10px;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
}

QGroupBox:unchecked {
    color: #6e6e73;
}

QWidget#dailyCockpitCard {
    min-height: 70px;
    max-height: 86px;
}

QWidget#todaySummaryPanel {
    background: transparent;
    border: 0;
    padding: 0;
}

QLabel#summaryPanelTitle {
    color: #1d1d1f;
    font-size: 17px;
    font-weight: 800;
    padding: 0 2px 2px 2px;
}

QWidget#heroSearchPanel {
    background: transparent;
    border: 0;
    padding: 0;
}

QLabel#workflowNumber {
    background: #f5f5f7;
    border: 1px solid #d2d2d7;
    border-radius: 8px;
    color: #6e6e73;
    font-size: 16px;
    font-weight: 800;
    min-height: 38px;
    min-width: 46px;
    padding: 6px;
}

QLabel#workflowStepTitle,
QLabel#actionCardTitle {
    color: #1d1d1f;
    font-size: 17px;
    font-weight: 800;
}

QLabel#workflowStepText,
QLabel#actionCardSubtitle {
    color: #6e6e73;
    font-size: 14px;
}

QWidget#customerSearchHero {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 10px;
    padding: 20px;
}

QLabel#heroTitle {
    color: #1d1d1f;
    font-size: 18px;
    font-weight: 750;
}

QWidget#customerSearchHero QLabel#sectionSubtitle {
    color: #6e6e73;
}

QLabel#heroSearchQuery {
    background: #f5f5f7;
    border: 1px solid #d2d2d7;
    border-radius: 8px;
    color: #1d1d1f;
    font-size: 18px;
    font-weight: 700;
    padding: 12px;
}

QLabel#contactPreviewRow {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 8px;
    color: #1d1d1f;
    padding: 10px;
}

QLabel#metricValue {
    color: #1d1d1f;
    font-size: 26px;
    font-weight: 800;
    min-width: 52px;
}

QLabel#metricLabel {
    color: #1d1d1f;
    font-size: 13px;
    font-weight: 800;
}

QLabel#metricHint {
    color: #6e6e73;
    font-size: 13px;
    font-weight: 650;
}

QLabel#metricHint[tone="kritisch"] {
    color: #98211f;
}

QLineEdit,
QComboBox,
QSpinBox,
QDateEdit {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 8px;
    color: #1d1d1f;
    font-size: 13px;
    min-height: 30px;
    padding: 3px 8px;
    selection-background-color: #d9ebff;
    selection-color: #1d1d1f;
}

QComboBox,
QDateEdit {
    padding-right: 32px;
}

QLineEdit:focus,
QComboBox:focus,
QSpinBox:focus,
QDateEdit:focus {
    background: #ffffff;
    border: 2px solid #0a84ff;
    padding: 2px 7px;
}

QLineEdit[state="error"] {
    background: #fff7f7;
    border: 2px solid #c4312f;
    padding: 2px 7px;
}

QComboBox:on,
QDateEdit:on {
    background: #ffffff;
    border: 2px solid #0a84ff;
}

QComboBox:disabled,
QDateEdit:disabled,
QLineEdit:disabled,
QSpinBox:disabled {
    background: #f0f0f2;
    border-color: #d2d2d7;
    color: #8e8e93;
}

QComboBox::drop-down,
QDateEdit::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    background: #f5f5f7;
    border-left: 1px solid #d2d2d7;
    border-top-right-radius: 7px;
    border-bottom-right-radius: 7px;
    width: 26px;
}

QComboBox::drop-down:hover,
QDateEdit::drop-down:hover {
    background: #eeeeef;
}

QComboBox::down-arrow,
QDateEdit::down-arrow {
    /* Qt zeichnet keine CSS-Rahmendreiecke (ergab einen dunklen Balken) - daher ein SVG. */
    image: url("@ICONS@/pfeil-unten.svg");
    border: 0;
    width: 12px;
    height: 12px;
}


QLineEdit#tableSearchField {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 8px;
    color: #1d1d1f;
    min-height: 30px;
    padding: 3px 8px;
}

QLineEdit#tableSearchField:focus {
    border: 2px solid #0a84ff;
}

QComboBox QAbstractItemView {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 8px;
    color: #1d1d1f;
    outline: 0;
    padding: 6px;
    selection-background-color: #d9ebff;
    selection-color: #1d1d1f;
}

QCalendarWidget {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 10px;
    color: #1d1d1f;
}

QCalendarWidget QWidget#qt_calendar_navigationbar {
    background: #f5f5f7;
    min-height: 38px;
}

QCalendarWidget QToolButton {
    background: transparent;
    border: 0;
    border-radius: 8px;
    color: #1d1d1f;
    font-weight: 700;
    margin: 5px;
    padding: 7px 9px;
}

QCalendarWidget QToolButton:hover {
    background: #eeeeef;
}

QCalendarWidget QMenu,
QCalendarWidget QSpinBox,
QCalendarWidget QAbstractItemView {
    background: #ffffff;
    color: #1d1d1f;
    selection-background-color: #0a84ff;
    selection-color: #ffffff;
}

QListWidget {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 10px;
    color: #1d1d1f;
    outline: 0;
    selection-background-color: #d9ebff;
    selection-color: #1d1d1f;
}

QListWidget::item {
    border-radius: 6px;
    min-height: 24px;
    padding: 4px 8px;
}

QListWidget::item:selected {
    background: #d9ebff;
    color: #1d1d1f;
}

QListWidget::item:hover {
    background: #f5f5f7;
}

QTableWidget {
    alternate-background-color: #fafafa;
    background: #ffffff;
    border: 1px solid #e6e6e6;
    border-radius: 8px;
    color: #1d1d1f;
    font-size: 13px;
    gridline-color: #ececec;
    selection-background-color: #fde8e8;
    selection-color: #1d1d1f;
}

QTableWidget::item {
    padding: 3px 8px;
}

QTableWidget::item:selected {
    background: #d9ebff;
    color: #1d1d1f;
}

QTableWidget QLineEdit {
    background: #ffffff;
    border: 2px solid #0a84ff;
    color: #1d1d1f;
    selection-background-color: #d9ebff;
    selection-color: #1d1d1f;
}

QHeaderView::section {
    background: #f5f5f7;
    border: 0;
    border-bottom: 1px solid #d2d2d7;
    color: #6e6e73;
    font-size: 12px;
    font-weight: 700;
    padding: 6px 8px;
}

QPushButton {
    border-radius: 7px;
    font-size: 13px;
    font-weight: 650;
    min-height: 30px;
    padding: 4px 12px;
}

QPushButton[role="primary"] {
    background: #d1050c;
    border: 1px solid #d1050c;
    color: #ffffff;
}

QPushButton[role="primary"]:hover {
    background: #b30409;
    border-color: #b30409;
}

QPushButton[role="primary"]:pressed {
    background: #98060b;
    border-color: #98060b;
}

QPushButton[role="primary"]:focus {
    border: 2px solid #6d0206;
    padding: 3px 11px;
}

QPushButton[role="secondary"] {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    color: #1d1d1f;
}

QPushButton[role="secondary"]:hover {
    background: #f5f5f7;
    border-color: #b9b9bf;
}

QPushButton[role="danger"] {
    background: #fff7f7;
    border: 1px solid #f1c5c5;
    color: #b42318;
}

QPushButton[role="danger"]:hover {
    background: #ffeded;
    border-color: #d92d20;
}

/* Deutlich kraeftiger als role="danger": nur fuer die Handvoll Aktionen, die
   nicht nur eine Zeile, sondern alles auf einmal unwiderruflich loeschen
   (Bedienbarkeits-Audit 2026-09-02, Punkt B.6). role="danger" bleibt fuer die
   vielen alltaeglichen Loesch-Aktionen (z. B. "Position entfernen") bewusst
   zurueckhaltend, damit nicht jede kleine Aktion wie ein Alarm wirkt. */
QPushButton[role="critical"] {
    background: #ffffff;
    border: 2px solid #d1050c;
    color: #b42318;
    font-weight: 750;
}

QPushButton[role="critical"]:hover {
    background: #fff0f0;
    border-color: #98060b;
}

QPushButton[role="critical"]:focus {
    border: 2px solid #98060b;
    padding: 3px 11px;
}

QPushButton[role="critical"]:disabled {
    background: #f0f0f2;
    border-color: #d2d2d7;
    color: #8e8e93;
}

/* Verwaltung-Kachel "Datenbank & Zuruecksetzen": schon auf der Startseite als
   die eine Kachel mit unwiderruflichem Loeschen erkennbar, nicht erst nach
   dem Klick (Bedienbarkeits-Audit 2026-09-02, Punkt B.5). */
QPushButton#managementRouteButton[tone="critical"] {
    background: #fff7f7;
    border: 1.5px solid #d1050c;
    color: #7a1811;
}

QLabel#managementRouteTitle {
    color: #1d1d1f;
    font-size: 14px;
    font-weight: 750;
    background: transparent;
}

QLabel#managementRouteSubtitle {
    color: #6e6e73;
    font-size: 13px;
    font-weight: 500;
    background: transparent;
}

QLabel#managementRouteIcon {
    background: transparent;
}

QPushButton#managementRouteButton[tone="critical"] QLabel#managementRouteTitle {
    color: #7a1811;
}

QPushButton#managementRouteButton[tone="critical"]:hover {
    background: #ffeded;
    border-color: #98060b;
}

QPushButton[role="quiet"] {
    background: #fbfbfd;
    border: 1px solid #d9d9de;
    color: #3a3a3c;
}

QPushButton[role="quiet"]:hover {
    background: #f0f0f2;
    border-color: #b9b9bf;
    color: #1d1d1f;
}

QPushButton[role="secondary"]:focus,
QPushButton[role="danger"]:focus,
QPushButton[role="quiet"]:focus {
    border: 2px solid #0a84ff;
    padding: 3px 11px;
}

QPushButton[role="primary"]:disabled,
QPushButton[role="secondary"]:disabled,
QPushButton[role="danger"]:disabled,
QPushButton[role="quiet"]:disabled {
    background: #f0f0f2;
    border-color: #d2d2d7;
    color: #8e8e93;
}

QPushButton#helpButton {
    border-radius: 7px;
    font-weight: 800;
    max-height: 30px;
    max-width: 30px;
    min-height: 30px;
    min-width: 30px;
    padding: 0;
}

QSplitter#workspaceSplitter::handle {
    background: #d2d2d7;
    border-radius: 2px;
    margin: 8px 4px;
}

QTabWidget::pane {
    border: 0;
}

/* Reiter als Segmentschalter: eine zusammenhaengende Leiste statt
   einzelner Schaltflaechen mit unterschiedlicher Breite. */
QTabBar::tab {
    background: transparent;
    border: 0;
    border-bottom: 2px solid transparent;
    color: #6e6e73;
    font-size: 13px;
    font-weight: 650;
    margin-right: 2px;
    min-height: 24px;
    padding: 6px 12px;
}

QTabBar::tab:hover:!selected {
    color: #1d1d1f;
}

QTabBar::tab:selected {
    border-bottom: 2px solid #d1050c;
    color: #000000;
}

QDialog {
    background: #f5f5f7;
}

/* ---- Design-System-Bausteine (ui/components) ---------------------------- */

QWidget#messageBar {
    border-radius: 8px;
    border: 1px solid #d2d2d7;
    background: #ffffff;
}

QWidget#messageBar[kind="ok"] {
    background: #e9f6ed;
    border: 1px solid #b7dfc3;
}

QWidget#messageBar[kind="info"] {
    background: #eaf1fb;
    border: 1px solid #bcd0ee;
}

QWidget#messageBar[kind="warning"] {
    background: #fff6df;
    border: 1px solid #f0d58a;
}

QWidget#messageBar[kind="error"] {
    background: #fdeceb;
    border: 1px solid #f1b7b3;
}

QLabel#messageText {
    color: #1d1d1f;
    font-size: 13px;
    font-weight: 600;
}

QPushButton#messageClose {
    background: transparent;
    border: 0;
    color: #6e6e73;
    font-size: 18px;
    min-height: 0;
    min-width: 24px;
    padding: 0 4px;
}

QWidget#objectBanner,
QWidget#cardSection {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 10px;
}

QWidget#progressSteps {
    background: #ffffff;
    border: 1px solid #d2d2d7;
    border-radius: 10px;
}

QLabel#progressMarker {
    border-radius: 12px;
    font-size: 12px;
    font-weight: 700;
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
}

QLabel#progressMarker[state="erledigt"] {
    background: #1d5a30;
    color: #ffffff;
}

QLabel#progressMarker[state="naechster"] {
    background: #ffffff;
    border: 2px solid #d1050c;
    color: #d1050c;
}

QLabel#progressMarker[state="spaeter"] {
    background: #ececea;
    color: #6e6e73;
}

QLabel#progressName {
    font-size: 14px;
    font-weight: 600;
}

QLabel#progressName[state="erledigt"] {
    color: #1d5a30;
}

QLabel#progressName[state="naechster"] {
    color: #1d1d1f;
    font-weight: 750;
}

QLabel#progressName[state="spaeter"] {
    color: #8e8e93;
}

QFrame#progressLine {
    background: #d2d2d7;
    border: 0;
    max-height: 2px;
    min-height: 2px;
}

QFrame#progressLine[state="erledigt"] {
    background: #1d5a30;
}

QLabel#progressNext {
    color: #515154;
    font-size: 13px;
}

QLabel#bannerTitle {
    color: #000000;
    font-size: 22px;
    font-weight: 750;
}

QLabel#bannerSubtitle {
    color: #515154;
    font-size: 13px;
}

QLabel#bannerPosition {
    color: #8e8e93;
    font-size: 12px;
    padding-right: 6px;
}

QPushButton#bannerBack {
    background: transparent;
    border: 0;
    color: #6e6e73;
    font-size: 12px;
    font-weight: 650;
    min-height: 0;
    padding: 2px 4px;
    text-align: left;
}

QPushButton#bannerBack:hover {
    color: #d1050c;
}

QPushButton#bannerNav {
    background: #ffffff;
    border: 1px solid #d9d9de;
    border-radius: 6px;
    min-height: 24px;
    max-height: 24px;
    min-width: 26px;
    max-width: 26px;
    padding: 0;
}

QPushButton#bannerNav:disabled {
    background: #f5f5f7;
    border-color: #ececf0;
}

QLabel#cardSectionTitle {
    color: #1d1d1f;
    font-size: 13px;
    font-weight: 750;
}

QLabel#fieldLabel {
    color: #6e6e73;
    font-size: 13px;
}

QLabel#fieldValue {
    color: #1d1d1f;
    font-size: 13px;
}

QLabel#fieldValue[tone="warning"] {
    color: #b42318;
    font-weight: 700;
}

QLabel#fieldValue[tone="strong"] {
    font-size: 15px;
    font-weight: 750;
}

QLabel#cardLinks,
QLabel#cardHistory {
    color: #1d1d1f;
    font-size: 13px;
}

QPushButton[actionButton="true"] {
    min-width: 0;
    padding: 4px 12px;
}

QFrame#actionSeparator {
    background: #d2d2d7;
    border: none;
}

QPushButton[refused="true"] {
    background: #f5f5f7;
    border: 1px dashed #c7c7cc;
    color: #a1a1a6;
}

QTableWidget#dataTable {
    border: 1px solid #e3e3e8;
    border-radius: 8px;
}

QTableWidget#dataTable::item {
    border-bottom: 1px solid #f0f0f2;
}

QLabel#tableFooter {
    color: #6e6e73;
    font-size: 12px;
    padding: 2px 4px;
}
"""

# Bilder im Stylesheet brauchen einen absoluten Pfad (auch im gepackten Programm).
APP_STYLESHEET = APP_STYLESHEET.replace("@ICONS@", icons_dir().as_posix())

_FONT_SIZE = re.compile(r"font-size: (\d+)px")


def stylesheet_for_scale(scale: float) -> str:
    """Stylesheet mit groesserer Schrift (Einstellung "Schriftgroesse").

    Nur die Schriftgroessen wachsen; Abstaende, Rahmen und Farben bleiben, damit
    die Seiten ihren Aufbau behalten.
    """
    if abs(scale - 1.0) < 0.001:
        return APP_STYLESHEET
    return _FONT_SIZE.sub(lambda match: f"font-size: {round(int(match.group(1)) * scale)}px", APP_STYLESHEET)
