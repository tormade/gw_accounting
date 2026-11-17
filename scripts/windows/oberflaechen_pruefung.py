"""Oberflaechen-Pruefung: alle Bereiche und Dialoge fotografieren und vermessen.

Laeuft auf einem echten Windows (GitHub-Actions-Runner im privaten Testrepo) mit
der Demo-Datenbank aus ``scripts/anleitung/seed_demo.py`` - also nur erfundene
Kunden. Fuer jede Seite und jeden Dialog entstehen ein Bild und eine
automatische Pruefung:

* Fenster/Dialog ragt ueber die nutzbare Bildschirmflaeche (Taskleiste).
* Bedienelemente ueberlappen sich.
* Texte sind abgeschnitten (Knoepfe, Beschriftungen, Reiter, Spaltenkoepfe).
* Bedienelemente ragen aus ihrem Behaelter heraus.
* Eine Seite ist breiter als das Fenster und wird rechts abgeschnitten.

Aufruf:  oberflaechen_pruefung.py <demo-arbeitsordner> <ausgabeordner>
Skalierung wie Windows-Anzeigeeinstellung ueber ``QT_SCALE_FACTOR`` (1.25, 1.5).
Ergebnis: Bilder, ``befunde.json`` und ``befunde.txt`` im Ausgabeordner.
"""

from datetime import date, timedelta
import json
import os
from pathlib import Path
import shutil
import sys
import time
import traceback

WORK = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
if OUT.exists():
    shutil.rmtree(OUT)
OUT.mkdir(parents=True)
os.chdir(WORK)

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QRect, QTimer  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractButton,
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QCalendarWidget,
    QCheckBox,
    QComboBox,
    QDialog,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QRadioButton,
    QScrollArea,
    QScrollBar,
    QTabBar,
    QTableView,
    QTextEdit,
    QWidget,
)

import getraenkeladen_tool.ui.file_open as file_open  # noqa: E402
from getraenkeladen_tool.ui.components.screen_fit import overflowing_scroll_areas  # noqa: E402
from getraenkeladen_tool.app import activate_storage_root, create_app, create_runtime  # noqa: E402

# Keine Dateien im System oeffnen (PDF-Anzeige, Explorer).
file_open.open_in_file_manager = lambda *_args, **_kwargs: True

app = create_app()
runtime = create_runtime(WORK)
activate_storage_root(runtime.session_factory)

from getraenkeladen_tool.models import Customer, Document, OpenItem, Order, Product  # noqa: E402
from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow  # noqa: E402

window = MainWindow(session_factory=runtime.session_factory, config=runtime.config)
if window.start_maximized:
    window.showMaximized()
else:
    window.show()

TOLERANZ = 2
LEAF_TYPES = (QLabel, QAbstractButton, QLineEdit, QComboBox, QAbstractSpinBox, QTextEdit, QPlainTextEdit, QAbstractItemView)
BEFUNDE: list[dict] = []
SEITEN: list[dict] = []
FEHLER: list[str] = []


def pump(seconds: float = 1.0) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        # Ohne laufende Ereignisschleife raeumt Qt per deleteLater ersetzte Widgets
        # nicht weg - sie stuenden sonst als Geister unter den neuen.
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        time.sleep(0.02)


# --- Pruefungen ---------------------------------------------------------------------------


def _beschreibung(widget: QWidget) -> str:
    text = ""
    for getter in ("text", "currentText", "placeholderText", "title"):
        if hasattr(widget, getter):
            try:
                value = getattr(widget, getter)()
            except TypeError:
                continue
            if isinstance(value, str) and value.strip():
                text = value.strip().replace("\n", " ")[:70]
                break
    name = widget.objectName()
    return f"{type(widget).__name__}{'#' + name if name else ''} „{text}“" if text else f"{type(widget).__name__}{'#' + name if name else ''}"


