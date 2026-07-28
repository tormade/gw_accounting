"""Zahlungsregeln als Kernregel: ohne Datenbank, ohne Oberflaeche pruefbar."""

from getraenkeladen_tool.kern.regeln.zahlung import (
    SEPA_FUSSTEXT,
    faelligkeitsdatum,
    fusstext,
    ist_sepa,
    ist_ueberweisung,
)


def test_zahlart_wird_unabhaengig_von_schreibweise_erkannt():
    assert ist_ueberweisung("Überweisung") is True
    assert ist_ueberweisung("ueberweisung") is True
    assert ist_ueberweisung("SEPA") is False

    assert ist_sepa("SEPA Basis Lastschrift") is True
    assert ist_sepa("lastschrift") is True
    assert ist_sepa("Überweisung") is False


def test_faelligkeit_nur_bei_ueberweisung_und_datum_plus_sieben():
    assert faelligkeitsdatum("Rechnung", "Überweisung", "2026-07-01") == "2026-07-08"
    assert faelligkeitsdatum("Rechnung", "SEPA", "2026-07-01") is None
    assert faelligkeitsdatum("Lieferschein", "Überweisung", "2026-07-01") is None


def test_faelligkeit_bleibt_leer_bei_unbrauchbarem_datum():
    assert faelligkeitsdatum("Rechnung", "Überweisung", "ohne-datum") is None


def test_fusstext_folgt_der_zahlart():
    assert fusstext("Rechnung", "SEPA", "2026-07-01") == SEPA_FUSSTEXT
    assert fusstext("Rechnung", "Überweisung", "2026-07-01") == (
        "Bitte ueberweisen Sie den Rechnungsbetrag bis zum 2026-07-08."
    )
    assert fusstext("Rechnung", "Bar", "2026-07-01") is None


def test_lieferschein_bekommt_keinen_zahlungshinweis():
    assert fusstext("Lieferschein", "SEPA", "2026-07-01") is None


def test_ausdrueckliche_vorgabe_hat_vorrang():
    assert fusstext("Rechnung", "SEPA", "2026-07-01", vorgabe="Eigener Text") == "Eigener Text"


def test_ueberweisung_ohne_gueltiges_datum_nennt_keinen_termin():
    assert fusstext("Rechnung", "Überweisung", "ohne-datum") == "Bitte ueberweisen Sie den Rechnungsbetrag."
