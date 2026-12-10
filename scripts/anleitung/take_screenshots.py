"""Bildschirmfotos fuer die Anleitung aus der Demo-Datenbank.

Startet das Programm unsichtbar (offscreen) auf der Demo-Datenbank aus
seed_demo.py, klickt sich durch alle Bereiche und Dialoge und speichert je ein
Bild. Zu jedem Bild merkt sich meta.json die Lage der Knoepfe; daraus setzt
render_pdf.py die roten Markierungen. Zusaetzlich werden einige Belege
(Rechnung, Druckfassung, Ladeliste, Zahlungserinnerung) als Bild gerendert.

Aufruf (meist ueber build_manual.py): take_screenshots.py <demo-arbeitsordner> <bildordner>
Oeffnet keine Dateien im System (open_in_file_manager wird ersetzt).
"""

from datetime import date, timedelta
import json
import os
from pathlib import Path
import shutil
import sys
import time

WORK = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
if OUT.exists():
    shutil.rmtree(OUT)
OUT.mkdir(parents=True)
os.chdir(WORK)

from PySide6.QtCore import QRect, QSize, QTimer, Qt  # noqa: E402
from PySide6.QtGui import QDesktopServices, QImage, QPainter, QColor  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QScrollArea, QTabBar, QWidget  # noqa: E402

import getraenkeladen_tool.ui.components.screen_fit as screen_fit_module  # noqa: E402
import getraenkeladen_tool.ui.main_window as main_window_module  # noqa: E402
from getraenkeladen_tool.app import activate_storage_root, create_app, create_runtime  # noqa: E402

# Im Offscreen-Modus meldet Qt standardmaessig nur 800x600 physische Pixel (bei 2x-Skalierung
# 400x300 logisch), wodurch MainWindow._fit_frame_to_screen und screen_fit alle Fenster und
# Dialoge zusammenschieben wuerden. Fuer die Anleitung simulieren wir einen echten Desktop.
VIRTUAL_SCREEN = QRect(0, 0, 1440, 960)
main_window_module._available_screen_geometry = lambda: VIRTUAL_SCREEN
screen_fit_module.available_geometry = lambda _widget=None: VIRTUAL_SCREEN

OPENED: list[str] = []


def _fake_open(path) -> bool:
    OPENED.append(str(path))
    return True


import getraenkeladen_tool.ui.file_open as file_open  # noqa: E402

file_open.open_in_file_manager = _fake_open
QDesktopServices.openUrl = staticmethod(lambda url: OPENED.append(url.toLocalFile()) or True)

from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow  # noqa: E402

for name, module in list(sys.modules.items()):
    if name.startswith("getraenkeladen_tool") and hasattr(module, "open_in_file_manager"):
        module.open_in_file_manager = _fake_open

from getraenkeladen_tool.models import Customer, Document, Order, OpenItem  # noqa: E402

app = create_app()
runtime = create_runtime(WORK)
activate_storage_root(runtime.session_factory)
window = MainWindow(session_factory=runtime.session_factory, config=runtime.config)
window.show()
window.resize(1440, 900)
TODAY = date.today()
META: dict[str, dict] = {}


def pump(seconds: float = 1.2) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.03)


def _buttons(root: QWidget) -> list[dict]:
    found = []
    for button in root.findChildren(QPushButton):
        if not button.isVisibleTo(root) or not button.text().strip():
            continue
        top_left = button.mapTo(root, button.rect().topLeft())
        found.append({"text": button.text().replace("&&", "&"), "x": top_left.x(), "y": top_left.y(),
                      "w": button.width(), "h": button.height(), "enabled": button.isEnabled()})
    for bar in root.findChildren(QTabBar):
        if not bar.isVisibleTo(root):
            continue
        for index in range(bar.count()):
            rect = bar.tabRect(index)
            top_left = bar.mapTo(root, rect.topLeft())
            found.append({"text": "TAB:" + bar.tabText(index), "x": top_left.x(), "y": top_left.y(),
                          "w": rect.width(), "h": rect.height(), "enabled": True})
    return found


def save(name: str, widget: QWidget) -> None:
    # Demo-Pfade im Bild wie auf dem Buero-PC zeigen.
    from PySide6.QtWidgets import QLabel

    for label in widget.findChildren(QLabel):
        text = label.text()
        if str(WORK) in text:
            label.setText(text.replace(str(WORK) + "/data/", "C:\\Getraenke\\data\\").replace(str(WORK), "C:\\Getraenke"))
    pump(0.2)
    pixmap = widget.grab()
    pixmap.save(str(OUT / f"{name}.png"))
    META[name] = {"w": widget.width(), "h": widget.height(), "buttons": _buttons(widget)}


