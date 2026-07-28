"""Schnittstellen (Ports), ueber die Vorgaenge die Aussenwelt erreichen.

Der Kern beschreibt hier nur, *was* gebraucht wird. *Wie* es passiert, entscheidet
ein Adapter. Dadurch bleiben Vorgaenge unabhaengig von openpyxl, reportlab und
Dateipfaden und lassen sich in Tests mit einfachen Attrappen pruefen.
"""

from pathlib import Path
from typing import Protocol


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
        lieferhinweis: str | None,
        fusstext: str | None,
        vorlage: Path | None,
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
        lieferhinweis: str | None,
        fusstext: str | None,
    ) -> None:
        ...
