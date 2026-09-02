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
        lieferhinweis: str | None,
        fusstext: str | None,
        vorlage: Path | None,
    ) -> None:
        if belegart == RECHNUNG:
            build_invoice_workbook(
                ziel,
                kundenname,
                belegnummer,
                positionen,
                document_date=belegdatum,
                deposit_returns=pfand_rueckgaben,
                delivery_fee_enabled=lieferpauschale_aktiv,
                invoice_footer_text=fusstext,
                source_workbook_path=vorlage,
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
            delivery_comment=lieferhinweis,
            footer_text=fusstext,
            source_workbook_path=vorlage,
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
        lieferhinweis: str | None,
        fusstext: str | None,
        company_profile: "CompanyProfile | None" = None,
        faelligkeitsdatum: str | None = None,
    ) -> None:
        # Eingebettete Schriften nur, wenn die E-Rechnung tatsaechlich folgt: PDF/A-3
        # verlangt sie, alle anderen Belege bleiben bei der Standardschrift.
        e_rechnung_folgt = belegart == RECHNUNG and company_profile is not None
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
            note_text=lieferhinweis,
            footer_text=fusstext,
            embed_fonts=e_rechnung_folgt,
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
                company_profile=company_profile,
            )
