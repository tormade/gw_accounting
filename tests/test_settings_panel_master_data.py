import threading
import time
from pathlib import Path


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _wait_until(predicate, timeout_seconds: float = 15.0) -> None:  # Obergrenze fuer langsame Testrechner
    app = _app()
    deadline = time.monotonic() + timeout_seconds
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert predicate()


def _real_session_factory(tmp_path):
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import bootstrap_database, create_session_factory

    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    return create_session_factory(config)


def test_linking_a_file_persists_it_and_triggers_an_immediate_sync(tmp_path):
    import getraenkeladen_tool.ui.settings_panel as settings_module

    _app()
    session_factory = _real_session_factory(tmp_path / "db")
    panel = settings_module.SettingsPanel(session_factory=session_factory)

    article_path = tmp_path / "Artikel Liste Preise.xlsx"
    _write_article_file(article_path, [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5]])

    panel._link_article_file(article_path)
    _wait_until(lambda: not panel._article_link_task.is_running)
    _wait_until(lambda: not panel._auto_sync_task.is_running)

    assert panel.article_file_field.text() == str(article_path)
    assert "1 Artikel neu" in panel.auto_sync_status_label.text()

    # Persistiert: eine neue Panel-Instanz mit derselben Datenbank liest den Pfad zurueck,
    # sobald sie (wie beim Oeffnen der Verwaltung) geladen wird.
    other_panel = settings_module.SettingsPanel(session_factory=session_factory)
    other_panel.ensure_loaded()
    _wait_until(lambda: not other_panel._settings_load_task.is_running)
    assert other_panel.article_file_field.text() == str(article_path)


def test_linking_a_file_reports_the_result_and_signals_only_real_changes(tmp_path):
    import getraenkeladen_tool.ui.settings_panel as settings_module

    _app()
    panel = settings_module.SettingsPanel(session_factory=_real_session_factory(tmp_path / "db"))
    signals = []
    panel.master_data_changed.connect(lambda: signals.append(True))
    article_path = tmp_path / "Artikel Liste Preise.xlsx"
    _write_article_file(article_path, [["Cola 20x0,5", 20, 0.5, 8.0, 3.1, 15.5]])

    panel._link_article_file(article_path)
    _wait_until(lambda: not panel._article_link_task.is_running)
    _wait_until(lambda: not panel._auto_sync_task.is_running)

    # Die Statuszeile darf nicht bei "wird verarbeitet" stehen bleiben.
    assert "Im Programm jetzt: 1 Artikel, 0 Kunden" in panel.status_label.text()
    assert signals == [True]

    panel._run_auto_sync()
    _wait_until(lambda: not panel._auto_sync_task.is_running)

    assert "Im Programm jetzt: 1 Artikel, 0 Kunden" in panel.status_label.text()
    assert signals == [True]


def test_auto_sync_is_scheduled_and_stops_when_toggle_is_disabled():
    import getraenkeladen_tool.ui.settings_panel as settings_module

    _app()
    panel = settings_module.SettingsPanel(session_factory=lambda: object())

    assert panel.auto_sync_toggle.isChecked() is True
    assert panel._auto_sync_timer.isActive() is True

    panel.auto_sync_toggle.setChecked(False)
    assert panel._auto_sync_timer.isActive() is False

    panel.auto_sync_toggle.setChecked(True)
    assert panel._auto_sync_timer.isActive() is True


def test_auto_sync_interval_change_reschedules_the_timer():
    import getraenkeladen_tool.ui.settings_panel as settings_module

    _app()
    panel = settings_module.SettingsPanel(session_factory=lambda: object())

    panel.auto_sync_interval.setValue(7)

    assert panel._auto_sync_timer.interval() == 7 * 60_000


def test_auto_sync_run_reports_products_and_customers(monkeypatch, tmp_path):
    import getraenkeladen_tool.ui.settings_panel as settings_module

    _app()
    panel = settings_module.SettingsPanel(session_factory=lambda: object())
    panel.article_path = tmp_path / "Artikel Liste Preise.xlsx"
    panel.customer_path = tmp_path / "Lieferkunden Liste.xlsx"
    started = threading.Event()
    release = threading.Event()

    def import_operation(_session_factory, _article_path, _customer_path):
        started.set()
        release.wait(1)
        return settings_module.MasterDataImportSummary(
            products_created=1, products_updated=2, customers_created=3, customers_updated=4
        )

    monkeypatch.setattr(settings_module, "_import_master_data_in_background", import_operation)

    panel._run_auto_sync()
    _wait_until(started.is_set)

    assert panel.preview_master_data_button.isEnabled() is False
    assert panel.choose_article_file_button.isEnabled() is False

    release.set()
    _wait_until(lambda: not panel._auto_sync_task.is_running)

    assert panel.preview_master_data_button.isEnabled() is True
    text = panel.auto_sync_status_label.text()
    assert "1 Artikel neu" in text
    assert "2 Artikel/Preise aktualisiert" in text
    assert "3 Kunden neu" in text
    assert "4 Kunden aktualisiert" in text


def test_auto_sync_run_does_nothing_when_no_file_is_linked():
    import getraenkeladen_tool.ui.settings_panel as settings_module

    _app()
    panel = settings_module.SettingsPanel(session_factory=lambda: object())

    panel._run_auto_sync()

    assert panel._auto_sync_task.is_running is False


def test_auto_sync_run_skips_silently_while_a_manual_import_is_running(monkeypatch):
    import getraenkeladen_tool.ui.settings_panel as settings_module

    _app()
    panel = settings_module.SettingsPanel(session_factory=lambda: object())
    panel.article_path = Path("Artikel Liste Preise.xlsx")
    started = threading.Event()
    release = threading.Event()

    def preview_operation(_session_factory, _article_path, _customer_path):
        started.set()
        release.wait(1)
        return object()

    monkeypatch.setattr(settings_module, "_preview_master_data_in_background", preview_operation)
    monkeypatch.setattr(panel, "_show_preview", lambda *_args, **_kwargs: None)

    panel._start_preview(confirm_import=False)
    _wait_until(started.is_set)

    panel._run_auto_sync()

    assert panel._auto_sync_task.is_running is False

    release.set()
    _wait_until(lambda: not panel._preview_task.is_running)


def test_manual_preview_requires_at_least_one_linked_file():
    import getraenkeladen_tool.ui.settings_panel as settings_module

    _app()
    panel = settings_module.SettingsPanel(session_factory=lambda: object())

    panel.preview_master_data()

    assert panel._preview_task.is_running is False
    assert "verknüpfen" in panel.status_label.text()


def _write_article_file(path, rows):
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tabelle1"
    sheet.append(
        [
            "Prudukt Bezeichnung",
            "Fl.",
            "Menge",
            "Re.-Preis",
            "EK 2",
            "H&F",
            "Abschlag",
            "Netto EK",
            "Pfand",
            "Pf. Fl.",
            "Laden VK",
            "Fl. Laden",
            "Netto VK",
            "Erlös €",
            "Erlös %",
            "Liefer Preis",
        ]
    )
    for row in rows:
        name, bottles, amount, invoice_price, deposit, delivery_price = row
        sheet.append([name, bottles, amount, invoice_price, "", "", "", "", deposit, "", "", "", "", "", "", delivery_price])
    workbook.save(path)


def test_settings_panel_back_button_emits_back_requested():
    _app()
    from unittest.mock import Mock
    from getraenkeladen_tool.ui.settings_panel import SettingsPanel

    panel = SettingsPanel(session_factory=None)
    spy = Mock()
    panel.back_requested.connect(spy)

    panel.back_button.click()

    spy.assert_called_once()
