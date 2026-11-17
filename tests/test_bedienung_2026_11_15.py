"""Einfachere Bedienung (Pruefung 2026-11-15): ein Wort je Sache, Fortschritt auf den
Karten, erklaerte graue Knoepfe, Speichern und Lieferschein in einem Schritt."""

import re
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from getraenkeladen_tool.models import Customer, OpenItem, Product
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.order_service import create_order, create_order_delivery_order, create_order_invoice

UI_DIR = Path(__file__).resolve().parents[1] / "src" / "getraenkeladen_tool" / "ui"


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _order(session, tmp_path, delivery_date="2030-07-02", number="AUF-1"):
    customer = Customer(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Nord"), is_active=True,
                        payment_method="Überweisung")
    product = Product(name="Wasser 12x0,7", unit="Kiste", standard_price_cents=1000, default_deposit_cents=330,
                      is_active=True)
    session.add_all([customer, product])
    session.commit()
    order = create_order(session, OrderCreate(order_number=number, customer_id=customer.id, order_date=delivery_date,
                                              delivery_date=delivery_date,
                                              lines=[OrderLineCreate(product_id=product.id, quantity=2, deposit_cents=330)]))
    return order.id, customer.id, product.id


# --- Fortschritt -----------------------------------------------------------------------------


def test_progress_follows_the_documents_of_an_order(session, tmp_path):
    from getraenkeladen_tool.services.document_service import cancel_invoice
    from getraenkeladen_tool.services.document_view_service import vorgangs_stand

    order_id, _customer_id, _product_id = _order(session, tmp_path)

    def zustaende() -> list[str]:
        return [schritt.zustand for schritt in vorgangs_stand(session, order_id).schritte]

    assert zustaende() == ["erledigt", "naechster", "spaeter", "spaeter"]
    assert "Lieferschein erstellen" in vorgangs_stand(session, order_id).naechster_schritt

    create_order_delivery_order(session, order_id, "LS-1", assets=set())
    assert zustaende() == ["erledigt", "erledigt", "naechster", "spaeter"]

    invoice = create_order_invoice(session, order_id, "RE-1", assets=set())
    invoice_id = invoice.id
    assert zustaende() == ["erledigt", "erledigt", "erledigt", "naechster"]

    item = session.query(OpenItem).filter_by(document_id=invoice_id).one()
    item.status = "bezahlt"
    session.commit()
    assert zustaende() == ["erledigt"] * 4
    assert vorgangs_stand(session, order_id).naechster_schritt == "Abgeschlossen."

    # Storno: die Rechnung zaehlt nicht mehr, der Lieferschein wartet wieder.
    item.status = "offen"
    session.commit()
    cancel_invoice(session, invoice_id, "GS-1", assets=set())
    assert zustaende() == ["erledigt", "erledigt", "naechster", "spaeter"]


def test_progress_is_missing_without_an_order(session):
    from getraenkeladen_tool.services.document_view_service import vorgangs_stand

    assert vorgangs_stand(session, None) is None
    assert vorgangs_stand(session, 4711) is None


