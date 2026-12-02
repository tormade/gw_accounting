"""Demo-Daten: ein Geschaeftsjahr (2.1. bis 2.12.2026) in die Programm-Datenbank schreiben.

Aufruf (Programm vorher schliessen):

    PYTHONPATH=src python scripts/demo_monat_anlegen.py          # nur in leere Datenbank
    PYTHONPATH=src python scripts/demo_monat_anlegen.py --neu    # alte Demo ersetzen

- nimmt dieselbe Datenbank wie das Programm (lokal oder NAS laut Arbeitsplatz),
- sichert sie vorher als ``getraenkeladen.vor-demo-<Zeit>.db`` daneben,
- ``--neu``: entfernt vorher die alte Demo (nur wenn ausschliesslich Demo-Kunden in der
  Datenbank stehen) und verschiebt deren Kundenordner nach ``demo-dateien-<Zeit>``
  neben der Datenbank - nichts wird endgueltig geloescht,
- legt Belege im Ablageordner unter ``Kunden/<Name>`` ab.

Zurueck zum Stand davor: Programm schliessen, Sicherung zurueckkopieren und die
verschobenen Kundenordner zurueckschieben.
"""

from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import bootstrap_database, create_session_factory
from getraenkeladen_tool.services.arbeitsplatz_service import lade_arbeitsplatz
from getraenkeladen_tool.services.demo_monat_service import demo_daten_entfernen, demo_geschaeftsjahr_anlegen
from getraenkeladen_tool.services.settings_service import ensure_storage_root

PROJEKT = Path(__file__).resolve().parents[1]


def main(argv: list[str]) -> int:
    neu = "--neu" in argv
    zeit = f"{datetime.now():%Y%m%d-%H%M%S}"
    base_dir = Path.home() / ".getraenkeladen_tool"
    config = AppConfig(base_dir=base_dir, data_dir=lade_arbeitsplatz(base_dir).datenordner)
    bootstrap_database(config)
    sicherung = config.database_path.with_name(f"getraenkeladen.vor-demo-{zeit}.db")
    shutil.copy2(config.database_path, sicherung)
    print(f"Sicherung: {sicherung}")

    session = create_session_factory(config)()
    try:
        ablage = ensure_storage_root(session, PROJEKT)
        os.chdir(ablage)
        print(f"Ablageordner: {ablage}")
        if neu:
            entfernt = demo_daten_entfernen(session)
            ziel = config.database_path.parent / f"demo-dateien-{zeit}"
            for ordner in entfernt.ordner:
                quelle = Path(ordner) if Path(ordner).is_absolute() else ablage / ordner
                if quelle.is_dir():
                    ziel.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(quelle), str(ziel / quelle.name))
            print(
                f"Alte Demo entfernt: {entfernt.kunden} Kunden, {entfernt.bestellungen} Bestellungen, "
                f"{entfernt.belege} Belege; Kundenordner verschoben nach {ziel}"
            )
        ergebnis = demo_geschaeftsjahr_anlegen(session, artikelliste=PROJEKT / "Input" / "Artikel Liste Preise.xlsx")
    except ValueError as error:
        print(f"Abgebrochen: {error}")
        return 1
    finally:
        session.close()
    print(
        f"Angelegt: {ergebnis.kunden} Kunden (+1 archiviert), {ergebnis.artikel} Artikel, "
        f"{ergebnis.bestellungen} Bestellungen, {ergebnis.lieferscheine} Lieferscheine, "
        f"{ergebnis.rechnungen} Rechnungen, {ergebnis.gutschriften} Gutschrift, "
        f"{ergebnis.zahlungen} Zahlungen, {ergebnis.offene_posten} offene Posten."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
