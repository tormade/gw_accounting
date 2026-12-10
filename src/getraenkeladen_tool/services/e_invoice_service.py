"""Baut die E-Rechnung (ZUGFeRD/Factur-X, Profil EN16931) zu einer Rechnung.

Ablauf: ``build_invoice_xml`` baut aus den Belegdaten + Firmenprofil eine
EN16931-konforme XML (ueber ``drafthorse``, gegen das offizielle Schema
geprueft). ``embed_invoice_pdf`` bettet sie in das bereits erzeugte,
menschenlesbare PDF ein (ueber ``factur-x``) - das Ergebnis ist ein
ZUGFeRD/Factur-X-Hybrid: fuer Menschen unveraendert lesbar, zusaetzlich
maschinenlesbar.

XML und PDF zeigen dieselben Werte (Gesamtpruefung F2): Netto/MwSt. je Zeile kommen
aus ``berechne_beleg`` (ein Rechenweg), das Rechnungsdatum ist das Belegdatum und die
Zahlungsart folgt der Zahlart des Kunden (Lastschrift 59, Ueberweisung 58, bar 10).

Bewusste Vereinfachungen:
- Kundenadresse ist freier Text; "Strasse Nr, PLZ Ort" wird in Zeile, PLZ und Ort
  zerlegt, sonst bleibt alles in der Adresszeile. Land fest "DE".
- Pfand-Rueckgaben und die Lieferpauschale bekommen den Standard-Steuersatz.
- Volle PDF/A-3-Konformitaet ist nicht Teil des MVP (siehe Plan, Phase 7);
  die eingebettete XML ist trotzdem korrekt und EN16931-schema-valide.
"""

from datetime import date
from pathlib import Path
import re

import pikepdf
from drafthorse.models.accounting import ApplicableTradeTax
from drafthorse.models.document import Document as ZugferdDocument
from drafthorse.models.party import TaxRegistration
from drafthorse.models.payment import PaymentMeans, PaymentTerms
from drafthorse.models.tradelines import LineItem
from facturx import generate_from_file
from PIL import ImageCms

from ..models import CompanyProfile, DEFAULT_VAT_RATE_PERCENT
from ..kern.regeln.beleg import BelegParameter, MwstZeile, PfandRueckgabe, Position, berechne_beleg
from ..kern.regeln.rechnungsbezug import Rechnungsbezug
from ..kern.regeln.zahlung import ist_sepa

PDFA_OUTPUT_CONDITION = "sRGB IEC61966-2.1"

INVOICE_TYPE_CODE = "380"  # UNTDID 1001: Handelsrechnung
CREDIT_NOTE_TYPE_CODE = "381"  # UNTDID 1001: Gutschrift
GUIDELINE_EN16931 = "urn:cen.eu:en16931:2017"
SEPA_CREDIT_TRANSFER_CODE = "58"  # UNTDID 4461
SEPA_DIRECT_DEBIT_CODE = "59"  # UNTDID 4461
CASH_CODE = "10"  # UNTDID 4461: bar
_PLZ_ORT = re.compile(r"^(?P<line>.*?),?\s*(?P<plz>\d{5})\s+(?P<ort>.+)$")
VAT_CATEGORY_STANDARD = "S"  # UNTDID 5305: Normalsatz
GENERIC_UNIT_CODE = "C62"  # UN/ECE Rec 20: Stueck - keine Einheitencode-Zuordnung im Datenmodell


