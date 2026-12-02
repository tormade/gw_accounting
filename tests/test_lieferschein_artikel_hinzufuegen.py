"""Weitere Artikel beim Lieferschein aus einer Bestellung (Rueckmeldung 02.12.2026).

Beim Erstellen des Lieferscheins fehlte ein Weg, einen Artikel nachzutragen, der in
der Bestellung nicht stand. Der neue Artikel kommt aus dem Artikelstamm: Preis,
Pfand, Steuersatz und Artikelverknuepfung wie in der Bestellerfassung.
"""

import os

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import bootstrap_database, create_session_factory
from getraenkeladen_tool.schemas import ProductCreate
from getraenkeladen_tool.services.product_service import create_product


def _panel(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    session_factory = create_session_factory(config)
    session = session_factory()
    milch = create_product(
        session,
        ProductCreate(name="H-Milch 12x1l", unit="Kiste", standard_price_cents=1490, default_deposit_cents=150, vat_rate_percent=7.0),
    )
    create_product(session, ProductCreate(name="Spezi 20x0,5", unit="Kiste", standard_price_cents=2190, default_deposit_cents=450))
    milch_id = milch.id
    panel = DeliveryNotePanel(session_factory=session_factory)
    # Beim Auswaehlen einer Bestellung laedt das Panel die Artikel in derselben Sitzung.
    panel._load_products(session)
    session.close()
    return panel, milch_id


def test_artikel_aus_dem_stamm_nachtragen(tmp_path):
    panel, milch_id = _panel(tmp_path)
    panel._append_line("Adelh. naturell 12x0,75", 6, 925, 330)

    panel.add_product_select.select_value(milch_id)
    panel.add_selected_product()

    items = panel._line_items_from_table()
    assert len(items) == 2
    neu = items[1]
    assert (neu.name, neu.quantity, neu.unit_price_cents, neu.deposit_cents) == ("H-Milch 12x1l", 1, 1490, 150)
    assert neu.vat_rate_percent == 7.0
    assert neu.product_id == milch_id
    # Suche ist wieder frei fuer den naechsten Artikel.
    assert panel.add_product_select.current_value() is None


def test_ohne_auswahl_passiert_nichts(tmp_path):
    panel, _ = _panel(tmp_path)

    panel.add_selected_product()

    assert panel.lines_table.rowCount() == 0
    assert "Artikel" in panel.status_label.text()


def test_artikelsuche_kennt_alle_aktiven_artikel(tmp_path):
    panel, _ = _panel(tmp_path)

    labels = {item.label for item in panel.add_product_select._items}
    assert labels == {"H-Milch 12x1l", "Spezi 20x0,5"}
