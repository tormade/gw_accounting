"""Rechnungsbezug: allgemeine Referenzfelder fuer E-Rechnung und PDF.

Anlass: WISAG (Lieferanten-Doku vom 18.06.2026) ordnet jede E-Rechnung ueber
Kostenstelle oder Bestellnummer zu (BT-10/BT-13/BT-19) und lehnt sonst ab. Die
Felder sind aber EN-16931-Standard und fuer jeden Kunden gleich - es gibt kein
eigenes WISAG-Format.
"""

from pathlib import Path

from facturx import get_xml_from_pdf, xml_check_xsd
from pypdf import PdfReader

from getraenkeladen_tool.kern.regeln.rechnungsbezug import Rechnungsbezug, fehlende_bestellnummer
from getraenkeladen_tool.models import CompanyProfile, Document
from getraenkeladen_tool.schemas import CompanyProfileUpdate, CustomerCreate, DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.company_profile_service import ensure_company_profile_seeded, update_company_profile
from getraenkeladen_tool.services.customer_service import create_customer, update_customer
from getraenkeladen_tool.services.document_archive_service import regenerate_document_asset
from getraenkeladen_tool.services.document_service import cancel_invoice, create_document
from getraenkeladen_tool.services.e_invoice_service import build_invoice_xml
from getraenkeladen_tool.services.settings_service import set_e_invoice_enabled


WISAG_NAME = "WISAG Facility Service Süd GmbH & Co. KG"


def _profile() -> CompanyProfile:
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
        email="rechnung@winklmeier.example",
    )


def _xml(**overrides) -> str:
    values = dict(
        belegnummer="RE-1",
        belegdatum="2026-12-03",
        faelligkeitsdatum=None,
        kundenname="WISAG",
        kundenadresse="Industriestr. 5, 80939 München",
        positionen=[{"name": "Wasser", "quantity": 2, "unit_price_cents": 1000, "deposit_cents": 300, "vat_rate_percent": 19.0}],
        pfand_rueckgaben=[],
        lieferpauschale_aktiv=False,
        company_profile=_profile(),
    )
    values.update(overrides)
    xml_bytes = build_invoice_xml(**values)
    xml_check_xsd(xml_bytes, flavor="factur-x", level="en16931")
    return xml_bytes.decode("utf-8")


def _between(text: str, start: str, end: str) -> str:
    return text.split(start, 1)[1].split(end, 1)[0]


# --- Kernregel -------------------------------------------------------------------


def test_rechnungsbezug_bereinigt_werte_und_leer_wird_none():
    bezug = Rechnungsbezug.aus(
        empfaenger="  WISAG GmbH ",
        empfaenger_zusatz="",
        kaeuferreferenz=" 1234567890 ",
        bestellnummer="   ",
        kostenstelle=None,
        lieferantennummer="7123456",
    )
    assert bezug.empfaenger == "WISAG GmbH"
    assert bezug.empfaenger_zusatz is None
    assert bezug.kaeuferreferenz == "1234567890"
    assert bezug.bestellnummer is None
    assert bezug.kostenstelle is None
    assert bezug.lieferantennummer == "7123456"
    assert not bezug.ist_leer
    assert Rechnungsbezug.aus().ist_leer


def test_empfaengername_faellt_auf_den_kundennamen_zurueck():
    assert Rechnungsbezug.aus().empfaenger_name("Cafe Nord") == "Cafe Nord"
    assert Rechnungsbezug.aus(empfaenger=WISAG_NAME).empfaenger_name("WISAG") == WISAG_NAME


def test_kopfzeile_zeigt_nur_gefuellte_angaben():
    assert Rechnungsbezug.aus().kopfzeile() == ""
    zeile = Rechnungsbezug.aus(bestellnummer="8123456", lieferantennummer="7123456").kopfzeile()
    assert zeile == "Ihre Bestellnr.: 8123456 · Unsere Lieferantennr.: 7123456"


def test_fehlende_bestellnummer_nur_wenn_der_kunde_sie_verlangt():
    assert fehlende_bestellnummer(True, Rechnungsbezug.aus()) is True
    assert fehlende_bestellnummer(True, Rechnungsbezug.aus(bestellnummer="BE11-123456")) is False
    assert fehlende_bestellnummer(False, Rechnungsbezug.aus()) is False


# --- XML -------------------------------------------------------------------------


