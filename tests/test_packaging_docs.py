from pathlib import Path
import json
import tomllib

from PIL import Image


def test_readme_mentions_windows_packaging():
    readme = Path("README.md").read_text(encoding="utf-8")

    assert "windows" in readme.lower()
    assert "scripts/windows/build_setup.py" in readme
    assert "docs/windows-installation.md" in readme


def test_windows_setup_ships_everything_the_app_loads_at_runtime():
    build = Path("scripts/windows/build_setup.py").read_text(encoding="utf-8")
    nsi = Path("scripts/windows/setup.nsi").read_text(encoding="utf-8")

    for ordner in ('ROOT / "assets"', 'ROOT / "templates"', 'ROOT / "src" / "getraenkeladen_tool"'):
        assert ordner in build
    assert Path("scripts/windows/start_winklmeier.pyw").exists()
    assert "start_winklmeier.pyw" in nsi
    assert "Bedienungsanleitung.pdf" in nsi


def test_windows_setup_keeps_user_data_and_needs_no_admin_rights():
    nsi = Path("scripts/windows/setup.nsi").read_text(encoding="utf-8")

    assert "RequestExecutionLevel user" in nsi
    # Die Verknuepfung startet im Ablageordner; das Programm schreibt ihn beim ersten Start fest.
    assert nsi.index('SetOutPath "${ABLAGE}"') < nsi.index("CreateShortCut")
    assert "getraenkeladen_tool" not in nsi.split('Section "Uninstall"')[1]


def test_app_icon_is_a_real_windows_icon():
    with Image.open("assets/app-icon.ico") as icon:
        assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= icon.info["sizes"]


def test_pyside_dependency_is_pinned_below_known_bad_cocoa_plugin_version():
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert "PySide6>=6.10,<6.11" in project["project"]["dependencies"]


def test_project_supports_python_311_for_stable_macos_qt_startup():
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    readme = Path("README.md").read_text(encoding="utf-8")

    assert project["project"]["requires-python"] == ">=3.11"
    assert "brew install python@3.11" in readme
    assert "/opt/homebrew/bin/python3.11 -m venv ~/.venvs/gw_accounting_py311" in readme
    assert "ln -s ~/.venvs/gw_accounting_py311 .venv" in readme


def test_package_discovery_uses_src_layout():
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert project["build-system"]["build-backend"] == "setuptools.build_meta"
    assert project["tool"]["setuptools"]["packages"]["find"]["where"] == ["src"]


def test_vscode_launch_uses_project_venv_with_debugpy():
    launch = json.loads(Path(".vscode/launch.json").read_text(encoding="utf-8"))
    config = launch["configurations"][0]

    assert config["type"] == "debugpy"
    assert config["python"] == "/Users/thomasrumel/.venvs/gw_accounting_py311/bin/python"
    assert config["module"] == "getraenkeladen_tool"
    assert "QT_QPA_PLATFORM_PLUGIN_PATH" not in config.get("env", {})


def test_vscode_task_runs_app_without_debug_adapter():
    tasks = json.loads(Path(".vscode/tasks.json").read_text(encoding="utf-8"))
    task = tasks["tasks"][0]

    assert task["label"] == "Getraenkeladen Tool starten"
    assert task["command"] == (
        "PYTHONPATH=src "
        "/Users/thomasrumel/.venvs/gw_accounting_py311/bin/python -m getraenkeladen_tool"
    )
    assert task["type"] == "shell"


def test_user_guide_explains_guided_daily_workflow():
    # Beschreibt die tatsaechliche Objektnavigation (Uebersicht/Kunden/Auftraege/
    # Lieferscheine/Rechnungen/Verwaltung) - vor dem Bedienbarkeits-Audit
    # 2026-09-02 beschrieb dieser Leitfaden noch die laengst abgeloeste
    # "Startseite" mit drei Startbuttons.
    guide = Path("docs/bedienhilfe.md").read_text(encoding="utf-8")

    assert "Übersicht" in guide
    assert "Bestellung aufnehmen" in guide
    assert "Archivieren statt loeschen" in guide
    assert "Firmendaten & E-Rechnung" in guide
    assert "Windows" in guide


def test_project_docs_include_approved_ux_guidelines_and_roadmap():
    ux = Path("docs/ux-leitlinien.md").read_text(encoding="utf-8")
    roadmap = Path("docs/roadmap.md").read_text(encoding="utf-8")

    assert "Neue Lieferung erfassen" in ux
    assert "Letzte Bestellung uebernehmen" in ux
    assert "PDF + E-Mail" in ux
    assert "vorerst ausgeklammert" in ux
    assert "Meilenstein 2" in roadmap
    assert "ZUGFeRD" in roadmap
    assert "Status" in roadmap


def test_project_docs_include_technical_architecture_reference():
    architecture = Path("docs/technische-architektur.md").read_text(encoding="utf-8")
    agents = Path("AGENTS.md").read_text(encoding="utf-8")
    roadmap = Path("docs/roadmap.md").read_text(encoding="utf-8")

    assert "UI- und DB-freien Kern" in architecture
    assert "Oberflaeche -> Vorgaenge -> Kern <- Adapter" in architecture
    assert "beleg_position" in architecture
    assert "Snapshot" in architecture
    assert "docs/technische-architektur.md" in agents
    assert "Architektur-Invarianten" in agents
    assert "kern` -> `vorgaenge` -> `adapter` -> `ui" in agents
    assert "Technische Architektur" in roadmap
    assert "dieselben geprueften Belegdaten" in roadmap


def test_program_version_matches_the_package_version():
    import getraenkeladen_tool

    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert getraenkeladen_tool.__version__ == project["version"]


def test_setup_supports_updates_from_inside_the_program():
    nsi = Path("scripts/windows/setup.nsi").read_text(encoding="utf-8")
    build = Path("scripts/windows/build_setup.py").read_text(encoding="utf-8")

    assert '"/NEUSTART"' in nsi
    assert "update_zugang.txt" in build
    assert '"--abi", "abi3"' in build
