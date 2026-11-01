"""Startdatei des installierten Programms (Verknuepfung -> pythonw.exe -> diese Datei).

pythonw.exe hat keine Konsole. Scheitert der Start, bevor das Programm sein eigenes
Protokoll einrichtet, gaebe es sonst keinerlei Meldung.
"""

import ctypes
from pathlib import Path
import sys
import traceback


def melde_startfehler() -> None:
    protokoll = Path.home() / ".getraenkeladen_tool" / "startfehler.log"
    try:
        protokoll.parent.mkdir(parents=True, exist_ok=True)
        with protokoll.open("a", encoding="utf-8") as datei:
            datei.write(traceback.format_exc() + "\n")
        hinweis = f"Die Einzelheiten stehen in:\n{protokoll}"
    except OSError:
        hinweis = traceback.format_exc()
    text = f"Das Programm konnte nicht gestartet werden.\n\n{hinweis}"
    ctypes.windll.user32.MessageBoxW(None, text, "Getränke Winklmeier", 0x10)


try:
    from getraenkeladen_tool.app import main

    code = main()
except Exception:
    melde_startfehler()
    code = 1
sys.exit(code)
