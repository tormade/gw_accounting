"""Festgeschrieben bis: Rechnungen und Gutschriften bis zu einem Datum sind unveraenderlich.

Odoo (fiscalyear_lock_date) und Dolibarr (Abschluss eines Zeitraums) sperren
abgeschlossene Zeitraeume; danach wird nur noch storniert, nicht geloescht (GoBD).
Ohne Datum gilt wie bisher die Loeschregel E1 (loeschen mit Hinweis).
"""

import os

import pytest

from getraenkeladen_tool.kern.regeln.festschreibung import ist_festgeschrieben
from getraenkeladen_tool.models import Customer, Document
from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services import data_admin_service
from getraenkeladen_tool.services.data_admin_service import LockedDocumentError
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.settings_service import get_lock_date, set_lock_date


def test_kernregel():
    assert ist_festgeschrieben("Rechnung", "2026-09-30", "2026-09-30")
    assert ist_festgeschrieben("Gutschrift", "2026-09-01", "2026-09-30")
    assert not ist_festgeschrieben("Rechnung", "2026-10-01", "2026-09-30")
    assert not ist_festgeschrieben("Lieferschein", "2026-09-01", "2026-09-30")
    assert not ist_festgeschrieben("Rechnung", "2026-09-01", None)
    assert not ist_festgeschrieben("Rechnung", None, "2026-09-30")


def _document(session, tmp_path, document_type, number, document_date):
    customer = session.query(Customer).first()
    if customer is None:
        customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True)
        session.add(customer)
        session.commit()
    return create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type=document_type,
            document_number=number,
            delivery_date=document_date,
            document_date=document_date,
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
        assets=set(),
    )


def test_lock_date_setting_roundtrip(session):
    assert get_lock_date(session) is None
    set_lock_date(session, "2026-09-30")
    assert get_lock_date(session) == "2026-09-30"
    set_lock_date(session, None)
    assert get_lock_date(session) is None


def test_locked_invoice_cannot_be_deleted_but_newer_one_can(session, tmp_path):
    old = _document(session, tmp_path, "Rechnung", "RE-9", "2026-09-15")
    new = _document(session, tmp_path, "Rechnung", "RE-10", "2026-10-02")
    delivery_note = _document(session, tmp_path, "Lieferschein", "LS-9", "2026-09-15")
    set_lock_date(session, "2026-09-30")

    with pytest.raises(LockedDocumentError, match="RE-9.*festgeschrieben.*stornieren"):
        data_admin_service.delete_document(session, old.id)
    assert data_admin_service.delete_document(session, new.id)
    assert data_admin_service.delete_document(session, delivery_note.id)
    assert session.get(Document, old.id) is not None
    assert data_admin_service.locked_document_numbers(session, document_id=old.id) == ["RE-9"]


def test_resets_refuse_while_locked_invoices_exist(session, tmp_path):
    _document(session, tmp_path, "Rechnung", "RE-9", "2026-09-15")
    set_lock_date(session, "2026-09-30")
    with pytest.raises(LockedDocumentError):
        data_admin_service.reset_transactional_data(session)
    with pytest.raises(LockedDocumentError):
        data_admin_service.reset_all_data(session)
    assert session.query(Document).count() == 1
    set_lock_date(session, None)
    data_admin_service.reset_transactional_data(session)
    assert session.query(Document).count() == 0


def test_settings_panel_sets_and_clears_the_lock_date(session):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.program_settings_panel import ProgramSettingsPanel

    panel = ProgramSettingsPanel(session_factory=lambda: session)
    panel.refresh()
    assert not panel.lock_enabled_box.isChecked() and not panel.lock_date.isEnabled()
    panel.lock_enabled_box.setChecked(True)
    panel.lock_date.set_iso_date("2026-09-30")
    panel.save()
    assert get_lock_date(session) == "2026-09-30"
    panel.lock_enabled_box.setChecked(False)
    panel.save()
    assert get_lock_date(session) is None


def test_admin_panel_explains_locked_invoice_instead_of_offering_delete(session, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    invoice = _document(session, tmp_path, "Rechnung", "RE-9", "2026-09-15")
    invoice_id = invoice.id
    set_lock_date(session, "2026-09-30")
    panel = DataAdminPanel(session_factory=lambda: session)
    panel.refresh()
    panel.document_table.selectRow(0)
    asked = []
    monkeypatch.setattr(panel, "ask_cancel_locked", lambda numbers: asked.append(numbers) or False)
    monkeypatch.setattr(panel, "ask_cancel_instead", lambda: pytest.fail("Trotzdem-löschen darf nicht angeboten werden"))

    panel.delete_selected_document()

    assert asked == [["RE-9"]]
    session.expire_all()
    assert session.get(Document, invoice_id) is not None
