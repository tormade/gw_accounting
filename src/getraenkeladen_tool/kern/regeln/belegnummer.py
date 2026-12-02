"""Belegnummern: Format je Geschaeftsjahr.

Rechtlich (§ 14 Abs. 4 Nr. 4 UStG, UStAE 14.5 Abs. 10) genuegt eine einmalige,
fortlaufende Nummer; mehrere Nummernkreise (je Jahr, je Belegart) sind erlaubt.
Standard: Kuerzel, Jahr und 6-stelliger Zaehler, z. B. ``RE-2027-000001``.

Das Format ist Konfiguration. Damit eine Nummernreihe innerhalb eines Jahres
nicht wechselt, gilt ein geaendertes Format erst ab dem naechsten Geschaeftsjahr
(= Kalenderjahr), sobald im laufenden Jahr schon Belege bestehen.
"""

from dataclasses import dataclass, replace
import re

BELEGARTEN = ("Rechnung", "Lieferschein", "Gutschrift")
TRENNER = ("-", "")
STELLEN_MIN = 4
STELLEN_MAX = 8


@dataclass(frozen=True)
class Nummernformat:
    rechnung: str = "RE"
    lieferschein: str = "LS"
    gutschrift: str = "GS"
    trenner: str = "-"
    stellen: int = 6

    def kuerzel_fuer(self, belegart: str) -> str:
        return {"Rechnung": self.rechnung, "Lieferschein": self.lieferschein, "Gutschrift": self.gutschrift}.get(
            belegart, self.lieferschein
        )

    def serie(self, belegart: str, jahr: int, kuerzel: str | None = None) -> str:
        return f"{kuerzel or self.kuerzel_fuer(belegart)}{self.trenner}{jahr:04d}{self.trenner}"

    def nummer(self, belegart: str, jahr: int, zaehler: int, kuerzel: str | None = None) -> str:
        return f"{self.serie(belegart, jahr, kuerzel)}{zaehler:0{self.stellen}d}"

    def zaehler_aus(self, belegart: str, jahr: int, nummer: str, kuerzel: str | None = None) -> int | None:
        """Zaehler einer Nummer dieser Reihe; andere Formate (Altbestand) ergeben None."""
        muster = rf"^{re.escape(self.serie(belegart, jahr, kuerzel))}(\d{{{self.stellen}}})$"
        treffer = re.match(muster, nummer.strip())
        return int(treffer.group(1)) if treffer else None

    def fehler(self) -> list[str]:
        meldungen = []
        kuerzel = [self.rechnung, self.lieferschein, self.gutschrift]
        for belegart, wert in zip(BELEGARTEN, kuerzel):
            if not re.fullmatch(r"[A-Za-z]{1,4}", wert or ""):
                meldungen.append(f"Kürzel für {belegart}: 1 bis 4 Buchstaben.")
        if len({wert.upper() for wert in kuerzel}) < len(kuerzel):
            meldungen.append("Jede Belegart braucht ein eigenes Kürzel.")
        if self.trenner not in TRENNER:
            meldungen.append("Trenner: Bindestrich oder keiner.")
        if not STELLEN_MIN <= self.stellen <= STELLEN_MAX:
            meldungen.append(f"Zähler: {STELLEN_MIN} bis {STELLEN_MAX} Stellen.")
        return meldungen

    def bereinigt(self) -> "Nummernformat":
        return replace(
            self,
            rechnung=self.rechnung.strip().upper(),
            lieferschein=self.lieferschein.strip().upper(),
            gutschrift=self.gutschrift.strip().upper(),
        )


STANDARD = Nummernformat()


@dataclass(frozen=True)
class FormatStand:
    ab_jahr: int
    format: Nummernformat


def format_fuer_jahr(staende: tuple[FormatStand, ...] | list[FormatStand], jahr: int) -> Nummernformat:
    gueltige = [stand for stand in staende if stand.ab_jahr <= jahr]
    return max(gueltige, key=lambda stand: stand.ab_jahr).format if gueltige else STANDARD


def frueheste_gueltigkeit(aktuelles_jahr: int, letztes_belegjahr: int | None) -> int:
    """Ab welchem Jahr ein neues Format gelten darf.

    Ohne Beleg im laufenden (oder einem spaeteren) Jahr sofort, sonst erst im Jahr
    nach dem letzten Beleg - eine Nummernreihe wechselt nie mitten im Jahr.
    """
    if letztes_belegjahr is None or letztes_belegjahr < aktuelles_jahr:
        return aktuelles_jahr
    return letztes_belegjahr + 1


def staende_mit(staende: tuple[FormatStand, ...] | list[FormatStand], neu: FormatStand) -> tuple[FormatStand, ...]:
    """Neuen Stand einreihen; noch nicht wirksame spaetere Staende ersetzt er."""
    behalten = [stand for stand in staende if stand.ab_jahr < neu.ab_jahr]
    return tuple(sorted([*behalten, neu], key=lambda stand: stand.ab_jahr))
