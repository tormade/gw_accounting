from getraenkeladen_tool.kern.regeln import status as s


def test_open_order_allows_the_main_path():
    assert s.erlaubte_aktionen("geplant") == {
        s.BEARBEITEN,
        s.LIEFERSCHEIN_ERSTELLEN,
        s.RECHNUNG_ERSTELLEN,
        s.ARCHIVIEREN,
    }


def test_delivery_note_out_allows_return_and_corrections():
    allowed = s.erlaubte_aktionen("lieferauftrag_erstellt")
    assert s.RUECKLAUF_ABRECHNEN in allowed
    assert s.BEARBEITEN in allowed
    assert s.RECHNUNG_ERSTELLEN in allowed


def test_invoiced_order_is_locked():
    assert s.erlaubte_aktionen("fakturiert") == {s.ARCHIVIEREN}
    assert s.sperrgrund("fakturiert", s.BEARBEITEN) == "Bereits berechnet. Korrektur nur über Stornierung der Rechnung."
    assert s.sperrgrund("fakturiert", s.ARCHIVIEREN) is None


def test_archived_order_allows_nothing():
    assert s.erlaubte_aktionen("archiviert") == frozenset()


def test_unknown_or_missing_status_behaves_like_open():
    assert s.erlaubte_aktionen(None) == s.erlaubte_aktionen("geplant")
    assert s.erlaubte_aktionen("irgendwas") == s.erlaubte_aktionen("geplant")


def test_labels_for_display():
    assert s.anzeige("geplant") == "Offen"
    assert s.anzeige("lieferauftrag_erstellt") == "Lieferschein raus"
    assert s.anzeige("fakturiert") == "Berechnet"
    assert s.sperrgrund("geplant", s.RUECKLAUF_ABRECHNEN) == "Es gibt noch keinen Lieferschein."
