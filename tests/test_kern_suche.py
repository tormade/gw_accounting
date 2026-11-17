"""Suchreihenfolge: Was mit dem Suchtext beginnt, steht oben.

Rueckmeldung Thomas 2026-11-08: Bei "Ver" sollen zuerst die Ergebnisse kommen,
die mit "Ver" beginnen - bisher kamen alle, die "ver" irgendwo enthalten, in
Listenreihenfolge.
"""

from getraenkeladen_tool.kern.regeln.suche import passt, sortiere_nach_treffer, trefferguete

NAMEN = [
    "Sportverein Eintracht",
    "Bäckerei Silver",
    "Verlag Huber",
    "Hotel Vergissmeinnicht",
    "Vereinsheim TSV",
    "Café am Markt",
    "Ver",
]


def test_ranking_prefix_before_word_prefix_before_contains():
    ordered = sortiere_nach_treffer("Ver", NAMEN, key=lambda name: (name,))

    assert ordered == [
        "Ver",  # genau der Suchtext
        "Vereinsheim TSV",  # beginnt mit "Ver" (alphabetisch)
        "Verlag Huber",
        "Hotel Vergissmeinnicht",  # ein spaeteres Wort beginnt mit "Ver"
        "Bäckerei Silver",  # "ver" mitten im Wort (alphabetisch)
        "Sportverein Eintracht",
    ]


def test_ranking_keeps_the_tolerant_matching():
    # Umlaute/Umschreibung und Wortreihenfolge wie bisher (Befund A4).
    assert trefferguete("mueller", "Müller Anita") is not None
    assert trefferguete("anita müller", "Müller Anita") is not None
    assert trefferguete("muller anita", "Müller Anita") < trefferguete("anita muller", "Müller Anita")
    assert trefferguete("xyz", "Müller Anita") is None
    assert passt("ver", "Sportverein") is True


def test_name_beats_address_and_number():
    # Treffer im Namen zaehlen mehr als in Adresse oder Artikelnummer.
    name_hit = trefferguete("haupt", "Hauptmann Getränke", "Lindenweg 4")
    address_hit = trefferguete("haupt", "Bäckerei Sonnenschein", "Hauptstraße 12")
    assert name_hit < address_hit
    assert trefferguete("1001", "Mineralwasser Classic", "1001") is not None


def test_empty_search_keeps_original_order():
    assert sortiere_nach_treffer("", ["b", "a"], key=lambda name: (name,)) == ["b", "a"]
    assert trefferguete("", "irgendwas") == 0
