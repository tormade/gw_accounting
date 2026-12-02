from getraenkeladen_tool.models import Customer
from getraenkeladen_tool.schemas import CustomerCreate
from getraenkeladen_tool.services.customer_service import create_customer


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _imported_customer(session):
    return create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path="Kunden/Cafe Nord",
            address="Hauptstraße 4",
            phone="089 123456",
            contact_name="Mia Muster",
            contact_email="mia@cafe-nord.de",
            payment_method="SEPA",
            next_contact_date="2026-07-15",
            delivery_notes="Hintereingang verwenden",
            opening_hours="Mo-Fr 08:00-16:00",
            internal_notes="Rechnung immer per E-Mail senden",
        ),
    )


def _load_customer_into_panel(session, customer):
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    panel = CustomerPanel(session_factory=lambda: session)
    panel.show_customers([customer])
    panel.customers_table.selectRow(0)
    panel.load_selected_customer()
    return panel


def test_customer_panel_shows_imported_details_in_a_collapsible_section(session):
    _app()
    customer = _imported_customer(session)

    panel = _load_customer_into_panel(session, customer)

    assert panel.additional_details_button.text() == "Weitere Kundendaten"
    assert panel.additional_details_button.isCheckable()
    assert not panel.additional_details_content.isHidden()
    assert panel.phone.text() == "089 123456"
    assert panel.contact_name.text() == "Mia Muster"
    assert panel.contact_email.text() == "mia@cafe-nord.de"
    assert panel.payment_method.text() == "SEPA"
    assert panel.opening_hours.text() == "Mo-Fr 08:00-16:00"
    assert panel.internal_notes.text() == "Rechnung immer per E-Mail senden"


def test_customer_panel_does_not_cap_the_expanded_customer_form_height():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/customer_panel.py").read_text(encoding="utf-8")

    assert "edit_box.setMaximumHeight" not in source


def test_customer_panel_preserves_imported_details_when_saving_an_edit(session):
    _app()
    customer = _imported_customer(session)
    panel = _load_customer_into_panel(session, customer)

    panel.address.setText("Hauptstraße 6")
    panel.phone.setText("089 654321")
    panel.save_customer()

    session.expire_all()
    stored = session.get(Customer, customer.id)
    assert stored is not None
    assert stored.address == "Hauptstraße 6"
    assert stored.phone == "089 654321"
    assert stored.contact_name == "Mia Muster"
    assert stored.contact_email == "mia@cafe-nord.de"
    assert stored.payment_method == "SEPA"
    assert stored.opening_hours == "Mo-Fr 08:00-16:00"
    assert stored.internal_notes == "Rechnung immer per E-Mail senden"


def test_customer_panel_discard_restores_all_loaded_customer_details(session):
    _app()
    customer = _imported_customer(session)
    panel = _load_customer_into_panel(session, customer)

    panel.phone.setText("089 999999")
    panel.contact_name.setText("Andere Ansprechperson")
    panel.contact_email.setText("andere@example.test")
    panel.payment_method.setText("Überweisung")
    panel.opening_hours.setText("geschlossen")
    panel.internal_notes.setText("nicht behalten")
    panel.discard_changes()

    assert panel.phone.text() == "089 123456"
    assert panel.contact_name.text() == "Mia Muster"
    assert panel.contact_email.text() == "mia@cafe-nord.de"
    assert panel.payment_method.text() == "SEPA"
    assert panel.opening_hours.text() == "Mo-Fr 08:00-16:00"
    assert panel.internal_notes.text() == "Rechnung immer per E-Mail senden"


def test_customer_panel_keeps_contact_and_invoice_email_separate(session):
    """Rechnungsadresse und Kontaktadresse duerfen nicht zusammenfallen."""
    _app()
    customer = create_customer(
        session,
        CustomerCreate(
            name="Gasthof Sued",
            folder_path="Kunden/Gasthof Sued",
            contact_email="theke@gasthof-sued.de",
            invoice_email="buchhaltung@gasthof-sued.de",
        ),
    )
    panel = _load_customer_into_panel(session, customer)

    assert panel.contact_email.text() == "theke@gasthof-sued.de"
    assert panel.invoice_email.text() == "buchhaltung@gasthof-sued.de"

    panel.invoice_email.setText("neu@steuerbuero.de")
    panel.save_customer()

    stored = session.query(Customer).filter(Customer.name == "Gasthof Sued").one()
    assert stored.invoice_email == "neu@steuerbuero.de"
    assert stored.contact_email == "theke@gasthof-sued.de"


def test_customer_panel_back_button_emits_back_requested():
    _app()
    from unittest.mock import Mock
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    panel = CustomerPanel(session_factory=None)
    spy = Mock()
    panel.back_requested.connect(spy)

    panel.back_button.click()

    spy.assert_called_once()


