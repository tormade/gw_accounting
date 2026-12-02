from dataclasses import dataclass
import logging
import os
from pathlib import Path
import sys

from PySide6.QtCore import QCoreApplication, QLocale, QLockFile, QTimer, QTranslator
from PySide6.QtCore import QLibraryInfo
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QMessageBox

from .config import AppConfig
from .db import bootstrap_database, create_session_factory
from .services.log_service import configure_logging, install_exception_hook
from .services.settings_service import ensure_storage_root
from .ui.main_window import MainWindow
from .ui.components.icons import app_icon
from .ui.theme import APP_STYLESHEET

# Erst suchen, wenn das Fenster steht.
UPDATE_SUCHE_NACH_MS = 5000


@dataclass(slots=True)
class AppRuntime:
    config: AppConfig
    session_factory: object
    hinweise: tuple[str, ...] = ()


def create_runtime(base_dir: Path | None = None, data_dir: Path | None = None) -> AppRuntime:
    config = AppConfig(base_dir=base_dir or Path.home() / ".getraenkeladen_tool", data_dir=data_dir)
    bericht = bootstrap_database(config)
    return AppRuntime(config=config, session_factory=create_session_factory(config), hinweise=tuple(bericht.hinweise))


def _ist_belegt(error: Exception) -> bool:
    text = str(error).lower()
    return "database is locked" in text or "database is busy" in text


def start_runtime(base_dir: Path) -> AppRuntime | None:
    """Datenbank oeffnen - lokal oder gemeinsam auf der NAS (laut Arbeitsplatz-Einstellung).

    Ist die gemeinsame Datenbank nicht erreichbar oder neuer als dieses Programm,
    fragt ein Dialog nach (erneut versuchen, anderen Ordner, aktualisieren). Ohne
    passende Datenbank startet das Programm nicht: ``None``.
    """
    from sqlalchemy.exc import OperationalError as SqlAlchemyOperationalError
    import sqlite3

    from .db import DatenbankNichtErreichbar, DatenbankZuNeu
    from .services.arbeitsplatz_service import MehrplatzFehler, lade_arbeitsplatz, mit_nas_verbinden
    from .ui import mehrplatz_dialoge as dialoge
    from .vorgaenge.programm_update import starte_setup

    while True:
        try:
            arbeitsplatz = lade_arbeitsplatz(base_dir)
            return create_runtime(base_dir, arbeitsplatz.datenordner)
        except MehrplatzFehler as error:
            QMessageBox.critical(None, "Getränke Winklmeier", str(error))
            return None
        except DatenbankNichtErreichbar as error:
            antwort = dialoge.frage_nicht_erreichbar(error.path, error.detail)
            if antwort == dialoge.ANDERER_ORDNER:
                ordner = dialoge.waehle_datenordner(error.path.parent)
                if ordner is not None:
                    try:
                        mit_nas_verbinden(base_dir, ordner)
                    except MehrplatzFehler as problem:
                        QMessageBox.warning(None, "Ordner passt nicht", str(problem))
            elif antwort != dialoge.ERNEUT:
                return None
        except DatenbankZuNeu as error:
            dialoge.zeige_zu_alt(error, starte_setup)
            return None
        except (sqlite3.OperationalError, SqlAlchemyOperationalError) as error:
            if not _ist_belegt(error):
                raise
            if dialoge.frage_belegt(str(error)) != dialoge.ERNEUT:
                return None


def acquire_single_instance_lock(base_dir: Path) -> QLockFile | None:
    """Sperre gegen einen zweiten Start auf denselben Daten.

    Zwei Fenster auf einer Datenbank halten unterschiedliche Staende und koennen
    sich beim Speichern gegenseitig ueberschreiben. Eine verwaiste Sperre nach einem
    Absturz erkennt QLockFile selbst (Prozess existiert nicht mehr).
    """
    base_dir.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(base_dir / "programm.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        return None
    return lock


def activate_storage_root(session_factory) -> Path | None:
    """Arbeitsordner festschreiben und dorthin wechseln.

    Kundenordner und Belege sind als relative Pfade ("Kunden/<Name>/...")
    gespeichert. Bisher hingen sie deshalb vom Startordner ab - per Verknuepfung
    gestartet, landeten Dateien woanders. Beim ersten Start wird der bisherige
    Startordner als Ablageordner gespeichert, danach gilt immer dieser Ordner
    (einstellbar unter Verwaltung -> Einstellungen).
    """
    session = session_factory()
    try:
        root = ensure_storage_root(session, Path.cwd())
    finally:
        session.close()
    if root.is_dir():
        os.chdir(root)
        return root
    return None


def configure_qt_plugin_path() -> Path | None:
    os.environ.pop("QT_QPA_PLATFORM_PLUGIN_PATH", None)
    configured_path = os.environ.get("QT_PLUGIN_PATH")
    if configured_path and Path(configured_path).exists():
        QCoreApplication.addLibraryPath(str(Path(configured_path)))
        return Path(configured_path)

    plugin_path = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))
    if (plugin_path / "platforms" / "libqcocoa.dylib").exists():
        os.environ["QT_PLUGIN_PATH"] = str(plugin_path)
        QCoreApplication.addLibraryPath(str(plugin_path))
        return plugin_path
    return None


