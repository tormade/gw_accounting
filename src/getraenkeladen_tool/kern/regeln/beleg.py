from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Position:
    bezeichnung: str
    menge: int
    preis_cents: int
    pfand_cents: int = 0


@dataclass(frozen=True)
class PfandRueckgabe:
    bezeichnung: str
    menge: int
    pfand_cents: int


@dataclass(frozen=True)
class BelegParameter:
    lieferpauschale_aktiv: bool = False
    lieferpauschale_cents: int = 390
    mwst_satz: float = 0.19


@dataclass(frozen=True)
class BelegSummen:
    mengen_summe: int
    positionssummen_cents: list[int]
    ruecknahme_summen_cents: list[int]
    lieferwert_cents: int
    lieferpauschale_cents: int
    pfand_rueckgabe_cents: int
    brutto_cents: int
    netto_cents: int
    mwst_cents: int


def berechne_beleg(
    positionen: list[Position],
    ruecknahmen: list[PfandRueckgabe],
    parameter: BelegParameter,
) -> BelegSummen:
    positionssummen = [
        (position.preis_cents + position.pfand_cents) * position.menge
        for position in positionen
    ]
    ruecknahme_summen = [
        -ruecknahme.pfand_cents * ruecknahme.menge
        for ruecknahme in ruecknahmen
    ]
    lieferwert_cents = sum(positionssummen)
    lieferpauschale_cents = parameter.lieferpauschale_cents if parameter.lieferpauschale_aktiv else 0
    pfand_rueckgabe_cents = sum(ruecknahme_summen)
    brutto_cents = lieferwert_cents + lieferpauschale_cents + pfand_rueckgabe_cents
    netto_cents = round(brutto_cents / (1 + parameter.mwst_satz))
    mwst_cents = brutto_cents - netto_cents
    return BelegSummen(
        mengen_summe=sum(position.menge for position in positionen),
        positionssummen_cents=positionssummen,
        ruecknahme_summen_cents=ruecknahme_summen,
        lieferwert_cents=lieferwert_cents,
        lieferpauschale_cents=lieferpauschale_cents,
        pfand_rueckgabe_cents=pfand_rueckgabe_cents,
        brutto_cents=brutto_cents,
        netto_cents=netto_cents,
        mwst_cents=mwst_cents,
    )


@dataclass(frozen=True)
class MwstZeile:
    """Netto/MwSt. EINER Position, bereits pro Position gerundet (siehe ``berechne_mwst_zeile``)."""

    netto_cents: int
    mwst_cents: int
    mwst_satz: float  # Anteil, z. B. 0.19 fuer 19% - passend zu BelegParameter.mwst_satz


@dataclass(frozen=True)
class MwstGruppe:
    """Eine Zeile der Steueraufschluesselung: alle Positionen mit gleichem Satz."""

    mwst_satz: float
    netto_cents: int
    mwst_cents: int
    brutto_cents: int


def berechne_mwst_zeile(brutto_cents: int, mwst_satz: float) -> MwstZeile:
    """Rundet eine einzelne Bruttoposition in Netto/MwSt. - die Rundungsbasis fuer jede
    Position der E-Rechnung (EN16931 verlangt Rundung je Position, nicht je Beleg)."""
    netto_cents = round(brutto_cents / (1 + mwst_satz))
    return MwstZeile(netto_cents=netto_cents, mwst_cents=brutto_cents - netto_cents, mwst_satz=mwst_satz)


def berechne_mwst_aufschluesselung(zeilen: list[MwstZeile]) -> list[MwstGruppe]:
    """Gruppiert bereits pro Position gerundete Netto-/MwSt.-Betraege nach Steuersatz.

    Wichtig: Hier wird nur noch ADDIERT, nicht mehr gerundet. Eine EN16931-Rechnung
    verlangt (Regeln BR-CO-10, BR-S-08), dass die Summe der Steueraufschluesselung
    exakt der Summe der Positions-Nettobetraege entspricht. Wuerde man stattdessen
    den Bruttobetrag je Gruppe aufsummieren und erst dann EINMAL runden (wie
    ``berechne_beleg`` es fuer den gesamten Beleg tut), koennte das Ergebnis um ein
    bis zwei Cent von der Summe der (unabhaengig je Position gerundeten) Positionen
    abweichen - genau der Fehler, den ein EN16931-Validator als BR-CO-10/BR-S-08
    zurueckweist. Bei nur einer Position entspricht das Ergebnis trotzdem exakt dem
    von ``berechne_beleg`` (siehe Test), weil dort nur eine Rundung stattfindet.
    """
    netto_je_satz: dict[float, int] = defaultdict(int)
    mwst_je_satz: dict[float, int] = defaultdict(int)
    for zeile in zeilen:
        netto_je_satz[zeile.mwst_satz] += zeile.netto_cents
        mwst_je_satz[zeile.mwst_satz] += zeile.mwst_cents

    gruppen = []
    for satz in sorted(netto_je_satz):
        netto_cents = netto_je_satz[satz]
        mwst_cents = mwst_je_satz[satz]
        gruppen.append(
            MwstGruppe(
                mwst_satz=satz,
                netto_cents=netto_cents,
                mwst_cents=mwst_cents,
                brutto_cents=netto_cents + mwst_cents,
            )
        )
    return gruppen
