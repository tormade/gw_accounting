"""Bestellstatus: was in welchem Zustand erlaubt ist.

Eine Stelle statt verstreuter Statusabfragen in Oberflaeche und Services
(Dolibarr-Muster "nur erlaubte Aktionen sind klickbar"). Die Werte in der
Datenbank bleiben unveraendert; hier kommen nur Anzeige und Regeln dazu.
"""

from . import begriffe

GEPLANT = "geplant"
LIEFERSCHEIN_RAUS = "lieferauftrag_erstellt"
BERECHNET = "fakturiert"
ARCHIVIERT = "archiviert"

BEARBEITEN = "bearbeiten"
LIEFERSCHEIN_ERSTELLEN = "lieferschein_erstellen"
RECHNUNG_ERSTELLEN = "rechnung_erstellen"
RUECKLAUF_ABRECHNEN = "ruecklauf_abrechnen"
ARCHIVIEREN = "archivieren"

ANZEIGE = {
    GEPLANT: begriffe.BESTELLT,
    LIEFERSCHEIN_RAUS: begriffe.GELIEFERT,
    BERECHNET: begriffe.BERECHNET,
    ARCHIVIERT: "Archiviert",
}

# Farbton fuer die Statusplakette (ui/layouts.py StatusPill, theme.py QLabel#statusPill).
TON = {
    GEPLANT: "neutral",
    LIEFERSCHEIN_RAUS: "offen",
    BERECHNET: "erledigt",
    ARCHIVIERT: "neutral",
}

_ERLAUBT = {
    GEPLANT: frozenset({BEARBEITEN, LIEFERSCHEIN_ERSTELLEN, RECHNUNG_ERSTELLEN, ARCHIVIEREN}),
    LIEFERSCHEIN_RAUS: frozenset({BEARBEITEN, LIEFERSCHEIN_ERSTELLEN, RECHNUNG_ERSTELLEN, RUECKLAUF_ABRECHNEN, ARCHIVIEREN}),
    BERECHNET: frozenset({ARCHIVIEREN}),
    ARCHIVIERT: frozenset(),
}

_SPERRGRUND = {
    BERECHNET: "Bereits berechnet. Korrektur nur über Stornierung der Rechnung.",
    ARCHIVIERT: "Bestellung ist archiviert.",
}


def anzeige(status: str | None) -> str:
    return ANZEIGE.get(status or GEPLANT, status or begriffe.BESTELLT)


def ton(status: str | None) -> str:
    return TON.get(status or GEPLANT, "neutral")


def erlaubte_aktionen(status: str | None) -> frozenset[str]:
    # Unbekannte Altwerte verhalten sich wie eine offene Bestellung.
    return _ERLAUBT.get(status or GEPLANT, _ERLAUBT[GEPLANT])


def ist_erlaubt(status: str | None, aktion: str) -> bool:
    return aktion in erlaubte_aktionen(status)


def sperrgrund(status: str | None, aktion: str) -> str | None:
    """Ein deutscher Satz fuer Tooltip/Meldung, warum die Aktion gesperrt ist."""
    if ist_erlaubt(status, aktion):
        return None
    if status == GEPLANT and aktion == RUECKLAUF_ABRECHNEN:
        return "Es gibt noch keinen Lieferschein."
    return _SPERRGRUND.get(status or GEPLANT, "In diesem Zustand nicht möglich.")
