"""Dialoge passen auf den Bildschirm (Windows mit Taskleiste und Skalierung).

Befund 2026-11-04: Das Fenster "Rechnung erstellen" war mindestens 867 px hoch
(mit vielen Artikeln deutlich mehr). Bei 125 % Skalierung bleiben unter Windows
nur ~824 px - der Knopf "Rechnung erstellen" lag unter der Taskleiste, und das
Fenster sprang beim Verkleinern wieder auf die alte Groesse.
"""

import os
import time

from PySide6.QtCore import QMargins, QPoint, QRect, QSize


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _pump(seconds: float = 0.3) -> None:
    app = _app()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def test_fitted_geometry_keeps_frame_and_title_bar_above_the_taskbar():
    from getraenkeladen_tool.ui.components.screen_fit import fitted_geometry

    # 1920 x 1080 bei 125 %: 1536 x 864 Punkte, davon 40 fuer die Taskleiste.
    available = QRect(0, 0, 1536, 824)
    frame = QMargins(8, 31, 8, 8)

    rect = fitted_geometry(QSize(1120, 860), QPoint(768, 500), available, frame)

    assert rect.height() == 824 - 31 - 8
    assert rect.top() - frame.top() >= available.top()
    assert rect.bottom() + frame.bottom() <= available.bottom()
    assert rect.width() == 1120


def test_fitted_geometry_pushes_a_window_back_onto_the_screen():
    from getraenkeladen_tool.ui.components.screen_fit import fitted_geometry

    available = QRect(0, 0, 1280, 680)
    frame = QMargins(8, 31, 8, 8)

    rect = fitted_geometry(QSize(600, 400), QPoint(1250, 660), available, frame)

    assert rect.size() == QSize(600, 400)
    assert rect.right() + frame.right() <= available.right()
    assert rect.bottom() + frame.bottom() <= available.bottom()


def test_large_fixed_size_dialogs_are_limited_to_the_screen():
    _app()
    from PySide6.QtWidgets import QDialog

    from getraenkeladen_tool.ui.components.screen_fit import available_geometry, fit_to_screen

    dialog = QDialog()
    fit_to_screen(dialog, 4000, 3000)
    dialog.show()
    _pump()
    available = available_geometry(dialog)

    assert dialog.frameGeometry().height() <= available.height()
    assert dialog.frameGeometry().width() <= available.width()
    dialog.close()


def _order_with_many_lines(tmp_path, line_count: int = 14):
    from getraenkeladen_tool.app import create_runtime
    from getraenkeladen_tool.schemas import CustomerCreate, OrderCreate, OrderLineCreate, ProductCreate
    from getraenkeladen_tool.services.customer_service import create_customer
    from getraenkeladen_tool.services.order_service import create_order
    from getraenkeladen_tool.services.product_service import create_product

    runtime = create_runtime(tmp_path)
    session = runtime.session_factory()
    try:
        customer = create_customer(session, CustomerCreate(name="Bäckerei Probe", address="Hauptstraße 1", folder_path="Kunden/Bäckerei Probe"))
        lines = []
        for index in range(line_count):
            product = create_product(
                session,
                ProductCreate(name=f"Artikel {index}", unit="Kiste", standard_price_cents=690 + index,
                              default_deposit_cents=330, vat_rate_percent=19, article_number=f"9{index:03d}"),
            )
            lines.append(OrderLineCreate(product_id=product.id, quantity=2, unit_price_cents=product.standard_price_cents,
                                         deposit_cents=330, vat_rate_percent=19))
        order = create_order(
            session,
            OrderCreate(order_number="AUF-PROBE-1", customer_id=customer.id, order_date="2026-11-04",
                        delivery_date="2026-11-04", delivery_slot="vormittag", lines=lines, deposit_returns=[]),
        )
        return runtime, order.id
    finally:
        session.close()


def test_invoice_dialog_with_many_articles_fits_and_keeps_create_button_visible(tmp_path):
    _app()
    from getraenkeladen_tool.ui.components.screen_fit import available_geometry
    from getraenkeladen_tool.ui.main_window import InvoicePanel, MainWindow

    runtime, order_id = _order_with_many_lines(tmp_path)
    window = MainWindow(session_factory=runtime.session_factory, config=runtime.config)
    window.show()
    try:
        for panel_class in (InvoicePanel,):
            window._open_document_dialog(panel_class, order_id, "Rechnung erstellen")
            _pump(0.5)
            dialog = window.document_dialogs[-1]
            panel = dialog.findChild(panel_class)
            available = available_geometry(dialog)

            # Der Inhalt rollt: Die Mindesthoehe haengt nicht mehr an der Artikelzahl.
            assert dialog.minimumSizeHint().height() < 480
            assert dialog.frameGeometry().bottom() <= available.bottom()
            # Der Erstellen-Knopf liegt im festen Fuss, nicht im Rollbereich.
            button = panel.create_both_button
            assert button.isVisible()
            bottom_right = button.mapTo(dialog, button.rect().bottomRight())
            assert dialog.rect().contains(bottom_right)

            # Kleiner ziehen bleibt kleiner (springt nicht zurueck).
            dialog.resize(760, 460)
            _pump(0.3)
            assert dialog.height() == 460
            bottom_right = button.mapTo(dialog, button.rect().bottomRight())
            assert dialog.rect().contains(bottom_right)
            dialog.close()
            _pump(0.2)
    finally:
        window.close()


def test_overflowing_scroll_areas_reports_pages_wider_than_their_viewport():
    """Seite breiter als das Fenster: Der Rollbereich ohne waagerechte Leiste schneidet rechts ab.

    So blieb die zu breite Fussleiste der Bestellerfassung bei 150 % Skalierung unbemerkt (2026-11-14).
    """
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QScrollArea, QVBoxLayout, QWidget

    from getraenkeladen_tool.ui.components.screen_fit import overflowing_scroll_areas

    app = QApplication.instance() or QApplication([])
    root = QWidget()
    layout = QVBoxLayout(root)
    areas = []
    for minimum_width in (300, 900):
        page = QWidget()
        page.setMinimumWidth(minimum_width)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(page)
        layout.addWidget(area)
        areas.append(area)
    with_bar = QScrollArea()  # mit waagerechter Leiste ist nichts abgeschnitten
    with_bar.setWidgetResizable(True)
    wide = QWidget()
    wide.setMinimumWidth(900)
    with_bar.setWidget(wide)
    layout.addWidget(with_bar)
    root.resize(600, 500)
    root.show()
    app.processEvents()

    found = overflowing_scroll_areas(root)

    assert [area for area, _needed, _available in found] == [areas[1]]
    _area, needed, available = found[0]
    assert needed == 900 and available < 600
    root.close()
