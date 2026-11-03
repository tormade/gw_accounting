"""Liest Releases von GitHub. Nur Standardbibliothek; alles Netz bleibt in diesem Modul."""

from collections.abc import Callable
from dataclasses import dataclass
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


API_BASIS = "https://api.github.com"
TIMEOUT_SEKUNDEN = 15
BLOCK_BYTES = 256 * 1024


class ReleaseFehler(Exception):
    """Die Meldung ist fuer den Anwender geschrieben."""


@dataclass(frozen=True, slots=True)
class ReleaseDatei:
    name: str
    url: str
    groesse: int


@dataclass(frozen=True, slots=True)
class Release:
    tag: str
    beschreibung: str
    dateien: tuple[ReleaseDatei, ...]


def _anfrage(
    url: str, accept: str, token: str | None, api_basis: str, daten: bytes | None = None, methode: str | None = None
) -> Request:
    kopf = {"Accept": accept, "User-Agent": "Getraenke-Winklmeier-Update"}
    anfrage = Request(url, data=daten, headers=kopf, method=methode)
    if token and url.startswith(f"{api_basis}/"):
        # "unredirected": GitHub leitet Downloads zum Datenspeicher um, der Zugang bleibt hier.
        anfrage.add_unredirected_header("Authorization", f"Bearer {token}")
    return anfrage


def _fehlertext(fehler: Exception) -> str:
    if isinstance(fehler, HTTPError) and fehler.code in (401, 403):
        return "Der Zugang zum Update-Speicher wurde abgelehnt. Bitte ein neues Setup von Hand installieren."
    if isinstance(fehler, HTTPError):
        return f"Der Update-Speicher meldet einen Fehler ({fehler.code}). Bitte später erneut versuchen."
    return "Keine Verbindung zum Update-Speicher. Bitte die Internetverbindung prüfen."


def hat_lesezugang(repository: str, token: str, api_basis: str = API_BASIS) -> bool:
    """Ob der Zugang das Repo sieht; GitHub meldet ein fremdes privates Repo als 404."""
    url = f"{api_basis}/repos/{repository}"
    try:
        with urlopen(_anfrage(url, "application/vnd.github+json", token, api_basis), timeout=TIMEOUT_SEKUNDEN):
            return True
    except HTTPError as fehler:
        if fehler.code in (401, 403, 404):
            return False
        raise ReleaseFehler(_fehlertext(fehler)) from fehler
    except OSError as fehler:
        raise ReleaseFehler(_fehlertext(fehler)) from fehler


def weitere_private_repos(repository: str, token: str, api_basis: str = API_BASIS) -> list[str]:
    """Private Repos, die der Zugang ausser ``repository`` noch lesen kann."""
    url = f"{api_basis}/user/repos?per_page=100"
    try:
        with urlopen(_anfrage(url, "application/vnd.github+json", token, api_basis), timeout=TIMEOUT_SEKUNDEN) as antwort:
            repos = json.load(antwort)
    except (OSError, ValueError) as fehler:
        raise ReleaseFehler(_fehlertext(fehler)) from fehler
    return [str(repo["full_name"]) for repo in repos if repo.get("private") and repo["full_name"] != repository]


def darf_schreiben(repository: str, token: str, api_basis: str = API_BASIS) -> bool:
    """Schreibprobe ohne Wirkung: Eine Datei ohne Inhalt und Commit-Text legt GitHub nie an.
    Hier prueft GitHub erst die Rechte: 403 heisst nur lesen, 422 (Angaben fehlen) heisst,
    er duerfte schreiben. (Beim Anlegen eines Refs kommt dagegen immer 422, gegen GitHub geprueft.)"""
    url = f"{api_basis}/repos/{repository}/contents/schreibprobe.txt"
    try:
        anfrage = _anfrage(url, "application/vnd.github+json", token, api_basis, b"{}", "PUT")
        with urlopen(anfrage, timeout=TIMEOUT_SEKUNDEN):
            return True
    except HTTPError as fehler:
        if fehler.code in (401, 403, 404):
            return False
        if fehler.code == 422:
            return True
        raise ReleaseFehler(_fehlertext(fehler)) from fehler
    except OSError as fehler:
        raise ReleaseFehler(_fehlertext(fehler)) from fehler


def letztes_release(repository: str, token: str | None = None, api_basis: str = API_BASIS) -> Release | None:
    """Das neueste Release; ``None``, wenn es noch keines gibt."""
    url = f"{api_basis}/repos/{repository}/releases/latest"
    try:
        with urlopen(_anfrage(url, "application/vnd.github+json", token, api_basis), timeout=TIMEOUT_SEKUNDEN) as antwort:
            daten = json.load(antwort)
    except HTTPError as fehler:
        if fehler.code == 404:
            return None
        raise ReleaseFehler(_fehlertext(fehler)) from fehler
    except (OSError, ValueError) as fehler:
        raise ReleaseFehler(_fehlertext(fehler)) from fehler
    return Release(
        tag=str(daten.get("tag_name") or ""),
        beschreibung=str(daten.get("body") or ""),
        dateien=tuple(
            ReleaseDatei(str(datei["name"]), str(datei["url"]), int(datei.get("size") or 0))
            for datei in daten.get("assets") or ()
        ),
    )


def lade_datei(
    datei: ReleaseDatei,
    ziel: Path,
    token: str | None = None,
    api_basis: str = API_BASIS,
    fortschritt: Callable[[int], None] | None = None,
) -> None:
    anfrage = _anfrage(datei.url, "application/octet-stream", token, api_basis)
    geladen = 0
    try:
        with urlopen(anfrage, timeout=TIMEOUT_SEKUNDEN) as antwort, ziel.open("wb") as ausgabe:
            while block := antwort.read(BLOCK_BYTES):
                ausgabe.write(block)
                geladen += len(block)
                if fortschritt is not None and datei.groesse:
                    fortschritt(min(100, geladen * 100 // datei.groesse))
    except OSError as fehler:
        raise ReleaseFehler(_fehlertext(fehler)) from fehler
