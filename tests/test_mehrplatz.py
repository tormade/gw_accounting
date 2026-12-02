"""Mehrplatzbetrieb: mehrere PCs, eine Datenbank zentral auf der NAS.

Wunsch 2026-11-04: Die Daten liegen im Buero zentral auf der NAS, mehrere PCs
greifen darauf zu - das Programm soll genauso arbeiten.
"""

import json
import multiprocessing
import os
from pathlib import Path
import sqlite3
import uuid

import pytest

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import DatenbankNichtErreichbar, DatenbankZuNeu, bootstrap_database
from getraenkeladen_tool.migrations import latest_schema_version
from getraenkeladen_tool.services.arbeitsplatz_service import (
    ARBEITSPLATZ_DATEI,
    MehrplatzFehler,
    auf_nas_umziehen,
    lade_arbeitsplatz,
    mit_nas_verbinden,
    speichere_arbeitsplatz,
    wieder_lokal,
)
from getraenkeladen_tool.services.fehlertexte import BELEGT, VERBINDUNG_WEG, verstaendlicher_datenbankfehler


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _nas(tmp_path) -> Path:
    """Gemeinsamer Ordner: lokal ein Unterordner, im Windows-Test eine echte Netzwerkfreigabe.

    Mit ``GW_NAS_TESTORDNER=\\\\localhost\\gwnas`` laufen dieselben Tests ueber SMB wie mit der NAS im Buero.
    """
    share = os.environ.get("GW_NAS_TESTORDNER")
    folder = Path(share) / f"test-{uuid.uuid4().hex[:8]}" if share else tmp_path / "nas"
    folder.mkdir(parents=True)
    return folder


def _local_pc(tmp_path, name="pc1") -> AppConfig:
    config = AppConfig(base_dir=tmp_path / name)
    bootstrap_database(config)
    return config


def _count(db_path: Path, table: str) -> int:
    connection = sqlite3.connect(db_path)
    try:
        return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        connection.close()


def test_config_paths_local_and_shared(tmp_path):
    local = AppConfig(base_dir=tmp_path / "pc")
    shared = AppConfig(base_dir=tmp_path / "pc", data_dir=tmp_path / "nas")

    assert not local.shared and shared.shared
    assert local.database_path == tmp_path / "pc" / "data" / "getraenkeladen.db"
    assert shared.database_path == tmp_path / "nas" / "getraenkeladen.db"
    # Protokoll und eigene Datenbank bleiben auf dem PC, DATEV-Standard wandert auf die NAS.
    assert shared.log_dir == local.log_dir == tmp_path / "pc" / "data" / "logs"
    assert shared.local_database_path == local.database_path
    assert shared.datev_upload_dir == tmp_path / "nas" / "DATEV"
    assert local.datev_upload_dir == tmp_path / "pc" / "datev_upload"


def test_workstation_setting_is_stored_per_pc(tmp_path):
    base = tmp_path / "pc"
    assert lade_arbeitsplatz(base).datenordner is None
    speichere_arbeitsplatz(base, Path(r"\\NAS\Getraenke\Daten"))
    assert lade_arbeitsplatz(base).datenordner == Path(r"\\NAS\Getraenke\Daten")
    assert json.loads((base / ARBEITSPLATZ_DATEI).read_text(encoding="utf-8"))["datenordner"] == r"\\NAS\Getraenke\Daten"
    speichere_arbeitsplatz(base, None)
    assert not (base / ARBEITSPLATZ_DATEI).exists()

    (base / ARBEITSPLATZ_DATEI).write_text("{kaputt", encoding="utf-8")
    with pytest.raises(MehrplatzFehler):
        lade_arbeitsplatz(base)


def test_missing_shared_database_is_never_created_empty(tmp_path):
    nas = _nas(tmp_path)
    config = AppConfig(base_dir=tmp_path / "pc", data_dir=nas)

    with pytest.raises(DatenbankNichtErreichbar):
        bootstrap_database(config)
    assert list(nas.iterdir()) == []

    unreachable = AppConfig(base_dir=tmp_path / "pc", data_dir=tmp_path / "nas-aus")
    with pytest.raises(DatenbankNichtErreichbar):
        bootstrap_database(unreachable)
    assert not (tmp_path / "nas-aus").exists()


def test_first_pc_moves_its_database_to_the_nas(tmp_path):
    config = _local_pc(tmp_path)
    nas = _nas(tmp_path)

    target = auf_nas_umziehen(config, nas)

    assert target == nas / "getraenkeladen.db"
    assert lade_arbeitsplatz(config.base_dir).datenordner == nas
    shared = AppConfig(base_dir=config.base_dir, data_dir=nas)
    bootstrap_database(shared)
    # Jeder PC haelt zusaetzlich eine Tageskopie der NAS-Datenbank.
    assert list((config.base_dir / "data" / "nas-kopien").glob("getraenkeladen-*.db"))
    assert list((nas / "backups").glob("getraenkeladen-*.db"))

    # Nicht ueber eine vorhandene Datenbank kopieren.
    other = _local_pc(tmp_path, "pc2")
    with pytest.raises(MehrplatzFehler, match="schon eine Datenbank"):
        auf_nas_umziehen(other, nas)
    with pytest.raises(MehrplatzFehler):
        auf_nas_umziehen(shared, tmp_path)


