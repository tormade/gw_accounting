from datetime import date

from getraenkeladen_tool.kern.regeln.belegnummer import (
    STANDARD,
    FormatStand,
    Nummernformat,
    format_fuer_jahr,
    frueheste_gueltigkeit,
    staende_mit,
)
from getraenkeladen_tool.models import Customer
from getraenkeladen_tool.schemas import CustomerCreate, DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.number_suggestion_service import (
    aendere_belegnummer_format,
    gueltig_ab_bei_aenderung,
    suggest_document_number,
)
from getraenkeladen_tool.services.settings_service import get_number_format_staende

OHNE_TRENNER = Nummernformat(trenner="", stellen=6)


# --- Kernregel -------------------------------------------------------------------------


def test_standard_format_is_kuerzel_year_and_six_digits():
    assert STANDARD.nummer("Rechnung", 2027, 1) == "RE-2027-000001"
    assert STANDARD.nummer("Lieferschein", 2027, 42) == "LS-2027-000042"
    assert OHNE_TRENNER.nummer("Rechnung", 2027, 1) == "RE2027000001"


def test_counter_is_only_read_from_numbers_of_the_same_series():
    assert STANDARD.zaehler_aus("Rechnung", 2027, "RE-2027-000041") == 41
    assert STANDARD.zaehler_aus("Rechnung", 2027, "RE-2026-000041") is None
    assert STANDARD.zaehler_aus("Rechnung", 2027, "RE-2027-0041") is None
    assert STANDARD.zaehler_aus("Rechnung", 2027, "LS-2027-000041") is None


def test_invalid_formats_are_reported():
    assert STANDARD.fehler() == []
    assert Nummernformat(rechnung="R1").fehler() == ["Kürzel für Rechnung: 1 bis 4 Buchstaben."]
    assert Nummernformat(lieferschein="RE").fehler() == ["Jede Belegart braucht ein eigenes Kürzel."]
    assert Nummernformat(stellen=3).fehler() == ["Zähler: 4 bis 8 Stellen."]
    assert Nummernformat(trenner="/").fehler() == ["Trenner: Bindestrich oder keiner."]


def test_change_waits_for_the_next_business_year_once_documents_exist():
    assert frueheste_gueltigkeit(2027, None) == 2027
    assert frueheste_gueltigkeit(2027, 2026) == 2027
    assert frueheste_gueltigkeit(2027, 2027) == 2028
    # Beleg schon auf das naechste Jahr datiert: dessen Reihe bleibt ebenfalls unberuehrt.
    assert frueheste_gueltigkeit(2027, 2028) == 2029


def test_each_year_keeps_the_format_that_was_valid_then():
    staende = staende_mit((), FormatStand(2028, OHNE_TRENNER))
    assert format_fuer_jahr(staende, 2027) == STANDARD
    assert format_fuer_jahr(staende, 2028) == OHNE_TRENNER
    assert format_fuer_jahr(staende, 2031) == OHNE_TRENNER


def test_a_new_change_replaces_a_pending_one_from_the_same_or_later_year():
    vier = Nummernformat(stellen=4)
    staende = staende_mit((FormatStand(2026, vier),), FormatStand(2028, OHNE_TRENNER))
    staende = staende_mit(staende, FormatStand(2028, STANDARD))
    assert staende == (FormatStand(2026, vier), FormatStand(2028, STANDARD))


# --- Service ---------------------------------------------------------------------------


def _document(session, tmp_path, number, document_date, document_type="Rechnung"):
    customer = session.query(Customer).first()
    if customer is None:
        customer = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Cafe")))
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type=document_type,
            document_number=number,
            document_date=document_date,
            delivery_date=document_date,
            line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)],
        ),
        assets={"excel"},
    )


