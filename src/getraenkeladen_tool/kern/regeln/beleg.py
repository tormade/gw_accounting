from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP


def _satz_decimal(mwst_satz: float) -> Decimal:
    return Decimal(str(mwst_satz))


def _runde_cent(wert: Decimal) -> int:
    """Kaufmaennisches Runden (HALF_UP) auf ganze Cent - identisch zu Excel =ROUND(..., 2)."""
    return int(wert.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class Position:
    bezeichnung: str
    menge: int
    preis_cents: int
    pfand_cents: int = 0
    # Steuersatz als Anteil (0.19 / 0.07). None = Standardsatz aus BelegParameter.
    mwst_satz: float | None = None
    # Zuschlag (z. B. Stockwerkszuschlag): zaehlt im Geldwert mit, nicht in "Anz.".
    ist_zuschlag: bool = False


@dataclass(frozen=True)
class PfandRueckgabe:
    bezeichnung: str
    menge: int
    pfand_cents: int
    mwst_satz: float | None = None


@dataclass(frozen=True)
class BelegParameter:
    lieferpauschale_aktiv: bool = False
    lieferpauschale_cents: int = 390
    mwst_satz: float = 0.19
    # Netto-Beleg fuer Gewerbekunden (Christiane, 30.11.2026, Beispiel Scott): Preise,
    # Pfand und Pauschale sind Nettobetraege, die MwSt. kommt je Satz obendrauf.
    preise_netto: bool = False


def nettopreis(brutto_cents: int, mwst_satz: float) -> int:
    """Netto-Einzelpreis zum Brutto-Artikelpreis, kaufmaennisch auf den Cent gerundet (11,01 -> 9,25)."""
    return _runde_cent(Decimal(brutto_cents) / (Decimal("1") + _satz_decimal(mwst_satz)))


def bruttopreis(netto_cents: int, mwst_satz: float) -> int:
    """Umkehrung von ``nettopreis``: nettopreis(bruttopreis(n)) == n fuer jeden Preis."""
    return _runde_cent(Decimal(netto_cents) * (Decimal("1") + _satz_decimal(mwst_satz)))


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
    # Netto/MwSt. je Zeile in der Reihenfolge Positionen, Pfand-Rueckgaben,
    # Lieferpauschale. Ihre Summe ergibt exakt netto_cents/mwst_cents - PDF, Excel,
    # Karte und E-Rechnung lesen alle dieses eine Ergebnis.
    zeilen: list[MwstZeile] = field(default_factory=list)
    mwst_gruppen: list[MwstGruppe] = field(default_factory=list)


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
    summe_cents = lieferwert_cents + lieferpauschale_cents + pfand_rueckgabe_cents

    standard = parameter.mwst_satz
    bruttozeilen = [
        (summe, standard if position.mwst_satz is None else position.mwst_satz)
        for summe, position in zip(positionssummen, positionen)
    ]
    bruttozeilen += [
        (summe, standard if ruecknahme.mwst_satz is None else ruecknahme.mwst_satz)
        for summe, ruecknahme in zip(ruecknahme_summen, ruecknahmen)
    ]
    if lieferpauschale_cents:
        bruttozeilen.append((lieferpauschale_cents, standard))
    if parameter.preise_netto:
        # Die Zeilensummen sind netto: MwSt. je Satz = round(Netto * Satz).
        zeilen = verteile_mwst_auf_netto(bruttozeilen)
        gruppen = berechne_mwst_aufschluesselung(zeilen)
        netto_cents = summe_cents
        mwst_cents = sum(gruppe.mwst_cents for gruppe in gruppen)
        brutto_cents = netto_cents + mwst_cents
    else:
        zeilen = verteile_mwst(bruttozeilen)
        gruppen = berechne_mwst_aufschluesselung(zeilen)
        brutto_cents = summe_cents
        netto_cents = sum(gruppe.netto_cents for gruppe in gruppen)
        mwst_cents = brutto_cents - netto_cents
    return BelegSummen(
        mengen_summe=sum(position.menge for position in positionen if not position.ist_zuschlag),
        positionssummen_cents=positionssummen,
        ruecknahme_summen_cents=ruecknahme_summen,
        lieferwert_cents=lieferwert_cents,
        lieferpauschale_cents=lieferpauschale_cents,
        pfand_rueckgabe_cents=pfand_rueckgabe_cents,
        brutto_cents=brutto_cents,
        netto_cents=netto_cents,
        mwst_cents=mwst_cents,
        zeilen=zeilen,
        mwst_gruppen=gruppen,
    )


def verteile_mwst(bruttozeilen: list[tuple[int, float]]) -> list[MwstZeile]:
    """Netto/MwSt. je Zeile, so dass jede Satzgruppe exakt kaufmaennisch gerundet Brutto / (1 + Satz) ergibt.

    Wie Odoo ("round globally"): Erst je Zeile runden, dann den Rundungsrest der
    Gruppe auf die betragsmaessig groesste Zeile legen. So stimmen Beleg-Netto
    (AGENTS.md: Netto = Brutto / 1,19 je Satz), die Summe der Zeilen und die
    Steueraufschluesselung der E-Rechnung (BR-CO-10) immer ueberein.
    """
    zeilen = [berechne_mwst_zeile(brutto, satz) for brutto, satz in bruttozeilen]
    for satz in {satz for _brutto, satz in bruttozeilen}:
        indizes = [index for index, (_brutto, zeilensatz) in enumerate(bruttozeilen) if zeilensatz == satz]
        ziel = nettopreis(sum(bruttozeilen[index][0] for index in indizes), satz)
        rest = ziel - sum(zeilen[index].netto_cents for index in indizes)
        if rest:
            groesste = max(indizes, key=lambda index: abs(bruttozeilen[index][0]))
            netto = zeilen[groesste].netto_cents + rest
            zeilen[groesste] = MwstZeile(netto, bruttozeilen[groesste][0] - netto, satz)
    return zeilen


def verteile_mwst_auf_netto(nettozeilen: list[tuple[int, float]]) -> list[MwstZeile]:
    """MwSt. je Nettozeile, so dass jede Satzgruppe exakt kaufmaennisch gerundet Netto * Satz ergibt.

    Gegenstueck zu ``verteile_mwst`` fuer Netto-Belege: erst je Zeile runden, den
    Rundungsrest der Gruppe auf die betragsmaessig groesste Zeile legen.
    """
    zeilen = [MwstZeile(netto, _runde_cent(Decimal(netto) * _satz_decimal(satz)), satz) for netto, satz in nettozeilen]
    for satz in {satz for _netto, satz in nettozeilen}:
        indizes = [index for index, (_netto, zeilensatz) in enumerate(nettozeilen) if zeilensatz == satz]
        ziel = _runde_cent(Decimal(sum(nettozeilen[index][0] for index in indizes)) * _satz_decimal(satz))
        rest = ziel - sum(zeilen[index].mwst_cents for index in indizes)
        if rest:
            groesste = max(indizes, key=lambda index: abs(nettozeilen[index][0]))
            zeilen[groesste] = MwstZeile(zeilen[groesste].netto_cents, zeilen[groesste].mwst_cents + rest, satz)
    return zeilen


def summen_aus_nettozeilen(nettozeilen: list[tuple[int, float]]) -> tuple[int, int, list[MwstGruppe]]:
    """(netto, mwst, gruppen) fuer gespeicherte Zeilen eines Netto-Belegs."""
    gruppen = berechne_mwst_aufschluesselung(verteile_mwst_auf_netto(nettozeilen))
    netto = sum(netto for netto, _satz in nettozeilen)
    return netto, sum(gruppe.mwst_cents for gruppe in gruppen), gruppen


def summen_aus_bruttozeilen(bruttozeilen: list[tuple[int, float]]) -> tuple[int, int, list[MwstGruppe]]:
    """(netto, mwst, gruppen) fuer bereits gespeicherte Zeilen, z. B. den Beleg-Snapshot."""
    gruppen = berechne_mwst_aufschluesselung(verteile_mwst(bruttozeilen))
    netto = sum(gruppe.netto_cents for gruppe in gruppen)
    brutto = sum(brutto for brutto, _satz in bruttozeilen)
    return netto, brutto - netto, gruppen


def berechne_mwst_zeile(brutto_cents: int, mwst_satz: float) -> MwstZeile:
    """Rundet eine einzelne Bruttoposition kaufmaennisch in Netto/MwSt. - die Rundungsbasis fuer jede
    Position der E-Rechnung (EN16931 verlangt Rundung je Position, nicht je Beleg)."""
    netto_cents = nettopreis(brutto_cents, mwst_satz)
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
