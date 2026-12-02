"""Wortliste: ein Begriff je Sache, an einer Stelle.

Die Oberflaeche nannte dieselbe Sache frueher unterschiedlich ("Lieferschein raus",
"offen", "Ruecklauf offen" fuer denselben Zustand; fuenf Namen fuer das Abrechnen
des Ruecklaufs). Wer einen Begriff aendern will, aendert ihn hier - Listen, Karten,
Knoepfe und Hilfetexte ziehen ihn von hier.

Regel fuer "offen": Das Wort steht nur noch fuer Geld, also fuer eine Rechnung,
die noch nicht bezahlt ist. Bestellungen und Lieferscheine heissen nach ihrem
Schritt im Ablauf.
"""

# Die vier Schritte eines Vorgangs, in dieser Reihenfolge.
BESTELLT = "Bestellt"
GELIEFERT = "Geliefert"
BERECHNET = "Berechnet"
BEZAHLT = "Bezahlt"
SCHRITTE = (BESTELLT, GELIEFERT, BERECHNET, BEZAHLT)

# Was hinter dem Schritt steht (Tooltip der Fortschrittsanzeige).
SCHRITT_ERKLAERUNG = {
    BESTELLT: "Die Bestellung ist gespeichert.",
    GELIEFERT: "Der Lieferschein ist erstellt.",
    BERECHNET: "Die Rechnung ist erstellt.",
    BEZAHLT: "Die Rechnung ist bezahlt.",
}

# Arbeitsstapel: was noch zu tun ist. Bewusst ohne das Wort "offen".
BESTELLUNGEN_OHNE_LIEFERSCHEIN = "Bestellungen ohne Lieferschein"
LIEFERSCHEINE_OHNE_RECHNUNG = "Lieferscheine ohne Rechnung"
OFFENE_RECHNUNGEN = "Offene Rechnungen"

# Ein Name je Arbeitsschritt.
LIEFERSCHEIN_ERSTELLEN = "Lieferschein erstellen"
SPEICHERN_UND_LIEFERSCHEIN = "Speichern und Lieferschein erstellen"
RUECKLAUF_ABRECHNEN = "Rücklauf abrechnen"
# Mehrere Lieferscheine auf einmal, ohne Aenderung der Mengen.
WIE_GELIEFERT_ABRECHNEN = "Mehrere wie geliefert abrechnen"
RECHNUNG_ERSTELLEN = "Rechnung erstellen"
ZAHLUNG_ERFASSEN = "Zahlung erfassen"
TAGESDRUCK = "Tagesdruck"

# Leere Kisten, die der Kunde zurueckgibt - auf dem Bildschirm immer dieser Name.
# (Auf der gedruckten Rechnung bleibt "Pfandrueckgabe", wie die Kunden es kennen.)
LEERGUT_ZURUECK = "Leergut zurück"

# Gebinde mit Pfand (Kisten, Faesser). Das Wort steht so auch auf den Belegen der
# Firma ("Lieferpauschale entf. ab 6 Traeger") und bleibt deshalb.
TRAEGER = "Träger"


def lieferpauschale_hinweis(anzahl: int, schwelle: int, berechnen: bool) -> str:
    """Ein ganzer Satz statt "automatisch: 17 Traeger - ab 6"."""
    if berechnen:
        return f"{anzahl} {TRAEGER} – unter {schwelle} wird die Lieferpauschale berechnet"
    return f"{anzahl} {TRAEGER} – ab {schwelle} entfällt die Lieferpauschale"


def rhythmus_text(wochen: int | None) -> str:
    """Bestellrhythmus in Worten: "jede Woche", "alle 2 Wochen"."""
    if not wochen or wochen < 1:
        return ""
    return "jede Woche" if wochen == 1 else f"alle {wochen} Wochen"
