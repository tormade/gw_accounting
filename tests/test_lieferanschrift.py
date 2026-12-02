"""Abweichende Lieferanschrift und Hinweis fuer den Lieferschein am Kundenstamm.

Anlass: Christianes Beispiele vom 30.11.2026. Acrelec bekommt die Rechnung an die
Einsteinstr. 12, geliefert wird in die Gutenbergstr. 5 (7.30 bis 16 Uhr). Bisher
stand das nur in der Excel-Datei des Kunden, im Programm gab es eine Anschrift.
"""

from pathlib import Path

from pypdf import PdfReader

from getraenkeladen_tool.kern.regeln.lieferanschrift import anschrift_auf_beleg, kopfhinweis
from getraenkeladen_tool.schemas import CustomerCreate, DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.customer_service import create_customer, update_customer
from getraenkeladen_tool.services.document_archive_service import regenerate_document_asset
from getraenkeladen_tool.services.document_service import create_document

RECHNUNGSANSCHRIFT = "Einsteinstr. 12, 85716 Unterschleißheim"
LIEFERANSCHRIFT = "Gutenbergstr. 5, 85716 Unterschleißheim"


# --- Kernregel -------------------------------------------------------------------


def test_lieferschein_traegt_die_lieferanschrift():
    assert anschrift_auf_beleg("Lieferschein", RECHNUNGSANSCHRIFT, LIEFERANSCHRIFT) == LIEFERANSCHRIFT


def test_ohne_lieferanschrift_bleibt_die_kundenanschrift():
    assert anschrift_auf_beleg("Lieferschein", RECHNUNGSANSCHRIFT, None) == RECHNUNGSANSCHRIFT
    assert anschrift_auf_beleg("Lieferschein", RECHNUNGSANSCHRIFT, "   ") == RECHNUNGSANSCHRIFT


def test_rechnung_geht_immer_an_die_kundenanschrift():
    assert anschrift_auf_beleg("Rechnung", RECHNUNGSANSCHRIFT, LIEFERANSCHRIFT) == RECHNUNGSANSCHRIFT
    assert anschrift_auf_beleg("Gutschrift", RECHNUNGSANSCHRIFT, LIEFERANSCHRIFT) == RECHNUNGSANSCHRIFT


def test_rechnung_nennt_die_abweichende_lieferanschrift_oben_rechts():
    hinweis = kopfhinweis("Rechnung", RECHNUNGSANSCHRIFT, LIEFERANSCHRIFT, None)
    assert hinweis == "Lieferadresse:\nGutenbergstr. 5\n85716 Unterschleißheim"


def test_rechnung_haengt_einen_vorhandenen_hinweis_an():
    hinweis = kopfhinweis("Rechnung", RECHNUNGSANSCHRIFT, LIEFERANSCHRIFT, "7.30 bis 16 Uhr")
    assert hinweis == "Lieferadresse:\nGutenbergstr. 5\n85716 Unterschleißheim\n7.30 bis 16 Uhr"


def test_gleiche_lieferanschrift_ist_keine_abweichung():
    assert kopfhinweis("Rechnung", RECHNUNGSANSCHRIFT, f" {RECHNUNGSANSCHRIFT} ", None) is None
    assert anschrift_auf_beleg("Lieferschein", RECHNUNGSANSCHRIFT, RECHNUNGSANSCHRIFT) == RECHNUNGSANSCHRIFT


def test_lieferschein_zeigt_oben_rechts_nur_den_hinweis():
    assert kopfhinweis("Lieferschein", RECHNUNGSANSCHRIFT, LIEFERANSCHRIFT, "7.30 bis 16 Uhr") == "7.30 bis 16 Uhr"
    assert kopfhinweis("Lieferschein", RECHNUNGSANSCHRIFT, LIEFERANSCHRIFT, "  ") is None


# --- Belegfluss --------------------------------------------------------------------


def _acrelec(session, tmp_path: Path, **fields):
    return create_customer(
        session,
        CustomerCreate(
            name="Acrelec GmbH",
            folder_path=str(tmp_path / "Kunden" / "Acrelec"),
            payment_method="Überweisung",
            address=RECHNUNGSANSCHRIFT,
            delivery_address=LIEFERANSCHRIFT,
            delivery_document_note="7.30 bis 16 Uhr",
            **fields,
        ),
    )


def _beleg(session, customer, document_type: str, number: str, delivery_comment: str | None = None):
    return create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type=document_type,
            document_number=number,
            delivery_date="2026-11-30",
            delivery_comment=delivery_comment,
            line_items=[DocumentLineItem(name="Paulaner Spezi 20x0,5", quantity=1, unit_price_cents=1980, deposit_cents=310)],
        ),
    )


def _pdf_text(pdf_path: str) -> str:
    return "".join(page.extract_text() for page in PdfReader(pdf_path).pages)