def build_invoice_xml(
    *,
    belegnummer: str,
    belegdatum: str,
    faelligkeitsdatum: str | None,
    kundenname: str,
    kundenadresse: str | None,
    positionen: list[dict],
    pfand_rueckgaben: list[dict],
    lieferpauschale_aktiv: bool,
    lieferpauschale_cents: int = 390,
    company_profile: CompanyProfile,
    type_code: str = INVOICE_TYPE_CODE,
    bezug: tuple[str, str | None] | None = None,
    zahlart: str | None = None,
    lieferdatum: str | None = None,
    rechnungsbezug: Rechnungsbezug | None = None,
    preise_netto: bool = False,
) -> bytes:
    """Baut die EN16931-XML als Bytes. Wirft bei ungueltiger XML (check_xsd).

    Gutschrift: ``type_code="381"`` und ``bezug`` = (Nummer, Datum) der
    stornierten Rechnung (BT-25/BT-26). Die Betraege bleiben positiv - die Art
    "Gutschrift" ergibt sich aus dem Typcode, nicht aus negativen Zahlen.
    """
    doc = ZugferdDocument()
    doc.context.guideline_parameter.id = GUIDELINE_EN16931
    doc.header.id = belegnummer
    doc.header.type_code = type_code
    # Rechnungsdatum = Belegdatum wie im PDF (bisher stand hier der Erzeugungstag).
    doc.header.issue_date_time = _parse_date(belegdatum) or date.today()
    if bezug is not None:
        reference = doc.trade.settlement.invoice_referenced_document
        reference.issuer_assigned_id = bezug[0]
        reference.issue_date_time = _parse_date(bezug[1] or "") or date.today()

    bezug = rechnungsbezug or Rechnungsbezug()
    _fill_seller(doc, company_profile, bezug)
    _fill_buyer(doc, bezug.empfaenger_name(kundenname), kundenadresse, bezug.empfaenger_zusatz)
    _fill_references(doc, bezug)

    # Ein Rechenweg fuer PDF und XML: Netto/MwSt. je Zeile aus berechne_beleg, der
    # Rundungsrest ist dort schon auf eine Zeile verteilt (BR-CO-10 stimmt so immer).
    beleg = berechne_beleg(
        positionen=[
            Position(
                position["name"],
                position["quantity"],
                position["unit_price_cents"],
                position.get("deposit_cents", 0),
                position.get("vat_rate_percent", DEFAULT_VAT_RATE_PERCENT) / 100,
                ist_zuschlag=bool(position.get("is_surcharge")),
            )
            for position in positionen
        ],
        ruecknahmen=[
            PfandRueckgabe(rueckgabe["name"], rueckgabe["quantity"], rueckgabe["deposit_cents"])
            for rueckgabe in pfand_rueckgaben
        ],
        parameter=BelegParameter(
            lieferpauschale_aktiv=lieferpauschale_aktiv,
            lieferpauschale_cents=lieferpauschale_cents,
            mwst_satz=DEFAULT_VAT_RATE_PERCENT / 100,
            preise_netto=preise_netto,
        ),
    )
    zeilen = iter(beleg.zeilen)
    line_id = 0
    for position, gross_cents in zip(positionen, beleg.positionssummen_cents):
        zeile = next(zeilen)
        quantity = position["quantity"]
        if quantity <= 0:
            # Reine Merktext-Zeilen (Menge 0) tragen nichts zur Rechnung bei -
            # das PDF zeigt sie als Hinweis, die E-Rechnung braucht sie nicht.
            continue
        line_id += 1
        _add_line_item(doc, line_id, position["name"], quantity, gross_cents, zeile, _satz_prozent(zeile.mwst_satz))

    for rueckgabe, gross_cents in zip(pfand_rueckgaben, beleg.ruecknahme_summen_cents):
        zeile = next(zeilen)
        quantity = rueckgabe["quantity"]
        if quantity <= 0:
            continue
        line_id += 1
        _add_line_item(
            doc, line_id, f"Pfand-Rückgabe: {rueckgabe['name']}", quantity, gross_cents, zeile, _satz_prozent(zeile.mwst_satz)
        )

    if beleg.lieferpauschale_cents:
        zeile = next(zeilen)
        line_id += 1
        _add_line_item(doc, line_id, "Lieferpauschale", 1, beleg.lieferpauschale_cents, zeile, _satz_prozent(zeile.mwst_satz))

    leistungsdatum = _parse_date(lieferdatum or belegdatum)
    if leistungsdatum is not None:
        doc.trade.delivery.event.occurrence = leistungsdatum

    doc.trade.settlement.currency_code = "EUR"
    mwst_gruppen = beleg.mwst_gruppen
    for gruppe in mwst_gruppen:
        doc.trade.settlement.trade_tax.add(
            ApplicableTradeTax(
                calculated_amount=_cents_to_euro(gruppe.mwst_cents),
                type_code="VAT",
                basis_amount=_cents_to_euro(gruppe.netto_cents),
                category_code=VAT_CATEGORY_STANDARD,
                rate_applicable_percent=_satz_prozent(gruppe.mwst_satz),
            )
        )

    _fill_payment(doc, company_profile, faelligkeitsdatum, credit_note=type_code == CREDIT_NOTE_TYPE_CODE, zahlart=zahlart)

    netto_gesamt_cents = sum(gruppe.netto_cents for gruppe in mwst_gruppen)
    mwst_gesamt_cents = sum(gruppe.mwst_cents for gruppe in mwst_gruppen)
    brutto_gesamt_cents = netto_gesamt_cents + mwst_gesamt_cents

    summation = doc.trade.settlement.monetary_summation
    summation.line_total = _cents_to_euro(netto_gesamt_cents)
    summation.charge_total = 0.0
    summation.allowance_total = 0.0
    summation.tax_basis_total = _cents_to_euro(netto_gesamt_cents)
    summation.tax_total = (_cents_to_euro(mwst_gesamt_cents), "EUR")
    summation.grand_total = _cents_to_euro(brutto_gesamt_cents)
    summation.due_amount = _cents_to_euro(brutto_gesamt_cents)

    return doc.serialize(schema="FACTUR-X_EN16931")


