"""Demo-Daten: einen Monat Arbeit (November 2026) in die Programm-Datenbank schreiben.

Aufruf (Programm vorher schliessen):

    PYTHONPATH=src python scripts/demo_monat_anlegen.py

- nimmt dieselbe Datenbank wie das Programm (lokal oder NAS laut Arbeitsplatz),
- sichert sie vorher als ``getraenkeladen.vor-demo-<Zeit>.db`` daneben,
- legt Belege im Ablageordner unter ``Kunden/<Name>`` ab,
- laeuft nur auf einer Datenbank ohne Belege.

Zurueck zum Stand davor: Programm schliessen und die Sicherung zurueckkopieren.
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
from getraenkeladen_tool.services.demo_monat_service import demo_monat_anlegen
from getraenkeladen_tool.services.settings_service import ensure_storage_root

PROJEKT = Path(__file__).resolve().parents[1]


def main() -> int:
    base_dir = Path.home() / ".getraenkeladen_tool"
    config = AppConfig(base_dir=base_dir, data_dir=lade_arbeitsplatz(base_dir).datenordner)
    bootstrap_database(config)
    sicherung = config.database_path.with_name(f"getraenkeladen.vor-demo-{datetime.now():%Y%m%d-%H%M%S}.db")
    shutil.copy2(config.database_path, sicherung)
    print(f"Sicherung: {sicherung}")

    session = create_session_factory(config)()
    try:
        ablage = ensure_storage_root(session, PROJEKT)
        os.chdir(ablage)
        print(f"Ablageordner: {ablage}")
        ergebnis = demo_monat_anlegen(session, artikelliste=PROJEKT / "Input" / "Artikel Liste Preise.xlsx")
    except ValueError as error:
        print(f"Abgebrochen: {error}")
        return 1
    finally:
        session.close()
    print(
        f"Angelegt: {ergebnis.kunden} Kunden, {ergebnis.artikel} Artikel, {ergebnis.bestellungen} Bestellungen, "
        f"{ergebnis.lieferscheine} Lieferscheine, {ergebnis.rechnungen} Rechnungen, {ergebnis.gutschriften} Gutschrift, "
        f"{ergebnis.zahlungen} Zahlungen, {ergebnis.offene_posten} offene Posten."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
