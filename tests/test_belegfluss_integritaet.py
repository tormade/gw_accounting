"""Integritaets- und End-to-End-Tests fuer Belegfluss, Netto-Storno, SEPA-Ordner,
kaufmaennisches Runden, Zuschlaege, Excel-Vorlagen und Datenbank-Reset.
"""

from pathlib import Path

import openpyxl
import pytest
from facturx import get_xml_from_pdf
from pypdf import PdfReader
from sqlalchemy import text

from getraenkeladen_tool.kern.regeln.beleg import (
    BelegParameter,
    PfandRueckgabe,
    Position,
    berechne_beleg,
    berechne_mwst_zeile,
    nettopreis,
    verteile_mwst_auf_netto,
)
from getraenkeladen_tool.models import (
    CustomerContact,
    DocumentEvent,
    DocumentLine,
    OpenItem,
)
from getraenkeladen_tool.schemas import (
    CompanyProfileUpdate,
    CustomerCreate,
    DepositReturnCreate,
    DocumentCreate,
    DocumentLineItem,
    OrderCreate,
    OrderLineCreate,
    ProductCreate,
)
from getraenkeladen_tool.services import e_invoice_service
from getraenkeladen_tool.services.belegausgabe_service import beleg_ausgeben
from getraenkeladen_tool.services.company_profile_service import (
    ensure_company_profile_seeded,
    update_company_profile,
)
from getraenkeladen_tool.services.contact_service import record_contact
from getraenkeladen_tool.services.customer_service import create_customer, update_customer
from getraenkeladen_tool.services.data_admin_service import reset_all_data
from getraenkeladen_tool.services.document_archive_service import regenerate_document_asset
from getraenkeladen_tool.services.document_service import cancel_invoice, create_document
from getraenkeladen_tool.services.document_view_service import document_card_data
from getraenkeladen_tool.services.evaluation_service import invoice_register, quantities_by_article
from getraenkeladen_tool.services.excel_service import build_invoice_workbook
from getraenkeladen_tool.services.order_service import (
    create_order,
    create_order_delivery_order,
    create_order_invoice,
    delivery_note_content,
    list_order_overview,
)
from getraenkeladen_tool.services.product_service import create_product
from getraenkeladen_tool.services.sammelabrechnung_service import sammel_abrechnen, sammel_vorschau
from getraenkeladen_tool.services.settings_service import set_e_invoice_enabled, set_sepa_folder


def _pdf_text(path: str | Path) -> str:
    return "".join(page.extract_text() for page in PdfReader(path).pages)


def _enable_e_invoice(session) -> None:
    ensure_company_profile_seeded(session)
    update_company_profile(
        session,
        CompanyProfileUpdate(
            legal_name="Getränke Winklmeier GmbH",
            street="Moosburger Straße 49",
            postal_code="85406",
            city="Zolling",
            ust_id_nr="DE128091041",
            iban="DE71701696140000226831",
            bic="GENODEF1FSG",
        ),
    )
    set_e_invoice_enabled(session, True)


# --- 1. Kaufmaennisches Runden (ROUND_HALF_UP, wie Excel =ROUND) ---------------------


def test_kaufmaennisches_runden_statt_bankers_rounding():
    # 50 * 0.19 = 9.5 -> 10; 150 * 0.19 = 28.5 -> 29 (Banker's Rounding gaebe 28!)
    zeilen = verteile_mwst_auf_netto([(50, 0.19), (150, 0.19)])
    assert [z.mwst_cents for z in zeilen] == [10, 28] or sum(z.mwst_cents for z in zeilen) == 38
    einzeln = verteile_mwst_auf_netto([(150, 0.19)])
    assert einzeln[0].mwst_cents == 29
    negativ = verteile_mwst_auf_netto([(-150, 0.19)])
    assert negativ[0].mwst_cents == -29
    # 250 * 0.19 = 47.5 -> 48 (Banker's Rounding gaebe 48); 350 * 0.19 = 66.5 -> 67 (Banker gaebe 66!)
    assert verteile_mwst_auf_netto([(350, 0.19)])[0].mwst_cents == 67
    # Brutto -> Netto: 119 * 2.5 = 297.5? Pruefe exakten .5-Fall bei 19 %:
    # 595 / 1.19 = 500 exakt; bei 0.25 (25 %): 25 / 1.25 = 20; 5 / 2 = 2.5 -> 3
    assert nettopreis(5, 1.0) == 3
    assert berechne_mwst_zeile(5, 1.0).netto_cents == 3


# --- 2. Zuschlag als eigener line_type="surcharge" -----------------------------------


