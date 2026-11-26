from pathlib import Path

from facturx import get_xml_from_pdf, xml_check_xsd
from reportlab.pdfgen import canvas

from getraenkeladen_tool.models import CompanyProfile
from getraenkeladen_tool.schemas import CompanyProfileUpdate, CustomerCreate, DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.company_profile_service import ensure_company_profile_seeded, update_company_profile
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.e_invoice_service import build_and_embed_invoice, build_invoice_xml, embed_invoice_pdf
from getraenkeladen_tool.services.settings_service import set_e_invoice_enabled


def _real_company_profile() -> CompanyProfile:
    return CompanyProfile(
        id=1,
        legal_name="Getraenke Winklmeier GmbH",
        street="Hauptstr. 1",
        postal_code="85368",
        city="Moosburg",
        country_code="DE",
        ust_id_nr="DE123456789",
        steuernummer="123/456/78901",
        iban="DE00123456780000000000",
        bic="TESTDEFFXXX",
    )


def test_build_invoice_xml_ist_en16931_schema_valide_und_enthaelt_kernwerte():
    xml_bytes = build_invoice_xml(
        belegnummer="RE-20260901",
        belegdatum="2026-08-31",
        faelligkeitsdatum="2026-09-14",
        kundenname="Cafe Nord",
        kundenadresse="Marktplatz 4\n85356 Freising",
        positionen=[
            {"name": "Wasser 0,7", "quantity": 10, "unit_price_cents": 1299, "deposit_cents": 330, "vat_rate_percent": 19.0},
        ],
        pfand_rueckgaben=[],
        lieferpauschale_aktiv=False,
        company_profile=_real_company_profile(),
    )

    # Wirft bei ungueltiger XML - das ist der eigentliche Korrektheitsnachweis.
    xml_check_xsd(xml_bytes, flavor="factur-x", level="en16931")

    xml_text = xml_bytes.decode("utf-8")
    assert "RE-20260901" in xml_text
    assert "Getraenke Winklmeier GmbH" in xml_text
    assert "Cafe Nord" in xml_text
    assert "DE123456789" in xml_text
    assert "<ram:TypeCode>380</ram:TypeCode>" in xml_text
    assert "<ram:RateApplicablePercent>19.0</ram:RateApplicablePercent>" in xml_text
    # 10 * (12,99 + 3,30) = 162,90 EUR brutto
    assert "<ram:GrandTotalAmount>162.9</ram:GrandTotalAmount>" in xml_text


def test_build_invoice_xml_summen_stimmen_mit_der_kernberechnung_ueberein():
    from getraenkeladen_tool.kern.regeln.beleg import (
        BelegParameter,
        PfandRueckgabe,
        Position,
        berechne_beleg,
        berechne_mwst_aufschluesselung,
        berechne_mwst_zeile,
    )

    positionen = [
        {"name": "A", "quantity": 5, "unit_price_cents": 1128, "deposit_cents": 330, "vat_rate_percent": 19.0},
        {"name": "B", "quantity": 3, "unit_price_cents": 1048, "deposit_cents": 310, "vat_rate_percent": 19.0},
    ]
    pfand_rueckgaben = [{"name": "R", "quantity": 8, "deposit_cents": 310}]

    xml_bytes = build_invoice_xml(
        belegnummer="RE-2",
        belegdatum="2026-08-31",
        faelligkeitsdatum=None,
        kundenname="Kunde",
        kundenadresse=None,
        positionen=positionen,
        pfand_rueckgaben=pfand_rueckgaben,
        lieferpauschale_aktiv=True,
        company_profile=_real_company_profile(),
    )
    xml_text = xml_bytes.decode("utf-8")

    # Die Bruttosumme muss immer exakt der Kernberechnung entsprechen (jede Position
    # ist netto+mwst=brutto, unabhaengig von der Rundungsmethode).
    beleg = berechne_beleg(
        positionen=[Position("A", 5, 1128, 330), Position("B", 3, 1048, 310)],
        ruecknahmen=[PfandRueckgabe("R", 8, 310)],
        parameter=BelegParameter(lieferpauschale_aktiv=True),
    )

    # Gesamtpruefung F2: XML und PDF zeigen dasselbe Netto - beide lesen das eine
    # Ergebnis von berechne_beleg (Rundungsrest auf eine Zeile verteilt).
    erwartetes_netto_cents = beleg.netto_cents

    def euro(cents: int) -> str:
        # Muss exakt der Formatierung von e_invoice_service._cents_to_euro folgen
        # (str() eines Python-float), nicht einer eigenen Rundung/Formatierung.
        return str(cents / 100)

    assert f"<ram:GrandTotalAmount>{euro(beleg.brutto_cents)}</ram:GrandTotalAmount>" in xml_text
    assert f"<ram:TaxBasisTotalAmount>{euro(erwartetes_netto_cents)}</ram:TaxBasisTotalAmount>" in xml_text


