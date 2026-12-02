"""Zeitfenster einer neuen Bestellung wird vorgeschlagen statt leer gelassen.

Pruefung 2026-11-14: Die Kundenliste kennt "vormittag", das Bestellformular
blieb trotzdem leer - bei jeder Bestellung ein Klick mehr.
"""

from getraenkeladen_tool.kern.regeln.zeitfenster import ZEITFENSTER, zeitfenster_vorschlag


def test_letzte_bestellung_gewinnt_vor_der_kundenangabe():
    assert zeitfenster_vorschlag("nachmittag", "vormittag") == "nachmittag"


def test_kundenangabe_wird_genommen_wenn_keine_bestellung_ein_zeitfenster_hat():
    assert zeitfenster_vorschlag(None, "vormittag") == "vormittag"
    assert zeitfenster_vorschlag("", "Nachmittag ab 14 Uhr") == "nachmittag"
    assert zeitfenster_vorschlag(None, "ganztags offen") == "ganztags"


def test_unklare_angaben_ergeben_keinen_vorschlag():
    assert zeitfenster_vorschlag(None, None) == ""
    assert zeitfenster_vorschlag(None, "Mo-Fr 8-12 Uhr") == ""
    assert zeitfenster_vorschlag(None, "vormittag oder nachmittag") == ""
    # Unbekannte Altwerte einer Bestellung werden nicht blind uebernommen.
    assert zeitfenster_vorschlag("abends", "vormittag") == "vormittag"


def test_schreibweise_wird_auf_die_auswahlwerte_gebracht():
    assert zeitfenster_vorschlag(" Vormittag ", None) == "vormittag"
    assert set(ZEITFENSTER) == {"vormittag", "nachmittag", "ganztags"}
