"""DATEV-Ordner: einstellbar, nur Rechnungen/Gutschriften, nie blockierend.

Wunsch 2026-11-04: Alle Rechnungen sollen zusaetzlich in einem Ordner landen, aus
dem die Buchhaltung nach DATEV exportiert. Der Ordner wird unter Einstellungen
gewaehlt (z. B. auf der NAS); Lieferscheine gehoeren nicht hinein.
"""

import os
from pathlib import Path

from getraenkeladen_tool.models import Customer
from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.belegausgabe_service import beleg_ausgeben, datev_ordner_auffuellen
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.settings_service import get_datev_folder, set_datev_folder


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _customer(session, tmp_path):
    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True,
                        payment_method="Überweisung", address="Marktplatz 4, 85354 Freising")
    session.add(customer)
    session.commit()
    return customer


def _document(session, customer, document_type, number, datev=None, assets=frozenset({"pdf"})):
    return create_document(
        session,
        DocumentCreate(customer_id=customer.id, document_type=document_type, document_number=number,
                       document_date="2026-10-11", delivery_date="2026-10-09",
                       line_items=[DocumentLineItem(name="Wasser", quantity=2, unit_price_cents=1000)]),
        assets=set(assets),
        datev_upload_dir=datev,
    )


def test_datev_folder_setting_round_trip(session, tmp_path):
    assert get_datev_folder(session) is None
    set_datev_folder(session, tmp_path / "DATEV")
    assert get_datev_folder(session) == tmp_path / "DATEV"
    set_datev_folder(session, None)
    assert get_datev_folder(session) is None


def test_backfill_copies_only_invoices_and_credit_notes_by_month(session, tmp_path):
    customer = _customer(session, tmp_path)
    invoice = _document(session, customer, "Rechnung", "RE-1")
    note = _document(session, customer, "Lieferschein", "LS-1")
    assert Path(note.pdf_path).exists()
    target = tmp_path / "NAS" / "DATEV"

    result = datev_ordner_auffuellen(session, target)

    copied = sorted(path.relative_to(target).as_posix() for path in target.rglob("*.pdf"))
    assert copied == [f"2026-10/{Path(invoice.pdf_path).name}"]
    assert result.kopiert == 1 and result.schon_da == 0
    session.refresh(invoice)
    assert Path(invoice.datev_export_path).parent == target / "2026-10"

    # Zweiter Lauf: nichts doppelt, nichts ueberschrieben.
    again = datev_ordner_auffuellen(session, target)
    assert again.kopiert == 0 and again.schon_da == 1


def test_unreachable_datev_folder_does_not_block_the_invoice(session, tmp_path):
    customer = _customer(session, tmp_path)
    blocked = tmp_path / "keine-nas"
    blocked.write_text("Datei statt Ordner - wie ein nicht erreichbares Laufwerk", encoding="utf-8")

    invoice = _document(session, customer, "Rechnung", "RE-2", datev=blocked)

    assert Path(invoice.pdf_path).exists()
    assert invoice.datev_export_path is None


def test_pdf_on_demand_uses_tolerant_copy(session, tmp_path):
    customer = _customer(session, tmp_path)
    invoice = _document(session, customer, "Rechnung", "RE-3", assets=frozenset())
    blocked = tmp_path / "keine-nas"
    blocked.write_text("x", encoding="utf-8")

    beleg_ausgeben(session, invoice.id, "pdf", datev_upload_dir=blocked)

    session.refresh(invoice)
    assert Path(invoice.pdf_path).exists()
    assert invoice.datev_export_path is None


def test_settings_change_reaches_every_invoice_creator(tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.app import create_runtime
    from getraenkeladen_tool.ui.main_window import MainWindow

    runtime = create_runtime(tmp_path)
    window = MainWindow(session_factory=runtime.session_factory, config=runtime.config)
    settings = window.program_settings_panel
    settings.refresh()
    # Ohne Auswahl: Standardordner neben der Datenbank, wie bisher.
    assert window.invoice_card.datev_upload_dir == tmp_path / "datev_upload"
    assert "(Standard)" in settings.datev_folder_label.text()

    chosen = tmp_path / "NAS" / "DATEV"
    monkeypatch.setattr(
        "getraenkeladen_tool.ui.program_settings_panel.QFileDialog.getExistingDirectory",
        lambda *_args, **_kwargs: str(chosen),
    )
    asked = []
    monkeypatch.setattr(settings, "ask_fill_datev_folder", lambda: asked.append(True) or False)
    settings.choose_datev_folder()
    settings.save()

    assert asked == [True]
    for panel in (window.invoice_panel, window.open_items_panel, window.invoice_card,
                  window.delivery_notes_panel, window.return_invoice_panel):
        assert panel.datev_upload_dir == chosen
    assert window.datev_upload_dir() == chosen
    window.close()