def test_cards_show_where_the_order_stands(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.cards.document_cards import DeliveryNoteCard, InvoiceCard
    from getraenkeladen_tool.ui.cards.order_card import OrderCard

    order_id, _customer_id, _product_id = _order(session, tmp_path)
    order_card = OrderCard(session_factory=lambda: session)
    order_card.load(order_id)

    assert order_card.banner.status_pill.text() == "Bestellt"
    assert order_card.progress.states() == [
        ("Bestellt", "erledigt"), ("Geliefert", "naechster"), ("Berechnet", "spaeter"), ("Bezahlt", "spaeter")
    ]
    assert not order_card.progress.isHidden()
    assert "Lieferschein erstellen" in order_card.progress.next_label.text()

    note_id = create_order_delivery_order(session, order_id, "LS-1", assets=set()).id
    note_card = DeliveryNoteCard(session_factory=lambda: session)
    note_card.load(note_id)
    assert note_card.banner.status_pill.text() == "Geliefert"
    assert note_card.progress.states()[2] == ("Berechnet", "naechster")
    assert "Rücklauf abrechnen" in note_card.progress.next_label.text()

    invoice_id = create_order_invoice(session, order_id, "RE-1", assets=set()).id
    invoice_card = InvoiceCard(session_factory=lambda: session)
    invoice_card.load(invoice_id)
    assert invoice_card.banner.status_pill.text() == "Offen"  # "offen" heisst: noch nicht bezahlt
    assert invoice_card.progress.states()[3] == ("Bezahlt", "naechster")
    note_card.load(note_id)
    assert note_card.banner.status_pill.text() == "Berechnet"


def test_progress_widget_hides_without_steps():
    _app()
    from getraenkeladen_tool.kern.regeln.fortschritt import vorgangs_fortschritt
    from getraenkeladen_tool.ui.components.fortschritt import ProgressSteps

    widget = ProgressSteps()
    assert widget.isHidden()
    widget.set_steps(vorgangs_fortschritt(lieferschein=True, rechnung=False, bezahlt=False), "Als Nächstes …")
    assert not widget.isHidden()
    assert [state for _name, state in widget.states()] == ["erledigt", "erledigt", "naechster", "spaeter"]
    widget.set_steps((), "")
    assert widget.isHidden()


# --- Graue Knoepfe ----------------------------------------------------------------------------


def test_selection_hint_explains_grey_buttons_until_a_row_is_selected():
    _app()
    from PySide6.QtWidgets import QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

    from getraenkeladen_tool.ui.layouts import SelectionHint

    host = QWidget()
    layout = QVBoxLayout(host)
    table = QTableWidget(0, 1)
    button = QPushButton("Öffnen")
    hint = SelectionHint("Erst eine Zeile anklicken.", table, (button,))
    for widget in (table, button, hint):
        layout.addWidget(widget)

    assert hint.isHidden()  # leere Liste: nichts anzuklicken, also kein Hinweis

    table.setRowCount(1)
    table.setItem(0, 0, QTableWidgetItem("Cafe Nord"))
    assert not hint.isHidden()
    assert button.toolTip() == "Erst eine Zeile anklicken."

    table.selectRow(0)
    assert hint.isHidden()
    assert button.toolTip() == ""

    table.clearSelection()
    assert not hint.isHidden()


def test_delivery_note_list_explains_its_buttons_and_uses_the_step_names(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_archive_panel import DELIVERY_NOTE_COLUMNS, DocumentArchivePanel

    order_id, _customer_id, _product_id = _order(session, tmp_path)
    create_order_delivery_order(session, order_id, "LS-1", assets=set())
    panel = DocumentArchivePanel(session_factory=lambda: session, document_type_filter="Lieferschein")

    assert DELIVERY_NOTE_COLUMNS[4] == "Status"
    assert panel.document_table.item(0, 4).text() == "Geliefert"
    assert panel.document_filter.itemText(panel.document_filter.findData("return_open")) == "Ohne Rechnung"
    assert panel.return_button.text() == "Rücklauf abrechnen"
    assert panel.batch_return_button.text() == "Mehrere wie geliefert abrechnen …"
    assert not panel.selection_hint.isHidden()
    assert panel.return_button.toolTip() == panel.selection_hint.text()

    panel.document_table.selectRow(0)
    assert panel.selection_hint.isHidden()
    assert panel.return_button.isEnabled()
    assert panel.return_button.toolTip() == ""


# --- Uebersicht ---------------------------------------------------------------------------------


def test_overview_names_the_piles_without_the_word_offen(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.work_start_panel import WorkStartPanel

    panel = WorkStartPanel(session_factory=lambda: session)

    assert panel.metric_orders.label.text() == "Bestellungen ohne Lieferschein"
    assert panel.metric_returns.label.text() == "Lieferscheine ohne Rechnung"
    assert panel.metric_invoices.label.text() == "Offene Rechnungen"
    assert panel.open_return_button.text() == "Rücklauf abrechnen"
    assert panel.print_today_button.text() == "Tagesdruck heute"


def test_overview_marks_old_delivery_notes_in_the_list_instead_of_repeating_them(session, tmp_path):
    _app()
    from getraenkeladen_tool.services.pruef_service import heute_zu_klaeren
    from getraenkeladen_tool.ui.work_start_panel import WorkStartPanel

    old_day = (date.today() - timedelta(days=12)).isoformat()
    order_id, _customer_id, _product_id = _order(session, tmp_path, delivery_date=old_day)
    create_order_delivery_order(session, order_id, "LS-1", assets=set())
    assert any(point.kind == "ruecklauf_alt" for point in heute_zu_klaeren(session, date.today()))

    panel = WorkStartPanel(session_factory=lambda: session)

    assert panel.returns_table.rowCount() == 1
    assert panel.returns_table.item(0, 3).text() == "seit 12 Tagen"
    assert panel.late_return_rows() == [0]
    titles = [panel.clarify_table.item(row, 0).text() for row in range(panel.clarify_table.rowCount())]
    assert "Lieferschein ohne Rechnung" not in titles  # steht schon in der Liste daneben
    assert not panel.return_hint.isHidden()
    panel.returns_table.selectRow(0)
    assert panel.return_hint.isHidden() and panel.open_return_button.isEnabled()


def test_waiting_text_reads_naturally():
    from getraenkeladen_tool.ui.work_start_panel import _waiting_text

    today = date(2026, 11, 15)
    assert _waiting_text("2026-11-15", today) == ("seit heute", False)
    assert _waiting_text("2026-11-14", today) == ("seit gestern", False)
    assert _waiting_text("2026-11-08", today) == ("seit 7 Tagen", True)
    assert _waiting_text("2026-11-16", today) == ("noch nicht geliefert", False)
    assert _waiting_text("ohne-datum", today) == ("", False)


def test_today_list_says_whether_the_delivery_note_exists(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.work_start_panel import WorkStartPanel

    today = date.today().isoformat()
    order_id, customer_id, product_id = _order(session, tmp_path, delivery_date=today)
    second = create_order(session, OrderCreate(order_number="AUF-2", customer_id=customer_id, order_date=today,
                                               delivery_date=today,
                                               lines=[OrderLineCreate(product_id=product_id, quantity=1)]))
    create_order_delivery_order(session, second.id, "LS-2", assets=set())

    panel = WorkStartPanel(session_factory=lambda: session)

    states = sorted(panel.today_deliveries_table.item(row, 2).text() for row in range(2))
    assert panel.today_deliveries_table.horizontalHeaderItem(2).text() == "Lieferschein"
    assert states == ["erstellt", "fehlt noch"]


# --- Speichern und Lieferschein ---------------------------------------------------------------------


def _new_order_panel(session, tmp_path, monkeypatch):
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    customer = Customer(name="Gasthof", folder_path=str(tmp_path / "Gasthof"), is_active=True)
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=690, default_deposit_cents=330, is_active=True)
    session.add_all([customer, product])
    session.commit()
    customer_id, product_id = customer.id, product.id
    panel = OrderPanel(session_factory=lambda: session)
    monkeypatch.setattr(panel, "confirm_automation_warnings", lambda warnings: True)
    monkeypatch.setattr(panel, "warn_invalid_order_save", lambda message: None)
    panel.refresh_master_data()
    panel.open_new_order_for_customer(customer_id)
    return panel, product_id


def test_new_order_offers_save_and_delivery_note_in_one_step(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.models import Order

    panel, product_id = _new_order_panel(session, tmp_path, monkeypatch)
    panel.show()

    assert panel.create_delivery_note_button.text() == "Speichern und Lieferschein erstellen"
    assert panel.create_delivery_note_button.isEnabled()
    assert not panel.create_invoice_button.isVisible()  # Sofort-Rechnung erst nach dem Speichern

    panel.product_select.select_value(product_id)
    panel.quantity.setValue(3)
    panel.add_order_line()
    saved, requested = [], []
    panel.order_saved.connect(saved.append)
    panel.delivery_note_requested.connect(requested.append)

    panel.create_delivery_note_button.click()

    order = session.query(Order).one()
    assert saved == [order.id] and requested == [order.id]


def test_save_and_delivery_note_stops_when_the_order_cannot_be_saved(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.models import Order

    panel, _product_id = _new_order_panel(session, tmp_path, monkeypatch)
    requested = []
    panel.delivery_note_requested.connect(requested.append)

    panel.create_delivery_note_button.click()  # keine Position erfasst

    assert requested == []
    assert session.query(Order).count() == 0


def test_saved_unchanged_order_goes_straight_to_the_delivery_note(session, tmp_path, monkeypatch):
    _app()
    from getraenkeladen_tool.ui.order_panel import OrderPanel

    order_id, _customer_id, _product_id = _order(session, tmp_path)
    panel = OrderPanel(session_factory=lambda: session)
    panel.load_order_by_id(order_id)
    saves, requested = [], []
    monkeypatch.setattr(panel, "save_order", lambda: saves.append(True) or True)
    panel.delivery_note_requested.connect(requested.append)

    panel.create_delivery_note_button.click()

    assert saves == []  # nichts geaendert: kein zweites Speichern
    assert requested == [order_id]


# --- Beleg-Dialog --------------------------------------------------------------------------------


def test_dialog_for_one_order_hides_the_change_order_button(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel, ReturnInvoicePanel

    order_id, _customer_id, _product_id = _order(session, tmp_path)
    panel = DeliveryNotePanel(session_factory=lambda: session)
    panel.allow_order_change = False
    panel.show()
    panel.select_order(order_id)

    assert not panel.change_order_button.isVisible()
    assert ReturnInvoicePanel.allow_order_change is False
    assert ReturnInvoicePanel.page_title == "Rücklauf abrechnen"
    assert ReturnInvoicePanel.create_both_button_text == "Rechnung erstellen"


def test_suggest_number_button_appears_only_when_the_number_differs(session, tmp_path):
    _app()
    from getraenkeladen_tool.ui.document_workflow_panel import DeliveryNotePanel

    order_id, _customer_id, _product_id = _order(session, tmp_path)
    panel = DeliveryNotePanel(session_factory=lambda: session)
    panel.show()
    panel.select_order(order_id)
    suggestion = panel.number_hint.suggestion

    assert suggestion and panel.document_number.text() == suggestion
    assert not panel.suggest_document_number_button.isVisible()

    panel.document_number.setText("LS-EIGEN")
    assert panel.suggest_document_number_button.isVisible()

    panel.suggest_document_number_button.click()
    assert panel.document_number.text() == suggestion
    assert not panel.suggest_document_number_button.isVisible()


# --- Kleinigkeiten ---------------------------------------------------------------------------------


def _snapshot(tmp_path, **customer_fields):
    folder = tmp_path / "Cafe Nord"
    folder.mkdir(parents=True, exist_ok=True)
    customer = SimpleNamespace(id=7, name="Cafe Nord", **customer_fields)
    return SimpleNamespace(customer=customer, folder_path=folder, folder_exists=True, files=[], orders=[])


def _assortment_row(hint, needs_review=False):
    return SimpleNamespace(product_name="Frucade", source_product_name="Frucade", last_quantity=3,
                           current_price_cents=1190, current_deposit_cents=330, price_warning_text=hint,
                           needs_review=needs_review)


def test_customer_card_reads_weekly_rhythm_naturally(tmp_path):
    _app()
    from getraenkeladen_tool.ui.customer_folder_panel import ASSORTMENT_COLUMNS, CustomerFolderPanel

    panel = CustomerFolderPanel(session_factory=None)
    panel.show_snapshot(_snapshot(tmp_path, rhythm_weeks=1, next_contact_date="2026-11-20"), [])

    assert "jede Woche" in panel.customer_follow_up_label.text()
    assert "alle 1" not in panel.customer_follow_up_label.text()
    assert ASSORTMENT_COLUMNS[2] == "Preis aktuell"
    assert panel.customer_folder_label.text() == "vorhanden"


def test_customer_card_does_not_repeat_the_same_hint_in_every_row(tmp_path):
    _app()
    from getraenkeladen_tool.ui.customer_folder_panel import CustomerFolderPanel

    panel = CustomerFolderPanel(session_factory=None)
    hint_column = panel.assortment_table.columnCount() - 1
    panel.show_snapshot(_snapshot(tmp_path), [_assortment_row("aus letzter Bestellung")] * 2)

    assert panel.assortment_table.isColumnHidden(hint_column)
    assert "aus letzter Bestellung" in panel.seed_file_hint.text()

    panel.show_snapshot(_snapshot(tmp_path), [_assortment_row("Preis weicht ab")])
    assert not panel.assortment_table.isColumnHidden(hint_column)
    assert panel.assortment_table.item(0, hint_column).text() == "Preis weicht ab"


def test_bank_import_dialog_has_no_row_selection_box():
    _app()
    from PySide6.QtWidgets import QAbstractItemView

    from getraenkeladen_tool.ui.geld_dialogs import BankImportDialog

    umsatz = SimpleNamespace(booking_date="2026-11-14", name="Kanzlei", purpose="RE-1", amount_cents=8130)
    match = SimpleNamespace(umsatz=umsatz, status="passt", open_item_id=1, selected=True, document_number="RE-1",
                            customer_name="Kanzlei")
    dialog = BankImportDialog(None, [match])

    assert dialog.table.selectionMode() == QAbstractItemView.SelectionMode.NoSelection
    assert dialog.selected_matches() == [match]


def test_order_errors_speak_of_bestellung_not_auftrag(session, tmp_path):
    import pytest

    from getraenkeladen_tool.services.order_service import get_order

    _order_id, customer_id, product_id = _order(session, tmp_path)
    with pytest.raises(ValueError, match="Bestellnummer ist bereits vorhanden"):
        create_order(session, OrderCreate(order_number="AUF-1", customer_id=customer_id, order_date="2030-07-02",
                                          delivery_date="2030-07-02",
                                          lines=[OrderLineCreate(product_id=product_id, quantity=1)]))
    session.rollback()
    with pytest.raises(ValueError, match="Bestellung wurde nicht gefunden"):
        get_order(session, 4711)


# --- Wortliste -------------------------------------------------------------------------------------

# Alte Namen, die nicht zurueckkommen sollen. Geprueft werden nur Texte in Anfuehrungszeichen
# (was der Anwender liest), keine Kommentare.
ALTE_BEGRIFFE = (
    "Lieferschein raus",
    "Rücklauf offen",
    "Rücklauf bearbeiten",
    "Rechnung aus Rücklauf",
    "Offene Rückläufe",
    "Offene Bestellungen",
    "Pfand-Rückgabe",
    "Pfand zurück",
    "Gutschrift €",
    "Heute drucken",
    "Auftragsnummer",
    "Neuer Preis\"",
)


def test_old_wording_does_not_come_back_in_the_user_interface():
    literal = re.compile(r'"(?:[^"\\\n]|\\.)*"')
    found = []
    for path in sorted(UI_DIR.rglob("*.py")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            code = line.split("#", 1)[0] if line.lstrip().startswith("#") else line
            for text in literal.findall(code):
                for begriff in ALTE_BEGRIFFE:
                    if begriff.rstrip('"') in text and (not begriff.endswith('"') or text.endswith(begriff)):
                        found.append(f"{path.name}:{number}: {begriff.rstrip(chr(34))}")
    assert found == []
