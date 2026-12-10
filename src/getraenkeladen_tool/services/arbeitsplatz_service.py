"""Arbeitsplatz: Arbeitet dieser PC mit seiner eigenen oder mit der gemeinsamen Datenbank?

Mehrere PCs im Buero greifen ueber die NAS auf dieselben Daten zu. Wo die
Datenbank liegt, steht je PC in ``arbeitsplatz.json`` im Programmordner des
Benutzers - nicht in der Datenbank selbst, denn die muss man erst finden.

Drei Wege (Verwaltung -> Datenbank):

* ``auf_nas_umziehen``: Der erste PC kopiert seine Datenbank in einen leeren
  Ordner auf der NAS und arbeitet ab dann dort.
* ``mit_nas_verbinden``: Jeder weitere PC zeigt auf diesen Ordner.
* ``wieder_lokal``: Notfall (NAS defekt) oder Rueckbau - der aktuelle Stand
  von der NAS wird auf diesen PC kopiert.

Danach startet das Programm neu, weil alle Fenster an der geoeffneten Datenbank haengen.
"""

from dataclasses import dataclass
from datetime import datetime
import json
import logging
from pathlib import Path
import sqlite3
import uuid

from ..config import DATABASE_FILE_NAME, AppConfig
from ..migrations import latest_schema_version
from .backup_service import SQLITE_TIMEOUT_SECONDS, BackupError, check_database, copy_database

ARBEITSPLATZ_DATEI = "arbeitsplatz.json"
_logger = logging.getLogger("getraenkeladen_tool.arbeitsplatz")


class MehrplatzFehler(ValueError):
    """Umstellung nicht moeglich; der Text ist fuer den Anwender."""


@dataclass(frozen=True, slots=True)
class Arbeitsplatz:
    datenordner: Path | None = None  # None: eigene Datenbank auf diesem PC

    @property
    def gemeinsam(self) -> bool:
        return self.datenordner is not None


def lade_arbeitsplatz(base_dir: Path) -> Arbeitsplatz:
    datei = base_dir / ARBEITSPLATZ_DATEI
    if not datei.is_file():
        return Arbeitsplatz()
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        _logger.error("Arbeitsplatz-Datei unlesbar (%s): %s", datei, error)
        raise MehrplatzFehler(
            f"Die Arbeitsplatz-Einstellung ist beschädigt: {datei}. Bitte die Datei löschen und neu verbinden."
        ) from error
    ordner = daten.get("datenordner") if isinstance(daten, dict) else None
    return Arbeitsplatz(Path(ordner) if ordner else None)


def database_change_token(db_path: Path | None) -> tuple[int, int] | None:
    """Leichtgewichtiger Fingerabdruck (mtime_ns, Groesse) der SQLite-Datei fuer Mehrplatz-Sync.

    Kostet keine SQL-Abfrage und funktioniert ueber NAS im DELETE-Journal-Modus.
    """
    if db_path is None:
        return None
    try:
        stat = db_path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


