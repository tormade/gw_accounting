"""Verwaltung -> Einstellungen: Fenstergroesse, Standard-Rhythmus, Zahlungsziel, Ablageordner."""

import os
from pathlib import Path

import pytest
from PySide6.QtCore import QRect

from getraenkeladen_tool.kern.regeln.zahlung import faelligkeitsdatum, fusstext
from getraenkeladen_tool.services.settings_service import (
    WINDOW_SIZE_OPTIONS,
    get_default_rhythm_weeks,
    get_payment_term_days,
    get_storage_root,
    get_window_size_option,
    ensure_storage_root,
    set_default_rhythm_weeks,
    set_payment_term_days,
    set_storage_root,
    set_window_size_option,
)


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_window_size_defaults_to_automatic_and_can_be_changed(session):
    assert get_window_size_option(session) == "automatisch"
    set_window_size_option(session, "kompakt")
    assert get_window_size_option(session) == "kompakt"
    set_window_size_option(session, "gibt-es-nicht")
    assert get_window_size_option(session) == "automatisch"
    assert [key for key, _label, _size in WINDOW_SIZE_OPTIONS] == [
        "automatisch",
        "kompakt",
        "mittel",
        "gross",
        "maximiert",
    ]


def test_start_geometry_uses_the_chosen_size_but_never_exceeds_the_screen():
    from getraenkeladen_tool.ui.main_window import initial_window_geometry

    big_screen = QRect(0, 0, 2560, 1400)
    assert initial_window_geometry(big_screen, "kompakt").size().toTuple() == (1280, 800)
    assert initial_window_geometry(big_screen, "gross").size().toTuple() == (1680, 1050)
    small_screen = QRect(0, 0, 1366, 728)
    assert initial_window_geometry(small_screen, "gross").size().toTuple() == (1366, 728)
    # Ohne Auswahl wie bisher: so gross wie moeglich (Wunschgroesse 1700 x 1650).
    assert initial_window_geometry(big_screen).size().toTuple() == (1700, 1400)


def test_default_rhythm_is_four_weeks_and_adjustable(session):
    # 4 Wochen ist der haeufigste Rhythmus in der Lieferkunden-Liste.
    assert get_default_rhythm_weeks(session) == 4
    set_default_rhythm_weeks(session, 6)
    assert get_default_rhythm_weeks(session) == 6


def test_payment_term_days_default_seven_and_used_for_due_date(session):
    assert get_payment_term_days(session) == 7
    set_payment_term_days(session, 14)
    assert get_payment_term_days(session) == 14
    assert faelligkeitsdatum("Rechnung", "Überweisung", "2026-07-01", zahlungsziel_tage=14) == "2026-07-15"
    assert faelligkeitsdatum("Rechnung", "Überweisung", "2026-07-01") == "2026-07-08"
    assert "15.07.2026" in fusstext("Rechnung", "Überweisung", "2026-07-01", zahlungsziel_tage=14)


def test_storage_root_is_fixed_once_and_then_stays(session, tmp_path):
    # Bisher hingen relative Kundenordner ("Kunden/<Name>") vom Startordner ab.
    assert get_storage_root(session) is None
    first = ensure_storage_root(session, tmp_path / "start")
    assert first == tmp_path / "start"
    assert ensure_storage_root(session, tmp_path / "anderswo") == tmp_path / "start"
    set_storage_root(session, tmp_path / "Ablage")
    assert get_storage_root(session) == tmp_path / "Ablage"