def _intern(widget: QWidget, root: QWidget) -> bool:
    """Teile zusammengesetzter Qt-Elemente (Tabellenzellen, Auswahllisten, Kalender)."""
    if isinstance(widget, (QScrollBar, QHeaderView)):
        return True
    parent = widget.parentWidget()
    while parent is not None and parent is not root:
        if isinstance(parent, (QAbstractItemView, QComboBox, QAbstractSpinBox, QTabBar, QCalendarWidget)):
            return True
        if parent.objectName() == "messageBar":
            return True
        parent = parent.parentWidget()
    return widget.objectName() == "messageBar"


def _rect_in(widget: QWidget, root: QWidget) -> QRect:
    """Sichtbarer Teil des Elements in Koordinaten von ``root`` (Rollbereiche schneiden ab)."""
    rect = QRect(widget.mapTo(root, QPoint(0, 0)), widget.size())
    parent = widget.parentWidget()
    while parent is not None and parent is not root:
        rect = rect.intersected(QRect(parent.mapTo(root, QPoint(0, 0)), parent.size()))
        parent = parent.parentWidget()
    return rect


def _sichtbar(widget: QWidget, root: QWidget) -> bool:
    return widget.isVisibleTo(root) and widget.width() > 0 and widget.height() > 0


def _abgeschnitten(widget: QWidget) -> str | None:
    if isinstance(widget, QLabel):
        if widget.pixmap() is not None and not widget.pixmap().isNull():
            return None
        if not widget.text().strip():
            return None
        if widget.wordWrap():
            needed = widget.heightForWidth(widget.width())
            if needed > widget.height() + TOLERANZ:
                return f"Text braucht {needed} px Höhe, hat {widget.height()}"
            return None
        hint = widget.sizeHint()
        if hint.width() > widget.width() + TOLERANZ:
            return f"Text braucht {hint.width()} px Breite, hat {widget.width()}"
        if widget.minimumSizeHint().height() > widget.height() + TOLERANZ:
            return f"Text braucht {widget.minimumSizeHint().height()} px Höhe, hat {widget.height()}"
        return None
    if isinstance(widget, (QAbstractButton,)) and widget.text().strip():
        hint = widget.sizeHint()
        if hint.width() > widget.width() + TOLERANZ:
            return f"Knopftext braucht {hint.width()} px, hat {widget.width()}"
        if isinstance(widget, (QCheckBox, QRadioButton)) or hint.height() > widget.height() + 2 * TOLERANZ:
            if hint.height() > widget.height() + 2 * TOLERANZ:
                return f"Knopf braucht {hint.height()} px Höhe, hat {widget.height()}"
        return None
    if isinstance(widget, QComboBox) and widget.currentText():
        needed = widget.fontMetrics().horizontalAdvance(widget.currentText()) + 36
        if needed > widget.width() + TOLERANZ:
            return f"Auswahltext braucht ~{needed} px, hat {widget.width()}"
        return None
    if isinstance(widget, QLineEdit):
        text = widget.text() or widget.placeholderText()
        if text and widget.fontMetrics().horizontalAdvance(text) + 16 > widget.width() + TOLERANZ and not widget.text():
            return "Platzhaltertext abgeschnitten"
        return None
    return None