def speichere_arbeitsplatz(base_dir: Path, datenordner: Path | None) -> None:
    base_dir.mkdir(parents=True, exist_ok=True)
    datei = base_dir / ARBEITSPLATZ_DATEI
    if datenordner is None:
        datei.unlink(missing_ok=True)
        return
    teil = datei.with_suffix(".json.teil")
    teil.write_text(
        json.dumps({"datenordner": str(datenordner), "geaendert": datetime.now().isoformat(timespec="seconds")},
                   ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    teil.replace(datei)


def _pruefe_schreibbar(ordner: Path) -> None:
    """SQLite legt neben der Datenbank kurz eine Journal-Datei an - dafuer braucht es Schreibrecht."""
    try:
        if not ordner.is_dir():
            raise MehrplatzFehler(f"Der Ordner ist nicht erreichbar: {ordner}")
        probe = ordner / f".schreibprobe-{uuid.uuid4().hex}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except MehrplatzFehler:
        raise
    except OSError as error:
        raise MehrplatzFehler(f"In diesem Ordner darf das Programm nicht schreiben: {ordner} ({error})") from error


def _schema_version(db_path: Path) -> int:
    connection = sqlite3.connect(str(db_path), timeout=SQLITE_TIMEOUT_SECONDS)
    try:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "schema_version" not in tables:
            return 0
        return int(connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] or 0)
    finally:
        connection.close()


def auf_nas_umziehen(config: AppConfig, ziel_ordner: Path) -> Path:
    """Diese Datenbank in den (leeren) gemeinsamen Ordner kopieren und ab jetzt dort arbeiten."""
    if config.shared:
        raise MehrplatzFehler("Dieser PC arbeitet schon mit der gemeinsamen Datenbank.")
    _pruefe_schreibbar(ziel_ordner)
    ziel = ziel_ordner / DATABASE_FILE_NAME
    if ziel.exists():
        raise MehrplatzFehler(
            "In diesem Ordner liegt schon eine Datenbank. Dann bitte „Mit gemeinsamer Datenbank verbinden“ "
            "wählen - sonst würden fremde Daten überschrieben."
        )
    if not config.database_path.is_file():
        raise MehrplatzFehler(f"Die eigene Datenbank wurde nicht gefunden: {config.database_path}")
    try:
        copy_database(config.database_path, ziel)
    except (BackupError, OSError, sqlite3.Error) as error:
        if ziel.exists():
            ziel.unlink(missing_ok=True)
        raise MehrplatzFehler(f"Die Datenbank konnte nicht auf die NAS kopiert werden: {error}") from error
    speichere_arbeitsplatz(config.base_dir, ziel_ordner)
    _logger.info("Datenbank auf gemeinsamen Ordner umgezogen: %s", ziel)
    return ziel


def mit_nas_verbinden(base_dir: Path, ordner: Path) -> Path:
    """Diesen PC auf eine vorhandene gemeinsame Datenbank zeigen lassen (nach Pruefung)."""
    _pruefe_schreibbar(ordner)
    datenbank = ordner / DATABASE_FILE_NAME
    if not datenbank.is_file():
        raise MehrplatzFehler(
            f"In diesem Ordner liegt keine Datenbank ({DATABASE_FILE_NAME}). Bitte den Ordner wählen, "
            "in den der erste PC die Datenbank gelegt hat."
        )
    try:
        check_database(datenbank)
        version = _schema_version(datenbank)
    except (BackupError, sqlite3.Error) as error:
        raise MehrplatzFehler(f"Die Datenbank dort ist nicht in Ordnung: {error}") from error
    if version > latest_schema_version():
        raise MehrplatzFehler(
            "Die gemeinsame Datenbank ist schon von einer neueren Programmversion. Bitte zuerst dieses "
            "Programm aktualisieren (Verwaltung → Einstellungen → Programm-Update)."
        )
    speichere_arbeitsplatz(base_dir, ordner)
    _logger.info("Mit gemeinsamer Datenbank verbunden: %s", datenbank)
    return datenbank


def wieder_lokal(config: AppConfig) -> Path:
    """Aktuellen Stand der gemeinsamen Datenbank auf diesen PC holen und hier allein weiterarbeiten.

    Die bisherige eigene Datenbank dieses PCs wird vorher als Kopie aufgehoben.
    """
    if not config.shared:
        raise MehrplatzFehler("Dieser PC arbeitet schon mit seiner eigenen Datenbank.")
    lokal = config.local_database_path
    lokal.parent.mkdir(parents=True, exist_ok=True)
    aufheben: Path | None = None
    if lokal.exists():
        stempel = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        aufheben = lokal.parent / "backups" / f"getraenkeladen-{stempel}-vor-rueckkehr.db"
        aufheben.parent.mkdir(parents=True, exist_ok=True)
        lokal.replace(aufheben)
    try:
        copy_database(config.database_path, lokal)
    except (BackupError, OSError, sqlite3.Error) as error:
        lokal.unlink(missing_ok=True)
        if aufheben is not None:
            aufheben.replace(lokal)  # alten Stand zuruecklegen
        raise MehrplatzFehler(f"Die gemeinsame Datenbank konnte nicht kopiert werden: {error}") from error
    speichere_arbeitsplatz(config.base_dir, None)
    _logger.info("Wieder eigene Datenbank auf diesem PC: %s", lokal)
    return lokal