def window_shot(name: str, seconds: float = 1.2) -> None:
    pump(seconds)
    save(name, window)


def content_shot(name: str, seconds: float = 1.2) -> None:
    """Nur der Inhaltsbereich (ohne Seitenleiste), in voller Laenge."""
    pump(seconds)
    page = window.pages.currentWidget()
    inner = page.widget() if isinstance(page, QScrollArea) else page
    # Seiten mit eigenem innerem Rollbereich (Bestellung erfassen, Einstellungen) fuer
    # das Bildschirmfoto vollstaendig ausklappen, damit keine halbe Seite im PDF landet.
    expanded: list[tuple[QScrollArea, int]] = []
    for area in inner.findChildren(QScrollArea):
        if area.isVisibleTo(inner) and area.widget() is not None:
            content_h = area.widget().sizeHint().height()
            if content_h > area.viewport().height():
                expanded.append((area, area.minimumHeight()))
                area.setMinimumHeight(content_h + 12)
    if expanded:
        pump(0.3)
        inner.adjustSize()
        pump(0.2)
    try:
        save(name, inner)
    finally:
        for area, old_min in expanded:
            area.setMinimumHeight(old_min)
        if expanded:
            pump(0.1)


def modal_shot(name: str, trigger, setup=None, delay: int = 900) -> None:
    """Modalen Dialog fotografieren und wieder schliessen."""
    def capture() -> None:
        dialog = QApplication.activeModalWidget()
        if dialog is None:
            candidates = [w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()]
            dialog = candidates[-1] if candidates else None
        if dialog is None:
            print("kein Dialog fuer", name)
            return
        if setup is not None:
            setup(dialog)
        pump(0.5)
        save(name, dialog)
        dialog.reject()

    QTimer.singleShot(delay, capture)
    trigger()
    pump(0.6)


def widen(dialog) -> None:
    dialog.setMinimumWidth(760)
    dialog.adjustSize()


def go(tab: str) -> None:
    window.navigation.setCurrentRow(MAIN_TABS.index(tab))
    pump(0.8)


session = runtime.session_factory()
customers = {c.name: c.id for c in session.query(Customer)}
orders = {o.order_number: o for o in session.query(Order)}
documents = list(session.query(Document))


def order_for(customer: str, delivery: str) -> int:
    return next(o.id for o in orders.values() if o.customer_id == customers[customer] and o.delivery_date == delivery)


def doc(doc_type: str, customer: str, newest: bool = True) -> Document:
    items = [d for d in documents if d.document_type == doc_type and d.customer_id == customers[customer]]
    items.sort(key=lambda d: d.id)
    return items[-1] if newest else items[0]