def test_customer_list_search_and_jump_from_customer_file(session, tmp_path):
    _app()
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import bootstrap_database, create_session_factory
    from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow

    config = AppConfig(base_dir=tmp_path / "app")
    bootstrap_database(config)
    factory = create_session_factory(config)
    db = factory()
    nord = create_customer(
        db, CustomerCreate(name="Cafe Nord", folder_path=str(tmp_path / "Kunden" / "Nord"), address="Hauptstr. 1")
    )
    create_customer(
        db, CustomerCreate(name="Metzgerei Karl", folder_path=str(tmp_path / "Kunden" / "Karl"), address="Marktplatz 2")
    )
    nord_id = nord.id
    db.close()

    window = MainWindow(session_factory=factory, config=config)
    window.edit_customer_from_folder(nord_id)

    panel = window.customer_panel
    assert window.management_workspace.currentWidget() is panel
    assert panel.customer_name.text() == "Cafe Nord"
    assert panel.back_button.text() == "Zurück zur Kundenakte"

    panel.search_field.setText("markt")
    visible = [panel.customers_table.item(r, 0).text() for r in range(panel.customers_table.rowCount()) if not panel.customers_table.isRowHidden(r)]
    assert visible == ["Metzgerei Karl"]

    panel.back_button.click()
    assert window.navigation.currentRow() == MAIN_TABS.index("Kunden")
    assert panel.back_button.text() == "Zurück zur Verwaltung"

    # Die Kundenakte laedt im Hintergrund; vor Testende fertig werden lassen.
    import time

    from PySide6.QtWidgets import QApplication

    deadline = time.time() + 10
    while window.customer_folder_panel._is_customer_loading and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.02)
    assert not window.customer_folder_panel._is_customer_loading


def test_customer_form_edits_rhythm_priority_and_abo(session, tmp_path):
    # Rhythmus selbst eintragbar (Wunsch Thomas 2026-10-11); 0 = Standard aus Einstellungen.
    _app()
    from getraenkeladen_tool.models import Customer
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    customer = Customer(
        name="Cafe Nord",
        folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        is_active=True,
        rhythm_weeks=4,
        priority=2,
        abo_note="alle 2 Wochen 4 Kisten",
        source_file="Lieferkunden Liste.xlsx",
    )
    session.add(customer)
    session.commit()
    customer_id = customer.id
    panel = CustomerPanel(session_factory=lambda: session)
    panel.load_customer_by_id(customer_id)
    assert panel.rhythm_weeks.value() == 4
    assert panel.priority.value() == 2
    assert panel.abo_note.text() == "alle 2 Wochen 4 Kisten"

    panel.rhythm_weeks.setValue(6)
    panel.save_customer()

    session.expire_all()
    stored = session.get(Customer, customer_id)
    assert stored.rhythm_weeks == 6
    assert stored.priority == 2
    # Das Formular kennt keine Herkunft - sie darf beim Speichern nicht verloren gehen.
    assert stored.source_file == "Lieferkunden Liste.xlsx"

    panel.rhythm_weeks.setValue(0)
    panel.save_customer()
    session.expire_all()
    assert session.get(Customer, customer_id).rhythm_weeks is None


def test_customer_list_search_puts_names_starting_with_the_text_first(tmp_path):
    # Rueckmeldung 2026-11-08: "Ver" -> zuerst, was mit "Ver" beginnt.
    _app()
    from getraenkeladen_tool.app import create_runtime
    from getraenkeladen_tool.schemas import CustomerCreate
    from getraenkeladen_tool.services.customer_service import create_customer
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    runtime = create_runtime(tmp_path)
    session = runtime.session_factory()
    try:
        for name in ("Sportverein Eintracht", "Verlag Huber", "Hotel Vergissmeinnicht", "Café am Markt"):
            create_customer(session, CustomerCreate(name=name, folder_path=f"Kunden/{name}"))
    finally:
        session.close()
    panel = CustomerPanel(session_factory=runtime.session_factory)
    panel.refresh_customers()
    panel.search_field.setText("Ver")
    panel.apply_list_filter()

    assert [row[0] for row in panel.customers_table.visible_rows()] == [
        "Verlag Huber",
        "Hotel Vergissmeinnicht",
        "Sportverein Eintracht",
    ]
    panel.search_field.clear()
    panel.apply_list_filter()
    assert [row[0] for row in panel.customers_table.visible_rows()][:2] == ["Café am Markt", "Hotel Vergissmeinnicht"]


def test_customer_panel_speichert_den_rechnungsbezug(session):
    """Firmierung und Referenzen fuer die E-Rechnung (z. B. WISAG) im Kundenformular."""
    _app()
    customer = create_customer(
        session,
        CustomerCreate(name="WISAG", folder_path="Kunden/WISAG", cost_center="1234567890"),
    )
    panel = _load_customer_into_panel(session, customer)

    # Gefuellte Angaben klappen den Bereich auf, damit sie nicht uebersehen werden.
    assert panel.additional_details_content.isVisibleTo(panel)
    assert panel.cost_center.text() == "1234567890"

    panel.invoice_recipient_name.setText("WISAG Facility Service Süd GmbH & Co. KG")
    panel.supplier_number.setText(" 7123456 ")
    panel.order_reference_required.setChecked(True)
    panel.save_customer()

    stored = session.query(Customer).filter(Customer.name == "WISAG").one()
    assert stored.invoice_recipient_name == "WISAG Facility Service Süd GmbH & Co. KG"
    assert stored.supplier_number == "7123456"
    assert stored.cost_center == "1234567890"
    assert stored.order_reference_required is True
