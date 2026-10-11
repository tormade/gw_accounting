"""Bedienbarkeits-Audit 2026-09-02, Punkt B.3: Kontexthilfe gab es bisher nur bei
der Bestellaufnahme. Dieser Test sperrt zu, dass jede der Seiten unten ein
funktionierendes Hilfe-Symbol hat, statt fuer jede Seite denselben Ablauf
einzeln nachzubauen."""

from unittest.mock import patch


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _assert_help_button_shows_a_message(panel, module_path: str) -> None:
    assert hasattr(panel, "help_button")
    with patch(f"{module_path}.QMessageBox.information") as info:
        panel.help_button.click()
    info.assert_called_once()
    args = info.call_args[0]
    assert args[1]  # Titel nicht leer
    assert len(args[2]) > 20  # Text ist mehr als ein Platzhalter


def test_customer_folder_panel_has_contextual_help():
    _app()
    from getraenkeladen_tool.ui.customer_folder_panel import CustomerFolderPanel

    _assert_help_button_shows_a_message(
        CustomerFolderPanel(session_factory=None), "getraenkeladen_tool.ui.customer_folder_panel"
    )


def test_report_panel_has_contextual_help():
    _app()
    from getraenkeladen_tool.ui.report_panel import ReportPanel

    _assert_help_button_shows_a_message(ReportPanel(session_factory=None), "getraenkeladen_tool.ui.report_panel")


def test_document_archive_panel_has_contextual_help_for_both_instances():
    _app()
    from getraenkeladen_tool.ui.document_archive_panel import DocumentArchivePanel

    _assert_help_button_shows_a_message(
        DocumentArchivePanel(session_factory=None), "getraenkeladen_tool.ui.document_archive_panel"
    )
    _assert_help_button_shows_a_message(
        DocumentArchivePanel(session_factory=None, document_type_filter="Lieferschein", page_title="Lieferscheine"),
        "getraenkeladen_tool.ui.document_archive_panel",
    )


def test_customer_panel_has_contextual_help():
    _app()
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    _assert_help_button_shows_a_message(CustomerPanel(session_factory=None), "getraenkeladen_tool.ui.customer_panel")


def test_product_panel_has_contextual_help():
    _app()
    from getraenkeladen_tool.ui.product_panel import ProductPanel

    _assert_help_button_shows_a_message(ProductPanel(session_factory=None), "getraenkeladen_tool.ui.product_panel")


def test_checklist_panel_has_contextual_help():
    _app()
    from getraenkeladen_tool.ui.checklist_panel import ChecklistPanel

    _assert_help_button_shows_a_message(ChecklistPanel(session_factory=None), "getraenkeladen_tool.ui.checklist_panel")


def test_settings_panel_has_contextual_help():
    _app()
    from getraenkeladen_tool.ui.settings_panel import SettingsPanel

    _assert_help_button_shows_a_message(SettingsPanel(session_factory=None), "getraenkeladen_tool.ui.settings_panel")


def test_company_profile_panel_has_contextual_help():
    _app()
    from getraenkeladen_tool.ui.company_profile_panel import CompanyProfilePanel

    _assert_help_button_shows_a_message(
        CompanyProfilePanel(session_factory=None), "getraenkeladen_tool.ui.company_profile_panel"
    )


def test_data_admin_panel_has_contextual_help():
    _app()
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    _assert_help_button_shows_a_message(
        DataAdminPanel(session_factory=None, config=None), "getraenkeladen_tool.ui.data_admin_panel"
    )
