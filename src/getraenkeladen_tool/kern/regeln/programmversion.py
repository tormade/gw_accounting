"""Programmversionen vergleichen und den signierten Update-Text bilden (reine Regeln)."""

import re


_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")


def versionsteile(text: str) -> tuple[int, int, int] | None:
    treffer = _VERSION.fullmatch(text.strip())
    if treffer is None:
        return None
    return int(treffer[1]), int(treffer[2]), int(treffer[3])


def ist_neuer(kandidat: str, aktuell: str) -> bool:
    neu, alt = versionsteile(kandidat), versionsteile(aktuell)
    return neu is not None and alt is not None and neu > alt


def signierter_text(version: str, sha256_hex: str) -> bytes:
    """Was signiert wird: Version und Datei zusammen, damit ein altes Setup nicht als neues durchgeht."""
    return f"Getraenke Winklmeier Setup {version} {sha256_hex}".encode("ascii")