def test_xml_schreibt_alle_referenzen_an_die_en16931_stellen():
    xml_text = _xml(
        rechnungsbezug=Rechnungsbezug.aus(
            empfaenger=WISAG_NAME,
            empfaenger_zusatz="Niederlassung München",
            kaeuferreferenz="1234567890",
            bestellnummer="8123456",
            kostenstelle="1234567",
            lieferantennummer="7123456",
        )
    )
    agreement = _between(xml_text, "<ram:ApplicableHeaderTradeAgreement>", "</ram:ApplicableHeaderTradeAgreement>")
    # BT-10 Kaeuferreferenz
    assert "<ram:BuyerReference>1234567890</ram:BuyerReference>" in agreement
    # BT-13 Bestellreferenz
    order = _between(agreement, "<ram:BuyerOrderReferencedDocument>", "</ram:BuyerOrderReferencedDocument>")
    assert "<ram:IssuerAssignedID>8123456</ram:IssuerAssignedID>" in order
    # BT-29 Lieferantennummer beim Kunden
    seller = _between(agreement, "<ram:SellerTradeParty>", "</ram:SellerTradeParty>")
    assert "<ram:ID>7123456</ram:ID>" in seller
    # BT-44 Firmierung, BT-51 Zusatzzeile
    buyer = _between(agreement, "<ram:BuyerTradeParty>", "</ram:BuyerTradeParty>")
    assert f"<ram:Name>{WISAG_NAME.replace('&', '&amp;')}</ram:Name>" in buyer
    assert "<ram:LineTwo>Niederlassung München</ram:LineTwo>" in buyer
    assert "<ram:LineOne>Industriestr. 5</ram:LineOne>" in buyer
    # BT-19 Buchungsreferenz/Kostenstelle
    settlement = _between(xml_text, "<ram:ApplicableHeaderTradeSettlement>", "</ram:ApplicableHeaderTradeSettlement>")
    account = _between(
        settlement, "<ram:ReceivableSpecifiedTradeAccountingAccount>", "</ram:ReceivableSpecifiedTradeAccountingAccount>"
    )
    assert "<ram:ID>1234567</ram:ID>" in account


def test_xml_ohne_rechnungsbezug_bleibt_wie_bisher():
    xml_text = _xml()
    assert "BuyerReference" not in xml_text
    assert "BuyerOrderReferencedDocument" not in xml_text
    assert "ReceivableSpecifiedTradeAccountingAccount" not in xml_text
    buyer = _between(xml_text, "<ram:BuyerTradeParty>", "</ram:BuyerTradeParty>")
    assert "<ram:Name>WISAG</ram:Name>" in buyer
    assert "LineTwo" not in buyer


def test_xml_traegt_die_absender_email_fuer_rueckfragen():
    # BT-34 (elektronische Adresse) und Kontakt-E-Mail des Verkaeufers: dorthin
    # schicken Kunden wie WISAG Ablehnungen und Rueckfragen.
    seller = _between(_xml(), "<ram:SellerTradeParty>", "</ram:SellerTradeParty>")
    assert '<ram:URIID schemeID="EM">rechnung@winklmeier.example</ram:URIID>' in seller
    contact = _between(seller, "<ram:DefinedTradeContact>", "</ram:DefinedTradeContact>")
    assert "rechnung@winklmeier.example" in contact


def test_xml_ohne_absender_email_ohne_leere_elemente():
    profile = _profile()
    profile.email = None
    seller = _between(_xml(company_profile=profile), "<ram:SellerTradeParty>", "</ram:SellerTradeParty>")
    assert "URIUniversalCommunication" not in seller
    assert "DefinedTradeContact" not in seller


# --- Belegfluss --------------------------------------------------------------------


def _setup(session, tmp_path: Path, **customer_fields):
    customer = create_customer(
        session,
        CustomerCreate(
            name="WISAG",
            folder_path=str(tmp_path / "Kunden" / "WISAG"),
            payment_method="Überweisung",
            address="Industriestr. 5, 80939 München",
            **customer_fields,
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
            iban="DE00123456780000000000",
            email="rechnung@winklmeier.example",
        ),
    )
    set_e_invoice_enabled(session, True)
    return customer


def _invoice(session, customer, number: str, **payload_fields) -> Document:
    return create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Rechnung",
            document_number=number,
            delivery_date="2026-12-03",
            line_items=[DocumentLineItem(name="Wasser 0,7", quantity=10, unit_price_cents=1299, deposit_cents=330)],
            **payload_fields,
        ),
    )


def _embedded_xml(pdf_path: str) -> str:
    with open(pdf_path, "rb") as handle:
        return get_xml_from_pdf(handle.read())[1].decode("utf-8")


def _pdf_text(pdf_path: str) -> str:
    return "".join(page.extract_text() for page in PdfReader(pdf_path).pages)


WISAG_FELDER = dict(
    invoice_recipient_name=WISAG_NAME,
    invoice_recipient_line2="Niederlassung München",
    buyer_reference="1234567890",
    cost_center="1234567",
    supplier_number="7123456",
    order_reference_required=True,
)


def test_rechnung_speichert_den_bezug_und_schreibt_ihn_in_xml_und_pdf(session, tmp_path: Path):
    customer = _setup(session, tmp_path, **WISAG_FELDER)
    document = _invoice(session, customer, "RG-7001", customer_order_reference=" 8123456 ")

    assert document.invoice_recipient_name == WISAG_NAME
    assert document.invoice_recipient_line2 == "Niederlassung München"
    assert document.buyer_reference == "1234567890"
    assert document.customer_order_reference == "8123456"
    assert document.cost_center == "1234567"
    assert document.supplier_number == "7123456"

    xml_text = _embedded_xml(document.pdf_path)
    assert "<ram:BuyerReference>1234567890</ram:BuyerReference>" in xml_text
    assert "<ram:IssuerAssignedID>8123456</ram:IssuerAssignedID>" in xml_text

    # Gleicher Name in PDF und XML (WISAG lehnt bei Abweichung ab).
    pdf_text = _pdf_text(document.pdf_path)
    assert WISAG_NAME in pdf_text
    assert "Niederlassung München" in pdf_text
    assert "Ihre Bestellnr.: 8123456" in pdf_text
    assert "Kostenstelle: 1234567" in pdf_text
    assert "Unsere Lieferantennr.: 7123456" in pdf_text


