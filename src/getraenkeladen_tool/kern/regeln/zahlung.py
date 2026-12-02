"""Zahlungsregeln: Die Zahlart bestimmt Fusstext und Faelligkeit einer Rechnung.

Kernregel ohne Abhaengigkeiten: keine Datenbank, keine Oberflaeche, kein
Dateisystem. Die Regeln arbeiten nur auf einfachen Werten und sind dadurch
isoliert testbar.
"""

from datetime import date, timedelta


SEPA_FUSSTEXT = "Rechnungsbetrag wird per Sepa Basis Lastschrift Mandat eingezogen."
BAR_FUSSTEXT = "Rechnungsbetrag bar erhalten am"
UEBERWEISUNG_ZAHLUNGSZIEL_TAGE = 7
RECHNUNG = "Rechnung"


def ist_ueberweisung(zahlart: str | None) -> bool:
    normalisiert = (zahlart or "").lower().replace("ü", "ue")
    return "ueberweisung" in normalisiert


def ist_bar(zahlart: str | None) -> bool:
    return (zahlart or "").strip().lower().startswith("bar")


def ist_sepa(zahlart: str | None) -> bool:
    normalisiert = (zahlart or "").lower()
    return "sepa" in normalisiert or "lastschrift" in normalisiert


def faelligkeitsdatum(
    belegart: str,
    zahlart: str | None,
    belegdatum: str,
    zahlungsziel_tage: int = UEBERWEISUNG_ZAHLUNGSZIEL_TAGE,
) -> str | None:
    """Faelligkeit nur bei Ueberweisung: Belegdatum plus Zahlungsziel (einstellbar)."""
    if belegart != RECHNUNG or not ist_ueberweisung(zahlart):
        return None
    try:
        gerechnet = date.fromisoformat(belegdatum) + timedelta(days=zahlungsziel_tage)
    except ValueError:
        return None
    return gerechnet.isoformat()


def fusstext(
    belegart: str,
    zahlart: str | None,
    belegdatum: str,
    vorgabe: str | None = None,
    zahlungsziel_tage: int = UEBERWEISUNG_ZAHLUNGSZIEL_TAGE,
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
        faellig = faelligkeitsdatum(belegart, zahlart, belegdatum, zahlungsziel_tage)
        if faellig is not None:
            return f"Bitte überweisen Sie den Rechnungsbetrag bis zum {_deutsches_datum(faellig)}."
        return "Bitte überweisen Sie den Rechnungsbetrag."
    if ist_sepa(zahlart):
        return SEPA_FUSSTEXT
    if ist_bar(zahlart):
        # Christianes Barzahler-Rechnung: keine eigene Quittung mehr, der Satz bestaetigt
        # den Empfang. Datum = Rechnungsdatum (= Lieferdatum, an dem der Fahrer kassiert).
        try:
            return f"{BAR_FUSSTEXT} {_deutsches_datum(belegdatum)}"
        except ValueError:
            return BAR_FUSSTEXT
    return None


def _deutsches_datum(iso_datum: str) -> str:
    """2026-07-08 -> 08.07.2026, so wie es auf einer deutschen Rechnung steht."""
    return date.fromisoformat(iso_datum).strftime("%d.%m.%Y")
