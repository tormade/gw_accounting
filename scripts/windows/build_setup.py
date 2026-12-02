"""Baut das Windows-Setup (dist/Getraenke_Winklmeier_Setup_<Version>.exe), auch auf dem Mac.

Windows-Programme lassen sich mit PyInstaller nur auf Windows bauen. Dieses Skript
braucht das nicht: Es nimmt das offizielle "embeddable" Python von python.org, legt die
fertigen Windows-Pakete von PyPI dazu (in den Versionen, mit denen die Tests hier laufen)
und packt alles mit NSIS (makensis) zu einer Setup-Datei.

Die Ordner bleiben wie im Projekt (app/src, app/assets, app/templates), denn der Code
findet Vorlagen und Bilder relativ zur eigenen Lage.

    brew install makensis
    .venv/bin/python scripts/windows/build_setup.py
"""

from __future__ import annotations

import compileall
import hashlib
import importlib.metadata as metadata
import os
from pathlib import Path
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
import zipfile

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
import pefile

ROOT = Path(__file__).resolve().parents[2]
# Nicht im Projekt: Liegt es unter "Dokumente" (iCloud), erzeugt die Synchronisierung beim
# Neuaufbau Dubletten wie "app 2.svg", die sonst mit ins Setup wandern koennten.
WORK_DIR = Path(tempfile.gettempdir()) / "winklmeier_setup_build"
STAGE_DIR = WORK_DIR / "stage"
DIST_DIR = ROOT / "dist"

PYTHON_VERSION = "3.11.9"
PYTHON_ZIP = f"python-{PYTHON_VERSION}-embed-amd64.zip"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/{PYTHON_ZIP}"
PYTHON_SHA256 = "009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b"

WINDOWS_MARKERS = {
    **default_environment(),
    "sys_platform": "win32",
    "platform_system": "Windows",
    "os_name": "nt",
    "platform_machine": "AMD64",
}

# Das Programm nutzt nur QtCore, QtGui, QtWidgets und QtSvg. PySide6 ist nur ein leeres
# Sammelpaket; PySide6_Addons (WebEngine usw.) wuerde das Setup um ein Vielfaches aufblaehen.
# greenlet braucht SQLAlchemy nur fuer asyncio; das Programm arbeitet ohne (wie hier auf dem Mac).
NICHT_MITLIEFERN = {"pyside6", "pyside6-addons", "greenlet"}
MITLIEFERN = {"pyside6-essentials"}

# Unnoetiges aus PySide6_Essentials: Entwicklerwerkzeuge, QML/Quick und Software-OpenGL.
QT_WEGLASSEN = [
    "qml",
    "include",
    "typesystems",
    "glue",
    "doc",
    "examples",
    "scripts",
    "metatypes",
    "plugins/qmltooling",
    "plugins/sqldrivers",
    "plugins/qmllint",
    "plugins/designer",
    "plugins/assetimporters",
    "plugins/sceneparsers",
    "plugins/renderplugins",
    "plugins/geometryloaders",
]
QT_WEGLASSEN_MUSTER = [
    "assistant*.exe",
    "designer*.exe",
    "linguist*.exe",
    "lupdate*.exe",
    "lrelease*.exe",
    "balsam*.exe",
    "qml*.exe",
    "qsb*.exe",
    "rcc*.exe",
    "uic*.exe",
    "svgtoqml*.exe",
    "opengl32sw.dll",
    "plugins/imageformats/qpdf*.dll",
    "plugins/platforminputcontexts/qtvirtualkeyboard*.dll",
    "Qt6Labs*.dll",
    "pyside6qml*.dll",
    "Qt6Qml*.dll",
    "Qt6Quick*.dll",
    "Qt6Designer*.dll",
    "QtQml*.pyd",
    "QtQuick*.pyd",
    "QtDesigner*.pyd",
    "QtUiTools*.pyd",
    "Qt6UiTools*.dll",
    "*.pyi",
    "*.lib",
]

