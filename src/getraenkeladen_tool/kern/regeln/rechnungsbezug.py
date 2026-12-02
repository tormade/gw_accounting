"""Rechnungsbezug: Angaben, mit denen der Kunde eine Rechnung bei sich zuordnet.

Groessere Kunden buchen E-Rechnungen automatisch und brauchen dafuer eigene
Referenzen auf der Rechnung, z. B. WISAG eine Kostenstelle oder Bestellnummer.
Die Felder sind EN-16931-Standard und gelten fuer jeden Kunden gleich:

- ``empfaenger``         BT-44  Firmierung laut Handelsregister (sonst Kundenname)
- ``empfaenger_zusatz``  BT-51  zweite Anschriftzeile (z. B. Rest der Firmierung)
- ``kaeuferreferenz``    BT-10  Referenz des Kaeufers (Buyer Reference)
- ``bestellnummer``      BT-13  Bestellnummer des Kunden (je Bestellung)
- ``kostenstelle``       BT-19  Kostenstelle / Buchungsreferenz des Kaeufers
- ``lieferantennummer``  BT-29  unsere Nummer im System des Kunden

Die Werte werden nur am Rand von Leerzeichen befreit, sonst unveraendert
uebernommen: Pruefsysteme vergleichen sie Zeichen fuer Zeichen.
"""

from dataclasses import dataclass, fields


def bereinigt(wert: str | None) -> str | None:
    text = (wert or "").strip()
    return text or None


@dataclass(frozen=True, slots=True)
class Rechnungsbezug:
    empfaenger: str | None = None
    empfaenger_zusatz: str | None = None
    kaeuferreferenz: str | None = None
    bestellnummer: str | None = None
    kostenstelle: str | None = None
    lieferantennummer: str | None = None

    @classmethod
    def aus(cls, **werte: str | None) -> "Rechnungsbezug":
        return cls(**{name: bereinigt(wert) for name, wert in werte.items()})

    @property
    def ist_leer(self) -> bool:
        return not any(getattr(self, feld.name) for feld in fields(self))

    def empfaenger_name(self, kundenname: str) -> str:
        return self.empfaenger or kundenname

    def kopfangaben(self) -> list[str]:
        """Die gefuellten Angaben fuer den Belegkopf, z. B. "Ihre Bestellnr.: 8123456"."""
        teile = [
            ("Ihre Bestellnr.", self.bestellnummer),
            ("Ihre Referenz", self.kaeuferreferenz),
            ("Kostenstelle", self.kostenstelle),
            ("Unsere Lieferantennr.", self.lieferantennummer),
        ]
        return [f"{label}: {wert}" for label, wert in teile if wert]

    def kopfzeile(self) -> str:
        """Alle Angaben in einer Zeile (Zusammenfassung vor dem Erstellen)."""
        return " · ".join(self.kopfangaben())


def fehlende_bestellnummer(pflicht: bool, bezug: Rechnungsbezug) -> bool:
    """Der Kunde verlangt eine Bestellnummer auf jeder Rechnung, sie fehlt aber."""
    return bool(pflicht) and not bezug.bestellnummer


def belegkopf_angaben(
    belegart: str, bezug: Rechnungsbezug, bestellnummer: str | None, kommissionsnummer: str | None
) -> tuple[str, ...]:
    """Die Nummern des Kunden im Belegkopf (Christiane, 30.11.2026: WISAG).

    Rechnung/Gutschrift: alle Angaben des Rechnungsbezugs. Lieferschein: nur
    Bestell- und Kommissionsnummer - Firmierung und Kostenstelle gehoeren auf die
    Rechnung. Die Kommissionsnummer steht direkt hinter der Bestellnummer.
    """
    if belegart in {"Rechnung", "Gutschrift"}:
        angaben = list(bezug.kopfangaben())
    else:
        nummer = bereinigt(bestellnummer)
        angaben = [f"Ihre Bestellnr.: {nummer}"] if nummer else []
    kommission = bereinigt(kommissionsnummer)
    if kommission:
        stelle = 1 if angaben and angaben[0].startswith("Ihre Bestellnr.") else 0
        angaben.insert(stelle, f"Komm.-Nr.: {kommission}")
    return tuple(angaben)