def apply_light_palette(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#f5f5f7"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#1d1d1f"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#fbfbfd"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#1d1d1f"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#1d1d1f"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#d9ebff"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#1d1d1f"))
    # Verknuepfungen auf Karten (Kunde, Bestellung, Dateien) in ruhigem Dunkelblau
    # statt Qt-Standardblau.
    palette.setColor(QPalette.ColorRole.Link, QColor("#1f4e8c"))
    palette.setColor(QPalette.ColorRole.LinkVisited, QColor("#1f4e8c"))
    app.setPalette(palette)


def install_german_translation(app: QApplication) -> None:
    """Qt-eigene Texte deutsch ("Ja/Nein", "Abbrechen", Dateidialog) statt "Yes/No".

    Bedienbarkeits-Test 2026-10-17, Befund A3: Rueckfragen zeigten englische Knoepfe.
    """
    if getattr(app, "_german_translator", None) is not None:
        return
    QLocale.setDefault(QLocale(QLocale.Language.German, QLocale.Country.Germany))
    install = getattr(app, "installTranslator", None)
    if install is None:
        return
    translator = QTranslator()
    translations = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load("qtbase_de", translations):
        install(translator)
        app._german_translator = translator  # Referenz halten, sonst raeumt Python sie weg


def set_windows_app_id() -> None:
    """Eigenes Symbol in der Taskleiste; ohne Kennung zeigt Windows das von Python."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Winklmeier.GetraenkeladenTool")


def create_app() -> QApplication:
    configure_qt_plugin_path()
    set_windows_app_id()
    app = QApplication.instance() or QApplication([])
    install_german_translation(app)
    app.setApplicationName("Getraenkeladen Tool")
    apply_light_palette(app)
    app.setStyleSheet(APP_STYLESHEET)
    app.setWindowIcon(app_icon())
    return app


def create_main_window() -> MainWindow:
    create_app()
    runtime = create_runtime()
    return MainWindow(session_factory=runtime.session_factory, config=runtime.config)


def main() -> int:
    app = create_app()
    base_dir = Path.home() / ".getraenkeladen_tool"
    instance_lock = acquire_single_instance_lock(base_dir)
    if instance_lock is None:
        QMessageBox.information(
            None,
            "Getränke Winklmeier",
            "Das Programm ist bereits geöffnet. Bitte das vorhandene Fenster verwenden.",
        )
        return 0
    # Protokoll zuerst (liegt immer auf diesem PC), damit auch Startprobleme mit der NAS drinstehen.
    log_file = configure_logging(AppConfig(base_dir=base_dir).log_dir)
    logging.getLogger("getraenkeladen_tool").info("Programmstart, Protokoll: %s", log_file)
    runtime = start_runtime(base_dir)
    if runtime is None:
        return 0
    if runtime.config.shared:
        logging.getLogger("getraenkeladen_tool").info("Gemeinsame Datenbank: %s", runtime.config.database_path)
    storage_root = activate_storage_root(runtime.session_factory)
    window = MainWindow(session_factory=runtime.session_factory, config=runtime.config)
    install_exception_hook(
        lambda message: QMessageBox.critical(window, "Fehler", message)
    )
    if window.start_maximized:
        window.showMaximized()
    else:
        window.show()
    if storage_root is None:
        QTimer.singleShot(
            0,
            lambda: window.message_bar.show_message(
                "Ablageordner nicht erreichbar - bitte unter Verwaltung → Einstellungen prüfen.", "warning"
            ),
        )
    for hinweis in runtime.hinweise:
        QTimer.singleShot(0, lambda text=hinweis: window.message_bar.show_message(text, "error"))
    window.instance_lock = instance_lock  # Sperre lebt so lange wie das Fenster
    QTimer.singleShot(UPDATE_SUCHE_NACH_MS, window.program_settings_panel.update_bereich.suche_beim_start)
    QTimer.singleShot(0, window.raise_)
    QTimer.singleShot(0, window.activateWindow)
    return app.exec()
