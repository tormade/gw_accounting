"""Datei/Ordner im System-Dateimanager oeffnen.

``QDesktopServices.openUrl`` kann bei einem aus einer virtuellen Umgebung
gestarteten, nicht als eigenes ``.app``-Bundle verpackten Python-Prozess auf
macOS lautlos fehlschlagen: Es liefert ``True`` zurueck (oder scheitert ohne
erkennbaren Fehler), ohne dass sich ein Finder-Fenster oeffnet. Das betrifft
genau die Entwicklungs- und aktuelle Auslieferungsart dieser App (gestartet
per ``python -m getraenkeladen_tool``), nicht nur einzelne Kunden oder Dateien.

Deshalb wird zuerst das native Betriebssystem-Kommando versucht (``open`` auf
macOS, ``os.startfile`` auf Windows, ``xdg-open`` auf Linux) und erst wenn das
fehlschlaegt auf Qt zurueckgefallen.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices


def open_in_file_manager(path: Path) -> bool:
    """Oeffnet ``path`` im System-Dateimanager. Gibt True bei Erfolg zurueck."""
    try:
        if sys.platform == "darwin":
            return subprocess.run(["open", str(path)], check=False).returncode == 0
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # type: ignore[attr-defined]
            return True
        return subprocess.run(["xdg-open", str(path)], check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        pass
    return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))))
