"""Rechnungsmail: Empfaenger, Betreff und Text fuer den Versand einer Rechnung.

Kernregel ohne Abhaengigkeiten (Christiane, 30.11.2026: "Re Versand per Mail").
Das Programm verschickt nichts selbst: Es legt einen Entwurf an, der im
Mailprogramm geoeffnet, geprueft und von Hand gesendet wird.
"""


def rechnungsmail_empfaenger(rechnungs_mail: str | None, kontakt_mail: str | None) -> str | None:
    """Die Rechnungs-Mail des Kunden, sonst die Kontakt-Mail; ohne @ keine Adresse."""
    for adresse in (rechnungs_mail, kontakt_mail):
        wert = (adresse or "").strip()
        if "@" in wert:
            return wert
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
