"""Fortschritt eines Vorgangs: Bestellt -> Geliefert -> Berechnet -> Bezahlt.

Kernregel ohne Abhaengigkeiten. Die Karten zeigen damit auf einen Blick, wo ein
Vorgang steht und was als Naechstes kommt - ohne dass man ein Statuswort deuten muss.
"""

from dataclasses import dataclass

from . import begriffe

ERLEDIGT = "erledigt"
NAECHSTER = "naechster"
SPAETER = "spaeter"


@dataclass(frozen=True, slots=True)
class Schritt:
    name: str
    zustand: str  # ERLEDIGT, NAECHSTER oder SPAETER
    erklaerung: str = ""


_NAECHSTER_SCHRITT = {
    begriffe.GELIEFERT: f"Als Nächstes: {begriffe.LIEFERSCHEIN_ERSTELLEN}.",
    begriffe.BERECHNET: f"Als Nächstes: {begriffe.RUECKLAUF_ABRECHNEN} – daraus entsteht die Rechnung.",
    begriffe.BEZAHLT: f"Als Nächstes: {begriffe.ZAHLUNG_ERFASSEN}.",
}


def vorgangs_fortschritt(
    *, lieferschein: bool, rechnung: bool, bezahlt: bool
) -> tuple[Schritt, ...]:
    """Die vier Schritte mit Zustand. Genau ein Schritt ist der naechste, solange etwas fehlt.

    Eine Rechnung ohne Lieferschein (Sofort-Rechnung) gilt als geliefert: Der Schritt
    wurde uebersprungen, nicht vergessen.
    """
    erledigt = {
        begriffe.BESTELLT: True,
        begriffe.GELIEFERT: lieferschein or rechnung,
        begriffe.BERECHNET: rechnung,
        begriffe.BEZAHLT: rechnung and bezahlt,
    }
    schritte = []
    naechster_vergeben = False
    for name in begriffe.SCHRITTE:
        if erledigt[name]:
            zustand = ERLEDIGT
        elif not naechster_vergeben:
            zustand = NAECHSTER
            naechster_vergeben = True
        else:
            zustand = SPAETER
        schritte.append(Schritt(name, zustand, begriffe.SCHRITT_ERKLAERUNG[name]))
    return tuple(schritte)


def naechster_schritt_text(schritte: tuple[Schritt, ...], teilbezahlt: bool = False) -> str:
    """Ein Satz zum naechsten Schritt, z. B. fuer die Zeile unter der Anzeige."""
    for schritt in schritte:
        if schritt.zustand == NAECHSTER:
            if schritt.name == begriffe.BEZAHLT and teilbezahlt:
                return "Teilweise bezahlt. Als Nächstes: restliche Zahlung erfassen."
            return _NAECHSTER_SCHRITT[schritt.name]
    return "Abgeschlossen." if schritte else ""
