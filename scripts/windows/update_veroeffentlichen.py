"""Signiert das gebaute Setup und stellt es als Update bereit.

    .venv/bin/python scripts/windows/update_veroeffentlichen.py schluessel
    .venv/bin/python scripts/windows/update_veroeffentlichen.py zugang
    .venv/bin/python scripts/windows/update_veroeffentlichen.py senden --notizen "Was neu ist"

Der geheime Schluessel liegt nur auf diesem Rechner, nie im Repository. "zugang" nimmt den
GitHub-Lesezugang fuer das private Update-Repo aus der Zwischenablage; build_setup.py baut ihn ein.
"""

import argparse
import base64
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tomllib

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

from getraenkeladen_tool.adapter.github_release import (
    ReleaseFehler,
    darf_schreiben,
    hat_lesezugang,
    weitere_private_repos,
)
from getraenkeladen_tool.kern.regeln.programmversion import signierter_text
from getraenkeladen_tool.vorgaenge.programm_update import UPDATE_REPOSITORY, ZUGANG_DATEINAME, setup_dateiname


ROOT = Path(__file__).resolve().parents[2]
SCHLUESSEL_DATEI = Path.home() / ".getraenkeladen_release" / "update_signatur.key"
ZUGANG_DATEI = SCHLUESSEL_DATEI.with_name(ZUGANG_DATEINAME)


def oeffentlich_base64(privat: Ed25519PrivateKey) -> str:
    return base64.b64encode(privat.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()


def lade_schluessel() -> Ed25519PrivateKey:
    if not SCHLUESSEL_DATEI.is_file():
        raise SystemExit(f"Kein Schluessel unter {SCHLUESSEL_DATEI}. Erst den Befehl 'schluessel' ausfuehren.")
    return Ed25519PrivateKey.from_private_bytes(SCHLUESSEL_DATEI.read_bytes())


def schluessel() -> int:
    if SCHLUESSEL_DATEI.exists():
        print(oeffentlich_base64(lade_schluessel()))
        return 0
    SCHLUESSEL_DATEI.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    privat = Ed25519PrivateKey.generate()
    roh = privat.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    deskriptor = os.open(SCHLUESSEL_DATEI, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(deskriptor, "wb") as datei:
        datei.write(roh)
    print(oeffentlich_base64(privat))
    return 0


def zugang(repository: str) -> int:
    token = subprocess.run(["pbpaste"], capture_output=True, text=True, check=True).stdout.strip()
    if not token.startswith("github_pat_"):
        raise SystemExit("In der Zwischenablage steht kein feingranularer GitHub-Zugang (beginnt mit github_pat_).")
    # Der Zugang steckt spaeter in jedem Setup; er darf darum nur dieses eine Repo lesen.
    try:
        if not hat_lesezugang(repository, token):
            raise SystemExit(f"Der Zugang kann {repository} nicht lesen. Repo-Auswahl und 'Contents: Read' pruefen.")
        if weitere := weitere_private_repos(repository, token):
            raise SystemExit(f"Der Zugang sieht auch {', '.join(weitere)}. Unter 'Repository access' nur {repository} waehlen.")
        if darf_schreiben(repository, token):
            raise SystemExit("Der Zugang darf schreiben. Unter 'Permissions' nur 'Contents: Read-only' waehlen.")
    except ReleaseFehler as fehler:
        raise SystemExit(str(fehler)) from fehler
    ZUGANG_DATEI.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    deskriptor = os.open(ZUGANG_DATEI, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(deskriptor, "w", encoding="utf-8") as datei:
        datei.write(token)
    subprocess.run(["pbcopy"], input="", text=True, check=True)
    print(f"Zugang fuer {repository} gespeichert und Zwischenablage geleert. Das naechste Setup enthaelt ihn.")
    return 0


def signiere(setup: Path, version: str, privat: Ed25519PrivateKey) -> Path:
    pruefsumme = hashlib.sha256(setup.read_bytes()).hexdigest()
    signatur = setup.with_name(f"{setup.name}.sig")
    signatur.write_bytes(base64.b64encode(privat.sign(signierter_text(version, pruefsumme))))
    return signatur


def senden(notizen: str, repository: str) -> int:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    setup = ROOT / "dist" / setup_dateiname(version)
    if not setup.is_file():
        raise SystemExit(f"{setup.name} fehlt. Erst scripts/windows/build_setup.py ausfuehren.")
    signatur = signiere(setup, version, lade_schluessel())
    subprocess.run(
        ["gh", "release", "create", f"v{version}", str(setup), str(signatur),
         "--repo", repository, "--title", f"Version {version}", "--notes", notizen],
        check=True,
    )  # fmt: skip
    print(f"Version {version} bereitgestellt in {repository}.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    befehle = parser.add_subparsers(dest="befehl", required=True)
    befehle.add_parser("schluessel", help="Schluessel anlegen (falls noetig) und den oeffentlichen Teil zeigen")
    zugang_parser = befehle.add_parser("zugang", help="Lesezugang aus der Zwischenablage pruefen und speichern")
    zugang_parser.add_argument("--repository", default=UPDATE_REPOSITORY)
    senden_parser = befehle.add_parser("senden", help="Setup signieren und als Release hochladen")
    senden_parser.add_argument("--notizen", required=True, help="Was neu ist; erscheint im Programm")
    senden_parser.add_argument("--repository", default=UPDATE_REPOSITORY)
    argumente = parser.parse_args()
    if argumente.befehl == "schluessel":
        return schluessel()
    if argumente.befehl == "zugang":
        return zugang(argumente.repository)
    return senden(argumente.notizen, argumente.repository)


if __name__ == "__main__":
    sys.exit(main())
