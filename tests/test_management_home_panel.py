def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_database_reset_tile_is_visually_marked_as_critical():
    # Bedienbarkeits-Audit 2026-09-02, Punkt B.5: die einzige Kachel mit
    # unwiderruflichem Loeschen dahinter muss sich schon auf der
    # Verwaltung-Startseite von den harmlosen Pflegeaufgaben abheben.
    _app()
    from getraenkeladen_tool.ui.management_home_panel import ManagementHomePanel

    panel = ManagementHomePanel()
    from PySide6.QtWidgets import QPushButton

    buttons = {button.property("routeId"): button for button in panel.findChildren(QPushButton)}

    assert buttons["Datenbank"].property("tone") == "critical"
    for route_id, button in buttons.items():
        if route_id != "Datenbank":
            assert button.property("tone") != "critical"
