"""Zahlungsregeln: Die Zahlart bestimmt Fusstext und Faelligkeit einer Rechnung.

Kernregel ohne Abhaengigkeiten: keine Datenbank, keine Oberflaeche, kein
Dateisystem. Die Regeln arbeiten nur auf einfachen Werten und sind dadurch
isoliert testbar.
"""

from datetime import date, timedelta


SEPA_FUSSTEXT = "Rechnungsbetrag wird per Sepa Basis Lastschrift Mandat eingezogen."
UEBERWEISUNG_ZAHLUNGSZIEL_TAGE = 7
RECHNUNG = "Rechnung"


def ist_ueberweisung(zahlart: str | None) -> bool:
    normalisiert = (zahlart or "").lower().replace("ü", "ue")
    return "ueberweisung" in normalisiert


def ist_sepa(zahlart: str | None) -> bool:
    normalisiert = (zahlart or "").lower()
    return "sepa" in normalisiert or "lastschrift" in normalisiert


def faelligkeitsdatum(belegart: str, zahlart: str | None, belegdatum: str) -> str | None:
    """Faelligkeit nur bei Ueberweisung: Belegdatum plus Zahlungsziel."""
    if belegart != RECHNUNG or not ist_ueberweisung(zahlart):
        return None
    try:
        gerechnet = date.fromisoformat(belegdatum) + timedelta(days=UEBERWEISUNG_ZAHLUNGSZIEL_TAGE)
    except ValueError:
        return None
    return gerechnet.isoformat()


def fusstext(
    belegart: str,
    zahlart: str | None,
    belegdatum: str,
    vorgabe: str | None = None,
) -> str | None:
    """Zahlungshinweis fuer den Belegfuss.

    Eine ausdrueckliche Vorgabe aus dem Vorgang hat Vorrang. Sonst folgt der Text
    der Zahlart des Kunden; Lieferscheine bekommen keinen Zahlungshinweis.
    """
    if vorgabe:
        return vorgabe
    if belegart != RECHNUNG:
        return None
    if ist_ueberweisung(zahlart):
        faellig = faelligkeitsdatum(belegart, zahlart, belegdatum)
        if faellig is not None:
            return f"Bitte ueberweisen Sie den Rechnungsbetrag bis zum {faellig}."
        return "Bitte ueberweisen Sie den Rechnungsbetrag."
    if ist_sepa(zahlart):
        return SEPA_FUSSTEXT
    return None
