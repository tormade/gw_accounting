"""Lieferpauschale: entfaellt ab einer Zahl von Traegern (Zielbild, Branchenvergleich Nr. 4).

Kernregel ohne Abhaengigkeiten. "Traeger" = gelieferte Gebinde mit Pfand (Kisten,
Faesser); Einwegware ohne Pfand zaehlt nicht. Das Ergebnis ist ein Vorschlag - die
Sachbearbeitung kann ihn immer aendern.
"""


def traeger(positionen: list[tuple[int, int]]) -> int:
    """Summe der Mengen aller Positionen mit Pfand; ``positionen`` = (Menge, Pfand in Cent)."""
    return sum(max(menge, 0) for menge, pfand in positionen if pfand > 0)


def lieferpauschale_vorschlag(anzahl_traeger: int, ab_traegern: int) -> bool:
    """True = Pauschale berechnen (weniger Traeger als die Schwelle)."""
    return anzahl_traeger < ab_traegern