def embed_invoice_pdf(pdf_path: Path, xml_bytes: bytes) -> None:
    """Bettet die XML in das PDF unter ``pdf_path`` ein (ersetzt es in-place).

    Vorher wird das PDF um ein PDF/A-3-Farbprofil (OutputIntent) ergaenzt: ``factur-x``
    setzt zwar die PDF/A-3-Kennzeichnung in die Metadaten, prueft/erzeugt aber selbst
    keine strukturelle PDF/A-3-Konformitaet (siehe Paketdoku). Eingebettete Schriften
    kommen bereits aus ``pdf_service.build_document_pdf(embed_fonts=True)``.
    """
    _ensure_pdfa3_output_intent(pdf_path)
    ok = generate_from_file(
        str(pdf_path),
        xml_bytes,
        flavor="factur-x",
        level="en16931",
        check_xsd=True,
        output_pdf_file=str(pdf_path),
    )
    if not ok:
        raise ValueError("E-Rechnung konnte nicht in das PDF eingebettet werden.")


def _ensure_pdfa3_output_intent(pdf_path: Path) -> None:
    """Fuegt ein sRGB-OutputIntent hinzu, falls noch keines vorhanden ist.

    PDF/A-3 verlangt fuer jede verwendete Farbe (hier: DeviceRGB aus dem reportlab-PDF)
    ein geraeteunabhaengiges Referenzprofil im Dokument. Das sRGB-Profil wird ueber
    Pillow (``ImageCms``) im Speicher erzeugt - keine zusaetzliche Profildatei noetig,
    lizenzrechtlich unproblematisch, auf jedem Rechner mit installiertem Pillow gleich.
    """
    with pikepdf.open(pdf_path, allow_overwriting_input=True) as pdf:
        if "/OutputIntents" in pdf.Root:
            return
        icc_bytes = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        icc_stream = pikepdf.Stream(pdf, icc_bytes)
        icc_stream["/N"] = 3
        icc_stream["/Alternate"] = pikepdf.Name("/DeviceRGB")
        output_intent = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name("/OutputIntent"),
                S=pikepdf.Name("/GTS_PDFA1"),
                OutputConditionIdentifier=PDFA_OUTPUT_CONDITION,
                Info=PDFA_OUTPUT_CONDITION,
                DestOutputProfile=icc_stream,
            )
        )
        pdf.Root.OutputIntents = pikepdf.Array([output_intent])
        pdf.save(pdf_path)


