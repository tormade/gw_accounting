"""Sicherung der SQLite-Datenbank: automatisch beim Start, von Hand als ZIP.

Vor jedem Start (und damit vor jeder Schema-Anpassung) entsteht eine Kopie im
Unterordner ``backups`` neben der Datenbank. Kopiert wird ueber die
SQLite-Backup-API statt per Dateikopie, damit auch eine gerade geoeffnete
Datenbank konsistent gesichert wird.

Aufbewahrung (Plan R5, Dolibarr/Odoo sichern ebenfalls nach Alter statt nach
Anzahl): alle Kopien von heute (hoechstens ``TODAY_KEEP_COUNT``), die neueste
je Tag fuer 30 Tage und die neueste je Monat fuer 12 Monate.

"Jetzt sichern" schreibt eine ZIP-Datei mit geprüfter Datenbank und auf Wunsch
den Kundenordnern, z. B. auf einen USB-Stick. "Zurueckholen" legt vorher eine
Kopie des aktuellen Stands an.
"""

from datetime import date, datetime, timedelta
from pathlib import Path
import shutil
import sqlite3
import tempfile
import uuid
import zipfile

BACKUP_PREFIX = "getraenkeladen-"
TODAY_KEEP_COUNT = 10
DAILY_KEEP_DAYS = 30
MONTHLY_KEEP_MONTHS = 12
DATABASE_NAME_IN_ARCHIVE = "getraenkeladen.db"
CUSTOMER_FOLDER_IN_ARCHIVE = "Kunden"
# Ohne diese Tabellen ist es keine Datenbank dieses Programms.
REQUIRED_TABLES = {"customers", "documents", "app_settings"}


class BackupError(ValueError):
    """Sicherung oder Wiederherstellung nicht moeglich; Text ist fuer den Anwender."""


# Wartezeit, wenn ein anderer Arbeitsplatz gerade schreibt (Mehrplatzbetrieb auf der NAS).
SQLITE_TIMEOUT_SECONDS = 30


def create_startup_backup(db_path: Path, local_copy_dir: Path | None = None) -> Path | None:
    """Kopie vor jedem Start; im Mehrplatzbetrieb zusaetzlich eine Tageskopie auf diesem PC.

    Die Tageskopie schuetzt vor dem Ausfall der NAS: Jeder PC hat dann mindestens
    den Stand seines letzten Programmstarts.
    """
    if not db_path.exists():
        return None
    backup_dir = db_path.parent / "backups"
    target = _copy_database(db_path, backup_dir)
    prune_backups(backup_dir)
    if local_copy_dir is not None:
        today = datetime.now().strftime("%Y-%m-%d")
        local_copy_dir.mkdir(parents=True, exist_ok=True)
        if not any(local_copy_dir.glob(f"{BACKUP_PREFIX}{today}*.db")):
            shutil.copyfile(target, local_copy_dir / target.name)
        prune_backups(local_copy_dir)
    return target


def copy_database(db_path: Path, target: Path) -> Path:
    """Konsistente Kopie (SQLite-Backup-API) an genau diesen Ort, danach geprueft."""
    _copy_database(db_path, target.parent, name=target.name)
    _check_database(target)
    return target


def check_database(path: Path) -> None:
    """Wirft ``BackupError``, wenn ``path`` keine intakte Datenbank dieses Programms ist."""
    _check_database(path)


def prune_backups(backup_dir: Path, today: datetime | None = None) -> None:
    today_date = (today or datetime.now()).date()
    keep: set[Path] = set()
    newest_per_day: dict[date, Path] = {}
    newest_per_month: dict[tuple[int, int], Path] = {}
    todays: list[Path] = []
    # Der Zeitstempel im Namen sortiert lexikographisch chronologisch.
    for path in sorted(backup_dir.glob(f"{BACKUP_PREFIX}*.db")):
        backup_date = _backup_date(path)
        if backup_date is None:
            keep.add(path)  # fremd benannte Datei: nicht anfassen
            continue
        if backup_date >= today_date:
            todays.append(path)
            continue
        newest_per_day[backup_date] = path
        newest_per_month[(backup_date.year, backup_date.month)] = path

    keep.update(todays[-TODAY_KEEP_COUNT:])
    daily_limit = today_date - timedelta(days=DAILY_KEEP_DAYS)
    keep.update(path for day, path in newest_per_day.items() if day >= daily_limit)
    month_limit = _months_back(today_date, MONTHLY_KEEP_MONTHS)
    keep.update(path for month, path in newest_per_month.items() if month >= month_limit)

    for path in backup_dir.glob(f"{BACKUP_PREFIX}*.db"):
        if path not in keep:
            path.unlink(missing_ok=True)


def create_manual_backup(
    db_path: Path,
    target_dir: Path,
    customer_root: Path | None = None,
    now: datetime | None = None,
) -> Path:
    """ZIP mit geprüfter Datenbank-Kopie und optional dem Ordner "Kunden"."""
    if not db_path.exists():
        raise BackupError(f"Die Datenbank wurde nicht gefunden: {db_path}")
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H%M")
    target_dir.mkdir(parents=True, exist_ok=True)
    archive_path = _free_path(target_dir / f"Sicherung_Getraenke_{stamp}.zip")
    with tempfile.TemporaryDirectory() as temp_dir:
        copy = _copy_database(db_path, Path(temp_dir), name=DATABASE_NAME_IN_ARCHIVE)
        _check_database(copy)
        partial = archive_path.with_suffix(".zip.teil")
        try:
            with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
                bundle.write(copy, DATABASE_NAME_IN_ARCHIVE)
                if customer_root is not None and customer_root.is_dir():
                    for path in sorted(customer_root.rglob("*")):
                        if path.is_file():
                            relative = path.relative_to(customer_root).as_posix()
                            bundle.write(path, f"{CUSTOMER_FOLDER_IN_ARCHIVE}/{relative}")
            partial.replace(archive_path)
        finally:
            partial.unlink(missing_ok=True)
    return archive_path


