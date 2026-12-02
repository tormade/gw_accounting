"""Festschreibung: Rechnungen und Gutschriften bis zu einem Datum sind unveraenderlich.

Odoo sperrt abgeschlossene Zeitraeume ueber ein Sperrdatum (fiscalyear_lock_date),
Dolibarr ueber den Abschluss eines Zeitraums. Danach wird nur noch storniert.
Lieferscheine sind keine Buchungsbelege und bleiben frei.
"""

FESTSCHREIBBARE_BELEGARTEN = ("Rechnung", "Gutschrift")


def ist_festgeschrieben(belegart: str, belegdatum: str | None, festgeschrieben_bis: str | None) -> bool:
    """ISO-Daten vergleichen sich als Text korrekt (JJJJ-MM-TT)."""
    if not festgeschrieben_bis or not belegdatum:
        return False
    return belegart in FESTSCHREIBBARE_BELEGARTEN and belegdatum[:10] <= festgeschrieben_bis
