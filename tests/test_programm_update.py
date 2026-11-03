import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
import pytest

from getraenkeladen_tool.adapter.github_release import (
    ReleaseFehler,
    darf_schreiben,
    hat_lesezugang,
    weitere_private_repos,
)
from getraenkeladen_tool.kern.regeln.programmversion import ist_neuer, signierter_text
from getraenkeladen_tool.vorgaenge import programm_update as update

SETUP = b"setup-inhalt" * 1000


@pytest.mark.parametrize(
    ("kandidat", "aktuell", "erwartet"),
    [
        ("v0.1.3", "0.1.2", True),
        ("0.2.0", "0.1.9", True),
        ("0.1.10", "0.1.9", True),
        ("0.1.2", "0.1.2", False),
        ("0.1.1", "0.1.2", False),
        ("setup-test", "0.1.2", False),
        ("v1.0", "0.1.2", False),
    ],
)
def test_nur_eine_wirklich_hoehere_version_gilt_als_neu(kandidat, aktuell, erwartet):
    assert ist_neuer(kandidat, aktuell) is erwartet


def _schluessel():
    privat = Ed25519PrivateKey.generate()
    roh = privat.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return privat, base64.b64encode(roh).decode()


def _signatur(privat, version, inhalt=SETUP):
    text = signierter_text(version, hashlib.sha256(inhalt).hexdigest())
    return base64.b64encode(privat.sign(text))


class _Server:
    """Spielt die GitHub-Schnittstelle: Release-Daten und umgeleitete Datei-Downloads."""

    def __init__(self):
        self.status = 200
        self.tag = "v0.1.3"
        self.setup = SETUP
        self.signatur = b""
        self.ohne_setup = False
        self.anfragen = []
        aussen = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def _antwort(self, status, inhalt=b"", kopf=None):
                self.send_response(status)
                for name, wert in (kopf or {}).items():
                    self.send_header(name, wert)
                self.send_header("Content-Length", str(len(inhalt)))
                self.end_headers()
                self.wfile.write(inhalt)

            def do_GET(self):  # noqa: N802 - http.server-API
                aussen.anfragen.append((self.path, self.headers.get("Authorization")))
                basis = f"http://127.0.0.1:{self.server.server_address[1]}"
                if self.path == "/repos/firma/updates/releases/latest":
                    if aussen.status != 200:
                        self._antwort(aussen.status)
                        return
                    version = aussen.tag.removeprefix("v")
                    name = f"Getraenke_Winklmeier_Setup_{version}.exe"
                    assets = [{"name": f"{name}.sig", "url": f"{basis}/assets/sig", "size": 88}]
                    if not aussen.ohne_setup:
                        assets.append({"name": name, "url": f"{basis}/assets/setup", "size": len(aussen.setup)})
                    daten = {"tag_name": aussen.tag, "body": "Neu: alles besser", "assets": assets}
                    self._antwort(200, json.dumps(daten).encode())
                elif self.path == "/repos/firma/updates":
                    # Wie GitHub: Ein privates Repo ohne passenden Zugang gibt es "nicht".
                    erlaubt = self.headers.get("Authorization") in ("Bearer lesen", "Bearer alles")
                    self._antwort(200 if erlaubt else 404, b"{}")
                elif self.path.startswith("/user/repos"):
                    repos = [{"full_name": "firma/updates", "private": True},
                             {"full_name": "firma/oeffentlich", "private": False}]  # fmt: skip
                    if self.headers.get("Authorization") == "Bearer alles":
                        repos.append({"full_name": "firma/geheim", "private": True})
                    self._antwort(200, json.dumps(repos).encode())
                elif self.path == "/assets/setup":
                    self._antwort(302, kopf={"Location": f"{basis}/speicher/setup"})
                elif self.path == "/speicher/setup":
                    self._antwort(200, aussen.setup)
                elif self.path == "/assets/sig":
                    self._antwort(200, aussen.signatur)
                else:
                    self._antwort(404)

            def do_PUT(self):  # noqa: N802 - http.server-API
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/repos/firma/updates/contents/schreibprobe.txt":
                    # GitHub prueft erst die Rechte, dann die Angaben.
                    self._antwort(422 if self.headers.get("Authorization") == "Bearer alles" else 403)
                else:
                    self._antwort(404)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.basis = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


@pytest.fixture
def server():
    laufend = _Server()
    yield laufend
    laufend.httpd.shutdown()
    laufend.httpd.server_close()


def _quelle(server, schluessel, token=None):
    return update.UpdateQuelle("firma/updates", schluessel, token=token, api_basis=server.basis)


def test_suche_findet_hoehere_version(server):
    angebot = update.suche_update("0.1.2", _quelle(server, "x"))

    assert angebot.version == "0.1.3"
    assert angebot.beschreibung == "Neu: alles besser"


def test_suche_meldet_nichts_bei_gleicher_version_ohne_release_oder_ohne_setup(server):
    assert update.suche_update("0.1.3", _quelle(server, "x")) is None
    server.ohne_setup = True
    assert update.suche_update("0.1.2", _quelle(server, "x")) is None
    server.status = 404
    assert update.suche_update("0.1.2", _quelle(server, "x")) is None


