"""Fehlerprotokoll und globaler Fehlerfaenger (Gesamtpruefung F7, Odoo O13)."""

import logging
import sys

from getraenkeladen_tool.services.log_service import (
    LOGGER_NAME,
    configure_logging,
    install_exception_hook,
)


def _flush():
    for handler in logging.getLogger(LOGGER_NAME).handlers:
        handler.flush()


def test_configure_logging_writes_into_the_data_folder(tmp_path):
    log_file = configure_logging(tmp_path / "logs")
    logging.getLogger(f"{LOGGER_NAME}.test").info("Programm gestartet")
    _flush()
    assert log_file == tmp_path / "logs" / "programm.log"
    assert "Programm gestartet" in log_file.read_text(encoding="utf-8")


def test_unhandled_errors_are_logged_and_shown(tmp_path, monkeypatch):
    log_file = configure_logging(tmp_path / "logs")
    import threading

    shown = []
    previous_hook = sys.excepthook
    previous_thread_hook = threading.excepthook
    try:
        install_exception_hook(lambda message: shown.append(message))
        try:
            raise RuntimeError("Testfehler im Knopf")
        except RuntimeError:
            sys.excepthook(*sys.exc_info())
    finally:
        sys.excepthook = previous_hook
        threading.excepthook = previous_thread_hook
    _flush()
    text = log_file.read_text(encoding="utf-8")
    assert "Testfehler im Knopf" in text
    assert "Traceback" in text
    assert shown and str(log_file) in shown[0]


def test_deleting_a_document_is_logged(session, tmp_path):
    from getraenkeladen_tool.schemas import CustomerCreate, DocumentCreate, DocumentLineItem
    from getraenkeladen_tool.services.customer_service import create_customer
    from getraenkeladen_tool.services.data_admin_service import delete_document
    from getraenkeladen_tool.services.document_service import create_document

    log_file = configure_logging(tmp_path / "logs")
    customer = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord")))
    invoice = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-77",
            delivery_date="2026-10-01",
            line_items=[DocumentLineItem(name="Wasser", quantity=2, unit_price_cents=1000)],
        ),
        assets={"excel"},
    )
    delete_document(session, invoice.id)
    _flush()
    text = log_file.read_text(encoding="utf-8")
    assert "gelöscht" in text and "Rechnung RE-77" in text and "20,00" in text