def test_without_documents_this_year_the_new_format_applies_at_once(session, tmp_path):
    _document(session, tmp_path, "RE-2026-000318", "2026-12-20")
    heute = date(2027, 1, 3)
    assert gueltig_ab_bei_aenderung(session, heute) == 2027
    assert aendere_belegnummer_format(session, OHNE_TRENNER, heute) == 2027
    assert suggest_document_number(session, "Rechnung", fallback_date="2027-01-03") == "RE2027000001"
    # Das alte Jahr behaelt sein Format.
    assert suggest_document_number(session, "Rechnung", fallback_date="2026-12-31") == "RE-2026-000319"


def test_with_documents_this_year_the_new_format_waits_for_next_year(session, tmp_path):
    _document(session, tmp_path, "LS-2027-000005", "2027-03-02", "Lieferschein")
    heute = date(2027, 3, 10)
    assert aendere_belegnummer_format(session, OHNE_TRENNER, heute) == 2028
    assert suggest_document_number(session, "Rechnung", fallback_date="2027-03-10") == "RE-2027-000001"
    assert suggest_document_number(session, "Rechnung", fallback_date="2028-01-02") == "RE2028000001"
    assert get_number_format_staende(session) == (FormatStand(2028, OHNE_TRENNER),)


def test_invalid_format_is_rejected(session):
    try:
        aendere_belegnummer_format(session, Nummernformat(rechnung="R-E"), date(2027, 1, 3))
    except ValueError as error:
        assert "Kürzel für Rechnung" in str(error)
    else:
        raise AssertionError("ungueltiges Format wurde gespeichert")
    assert get_number_format_staende(session) == ()


def test_kuerzel_are_stored_in_capitals(session):
    aendere_belegnummer_format(session, Nummernformat(rechnung="re"), date(2027, 1, 3))
    assert suggest_document_number(session, "Rechnung", fallback_date="2027-01-03") == "RE-2027-000001"


# --- Oberflaeche -----------------------------------------------------------------------


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_dialog_saves_only_with_valid_format_and_confirmation():
    _app()
    from PySide6.QtWidgets import QDialogButtonBox

    from getraenkeladen_tool.ui.belegnummer_dialog import BelegnummerFormatDialog

    dialog = BelegnummerFormatDialog(None, STANDARD, 2028, 2027)
    save = dialog.buttons.button(QDialogButtonBox.StandardButton.Save)
    assert "ab 1.1.2028" in dialog.findChildren(type(dialog.vorschau))[0].text()
    assert "RE-2028-000001" in dialog.vorschau.text()
    assert not save.isEnabled()
    dialog.bestaetigung.setChecked(True)
    assert save.isEnabled()
    dialog.kuerzel["Lieferschein"].setText("RE")
    assert not save.isEnabled()
    assert "eigenes Kürzel" in dialog.vorschau.text()
    dialog.kuerzel["Lieferschein"].setText("ls")
    dialog.trenner.setCurrentIndex(dialog.trenner.findData(""))
    assert dialog.format() == OHNE_TRENNER
    assert "LS2028000001" in dialog.vorschau.text()


def test_settings_page_shows_format_and_changes_it_only_after_confirming(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.program_settings_panel import ProgramSettingsPanel

    panel = ProgramSettingsPanel(session_factory=lambda: session)
    panel.refresh()
    jahr = date.today().year
    assert f"RE-{jahr}-000001" in panel.number_format_label.text()

    monkeypatch.setattr(panel, "_exec_number_format_dialog", lambda dialog: (dialog.trenner.setCurrentIndex(1), True)[1])
    monkeypatch.setattr(panel, "_confirm_number_format", lambda *args: False)
    panel.change_number_format_button.click()
    assert get_number_format_staende(session) == ()

    monkeypatch.setattr(panel, "_confirm_number_format", lambda *args: True)
    panel.change_number_format_button.click()
    assert get_number_format_staende(session) == (FormatStand(jahr, OHNE_TRENNER),)
    assert f"RE{jahr}000001" in panel.number_format_label.text()