def test_zuschlag_zaehlt_nicht_in_anz_aber_in_summe():
    summen = berechne_beleg(
        positionen=[
            Position("Wasser 12x0,75", 4, 950, 330),
            Position("Stockwerkszuschlag", 1, 200, 0, ist_zuschlag=True),
        ],
        ruecknahmen=[],
        parameter=BelegParameter(),
    )
    assert summen.mengen_summe == 4
    assert summen.lieferwert_cents == 4 * (950 + 330) + 200
    assert summen.brutto_cents == 4 * 1280 + 200


def test_zuschlag_bleibt_ueber_lieferschein_rechnung_pdf_excel_storno_erhalten(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Büro Zuschlag GmbH",
            folder_path=str(tmp_path / "Kunden" / "Zuschlag"),
            address="Hauptstr. 1, 85354 Freising",
            payment_method="Überweisung",
            surcharge_label="Stockwerkszuschlag",
            surcharge_cents=250,
        ),
    )
    product = create_product(session, ProductCreate(name="Wasser 12x0,75", unit="Kiste", standard_price_cents=1000))
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-Z1",
            customer_id=customer.id,
            order_date="2026-12-01",
            delivery_date="2026-12-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=3, deposit_cents=330)],
        ),
    )
    ls = create_order_delivery_order(
        session,
        order.id,
        "LS-2026-000001",
        line_items=[
            DocumentLineItem(
                name="Wasser 12x0,75", quantity=3, unit_price_cents=1000, deposit_cents=330, product_id=product.id
            ),
            DocumentLineItem(name="Stockwerkszuschlag", quantity=1, unit_price_cents=250, is_surcharge=True),
        ],
    )
    ls_types = [line.line_type for line in ls.lines if line.line_type != "summary"]
    assert ls_types == ["position", "surcharge"]

    content = delivery_note_content(session, order.id)
    assert content is not None
    assert [item.is_surcharge for item in content.line_items] == [False, True]

    re = create_order_invoice(
        session,
        order.id,
        "RE-2026-000001",
        line_items=content.line_items,
        deposit_returns=content.deposit_returns,
        assets={"pdf", "excel"},
        document_date="2026-12-02",
    )
    wb = openpyxl.load_workbook(re.excel_path, data_only=False)
    sheet = wb.active
    # Zuschlagzeile in Zeile 14: keine Menge in Spalte A, Preis in D, Summe in E = D14
    assert sheet["A13"].value == 3
    assert sheet["A14"].value is None
    assert sheet["D14"].value == 2.5
    assert sheet["E14"].value == "=D14"

    # Artikel-Auswertung zaehlt Zuschlag nicht als Artikel
    articles = quantities_by_article(session, "2026-12-01", "2026-12-31")
    assert [a.name for a in articles] == ["Wasser 12x0,75"]
    assert articles[0].quantity == 3

    # Neu-Erzeugen + Storno behalten line_type="surcharge"
    Path(re.pdf_path).unlink()
    regenerate_document_asset(session, re.id, "pdf")
    assert "Stockwerkszuschlag" in _pdf_text(re.pdf_path)

    gs = cancel_invoice(session, re.id, "GS-2026-000001", document_date="2026-12-03")
    gs_types = [line.line_type for line in gs.lines if line.line_type != "summary"]
    assert gs_types == ["position", "surcharge"]


# --- 3. Netto-Storno ohne doppelten MwSt.-Abzug --------------------------------------