def pruefe(name: str, root: QWidget) -> None:
    """Befunde fuer ein Fenster oder einen Dialog sammeln."""
    befunde: list[dict] = []

    def melde(art: str, widget: QWidget | None, detail: str) -> None:
        befunde.append({"seite": name, "art": art, "element": _beschreibung(widget) if widget is not None else "",
                        "detail": detail})

    top = root.window()
    if top.isWindow() and not top.isMaximized():
        available = top.screen().availableGeometry() if top.screen() else None
        frame = top.frameGeometry()
        if available is not None and not available.adjusted(-1, -1, 1, 1).contains(frame):
            melde("Fenster ragt über den Bildschirm", top,
                  f"Rahmen {frame.getRect()} / nutzbar {available.getRect()}")

    # Seite breiter als das Fenster: wird rechts abgeschnitten, ohne dass ein einzelnes
    # Element auffaellt (so blieb die zu breite Bestell-Fussleiste bei 150 % unbemerkt).
    for area, needed, vorhanden in overflowing_scroll_areas(root):
        melde("Seite breiter als das Fenster", area.widget(),
              f"braucht {needed} px Breite, sichtbar sind {vorhanden}")

    widgets = [w for w in root.findChildren(QWidget) if _sichtbar(w, root) and not _intern(w, root)]
    leaves = [w for w in widgets if isinstance(w, LEAF_TYPES) and not isinstance(w, QHeaderView)]

    for widget in leaves:
        grund = _abgeschnitten(widget)
        if grund:
            melde("Text abgeschnitten", widget, grund)

    for bar in [w for w in widgets if isinstance(w, QTabBar)]:
        for index in range(bar.count()):
            if bar.tabRect(index).width() + TOLERANZ < bar.tabSizeHint(index).width():
                melde("Reiter abgeschnitten", bar, f"Reiter „{bar.tabText(index)}“")

    for view in [w for w in root.findChildren(QTableView) if _sichtbar(w, root)]:
        header = view.horizontalHeader()
        if not header.isVisible():
            continue
        model = view.model()
        for column in range(header.count()):
            if header.isSectionHidden(column):
                continue
            needed = header.sectionSizeFromContents(column).width()
            if needed > header.sectionSize(column) + 4:
                titel = model.headerData(column, header.orientation()) if model is not None else column
                melde("Spaltenkopf abgeschnitten", view, f"Spalte „{titel}“ braucht {needed} px, hat {header.sectionSize(column)}")

    # Ueberlappungen zwischen Bedienelementen (nicht verschachtelt).
    rects = [(w, _rect_in(w, root)) for w in leaves]
    for i, (first, first_rect) in enumerate(rects):
        for second, second_rect in rects[i + 1:]:
            if first.isAncestorOf(second) or second.isAncestorOf(first):
                continue
            overlap = first_rect.intersected(second_rect)
            if overlap.width() > 3 and overlap.height() > 3:
                melde("Überlappung", first, f"mit {_beschreibung(second)} ({overlap.width()}×{overlap.height()} px)")

    # Element ragt aus seinem Behaelter (wird abgeschnitten gezeichnet).
    for widget in widgets:
        parent = widget.parentWidget()
        if parent is None or widget.isWindow():
            continue
        if isinstance(parent.parentWidget(), QScrollArea) or isinstance(widget, QScrollBar):
            continue  # Inhalt eines Rollbereichs ist absichtlich groesser
        inner = parent.rect().adjusted(-TOLERANZ, -TOLERANZ, TOLERANZ, TOLERANZ)
        if not inner.contains(widget.geometry()) and isinstance(widget, LEAF_TYPES):
            melde("Ragt aus dem Behälter", widget, f"{widget.geometry().getRect()} in {parent.rect().getRect()}")

    BEFUNDE.extend(befunde)
    SEITEN.append({"seite": name, "befunde": len(befunde), "groesse": [root.width(), root.height()]})


def foto(name: str, widget: QWidget) -> None:
    widget.grab().save(str(OUT / f"{name}.png"))


def desktop(name: str) -> None:
    screen = app.primaryScreen()
    if screen is not None:
        screen.grabWindow(0).save(str(OUT / f"{name}_bildschirm.png"))


def seite(name: str, seconds: float = 1.2) -> None:
    """Hauptfenster prüfen: sichtbarer Ausschnitt plus Inhalt in voller Länge."""
    try:
        pump(seconds)
        foto(name, window)
        page = window.pages.currentWidget()
        inner = page.widget() if isinstance(page, QScrollArea) else page
        if inner is not None and inner.height() > page.height() + 10:
            foto(f"{name}_ganz", inner)
        pruefe(name, window)
    except Exception:  # noqa: BLE001 - Pruefung soll weiterlaufen
        FEHLER.append(f"{name}: {traceback.format_exc()}")


def dialog_offen(name: str, dialog: QWidget) -> None:
    pump(0.6)
    foto(name, dialog)
    desktop(name)
    pruefe(name, dialog)


