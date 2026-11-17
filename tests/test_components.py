"""Design-System-Bausteine (Plan Q1)."""

import os

import pytest


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_euro_and_date_formatting():
    from getraenkeladen_tool.ui.components.format import datum, euro

    assert euro(123456) == "1.234,56 €"
    assert euro(-4790) == "−47,90 €"
    assert euro(5) == "0,05 €"
    assert euro(None) == "–"
    assert datum("2026-07-02") == "02.07.2026"
    assert datum("") == "–"


def test_sort_keys_order_amounts_and_dates_numerically():
    from getraenkeladen_tool.ui.components.data_table import sort_key

    assert sort_key("9,00 EUR") < sort_key("10,00 EUR")
    assert sort_key("9,00 €") < sort_key("1.234,56 €")
    assert sort_key("−5,00 €") < sort_key("1,00 €")
    assert sort_key("31.12.2025") < sort_key("01.01.2026")
    assert sort_key("9") < sort_key("10")
    assert sort_key("apfel") < sort_key("Birne")
    assert sort_key("Zitrone") < sort_key("–")  # Leeres ans Ende


def test_data_table_sorts_rows_and_keeps_row_maps_and_hidden_rows():
    _app()
    from PySide6.QtWidgets import QTableWidgetItem

    from getraenkeladen_tool.ui.components.data_table import DataTable

    table = DataTable(0, 2)
    ids_by_row = {}
    table.bind_row_map(ids_by_row)
    rows = [("Cola", "10,00 EUR"), ("Apfel", "9,00 EUR"), ("Bier", "1.200,00 EUR")]
    table.setRowCount(len(rows))
    for row, (name, amount) in enumerate(rows):
        ids_by_row[row] = name.lower()
        table.setItem(row, 0, QTableWidgetItem(name))
        table.setItem(row, 1, QTableWidgetItem(amount))
    table.setRowHidden(0, True)  # Cola ausgeblendet

    table.sort_by(1)

    assert [table.item(r, 0).text() for r in range(3)] == ["Apfel", "Cola", "Bier"]
    assert ids_by_row == {0: "apfel", 1: "cola", 2: "bier"}
    assert [table.isRowHidden(r) for r in range(3)] == [False, True, False]
    assert table.verticalHeader().isVisible() is False
    assert table.item(0, 1).textAlignment() & 0x0002  # rechtsbuendig


def test_data_table_footer_counts_visible_rows_and_sums():
    _app()
    from PySide6.QtWidgets import QLabel, QTableWidgetItem

    from getraenkeladen_tool.ui.components.data_table import DataTable

    table = DataTable(0, 2)
    footer = QLabel()
    table.attach_footer(footer, ("Rechnung", "Rechnungen"), sum_column=1, sum_title="Offen")
    table.setRowCount(2)
    table.setItem(0, 0, QTableWidgetItem("A"))
    table.setItem(0, 1, QTableWidgetItem("10,00 EUR"))
    table.setItem(1, 0, QTableWidgetItem("B"))
    table.setItem(1, 1, QTableWidgetItem("2,50 €"))
    table.refresh_footer()
    assert footer.text() == "2 Rechnungen  ·  Offen: 12,50 €"
    table.setRowHidden(1, True)
    table.refresh_footer()
    assert footer.text() == "1 Rechnung  ·  Offen: 10,00 €"


def test_enter_opens_like_double_click():
    _app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QTableWidgetItem

    from getraenkeladen_tool.ui.components.data_table import DataTable

    table = DataTable(1, 1)
    table.setItem(0, 0, QTableWidgetItem("RE-1"))
    table.setCurrentCell(0, 0)
    opened = []
    table.itemDoubleClicked.connect(lambda item: opened.append(item.text()))
    QTest.keyClick(table, Qt.Key.Key_Return)
    assert opened == ["RE-1"]


def test_status_tones():
    from getraenkeladen_tool.ui.components.data_table import status_tone

    assert status_tone("Überfällig") == "kritisch"
    assert status_tone("Bezahlt") == "erledigt"
    assert status_tone("Geliefert") == "offen"
    assert status_tone("Bestellt") == "neutral"
    assert status_tone("Storniert") == "storniert"
    assert status_tone("irgendwas") is None


def test_message_bar_hides_success_after_timeout_but_keeps_errors():
    _app()
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QMainWindow, QWidget

    from getraenkeladen_tool.ui.components import message_bar
    from getraenkeladen_tool.ui.components.message_bar import MessageBar, notify

    window = QMainWindow()
    window.message_bar = MessageBar(window)
    child = QWidget(window)
    original_hide_ms = message_bar.AUTO_HIDE_MS
    message_bar.AUTO_HIDE_MS = 50
    try:
        assert notify(child, "Gespeichert", "ok") is True
        assert window.message_bar.isVisibleTo(window)
        QTest.qWait(150)
        assert not window.message_bar.isVisibleTo(window)
        notify(child, "Fehler", "error")
        QTest.qWait(150)
        assert window.message_bar.isVisibleTo(window)
        assert window.message_bar.text_label.text() == "Fehler"
    finally:
        message_bar.AUTO_HIDE_MS = original_hide_ms
    assert notify(QWidget(), "ohne Hauptfenster") is False


def test_refused_action_stays_visible_with_reason():
    _app()
    from getraenkeladen_tool.ui.components.action_bar import ActionBar

    bar = ActionBar()
    bar.add_action("delete", "Stornieren", role="danger")
    bar.add_action("edit", "Ändern", role="primary")
    bar.show()
    bar.set_allowed("edit", False, "Bereits berechnet.")

    edit = bar.button("edit")
    assert edit.isVisible() and not edit.isEnabled()
    assert edit.toolTip() == "Bereits berechnet."
    # Destruktive Aktion bleibt am Ende
    layout = bar.layout()
    widgets = [layout.itemAt(i).widget() for i in range(layout.count()) if layout.itemAt(i).widget()]
    assert widgets[-1] is bar.button("delete")
    with pytest.raises(ValueError):
        bar.add_action("x", "X", role="seltsam")


