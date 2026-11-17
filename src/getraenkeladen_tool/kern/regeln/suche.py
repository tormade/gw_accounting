"""Tolerante Suche fuer alle Suchfelder.

"muller anita" findet "Müller Anita", ebenso "Mueller" oder "anita müller":
Umlaute und ihre Umschreibung (ae/oe/ue, ss) gelten als gleich, Gross/Klein
egal, und jedes eingegebene Wort muss irgendwo vorkommen - in beliebiger
Reihenfolge (Bedienbarkeits-Test 2026-10-17, Befund A4).

Reihenfolge der Treffer (Rueckmeldung 2026-11-08): Wer "Ver" tippt, sucht meist
etwas, das mit "Ver" beginnt. Darum zuerst der Name, der genau so heisst, dann
Namen, die so beginnen, dann Namen mit einem spaeteren Wort, das so beginnt,
dann "ver" mitten im Namen, zuletzt Treffer nur in Adresse oder Nummer.
"""

from collections.abc import Callable, Iterable
from typing import TypeVar

T = TypeVar("T")

# Rangstufen, kleiner ist besser.
GENAU = 0
NAME_BEGINNT = 1
WORT_BEGINNT = 2
IM_NAMEN = 3
NUR_NEBENTEXT = 4

_UMLAUTE = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss", "é": "e", "è": "e"})


def such_schluessel(text: str | None) -> str:
    value = (text or "").casefold().translate(_UMLAUTE)
    for digraph, vowel in (("ae", "a"), ("oe", "o"), ("ue", "u")):
        value = value.replace(digraph, vowel)
    return " ".join(value.split())


def passt(suchtext: str | None, *texte: str | None) -> bool:
    """True, wenn jedes Wort der Suche in einem der Texte vorkommt."""
    woerter = such_schluessel(suchtext).split()
    if not woerter:
        return True
    heuhaufen = such_schluessel(" ".join(text or "" for text in texte))
    return all(wort in heuhaufen for wort in woerter)


def trefferguete(suchtext: str | None, name: str | None, *weitere: str | None) -> int | None:
    """Rang des Treffers (0 = bester) oder None, wenn nichts passt.

    ``name`` ist das, was in der Liste steht (Kunden- oder Artikelname);
    ``weitere`` sind Nebentexte wie Adresse, Telefon oder Artikelnummer.
    """
    suche = such_schluessel(suchtext)
    woerter = suche.split()
    if not woerter:
        return GENAU
    if not passt(suchtext, name, *weitere):
        return None
    name_key = such_schluessel(name)
    if name_key == suche:
        return GENAU
    if name_key.startswith(suche):
        return NAME_BEGINNT
    name_woerter = name_key.split()
    if all(any(teil.startswith(wort) for teil in name_woerter) for wort in woerter):
        return WORT_BEGINNT
    if all(wort in name_key for wort in woerter):
        return IM_NAMEN
    return NUR_NEBENTEXT


def sortiere_nach_treffer(
    suchtext: str | None, eintraege: Iterable[T], key: Callable[[T], tuple]
) -> list[T]:
    """Treffer nach Rang, bei gleichem Rang alphabetisch; Nicht-Treffer fallen weg.

    ``key`` liefert (Name, Nebentexte ...) des Eintrags. Ohne Suchtext bleibt die
    Reihenfolge unveraendert.
    """
    liste = list(eintraege)
    if not such_schluessel(suchtext):
        return liste
    bewertet = []
    for eintrag in liste:
        texte = key(eintrag)
        rang = trefferguete(suchtext, *texte)
        if rang is not None:
            bewertet.append((rang, such_schluessel(texte[0] if texte else ""), eintrag))
    bewertet.sort(key=lambda zeile: (zeile[0], zeile[1]))
    return [eintrag for _rang, _name, eintrag in bewertet]
