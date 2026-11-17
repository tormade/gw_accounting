"""Wortliste und Fortschrittsanzeige (Bedienbarkeits-Pruefung 2026-11-15)."""

from getraenkeladen_tool.kern.regeln import begriffe, status
from getraenkeladen_tool.kern.regeln.fortschritt import (
    ERLEDIGT,
    NAECHSTER,
    SPAETER,
    naechster_schritt_text,
    vorgangs_fortschritt,
)


def _zustaende(**angaben) -> list[str]:
    return [schritt.zustand for schritt in vorgangs_fortschritt(**angaben)]


def test_progress_names_the_four_steps_in_order() -> None:
    schritte = vorgangs_fortschritt(lieferschein=False, rechnung=False, bezahlt=False)
    assert [schritt.name for schritt in schritte] == ["Bestellt", "Geliefert", "Berechnet", "Bezahlt"]


def test_new_order_waits_for_the_delivery_note() -> None:
    assert _zustaende(lieferschein=False, rechnung=False, bezahlt=False) == [ERLEDIGT, NAECHSTER, SPAETER, SPAETER]


def test_delivered_order_waits_for_the_invoice() -> None:
    schritte = vorgangs_fortschritt(lieferschein=True, rechnung=False, bezahlt=False)
    assert [schritt.zustand for schritt in schritte] == [ERLEDIGT, ERLEDIGT, NAECHSTER, SPAETER]
    assert "Rücklauf abrechnen" in naechster_schritt_text(schritte)


def test_invoice_without_delivery_note_counts_as_delivered() -> None:
    assert _zustaende(lieferschein=False, rechnung=True, bezahlt=False) == [ERLEDIGT, ERLEDIGT, ERLEDIGT, NAECHSTER]


def test_paid_invoice_closes_the_progress() -> None:
    schritte = vorgangs_fortschritt(lieferschein=True, rechnung=True, bezahlt=True)
    assert {schritt.zustand for schritt in schritte} == {ERLEDIGT}
    assert naechster_schritt_text(schritte) == "Abgeschlossen."


def test_payment_without_invoice_does_not_count() -> None:
    # Nach einem Storno ist die Zahlung der alten Rechnung kein Abschluss des Vorgangs.
    assert _zustaende(lieferschein=True, rechnung=False, bezahlt=True) == [ERLEDIGT, ERLEDIGT, NAECHSTER, SPAETER]


def test_part_payment_is_named_in_the_next_step() -> None:
    schritte = vorgangs_fortschritt(lieferschein=True, rechnung=True, bezahlt=False)
    assert "Zahlung erfassen" in naechster_schritt_text(schritte)
    assert naechster_schritt_text(schritte, teilbezahlt=True).startswith("Teilweise bezahlt")


def test_order_status_uses_the_step_names() -> None:
    assert status.anzeige("geplant") == begriffe.BESTELLT
    assert status.anzeige("lieferauftrag_erstellt") == begriffe.GELIEFERT
    assert status.anzeige("fakturiert") == begriffe.BERECHNET


def test_rhythm_reads_naturally() -> None:
    assert begriffe.rhythmus_text(1) == "jede Woche"
    assert begriffe.rhythmus_text(2) == "alle 2 Wochen"
    assert begriffe.rhythmus_text(None) == ""


def test_delivery_fee_hint_is_a_full_sentence() -> None:
    assert begriffe.lieferpauschale_hinweis(17, 6, berechnen=False) == "17 Träger – ab 6 entfällt die Lieferpauschale"
    assert begriffe.lieferpauschale_hinweis(4, 6, berechnen=True) == "4 Träger – unter 6 wird die Lieferpauschale berechnet"