def test_banner_navigation_and_field_grid():
    _app()
    from getraenkeladen_tool.ui.components.banner import ObjectBanner
    from getraenkeladen_tool.ui.components.field_grid import FieldGrid

    banner = ObjectBanner("rechnung", "Rechnungen")
    banner.set_object("RE-1", "Cafe Nord", "Bezahlt", "erledigt")
    banner.set_navigation(0, 3)
    assert banner.position_label.text() == "1 von 3"
    assert banner.previous_button.isEnabled() is False
    assert banner.next_button.isEnabled() is True

    grid = FieldGrid()
    grid.set_rows([("Kunde", "Cafe Nord"), ("Zahlart", "", "left", "warning")])
    assert grid.value("Kunde") == "Cafe Nord"
    assert grid.value("Zahlart") == "–"


def test_all_icons_load():
    _app()
    from getraenkeladen_tool.ui.components.icons import icons_dir, pixmap

    names = [path.stem for path in icons_dir().glob("*.svg")]
    assert "rechnung" in names and "warnung" in names
    for name in names:
        assert not pixmap(name, 16).isNull(), name


def test_busy_indicator_starts_and_stops():
    _app()
    from getraenkeladen_tool.ui.components.busy import BusyIndicator

    busy = BusyIndicator()
    busy.start()
    assert busy.running
    busy.stop()
    assert not busy.running and not busy.isVisible()


def test_search_enter_opens_single_hit_directly():
    _app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit, QTableWidgetItem

    from getraenkeladen_tool.ui.components.data_table import DataTable, connect_search_enter

    table = DataTable(2, 1)
    table.setItem(0, 0, QTableWidgetItem("Cafe Nord"))
    table.setItem(1, 0, QTableWidgetItem("Metzgerei Karl"))
    field = QLineEdit()
    opened = []
    connect_search_enter(field, table, lambda: opened.append(table.currentRow()))

    table.setRowHidden(0, True)
    QTest.keyClick(field, Qt.Key.Key_Return)
    assert opened == [1]

    table.setRowHidden(0, False)
    QTest.keyClick(field, Qt.Key.Key_Return)
    assert opened == [1]  # mehrere Treffer: nur markieren, nicht oeffnen
    assert table.currentRow() == 0


def test_sort_is_reapplied_after_refill():
    _app()
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QTableWidgetItem

    from getraenkeladen_tool.ui.components.data_table import DataTable

    table = DataTable(0, 1)

    def fill(values):
        table.setRowCount(len(values))
        for row, value in enumerate(values):
            table.setItem(row, 0, QTableWidgetItem(value))

    fill(["b", "a"])
    table.sort_by(0)
    fill(["d", "c", "e"])
    QTest.qWait(20)
    assert [table.item(r, 0).text() for r in range(3)] == ["c", "d", "e"]


def test_icons_are_drawn_completely_not_only_a_corner():
    """Die SVG-Icons wurden frueher in doppelter Groesse ohne Zielrechteck gezeichnet - sichtbar war nur eine Ecke."""
    _app()
    from getraenkeladen_tool.ui.components.icons import pixmap

    image = pixmap("neu", 16, "#000000").toImage()  # Plus-Zeichen: Mitte von rechts unten muss Farbe haben
    width, height = image.width(), image.height()
    bottom_half = [image.pixelColor(width // 2, y).alpha() for y in range(height // 2, height)]
    assert max(bottom_half) > 0


def test_stylesheet_arrow_image_points_to_an_existing_file():
    # Auswahlpfeil als SVG statt CSS-Dreieck; der Pfad wird beim Laden absolut gesetzt.
    import re
    from pathlib import Path

    from getraenkeladen_tool.ui.theme import APP_STYLESHEET

    assert "@ICONS@" not in APP_STYLESHEET
    paths = re.findall(r'image: url\("([^")]+)"\)', APP_STYLESHEET)
    assert paths
    assert all(Path(path).is_file() for path in paths)


def test_object_card_bottom_sections_align_with_the_other_sections():
    _app()
    from getraenkeladen_tool.ui.components.object_card import ObjectCard

    card = ObjectCard("rechnung", "Rechnungen")
    margins = card.bottom_widget.layout().contentsMargins()
    assert (margins.left(), margins.right()) == (0, 0)


def test_light_palette_uses_calm_link_color():
    from PySide6.QtGui import QPalette

    from getraenkeladen_tool.app import apply_light_palette

    app = _app()
    previous = app.palette()
    try:
        apply_light_palette(app)
        assert app.palette().color(QPalette.ColorRole.Link).name() == "#1f4e8c"
    finally:
        app.setPalette(previous)


def test_field_grid_keeps_natural_row_height_when_given_extra_space():
    _app()
    from getraenkeladen_tool.ui.components.field_grid import FieldGrid

    grid = FieldGrid()
    grid.set_rows([("Preis", "10,30 €"), ("Pfand", "4,80 €")])
    grid.resize(400, 300)
    grid.layout().activate()
    first, second = grid.value_labels["Preis"], grid.value_labels["Pfand"]
    assert second.geometry().top() - first.geometry().bottom() <= 12


def test_stylesheet_icon_urls_are_quoted_for_paths_with_spaces():
    # Unter Windows liegt das Programm im Benutzerordner, und der darf Leerzeichen enthalten.
    from getraenkeladen_tool.ui import theme

    assert "url(/" not in theme.APP_STYLESHEET
    assert 'url("' in theme.APP_STYLESHEET
