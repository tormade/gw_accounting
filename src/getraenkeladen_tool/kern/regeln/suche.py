"""Tolerante Suche fuer alle Suchfelder.

"muller anita" findet "Müller Anita", ebenso "Mueller" oder "anita müller":
Umlaute und ihre Umschreibung (ae/oe/ue, ss) gelten als gleich, Gross/Klein
egal, und jedes eingegebene Wort muss irgendwo vorkommen - in beliebiger
Reihenfolge (Bedienbarkeits-Test 2026-10-17, Befund A4).
"""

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
