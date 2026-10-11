from pathlib import Path


def ensure_parent_folder(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def locked_file_message(path: str | Path | None) -> str:
    """Verstaendlicher Satz fuer eine gesperrte Datei (unter Windows z. B. in Excel geoeffnet)."""
    name = Path(path).name if path else "Die Datei"
    return (
        f"Die Datei „{name}“ ist gerade geöffnet (z. B. in Excel oder im PDF-Programm). "
        "Bitte dort schließen und erneut versuchen. Es wurde nichts gespeichert."
    )
