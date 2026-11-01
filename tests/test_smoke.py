import sys
import pytest
from getraenkeladen_tool.app import configure_qt_plugin_path, create_app, create_runtime


class FakeApplication:
    _instance = None

    def __init__(self, _args):
        self._application_name = ""
        self._style = ""
        self._palette = None
        self._stylesheet = ""
        FakeApplication._instance = self

    @classmethod
    def instance(cls):
        return cls._instance

    def setApplicationName(self, name):
        self._application_name = name

    def setStyleSheet(self, _stylesheet):
        self._stylesheet = _stylesheet

    def setStyle(self, style):
        self._style = style

    def setPalette(self, palette):
        self._palette = palette

    def setWindowIcon(self, icon):
        self._icon = icon

    def applicationName(self):
        return self._application_name


def test_create_app_returns_qapplication(monkeypatch):
    monkeypatch.setattr("getraenkeladen_tool.app.QApplication", FakeApplication)

    app = create_app()

    assert app.applicationName() == "Getraenkeladen Tool"
    assert app._style == "Fusion"
    assert app._palette is not None
    assert app._stylesheet


@pytest.mark.skipif(sys.platform != "darwin", reason="Prueft das Qt-Plugin von macOS.")
def test_configure_qt_plugin_path_sets_existing_pyside_plugin_root(monkeypatch):
    monkeypatch.delenv("QT_QPA_PLATFORM_PLUGIN_PATH", raising=False)
    monkeypatch.delenv("QT_PLUGIN_PATH", raising=False)

    plugin_path = configure_qt_plugin_path()

    assert plugin_path is not None
    assert plugin_path.exists()
    assert plugin_path.name == "plugins"
    assert (plugin_path / "platforms" / "libqcocoa.dylib").exists()


def test_create_runtime_bootstraps_local_database(tmp_path):
    runtime = create_runtime(base_dir=tmp_path)

    assert runtime.config.database_path.exists()
    assert runtime.session_factory is not None


def test_second_start_on_the_same_data_is_refused(tmp_path):
    # Gesamtpruefung F8: zweimal Doppelklick = zwei Fenster auf derselben Datenbank.
    from getraenkeladen_tool.app import acquire_single_instance_lock

    first = acquire_single_instance_lock(tmp_path)
    assert first is not None
    assert acquire_single_instance_lock(tmp_path) is None
    first.unlock()
    again = acquire_single_instance_lock(tmp_path)
    assert again is not None
    again.unlock()
