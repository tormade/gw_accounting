"""Schnittstellen (Ports), ueber die Vorgaenge die Aussenwelt erreichen.

Der Kern beschreibt hier nur, *was* gebraucht wird. *Wie* es passiert, entscheidet
ein Adapter. Dadurch bleiben Vorgaenge unabhaengig von openpyxl, reportlab und
Dateipfaden und lassen sich in Tests mit einfachen Attrappen pruefen.
"""

from pathlib import Path
from typing import Protocol, TYPE_CHECKING

if TYPE_CHECKING:
    from ..models import CompanyProfile
    from .regeln.girocode import GiroKonto
    from .regeln.rechnungsbezug import Rechnungsbezug


class BelegAusgabe(Protocol):
    """Erzeugt die Belegdateien zu einem fertig berechneten Beleg."""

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
        # Nur Lieferschein: Pfandstufen, die unten vorgedruckt werden (Fahrer traegt ein).
        pfand_vordruck: tuple[int, ...] = (),
        # Netto-Beleg (Gewerbekunde): Betraege netto, MwSt. obendrauf.
        preise_netto: bool = False,
    ) -> None:
        ...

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
        # Nur gesetzt, wenn die E-Rechnung (ZUGFeRD/Factur-X) aktiv ist und der
        # Beleg eine Rechnung ist; sonst bleibt das PDF wie bisher ein reines
        # Sichtdokument.
        company_profile: "CompanyProfile | None" = None,
        faelligkeitsdatum: str | None = None,
        # Nur bei Gutschriften: (Nummer, Datum) der stornierten Rechnung.
        bezug: tuple[str, str | None] | None = None,
        # Zahlart des Kunden (Lastschrift/Ueberweisung/bar) fuer die E-Rechnung.
        zahlart: str | None = None,
        # Lieferdatum, wenn es vom Belegdatum (Rechnungsdatum) abweicht.
        lieferdatum: str | None = None,
        # Nur gesetzt, wenn die Rechnung einen GiroCode bekommen darf (girocode_service).
        girocode_konto: "GiroKonto | None" = None,
        # Nur Lieferschein: Pfandstufen, die unten vorgedruckt werden (Fahrer traegt ein).
        pfand_vordruck: tuple[int, ...] = (),
        # Nummern des Kunden im Belegkopf (Bestell-/Komm.-Nr. ...), siehe belegkopf_angaben.
        kopfangaben: tuple[str, ...] | None = None,
        preise_netto: bool = False,
        # Nur Rechnung/Gutschrift: Empfaenger-Firmierung und Referenzen des Kunden.
        rechnungsbezug: "Rechnungsbezug | None" = None,
        # Nur Lieferschein: Ansprechpartner + Telefon fuer den Fahrer unter dem Titelband.
        kontaktzeile: str | None = None,
        # Barzahler-Vorabdruck (Beispiel Pauli): Summenblock unten leer lassen fuer den Fahrer.
        summen_leer_fuer_fahrer: bool = False,
    ) -> None:
        ...