def test_second_pc_connects_only_to_a_valid_database(tmp_path):
    first = _local_pc(tmp_path)
    nas = _nas(tmp_path)
    empty = tmp_path / "leer"
    empty.mkdir()
    auf_nas_umziehen(first, nas)
    second_base = tmp_path / "pc2"

    with pytest.raises(MehrplatzFehler, match="keine Datenbank"):
        mit_nas_verbinden(second_base, empty)
    assert lade_arbeitsplatz(second_base).datenordner is None

    mit_nas_verbinden(second_base, nas)
    assert lade_arbeitsplatz(second_base).datenordner == nas


def test_older_program_refuses_a_newer_shared_database(tmp_path):
    first = _local_pc(tmp_path)
    nas = _nas(tmp_path)
    db = auf_nas_umziehen(first, nas)
    connection = sqlite3.connect(db)
    connection.execute("UPDATE schema_version SET version = ?", (latest_schema_version() + 1,))
    connection.commit()
    connection.close()

    with pytest.raises(DatenbankZuNeu):
        bootstrap_database(AppConfig(base_dir=first.base_dir, data_dir=nas))
    with pytest.raises(MehrplatzFehler, match="neueren Programmversion"):
        mit_nas_verbinden(tmp_path / "pc2", nas)


def test_back_to_local_copies_the_current_shared_state(tmp_path):
    first = _local_pc(tmp_path)
    nas = _nas(tmp_path)
    auf_nas_umziehen(first, nas)
    shared = AppConfig(base_dir=first.base_dir, data_dir=nas)
    connection = sqlite3.connect(shared.database_path)
    connection.execute(
        "INSERT INTO customers (name, folder_path, is_active) VALUES ('Nur auf der NAS', 'Kunden/x', 1)"
    )
    connection.commit()
    connection.close()

    wieder_lokal(shared)

    assert lade_arbeitsplatz(first.base_dir).datenordner is None
    assert _count(first.database_path, "customers") == _count(shared.database_path, "customers")
    assert list((first.base_dir / "data" / "backups").glob("*vor-rueckkehr.db"))


def _worker(base_dir: str, data_dir: str, prefix: str, count: int, queue) -> None:
    """Ein Arbeitsplatz: Programmstart (Bootstrap) und viele kurze Schreibvorgaenge."""
    try:
        from getraenkeladen_tool.app import create_runtime
        from getraenkeladen_tool.schemas import CustomerCreate
        from getraenkeladen_tool.services.customer_service import create_customer

        runtime = create_runtime(Path(base_dir), Path(data_dir))
        for index in range(count):
            session = runtime.session_factory()
            try:
                create_customer(session, CustomerCreate(name=f"{prefix} Kunde {index}", folder_path=f"Kunden/{prefix}-{index}"))
            finally:
                session.close()
        queue.put(("ok", prefix))
    except Exception as error:  # noqa: BLE001 - Ergebnis an den Test melden
        import traceback

        detail = getattr(error, "detail", "")
        queue.put(("fehler", f"{prefix}: {type(error).__name__}: {error} | {detail} | {traceback.format_exc()[-600:]}"))


def test_several_workstations_write_at_the_same_time(tmp_path):
    first = _local_pc(tmp_path)
    nas = _nas(tmp_path)
    auf_nas_umziehen(first, nas)
    before = _count(nas / "getraenkeladen.db", "customers")

    context = multiprocessing.get_context("spawn")
    queue = context.Queue()
    processes = [
        context.Process(target=_worker, args=(str(tmp_path / f"pc{n}"), str(nas), f"PC{n}", 25, queue))
        for n in range(1, 4)
    ]
    for process in processes:
        process.start()
    results = [queue.get(timeout=180) for _ in processes]
    for process in processes:
        process.join(timeout=60)

    problems = [detail for status, detail in results if status != "ok"]
    assert not problems, "\n".join(problems)
    db = nas / "getraenkeladen.db"
    assert _count(db, "customers") == before + 75
    connection = sqlite3.connect(db)
    try:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    finally:
        connection.close()