def test_kunde_speichert_lieferanschrift_und_lieferscheinhinweis(session, tmp_path: Path):
    customer = _acrelec(session, tmp_path)
    assert customer.delivery_address == LIEFERANSCHRIFT
    assert customer.delivery_document_note == "7.30 bis 16 Uhr"


def test_lieferschein_pdf_mit_lieferanschrift(session, tmp_path: Path):
    customer = _acrelec(session, tmp_path)
    note = _beleg(session, customer, "Lieferschein", "LS-8001", delivery_comment="7.30 bis 16 Uhr")

    assert note.delivery_address == LIEFERANSCHRIFT
    text = _pdf_text(note.pdf_path)
    assert "Gutenbergstr. 5" in text
    assert "Einsteinstr. 12" not in text
    assert "7.30 bis 16 Uhr" in text


def test_rechnung_pdf_an_rechnungsanschrift_mit_lieferadresse(session, tmp_path: Path):
    customer = _acrelec(session, tmp_path)
    invoice = _beleg(session, customer, "Rechnung", "RE-8002")

    text = _pdf_text(invoice.pdf_path)
    assert "Einsteinstr. 12" in text
    assert "Lieferadresse:" in text
    assert "Gutenbergstr. 5" in text


def test_kunde_ohne_lieferanschrift_wie_bisher(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(name="Pauli", folder_path=str(tmp_path / "Kunden" / "Pauli"), address="Mariannenweg 10, 85716 Unterschleißheim"),
    )
    note = _beleg(session, customer, "Lieferschein", "LS-8003")
    invoice = _beleg(session, customer, "Rechnung", "RE-8003")

    assert note.delivery_address is None
    assert "Mariannenweg 10" in _pdf_text(note.pdf_path)
    assert "Lieferadresse" not in _pdf_text(invoice.pdf_path)


def test_neu_erzeugter_lieferschein_nutzt_die_gespeicherte_lieferanschrift(session, tmp_path: Path):
    customer = _acrelec(session, tmp_path)
    note = _beleg(session, customer, "Lieferschein", "LS-8004")

    update_customer(
        session,
        customer.id,
        CustomerCreate(
            name="Acrelec GmbH",
            folder_path=customer.folder_path,
            address=RECHNUNGSANSCHRIFT,
            delivery_address="Neue Str. 1, 85716 Unterschleißheim",
        ),
    )
    Path(note.pdf_path).unlink()
    regenerate_document_asset(session, note.id, "pdf")

    text = _pdf_text(note.pdf_path)
    assert "Gutenbergstr. 5" in text
    assert "Neue Str. 1" not in text


def test_ladeliste_fuehrt_den_fahrer_zur_lieferanschrift(session, tmp_path: Path):
    from getraenkeladen_tool.services.daily_print_service import build_daily_print

    customer = _acrelec(session, tmp_path)
    create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Lieferschein",
            document_number="LS-8005",
            delivery_date="2026-11-30",
            line_items=[DocumentLineItem(name="Paulaner Spezi 20x0,5", quantity=1, unit_price_cents=1980)],
        ),
        assets=set(),
    )

    path = build_daily_print(session, "2026-11-30", tmp_path / "Tagesdruck")

    first_page = PdfReader(path).pages[0].extract_text()
    assert "Gutenbergstr. 5" in first_page
    assert "Einsteinstr. 12" not in first_page


def _qt():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_lieferschein_schlaegt_den_hinweis_aus_dem_kundenstamm_vor():
    from types import SimpleNamespace

    _qt()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    panel = DeliveryNotePanel(session_factory=None)
    mit = SimpleNamespace(customer=SimpleNamespace(delivery_document_note="7.30 bis 16 Uhr", delivery_notes="meldet sich"))
    ohne = SimpleNamespace(customer=SimpleNamespace(delivery_document_note=None, delivery_notes="meldet sich"))
    assert panel._default_note_for_order(mit) == "7.30 bis 16 Uhr"
    # Die internen Lieferhinweise kommen weiterhin nicht aufs Papier.
    assert panel._default_note_for_order(ohne) == ""


def test_kundenmaske_speichert_lieferanschrift_und_hinweis():
    _qt()
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    panel = CustomerPanel(session_factory=None)
    panel.customer_name.setText("Acrelec GmbH")
    panel.folder_path.setText("Kunden/Acrelec")
    panel.address.setText(RECHNUNGSANSCHRIFT)
    panel.delivery_address.setText(f" {LIEFERANSCHRIFT} ")
    panel.delivery_document_note.setText("7.30 bis 16 Uhr")

    payload = panel._payload_from_form()
    assert payload.delivery_address == LIEFERANSCHRIFT
    assert payload.delivery_document_note == "7.30 bis 16 Uhr"
