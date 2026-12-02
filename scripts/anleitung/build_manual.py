"""Bedienungsanleitung neu bauen: Demo-Daten -> Bildschirmfotos -> PDF.

Aufruf aus dem Projektordner:
    .venv/bin/python scripts/anleitung/build_manual.py
    .venv/bin/python scripts/anleitung/build_manual.py --nur-pdf   (nur Text geaendert)

Ergebnis: docs/Bedienungsanleitung_Getraenke_Winklmeier.pdf
Zwischenstaende (Demo-Datenbank, Bilder) liegen unter tmp/anleitung/.
Die echte Datenbank wird nicht geoeffnet.
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / "tmp" / "anleitung"
DEFAULT_TARGET = ROOT / "docs" / "Bedienungsanleitung_Getraenke_Winklmeier.pdf"


def run(script: str, *args: Path) -> None:
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    # Doppelte Aufloesung, damit die Bilder auch gedruckt scharf sind.
    env["QT_SCALE_FACTOR"] = "2"
    env["PYTHONPATH"] = str(ROOT / "src")
    print(f"--> {script}")
    subprocess.run([sys.executable, str(HERE / script), *map(str, args)], cwd=ROOT, env=env, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Bedienungsanleitung als PDF neu bauen.")
    parser.add_argument("--nur-pdf", action="store_true",
                        help="Bilder aus dem letzten Lauf wiederverwenden, nur die PDF neu setzen.")
    parser.add_argument("--ziel", type=Path, default=DEFAULT_TARGET, help="Pfad der fertigen PDF.")
    options = parser.parse_args()

    images = WORK / "img"
    if options.nur_pdf:
        if not (images / "meta.json").exists():
            print("Noch keine Bilder vorhanden - bitte einmal ohne --nur-pdf bauen.")
            return 1
    else:
        WORK.mkdir(parents=True, exist_ok=True)
        run("seed_demo.py", WORK / "demo")
        run("take_screenshots.py", WORK / "demo", images)
    run("render_pdf.py", WORK, options.ziel.resolve())
    print(f"Fertig: {options.ziel.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