AUTO_BACKUP_KEEP = 10


def create_exit_backup(db_path: Path, target_dir: Path) -> Path | None:
    """Zweitkopie beim Beenden (Einstellung "automatisch sichern nach"), nur die Datenbank.

    Haelt die neuesten ``AUTO_BACKUP_KEEP`` Sicherungen im Zielordner. Ist das
    Laufwerk nicht da (USB-Stick abgezogen, NAS aus), passiert nichts.
    """
    if not target_dir.is_dir() or not db_path.exists():
        return None
    archive = create_manual_backup(db_path, target_dir, now=datetime.now())
    for old in sorted(target_dir.glob("Sicherung_Getraenke_*.zip"))[:-AUTO_BACKUP_KEEP]:
        old.unlink(missing_ok=True)
    return archive


def restore_backup(db_path: Path, source: Path) -> Path:
    """Spielt eine Sicherung (.zip oder .db) zurueck; liefert die Kopie des alten Stands.

    Die Kundenordner in einer ZIP-Sicherung werden bewusst nicht zurueckkopiert,
    damit keine neueren Dateien ueberschrieben werden.
    """
    if not source.exists():
        raise BackupError(f"Die Sicherung wurde nicht gefunden: {source}")
    with tempfile.TemporaryDirectory() as temp_dir:
        candidate = _database_from_source(source, Path(temp_dir))
        _check_database(candidate)
        safety_copy = _copy_database(db_path, db_path.parent / "backups", suffix="vor-wiederherstellung")
        source_connection = sqlite3.connect(candidate)
        destination = sqlite3.connect(db_path, timeout=SQLITE_TIMEOUT_SECONDS)
        try:
            source_connection.backup(destination)
        finally:
            destination.close()
            source_connection.close()
    return safety_copy


def _database_from_source(source: Path, temp_dir: Path) -> Path:
    if zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as bundle:
            if DATABASE_NAME_IN_ARCHIVE not in bundle.namelist():
                raise BackupError("In dieser ZIP-Datei ist keine Datenbank-Sicherung des Programms.")
            return Path(bundle.extract(DATABASE_NAME_IN_ARCHIVE, temp_dir))
    copy = temp_dir / DATABASE_NAME_IN_ARCHIVE
    shutil.copyfile(source, copy)
    return copy


def _check_database(path: Path) -> None:
    try:
        connection = _connect_readonly(path)
        try:
            result = connection.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            connection.close()
    except sqlite3.DatabaseError as error:
        raise BackupError(f"Die Datei ist keine lesbare Datenbank ({error}).") from error
    if result != "ok":
        raise BackupError(f"Die Datenbank ist beschädigt ({result}).")
    if not REQUIRED_TABLES <= tables:
        raise BackupError("Die Datei ist keine Datenbank dieses Programms.")


def _connect_readonly(path: Path) -> sqlite3.Connection:
    """Nur lesend oeffnen. Netzwerkpfade (\\\\NAS\\...) gehen nicht als file:-URI mit Rechnername."""
    text = str(path)
    if text.startswith("\\\\") or text.startswith("//"):
        return sqlite3.connect(text, timeout=SQLITE_TIMEOUT_SECONDS)
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=SQLITE_TIMEOUT_SECONDS)


def _copy_database(db_path: Path, target_dir: Path, name: str | None = None, suffix: str = "") -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    if name is None:
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
        name = f"{BACKUP_PREFIX}{stamp}{'-' + suffix if suffix else ''}.db"
        # Unter Windows tickt die Uhr nur alle ~15 ms: Starten zwei PCs gleichzeitig,
        # haetten beide Sicherungen denselben Namen (Mehrplatzbetrieb). Den Namen darum
        # exklusiv belegen; ist er schon vergeben, kommt ein Zusatz dazu.
        while True:
            try:
                with open(target_dir / name, "x"):
                    pass
                break
            except FileExistsError:
                name = f"{BACKUP_PREFIX}{stamp}-{uuid.uuid4().hex[:6]}{'-' + suffix if suffix else ''}.db"
    target = target_dir / name
    source = sqlite3.connect(db_path, timeout=SQLITE_TIMEOUT_SECONDS)
    destination = sqlite3.connect(target, timeout=SQLITE_TIMEOUT_SECONDS)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return target


def _backup_date(path: Path) -> date | None:
    try:
        return date.fromisoformat(path.name[len(BACKUP_PREFIX) : len(BACKUP_PREFIX) + 10])
    except ValueError:
        return None


def _months_back(today: date, months: int) -> tuple[int, int]:
    index = today.year * 12 + (today.month - 1) - months
    return index // 12, index % 12 + 1


def _free_path(path: Path) -> Path:
    candidate, counter = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}-{counter}{path.suffix}")
        counter += 1
    return candidate
