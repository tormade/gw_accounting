"""Screenshot-Pruefung aller Bereiche mit einer KOPIE der echten Datenbank.

Aufruf (aus dem Projektordner):
    QT_QPA_PLATFORM=offscreen PYTHONPATH=src .venv/bin/python scripts/screenshot_smoke.py

Die Originaldatenbank wird nie geoeffnet, nur kopiert. Die Bilder landen unter
tmp/screenshots/<datum>/ und zeigen jeden Hauptbereich und jede
Verwaltungsseite - zum schnellen Sichtpruefen nach Oberflaechen-Aenderungen.
"""

from datetime import datetime
from pathlib import Path
import shutil
import sys
import tempfile
import time

SOURCE_DB = Path.home() / ".getraenkeladen_tool" / "data" / "getraenkeladen.db"
OUTPUT_ROOT = Path("tmp") / "screenshots"


def main() -> int:
    from getraenkeladen_tool.app import create_app, create_runtime
    from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow

    work_dir = Path(tempfile.mkdtemp(prefix="gw-screenshots-"))
    (work_dir / "data").mkdir()
    if SOURCE_DB.exists():
        shutil.copy2(SOURCE_DB, work_dir / "data" / "getraenkeladen.db")
    else:
        print("Keine echte Datenbank gefunden - Screenshots mit leerer Datenbank.")

    output_dir = OUTPUT_ROOT / datetime.now().strftime("%Y-%m-%d_%H%M")
    output_dir.mkdir(parents=True, exist_ok=True)

    app = create_app()
    runtime = create_runtime(work_dir)
    window = MainWindow(session_factory=runtime.session_factory, config=runtime.config)
    window.resize(1440, 900)
    window.show()

    def pump(seconds: float = 1.5) -> None:
        # Kundenakte und Belege laden im Hintergrund - kurz warten.
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
            time.sleep(0.05)

    def shot(name: str) -> None:
        pump()
        window.grab().save(str(output_dir / f"{name}.png"))

    for index, tab in enumerate(MAIN_TABS):
        window.navigation.setCurrentRow(index)
        shot(f"{index}_{tab}")
    for section in ("Kunden", "Artikel", "Prüfpunkte", "Import", "Belegarchiv", "Firmendaten", "Einstellungen", "Datenbank"):
        window.navigation.setCurrentRow(MAIN_TABS.index("Verwaltung"))
        window.open_management_section(section)
        shot(f"Verwaltung_{section}")

    # Karten (Liste -> Karte): je ein Beispiel aus den echten Daten, falls vorhanden.
    from getraenkeladen_tool.models import Customer, Document, Order, Product

    session = runtime.session_factory()
    try:
        order = session.query(Order).filter(Order.status != "archiviert").first()
        invoice = session.query(Document).filter(Document.document_type == "Rechnung").first()
        delivery_note = session.query(Document).filter(Document.document_type == "Lieferschein").first()
        customer = session.query(Customer).filter(Customer.is_active == True).first()  # noqa: E712
        product = session.query(Product).filter(Product.is_active == True).first()  # noqa: E712
        ids = {
            "order": order.id if order else None,
            "invoice": invoice.id if invoice else None,
            "delivery_note": delivery_note.id if delivery_note else None,
            "customer": customer.id if customer else None,
            "product": product.id if product else None,
        }
    finally:
        session.close()
    if ids["order"]:
        window.open_order_for_id(ids["order"])
        shot("Karte_Bestellung")
        window.edit_order(ids["order"])
        shot("Bestellung_aendern")
    if ids["invoice"]:
        window.open_document_card(ids["invoice"])
        shot("Karte_Rechnung")
    if ids["delivery_note"]:
        window.open_document_card(ids["delivery_note"])
        shot("Karte_Lieferschein")
    if ids["customer"]:
        window.open_customer_focus(ids["customer"])
        shot("Karte_Kunde")
    if ids["product"]:
        window.navigation.setCurrentRow(MAIN_TABS.index("Verwaltung"))
        window.open_management_section("Artikel")
        window.product_panel.open_card(ids["product"])
        shot("Karte_Artikel")

    print(f"Screenshots: {output_dir.resolve()}")
    shutil.rmtree(work_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