def modal(name: str, trigger, delay: int = 1200) -> None:
    """Modalen Dialog oeffnen, vermessen, schliessen."""
    gesehen = []

    def capture() -> None:
        dialog = QApplication.activeModalWidget()
        if dialog is None:
            candidates = [w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()]
            dialog = candidates[-1] if candidates else None
        if dialog is None:
            FEHLER.append(f"{name}: kein Dialog erschienen")
            return
        gesehen.append(dialog)
        try:
            dialog_offen(name, dialog)
        except Exception:  # noqa: BLE001
            FEHLER.append(f"{name}: {traceback.format_exc()}")
        dialog.reject()

    QTimer.singleShot(delay, capture)
    try:
        trigger()
    except Exception:  # noqa: BLE001
        FEHLER.append(f"{name}: {traceback.format_exc()}")
    pump(0.6)


def go(tab: str) -> None:
    window.navigation.setCurrentRow(MAIN_TABS.index(tab))
    pump(0.8)


# --- Demo-Daten nachschlagen --------------------------------------------------------------

TODAY = date.today()


def d(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


session = runtime.session_factory()
customers = {c.name: c.id for c in session.query(Customer)}
orders = list(session.query(Order))
documents = list(session.query(Document))
open_items = {i.document_number: i for i in session.query(OpenItem)}
product_id = session.query(Product).filter(Product.name == "Cola-Mix 20x0,5").one().id
session.close()


def order_for(customer: str, delivery: str) -> int:
    return next(o.id for o in orders if o.customer_id == customers[customer] and o.delivery_date == delivery)


def doc(doc_type: str, customer: str) -> Document:
    items = sorted((x for x in documents if x.document_type == doc_type and x.customer_id == customers[customer]),
                   key=lambda x: x.id)
    return items[-1]


def amount(cents: int) -> str:
    return f"{cents / 100:.2f}".replace(".", ",")


kanzlei = doc("Rechnung", "Kanzlei Weber & Partner")
bank_csv = WORK / "Kontoauszug_Beispiel.csv"
bank_csv.write_text(
    "Buchungstag;Name Zahlungsbeteiligter;Verwendungszweck;Betrag\n"
    f"{(TODAY - timedelta(days=1)).strftime('%d.%m.%Y')};Kanzlei Weber und Partner;Rechnung {kanzlei.document_number};"
    f"{amount(open_items[kanzlei.document_number].amount_cents)}\n",
    encoding="utf-8",
)

# --- Rundgang -------------------------------------------------------------------------------

pump(2.0)
desktop("00_start")
pruefe("00_hauptfenster", window)

go("Übersicht")
seite("01_uebersicht", 2.0)
panel = window.work_start_panel
if panel.today_contacts_table.rowCount():
    panel.today_contacts_table.selectRow(0)
    pump(0.3)
    modal("02_dialog_anruf_erledigt", panel.call_done)

go("Kunden")
seite("10_kunden")
window.open_customer_focus(customers["Bäckerei Sonnenschein"])
seite("11_kundenkarte", 2.5)
tabs = window.customer_folder_panel.customer_context_tabs
for index in range(1, tabs.count()):
    tabs.setCurrentIndex(index)
    seite(f"12_kundenkarte_reiter{index}", 0.8)
tabs.setCurrentIndex(0)
window.open_customer_focus(customers["Café am Markt"])
seite("13_kundenkarte_hinweis", 2.5)

go("Bestellungen")
window.open_order_list("alle")
seite("20_bestellliste")
window.open_new_order_for_customer(customers["Bäckerei Sonnenschein"])
seite("21_bestellung_erfassen", 2.5)
window.open_order_for_id(order_for("Gasthof Zur Linde", d(0)))
seite("22_bestellkarte", 1.5)

for title, opener in (("23_dialog_lieferschein_erstellen", window.open_delivery_note_for_order),
                      ("24_dialog_rechnung_erstellen", window.open_invoice_for_order)):
    try:
        opener(order_for("Gasthof Zur Linde", d(0)))
        pump(2.0)
        dialog = window.document_dialogs[-1]
        dialog_offen(title, dialog)
        dialog.close()
        pump(0.5)
    except Exception:  # noqa: BLE001
        FEHLER.append(f"{title}: {traceback.format_exc()}")

go("Lieferscheine")
window.show_delivery_note_list()
seite("30_lieferscheinliste", 1.5)
window.open_document_card(doc("Lieferschein", "Bäckerei Sonnenschein").id)
seite("31_lieferscheinkarte", 1.5)
window.open_return_for_order(order_for("Grundschule Am Bach", d(-10)))
seite("32_ruecklauf", 2.0)
go("Lieferscheine")
window.show_delivery_note_list()
pump(1.0)
import getraenkeladen_tool.ui.document_archive_panel as archive_module  # noqa: E402

archive_module.ask_date = lambda *args, **kwargs: d(-2)
modal("33_dialog_tagesabschluss", window.delivery_notes_panel.show_day_close)

go("Rechnungen")
window.show_invoice_list()
seite("40_rechnungen", 1.5)
window.open_document_card(doc("Rechnung", "Gasthof Zur Linde").id)
seite("41_rechnungskarte", 1.5)
modal("42_dialog_zahlung", window.invoice_card.record_payment)
window.open_document_card(doc("Rechnung", "Café am Markt").id)
seite("43_rechnungskarte_ueberweisung", 1.5)
modal("44_dialog_stornieren", window.invoice_card.cancel_invoice)
window.show_invoice_list()
pump(0.8)
report_panel = window.open_items_panel
report_panel.ask_bank_file = lambda: bank_csv
modal("45_dialog_kontoauszug", report_panel.import_bank_statement, delay=1500)
modal("46_dialog_zahlungserinnerung", report_panel.print_reminders, delay=1500)

go("Verwaltung")
window.open_management_home()
seite("50_verwaltung")
for key in ("Kunden", "Artikel", "Prüfpunkte", "Import", "Belegarchiv", "Firmendaten", "Datenpflege",
            "Auswertungen", "Einstellungen", "Sicherung", "Datenbank"):
    go("Verwaltung")
    window.open_management_section(key)
    safe = key.replace("ü", "ue").replace("ä", "ae")
    seite(f"51_verwaltung_{safe}", 1.8)
    if key == "Kunden":
        window.customer_panel.load_customer_by_id(customers["Hotel Bergblick"])
        seite("52_verwaltung_kunde_formular", 1.5)
    if key == "Artikel":
        window.product_panel.open_card(product_id)
        seite("53_verwaltung_artikelkarte", 1.5)
    if key == "Datenpflege":
        modal("54_dialog_pfandstufen", window.datenpflege_panel.choose_deposit_stages)

go("Übersicht")
modal("60_dialog_monatsabschluss", window.open_month_end)
from getraenkeladen_tool.ui.date_input import ask_date as echtes_ask_date  # noqa: E402

modal("61_dialog_tagesdruck_datum", lambda: echtes_ask_date(window, "Tagesdruck", "Lieferscheine vom"))

# --- Ergebnis -----------------------------------------------------------------------------

screen = app.primaryScreen()
info = {
    "skalierung": os.environ.get("QT_SCALE_FACTOR", "1"),
    "bildschirm": screen.geometry().getRect() if screen else None,
    "nutzbar": screen.availableGeometry().getRect() if screen else None,
    "pixelverhaeltnis": screen.devicePixelRatio() if screen else None,
    "hauptfenster": window.frameGeometry().getRect(),
    "seiten": SEITEN,
    "fehler": FEHLER,
    "befunde": BEFUNDE,
}
(OUT / "befunde.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
lines = [f"Skalierung {info['skalierung']}, Bildschirm {info['bildschirm']}, nutzbar {info['nutzbar']}",
         f"{len(BEFUNDE)} Befunde, {len(FEHLER)} Fehler im Rundgang", ""]
for befund in BEFUNDE:
    lines.append(f"[{befund['seite']}] {befund['art']}: {befund['element']} - {befund['detail']}")
lines.extend(["", *FEHLER])
(OUT / "befunde.txt").write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines[:3]))
window.close()
sys.exit(0)
