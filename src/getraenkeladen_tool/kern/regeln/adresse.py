"""Adress-Helfer fuer strukturierte Felder (Strasse, PLZ, Ort) und Rueckwaertskompatibilitaet.

Der Kern haengt von nichts ab: reine Zeichenketten-Logik ohne DB/UI/Dateisystem.
"""

import re

_PLZ_ORT = re.compile(r"^(?P<line>.*?),?\s*(?P<plz>\d{5})\s+(?P<ort>.+)$")


def zerlege_adresse(address: str | None) -> tuple[str | None, str | None, str | None]:
    """'Marktplatz 4, 85354 Freising' (auch zweizeilig) -> (Strasse, PLZ, Ort).

    Passt das Muster nicht, landet der gesamte Text in der Strasse; PLZ und Ort bleiben None.
    """
    raw = (address or "").strip()
    if not raw:
        return None, None, None
    flat = ", ".join(part.strip() for part in raw.splitlines() if part.strip())
    match = _PLZ_ORT.match(flat)
    if match:
        street = match["line"].strip().rstrip(",") or None
        postal_code = match["plz"].strip() or None
        city = match["ort"].strip() or None
        return street, postal_code, city
    return flat or None, None, None


def fasse_adresse_zusammen(
    street: str | None,
    postal_code: str | None,
    city: str | None,
) -> str | None:
    """Strukturierte Felder -> einzeilige Darstellung 'Strasse, PLZ Ort'."""
    s = (street or "").strip()
    p = (postal_code or "").strip()
    c = (city or "").strip()
    plz_ort = " ".join(part for part in (p, c) if part)
    if s and plz_ort:
        return f"{s}, {plz_ort}"
    return s or plz_ort or None
