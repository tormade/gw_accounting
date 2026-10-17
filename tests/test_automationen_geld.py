"""Automationen, Paket 3 "Geld und Sicherheit" (docs/verbesserungen-und-automationen-2026-10-17.md)."""

import os
import zipfile
from datetime import date, timedelta
from pathlib import Path

from pypdf import PdfReader

from getraenkeladen_tool.models import Customer, DocumentEvent, OpenItem, Payment
from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.erinnerung_service import erinnerungen_drucken, faellige_erinnerungen
from getraenkeladen_tool.services.kontoauszug_service import read_bank_csv, uebernehmen, zuordnen
from getraenkeladen_tool.services.pruef_service import heute_zu_klaeren, monatsabschluss_pruefungen, offener_monatsabschluss
from getraenkeladen_tool.services.settings_service import (
    LAST_BACKUP_SETTING_KEY,
    set_auto_backup_target,
    set_lock_date,
    set_setting,
)

VOLKSBANK_CSV = (
    "Bezeichnung Auftragskonto;IBAN Auftragskonto;BIC Auftragskonto;Bankname Auftragskonto;Buchungstag;Valutadatum;"
    "Name Zahlungsbeteiligter;IBAN Zahlungsbeteiligter;BIC (SWIFT-Code) Zahlungsbeteiligter;Buchungstext;Verwendungszweck;"
    "Betrag;Waehrung;Saldo nach Buchung;Bemerkung;Kategorie;Steuerrelevant;Glaeubiger ID;Mandatsreferenz\n"
    "Geschaeftskonto;DE71...;GENODEF1FSR;Freisinger Bank;16.10.2026;16.10.2026;Cafe Nord GmbH;DE02...;BYLADEM1;Gutschrift;"
    "Rechnung RE-20261001-1 vielen Dank;53,80;EUR;1.000,00;;;;;\n"
    "Geschaeftskonto;DE71...;GENODEF1FSR;Freisinger Bank;16.10.2026;16.10.2026;Baeckerei Sued;DE03...;BYLADEM1;Gutschrift;"
    "RE 20261001 2;97,02;EUR;1.097,02;;;;;\n"
    "Geschaeftskonto;DE71...;GENODEF1FSR;Freisinger Bank;16.10.2026;16.10.2026;Metzgerei Karl;DE04...;BYLADEM1;Gutschrift;"
    "Getraenke Oktober;120,00;EUR;1.217,02;;;;;\n"
    "Geschaeftskonto;DE71...;GENODEF1FSR;Freisinger Bank;16.10.2026;16.10.2026;Stadtwerke;DE05...;BYLADEM1;Lastschrift;"
    "Strom;-250,00;EUR;967,02;;;;;\n"
)


def _invoice(session, customer, number, cents, day="2026-10-01"):
    return create_document(
        session,
        DocumentCreate(customer_id=customer.id, document_type="Rechnung", document_number=number, delivery_date=day,
                       document_date=day, line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=cents)]),
        assets=set(),
    )


def _customer(session, name, payment="Überweisung", **fields):
    customer = Customer(name=name, folder_path=f"Kunden/{name}", is_active=True, payment_method=payment,
                        address="Hauptstr. 1, 85406 Zolling", **fields)
    session.add(customer)
    session.commit()
    return customer


# --- Kontoauszug --------------------------------------------------------------------------


def test_bank_csv_is_read_with_german_format(tmp_path):
    path = tmp_path / "Umsaetze.csv"
    path.write_bytes(VOLKSBANK_CSV.encode("cp1252"))
    rows = read_bank_csv(path)
    assert [(row.booking_date, row.name, row.amount_cents) for row in rows] == [
        ("2026-10-16", "Cafe Nord GmbH", 5380),
        ("2026-10-16", "Baeckerei Sued", 9702),
        ("2026-10-16", "Metzgerei Karl", 12000),
    ]  # Ausgaenge (Strom) gehoeren nicht dazu


def test_old_volksbank_format_with_soll_haben(tmp_path):
    path = tmp_path / "alt.csv"
    path.write_text(
        '"Buchungstag";"Valuta";"Auftraggeber/Zahlungsempfänger";"Empfänger/Zahlungspflichtiger";"Konto-Nr.";"IBAN";"BLZ";'
        '"BIC";"Vorgang/Verwendungszweck";"Kundenreferenz";"Währung";"Umsatz";" "\n'
        '"16.10.2026";"16.10.2026";"Freisinger Bank";"Cafe Nord";"";"DE02";"";"";"RE-1 Danke";"";"EUR";"53,80";"H"\n'
        '"16.10.2026";"16.10.2026";"Freisinger Bank";"Stadtwerke";"";"DE05";"";"";"Strom";"";"EUR";"250,00";"S"\n',
        encoding="utf-8",
    )
    rows = read_bank_csv(path)
    assert [(row.name, row.purpose, row.amount_cents) for row in rows] == [("Cafe Nord", "RE-1 Danke", 5380)]


