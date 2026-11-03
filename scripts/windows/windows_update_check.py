"""Windows-Test des Update-Wegs: echtes Release aus privatem Repo laden, pruefen, Setup starten.

Laeuft mit dem mitgelieferten Python. Zugang und Testschluessel kommen aus der Umgebung.
"""

import os
from pathlib import Path
import shutil
import sys
import tempfile

from getraenkeladen_tool import __version__
from getraenkeladen_tool.vorgaenge import programm_update as update


def main() -> int:
    quelle = update.UpdateQuelle(
        os.environ["UPDATE_TEST_REPO"], os.environ["UPDATE_TEST_SCHLUESSEL"], token=os.environ["GH_TOKEN"]
    )
    fehler = 0

    def pruefe(name: str, ok: bool, detail: object = "") -> None:
        nonlocal fehler
        fehler += 0 if ok else 1
        print(f"{'ok    ' if ok else 'FEHLER'} {name} {detail}", flush=True)

    pruefe("Installation erkannt", update.ist_windows_installation())
    pruefe("Netz mit Windows-Zertifikaten", update.suche_update("99999.0.0", quelle) is None)
    angebot = update.suche_update(__version__, quelle)
    pruefe("Neue Version gefunden", angebot is not None, angebot and angebot.version)
    ordner = Path(tempfile.mkdtemp())
    setup = update.lade_update(angebot, ordner, quelle)
    pruefe("Setup geladen und Signatur gueltig", setup.is_file(), setup.stat().st_size)

    signatur_datei = ordner / "probe.sig"
    update.lade_datei(update.ReleaseDatei("sig", angebot.signatur_url, 0), signatur_datei, quelle.token)
    veraendert = ordner / "veraendert.exe"
    shutil.copy2(setup, veraendert)
    with veraendert.open("ab") as datei:
        datei.write(b"x")
    try:
        update.pruefe_signatur(veraendert, angebot.version, signatur_datei.read_bytes(), quelle.oeffentlicher_schluessel)
        pruefe("Veraendertes Setup abgelehnt", False)
    except update.UpdateFehler:
        pruefe("Veraendertes Setup abgelehnt", True)

    if fehler == 0:
        update.starte_setup(setup)
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
