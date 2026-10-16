"""Eurobetraege aus Benutzereingaben lesen.

Eine einzige Stelle fuer alle Eingabefelder: Vorher hatte jedes Fenster eine
eigene Kopie, die jeden Punkt entfernte - aus "12.99" wurde so still 1299,00 EUR.
"""

import re

UNGUELTIGER_BETRAG = "Bitte einen Betrag wie 12,99 eingeben."

_WAEHRUNG = re.compile(r"\s*(eur|€)\s*$", re.IGNORECASE)


def parse_euro_cents(text: str | None) -> int:
    """Liest einen nicht-negativen Eurobetrag und gibt Cent zurueck.

    Gueltig sind z. B. "12,99", "12.99", "1.234,56", "1,234.56", "12,99 EUR",
    "12,99 €" und "1.234" (Tausenderpunkt). Leer ergibt 0. Alles andere wirft
    ``ValueError`` mit einem Satz, der direkt in der Oberflaeche stehen kann.
    """
    value = _WAEHRUNG.sub("", (text or "").strip()).replace(" ", "")
    if not value:
        return 0
    if value.startswith("-"):
        raise ValueError("Bitte keinen negativen Betrag eingeben.")

    if "," in value and "." in value:
        # Das zuletzt stehende Zeichen ist das Dezimalzeichen.
        decimal, thousands = (",", ".") if value.rfind(",") > value.rfind(".") else (".", ",")
        value = value.replace(thousands, "").replace(decimal, ".")
    elif "," in value:
        value = value.replace(",", ".")
    elif value.count(".") == 1 and re.fullmatch(r"\d{1,3}\.\d{3}", value):
        value = value.replace(".", "")

    if not re.fullmatch(r"\d+(\.\d{1,2})?|\.\d{1,2}", value):
        raise ValueError(UNGUELTIGER_BETRAG)
    return int(round(float(value) * 100))


def parse_euro_cents_or_zero(text: str | None) -> int:
    """Fuer Live-Summen waehrend der Eingabe: Unfertiges zaehlt als 0."""
    try:
        return parse_euro_cents(text)
    except ValueError:
        return 0


_ANZEIGE_BETRAG = re.compile(r"^([−-]?)(\d{1,3}(?:\.\d{3})*|\d+),(\d{2})\s?(?:EUR|€)$")


def anzeige_betrag_cents(text: str | None) -> int | None:
    """Liest einen angezeigten Betrag ("1.234,56 €", "−3,90 €") zurueck; sonst None.

    Fuer Listen (Sortieren, Summenzeile, Excel-Export), nicht fuer Eingabefelder.
    """
    match = _ANZEIGE_BETRAG.match((text or "").strip())
    if match is None:
        return None
    sign, whole, cents = match.groups()
    amount = int(whole.replace(".", "")) * 100 + int(cents)
    return -amount if sign else amount