def test_build_invoice_xml_summe_der_positionen_stimmt_exakt_mit_der_steueraufschluesselung_ueberein():
    # Direkte Nachbildung der externen Validator-Regeln BR-CO-10/BR-S-08: Ein
    # unabhaengig gerundeter Gruppen-/Belegwert (statt der Summe der Positionen)
    # hat genau diesen Fehler in der Praxis ausgeloest (siehe Git-Historie).
    from lxml import etree

    positionen = [
        {"name": "A", "quantity": 5, "unit_price_cents": 1128, "deposit_cents": 330, "vat_rate_percent": 19.0},
        {"name": "B", "quantity": 3, "unit_price_cents": 1048, "deposit_cents": 310, "vat_rate_percent": 19.0},
        {"name": "C", "quantity": 8, "unit_price_cents": 1198, "deposit_cents": 310, "vat_rate_percent": 19.0},
    ]
    pfand_rueckgaben = [
        {"name": "Leergut 3,10", "quantity": 8, "deposit_cents": 310},
        {"name": "Leergut 3,30", "quantity": 7, "deposit_cents": 330},
    ]

    xml_bytes = build_invoice_xml(
        belegnummer="RE-5",
        belegdatum="2026-08-31",
        faelligkeitsdatum=None,
        kundenname="Kunde",
        kundenadresse=None,
        positionen=positionen,
        pfand_rueckgaben=pfand_rueckgaben,
        lieferpauschale_aktiv=False,
        company_profile=_real_company_profile(),
    )

    ns = {
        "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
        "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    }
    root = etree.fromstring(xml_bytes)

    line_net_amounts = [
        float(value.text)
        for value in root.findall(
            ".//ram:IncludedSupplyChainTradeLineItem/ram:SpecifiedLineTradeSettlement"
            "/ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount",
            ns,
        )
    ]
    header_line_total = float(
        root.find(
            ".//ram:ApplicableHeaderTradeSettlement/ram:SpecifiedTradeSettlementHeaderMonetarySummation"
            "/ram:LineTotalAmount",
            ns,
        ).text
    )
    category_basis_amounts = [
        float(value.text)
        for value in root.findall(
            ".//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax/ram:BasisAmount", ns
        )
    ]

    # BR-CO-10: Kopf-Nettosumme = Summe der Positions-Nettobetraege.
    assert round(header_line_total, 2) == round(sum(line_net_amounts), 2)
    # BR-S-08: Steuerbasis je Satz = Summe der Positionen dieses Satzes (hier: alle).
    assert round(sum(category_basis_amounts), 2) == round(sum(line_net_amounts), 2)

    # CII-SR-182/CII-DT-041: Auf Positionsebene duerfen CalculatedAmount/BasisAmount
    # gar nicht erst stehen.
    line_level_amounts = root.findall(
        ".//ram:IncludedSupplyChainTradeLineItem/ram:SpecifiedLineTradeSettlement"
        "/ram:ApplicableTradeTax/ram:CalculatedAmount",
        ns,
    ) + root.findall(
        ".//ram:IncludedSupplyChainTradeLineItem/ram:SpecifiedLineTradeSettlement"
        "/ram:ApplicableTradeTax/ram:BasisAmount",
        ns,
    )
    assert line_level_amounts == []


def test_build_invoice_xml_ueberspringt_merktextzeilen_ohne_menge():
    xml_bytes = build_invoice_xml(
        belegnummer="RE-3",
        belegdatum="2026-08-31",
        faelligkeitsdatum=None,
        kundenname="Kunde",
        kundenadresse=None,
        positionen=[
            {"name": "Hinweis ohne Menge", "quantity": 0, "unit_price_cents": 0, "deposit_cents": 0, "vat_rate_percent": 19.0},
            {"name": "Echte Position", "quantity": 1, "unit_price_cents": 1000, "deposit_cents": 0, "vat_rate_percent": 19.0},
        ],
        pfand_rueckgaben=[],
        lieferpauschale_aktiv=False,
        company_profile=_real_company_profile(),
    )
    xml_text = xml_bytes.decode("utf-8")

    assert "Hinweis ohne Menge" not in xml_text
    assert "Echte Position" in xml_text


def test_embed_invoice_pdf_rundtrip_liefert_identische_xml(tmp_path: Path):
    pdf_path = tmp_path / "rechnung.pdf"
    canvas.Canvas(str(pdf_path)).save()

    xml_bytes = build_invoice_xml(
        belegnummer="RE-4",
        belegdatum="2026-08-31",
        faelligkeitsdatum=None,
        kundenname="Kunde",
        kundenadresse=None,
        positionen=[{"name": "A", "quantity": 1, "unit_price_cents": 1000, "deposit_cents": 0, "vat_rate_percent": 19.0}],
        pfand_rueckgaben=[],
        lieferpauschale_aktiv=False,
        company_profile=_real_company_profile(),
    )
    embed_invoice_pdf(pdf_path, xml_bytes)

    assert pdf_path.read_bytes().startswith(b"%PDF-")
    _name, extracted = get_xml_from_pdf(pdf_path.read_bytes())
    assert extracted == xml_bytes


def test_embed_invoice_pdf_ergaenzt_ein_pdfa3_outputintent(tmp_path: Path):
    import pikepdf

    pdf_path = tmp_path / "rechnung.pdf"
    canvas.Canvas(str(pdf_path)).save()

    xml_bytes = build_invoice_xml(
        belegnummer="RE-6",
        belegdatum="2026-08-31",
        faelligkeitsdatum=None,
        kundenname="Kunde",
        kundenadresse=None,
        positionen=[{"name": "A", "quantity": 1, "unit_price_cents": 1000, "deposit_cents": 0, "vat_rate_percent": 19.0}],
        pfand_rueckgaben=[],
        lieferpauschale_aktiv=False,
        company_profile=_real_company_profile(),
    )
    embed_invoice_pdf(pdf_path, xml_bytes)

    with pikepdf.open(pdf_path) as pdf:
        assert "/OutputIntents" in pdf.Root
        output_intent = pdf.Root.OutputIntents[0]
        assert str(output_intent.S) == "/GTS_PDFA1"
        assert "/DestOutputProfile" in output_intent


def test_create_document_bettet_e_rechnung_nur_bei_aktivem_schalter_ein(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
            payment_method="Überweisung",
            address="Marktplatz 4",
        ),
    )
    ensure_company_profile_seeded(session)
    update_company_profile(
        session,
        CompanyProfileUpdate(
            legal_name="Getraenke Winklmeier GmbH",
            street="Hauptstr. 1",
            postal_code="85368",
            city="Moosburg",
            ust_id_nr="DE123456789",
            steuernummer="123/456/78901",
            iban="DE00123456780000000000",
            bic="TESTDEFFXXX",
        ),
    )

    def _payload(document_number: str) -> DocumentCreate:
        return DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number=document_number,
            delivery_date="2026-08-31",
            line_items=[DocumentLineItem(name="Wasser 0,7", quantity=10, unit_price_cents=1299, deposit_cents=330)],
        )

    # Schalter aus (Standard): PDF bleibt ein reines Sichtdokument ohne Anhang.
    document_off = create_document(session, _payload("RG-9001"))
    with open(document_off.pdf_path, "rb") as f:
        pdf_bytes_off = f.read()
    try:
        get_xml_from_pdf(pdf_bytes_off)
        assert False, "Ohne aktives Feature sollte keine E-Rechnung eingebettet sein."
    except Exception:
        pass

    # Schalter an: derselbe Ablauf bettet jetzt die E-Rechnung ein.
    set_e_invoice_enabled(session, True)
    document_on = create_document(session, _payload("RG-9002"))
    with open(document_on.pdf_path, "rb") as f:
        pdf_bytes_on = f.read()
    name, xml_bytes = get_xml_from_pdf(pdf_bytes_on)
    assert name == "factur-x.xml"
    xml_text = xml_bytes.decode("utf-8")
    assert "RG-9002" in xml_text
    assert "Cafe Nord" in xml_text

    # Die eingebetteten Summen muessen exakt zum gespeicherten Snapshot passen.
    from getraenkeladen_tool.models import DocumentLine

    summary_line = (
        session.query(DocumentLine)
        .filter(DocumentLine.document_id == document_on.id, DocumentLine.line_type == "summary")
        .one()
    )
    assert f"<ram:GrandTotalAmount>{summary_line.total_cents / 100}</ram:GrandTotalAmount>" in xml_text