def d(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


# Kontoauszug fuer den Dialog: exakt, Skonto, vermutlich (ohne Nummer)
items = {i.document_number: i for i in session.query(OpenItem)}
kanzlei = doc("Rechnung", "Kanzlei Weber & Partner")
rosa = doc("Rechnung", "Blumen Rosa")
cafe = doc("Rechnung", "Café am Markt")
bank_csv = WORK / "Kontoauszug_Beispiel.csv"
yesterday = (TODAY - timedelta(days=1)).strftime("%d.%m.%Y")


def amount(cents: int) -> str:
    return f"{cents / 100:.2f}".replace(".", ",")


bank_csv.write_text(
    "Buchungstag;Name Zahlungsbeteiligter;Verwendungszweck;Betrag\n"
    f"{yesterday};Kanzlei Weber und Partner;Rechnung {kanzlei.document_number};{amount(items[kanzlei.document_number].amount_cents)}\n"
    f"{yesterday};Blumen Rosa;{rosa.document_number} abzgl. 2% Skonto;{amount(round(items[rosa.document_number].amount_cents * 0.98))}\n"
    f"{yesterday};Cafe am Markt;Getraenke September;{amount(items[cafe.document_number].amount_cents)}\n"
    f"{yesterday};Stadtwerke;Abschlag Strom;-120,00\n",
    encoding="utf-8",
)
session.close()

# 1) Uebersicht mit Seitenleiste
go("Übersicht")
window_shot("01_uebersicht_fenster", 2.0)
content_shot("02_uebersicht")

# Anruf erledigt
panel = window.work_start_panel
panel.today_contacts_table.selectRow(0)
pump(0.3)
modal_shot("03_anruf_erledigt", panel.call_done, setup=widen)

# 2) Kunden
go("Kunden")
content_shot("10_kunden_leer")
window.open_customer_focus(customers["Bäckerei Sonnenschein"])
content_shot("11_kundenkarte", 2.5)
tabs = window.customer_folder_panel.customer_context_tabs
for index, name in ((1, "12_kunde_bestellungen"), (2, "13_kunde_dateien"), (3, "14_kunde_kontakte")):
    tabs.setCurrentIndex(index)
    content_shot(name, 0.8)
tabs.setCurrentIndex(0)
window.open_customer_focus(customers["Café am Markt"])
content_shot("15_kundenkarte_cafe", 2.5)

# Kundensuche mit Treffern
go("Kunden")
window.customer_folder_panel.customer_select.search_input.setText("frei")
content_shot("16_kundensuche", 1.0)

# 3) Bestellungen
go("Bestellungen")
window.open_order_list("alle")
content_shot("20_bestellliste")
window.open_new_order_for_customer(customers["Bäckerei Sonnenschein"])
content_shot("21_bestellung_erfassen", 2.5)
window.open_new_order_for_customer(customers["Café am Markt"])
content_shot("22_bestellung_hinweis", 2.5)
# Bestellkarte
window.open_order_for_id(order_for("Gasthof Zur Linde", d(0)))
content_shot("23_bestellkarte", 1.5)
window.open_order_for_id(order_for("Bäckerei Sonnenschein", d(-11)))
content_shot("24_bestellkarte_berechnet", 1.5)

# Lieferschein-Dialog (nicht modal)
window.open_delivery_note_for_order(order_for("Gasthof Zur Linde", d(0)))
pump(2.0)
dialog = window.document_dialogs[-1]
save("25_lieferschein_dialog", dialog)
dialog.close()
pump(0.5)

# 4) Lieferscheine
go("Lieferscheine")
window.show_delivery_note_list()
content_shot("30_lieferscheinliste", 1.5)
window.open_document_card(doc("Lieferschein", "Bäckerei Sonnenschein").id)
content_shot("31_lieferscheinkarte", 1.5)
# Ruecklauf abrechnen
window.open_return_for_order(order_for("Grundschule Am Bach", d(-10)))
content_shot("32_ruecklauf", 2.0)
# Tagesabschluss
go("Lieferscheine")
window.show_delivery_note_list()
pump(1.0)
import getraenkeladen_tool.ui.document_archive_panel as archive_module  # noqa: E402

archive_module.ask_date = lambda *args, **kwargs: d(-2)
modal_shot("33_tagesabschluss", window.delivery_notes_panel.show_day_close)
# Wie geliefert abrechnen: offene Ruecklaeufe markieren
dn_panel = window.delivery_notes_panel
filter_index = dn_panel.document_filter.findData("return_open")
dn_panel.document_filter.setCurrentIndex(filter_index)
pump(0.8)
table = dn_panel.document_table
table.clearSelection()
from PySide6.QtCore import QItemSelectionModel  # noqa: E402

for row in range(table.rowCount()):
    if not table.isRowHidden(row):
        table.selectionModel().select(table.model().index(row, 0),
                                      QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
pump(0.5)
content_shot("34_lieferscheine_ruecklauf_offen", 0.8)
modal_shot("35_wie_geliefert", dn_panel.bill_returns_as_delivered)
dn_panel.document_filter.setCurrentIndex(0)

# 5) Rechnungen
go("Rechnungen")
window.show_invoice_list()
content_shot("40_rechnungen", 1.5)
window.open_document_card(doc("Rechnung", "Gasthof Zur Linde").id)
content_shot("41_rechnungskarte", 1.5)
card = window.invoice_card
modal_shot("42_zahlung_erfassen", card.record_payment)
window.open_document_card(doc("Rechnung", "Café am Markt").id)
content_shot("43_rechnungskarte_ueberweisung", 1.5)
modal_shot("44_stornieren", card.cancel_invoice, setup=widen)
window.open_document_card(doc("Gutschrift", "Autohaus Sommer").id)
content_shot("45_gutschrift", 1.5)
window.show_invoice_list()
pump(0.8)
report = window.open_items_panel
report.ask_bank_file = lambda: bank_csv
modal_shot("46_kontoauszug", report.import_bank_statement, delay=1500)
modal_shot("47_zahlungserinnerung", report.print_reminders, delay=1500)

# 6) Verwaltung
go("Verwaltung")
window.open_management_home()
content_shot("50_verwaltung")
for key, name in (("Kunden", "51_v_kunden"), ("Artikel", "53_v_artikel"), ("Prüfpunkte", "55_v_pruefpunkte"),
                  ("Import", "56_v_import"), ("Belegarchiv", "57_v_belegarchiv"), ("Firmendaten", "58_v_firmendaten"),
                  ("Datenpflege", "59_v_datenpflege"), ("Auswertungen", "60_v_auswertungen"),
                  ("Einstellungen", "61_v_einstellungen"), ("Datenbank", "62_v_datenbank"),
                  ("Sicherung", "63_v_sicherung")):
    go("Verwaltung")
    window.open_management_section(key)
    content_shot(name, 1.8)
    if key == "Kunden":
        window.customer_panel.load_customer_by_id(customers["Hotel Bergblick"])
        content_shot("52_v_kunde_formular", 1.5)
    if key == "Artikel":
        session = runtime.session_factory()
        from getraenkeladen_tool.models import Product  # noqa: E402

        product_id = session.query(Product).filter(Product.name == "Cola-Mix 20x0,5").one().id
        session.close()
        window.product_panel.open_card(product_id)
        content_shot("54_v_artikelkarte", 1.5)
    if key == "Prüfpunkte":
        table = window.checklist_panel.findChildren(type(dn_panel.document_table))
        for t in table:
            if t.rowCount():
                t.selectRow(0)
        content_shot("55_v_pruefpunkte", 1.0)

# Monatsabschluss
go("Übersicht")
modal_shot("63_monatsabschluss", window.open_month_end)


# Druck der heutigen Lieferscheine (erzeugt Tagesdruck-PDF)
go("Übersicht")
before = len(OPENED)
window.work_start_panel.print_today()
pump(2.0)
print("geoeffnet:", OPENED[before:])

# Belege als Bild (PDF-Seiten)
from PySide6.QtPdf import QPdfDocument  # noqa: E402


def render_pdf(path, name: str, page: int = 0) -> None:
    pdf = QPdfDocument()
    pdf.load(str(path))
    size = pdf.pagePointSize(page)
    image = pdf.render(page, QSize(int(size.width() * 2.6), int(size.height() * 2.6)))
    canvas = QImage(image.size(), QImage.Format.Format_RGB32)
    canvas.fill(QColor("white"))
    painter = QPainter(canvas)
    painter.drawImage(0, 0, image)
    painter.end()
    canvas.save(str(OUT / f"{name}.png"))
    print("pdf", name, pdf.pageCount())


session = runtime.session_factory()
cafe_invoice = session.get(Document, cafe.id)
ls_today = doc("Lieferschein", "Bäckerei Sonnenschein")
ls_doc = session.get(Document, ls_today.id)
paths = {"rechnung": cafe_invoice.pdf_path, "lieferschein": ls_doc.pdf_path}
session.close()
for key, rel in paths.items():
    render_pdf(WORK / rel if not Path(rel).is_absolute() else rel, f"70_pdf_{key}")
tagesdruck = [p for p in OPENED if "Tagesdruck" in p][-1]
render_pdf(WORK / tagesdruck, "72_pdf_ladeliste")
# Druckfassung (ohne Briefbogen)
window.open_document_card(cafe.id)
pump(1.0)
before = len(OPENED)
window.invoice_card.print_document()
pump(1.5)
printed = OPENED[before:]
if printed:
    target = Path(printed[-1])
    render_pdf(target if target.is_absolute() else WORK / target, "71_pdf_druckfassung")
# Zahlungserinnerung
window.show_invoice_list()
pump(0.8)
report.confirm_reminders = lambda rows: True
before = len(OPENED)
report.print_reminders()
pump(1.5)
reminder = OPENED[before:]
if reminder:
    target = Path(reminder[-1])
    render_pdf(target if target.is_absolute() else WORK / target, "73_pdf_erinnerung")

(OUT / "meta.json").write_text(json.dumps(META, indent=1, ensure_ascii=False), encoding="utf-8")
(OUT / "opened.json").write_text(json.dumps(OPENED, indent=1, ensure_ascii=False), encoding="utf-8")
print("fertig", len(META), "Bilder")
