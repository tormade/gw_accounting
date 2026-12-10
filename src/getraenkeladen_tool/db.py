"""Datenbank oeffnen und beim Start auf den aktuellen Stand bringen.

Mehrplatzbetrieb (mehrere PCs, Datenbank auf der NAS):

* Jede Verbindung wartet bis zu ``SQLITE_TIMEOUT_SECONDS``, wenn ein anderer PC
  gerade schreibt, statt sofort "database is locked" zu melden.
* Die Datenbank bleibt im klassischen Journal-Modus (kein WAL): WAL braucht
  gemeinsamen Speicher und funktioniert ueber Netzlaufwerke nicht.
* Schema-Anpassungen beim Start laufen in einer exklusiven Schreib-Transaktion
  (``BEGIN IMMEDIATE``): Starten zwei PCs gleichzeitig eine neue Version, migriert
  einer, der andere wartet und findet danach alles fertig vor.
* Fehlt die gemeinsame Datenbank (NAS aus, Netzwerk weg), wird nie stillschweigend
  eine neue, leere angelegt.
"""

from dataclasses import dataclass, field
import logging
from pathlib import Path
import sqlite3
import time

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from .config import AppConfig
from .migrations import DatenbankZuNeu, check_schema_not_newer, migrate
from .models import Base
from .services.backup_service import SQLITE_TIMEOUT_SECONDS, create_startup_backup
from .services.company_profile_service import ensure_company_profile_seeded
from .services.settings_service import ensure_default_product_units

__all__ = [
    "DatenbankNichtErreichbar",
    "DatenbankZuNeu",
    "StartBericht",
    "bootstrap_database",
    "create_session_factory",
]

_logger = logging.getLogger("getraenkeladen_tool.db")


class DatenbankNichtErreichbar(RuntimeError):
    """Die gemeinsame Datenbank ist nicht da (NAS aus, Netzwerk weg, falscher Ordner)."""

    def __init__(self, path: Path, detail: str = "") -> None:
        super().__init__(f"Die Datenbank ist nicht erreichbar: {path}" + (f" ({detail})" if detail else ""))
        self.path = path
        self.detail = detail


@dataclass(slots=True)
class StartBericht:
    """Hinweise aus dem Start, die das Hauptfenster anzeigt (z. B. Pruefung auffaellig)."""

    hinweise: list[str] = field(default_factory=list)


def _connect(db_path: Path):
    def connect() -> sqlite3.Connection:
        connection = sqlite3.connect(str(db_path), timeout=SQLITE_TIMEOUT_SECONDS, check_same_thread=False)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    return connect


def _create_engine(db_path: Path):
    """SQLite-Engine, die auch aus Hintergrund-Threads sicher nutzbar ist.

    Die UI laedt Kundendaten, Import und Belege in ``BackgroundTask``-Threads. Ohne
    ``check_same_thread=False`` kann derselbe SQLite-Handle threaduebergreifend genutzt
    werden und den Prozess zum Absturz bringen. Jede Session zieht aus dem Pool eine
    eigene Verbindung (NullPool), deshalb ist das gefahrlos. Der Pfad geht direkt an
    sqlite3 statt ueber eine URL, damit auch Netzwerkpfade wie ``\\\\NAS\\Daten``
    unveraendert ankommen.
    """
    return create_engine("sqlite://", creator=_connect(db_path), poolclass=NullPool)


def _create_exclusive_engine(db_path: Path):
    """Engine, deren Transaktionen sofort die Schreibsperre nehmen (BEGIN IMMEDIATE)."""
    engine = _create_engine(db_path)

    @event.listens_for(engine, "connect")
    def _manual_transactions(dbapi_connection, _record) -> None:
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _begin_immediate(connection) -> None:
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


def _ensure_rollback_journal(db_path: Path) -> None:
    """WAL funktioniert ueber Netzlaufwerke nicht - im Mehrplatzbetrieb immer DELETE-Journal."""
    connection = sqlite3.connect(str(db_path), timeout=SQLITE_TIMEOUT_SECONDS)
    try:
        mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        if str(mode).lower() == "wal":
            connection.execute("PRAGMA journal_mode=DELETE")
    finally:
        connection.close()


