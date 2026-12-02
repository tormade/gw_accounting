import os
import time
from pathlib import Path

from getraenkeladen_tool.vorgaenge import programm_update as update


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _warte(bereich, timeout=3.0):
    app = _app()
    ende = time.monotonic() + timeout
    while bereich.laeuft and time.monotonic() < ende:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert not bereich.laeuft


ANGEBOT = update.UpdateAngebot("0.1.3", "Neu: alles besser", "u", "Setup.exe", "s", 10)


def _bereich(monkeypatch, tmp_path, *, angebot=ANGEBOT, kann=True):
    import getraenkeladen_tool.ui.update_bereich as modul

    _app()
    monkeypatch.setattr(modul, "suche_update", lambda _aktuell, _quelle: angebot)
    monkeypatch.setattr(modul, "ist_windows_installation", lambda: kann)
    monkeypatch.setattr(modul, "raeume_updates_auf", lambda _ordner: None)
    return modul, modul.UpdateBereich(aktuell="0.1.2", update_ordner=tmp_path, quelle=object())


def test_zeigt_installierte_version_und_meldet_wenn_nichts_neu_ist(monkeypatch, tmp_path):
    _modul, bereich = _bereich(monkeypatch, tmp_path, angebot=None)
    assert "0.1.2" in bereich.version_label.text()
    assert bereich.installieren_button.isHidden()

    bereich.suche_von_hand()
    _warte(bereich)

    assert "aktuell" in bereich.status_label.text()
    assert bereich.installieren_button.isHidden()


def test_neue_version_wird_mit_beschreibung_angeboten_und_gemeldet(monkeypatch, tmp_path):
    _modul, bereich = _bereich(monkeypatch, tmp_path)
    gemeldet = []
    bereich.neue_version_gefunden.connect(gemeldet.append)

    bereich.suche_von_hand()
    _warte(bereich)

    assert "0.1.3" in bereich.status_label.text()
    assert "alles besser" in bereich.beschreibung_label.text()
    assert not bereich.installieren_button.isHidden()
    assert gemeldet == ["0.1.3"]


def test_suche_beim_start_bleibt_bei_fehlern_still(monkeypatch, tmp_path):
    modul, bereich = _bereich(monkeypatch, tmp_path)

    def kein_netz(_aktuell, _quelle):
        raise update.UpdateFehler("Keine Verbindung")

    monkeypatch.setattr(modul, "suche_update", kein_netz)
    text_vorher = bereich.status_label.text()

    bereich.suche_beim_start()
    _warte(bereich)

    assert bereich.status_label.text() == text_vorher


def test_suche_von_hand_zeigt_den_fehler(monkeypatch, tmp_path):
    modul, bereich = _bereich(monkeypatch, tmp_path)

    def kein_netz(_aktuell, _quelle):
        raise update.UpdateFehler("Keine Verbindung")

    monkeypatch.setattr(modul, "suche_update", kein_netz)

    bereich.suche_von_hand()
    _warte(bereich)

    assert "Keine Verbindung" in bereich.status_label.text()


def _lade_vorbereiten(monkeypatch, modul, tmp_path, antwort):
    from PySide6.QtWidgets import QMessageBox

    setup = tmp_path / "Setup.exe"
    aufrufe = []

    def laden(_angebot, _ordner, _quelle, fortschritt=None):
        aufrufe.append(True)
        fortschritt(100)
        setup.write_bytes(b"x")
        return setup

    monkeypatch.setattr(modul, "lade_update", laden)
    monkeypatch.setattr(QMessageBox, "question", lambda *_args, **_kwargs: antwort)
    return setup, aufrufe


def test_nach_download_und_zustimmung_wird_die_installation_angefordert(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    modul, bereich = _bereich(monkeypatch, tmp_path)
    setup, _aufrufe = _lade_vorbereiten(monkeypatch, modul, tmp_path, QMessageBox.StandardButton.Yes)
    angefordert = []
    bereich.installation_angefordert.connect(angefordert.append)
    bereich.suche_von_hand()
    _warte(bereich)

    bereich.installieren()
    _warte(bereich)

    assert angefordert == [setup]


def test_ablehnen_installiert_nicht_und_ein_zweiter_klick_laedt_nicht_nochmal(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    modul, bereich = _bereich(monkeypatch, tmp_path)
    setup, aufrufe = _lade_vorbereiten(monkeypatch, modul, tmp_path, QMessageBox.StandardButton.No)
    angefordert = []
    bereich.installation_angefordert.connect(angefordert.append)
    bereich.suche_von_hand()
    _warte(bereich)

    bereich.installieren()
    _warte(bereich)
    assert angefordert == []

    monkeypatch.setattr(QMessageBox, "question", lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes)
    bereich.installieren()
    _warte(bereich)

    assert angefordert == [setup]
    assert len(aufrufe) == 1


def test_abgelehnte_signatur_erscheint_als_meldung_und_installiert_nichts(monkeypatch, tmp_path):
    modul, bereich = _bereich(monkeypatch, tmp_path)

    def laden(*_args, **_kwargs):
        raise update.UpdateFehler("Die Signatur stimmt nicht.")

    monkeypatch.setattr(modul, "lade_update", laden)
    angefordert = []
    bereich.installation_angefordert.connect(angefordert.append)
    bereich.suche_von_hand()
    _warte(bereich)

    bereich.installieren()
    _warte(bereich)

    assert "Signatur" in bereich.status_label.text()
    assert angefordert == []


def test_ausserhalb_der_windows_installation_laesst_sich_nichts_installieren(monkeypatch, tmp_path):
    _modul, bereich = _bereich(monkeypatch, tmp_path, kann=False)

    assert bereich.suchen_button.isEnabled() is False
    assert "Windows" in bereich.status_label.text()

    bereich.suche_beim_start()
    assert not bereich.laeuft
