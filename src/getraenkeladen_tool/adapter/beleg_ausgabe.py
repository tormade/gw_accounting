"""Standard-Adapter fuer die Belegausgabe: Excel ueber openpyxl, PDF ueber reportlab.

Der Adapter setzt den Port `BelegAusgabe` um und ist die einzige Stelle, an der
der Belegfluss die konkreten Ausgabewerkzeuge kennt. Ein anderer Adapter (z. B.
spaeter ZUGFeRD) kann ihn ersetzen, ohne den Vorgang zu aendern.

Fuer Rechnungen gilt das inzwischen woertlich: Ist die E-Rechnung aktiv, wird
das eben erzeugte PDF direkt danach um die eingebettete ZUGFeRD/Factur-X-XML
ergaenzt (``e_invoice_service``), ohne dass ``build_document_pdf`` selbst
etwas davon weiss.
"""

from pathlib import Path
from typing import TYPE_CHECKING

from ..services import e_invoice_service
from ..services.excel_service import build_delivery_note_workbook, build_invoice_workbook
from ..services.pdf_service import build_document_pdf

if TYPE_CHECKING:
    from ..models import CompanyProfile


RECHNUNG = "Rechnung"
GUTSCHRIFT = "Gutschrift"
# Belegarten mit Rechnungslayout und (falls aktiv) eingebetteter E-Rechnung.
RECHNUNGSARTIGE = {RECHNUNG, GUTSCHRIFT}


class DateiBelegAusgabe:
    """Schreibt Excel- und PDF-Belege in den Kundenordner."""

    def schreibe_excel(
        self,
        ziel: Path,
        belegart: str,
        kundenname: str,
        belegnummer: str,
        positionen: list[dict],
        *,
        belegdatum: str,
        pfand_rueckgaben: list[dict],
        lieferpauschale_aktiv: bool,
        lieferpauschale_cents: int,
        lieferhinweis: str | None,
        fusstext: str | None,
        vorlage: Path | None,
        pfand_vordruck: tuple[int, ...] = (),
        preise_netto: bool = False,
    ) -> None:
        if belegart in RECHNUNGSARTIGE:
            build_invoice_workbook(
                ziel,
                kundenname,
                belegnummer,
                positionen,
                document_date=belegdatum,
                deposit_returns=pfand_rueckgaben,
                delivery_fee_enabled=lieferpauschale_aktiv,
                delivery_fee_cents=lieferpauschale_cents,
                invoice_footer_text=fusstext,
                source_workbook_path=vorlage,
                document_title=belegart,
                preise_netto=preise_netto,
            )
            return
        build_delivery_note_workbook(
            ziel,
            kundenname,
            belegnummer,
            positionen,
            document_date=belegdatum,
            deposit_returns=pfand_rueckgaben,
            delivery_fee_enabled=lieferpauschale_aktiv,
            delivery_fee_cents=lieferpauschale_cents,
            delivery_comment=lieferhinweis,
            footer_text=fusstext,
            source_workbook_path=vorlage,
            deposit_stages=pfand_vordruck,
            preise_netto=preise_netto,
        )

    def schreibe_pdf(
        self,
        ziel: Path,
        belegart: str,
        kundenname: str,
        belegnummer: str,
        positionen: list[dict],
        *,
        belegdatum: str,
        pfand_rueckgaben: list[dict],
        kundenadresse: str | None,
        lieferpauschale_aktiv: bool,
        lieferpauschale_cents: int,
        lieferhinweis: str | None,
        fusstext: str | None,
        company_profile: "CompanyProfile | None" = None,
        faelligkeitsdatum: str | None = None,
        bezug: tuple[str, str | None] | None = None,
        zahlart: str | None = None,
        lieferdatum: str | None = None,
        girocode_konto=None,
        pfand_vordruck: tuple[int, ...] = (),
        rechnungsbezug=None,
        kopfangaben: tuple[str, ...] | None = None,
        preise_netto: bool = False,
        kontaktzeile: str | None = None,
        summen_leer_fuer_fahrer: bool = False,
    ) -> None:
        # Eingebettete Schriften nur, wenn die E-Rechnung tatsaechlich folgt: PDF/A-3
        # verlangt sie, alle anderen Belege bleiben bei der Standardschrift.
        # Bei Vorabdruck mit leerem Summenblock fuer den Fahrer keine E-Rechnung einbetten.
        e_rechnung_folgt = (
            belegart in RECHNUNGSARTIGE and company_profile is not None and not summen_leer_fuer_fahrer
        )
        build_document_pdf(
            ziel,
            belegart,
            kundenname,
            belegnummer,
            positionen,
            deposit_returns=pfand_rueckgaben,
            document_date=belegdatum,
            customer_address=kundenadresse,
            delivery_fee_enabled=lieferpauschale_aktiv,
            delivery_fee_cents=lieferpauschale_cents,
            note_text=lieferhinweis,
            footer_text=fusstext,
            embed_fonts=e_rechnung_folgt,
            delivery_date=lieferdatum,
            girocode_konto=None if summen_leer_fuer_fahrer else girocode_konto,
            deposit_stages=pfand_vordruck,
            rechnungsbezug=rechnungsbezug if belegart in RECHNUNGSARTIGE else None,
            kopfangaben=kopfangaben,
            preise_netto=preise_netto,
            kontaktzeile=kontaktzeile,
            summen_leer_fuer_fahrer=summen_leer_fuer_fahrer,
        )
        if e_rechnung_folgt:
            e_invoice_service.build_and_embed_invoice(
                ziel,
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
                type_code=(
                    e_invoice_service.CREDIT_NOTE_TYPE_CODE
                    if belegart == GUTSCHRIFT
                    else e_invoice_service.INVOICE_TYPE_CODE
                ),
                bezug=bezug,
                zahlart=zahlart,
                lieferdatum=lieferdatum,
                rechnungsbezug=rechnungsbezug,
                preise_netto=preise_netto,
            )
