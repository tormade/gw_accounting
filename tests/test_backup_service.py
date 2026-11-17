from datetime import datetime
from pathlib import Path
import sqlite3
import zipfile

import pytest

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import bootstrap_database
from getraenkeladen_tool.services.backup_service import (
    TODAY_KEEP_COUNT,
    BackupError,
    create_manual_backup,
    create_startup_backup,
    prune_backups,
    restore_backup,
)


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


def _fake_backup(folder: Path, stamp: str) -> Path:
    path = folder / f"getraenkeladen-{stamp}.db"
    path.write_bytes(b"alt")
    return path


def test_retention_keeps_one_per_day_for_30_days_and_one_per_month_for_a_year(tmp_path: Path):
    # Plan R5: 30 Kopien reichen bei mehreren Starts am Tag nur wenige Tage zurueck.
    folder = tmp_path / "backups"
    folder.mkdir()
    today = datetime(2026, 10, 16, 9, 0)
    for hour in range(14):  # viele Starts heute
        _fake_backup(folder, f"2026-10-16_{hour:02d}0000_000000")
    early = _fake_backup(folder, "2026-10-10_080000_000000")
    late = _fake_backup(folder, "2026-10-10_170000_000000")
    month_early = _fake_backup(folder, "2026-03-02_080000_000000")
    month_late = _fake_backup(folder, "2026-03-28_080000_000000")
    too_old = _fake_backup(folder, "2025-09-30_080000_000000")

    prune_backups(folder, today=today)

    todays = sorted(folder.glob("getraenkeladen-2026-10-16_*.db"))
    assert len(todays) == TODAY_KEEP_COUNT
    assert todays[-1].name == "getraenkeladen-2026-10-16_130000_000000.db"
    assert late.exists() and not early.exists()
    assert month_late.exists() and not month_early.exists()
    assert not too_old.exists()


def test_manual_backup_zip_contains_checked_database_and_customer_folders(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    customers = tmp_path / "Kunden" / "Cafe Nord"
    customers.mkdir(parents=True)
    (customers / "Rechnung RE-1.pdf").write_bytes(b"%PDF-1.4")

    archive = create_manual_backup(
        config.database_path, tmp_path / "Stick", customer_root=tmp_path / "Kunden", now=datetime(2026, 10, 16, 18, 5)
    )

    assert archive.name == "Sicherung_Getraenke_2026-10-16_1805.zip"
    with zipfile.ZipFile(archive) as bundle:
        names = bundle.namelist()
        assert "getraenkeladen.db" in names
        assert "Kunden/Cafe Nord/Rechnung RE-1.pdf" in names
        extracted = bundle.extract("getraenkeladen.db", tmp_path / "pruefung")
    connection = sqlite3.connect(extracted)
    assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    connection.close()


def test_manual_backup_without_customer_folders(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    (tmp_path / "Kunden" / "Cafe Nord").mkdir(parents=True)
    archive = create_manual_backup(config.database_path, tmp_path / "Stick", now=datetime(2026, 10, 16, 18, 5))
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.namelist() == ["getraenkeladen.db"]


def _write_probe(db_path: Path, value: str) -> None:
    connection = sqlite3.connect(db_path)
    connection.execute("DELETE FROM app_settings WHERE key = 'probe'")
    connection.execute("INSERT INTO app_settings (key, value) VALUES ('probe', ?)", (value,))
    connection.commit()
    connection.close()


def _read_probe(db_path: Path) -> str:
    connection = sqlite3.connect(db_path)
    value = connection.execute("SELECT value FROM app_settings WHERE key = 'probe'").fetchone()[0]
    connection.close()
    return value


def test_restore_from_zip_keeps_a_copy_of_the_current_state(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    _write_probe(config.database_path, "alt")
    archive = create_manual_backup(config.database_path, tmp_path / "Stick")
    _write_probe(config.database_path, "neu")

    safety_copy = restore_backup(config.database_path, archive)

    assert _read_probe(config.database_path) == "alt"
    assert _read_probe(safety_copy) == "neu"
    assert safety_copy.parent == config.database_path.parent / "backups"


def test_restore_refuses_files_that_are_not_a_program_database(tmp_path: Path):
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    _write_probe(config.database_path, "bleibt")
    foreign = tmp_path / "fremd.db"
    connection = sqlite3.connect(foreign)
    connection.execute("CREATE TABLE irgendwas (id INTEGER)")
    connection.commit()
    connection.close()
    broken = tmp_path / "kaputt.db"
    broken.write_bytes(b"kein sqlite")

    for source in (foreign, broken, tmp_path / "fehlt.zip"):
        with pytest.raises(BackupError):
            restore_backup(config.database_path, source)
    assert _read_probe(config.database_path) == "bleibt"


def test_backup_and_restore_work_in_a_folder_with_special_characters(tmp_path: Path):
    # Benutzerordner duerfen Leerzeichen, Umlaute, "#" und "%" enthalten; die Pruefung
    # oeffnet die Datenbank als URI, dort haben diese Zeichen eine eigene Bedeutung.
    folder = tmp_path / "Müller & Söhne #1 100%"
    config = AppConfig(base_dir=folder)
    bootstrap_database(config)

    archive = create_manual_backup(config.database_path, folder / "ziel")

    assert restore_backup(config.database_path, archive).exists()


def test_two_backups_in_the_same_clock_tick_get_different_names(tmp_path, monkeypatch):
    # Windows-Uhr tickt nur alle ~15 ms: zwei PCs starten gleichzeitig (Mehrplatzbetrieb).
    import getraenkeladen_tool.services.backup_service as backup_module
    from datetime import datetime as real_datetime

    class FixedClock(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime(2026, 11, 8, 7, 30, 0, 0)

    db_path = tmp_path / "data" / "getraenkeladen.db"
    db_path.parent.mkdir(parents=True)
    sqlite3.connect(db_path).close()
    monkeypatch.setattr(backup_module, "datetime", FixedClock)

    first = backup_module._copy_database(db_path, tmp_path / "backups")
    second = backup_module._copy_database(db_path, tmp_path / "backups")

    assert first != second
    assert first.exists() and second.exists()
    assert backup_module._backup_date(second) is not None


def test_failing_startup_backup_does_not_block_the_start(tmp_path, monkeypatch):
    import getraenkeladen_tool.db as db_module
    from getraenkeladen_tool.config import AppConfig

    config = AppConfig(base_dir=tmp_path)
    db_module.bootstrap_database(config)  # Datenbank anlegen
    monkeypatch.setattr(db_module, "BACKUP_VERSUCHE", (0.0,))

    def kaputt(*_args, **_kwargs):
        raise OSError("Datei gerade gesperrt")

    monkeypatch.setattr(db_module, "create_startup_backup", kaputt)
    bericht = db_module.bootstrap_database(config)

    assert any("Sicherung beim Start" in hinweis for hinweis in bericht.hinweise)
