"""Gleichzeitiges Bearbeiten erkennen: Was hat sich seit dem Laden geaendert?

Mit der gemeinsamen Datenbank auf der NAS koennen zwei Arbeitsplaetze denselben
Datensatz offen haben. Beim Speichern wird der beim Laden gemerkte Stand mit dem
aktuellen Stand der Datenbank verglichen; weicht er ab, hat inzwischen jemand
anderes gespeichert. Die Entscheidung (ueberschreiben oder abbrechen) trifft der
Sachbearbeiter - hier wird nur festgestellt, welche Felder betroffen sind.
"""

from collections.abc import Iterable, Mapping


def geaenderte_felder(geladen: Mapping, aktuell: Mapping, ignorieren: Iterable[str] = ()) -> list[str]:
    """Namen der Felder, die in beiden Staenden vorkommen und sich unterscheiden.

    Die Reihenfolge folgt dem geladenen Stand. Felder, die nur einer der beiden
    Staende kennt (z. B. reine Formularangaben), bleiben unberuecksichtigt.
    """
    ausgelassen = set(ignorieren)
    return [
        name
        for name, wert in geladen.items()
        if name not in ausgelassen and name in aktuell and aktuell[name] != wert
    ]
