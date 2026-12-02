"""Paket C: Netto-Preise fuer Gewerbekunden (Christiane, 30.11.2026, Beispiel Scott).

Rechtslage (Recherche 30.11.2026, kein Steuerrat): Mehrwegpfand ist eine
Nebenleistung und teilt den Steuersatz der Ware (BMF 05.11.2013); im Zwischenhandel
wird Pfand ueblicherweise netto zuzueglich USt. berechnet (IHK). Deshalb bleibt der
Pfandbetrag beim Nennwert und gilt als netto, die MwSt. kommt obendrauf.

Golden aus Scotts Rechnung 2611643: Lieferwert netto 417,74, Pfandrueckgabe -61,60,
Netto 356,14, MwSt 67,67, Brutto 423,81.
"""

from pathlib import Path

from pypdf import PdfReader

from getraenkeladen_tool.kern.regeln.beleg import BelegParameter, PfandRueckgabe, Position, berechne_beleg, nettopreis
from getraenkeladen_tool.schemas import CustomerCreate, DepositReturnCreate, DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.document_archive_service import regenerate_document_asset
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.document_view_service import document_card_data

# (Name, Menge, Nettopreis laut Scott-Rechnung, Pfand)
SCOTT = [
    ("Adelh. naturell 12x0,75", 6, 925, 330),
    ("Adelh. sanft 12x0,75", 6, 925, 330),
    ("Labertaler Steph.classic 12x0,7", 4, 925, 450),
    ("Paulaner Spezi 20x0,5", 1, 1874, 310),
    ("Coca Cola 20x0,5 Gl", 1, 2168, 450),
    ("Coca Cola light 20x0,5 Gl", 2, 2168, 450),
    ("Adelh. Sport Lemon 12x0,5 PET", 4, 1067, 330),
    ("Adelh. Sport Orange 12x0,5 PET", 2, 1067, 330),
    ("Adelh. Apfelschorle 12x0,5 PET", 2, 1067, 330),
]
RUECKGABE = [("Pfand 3,10", 1, 310), ("Pfand 3,30", 15, 330), ("Pfand 4,50", 2, 450)]


def _brutto(netto_cents: int) -> int:
    """Der Brutto-Artikelpreis im Stamm, der genau Scotts Nettopreis ergibt."""
    return round(netto_cents * 1.19)


def test_nettopreis_aus_dem_bruttopreis_des_stamms():
    assert nettopreis(1101, 0.19) == 925
    assert nettopreis(2480, 0.19) == 2084  # Coca Cola Zero 24x0,33
    for _name, _menge, netto, _pfand in SCOTT:
        assert nettopreis(_brutto(netto), 0.19) == netto


def test_kern_scott_golden():
    summen = berechne_beleg(
        [Position(name, menge, netto, pfand) for name, menge, netto, pfand in SCOTT],
        [PfandRueckgabe(name, menge, pfand) for name, menge, pfand in RUECKGABE],
        BelegParameter(preise_netto=True),
    )
    assert summen.lieferwert_cents == 41774
    assert summen.pfand_rueckgabe_cents == -6160
    assert summen.netto_cents == 35614
    assert summen.mwst_cents == 6767
    assert summen.brutto_cents == 42381
    assert sum(zeile.mwst_cents for zeile in summen.zeilen) == 6767
    assert sum(zeile.netto_cents for zeile in summen.zeilen) == 35614


def test_netto_mit_sieben_prozent_je_satz():
    summen = berechne_beleg(
        [Position("H-Milch", 1, 1000, 0, 0.07), Position("Wasser", 1, 1000, 0, 0.19)],
        [],
        BelegParameter(preise_netto=True),
    )
    assert summen.netto_cents == 2000
    assert summen.mwst_cents == 70 + 190
    assert summen.brutto_cents == 2260