def test_storno_bei_netto_gewerbekunde_zieht_mwst_nicht_doppelt_ab(session, tmp_path: Path):
    _enable_e_invoice(session)
    customer = create_customer(
        session,
        CustomerCreate(
            name="Scott Netto AG",
            folder_path=str(tmp_path / "Kunden" / "Scott"),
            address="Zeppelinstr. 22c, 85748 Garching",
            payment_method="SEPA-Lastschrift",
            prices_net=True,
        ),
    )
    invoice = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-2026-000010",
            document_date="2026-12-01",
            delivery_date="2026-12-01",
            line_items=[
                DocumentLineItem(name="Showroom Parkring", quantity=0, unit_price_cents=0, is_heading=True),
                DocumentLineItem(
                    name="Adelh. naturell 12x0,75",
                    quantity=6,
                    unit_price_cents=1101,  # brutto -> 925 netto
                    deposit_cents=330,
                    note="Rampe 2",
                ),
                DocumentLineItem(name="Stockwerkszuschlag", quantity=1, unit_price_cents=238, is_surcharge=True),  # 200 netto
            ],
            deposit_returns=[DepositReturnCreate(name="Pfand 3,30", quantity=4, deposit_cents=330)],
            delivery_fee_enabled=True,
            delivery_fee_cents=590,  # -> 496 netto
        ),
    )
    inv_card = document_card_data(session, invoice.id)

    # Selbst wenn der Kunde spaeter auf Brutto umgestellt wird, muss das Storno
    # den Netto-Stand der Originalrechnung exakt aufheben.
    update_customer(
        session,
        customer.id,
        CustomerCreate(name=customer.name, folder_path=customer.folder_path, prices_net=False),
    )

    credit = cancel_invoice(session, invoice.id, "GS-2026-000010", document_date="2026-12-02")
    gs_card = document_card_data(session, credit.id)

    assert credit.prices_net is True
    assert (gs_card.netto_cents, gs_card.mwst_cents, gs_card.brutto_cents) == (
        inv_card.netto_cents,
        inv_card.mwst_cents,
        inv_card.brutto_cents,
    )
    # Heading, Vermerk und Zuschlag bleiben im Storno erhalten
    gs_lines = [line for line in credit.lines if line.line_type != "summary"]
    assert any(line.line_type == "heading" and line.name == "Showroom Parkring" for line in gs_lines)
    assert any(line.line_type == "position" and line.note == "Rampe 2" for line in gs_lines)
    assert any(line.line_type == "surcharge" and line.name == "Stockwerkszuschlag" for line in gs_lines)

    # E-Rechnung der Gutschrift (Type 381) hat exakt dieselben Betraege wie die Rechnung
    _name, inv_xml = get_xml_from_pdf(Path(invoice.pdf_path).read_bytes())
    _name, gs_xml = get_xml_from_pdf(Path(credit.pdf_path).read_bytes())
    assert f"<ram:GrandTotalAmount>{inv_card.brutto_cents / 100}</ram:GrandTotalAmount>" in inv_xml.decode("utf-8")
    assert f"<ram:GrandTotalAmount>{inv_card.brutto_cents / 100}</ram:GrandTotalAmount>" in gs_xml.decode("utf-8")
    assert "<ram:TypeCode>381</ram:TypeCode>" in gs_xml.decode("utf-8")

    # Auswertung ueber den Monat: Rechnung + Storno saldieren sich exakt auf 0
    rows = invoice_register(session, 2026, 12)
    assert sum(row.netto_cents for row in rows) == 0
    assert sum(row.mwst_cents for row in rows) == 0
    assert sum(row.brutto_cents for row in rows) == 0


# --- 4. SEPA-Ordner ueber den echten UI- und Sammelabrechnungs-Pfad (assets=set()) ---


def test_sepa_ordner_greift_bei_beleg_ausgeben_und_sammelabrechnung(session, tmp_path: Path):
    datev_dir = tmp_path / "DATEV"
    sepa_dir = tmp_path / "SEPA"
    set_sepa_folder(session, sepa_dir)

    customer = create_customer(
        session,
        CustomerCreate(
            name="SEPA UI GmbH",
            folder_path=str(tmp_path / "Kunden" / "SEPA UI"),
            address="Marktplatz 1, 85354 Freising",
            payment_method="SEPA-Lastschrift",
        ),
    )
    product = create_product(session, ProductCreate(name="Apfelschorle", unit="Kiste", standard_price_cents=1190))

    # Pfad A: Exakt wie die UI (InvoicePanel._create_document_for_order -> assets=set(), dann beleg_ausgeben)
    order1 = create_order(
        session,
        OrderCreate(
            order_number="AUF-S1",
            customer_id=customer.id,
            order_date="2026-12-01",
            delivery_date="2026-12-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=2, deposit_cents=330)],
        ),
    )
    inv1 = create_order_invoice(
        session,
        order1.id,
        "RE-2026-000020",
        assets=set(),
        document_date="2026-12-02",
        datev_upload_dir=datev_dir,
    )
    pdf1 = beleg_ausgeben(session, inv1.id, "pdf", datev_upload_dir=datev_dir)
    assert (datev_dir / "2026-12" / pdf1.name).is_file()
    assert (sepa_dir / "2026-12" / pdf1.name).is_file()

    # Erneutes Oeffnen darf keinen doppelten Event loggen
    beleg_ausgeben(session, inv1.id, "pdf", datev_upload_dir=datev_dir)
    sepa_events = session.query(DocumentEvent).filter_by(document_id=inv1.id, event="sepa_ordner").all()
    assert len(sepa_events) == 1

    # Pfad B: Sammelabrechnung ("Mehrere wie geliefert abrechnen")
    order2 = create_order(
        session,
        OrderCreate(
            order_number="AUF-S2",
            customer_id=customer.id,
            order_date="2026-12-01",
            delivery_date="2026-12-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=3, deposit_cents=330)],
        ),
    )
    ls2 = create_order_delivery_order(session, order2.id, "LS-2026-000020", assets=set())
    vorschlaege = sammel_vorschau(session, [ls2.id])
    rechnungen = sammel_abrechnen(session, vorschlaege, "2026-12-03", {"pdf"}, datev_upload_dir=datev_dir)
    assert len(rechnungen) == 1
    assert (datev_dir / "2026-12" / Path(rechnungen[0].pdf_path).name).is_file()
    assert (sepa_dir / "2026-12" / Path(rechnungen[0].pdf_path).name).is_file()


