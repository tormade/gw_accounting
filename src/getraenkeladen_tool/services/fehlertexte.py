"""Technische Datenbankfehler in Saetze uebersetzen, die man im Buero versteht.

Im Mehrplatzbetrieb (Datenbank auf der NAS) kann es vorkommen, dass ein anderer
PC gerade laenger schreibt oder die Netzwerkverbindung kurz weg ist. Statt
"(sqlite3.OperationalError) database is locked [SQL: ...]" soll dann stehen,
was passiert ist und was zu tun ist.
"""

BELEGT = (
    "Die Datenbank ist gerade von einem anderen Arbeitsplatz belegt. "
    "Bitte einen Moment warten und es noch einmal versuchen."
)
VERBINDUNG_WEG = (
    "Die Verbindung zur Datenbank ist unterbrochen (NAS oder Netzwerk). Die letzte Aktion wurde "
    "nicht gespeichert. Bitte Netzwerk und NAS prüfen und das Programm neu starten."
)


def verstaendlicher_datenbankfehler(fehler) -> str | None:
    text = str(fehler).lower()
    if "database is locked" in text or "database is busy" in text:
        return BELEGT
    if "disk i/o error" in text or "unable to open database file" in text:
        return VERBINDUNG_WEG
    return None


def mit_verstaendlichem_text(text: str) -> str:
    """Meldung durch den verstaendlichen Satz ersetzen, wenn sie ein Datenbankfehler ist."""
    return verstaendlicher_datenbankfehler(text) or text