def build_and_embed_invoice(
    pdf_path: Path,
    *,
    belegnummer: str,
    belegdatum: str,
    faelligkeitsdatum: str | None,
    kundenname: str,
    kundenadresse: str | None,
    positionen: list[dict],
    pfand_rueckgaben: list[dict],
    lieferpauschale_aktiv: bool,
    lieferpauschale_cents: int = 390,
    company_profile: CompanyProfile,
    type_code: str = INVOICE_TYPE_CODE,
    bezug: tuple[str, str | None] | None = None,
    zahlart: str | None = None,
    lieferdatum: str | None = None,
    rechnungsbezug: Rechnungsbezug | None = None,
    preise_netto: bool = False,
) -> None:
    xml_bytes = build_invoice_xml(
        belegnummer=belegnummer,
        belegdatum=belegdatum,
        faelligkeitsdatum=faelligkeitsdatum,
        kundenname=kundenname,
        kundenadresse=kundenadresse,
        positionen=positionen,
        pfand_rueckgaben=pfand_rueckgaben,
        lieferpauschale_aktiv=lieferpauschale_aktiv,
        lieferpauschale_cents=lieferpauschale_cents,
        company_profile=company_profile,
        type_code=type_code,
        bezug=bezug,
        zahlart=zahlart,
        lieferdatum=lieferdatum,
        rechnungsbezug=rechnungsbezug,
        preise_netto=preise_netto,
    )
    embed_invoice_pdf(pdf_path, xml_bytes)


def _fill_seller(doc: ZugferdDocument, company_profile: CompanyProfile, bezug: Rechnungsbezug) -> None:
    seller = doc.trade.agreement.seller
    if bezug.lieferantennummer:
        # BT-29: unsere Nummer im System des Kunden (z. B. WISAG-Kreditorennummer).
        seller.id = bezug.lieferantennummer
    seller.name = company_profile.legal_name
    seller.address.postcode = company_profile.postal_code
    seller.address.line_one = company_profile.street
    seller.address.city_name = company_profile.city
    seller.address.country_id = company_profile.country_code
    if company_profile.ust_id_nr:
        seller.tax_registrations.add(TaxRegistration(id=("VA", company_profile.ust_id_nr)))
    if company_profile.steuernummer:
        seller.tax_registrations.add(TaxRegistration(id=("FC", company_profile.steuernummer)))
    email = (company_profile.email or "").strip()
    if email:
        # BT-34 und Kontakt-E-Mail: dorthin schicken Kunden Ablehnungen und Rueckfragen.
        seller.contact.email.address = email
        seller.electronic_address.uri_ID = ("EM", email)


def _fill_references(doc: ZugferdDocument, bezug: Rechnungsbezug) -> None:
    """BT-10, BT-13 und BT-19 - je Feld genau eine Nummer, nichts sonst."""
    if bezug.kaeuferreferenz:
        doc.trade.agreement.buyer_reference = bezug.kaeuferreferenz
    if bezug.bestellnummer:
        doc.trade.agreement.buyer_order.issuer_assigned_id = bezug.bestellnummer
    if bezug.kostenstelle:
        doc.trade.settlement.accounting_account.id = bezug.kostenstelle


def _fill_buyer(
    doc: ZugferdDocument, kundenname: str, kundenadresse: str | None, zusatz: str | None = None
) -> None:
    buyer = doc.trade.agreement.buyer
    buyer.name = kundenname
    if zusatz:
        buyer.address.line_two = zusatz
    if kundenadresse:
        line, postcode, city = split_address(kundenadresse)
        buyer.address.line_one = line
        if postcode:
            buyer.address.postcode = postcode
            buyer.address.city_name = city
    buyer.address.country_id = "DE"


