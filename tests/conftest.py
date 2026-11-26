from collections.abc import Iterator
import os
import sys

import pytest

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import bootstrap_database, create_session_factory


def pytest_collection_modifyitems(config, items) -> None:
    """Tests, die den Stil des ganzen Programms wechseln, laufen zuerst.

    Ein Stilwechsel gestaltet jedes noch lebende Fenster neu. Spaet im Lauf liegen die
    Fenster von rund 800 Tests herum; auf Windows dauerte ein Wechsel dann Minuten und
    der Lauf brach an der Zeitgrenze ab (Windows-Lauf 44923966634, 2026-11-21).
    """
    items.sort(key=lambda item: item.get_closest_marker("stilwechsel") is None)


# Pixelbreiten nur messen, wo sie stimmen: Auf Windows zeichnet "offscreen" die Schrift
# rund 1,7-mal breiter als der echte Bildschirm (Messung 2026-11-21, Lauf 44929758912:
# Fussleiste 906 statt 487 Punkte). Dort prueft windows-oberflaeche.yml auf dem echten Bildschirm.
breiten_nur_mit_echter_schrift = pytest.mark.skipif(
    sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") == "offscreen",
    reason="offscreen auf Windows misst Schrift zu breit; echte Pruefung: windows-oberflaeche.yml",
)


@pytest.fixture
def session(tmp_path) -> Iterator:
    config = AppConfig(base_dir=tmp_path)
    bootstrap_database(config)
    session_factory = create_session_factory(config)
    db_session = session_factory()
    try:
        yield db_session
    finally:
        db_session.close()