# factur-x bringt Schemata fuer Formate mit, die das Programm nicht schreibt (es nutzt nur
# EN16931). Ihre Dateinamen sprengen mit ueber 200 Zeichen die Windows-Pfadgrenze.
FACTURX_WEGLASSEN = [
    "cii-extended-ctc-fr",
    "cii-schematron-fr-ctc",
    "facturx-extended",
    "orderx-basic",
    "orderx-comfort",
    "orderx-extended",
    "ubl-2.1",
    "zugferd",
]

# Windows-Pfadgrenze 260 Zeichen, davon gehen bis zu 70 fuer
# C:\\Users\\<Name>\\AppData\\Local\\Programs\\Winklmeier\\ ab.
LAENGSTER_PFAD_IM_PAKET = 190

# Immer auf Windows vorhanden (ab Windows 10). Alles andere muss mitgeliefert sein.
WINDOWS_SYSTEM_DLLS = re.compile(
    r"^(api-ms-win-|ext-ms-|ucrtbase|icuuc|cabinet|uiautomationcore|kernel32|kernelbase|user32|gdi32|gdiplus|advapi32|shell32|shlwapi|ole32|oleaut32|"
    r"comdlg32|comctl32|ws2_32|winmm|imm32|version|netapi32|userenv|uxtheme|dwmapi|dwrite|d2d1|d3d9|d3d11|d3d12|dxgi|"
    r"dcomp|opengl32|setupapi|crypt32|bcrypt|ncrypt|secur32|iphlpapi|winspool|wtsapi32|rpcrt4|ntdll|psapi|mpr|"
    r"authz|msvcrt|cfgmgr32|dnsapi|wintrust|winhttp|msi|credui|oleacc|propsys|shcore|usp10|d3dcompiler_47|"
    r"dbghelp|hid|mf|mfplat|mfreadwrite|wevtapi|powrprof|normaliz|runtimeobject|dwmapi|virtdisk|crypt|synchronization)",
    re.IGNORECASE,
)


def schritt(text: str) -> None:
    print(f"== {text}", flush=True)


def projekt_version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def lade_python(ziel_dir: Path) -> Path:
    ziel_dir.mkdir(parents=True, exist_ok=True)
    datei = ziel_dir / PYTHON_ZIP
    if not datei.exists():
        schritt(f"Lade {PYTHON_URL}")
        urllib.request.urlretrieve(PYTHON_URL, datei)
    if hashlib.sha256(datei.read_bytes()).hexdigest() != PYTHON_SHA256:
        datei.unlink()
        raise SystemExit(f"Pruefsumme von {PYTHON_ZIP} stimmt nicht.")
    return datei


def laufzeit_pakete() -> list[str]:
    """Alle Abhaengigkeiten des Programms unter Windows, in den hier getesteten Versionen."""
    projekt = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    offen = [Requirement(text) for text in projekt["dependencies"]]
    offen += [Requirement(name) for name in MITLIEFERN]
    gesehen: dict[str, str] = {}
    while offen:
        anforderung = offen.pop()
        if anforderung.marker and not anforderung.marker.evaluate({**WINDOWS_MARKERS, "extra": ""}):
            continue
        name = canonicalize_name(anforderung.name)
        if name in gesehen or name in NICHT_MITLIEFERN - {"pyside6"}:
            continue
        try:
            installiert = metadata.distribution(name)
        except metadata.PackageNotFoundError as fehler:
            # Nur unter Windows benoetigt, hier also nicht getestet: bewusst abbrechen.
            raise SystemExit(f"Paket {name} fehlt in dieser Umgebung und waere ungetestet.") from fehler
        gesehen[name] = installiert.version
        offen += [Requirement(text) for text in installiert.requires or []]
    return sorted(f"{name}=={version}" for name, version in gesehen.items() if name not in NICHT_MITLIEFERN)


def installiere_pakete(site_packages: Path, pakete: list[str]) -> None:
    schritt(f"Lade {len(pakete)} Windows-Pakete von PyPI")
    site_packages.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            sys.executable, "-m", "pip", "install", "--quiet", "--no-deps", "--no-compile",
            "--target", str(site_packages),
            "--platform", "win_amd64", "--implementation", "cp", "--python-version", "3.11", "--abi", "cp311", "--abi", "abi3",
            "--only-binary=:all:",
            *pakete,
        ],
        check=True,
    )  # fmt: skip
    shutil.rmtree(site_packages / "bin", ignore_errors=True)