def split_address(address: str) -> tuple[str, str | None, str | None]:
    """'Marktplatz 4, 85354 Freising' (auch zweizeilig) -> (Zeile, PLZ, Ort).

    Passt das Muster nicht, bleibt die ganze Adresse in der Adresszeile."""
    flat = ", ".join(part.strip() for part in address.splitlines() if part.strip())
    match = _PLZ_ORT.match(flat)
    if match and match["line"].strip():
        return match["line"].strip().rstrip(","), match["plz"], match["ort"].strip()
    return flat, None, None


def _fill_payment(
    doc: ZugferdDocument,
    company_profile: CompanyProfile,
    faelligkeitsdatum: str | None,
    credit_note: bool = False,
    zahlart: str | None = None,
) -> None:
    # Wie Odoo: Lastschrift (59) nur bei Lastschrift-Kunden, sonst Ueberweisung (58).
    if credit_note:
        type_code, description = SEPA_CREDIT_TRANSFER_CODE, "Betrag wird erstattet bzw. verrechnet."
    elif ist_sepa(zahlart):
        type_code, description = SEPA_DIRECT_DEBIT_CODE, "Der Rechnungsbetrag wird per SEPA-Lastschrift eingezogen."
    elif "bar" in (zahlart or "").lower():
        type_code, description = CASH_CODE, "Barzahlung bei Lieferung."
    else:
        type_code, description = SEPA_CREDIT_TRANSFER_CODE, "Zahlbar per Überweisung."
    means = PaymentMeans(type_code=type_code)
    if company_profile.iban:
        means.payee_account.iban = company_profile.iban
    if company_profile.bic:
        means.payee_institution.bic = company_profile.bic
    doc.trade.settlement.payment_means.add(means)

    terms = PaymentTerms(description=description)
    faellig = _parse_date(faelligkeitsdatum) if faelligkeitsdatum else None
    if faellig is not None:
        terms.due = faellig
    doc.trade.settlement.terms.add(terms)


def _add_line_item(
    doc: ZugferdDocument,
    line_id: int,
    name: str,
    quantity: int,
    gross_cents: int,
    zeile: MwstZeile,
    vat_rate_percent: float,
) -> None:
    # Netto/MwSt. kommen bereits fertig gerundet von berechne_mwst_zeile - hier NICHT
    # nochmal runden, sonst laeuft die Positionssumme wieder von der Steuer-
    # aufschluesselung auseinander (siehe kern/regeln/beleg.berechne_mwst_aufschluesselung).
    #
    # Pfand-Rueckgaben kommen mit negativem gross_cents an (Gutschrift). BR-27/BR-28
    # verbieten aber einen negativen Einzelpreis (BT-146/BT-148) - erlaubt ist nur eine
    # negative Menge bei positivem Preis (Standardpraxis fuer Ruecknahme-/Gutschrift-
    # positionen auf einer normalen Rechnung). Der Zeilen-Nettobetrag (BT-131, unten in
    # monetary_summation.total_amount) bleibt bewusst negativ - das ist erlaubt und noetig,
    # damit er die Rechnungssumme mindert.
    unit_net_price = round((abs(zeile.netto_cents) / quantity) / 100, 4)
    billed_quantity = -quantity if gross_cents < 0 else quantity

    # BT-148 (Item gross price) ist wie BT-146 IMMER exklusive MwSt. - "brutto" meint
    # hier "vor Positionsrabatt", nicht "inkl. MwSt." (es gibt dafuer auf Positionsebene
    # gar kein Feld; MwSt.-inklusive Betraege werden im Kundenbeleg-PDF separat gezeigt,
    # siehe pdf_service.build_document_pdf). Da dieses System nie einen Positionsrabatt
    # kennt, bleibt BT-148 bewusst leer (optionales Feld) statt eines falschen, mit der
    # Menge multiplizierten Werts - sonst meldet der Validator einen Netto/Brutto-
    # Widerspruch (PEPPOL-EN16931-R046).
    line = LineItem()
    line.document.line_id = str(line_id)
    line.product.name = name
    line.agreement.net.amount = unit_net_price
    line.delivery.billed_quantity = (billed_quantity, GENERIC_UNIT_CODE)
    line.settlement.trade_tax.type_code = "VAT"
    line.settlement.trade_tax.category_code = VAT_CATEGORY_STANDARD
    line.settlement.trade_tax.rate_applicable_percent = vat_rate_percent
    # CalculatedAmount/BasisAmount duerfen auf Positionsebene laut Profil nicht
    # gesetzt werden (Validator-Hinweise CII-SR-182/CII-DT-041) - nur Typ, Kategorie
    # und Satz gehoeren hierher; Betraege stehen ausschliesslich in der
    # Steueraufschluesselung auf Belegebene (BG-23).
    line.settlement.monetary_summation.total_amount = _cents_to_euro(zeile.netto_cents)
    doc.trade.items.add(line)


