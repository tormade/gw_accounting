"""Vorschlag fuer das Zeitfenster einer neuen Bestellung.

Reihenfolge: Zeitfenster der letzten Bestellung des Kunden, sonst die Angabe
am Kunden (aus der Lieferkunden-Liste: Spalte "Vormittag"), sonst leer. Der
Vorschlag ist nur eine Vorbelegung - der Sachbearbeiter kann ihn frei aendern.
"""

ZEITFENSTER = ("vormittag", "nachmittag", "ganztags")


def _aus_freitext(text: str | None) -> str:
    """Erkennt ein Zeitfenster in freiem Text; mehrdeutige Angaben ergeben nichts."""
    wert = (text or "").strip().lower()
    if not wert:
        return ""
    if "ganztag" in wert:
        return "ganztags"
    vormittag = "vormittag" in wert
    nachmittag = "nachmittag" in wert
    if vormittag and not nachmittag:
        return "vormittag"
    if nachmittag and not vormittag:
        return "nachmittag"
    return ""


def zeitfenster_vorschlag(letzte_bestellung: str | None, kundenangabe: str | None) -> str:
    letzte = (letzte_bestellung or "").strip().lower()
    if letzte in ZEITFENSTER:
        return letzte
    return _aus_freitext(kundenangabe)