def test_program_settings_panel_saves_values(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.program_settings_panel import ProgramSettingsPanel

    panel = ProgramSettingsPanel(session_factory=lambda: session)
    panel.refresh()
    assert panel.window_size.currentData() == "automatisch"
    assert panel.default_rhythm.value() == 4
    assert panel.payment_term.value() == 7

    panel.window_size.setCurrentIndex(panel.window_size.findData("mittel"))
    panel.default_rhythm.setValue(8)
    panel.payment_term.setValue(10)
    panel.save_button.click()

    assert get_window_size_option(session) == "mittel"
    assert get_default_rhythm_weeks(session) == 8
    assert get_payment_term_days(session) == 10


def test_settings_page_is_reachable_from_management(session):
    _app()
    from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow
    from getraenkeladen_tool.ui.management_home_panel import MANAGEMENT_ROUTES

    assert "Einstellungen" in [route_id for route_id, _title, _subtitle in MANAGEMENT_ROUTES]
    window = MainWindow(session_factory=lambda: session)
    window.navigation.setCurrentRow(MAIN_TABS.index("Verwaltung"))
    window.open_management_section("Einstellungen")
    assert window.management_workspace.currentWidget() is window.program_settings_panel
    window.close()


def test_main_switches_to_the_storage_root(tmp_path, monkeypatch):
    from getraenkeladen_tool.app import activate_storage_root, create_runtime

    runtime = create_runtime(tmp_path / "base")
    start_dir = tmp_path / "Programmstart"
    start_dir.mkdir()
    previous = Path.cwd()
    try:
        os.chdir(start_dir)
        assert activate_storage_root(runtime.session_factory) == start_dir
        ablage = tmp_path / "Ablage"
        ablage.mkdir()
        session = runtime.session_factory()
        set_storage_root(session, ablage)
        session.close()
        os.chdir(tmp_path)
        assert activate_storage_root(runtime.session_factory) == ablage
        assert Path.cwd() == ablage
    finally:
        os.chdir(previous)


def test_font_size_setting_roundtrip_and_fallback(session):
    from getraenkeladen_tool.services.settings_service import (
        FONT_SIZE_OPTIONS,
        font_scale_for,
        get_font_size_option,
        set_font_size_option,
    )
    from getraenkeladen_tool.services.settings_service import set_setting, FONT_SIZE_SETTING_KEY

    assert [key for key, _label, _scale in FONT_SIZE_OPTIONS] == ["normal", "gross", "sehr_gross"]
    assert get_font_size_option(session) == "normal"
    set_font_size_option(session, "gross")
    assert get_font_size_option(session) == "gross"
    assert font_scale_for("gross") > font_scale_for("normal") == 1.0
    set_setting(session, FONT_SIZE_SETTING_KEY, "riesig")
    assert get_font_size_option(session) == "normal"
    assert font_scale_for("riesig") == 1.0


def test_stylesheet_scales_every_font_size_and_leaves_normal_untouched():
    import re

    from getraenkeladen_tool.ui.theme import APP_STYLESHEET, stylesheet_for_scale

    assert stylesheet_for_scale(1.0) == APP_STYLESHEET
    bigger = stylesheet_for_scale(1.15)
    normal_sizes = [int(size) for size in re.findall(r"font-size: (\d+)px", APP_STYLESHEET)]
    bigger_sizes = [int(size) for size in re.findall(r"font-size: (\d+)px", bigger)]
    assert len(normal_sizes) == len(bigger_sizes) > 20
    assert all(big > small for small, big in zip(normal_sizes, bigger_sizes, strict=True))
    assert "font-size: 15px" in bigger  # 13 px Grundschrift -> 15 px
    # Nur die Schrift waechst, Abstaende und Rahmen bleiben.
    assert re.sub(r"font-size: \d+px", "", bigger) == re.sub(r"font-size: \d+px", "", APP_STYLESHEET)


def test_program_settings_panel_saves_font_size_and_reports_it(session):
    _app()
    from getraenkeladen_tool.services.settings_service import get_font_size_option
    from getraenkeladen_tool.ui.program_settings_panel import ProgramSettingsPanel

    panel = ProgramSettingsPanel(session_factory=lambda: session)
    panel.refresh()
    assert panel.font_size.currentData() == "normal"
    seen: list[str] = []
    panel.font_size_changed.connect(seen.append)

    panel.font_size.setCurrentIndex(panel.font_size.findData("gross"))
    panel.save_button.click()

    assert get_font_size_option(session) == "gross"
    assert seen == ["gross"]


def test_settings_are_grouped_and_save_stays_visible(session):
    """Pruefung 2026-11-14: eine lange Seite mit 17 Punkten, "Speichern" ganz unten."""
    _app()
    from PySide6.QtWidgets import QLabel, QScrollArea

    from getraenkeladen_tool.ui.program_settings_panel import SETTINGS_SECTIONS, ProgramSettingsPanel

    panel = ProgramSettingsPanel(session_factory=lambda: session)
    titles = [label.text() for label in panel.findChildren(QLabel, "sectionTitle")]
    for title in SETTINGS_SECTIONS:
        assert title in titles
    scroll = panel.findChild(QScrollArea)
    assert scroll is not None
    assert scroll.isAncestorOf(panel.window_size)
    assert not scroll.isAncestorOf(panel.save_button)
    # Zusammengehoeriges steht im selben Abschnitt.
    assert panel.section_cards["Ablage und Sicherung"].isAncestorOf(panel.auto_backup_button)
    assert panel.section_cards["Rechnung und Zahlung"].isAncestorOf(panel.reminder_text)


@pytest.mark.stilwechsel
def test_main_window_applies_font_size_to_the_whole_application(session):
    app = _app()
    from getraenkeladen_tool.ui.main_window import MainWindow
    from getraenkeladen_tool.ui.theme import APP_STYLESHEET, stylesheet_for_scale

    before = app.styleSheet()
    window = MainWindow(session_factory=lambda: session)
    try:
        assert app.styleSheet() == before  # "Normal" fasst beim Start nichts an
        window.program_settings_panel.font_size_changed.emit("gross")
        assert app.styleSheet() == stylesheet_for_scale(1.15)
        window.program_settings_panel.font_size_changed.emit("normal")
        assert app.styleSheet() == APP_STYLESHEET
    finally:
        app.setStyleSheet(before)
        window.close()
