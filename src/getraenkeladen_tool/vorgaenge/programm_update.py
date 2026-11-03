"""Programm-Update: neue Version finden, laden, Signatur pruefen, Setup anstossen.

Ein Setup laeuft nur, wenn seine Signatur zum hier eingebauten Schluessel passt. So
kann auch jemand mit Zugriff auf den GitHub-Speicher dem Buero-PC nichts unterschieben.
"""

from collections.abc import Callable
import base64
from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys

from ..adapter.github_release import API_BASIS, ReleaseDatei, ReleaseFehler, lade_datei, letztes_release
from ..kern.regeln.programmversion import ist_neuer, signierter_text, versionsteile


UPDATE_REPOSITORY = "tormade/gw_accounting_updates"
OEFFENTLICHER_SCHLUESSEL = "/Fdlk2GhMXmY4cNBZbzvGiRabNNgZ+KlB/UHPm5SpEA="
# Wird beim Bau des Setups eingelegt, wenn der Speicher privat ist; liegt nie im Repository.
ZUGANG_DATEINAME = "update_zugang.txt"
PROGRAMM_ORDNER = Path(__file__).resolve().parents[3]


class UpdateFehler(Exception):
    """Die Meldung ist fuer den Anwender geschrieben."""


@dataclass(frozen=True, slots=True)
class UpdateQuelle:
    repository: str
    oeffentlicher_schluessel: str
    token: str | None = None
    api_basis: str = API_BASIS


@dataclass(frozen=True, slots=True)
class UpdateAngebot:
    version: str
    beschreibung: str
    setup_url: str
    setup_name: str
    signatur_url: str
    groesse: int


def setup_dateiname(version: str) -> str:
    return f"Getraenke_Winklmeier_Setup_{version}.exe"


def standard_quelle(programm_ordner: Path = PROGRAMM_ORDNER) -> UpdateQuelle:
    zugang = programm_ordner / ZUGANG_DATEINAME
    token = zugang.read_text(encoding="utf-8").strip() if zugang.is_file() else None
    return UpdateQuelle(UPDATE_REPOSITORY, OEFFENTLICHER_SCHLUESSEL, token=token or None)


def ist_windows_installation(programm_ordner: Path = PROGRAMM_ORDNER) -> bool:
    """Nur das vom Setup installierte Programm kann sich ersetzen, nicht die Entwicklungsfassung."""
    return sys.platform == "win32" and (programm_ordner.parent / "Deinstallieren.exe").is_file()


def suche_update(aktuell: str, quelle: UpdateQuelle) -> UpdateAngebot | None:
    try:
        release = letztes_release(quelle.repository, quelle.token, quelle.api_basis)
    except ReleaseFehler as fehler:
        raise UpdateFehler(str(fehler)) from fehler
    if release is None or not ist_neuer(release.tag, aktuell):
        return None
    version = ".".join(str(teil) for teil in versionsteile(release.tag))
    dateien = {datei.name: datei for datei in release.dateien}
    setup = dateien.get(setup_dateiname(version))
    signatur = dateien.get(f"{setup_dateiname(version)}.sig")
    if setup is None or signatur is None:
        return None
    return UpdateAngebot(version, release.beschreibung.strip(), setup.url, setup.name, signatur.url, setup.groesse)


def pruefe_signatur(datei: Path, version: str, signatur_base64: bytes, oeffentlicher_schluessel: str) -> None:
    # Erst hier laden: Die Bibliothek braucht beim Programmstart niemand.
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    pruefsumme = hashlib.sha256()
    with datei.open("rb") as eingabe:
        while block := eingabe.read(1024 * 1024):
            pruefsumme.update(block)
    try:
        schluessel = Ed25519PublicKey.from_public_bytes(base64.b64decode(oeffentlicher_schluessel, validate=True))
        schluessel.verify(base64.b64decode(signatur_base64, validate=True), signierter_text(version, pruefsumme.hexdigest()))
    except (InvalidSignature, ValueError) as fehler:
        raise UpdateFehler("Die Signatur des Updates stimmt nicht. Das Update wurde verworfen.") from fehler


def lade_update(
    angebot: UpdateAngebot,
    ordner: Path,
    quelle: UpdateQuelle,
    fortschritt: Callable[[int], None] | None = None,
) -> Path:
    ordner.mkdir(parents=True, exist_ok=True)
    teil = ordner / f"{angebot.setup_name}.part"
    signatur = ordner / f"{angebot.setup_name}.sig.part"
    try:
        lade_datei(ReleaseDatei(signatur.name, angebot.signatur_url, 0), signatur, quelle.token, quelle.api_basis)
        lade_datei(
            ReleaseDatei(teil.name, angebot.setup_url, angebot.groesse), teil, quelle.token, quelle.api_basis, fortschritt
        )
        pruefe_signatur(teil, angebot.version, signatur.read_bytes(), quelle.oeffentlicher_schluessel)
        return teil.replace(ordner / angebot.setup_name)
    except ReleaseFehler as fehler:
        raise UpdateFehler(str(fehler)) from fehler
    finally:
        teil.unlink(missing_ok=True)
        signatur.unlink(missing_ok=True)


def starte_setup(setup: Path) -> None:
    """Startet das Setup losgeloest; es wartet, bis das Programm beendet ist, und startet es neu."""
    optionen = {}
    if sys.platform == "win32":
        optionen["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(setup), "/NEUSTART"], cwd=str(setup.parent), close_fds=True, **optionen)


def raeume_updates_auf(ordner: Path) -> None:
    """Nach einem Update liegt das Setup noch im Ordner; es wird nicht mehr gebraucht."""
    if not ordner.is_dir():
        return
    for datei in ordner.iterdir():
        if datei.is_file():
            datei.unlink(missing_ok=True)
