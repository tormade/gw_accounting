"""Programmprotokoll und globaler Fehlerfaenger.

Dolibarr schreibt mit ``dol_syslog`` an allen wichtigen Stellen mit, Odoo
protokolliert jede Loeschung eines Belegs. Bisher verschwand hier ein
unbehandelter Fehler im gepackten Windows-Programm (ohne Konsole) spurlos.

Ins Protokoll gehoeren Vorgaenge und Belegnummern, keine Kundenadressen.
"""

from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable
import logging
import sys
import threading

from .fehlertexte import verstaendlicher_datenbankfehler

LOGGER_NAME = "getraenkeladen_tool"
LOG_FILE_NAME = "programm.log"
_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

logger = logging.getLogger(LOGGER_NAME)


def configure_logging(log_dir: Path) -> Path:
    """Rotierende Protokolldatei (5 x 1 MB) im Datenordner einrichten."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / LOG_FILE_NAME
    for handler in list(logger.handlers):
        if getattr(handler, "_programm_log", False):
            logger.removeHandler(handler)
            handler.close()
    handler = RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter(_FORMAT))
    handler._programm_log = True  # eigene Handler beim erneuten Einrichten wiederfinden
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return log_file


def current_log_file() -> Path | None:
    for handler in logger.handlers:
        if getattr(handler, "_programm_log", False):
            return Path(handler.baseFilename)
    return None


def install_exception_hook(show_message: Callable[[str], None]) -> None:
    """Unbehandelte Fehler protokollieren und verstaendlich melden statt still verlieren."""

    def handle(exc_type, exc_value, exc_traceback) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        logger.error("Unbehandelter Fehler", exc_info=(exc_type, exc_value, exc_traceback))
        log_file = current_log_file()
        message = verstaendlicher_datenbankfehler(exc_value) or (
            "Es ist ein unerwarteter Fehler aufgetreten. Die letzte Aktion wurde möglicherweise nicht ausgeführt."
        )
        if log_file is not None:
            message += f"\n\nDas Protokoll liegt hier: {log_file}"
        try:
            show_message(message)
        except Exception:  # noqa: BLE001 - die Meldung selbst darf nie zum zweiten Fehler werden
            logger.exception("Fehlermeldung konnte nicht angezeigt werden")

    def handle_thread(args) -> None:
        logger.error(
            "Unbehandelter Fehler im Hintergrund",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = handle
    threading.excepthook = handle_thread