def entferne_unnoetiges(site_packages: Path) -> None:
    for name in FACTURX_WEGLASSEN:
        shutil.rmtree(site_packages / "facturx" / "xsd_and_schematron" / name)
    qt_dir = site_packages / "PySide6"
    for name in QT_WEGLASSEN:
        shutil.rmtree(qt_dir / name, ignore_errors=True)
    for muster in QT_WEGLASSEN_MUSTER:
        for datei in qt_dir.glob(muster):
            datei.unlink()
    for ordner in site_packages.rglob("__pycache__"):
        shutil.rmtree(ordner, ignore_errors=True)


def richte_python_ein(python_dir: Path) -> None:
    # Die _pth-Datei legt den Suchpfad vollstaendig fest; ein anderes Python auf dem
    # Rechner oder eine gesetzte PYTHONPATH-Variable kann das Programm so nicht stoeren.
    (python_dir / "python311._pth").write_text(
        "python311.zip\n.\nLib\\site-packages\n..\\app\\src\nimport site\n", encoding="ascii", newline="\r\n"
    )


def kopiere_programm(app_dir: Path) -> None:
    ignorieren = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")
    shutil.copytree(ROOT / "src" / "getraenkeladen_tool", app_dir / "src" / "getraenkeladen_tool", ignore=ignorieren)
    shutil.copytree(ROOT / "assets", app_dir / "assets", ignore=ignorieren)
    shutil.copytree(ROOT / "templates", app_dir / "templates", ignore=ignorieren)
    shutil.copy2(ROOT / "scripts" / "windows" / "start_winklmeier.pyw", app_dir / "start_winklmeier.pyw")
    shutil.copy2(ROOT / "docs" / "Bedienungsanleitung_Getraenke_Winklmeier.pdf", app_dir / "Bedienungsanleitung.pdf")
    # Lesezugang fuer einen privaten Update-Speicher; liegt nur auf dem Bau-Rechner.
    zugang = Path.home() / ".getraenkeladen_release" / "update_zugang.txt"
    if zugang.is_file():
        shutil.copy2(zugang, app_dir / "update_zugang.txt")


def vorkompilieren(*ordner: Path) -> None:
    # Spart beim ersten Start die Wartezeit; .pyc-Dateien von 3.11 gelten fuer alle 3.11.x.
    if not sys.version_info[:2] == (3, 11):
        raise SystemExit("Bitte mit Python 3.11 bauen: Das Setup enthaelt Python 3.11.")
    for pfad in ordner:
        compileall.compile_dir(
            pfad, quiet=2, invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH, workers=0
        )


def pruefe_dlls(stage: Path) -> None:
    """Jede mitgelieferte DLL/.pyd muss ihre Abhaengigkeiten im Paket oder im System finden.

    Ohne Windows-Rechner die wichtigste Pruefung: Fehlt eine DLL, startet das Programm
    dort gar nicht, und hier wuerde es niemand merken.
    """
    dateien = [p for p in stage.rglob("*") if p.suffix.lower() in {".dll", ".pyd", ".exe"}]
    vorhanden = {p.name.lower() for p in dateien}
    fehlend: dict[str, list[str]] = {}
    for datei in dateien:
        bild = pefile.PE(str(datei), fast_load=True)
        if bild.FILE_HEADER.Machine != pefile.MACHINE_TYPE["IMAGE_FILE_MACHINE_AMD64"]:
            raise SystemExit(f"{datei} ist keine 64-Bit-Windows-Datei.")
        bild.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        for eintrag in getattr(bild, "DIRECTORY_ENTRY_IMPORT", []):
            name = eintrag.dll.decode("ascii", "replace").lower()
            if name not in vorhanden and not WINDOWS_SYSTEM_DLLS.match(name):
                fehlend.setdefault(name, []).append(datei.name)
        bild.close()
    if fehlend:
        for name, nutzer in sorted(fehlend.items()):
            print(f"   fehlt: {name} (gebraucht von {', '.join(sorted(nutzer)[:4])})")
        raise SystemExit("Es fehlen DLLs im Paket.")
    print(f"   {len(dateien)} Windows-Dateien geprueft, alle Abhaengigkeiten vorhanden")


