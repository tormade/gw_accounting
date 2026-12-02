"""Tagesdruck: alle Lieferscheine eines Tages in einem PDF, davor die Ladeliste.

Odoo: stock_picking_batch fasst die Lieferungen einer Tour zusammen und summiert je
Artikel; Dolibarr: markierte Belege zu einem PDF zusammenfuegen (builddoc).
"""

from pathlib import Path

from pypdf import PdfReader

from getraenkeladen_tool.models import Customer
from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.daily_print_service import build_daily_print, loading_list
from getraenkeladen_tool.services.document_service import create_document


def _delivery_note(session, customer, number, slot, lines, date="2026-10-16"):
    return create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Lieferschein",
            document_number=number,
            delivery_date=date,
            delivery_slot=slot,
            line_items=[DocumentLineItem(name=name, quantity=qty, unit_price_cents=1000) for name, qty in lines],
        ),
        assets=set(),
    )


def _customers(session, tmp_path):
    first = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), address="Marktplatz 4, 85354 Freising", is_active=True)
    second = Customer(name="Bäckerei Süd", folder_path=str(tmp_path / "Kunden" / "Baeckerei"), address="Hauptstr. 1, 85356 Freising", is_active=True)
    session.add_all([first, second])
    session.commit()
    return first, second


def test_loading_list_sums_per_article(session, tmp_path):
    first, second = _customers(session, tmp_path)
    _delivery_note(session, first, "LS-1", "nachmittag", [("Wasser 12x0,7", 3), ("Cola 24x0,33", 1), ("Leer", 0)])
    _delivery_note(session, second, "LS-2", "vormittag", [("Wasser 12x0,7", 2)])
    _delivery_note(session, second, "LS-3", None, [("Wasser 12x0,7", 9)], date="2026-10-17")

    assert loading_list(session, "2026-10-16") == [("Cola 24x0,33", 1), ("Wasser 12x0,7", 5)]


def test_daily_print_merges_loading_list_and_delivery_notes(session, tmp_path):
    first, second = _customers(session, tmp_path)
    _delivery_note(session, first, "LS-1", "nachmittag", [("Wasser 12x0,7", 3)])
    _delivery_note(session, second, "LS-2", "vormittag", [("Wasser 12x0,7", 2)])

    path = build_daily_print(session, "2026-10-16", tmp_path / "Tagesdruck")

    assert path.exists() and path.name == "Tagesdruck_2026-10-16.pdf"
    with PdfReader(path) as reader:
        assert len(reader.pages) == 3
        first_page = reader.pages[0].extract_text()
        stops_order = [reader.pages[1].extract_text(), reader.pages[2].extract_text()]
    assert "Ladeliste" in first_page and "16.10.2026" in first_page
    assert "Wasser 12x0,7" in first_page and "5" in first_page
    # Vormittag vor Nachmittag - Reihenfolge wie die Tour
    assert first_page.index("Bäckerei Süd") < first_page.index("Cafe Nord")
    assert "LS-2" in stops_order[0] and "LS-1" in stops_order[1]


def test_daily_print_without_delivery_notes_says_so(session, tmp_path):
    import pytest

    with pytest.raises(ValueError, match="keine Lieferscheine"):
        build_daily_print(session, "2026-10-16", tmp_path / "Tagesdruck")


def test_delivery_note_list_prints_the_day(session, tmp_path, monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.document_archive_panel import DocumentArchivePanel

    first, _second = _customers(session, tmp_path)
    _delivery_note(session, first, "LS-1", "vormittag", [("Wasser 12x0,7", 3)])
    panel = DocumentArchivePanel(session_factory=lambda: session, document_type_filter="Lieferschein", page_title="Lieferscheine")
    panel.daily_print_dir = tmp_path / "Tagesdruck"
    opened = []
    monkeypatch.setattr(panel, "ask_print_date", lambda: "2026-10-16")
    monkeypatch.setattr(panel, "_open_url", lambda path, label: opened.append(Path(path)))

    panel.print_day()

    assert opened == [tmp_path / "Tagesdruck" / "Tagesdruck_2026-10-16.pdf"]
    assert opened[0].exists()


def test_overview_prints_today(session, tmp_path, monkeypatch):
    import os
    from datetime import date

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui import work_start_panel
    from getraenkeladen_tool.ui.work_start_panel import WorkStartPanel

    first, _second = _customers(session, tmp_path)
    _delivery_note(session, first, "LS-1", "vormittag", [("Wasser 12x0,7", 3)], date=date.today().isoformat())
    panel = WorkStartPanel(session_factory=lambda: session)
    panel.daily_print_dir = tmp_path / "Tagesdruck"
    opened = []
    monkeypatch.setattr(work_start_panel, "open_in_file_manager", lambda path: opened.append(Path(path)) or True)

    panel.print_today()

    assert opened and opened[0].name == f"Tagesdruck_{date.today().isoformat()}.pdf"


def test_tourliste_zeigt_gedruckten_und_internen_hinweis(session, tmp_path):
    """Fahrer brauchen beides: den Hinweis vom Lieferschein und die internen Lieferhinweise."""
    first, _second = _customers(session, tmp_path)
    first.delivery_notes = "Kellerabgang links"
    session.commit()
    create_document(
        session,
        DocumentCreate(
            customer_id=first.id,
            document_type="Lieferschein",
            document_number="LS-H1",
            delivery_date="2026-10-16",
            delivery_comment="Nur vormittags",
            line_items=[DocumentLineItem(name="Wasser 12x0,7", quantity=2, unit_price_cents=1000)],
        ),
        assets=set(),
    )

    path = build_daily_print(session, "2026-10-16", tmp_path / "Tagesdruck")
    text = "".join(PdfReader(path).pages[0].extract_text().split())  # Spalte bricht um
    assert "Nurvormittags" in text and "Kellerabganglinks" in text


def test_tourliste_nennt_gleichen_hinweis_nur_einmal(session, tmp_path):
    first, _second = _customers(session, tmp_path)
    first.delivery_notes = "Nur vormittags"
    session.commit()
    create_document(
        session,
        DocumentCreate(
            customer_id=first.id,
            document_type="Lieferschein",
            document_number="LS-H2",
            delivery_date="2026-10-16",
            delivery_comment="Nur vormittags",
            line_items=[DocumentLineItem(name="Wasser 12x0,7", quantity=2, unit_price_cents=1000)],
        ),
        assets=set(),
    )

    path = build_daily_print(session, "2026-10-16", tmp_path / "Tagesdruck")
    text = "".join(page.extract_text() for page in PdfReader(path).pages[:1])
    assert text.count("Nur vormittags") == 1