# --- 5. Netto-Kunden in Artikel-Auswertung & Bestelluebersicht -----------------------


def test_artikel_auswertung_und_bestelluebersicht_bei_netto_kunden(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Gewerbe Netto GmbH",
            folder_path=str(tmp_path / "Kunden" / "Gewerbe Netto"),
            payment_method="Überweisung",
            prices_net=True,
        ),
    )
    product = create_product(session, ProductCreate(name="Adelholzener", unit="Kiste", standard_price_cents=1190))
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-N1",
            customer_id=customer.id,
            order_date="2026-12-01",
            delivery_date="2026-12-02",
            lines=[OrderLineCreate(product_id=product.id, quantity=2, deposit_cents=330)],
        ),
    )
    # Bestelluebersicht: 2 * (1000 netto + 330 pfand netto) = 2660 netto -> + 19% (505) = 3165 brutto
    overview = list_order_overview(session)
    assert len(overview) == 1
    assert overview[0].total_cents == 3165

    create_order_invoice(
        session,
        order.id,
        "RE-2026-000030",
        assets=set(),
        document_date="2026-12-02",
    )
    # Artikel-Auswertung: 2 * 1000 = 2000 netto (nicht nochmal durch 1.19!)
    articles = quantities_by_article(session, "2026-12-01", "2026-12-31")
    assert len(articles) == 1
    assert articles[0].quantity == 2
    assert articles[0].netto_cents == 2000


# --- 6. Excel-Export mit voller Kunden-Vorlage (kein IndexError) + atomare PDF-Regen --


def test_excel_kunden_vorlage_mit_18_altzeilen_und_neuen_artikeln_stuerzt_nicht_ab(tmp_path: Path):
    # Erst eine Kunden-Excel mit 18 belegten Zeilen und 6 Pfandzeilen erzeugen
    template_path = tmp_path / "alt.xlsx"
    build_invoice_workbook(
        template_path,
        "Kunde Voll",
        "RE-ALT",
        [
            {"name": f"Alt-Artikel {i}", "quantity": 1, "unit_price_cents": 1000, "deposit_cents": 330}
            for i in range(1, 19)
        ],
        document_date="2026-11-01",
        deposit_returns=[
            {"name": f"Pfand {i}", "quantity": 1, "deposit_cents": 100 + i * 50}
            for i in range(1, 7)
        ],
    )
    # Neue Rechnung uebernimmt diese Vorlage, enthaelt aber 3 ganz neue Artikel und eine neue Pfandstufe
    out_path = tmp_path / "neu.xlsx"
    build_invoice_workbook(
        out_path,
        "Kunde Voll",
        "RE-NEU",
        [
            {"name": "Alt-Artikel 1", "quantity": 2, "unit_price_cents": 1000, "deposit_cents": 330},
            {"name": "Brandneu A", "quantity": 1, "unit_price_cents": 1200, "deposit_cents": 330},
            {"name": "Brandneu B", "quantity": 3, "unit_price_cents": 800, "deposit_cents": 150},
            {"name": "Stockwerkszuschlag", "quantity": 1, "unit_price_cents": 200, "deposit_cents": 0, "is_surcharge": True},
        ],
        document_date="2026-12-02",
        deposit_returns=[{"name": "Pfand Spezial", "quantity": 2, "deposit_cents": 480}],
        source_workbook_path=template_path,
    )
    assert out_path.is_file()
    wb = openpyxl.load_workbook(out_path, data_only=False)
    sheet = wb.active
    names = {sheet.cell(row=r, column=2).value for r in range(13, 31)}
    assert {"Alt-Artikel 1", "Brandneu A", "Brandneu B", "Stockwerkszuschlag"} <= names