def _cents_to_euro(cents: int) -> float:
    return cents / 100


def _satz_prozent(satz: float) -> float:
    """Steuersatz als Anteil (0.07) -> Prozent fuer BT-119/BT-152 (7.0).

    Ohne Rundung ergibt 0.07 * 100 in Gleitkomma 7.000000000000001 - der stuende dann
    woertlich in der XML: ein formal falscher Steuersatz, mit dem die Buchhaltung des
    Kunden keinen Steuerschluessel findet.
    """
    return round(satz * 100, 2)


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def e_invoice_hints(company_profile: CompanyProfile | None, customer) -> list[str]:
    """Vorabpruefung wie Odoo (``_export_invoice_constraints``): alle Luecken auf einmal.

    Liefert verstaendliche Hinweise; blockiert nichts. Die E-Rechnung wird trotzdem
    erzeugt, aber die Hinweise stehen vorher in der Zusammenfassung.
    """
    from ..kern.regeln.pruefziffern import iban_gueltig, ust_id_gueltig

    hints: list[str] = []
    if company_profile is None:
        return ["Firmendaten fehlen (Verwaltung → Firmendaten)."]
    if "TESTDATEN" in (company_profile.legal_name or "").upper():
        hints.append("Firmendaten sind noch Testdaten – die E-Rechnung trägt erfundene Angaben.")
    missing = [
        label
        for label, value in (
            ("Firmenname", company_profile.legal_name),
            ("Straße", company_profile.street),
            ("PLZ", company_profile.postal_code),
            ("Ort", company_profile.city),
        )
        if not (value or "").strip()
    ]
    if missing:
        hints.append(f"Firmendaten unvollständig: {', '.join(missing)}.")
    if not (company_profile.ust_id_nr or company_profile.steuernummer):
        hints.append("Weder USt-IdNr. noch Steuernummer in den Firmendaten.")
    elif company_profile.ust_id_nr and not ust_id_gueltig(company_profile.ust_id_nr):
        hints.append(f"USt-IdNr. {company_profile.ust_id_nr} hat eine ungültige Prüfziffer.")
    if not (company_profile.iban or "").strip():
        hints.append("Keine IBAN in den Firmendaten – Überweisungen sind in der E-Rechnung ohne Konto.")
    elif not iban_gueltig(company_profile.iban):
        hints.append(f"IBAN {company_profile.iban} hat eine ungültige Prüfziffer.")
    if customer is not None:
        _line, postcode, _city = split_address(customer.address or "")
        if not postcode:
            hints.append(f"Kundenanschrift „{customer.name}“: PLZ und Ort nicht erkennbar (Format „Straße Nr, PLZ Ort“).")
        if not (customer.payment_method or "").strip():
            hints.append(f"Bei „{customer.name}“ fehlt die Zahlart – die E-Rechnung nimmt Überweisung an.")
    return hints