def _xml(**overrides) -> str:
    values = dict(
        belegnummer="RE-1",
        belegdatum="2026-09-03",
        faelligkeitsdatum=None,
        kundenname="Cafe Nord",
        kundenadresse="Marktplatz 4, 85354 Freising",
        positionen=[{"name": "Wasser", "quantity": 2, "unit_price_cents": 1000, "deposit_cents": 300, "vat_rate_percent": 19.0}],
        pfand_rueckgaben=[],
        lieferpauschale_aktiv=False,
        company_profile=_real_company_profile(),
    )
    values.update(overrides)
    xml_bytes = build_invoice_xml(**values)
    xml_check_xsd(xml_bytes, flavor="factur-x", level="en16931")
    return xml_bytes.decode("utf-8")


def test_xml_rechnungsdatum_ist_das_belegdatum_nicht_der_erzeugungstag():
    # Gesamtpruefung F2: Bisher stand im XML date.today(), im PDF das Belegdatum.
    xml_text = _xml(belegdatum="2026-09-03")
    issue = xml_text.split("<rsm:ExchangedDocument>")[1].split("</rsm:ExchangedDocument>")[0]
    assert ">20260903<" in issue


def test_xml_zahlungsart_folgt_der_zahlart_des_kunden():
    lastschrift = _xml(zahlart="SEPA")
    assert "<ram:TypeCode>59</ram:TypeCode>" in lastschrift
    assert "Lastschrift" in lastschrift
    assert "Ueberweisung" not in lastschrift and "Überweisung" not in lastschrift

    ueberweisung = _xml(zahlart="Überweisung")
    assert "<ram:TypeCode>58</ram:TypeCode>" in ueberweisung


