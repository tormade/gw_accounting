import os


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _page(min_height: int):
    from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

    page = QWidget()
    layout = QVBoxLayout(page)
    content = QLabel("Inhalt")
    content.setMinimumHeight(min_height)
    layout.addWidget(content)
    return page


def test_adaptive_stack_reports_only_current_page_size():
    _app()
    from getraenkeladen_tool.ui.layouts import AdaptiveStack

    stack = AdaptiveStack()
    big = _page(2000)
    small = _page(300)
    stack.addWidget(big)
    stack.addWidget(small)

    stack.setCurrentWidget(big)
    assert stack.minimumSizeHint().height() >= 2000

    stack.setCurrentWidget(small)
    # Die unsichtbare grosse Seite darf die kleine Seite nicht aufblasen.
    assert stack.minimumSizeHint().height() < 1000


def test_adaptive_stack_shrinks_inside_scroll_area_when_page_changes():
    app = _app()
    from PySide6.QtWidgets import QScrollArea

    from getraenkeladen_tool.ui.layouts import AdaptiveStack

    stack = AdaptiveStack()
    big = _page(2000)
    small = _page(300)
    stack.addWidget(big)
    stack.addWidget(small)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(stack)
    scroll.resize(800, 600)
    scroll.show()
    app.processEvents()
    assert stack.height() >= 2000

    stack.setCurrentWidget(small)
    app.processEvents()
    app.processEvents()
    # Ohne Korrektur behaelt der Stapel die Hoehe der grossen Seite und die
    # kleine Seite scrollt ins Leere.
    assert stack.height() <= 620