def _quick_check(db_path: Path) -> str:
    connection = sqlite3.connect(str(db_path), timeout=SQLITE_TIMEOUT_SECONDS)
    try:
        return str(connection.execute("PRAGMA quick_check").fetchone()[0])
    finally:
        connection.close()


BACKUP_VERSUCHE = (0.2, 0.5, 1.0, 2.0)


def _startup_backup_with_retry(db_path: Path, local_copies: Path | None, shared: bool, bericht: StartBericht) -> None:
    """Sicherung vor dem Start - kurze Stoerungen (anderer PC startet gerade, Virenscanner
    prueft die neue Datei) werden abgewartet, statt den Start zu verhindern.

    Klappt es auch nach mehreren Versuchen nicht, startet das Programm trotzdem, solange
    die Datenbank selbst da ist, und meldet die fehlende Sicherung. Fehlt die Datenbank
    (NAS weg), gilt sie als nicht erreichbar.
    """
    letzter_fehler: Exception | None = None
    for pause in (0.0, *BACKUP_VERSUCHE):
        if pause:
            time.sleep(pause)
        try:
            create_startup_backup(db_path, local_copy_dir=local_copies)
            return
        except (OSError, sqlite3.Error) as error:
            letzter_fehler = error
            _logger.warning("Sicherung beim Start fehlgeschlagen (%s): %s", db_path, error)
    try:
        still_there = db_path.is_file()
    except OSError:
        still_there = False
    if shared and not still_there:
        raise DatenbankNichtErreichbar(db_path, str(letzter_fehler)) from letzter_fehler
    if not shared and not still_there:
        raise letzter_fehler
    bericht.hinweise.append(
        f"Die Sicherung beim Start hat nicht geklappt ({letzter_fehler}). Bitte später unter "
        "Verwaltung → Sicherung „Jetzt sichern“ wählen."
    )


def bootstrap_database(config: AppConfig) -> StartBericht:
    bericht = StartBericht()
    db_path = config.database_path
    if config.shared:
        # Nie eine neue, leere Datenbank auf der NAS anlegen: Ist die Datei nicht da,
        # ist die NAS aus oder der Ordner falsch - dann darf niemand weiterarbeiten.
        try:
            exists = db_path.is_file()
        except OSError as error:
            raise DatenbankNichtErreichbar(db_path, str(error)) from error
        if not exists:
            raise DatenbankNichtErreichbar(db_path)
    else:
        db_path.parent.mkdir(parents=True, exist_ok=True)

    local_copies = config.base_dir / "data" / "nas-kopien" if config.shared else None
    _startup_backup_with_retry(db_path, local_copies, config.shared, bericht)

    if config.shared:
        _ensure_rollback_journal(db_path)
        result = _quick_check(db_path)
        if result != "ok":
            _logger.error("Pruefung der gemeinsamen Datenbank auffaellig: %s", result)
            bericht.hinweise.append(
                "Die Prüfung der gemeinsamen Datenbank ist auffällig. Bitte unter Verwaltung → Sicherung "
                "eine Sicherung zurückholen oder Thomas Bescheid geben."
            )

    engine = _create_exclusive_engine(db_path)
    try:
        with engine.begin() as connection:
            # Erst pruefen, dann anlegen: Eine aeltere Version darf an einer neueren
            # Datenbank nichts anlegen oder umbauen.
            check_schema_not_newer(connection)
            Base.metadata.create_all(connection)
            migrate(connection)
        _seed_defaults(engine)
    finally:
        engine.dispose()
    return bericht


def create_session_factory(config: AppConfig) -> sessionmaker:
    engine = _create_engine(config.database_path)
    return sessionmaker(bind=engine)


def _seed_defaults(engine) -> None:
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        ensure_default_product_units(session)
        ensure_company_profile_seeded(session)
    finally:
        session.close()
