"""Rechnungsmail: Empfaenger, Betreff und Text fuer den Versand einer Rechnung.

Kernregel ohne Abhaengigkeiten (Christiane, 30.11.2026: "Re Versand per Mail").
Unterstuetzt auch mehrere durch Komma oder Semikolon getrennte Adressen
(z. B. Acrelec: "verwaltung@acrelec.de, patrick.garner@acrelec.com").
Das Programm verschickt nichts selbst: Es legt einen Entwurf an, der im
Mailprogramm geoeffnet, geprueft und von Hand gesendet wird.
"""

import re

_TRENNER = re.compile(r"[,;\n]+")


def rechnungsmail_empfaenger(rechnungs_mail: str | None, kontakt_mail: str | None) -> str | None:
    """Die Rechnungs-Mail(s) des Kunden, sonst die Kontakt-Mail(s); ohne @ keine Adresse."""
    for feld in (rechnungs_mail, kontakt_mail):
        if not feld:
            continue
        gesehen: set[str] = set()
        adressen: list[str] = []
        for teil in _TRENNER.split(feld):
            wert = teil.strip()
            if "@" not in wert:
                continue
            key = wert.casefold()
            if key not in gesehen:
                gesehen.add(key)
                adressen.append(wert)
        if adressen:
            return ", ".join(adressen)
    return None


def rechnungsmail_betreff(belegart: str, belegnummer: str, absender: str) -> str:
    return f"{belegart} {belegnummer} – {absender}".strip(" –")


def rechnungsmail_text(
    belegart: str,
    belegnummer: str,
    belegdatum_anzeige: str,
    betrag_anzeige: str,
    zahlungshinweis: str | None,
    absender: str,
) -> str:
    zeilen = [
        "Guten Tag,",
        "",
        f"anbei erhalten Sie unsere {belegart} Nr. {belegnummer} vom {belegdatum_anzeige} "
        f"über {betrag_anzeige}.",
    ]
    if (zahlungshinweis or "").strip():
        zeilen.append(zahlungshinweis.strip())
    zeilen += ["", "Vielen Dank für Ihren Auftrag.", "", "Mit freundlichen Grüßen", absender]
    return "\n".join(zeilen)
