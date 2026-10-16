"""GiroCode (EPC-QR) auf Ueberweisungs-Rechnungen - mit Schutz.

Der Kunde scannt den Code mit der Banking-App; Empfaenger, IBAN, Betrag und
Rechnungsnummer sind dann vorausgefuellt. Standard: aus. Er erscheint nur, wenn
eingeschaltet, bei Rechnungen mit Zahlart Ueberweisung und nur mit echten
Firmendaten und gueltiger IBAN - nie mit Test- oder Tippfehler-Daten.
"""

from pypdf import PdfReader

from getraenkeladen_tool.kern.regeln.girocode import GiroKonto, epc_text
from getraenkeladen_tool.services.company_profile_service import get_company_profile
from getraenkeladen_tool.services.girocode_service import girocode_konto
from getraenkeladen_tool.services.pdf_service import build_document_pdf
from getraenkeladen_tool.services.settings_service import is_girocode_enabled, set_girocode_enabled

GUELTIGE_IBAN = "DE89 3704 0044 0532 0130 00"


def test_epc_text_follows_the_standard():
    konto = GiroKonto("Getränke Winklmeier", GUELTIGE_IBAN, "COBADEFFXXX")
    assert epc_text(konto, 15911, "Rechnung RE-2026-1").split("\n") == [
        "BCD", "002", "1", "SCT", "COBADEFFXXX", "Getränke Winklmeier", "DE89370400440532013000",
        "EUR159.11", "", "", "Rechnung RE-2026-1",
    ]
    assert epc_text(konto, 0, "x") is None
    assert epc_text(konto, -500, "x") is None
    assert epc_text(GiroKonto("A" * 90, GUELTIGE_IBAN, None), 100, "x").split("\n")[5] == "A" * 70


def _real_profile(session, iban=GUELTIGE_IBAN):
    profile = get_company_profile(session)
    profile.legal_name = "Getränke Winklmeier"
    profile.iban = iban
    profile.bic = "COBADEFFXXX"
    session.commit()
    return profile


def test_girocode_only_with_switch_real_data_valid_iban_and_transfer(session):
    assert not is_girocode_enabled(session)
    assert girocode_konto(session, "Rechnung", "Überweisung") is None  # aus

    set_girocode_enabled(session, True)
    assert girocode_konto(session, "Rechnung", "Überweisung") is None  # Testdaten im Firmenprofil

    _real_profile(session)
    konto = girocode_konto(session, "Rechnung", "Überweisung")
    assert konto is not None and konto.iban == GUELTIGE_IBAN
    assert girocode_konto(session, "Rechnung", "SEPA-Lastschrift") is None
    assert girocode_konto(session, "Gutschrift", "Überweisung") is None
    assert girocode_konto(session, "Lieferschein", "Überweisung") is None

    _real_profile(session, iban="DE00 3704 0044 0532 0130 00")  # Pruefziffer falsch
    assert girocode_konto(session, "Rechnung", "Überweisung") is None


def test_pdf_shows_the_code_with_a_hint(tmp_path):
    path = tmp_path / "RE-1.pdf"
    build_document_pdf(
        path, "Rechnung", "Cafe Nord", "RE-1",
        [{"name": "Wasser", "quantity": 1, "unit_price_cents": 1190, "deposit_cents": 0}],
        document_date="2026-10-16",
        girocode_konto=GiroKonto("Getränke Winklmeier", GUELTIGE_IBAN, None),
    )
    with PdfReader(path) as reader:
        text = reader.pages[0].extract_text()
    assert "GiroCode" in text

    without = tmp_path / "RE-2.pdf"
    build_document_pdf(
        without, "Rechnung", "Cafe Nord", "RE-2",
        [{"name": "Wasser", "quantity": 1, "unit_price_cents": 1190, "deposit_cents": 0}],
        document_date="2026-10-16",
    )
    with PdfReader(without) as reader:
        assert "GiroCode" not in reader.pages[0].extract_text()


def test_invoice_output_uses_the_girocode_when_allowed(session, tmp_path, monkeypatch):
    from getraenkeladen_tool.models import Customer
    from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem
    from getraenkeladen_tool.services import pdf_service
    from getraenkeladen_tool.services.belegausgabe_service import beleg_ausgeben
    from getraenkeladen_tool.services.document_service import create_document

    set_girocode_enabled(session, True)
    _real_profile(session)
    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Cafe Nord"), is_active=True,
                        payment_method="Überweisung", address="Marktplatz 4, 85354 Freising")
    session.add(customer)
    session.commit()
    invoice = create_document(
        session,
        DocumentCreate(customer_id=customer.id, document_type="Rechnung", document_number="RE-7",
                       delivery_date="2026-10-16", document_date="2026-10-16",
                       line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1190)]),
        assets=set(),
    )
    seen = []
    original = pdf_service.build_document_pdf

    def spy(*args, **kwargs):
        seen.append(kwargs.get("girocode_konto"))
        return original(*args, **kwargs)

    monkeypatch.setattr("getraenkeladen_tool.services.document_archive_service.build_document_pdf", spy)
    beleg_ausgeben(session, invoice.id, "pdf")
    assert seen and seen[0] is not None and seen[0].name == "Getränke Winklmeier"


def test_settings_switch_explains_when_company_data_block_it(session):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.program_settings_panel import ProgramSettingsPanel

    panel = ProgramSettingsPanel(session_factory=lambda: session)
    panel.refresh()
    assert not panel.girocode_box.isChecked()
    assert "Firmendaten" in panel.girocode_hint.text()
    panel.girocode_box.setChecked(True)
    panel.save()
    assert is_girocode_enabled(session)

    _real_profile(session)
    panel.refresh()
    assert panel.girocode_box.isChecked()
    assert "DE89 3704 0044 0532 0130 00" in panel.girocode_hint.text()  # zum Abgleich mit dem Briefbogen