def test_bestellnummer_kommt_aus_der_bestellung(session, tmp_path: Path):
    from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate, ProductCreate
    from getraenkeladen_tool.services.order_service import create_order, create_order_invoice
    from getraenkeladen_tool.services.product_service import create_product

    customer = _setup(session, tmp_path, **WISAG_FELDER)
    product = create_product(session, ProductCreate(name="Wasser 0,7", unit="Kiste", standard_price_cents=1299))
    order = create_order(
        session,
        OrderCreate(
            order_number="B-1",
            customer_id=customer.id,
            order_date="2026-12-01",
            delivery_date="2026-12-03",
            customer_order_reference="BE11-123456",
            lines=[OrderLineCreate(product_id=product.id, quantity=2)],
        ),
    )
    assert order.customer_order_reference == "BE11-123456"

    invoice = create_order_invoice(session, order.id, "RG-7002")
    assert invoice.customer_order_reference == "BE11-123456"
    assert "<ram:IssuerAssignedID>BE11-123456</ram:IssuerAssignedID>" in _embedded_xml(invoice.pdf_path)


def test_neu_erzeugtes_pdf_nutzt_den_gespeicherten_bezug(session, tmp_path: Path):
    customer = _setup(session, tmp_path, **WISAG_FELDER)
    document = _invoice(session, customer, "RG-7003", customer_order_reference="8123456")

    # Spaetere Stammdatenaenderung darf eine ausgestellte Rechnung nicht veraendern.
    update_customer(session, customer.id, CustomerCreate(name="WISAG", folder_path=customer.folder_path, cost_center="9999999"))
    Path(document.pdf_path).unlink()
    regenerate_document_asset(session, document.id, "pdf")

    xml_text = _embedded_xml(document.pdf_path)
    assert "<ram:ID>1234567</ram:ID>" in xml_text
    assert "9999999" not in xml_text
    assert "<ram:IssuerAssignedID>8123456</ram:IssuerAssignedID>" in xml_text


def test_gutschrift_uebernimmt_den_bezug_der_rechnung(session, tmp_path: Path):
    customer = _setup(session, tmp_path, **WISAG_FELDER)
    invoice = _invoice(session, customer, "RG-7004", customer_order_reference="8123456")
    update_customer(session, customer.id, CustomerCreate(name="WISAG", folder_path=customer.folder_path, cost_center="9999999"))

    credit_note = cancel_invoice(session, invoice.id, "GS-7004")

    assert credit_note.customer_order_reference == "8123456"
    assert credit_note.cost_center == "1234567"
    xml_text = _embedded_xml(credit_note.pdf_path)
    assert "<ram:IssuerAssignedID>8123456</ram:IssuerAssignedID>" in xml_text
    assert "<ram:TypeCode>381</ram:TypeCode>" in xml_text


def test_lieferschein_bleibt_ohne_rechnungsbezug(session, tmp_path: Path):
    customer = _setup(session, tmp_path, **WISAG_FELDER)
    note = create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type="Lieferschein",
            document_number="LS-7005",
            delivery_date="2026-12-03",
            customer_order_reference="8123456",
            line_items=[DocumentLineItem(name="Wasser 0,7", quantity=1, unit_price_cents=1299)],
        ),
    )
    pdf_text = _pdf_text(note.pdf_path)
    assert "WISAG" in pdf_text
    assert WISAG_NAME not in pdf_text
    assert "Kostenstelle" not in pdf_text


# --- Hinweise ----------------------------------------------------------------------


def test_sammelvorschau_meldet_fehlende_bestellnummer(session, tmp_path: Path):
    from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate, ProductCreate
    from getraenkeladen_tool.services.order_service import create_order, create_order_delivery_order
    from getraenkeladen_tool.services.product_service import create_product
    from getraenkeladen_tool.services.sammelabrechnung_service import sammel_vorschau

    customer = _setup(session, tmp_path, **WISAG_FELDER)
    product = create_product(session, ProductCreate(name="Wasser 0,7", unit="Kiste", standard_price_cents=1299))
    order = create_order(
        session,
        OrderCreate(
            order_number="B-2",
            customer_id=customer.id,
            order_date="2026-12-01",
            delivery_date="2026-12-03",
            lines=[OrderLineCreate(product_id=product.id, quantity=2)],
        ),
    )
    note = create_order_delivery_order(session, order.id, "LS-7006")

    [proposal] = sammel_vorschau(session, [note.id])
    assert "Bestellnummer fehlt" in proposal.hint