def test_payments_are_matched_by_invoice_number_and_amount(session, tmp_path):
    nord = _customer(session, "Cafe Nord")
    sued = _customer(session, "Baeckerei Sued")
    karl = _customer(session, "Metzgerei Karl")
    _invoice(session, nord, "RE-20261001-1", 5380)
    _invoice(session, sued, "RE-20261001-2", 9900)  # gezahlt 97,02 = 2 % Skonto
    _invoice(session, karl, "RE-20261001-3", 12000)
    path = tmp_path / "Umsaetze.csv"
    path.write_bytes(VOLKSBANK_CSV.encode("cp1252"))

    matches = zuordnen(session, read_bank_csv(path))

    assert [(match.document_number, match.status, match.selected) for match in matches] == [
        ("RE-20261001-1", "passt", True),
        ("RE-20261001-2", "skonto", True),
        ("RE-20261001-3", "vermutlich", False),  # Betrag und Name passen, keine Nummer
    ]
    count = uebernehmen(session, [match for match in matches if match.selected])
    assert count == 2
    session.expire_all()
    statuses = {item.document_number: item.status for item in session.query(OpenItem)}
    assert statuses == {"RE-20261001-1": "bezahlt", "RE-20261001-2": "bezahlt", "RE-20261001-3": "offen"}
    skonto = session.query(OpenItem).filter_by(document_number="RE-20261001-2").one()
    assert (skonto.write_off_cents, skonto.write_off_reason) == (198, "Skonto")
    payment = session.query(Payment).filter_by(open_item_id=skonto.id).one()
    assert payment.payment_date == "2026-10-16" and "Kontoauszug" in payment.note

    # Zweites Einlesen derselben Datei: nichts doppelt
    again = zuordnen(session, read_bank_csv(path))
    assert [match.status for match in again][:2] == ["schon_erfasst", "schon_erfasst"]


# --- Zahlungserinnerung -------------------------------------------------------------------


def test_reminders_follow_the_configured_days_and_levels(session, tmp_path):
    nord = _customer(session, "Cafe Nord")
    lastschrift = _customer(session, "Lastschrift Kunde", payment="SEPA-Lastschrift")
    _invoice(session, nord, "RE-1", 5000, day="2026-09-01")  # faellig 08.09.
    _invoice(session, nord, "RE-2", 5000, day="2026-10-10")  # faellig 17.10., noch nicht
    _invoice(session, lastschrift, "RE-3", 5000, day="2026-09-01")
    today = date(2026, 10, 1)

    due = faellige_erinnerungen(session, today)
    assert [(entry.document_number, entry.level) for entry in due] == [("RE-1", 1)]

    path = erinnerungen_drucken(session, due, tmp_path / "Erinnerungen", today)
    with PdfReader(path) as reader:
        text = reader.pages[0].extract_text()
    assert "Zahlungserinnerung" in text and "RE-1" in text and "50,00" in text
    assert session.query(DocumentEvent).filter_by(event="erinnerung").count() == 1

    assert faellige_erinnerungen(session, today + timedelta(days=5)) == []  # erst 14 Tage spaeter
    second = faellige_erinnerungen(session, today + timedelta(days=14))
    assert [(entry.document_number, entry.level) for entry in second] == [("RE-1", 2)]


# --- Monatsabschluss und Sicherung --------------------------------------------------------


