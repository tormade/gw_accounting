def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_company_profile_panel_exposes_all_fields_and_the_e_invoice_toggle():
    from getraenkeladen_tool.ui.company_profile_panel import COMPANY_PROFILE_FIELDS

    _app()
    from getraenkeladen_tool.ui.company_profile_panel import CompanyProfilePanel

    panel = CompanyProfilePanel(session_factory=None)

    for field_name, _label in COMPANY_PROFILE_FIELDS:
        assert field_name in panel.fields
    assert panel.e_invoice_toggle.isChecked() is False


def test_company_profile_panel_shows_loaded_values_and_placeholder_hint():
    _app()
    from getraenkeladen_tool.ui.company_profile_panel import CompanyProfileLoadResult, CompanyProfilePanel

    panel = CompanyProfilePanel(session_factory=None)
    panel._show_loaded_profile(
        CompanyProfileLoadResult(
            legal_name="TODO: echten Firmennamen eintragen",
            street="TODO: echte Strasse eintragen",
            postal_code="00000",
            city="TODO: echten Ort eintragen",
            country_code="DE",
            ust_id_nr="TODO: echte USt-IdNr eintragen",
            steuernummer=None,
            iban=None,
            bic=None,
            bank_name=None,
            email=None,
            phone=None,
            handelsregister_nr=None,
            handelsregistergericht=None,
            geschaeftsfuehrer=None,
            has_placeholders=True,
            e_invoice_enabled=False,
        )
    )

    assert panel.fields["legal_name"].text() == "TODO: echten Firmennamen eintragen"
    assert panel._has_placeholders is True
    assert "Platzhalterwerte" in panel.e_invoice_hint_label.text()


def test_company_profile_panel_toggle_is_rejected_while_placeholders_remain(monkeypatch):
    _app()
    from getraenkeladen_tool.ui import company_profile_panel as module

    panel = module.CompanyProfilePanel(session_factory=object())
    panel._has_placeholders = True

    started = []
    monkeypatch.setattr(panel._toggle_task, "start", lambda *a, **k: started.append(True))
    # QMessageBox.warning() ist modal und wuerde ohne Klick ewig blockieren -
    # nur pruefen, dass die Warnung ausgeloest wird, nicht dass sie erscheint.
    warnings = []
    monkeypatch.setattr(module.QMessageBox, "warning", lambda *a, **k: warnings.append(True))

    panel.toggle_e_invoice(True)

    assert warnings == [True]
    assert started == []
    assert panel.e_invoice_toggle.isChecked() is False


def test_company_profile_panel_back_button_emits_back_requested():
    _app()
    from unittest.mock import Mock
    from getraenkeladen_tool.ui.company_profile_panel import CompanyProfilePanel

    panel = CompanyProfilePanel(session_factory=None)
    spy = Mock()
    panel.back_requested.connect(spy)

    panel.back_button.click()

    spy.assert_called_once()