def test_suche_erklaert_abgelehnten_zugang_und_fehlende_verbindung(server):
    server.status = 401
    with pytest.raises(update.UpdateFehler, match="Zugang"):
        update.suche_update("0.1.2", _quelle(server, "x"))

    quelle = update.UpdateQuelle("firma/updates", "x", api_basis="http://127.0.0.1:9")
    with pytest.raises(update.UpdateFehler, match="Verbindung"):
        update.suche_update("0.1.2", quelle)


def test_download_mit_gueltiger_signatur_liefert_das_setup_und_meldet_fortschritt(server, tmp_path):
    privat, oeffentlich = _schluessel()
    server.signatur = _signatur(privat, "0.1.3")
    quelle = _quelle(server, oeffentlich)
    schritte = []

    setup = update.lade_update(update.suche_update("0.1.2", quelle), tmp_path, quelle, schritte.append)

    assert setup.read_bytes() == SETUP
    assert setup.name == "Getraenke_Winklmeier_Setup_0.1.3.exe"
    assert schritte[-1] == 100


@pytest.mark.parametrize(
    "angriff",
    ["veraendertes_setup", "anderer_schluessel", "alter_stand_unter_neuer_nummer", "kaputte_signatur"],
)
def test_download_ohne_gueltige_signatur_wird_verworfen(server, tmp_path, angriff):
    privat, oeffentlich = _schluessel()
    server.signatur = _signatur(privat, "0.1.3")
    if angriff == "veraendertes_setup":
        server.setup = SETUP + b"boese"
    elif angriff == "anderer_schluessel":
        server.signatur = _signatur(Ed25519PrivateKey.generate(), "0.1.3")
    elif angriff == "alter_stand_unter_neuer_nummer":
        server.signatur = _signatur(privat, "0.1.1")
    else:
        server.signatur = b"%%% keine signatur"
    quelle = _quelle(server, oeffentlich)

    with pytest.raises(update.UpdateFehler, match="Signatur"):
        update.lade_update(update.suche_update("0.1.2", quelle), tmp_path, quelle)

    assert list(tmp_path.iterdir()) == []


def test_zugang_geht_nur_an_die_schnittstelle_nie_an_den_datenspeicher(server, tmp_path):
    privat, oeffentlich = _schluessel()
    server.signatur = _signatur(privat, "0.1.3")
    quelle = _quelle(server, oeffentlich, token="geheim")

    update.lade_update(update.suche_update("0.1.2", quelle), tmp_path, quelle)

    zugang = dict(server.anfragen)
    assert zugang["/repos/firma/updates/releases/latest"] == "Bearer geheim"
    assert zugang["/assets/setup"] == "Bearer geheim"
    assert zugang["/speicher/setup"] is None


def test_lesezugang_wird_vor_dem_einbau_gegen_das_repo_geprueft(server):
    assert hat_lesezugang("firma/updates", "lesen", server.basis) is True
    assert hat_lesezugang("firma/updates", "falsch", server.basis) is False

    with pytest.raises(ReleaseFehler, match="Verbindung"):
        hat_lesezugang("firma/updates", "lesen", "http://127.0.0.1:9")


def test_ein_zu_weiter_zugang_kommt_nicht_ins_setup(server):
    assert weitere_private_repos("firma/updates", "lesen", server.basis) == []
    assert darf_schreiben("firma/updates", "lesen", server.basis) is False

    assert weitere_private_repos("firma/updates", "alles", server.basis) == ["firma/geheim"]
    assert darf_schreiben("firma/updates", "alles", server.basis) is True


def test_standard_quelle_liest_den_zugang_aus_dem_programmordner(tmp_path):
    assert update.standard_quelle(tmp_path).token is None
    (tmp_path / "update_zugang.txt").write_text(" abc123\n", encoding="utf-8")
    assert update.standard_quelle(tmp_path).token == "abc123"


def test_nur_eine_echte_windows_installation_kann_sich_aktualisieren(tmp_path, monkeypatch):
    programm = tmp_path / "app"
    programm.mkdir()
    monkeypatch.setattr(update.sys, "platform", "win32")
    assert update.ist_windows_installation(programm) is False

    (tmp_path / "Deinstallieren.exe").write_bytes(b"")
    assert update.ist_windows_installation(programm) is True

    monkeypatch.setattr(update.sys, "platform", "darwin")
    assert update.ist_windows_installation(programm) is False


def test_setup_startet_losgeloest_und_startet_das_programm_danach_neu(tmp_path, monkeypatch):
    aufrufe = []
    monkeypatch.setattr(update.subprocess, "Popen", lambda befehl, **optionen: aufrufe.append((befehl, optionen)))
    setup = tmp_path / "Setup.exe"

    update.starte_setup(setup)

    befehl, optionen = aufrufe[0]
    assert befehl == [str(setup), "/NEUSTART"]
    assert optionen["cwd"] == str(tmp_path)
    assert optionen["close_fds"] is True


def test_aufraeumen_entfernt_alte_setups_und_uebersteht_einen_fehlenden_ordner(tmp_path):
    (tmp_path / "alt.exe").write_bytes(b"x")
    (tmp_path / "halb.part").write_bytes(b"x")

    update.raeume_updates_auf(tmp_path)

    assert list(tmp_path.iterdir()) == []
    update.raeume_updates_auf(tmp_path / "gibt-es-nicht")