def test_month_end_is_offered_until_the_month_is_locked(session, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    nord = _customer(session, "Cafe Nord")
    _invoice(session, nord, "RE-1", 5000, day="2026-09-15")
    today = date(2026, 10, 3)

    assert offener_monatsabschluss(session, today) == "2026-09"
    checks = monatsabschluss_pruefungen(session, "2026-09")
    assert any("RE-1" in check and "PDF" in check for check in checks)
    assert any(point.kind == "monatsabschluss" for point in heute_zu_klaeren(session, today))

    set_lock_date(session, "2026-09-30")
    assert offener_monatsabschluss(session, today) is None


def test_backup_reminder_and_automatic_copy_on_exit(session, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    today = date(2026, 10, 17)
    assert any(point.kind == "sicherung" for point in heute_zu_klaeren(session, today))
    set_setting(session, LAST_BACKUP_SETTING_KEY, "15.10.2026 18:00|/x/Sicherung.zip")
    assert not any(point.kind == "sicherung" for point in heute_zu_klaeren(session, today))
    assert any(point.kind == "sicherung" for point in heute_zu_klaeren(session, today + timedelta(days=10)))

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import create_session_factory
    from getraenkeladen_tool.ui.main_window import MainWindow

    target = tmp_path / "NAS"
    target.mkdir()
    set_auto_backup_target(session, target)
    window = MainWindow(session_factory=create_session_factory(AppConfig(base_dir=tmp_path)), config=AppConfig(base_dir=tmp_path))
    window.close()
    archives = list(target.glob("Sicherung_Getraenke_*.zip"))
    assert len(archives) == 1
    with zipfile.ZipFile(archives[0]) as bundle:
        assert "getraenkeladen.db" in bundle.namelist()


def test_settings_page_has_the_automation_values(session):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.services.settings_service import (
        get_calls_per_day,
        get_fee_threshold,
        get_reminder_days,
        get_reminder_text,
        is_auto_fee_enabled,
    )
    from getraenkeladen_tool.ui.program_settings_panel import ProgramSettingsPanel

    panel = ProgramSettingsPanel(session_factory=lambda: session)
    panel.refresh()
    assert panel.auto_fee_box.isChecked() and panel.fee_threshold.value() == 6
    assert (panel.reminder_first.value(), panel.reminder_second.value()) == (14, 14)
    panel.auto_fee_box.setChecked(False)
    panel.fee_threshold.setValue(8)
    panel.calls_per_day.setValue(25)
    panel.reminder_first.setValue(10)
    panel.reminder_text.setPlainText("Bitte zahlen Sie bald.")
    panel.save()
    assert not is_auto_fee_enabled(session) and get_fee_threshold(session) == 8
    assert get_calls_per_day(session) == 25 and get_reminder_days(session) == (10, 14)
    assert get_reminder_text(session) == "Bitte zahlen Sie bald."


def test_invoices_page_imports_statement_and_prints_reminders(session, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui import report_panel
    from getraenkeladen_tool.ui.report_panel import ReportPanel

    monkeypatch.chdir(tmp_path)
    nord = _customer(session, "Cafe Nord")
    _invoice(session, nord, "RE-20261001-1", 5380)
    _invoice(session, nord, "RE-OLD", 4000, day=(date.today() - timedelta(days=40)).isoformat())
    csv_path = tmp_path / "Umsaetze.csv"
    csv_path.write_bytes(VOLKSBANK_CSV.encode("cp1252"))
    panel = ReportPanel(session_factory=lambda: session)
    monkeypatch.setattr(panel, "ask_bank_file", lambda: csv_path)
    monkeypatch.setattr(panel, "choose_matches", lambda matches: [match for match in matches if match.selected])
    panel.import_bank_statement()
    session.expire_all()
    assert session.query(OpenItem).filter_by(document_number="RE-20261001-1").one().status == "bezahlt"

    opened = []
    monkeypatch.setattr(report_panel, "open_in_file_manager", lambda path: opened.append(Path(path)) or True)
    monkeypatch.setattr(panel, "confirm_reminders", lambda rows: True)
    panel.print_reminders()
    assert opened and opened[0].name.startswith("Zahlungserinnerungen_")


def test_month_end_assistant_opens_from_the_overview(session, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import create_session_factory
    from getraenkeladen_tool.services.settings_service import get_lock_date
    from getraenkeladen_tool.ui.main_window import MainWindow

    monkeypatch.chdir(tmp_path)
    nord = _customer(session, "Cafe Nord")
    last_month_day = (date.today().replace(day=1) - timedelta(days=3)).isoformat()
    _invoice(session, nord, "RE-1", 5000, day=last_month_day)
    window = MainWindow(session_factory=create_session_factory(AppConfig(base_dir=tmp_path)))
    asked = []

    def fake_dialog(month, name, checks):
        asked.append((month, name, checks))
        window._lock_until((date.today().replace(day=1) - timedelta(days=1)).isoformat())

    monkeypatch.setattr(window, "ask_month_end", fake_dialog)
    window.open_clarify_target("month_end", -1)

    assert asked and asked[0][0] == last_month_day[:7]
    assert any("RE-1" in check for check in asked[0][2])
    assert get_lock_date(session) == (date.today().replace(day=1) - timedelta(days=1)).isoformat()
    window.close()