def test_regenerate_pdf_laesst_alte_datei_bei_e_rechnung_fehler_unberuehrt(session, tmp_path: Path, monkeypatch):
    _enable_e_invoice(session)
    customer = create_customer(
        session,
        CustomerCreate(
            name="Atomar GmbH",
            folder_path=str(tmp_path / "Kunden" / "Atomar"),
            address="Markt 1, 85354 Freising",
            payment_method="Überweisung",
        ),
    )
    invoice = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number="RE-2026-000040",
            document_date="2026-12-01",
            delivery_date="2026-12-01",
            line_items=[DocumentLineItem(name="Wasser", quantity=2, unit_price_cents=1000)],
        ),
    )
    original_bytes = Path(invoice.pdf_path).read_bytes()

    def _kaputt(*_args, **_kwargs):
        raise RuntimeError("XSD Fehler simuliert")

    monkeypatch.setattr(e_invoice_service, "build_and_embed_invoice", _kaputt)
    with pytest.raises(RuntimeError, match="XSD Fehler"):
        regenerate_document_asset(session, invoice.id, "pdf")

    assert Path(invoice.pdf_path).read_bytes() == original_bytes


# --- 7. Datenbank-Reset & Foreign Keys -----------------------------------------------


def test_reset_all_data_loescht_auch_kundenkontakte_und_fk_sind_aktiv(session, tmp_path: Path):
    assert session.execute(text("PRAGMA foreign_keys")).scalar() == 1
    customer = create_customer(
        session,
        CustomerCreate(name="Kontakt Kunde", folder_path=str(tmp_path / "Kunden" / "Kontakt")),
    )
    record_contact(session, customer.id, "kein_bedarf", note="Will naechste Woche bestellen")
    assert session.query(CustomerContact).count() == 1

    reset_all_data(session)
    assert session.query(CustomerContact).count() == 0


# --- 8. End-to-End Gemischter Steuersatz (7 % + 19 %) ueber UI-Pfad -----------------


def test_end_to_end_gemischter_steuersatz_ui_pfad_und_storno(session, tmp_path: Path):
    _enable_e_invoice(session)
    datev_dir = tmp_path / "DATEV"
    customer = create_customer(
        session,
        CustomerCreate(
            name="Café Milch & Bier",
            folder_path=str(tmp_path / "Kunden" / "Cafe Milch"),
            address="Bahnhofstr. 3, 85354 Freising",
            payment_method="Überweisung",
        ),
    )
    milch = create_product(
        session, ProductCreate(name="H-Milch 12x1L", unit="Karton", standard_price_cents=1070, vat_rate_percent=7.0)
    )
    bier = create_product(
        session, ProductCreate(name="Helles 20x0,5", unit="Kiste", standard_price_cents=1785, vat_rate_percent=19.0)
    )
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-M1",
            customer_id=customer.id,
            order_date="2026-12-01",
            delivery_date="2026-12-02",
            lines=[
                OrderLineCreate(product_id=milch.id, quantity=2, deposit_cents=0, vat_rate_percent=7.0),
                OrderLineCreate(product_id=bier.id, quantity=1, deposit_cents=310, vat_rate_percent=19.0),
            ],
        ),
    )
    create_order_delivery_order(session, order.id, "LS-2026-000050", assets=set())
    content = delivery_note_content(session, order.id)
    invoice = create_order_invoice(
        session,
        order.id,
        "RE-2026-000050",
        line_items=content.line_items,
        deposit_returns=content.deposit_returns,
        assets=set(),
        document_date="2026-12-02",
        datev_upload_dir=datev_dir,
    )
    pdf_path = beleg_ausgeben(session, invoice.id, "pdf", datev_upload_dir=datev_dir)
    assert pdf_path.is_file()
    assert (datev_dir / "2026-12" / pdf_path.name).is_file()
    _name, xml_bytes = get_xml_from_pdf(pdf_path.read_bytes())
    xml_text = xml_bytes.decode("utf-8")
    assert "<ram:RateApplicablePercent>7.0</ram:RateApplicablePercent>" in xml_text
    assert "<ram:RateApplicablePercent>19.0</ram:RateApplicablePercent>" in xml_text

    inv_card = document_card_data(session, invoice.id)
    credit = cancel_invoice(session, invoice.id, "GS-2026-000050", assets=set(), document_date="2026-12-03")
    beleg_ausgeben(session, credit.id, "pdf", datev_upload_dir=datev_dir)
    gs_card = document_card_data(session, credit.id)
    assert (gs_card.brutto_cents, gs_card.netto_cents, gs_card.mwst_cents) == (
        inv_card.brutto_cents,
        inv_card.netto_cents,
        inv_card.mwst_cents,
    )
    assert session.query(OpenItem).filter_by(document_id=invoice.id).one().status == "storniert"