def test_brutto_beleg_bleibt_wie_bisher():
    # Metzgerei-Karl-Zeilenprobe: 3 x (10,48 + 3,10) = 40,74 brutto.
    summen = berechne_beleg([Position("Frucade Colamix", 3, 1048, 310)], [], BelegParameter())
    assert summen.brutto_cents == 4074
    assert summen.netto_cents == round(4074 / 1.19)


def _scott(session, tmp_path):
    return create_customer(
        session,
        CustomerCreate(
            name="Scott Sports AG",
            folder_path=str(tmp_path / "Kunden" / "Scott"),
            address="Zeppelinstrasse 22c, 85748 Garching-Hochbrück",
            payment_method="SEPA-Lastschrift",
            prices_net=True,
        ),
    )


def _rechnung(session, customer, nummer="2611643"):
    return create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number=nummer,
            delivery_date="2026-11-30",
            line_items=[
                DocumentLineItem(name=name, quantity=menge, unit_price_cents=_brutto(netto), deposit_cents=pfand)
                for name, menge, netto, pfand in SCOTT
            ],
            deposit_returns=[DepositReturnCreate(name=name, quantity=menge, deposit_cents=pfand) for name, menge, pfand in RUECKGABE],
        ),
    )


def _pdf_text(path) -> str:
    return "".join(page.extract_text() for page in PdfReader(path).pages)


def test_scott_rechnung_im_programm(session, tmp_path: Path):
    invoice = _rechnung(session, _scott(session, tmp_path))

    assert invoice.prices_net is True
    text = _pdf_text(invoice.pdf_path)
    assert "Ihr Lieferwert netto" in text
    assert "417,74 €" in text
    assert "9,25 €" in text  # Nettopreis je Kiste, nicht der Bruttopreis 11,01
    assert "356,14 €" in text
    assert "zuzügl. 19% Mehrwertsteuer" in text
    assert "67,67 €" in text
    assert "423,81 €" in text

    card = document_card_data(session, invoice.id)
    assert (card.brutto_cents, card.netto_cents, card.mwst_cents) == (42381, 35614, 6767)


def test_scott_rechnung_neu_erzeugt_bleibt_gleich(session, tmp_path: Path):
    invoice = _rechnung(session, _scott(session, tmp_path), "2611644")
    Path(invoice.pdf_path).unlink()
    regenerate_document_asset(session, invoice.id, "pdf")
    text = _pdf_text(invoice.pdf_path)
    assert "356,14 €" in text and "423,81 €" in text


def test_offener_posten_ist_der_bruttobetrag(session, tmp_path: Path):
    from getraenkeladen_tool.models import OpenItem

    invoice = _rechnung(session, _scott(session, tmp_path), "2611646")
    open_item = session.query(OpenItem).filter_by(document_id=invoice.id).one()
    assert open_item.amount_cents == 42381


def test_e_rechnung_scott_netto(session, tmp_path: Path):
    from facturx import get_xml_from_pdf

    from getraenkeladen_tool.schemas import CompanyProfileUpdate
    from getraenkeladen_tool.services.company_profile_service import ensure_company_profile_seeded, update_company_profile
    from getraenkeladen_tool.services.settings_service import set_e_invoice_enabled

    customer = _scott(session, tmp_path)
    ensure_company_profile_seeded(session)
    update_company_profile(
        session,
        CompanyProfileUpdate(
            legal_name="Getränke Winklmeier",
            street="Moosburger Straße 49",
            postal_code="85406",
            city="Zolling",
            ust_id_nr="DE128091041",
            iban="DE71701696140000226831",
        ),
    )
    set_e_invoice_enabled(session, True)
    invoice = _rechnung(session, customer, "2611647")
    with open(invoice.pdf_path, "rb") as handle:
        xml = get_xml_from_pdf(handle.read())[1].decode("utf-8")
    assert "<ram:TaxBasisTotalAmount>356.14</ram:TaxBasisTotalAmount>" in xml
    assert '<ram:TaxTotalAmount currencyID="EUR">67.67</ram:TaxTotalAmount>' in xml
    assert "<ram:GrandTotalAmount>423.81</ram:GrandTotalAmount>" in xml
