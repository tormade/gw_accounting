"""Leergut-Zeilen auf dem Lieferschein: Pfandstufen vorgedruckt, der Fahrer traegt ein.

Wunsch Thomas 2026-11-08 ("so sind bisher auch die Lieferscheine"): Unten auf dem
Lieferschein stehen die Pfandstufen schon da (- 3,10 EUR, - 4,50 EUR, - 1,50 EUR);
die Anzahl schreibt der Fahrer beim Kunden von Hand dazu. Ist eine Rueckgabe schon
bekannt, steht ihre Anzahl in der passenden Zeile; Rueckgaben mit anderem Betrag
folgen danach.
"""


def lieferschein_leergutzeilen(
    rueckgabe_cents: list[int], stufen: tuple[int, ...] | list[int], max_zeilen: int | None = None
) -> list[tuple[int | None, int]]:
    """Reihenfolge der Leergutzeilen als (Index der Rueckgabe oder None, Pfand in Cent).

    ``None`` heisst: vorgedruckte Stufe ohne Anzahl. Jede Rueckgabe erscheint genau
    einmal; reicht ``max_zeilen`` nicht, fallen zuerst vorgedruckte Stufen weg.
    """
    offen = list(enumerate(rueckgabe_cents))
    zeilen: list[tuple[int | None, int]] = []
    for cents in stufen:
        treffer = next((eintrag for eintrag in offen if eintrag[1] == cents), None)
        if treffer is not None:
            offen.remove(treffer)
            zeilen.append(treffer)
        else:
            zeilen.append((None, cents))
    zeilen.extend(offen)
    if max_zeilen is not None:
        while len(zeilen) > max_zeilen:
            leer = next((position for position in range(len(zeilen) - 1, -1, -1) if zeilen[position][0] is None), None)
            if leer is None:
                break
            del zeilen[leer]
    return zeilen
