"""Zwei Kundendatensaetze zusammenfuehren: Welche Felder uebernimmt der bleibende Kunde?

Regeln (Dolibarr ``mergeCompany``, angepasst):

* Leere Felder des bleibenden Kunden werden aus dem entfallenden ergaenzt.
* Notizen werden angehaengt, wenn sie sich unterscheiden.
* Ja/Nein-Merkmale gelten, wenn sie bei einem der beiden gesetzt sind.
* Beim letzten Lieferdatum gilt das spaetere.
* Haben beide unterschiedliche Angaben (z. B. zwei Adressen), wird nichts geraten:
  Der bleibende Kunde behaelt seinen Wert, der Unterschied wird gemeldet.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

NOTIZ_FELDER = frozenset({"delivery_notes", "internal_notes"})
JA_NEIN_FELDER = frozenset({"self_reporting", "abo_active"})
SPAETESTES_FELDER = frozenset({"last_delivery_date"})


@dataclass(frozen=True, slots=True)
class Zusammenfuehrung:
    # Feld -> neuer Wert fuer den bleibenden Kunden
    aenderungen: dict = field(default_factory=dict)
    # Feld -> (Wert des bleibenden, Wert des entfallenden Kunden); bleibt unveraendert
    unterschiede: dict = field(default_factory=dict)


def _leer(wert) -> bool:
    return wert is None or wert == 0 or (isinstance(wert, str) and not wert.strip())


def _gleich(a, b) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().casefold() == b.strip().casefold()
    return a == b


def fuehre_felder_zusammen(bleibt: Mapping, entfaellt: Mapping) -> Zusammenfuehrung:
    aenderungen: dict = {}
    unterschiede: dict = {}
    for name, eigener in bleibt.items():
        if name not in entfaellt:
            continue
        anderer = entfaellt[name]
        if name in JA_NEIN_FELDER:
            if bool(anderer) and not bool(eigener):
                aenderungen[name] = True
            continue
        if _leer(anderer):
            continue
        if _leer(eigener):
            aenderungen[name] = anderer
            continue
        if _gleich(eigener, anderer):
            continue
        if name in NOTIZ_FELDER:
            aenderungen[name] = f"{str(eigener).strip()} | {str(anderer).strip()}"
        elif name in SPAETESTES_FELDER:
            if str(anderer) > str(eigener):
                aenderungen[name] = anderer
        else:
            unterschiede[name] = (eigener, anderer)
    return Zusammenfuehrung(aenderungen, unterschiede)