def pruefe_aufbau(stage: Path) -> None:
    """Das Programm muss seine Vorlagen und Bilder in der Paketstruktur finden."""
    code = """
from getraenkeladen_tool.services import excel_service, pdf_service
from getraenkeladen_tool.ui import main_window
from getraenkeladen_tool.ui.components.icons import icons_dir
for pfad in (excel_service.TEMPLATE_PATH, pdf_service.LETTERHEAD_PATH, pdf_service.LETTERHEAD_IMAGE_PATH,
             main_window.LOGO_PATH, main_window.CLAIM_PATH, icons_dir() / "pfeil-unten.svg"):
    assert pfad.is_file(), pfad
    assert "stage" in pfad.parts, pfad
"""
    subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        cwd=WORK_DIR,
        env={"PYTHONPATH": str(stage / "app" / "src"), "QT_QPA_PLATFORM": "offscreen"},
    )
    python_dir = stage / "python"
    for name in ("pythonw.exe", "python311.dll", "python311.zip", "vcruntime140.dll", "sqlite3.dll"):
        assert (python_dir / name).is_file(), name
    print("   Vorlagen, Bilder und Python-Dateien liegen, wo das Programm sie sucht")


def pruefe_pfadlaengen(stage: Path) -> None:
    laengster = max((p.relative_to(stage).as_posix() for p in stage.rglob("*")), key=len)
    if len(laengster) > LAENGSTER_PFAD_IM_PAKET:
        raise SystemExit(f"Pfad zu lang fuer Windows ({len(laengster)} Zeichen): {laengster}")
    print(f"   laengster Pfad im Paket: {len(laengster)} Zeichen")


def baue_setup(stage: Path, version: str) -> Path:
    makensis = shutil.which("makensis")
    if makensis is None:
        raise SystemExit("makensis fehlt. Mac: brew install makensis")
    DIST_DIR.mkdir(exist_ok=True)
    ausgabe = DIST_DIR / f"Getraenke_Winklmeier_Setup_{version}.exe"
    schritt("Packe Setup (LZMA, dauert einige Minuten)")
    subprocess.run(
        [
            makensis, "-V2",
            f"-DSTAGE_DIR={stage}",
            f"-DOUT_FILE={ausgabe}",
            f"-DAPP_VERSION={version}",
            f"-DICON_FILE={ROOT / 'assets' / 'app-icon.ico'}",
            str(ROOT / "scripts" / "windows" / "setup.nsi"),
        ],
        check=True,
        # makensis liest das Skript ueber die Spracheinstellung; ohne UTF-8 scheitert es am "ä".
        env={**os.environ, "LC_ALL": "en_US.UTF-8"},
    )  # fmt: skip
    return ausgabe


def main() -> int:
    version = projekt_version()
    python_zip = lade_python(WORK_DIR / "cache")

    schritt("Stelle Programmordner zusammen")
    shutil.rmtree(STAGE_DIR, ignore_errors=True)
    python_dir = STAGE_DIR / "python"
    with zipfile.ZipFile(python_zip) as archiv:
        archiv.extractall(python_dir)
    richte_python_ein(python_dir)

    site_packages = python_dir / "Lib" / "site-packages"
    pakete = laufzeit_pakete()
    print("   " + ", ".join(pakete))
    installiere_pakete(site_packages, pakete)
    entferne_unnoetiges(site_packages)
    kopiere_programm(STAGE_DIR / "app")

    schritt("Pruefe Paket")
    pruefe_aufbau(STAGE_DIR)
    pruefe_dlls(STAGE_DIR)
    # Die Pruefung hat Mac-.pyc erzeugt; vorkompilieren schreibt sie gleich passend neu.
    for cache in (STAGE_DIR / "app" / "src").rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    vorkompilieren(site_packages, STAGE_DIR / "app" / "src")
    pruefe_pfadlaengen(STAGE_DIR)

    ausgabe = baue_setup(STAGE_DIR, version)
    groesse = ausgabe.stat().st_size / 1_000_000
    schritt(f"Fertig: {ausgabe} ({groesse:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
