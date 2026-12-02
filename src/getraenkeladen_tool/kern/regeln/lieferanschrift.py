"""Lieferanschrift: wohin geliefert wird, wenn es nicht die Rechnungsanschrift ist.

Kernregel ohne Abhaengigkeiten. Beispiel Acrelec: Rechnung an die Einsteinstr. 12,
geliefert wird in die Gutenbergstr. 5.

- Der Lieferschein geht mit der Ware: Er traegt die Lieferanschrift.
- Rechnung und Gutschrift gehen an die Kundenanschrift; eine abweichende
  Lieferanschrift steht dort oben rechts ("Lieferadresse: ...").
- Ohne Lieferanschrift bleibt alles wie bisher.
"""

RECHNUNGSARTIGE = {"Rechnung", "Gutschrift"}


def _bereinigt(text: str | None) -> str | None:
    wert = (text or "").strip()
    return wert or None


def abweichende_lieferanschrift(kundenadresse: str | None, lieferadresse: str | None) -> str | None:
    """Die Lieferanschrift, wenn sie gefuellt ist und sich von der Kundenanschrift unterscheidet."""
    liefer = _bereinigt(lieferadresse)
    if liefer is None or liefer == _bereinigt(kundenadresse):
        return None
    return liefer


def anschrift_auf_beleg(belegart: str, kundenadresse: str | None, lieferadresse: str | None) -> str | None:
    """Die Anschrift im Adressfeld des Belegs."""
    if belegart == "Lieferschein":
        return abweichende_lieferanschrift(kundenadresse, lieferadresse) or kundenadresse
    return kundenadresse


def kopfhinweis(
    belegart: str, kundenadresse: str | None, lieferadresse: str | None, hinweis: str | None
) -> str | None:
    """Der Text oben rechts im Belegkopf (mehrzeilig, Zeilen mit ``\\n`` getrennt)."""
    zeilen = []
    abweichend = abweichende_lieferanschrift(kundenadresse, lieferadresse)
    if belegart in RECHNUNGSARTIGE and abweichend:
        zeilen = ["Lieferadresse:", *_adresszeilen(abweichend)]
    if _bereinigt(hinweis):
        zeilen.append(_bereinigt(hinweis))
    return "\n".join(zeilen) or None


def _adresszeilen(anschrift: str) -> list[str]:
    """"Gutenbergstr. 5, 85716 Unterschleissheim" -> Strasse und PLZ/Ort in eigenen Zeilen."""
    zeilen: list[str] = []
    for zeile in anschrift.splitlines():
        strasse, trenner, rest = zeile.rpartition(", ")
        if trenner and rest[:5].isdigit():
            zeilen += [strasse.strip(), rest.strip()]
        elif zeile.strip():
            zeilen.append(zeile.strip())
    return zeilen


def hinweise_zusammenfuegen(*texte: str | None) -> str | None:
    """Mehrere Lieferhinweise zu einem Text, mit Komma getrennt, nichts doppelt.

    Seit 02.12.2026 gibt es nur noch ein Feld "Lieferhinweise", das auf den
    Lieferschein gedruckt wird. Hier laufen der alte "Hinweis auf Lieferschein"
    und die Bemerkungen aus Liste und Kunden-Excel zusammen. Ein Text, der schon
    enthalten ist (Gross-/Kleinschreibung egal), wird nicht noch einmal angehaengt.
    """
    teile: list[str] = []
    for text in texte:
        wert = _bereinigt(text)
        if wert is None:
            continue
        if any(wert.casefold() in teil.casefold() for teil in teile):
            continue
        teile.append(wert)
    return ", ".join(teile) or None
