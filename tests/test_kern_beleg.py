from getraenkeladen_tool.kern.regeln.beleg import (
    BelegParameter,
    MwstZeile,
    PfandRueckgabe,
    Position,
    berechne_beleg,
    berechne_mwst_aufschluesselung,
    berechne_mwst_zeile,
)


def test_berechne_beleg_pinnt_metzgerei_karl_golden_values():
    result = berechne_beleg(
        positionen=[
            Position("Adelholzener Classic 12x0,7", 5, 1128, 330),
            Position("Frucade Colamix 20x0,5", 3, 1048, 310),
            Position("Labertaler Apfelschorle 20x0,5", 8, 1198, 310),
        ],
        ruecknahmen=[
            PfandRueckgabe("Leergut 3,10", 8, 310),
            PfandRueckgabe("Leergut 3,30", 7, 330),
        ],
        parameter=BelegParameter(lieferpauschale_aktiv=False),
    )

    assert result.mengen_summe == 16
    assert result.lieferwert_cents == 23428
    assert result.lieferpauschale_cents == 0
    assert result.pfand_rueckgabe_cents == -4790
    assert result.brutto_cents == 18638
    assert result.netto_cents == 15662
    assert result.mwst_cents == 2976
    assert result.positionssummen_cents == [7290, 4074, 12064]
    assert result.ruecknahme_summen_cents == [-2480, -2310]


def test_berechne_beleg_rechnet_lieferpauschale_und_pfandrueckgabe():
    result = berechne_beleg(
        positionen=[
            Position("Wasser", 1, 1030, 480),
            Position("Apfelschorle", 1, 1680, 480),
        ],
        ruecknahmen=[PfandRueckgabe("Leergut Kiste 4,80", 1, 480)],
        parameter=BelegParameter(lieferpauschale_aktiv=True),
    )

    assert result.mengen_summe == 2
    assert result.lieferwert_cents == 3670
    assert result.lieferpauschale_cents == 390
    assert result.pfand_rueckgabe_cents == -480
    assert result.brutto_cents == 3580
    assert result.netto_cents == 3008
    assert result.mwst_cents == 572


def test_mwst_zeile_stimmt_bei_genau_einer_position_mit_berechne_beleg_ueberein():
    # Bei nur einer Bruttoposition ist die Rundung PRO Position identisch mit der
    # (einmaligen) Rundung, die berechne_beleg fuer den ganzen Beleg macht.
    beleg = berechne_beleg(
        positionen=[Position("Wasser 0,7", 1, 1030, 0)],
        ruecknahmen=[],
        parameter=BelegParameter(),
    )

    zeile = berechne_mwst_zeile(beleg.brutto_cents, 0.19)

    assert zeile.netto_cents == beleg.netto_cents
    assert zeile.mwst_cents == beleg.mwst_cents


def test_mwst_aufschluesselung_summiert_je_satz_exakt_die_positionsbetraege():
    # Das ist die eigentliche EN16931-Anforderung (BR-CO-10/BR-S-08): Die Summe der
    # Steueraufschluesselung muss der Summe der (unabhaengig je Position gerundeten)
    # Positionsbetraege exakt entsprechen - nicht nur ungefaehr.
    zeile_a = berechne_mwst_zeile(1190, 0.19)
    zeile_b = berechne_mwst_zeile(1000, 0.19)
    zeile_c = berechne_mwst_zeile(107, 0.07)

    gruppen = berechne_mwst_aufschluesselung([zeile_a, zeile_b, zeile_c])

    assert len(gruppen) == 2
    satz_19 = next(g for g in gruppen if g.mwst_satz == 0.19)
    satz_7 = next(g for g in gruppen if g.mwst_satz == 0.07)
    assert satz_19.netto_cents == zeile_a.netto_cents + zeile_b.netto_cents
    assert satz_19.mwst_cents == zeile_a.mwst_cents + zeile_b.mwst_cents
    assert satz_19.brutto_cents == 2190
    assert satz_7.netto_cents == zeile_c.netto_cents
    assert satz_7.mwst_cents == zeile_c.mwst_cents
    assert satz_7.brutto_cents == 107


def test_mwst_aufschluesselung_kann_von_der_blendenden_beleg_rundung_um_wenige_cent_abweichen():
    # Dokumentiert bewusst den Unterschied zu berechne_beleg: Bei MEHREREN Positionen
    # rundet berechne_beleg einmal den gesamten Bruttobetrag, waehrend die
    # E-Rechnung jede Position einzeln rundet. Beide Wege sind fuer sich korrekt,
    # koennen aber um ein bis zwei Cent auseinanderlaufen - das ist kein Fehler,
    # sondern der Grund, warum die E-Rechnung eigene Positions-Rundung braucht.
    beleg = berechne_beleg(
        positionen=[
            Position("Adelholzener Classic 12x0,7", 5, 1128, 330),
            Position("Frucade Colamix 20x0,5", 3, 1048, 310),
            Position("Labertaler Apfelschorle 20x0,5", 8, 1198, 310),
        ],
        ruecknahmen=[
            PfandRueckgabe("Leergut 3,10", 8, 310),
            PfandRueckgabe("Leergut 3,30", 7, 330),
        ],
        parameter=BelegParameter(lieferpauschale_aktiv=False),
    )

    zeilen = [
        berechne_mwst_zeile(7290, 0.19),
        berechne_mwst_zeile(4074, 0.19),
        berechne_mwst_zeile(12064, 0.19),
        berechne_mwst_zeile(-2480, 0.19),
        berechne_mwst_zeile(-2310, 0.19),
    ]
    gruppen = berechne_mwst_aufschluesselung(zeilen)

    assert len(gruppen) == 1
    # Bruttosumme bleibt in jedem Fall exakt gleich (jede Position ist netto+mwst=brutto).
    assert gruppen[0].brutto_cents == beleg.brutto_cents == 18638
    # Netto/MwSt. weichen hier um 1 Cent von der blendenden Beleg-Rundung ab.
    assert gruppen[0].netto_cents == 15663
    assert gruppen[0].mwst_cents == 2975
    assert beleg.netto_cents == 15662
    assert beleg.mwst_cents == 2976
