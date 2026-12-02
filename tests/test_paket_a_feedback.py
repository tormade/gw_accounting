"""Paket A aus Christianes Feedback vom 30.11.2026.

- Lieferpauschale jetzt 5,90 EUR (einstellbar), manche Kunden zahlen keine.
- Ueber dem Leergutblock steht auf jedem Beleg "Pfandrückgabe".
- Barzahler bekommen eine Rechnung mit "Rechnungsbetrag bar erhalten am <Datum>".
- Die Pfandsaetze der gelieferten Ware stehen unten vorgedruckt, auch auf der Rechnung.
"""

from pathlib import Path

from pypdf import PdfReader

from getraenkeladen_tool.kern.regeln.leergut import pfandstufen_fuer_beleg
from getraenkeladen_tool.kern.regeln.lieferpauschale import lieferpauschale_vorschlag
from getraenkeladen_tool.kern.regeln.zahlung import fusstext
from getraenkeladen_tool.schemas import CustomerCreate, DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.settings_service import DEFAULT_FEE_CENTS, get_fee_cents, set_fee_cents


def _pdf_text(path) -> str:
    return "".join(page.extract_text() for page in PdfReader(path).pages)


# --- Lieferpauschale ------------------------------------------------------------


def test_lieferpauschale_ist_jetzt_590_und_einstellbar(session):
    assert DEFAULT_FEE_CENTS == 590
    assert get_fee_cents(session) == 590
    set_fee_cents(session, 650)
    assert get_fee_cents(session) == 650


def test_kunde_ohne_lieferpauschale_bekommt_nie_einen_vorschlag():
    assert lieferpauschale_vorschlag(2, 6) is True
    assert lieferpauschale_vorschlag(2, 6, kunde_zahlt_keine=True) is False
    assert lieferpauschale_vorschlag(8, 6, kunde_zahlt_keine=True) is False


def test_kunde_speichert_keine_lieferpauschale(session, tmp_path: Path):
    customer = create_customer(
        session, CustomerCreate(name="Stammkunde", folder_path=str(tmp_path / "K"), no_delivery_fee=True)
    )
    assert customer.no_delivery_fee is True


# --- Barzahler --------------------------------------------------------------------


def test_barzahler_bekommt_quittungssatz_mit_datum():
    assert fusstext("Rechnung", "Bar", "2026-11-30") == "Rechnungsbetrag bar erhalten am 30.11.2026"
    assert fusstext("Rechnung", "bar", "ohne-datum") == "Rechnungsbetrag bar erhalten am"
    assert fusstext("Lieferschein", "Bar", "2026-11-30") is None


# --- Pfandsaetze -----------------------------------------------------------------


def test_pfandsaetze_der_gelieferten_ware_zuerst_dann_die_stufen():
    # Pauli: Augustiner 3,42 und Labertaler 4,50 geliefert; Stufen 3,10 / 4,50 / 1,50.
    assert pfandstufen_fuer_beleg((310, 450, 150), [342, 450, 0, 342]) == (342, 450, 310, 150)


def test_pfandsaetze_ohne_lieferung_bleiben_die_stufen():
    assert pfandstufen_fuer_beleg((310, 450), []) == (310, 450)


def test_pfandsaetze_hoechstens_sechs_zeilen():
    assert len(pfandstufen_fuer_beleg((150, 240, 310, 330, 342, 450, 510), [480])) == 6


def _pauli(session, tmp_path):
    return create_customer(
        session,
        CustomerCreate(
            name="Pauli",
            folder_path=str(tmp_path / "Kunden" / "Pauli"),
            address="Mariannenweg 10, 85716 Unterschleißheim",
            payment_method="Bar",
        ),
    )


def _beleg(session, customer, art, nummer):
    return create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type=art,
            document_number=nummer,
            delivery_date="2026-11-30",
            line_items=[
                DocumentLineItem(name="Augustiner Hell 24x0,33", quantity=2, unit_price_cents=2180, deposit_cents=342),
                DocumentLineItem(name="Labertaler Steph.classic 12x0,7", quantity=3, unit_price_cents=950, deposit_cents=450),
            ],
            delivery_fee_enabled=True,
            delivery_fee_cents=590,
        ),
    )


def test_pauli_rechnung_mit_pfandruckgabe_vordruck_und_barvermerk(session, tmp_path: Path):
    invoice = _beleg(session, _pauli(session, tmp_path), "Rechnung", "2611638")
    text = _pdf_text(invoice.pdf_path)

    assert "Pfandrückgabe" in text
    assert "-3,42 €" in text and "-4,50 €" in text
    assert "Rechnungsbetrag bar erhalten am 30.11.2026" in text
    # Golden aus Christianes Beispiel: Lieferwert inkl. Pauschale 98,34 EUR.
    assert "98,34 €" in text


def test_lieferschein_heisst_unten_pfandrueckgabe(session, tmp_path: Path):
    note = _beleg(session, _pauli(session, tmp_path), "Lieferschein", "LS-9001")
    text = _pdf_text(note.pdf_path)
    assert "Pfandrückgabe" in text
    assert "Leergut zurück" not in text
    assert "-3,42 €" in text and "-4,50 €" in text