def _same_number_worker(base_dir: str, data_dir: str, customer_id: int, product_id: int, start, queue) -> None:
    """Drei PCs speichern im selben Moment eine Bestellung mit derselben Nummer."""
    try:
        from getraenkeladen_tool.app import create_runtime
        from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
        from getraenkeladen_tool.services.order_service import create_order

        runtime = create_runtime(Path(base_dir), Path(data_dir))
        start.wait(60)
        session = runtime.session_factory()
        try:
            create_order(session, OrderCreate(order_number="AUF-GLEICH-1", customer_id=customer_id,
                                              order_date="2026-11-04", delivery_date="2026-11-05",
                                              lines=[OrderLineCreate(product_id=product_id, quantity=2, unit_price_cents=690,
                                                                     deposit_cents=330)]))
            queue.put("gespeichert")
        except ValueError as error:
            queue.put(f"meldung: {error}")
        finally:
            session.close()
    except Exception as error:  # noqa: BLE001
        queue.put(f"fehler: {type(error).__name__}: {error}")


def test_same_order_number_from_two_pcs_is_saved_once_with_a_clear_message(tmp_path):
    first = _local_pc(tmp_path)
    nas = _nas(tmp_path)
    db = auf_nas_umziehen(first, nas)
    from getraenkeladen_tool.app import create_runtime
    from getraenkeladen_tool.schemas import CustomerCreate, ProductCreate
    from getraenkeladen_tool.services.customer_service import create_customer
    from getraenkeladen_tool.services.product_service import create_product

    session = create_runtime(first.base_dir, nas).session_factory()
    try:
        customer_id = create_customer(session, CustomerCreate(name="Cafe Nord", folder_path="Kunden/Cafe Nord")).id
        product_id = create_product(session, ProductCreate(name="Wasser 12x0,7", unit="Kiste", standard_price_cents=690,
                                                           default_deposit_cents=330, vat_rate_percent=19)).id
    finally:
        session.close()

    context = multiprocessing.get_context("spawn")
    queue = context.Queue()
    start = context.Event()
    processes = [
        context.Process(target=_same_number_worker, args=(str(tmp_path / f"pc{n}"), str(nas), customer_id, product_id, start, queue))
        for n in range(1, 4)
    ]
    for process in processes:
        process.start()
    import time

    time.sleep(3)  # alle drei sind gestartet und warten
    start.set()
    results = sorted(queue.get(timeout=120) for _ in processes)
    for process in processes:
        process.join(timeout=60)

    assert results.count("gespeichert") == 1, results
    assert all(result.startswith("meldung:") for result in results if result != "gespeichert"), results
    assert _count(db, "orders") == 1


def test_database_errors_are_explained_in_plain_words():
    assert verstaendlicher_datenbankfehler("(sqlite3.OperationalError) database is locked [SQL: INSERT ...]") == BELEGT
    assert verstaendlicher_datenbankfehler(sqlite3.OperationalError("disk I/O error")) == VERBINDUNG_WEG
    assert verstaendlicher_datenbankfehler("Belegnummer schon vergeben") is None


def test_start_without_reachable_nas_offers_retry_and_never_opens_another_database(tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool import app as app_module
    from getraenkeladen_tool.ui import mehrplatz_dialoge

    base = tmp_path / "pc"
    speichere_arbeitsplatz(base, tmp_path / "nas-aus")
    asked = []
    monkeypatch.setattr(mehrplatz_dialoge, "frage_nicht_erreichbar",
                        lambda path, detail="": asked.append(path) or (mehrplatz_dialoge.ERNEUT if len(asked) < 2 else mehrplatz_dialoge.BEENDEN))

    assert app_module.start_runtime(base) is None
    assert len(asked) == 2
    assert not (base / "data" / "getraenkeladen.db").exists()


def test_start_with_newer_database_asks_for_update(tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool import app as app_module
    from getraenkeladen_tool.ui import mehrplatz_dialoge

    first = _local_pc(tmp_path)
    nas = _nas(tmp_path)
    db = auf_nas_umziehen(first, nas)
    connection = sqlite3.connect(db)
    connection.execute("UPDATE schema_version SET version = ?", (latest_schema_version() + 3,))
    connection.commit()
    connection.close()
    shown = []
    monkeypatch.setattr(mehrplatz_dialoge, "zeige_zu_alt", lambda error, _starter: shown.append(error))

    assert app_module.start_runtime(first.base_dir) is None
    assert isinstance(shown[0], DatenbankZuNeu)


def test_database_page_shows_the_matching_nas_actions(tmp_path):
    _app()
    from getraenkeladen_tool.app import create_runtime
    from getraenkeladen_tool.ui.data_admin_panel import DataAdminPanel

    local = create_runtime(tmp_path / "pc")
    panel = DataAdminPanel(session_factory=local.session_factory, config=local.config)
    assert not panel.move_to_nas_button.isHidden() and not panel.connect_nas_button.isHidden()
    assert panel.back_to_local_button.isHidden()

    nas = _nas(tmp_path)
    auf_nas_umziehen(local.config, nas)
    shared = create_runtime(tmp_path / "pc", nas)
    panel = DataAdminPanel(session_factory=shared.session_factory, config=shared.config)
    assert panel.move_to_nas_button.isHidden() and not panel.back_to_local_button.isHidden()
    assert "gemeinsamen Datenbank" in panel.mehrplatz_status_label.text()
