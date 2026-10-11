"""Automatische Sicherung der SQLite-Datenbank beim Programmstart.

Vor jedem Start (und damit vor jeder Schema-Anpassung) entsteht eine Kopie im
Unterordner ``backups`` neben der Datenbank. Kopiert wird ueber die
SQLite-Backup-API statt per Dateikopie, damit auch eine gerade geoeffnete
Datenbank konsistent gesichert wird.
"""

from datetime import datetime
from pathlib import Path
import sqlite3

BACKUP_KEEP_COUNT = 30
BACKUP_PREFIX = "getraenkeladen-"


def create_startup_backup(db_path: Path) -> Path | None:
    if not db_path.exists():
        return None
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
    target = backup_dir / f"{BACKUP_PREFIX}{stamp}.db"

    source = sqlite3.connect(db_path)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    _prune_old_backups(backup_dir)
    return target


def _prune_old_backups(backup_dir: Path) -> None:
    # Der Zeitstempel im Namen sortiert lexikographisch chronologisch.
    backups = sorted(backup_dir.glob(f"{BACKUP_PREFIX}*.db"))
    for old_backup in backups[:-BACKUP_KEEP_COUNT]:
        old_backup.unlink(missing_ok=True)