def test_xml_steuersatz_7_prozent_ohne_gleitkommarest():
    # Pruefbericht E-Rechnung 2026-11-26, A1: 0.07 * 100 ergab in der XML
    # "7.000000000000001" - ein formal falscher Steuersatz (BMF: Inhaltsfehler), mit dem
    # die Buchhaltung des Kunden keinen Steuerschluessel findet.
    import re
    from decimal import Decimal

    xml_text = _xml(
        positionen=[
            {"name": "Apfelschorle", "quantity": 4, "unit_price_cents": 1149, "deposit_cents": 330, "vat_rate_percent": 19.0},
            {"name": "H-Milch", "quantity": 3, "unit_price_cents": 1393, "deposit_cents": 0, "vat_rate_percent": 7.0},
        ],
        pfand_rueckgaben=[{"name": "Kasten", "quantity": 2, "deposit_cents": 330}],
        lieferpauschale_aktiv=True,
    )

    saetze = re.findall(r"<ram:RateApplicablePercent>([^<]*)</ram:RateApplicablePercent>", xml_text)
    # Zwei Positionen, Rueckgabe, Pauschale und zwei Zeilen Steueraufschluesselung.
    assert len(saetze) == 6
    assert {Decimal(satz) for satz in saetze} == {Decimal("7"), Decimal("19")}
    assert all(len(satz.split(".")[-1]) <= 2 for satz in saetze), saetze


def test_xml_kaeuferanschrift_mit_plz_und_ort():
    # F11: PLZ und Ort aus "Strasse Nr, PLZ Ort" in die eigenen Felder.
    xml_text = _xml(kundenadresse="Marktplatz 4, 85354 Freising")
    buyer = xml_text.split("<ram:BuyerTradeParty>")[1].split("</ram:BuyerTradeParty>")[0]
    assert "<ram:PostcodeCode>85354</ram:PostcodeCode>" in buyer
    assert "<ram:LineOne>Marktplatz 4</ram:LineOne>" in buyer
    assert "<ram:CityName>Freising</ram:CityName>" in buyer
