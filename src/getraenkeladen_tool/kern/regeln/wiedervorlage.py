"""Wiedervorlage: wann ein Kunde das naechste Mal angerufen wird.

Kernregel ohne Abhaengigkeiten. Abgeleitet aus der Lieferkunden-Liste, in der bei
allen Kunden gilt: naechster Kontakt = letzte Lieferung + Rhythmus (Wochen).
"""

from datetime import date, timedelta

# Ergebnis eines Anrufs -> Anzeige
ERGEBNISSE = {
    "bestellt": "Bestellt",
    "kein_bedarf": "Kein Bedarf",
    "nicht_erreicht": "Nicht erreicht",
    "rueckruf": "Rückruf vereinbart",
}


def naechster_werktag(heute: date) -> date:
    """Naechster Buerotag. Samstag ist Buerotag (8.30-12.30), Sonntag nicht."""
    tag = heute + timedelta(days=1)
    if tag.weekday() == 6:
        tag += timedelta(days=1)
    return tag


def naechster_kontakt(ergebnis: str, heute: date, rhythmus_wochen: int) -> date:
    """Vorschlag nach einem Anruf; die Sachbearbeitung kann ihn immer aendern."""
    if ergebnis in {"nicht_erreicht", "rueckruf"}:
        return naechster_werktag(heute)
    return heute + timedelta(weeks=max(1, rhythmus_wochen))


def kontakt_nach_lieferung(lieferdatum: date, rhythmus_wochen: int) -> date:
    """Wie in der Excel-Liste: Lieferung + Rhythmus."""
    return lieferdatum + timedelta(weeks=max(1, rhythmus_wochen))
