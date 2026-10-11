from pathlib import Path
import sqlite3

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import bootstrap_database
from getraenkeladen_tool.services.backup_service import BACKUP_KEEP_COUNT, create_startup_backup


def _backups(config: AppConfig) -> list[Path]:
    folder = config.database_path.parent / "backups"
    return sorted(folder.glob("getraenkeladen-*.db")) if folder.exists() else []


def test_new_database_gets_no_backup(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    assert _backups(config) == []


def test_each_start_with_existing_database_creates_backup(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    bootstrap_database(config)
    bootstrap_database(config)
    assert len(_backups(config)) == 2


def test_backup_is_a_readable_copy(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    connection = sqlite3.connect(config.database_path)
    connection.execute("INSERT INTO app_settings (key, value) VALUES ('probe', 'ok')")
    connection.commit()
    connection.close()

    backup = create_startup_backup(config.database_path)

    connection = sqlite3.connect(backup)
    value = connection.execute("SELECT value FROM app_settings WHERE key = 'probe'").fetchone()[0]
    connection.close()
    assert value == "ok"


def test_only_newest_backups_are_kept(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    folder = config.database_path.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    for index in range(BACKUP_KEEP_COUNT + 5):
        (folder / f"getraenkeladen-2020-01-01_000000_{index:06d}.db").write_bytes(b"alt")

    create_startup_backup(config.database_path)

    backups = _backups(config)
    assert len(backups) == BACKUP_KEEP_COUNT
    assert not (folder / "getraenkeladen-2020-01-01_000000_000000.db").exists()
