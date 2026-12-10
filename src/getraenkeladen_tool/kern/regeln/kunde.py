"""Kunden-Regeln fuer Gewerbe-Erkennung und Beleg-Kontaktzeile.

Reiner Kern ohne UI-, DB- oder Dateisystem-Imports.
"""

import re

_GEWERBE_MUSTER = re.compile(
    r"(?:^|[\s,.\-/(])("
    r"gmbh|ag|kg|ohg|ug|e\.?\s?k\.?|gbr|partg|mbh|kgaa|co\.?\s?kg|e\.?\s?v\.?"
    r"|praxis|kanzlei|autohaus|gasthof|gasthaus|hotel|bäckerei|baeckerei|metzgerei"
    r"|apotheke|büro|buero|restaurant|café|cafe|werkstatt|bauunternehmen|gastronomie"
    r"|produktionsservice|vertrieb|logistik|technik|consulting|agency|studio|sports"
    r")(?:$|[\s,.\-/):])",
    re.IGNORECASE,
)


def sieht_nach_gewerbe_aus(name: str | None) -> bool:
    """Heuristik fuer sanften UI-Hinweis ('Firmenkunde? Preise netto anhaken')."""
    text = (name or "").strip()
    if not text:
        return False
    return bool(_GEWERBE_MUSTER.search(text))


def lieferschein_kontaktzeile(contact_name: str | None, phone: str | None) -> str | None:
    """Kompakte Kontaktzeile fuer den Fahrer direkt unter dem Lieferschein-Titelband."""
    parts = [part.strip() for part in (contact_name, phone) if part and part.strip()]
    return " · ".join(parts) or None
