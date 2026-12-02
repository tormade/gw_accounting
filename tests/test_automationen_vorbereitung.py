"""Automationen, Paket 1 "Vor dem Echtbetrieb" (docs/verbesserungen-und-automationen-2026-10-17.md).

Alles erscheint als Vorschlag und wird erst nach Bestaetigung uebernommen.
"""

from datetime import date, timedelta

from openpyxl import Workbook

from getraenkeladen_tool.models import Customer, CustomerAssortmentItem, OnboardingIssue, Product
from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem, OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.datenpflege_service import (
    apply_follow_up_plan,
    apply_payment_methods,
    apply_self_reporting,
    data_gaps,
    deposit_stage_candidates,
    plan_overdue_follow_ups,
    self_reporting_candidates,
    suggest_payment_methods,
)
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.order_service import create_order, create_order_delivery_order
from getraenkeladen_tool.services.pruef_service import heute_zu_klaeren

TODAY = date(2026, 10, 17)  # Samstag


def _customer(session, name, **fields):
    customer = Customer(name=name, folder_path=f"Kunden/{name}", is_active=True, **fields)
    session.add(customer)
    session.commit()
    return customer


# --- Heute zu klaeren -------------------------------------------------------------------


def test_heute_zu_klaeren_lists_only_actionable_points(session, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    customer = _customer(session, "Cafe Nord", payment_method="Überweisung")
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add(product)
    session.add(OnboardingIssue(customer_name="Cafe Nord", source_file="x.xlsx", issue_type="preis", field_name="Preis",
                                message="Preis weicht ab", status="offen", created_at="2026-10-01"))
    session.add(CustomerAssortmentItem(customer_id=customer.id, product_id=None, source_product_name="Spezi alt", is_active=True))
    session.commit()
    order = create_order(session, OrderCreate(order_number="AUF-1", customer_id=customer.id, order_date="2026-10-01",
                                              delivery_date="2026-10-01", lines=[OrderLineCreate(product_id=product.id, quantity=2)]))
    create_order_delivery_order(session, order.id, "LS-1", assets=set())
    fresh = create_order(session, OrderCreate(order_number="AUF-2", customer_id=customer.id, order_date="2026-10-16",
                                              delivery_date="2026-10-16", lines=[OrderLineCreate(product_id=product.id, quantity=1)]))
    create_order_delivery_order(session, fresh.id, "LS-2", assets=set())
    create_document(
        session,
        DocumentCreate(customer_id=customer.id, document_type="Rechnung", document_number="RE-1", delivery_date="2026-09-20",
                       document_date="2026-09-20", line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)]),
        assets=set(),
    )

    points = heute_zu_klaeren(session, TODAY)
    kinds = {point.kind for point in points}

    assert "pruefpunkte" in kinds
    assert "artikel_nicht_zugeordnet" in kinds
    assert "ruecklauf_alt" in kinds  # LS-1 seit 16 Tagen offen
    assert not any(point.kind == "ruecklauf_alt" and "LS-2" in point.detail for point in points)  # gestern, normal
    assert "rechnung_ohne_pdf" in kinds  # Rechnungen bekommen laut Einstellung sofort ihre PDF
    assert "ueberfaellig" in kinds  # RE-1 faellig 27.09.
    # Kein Laerm: fehlende Kundenordner und Kontakt-Mails sind Datenpflege, nicht "heute".
    assert not kinds & {"missing_customer_folder", "missing_contact_email"}
    late = next(point for point in points if point.kind == "ruecklauf_alt")
    assert late.target == "document" and late.target_id is not None


# --- Datenpflege ------------------------------------------------------------------------


def test_data_gaps_count_what_is_missing(session):
    _customer(session, "Ohne Zahlart", address="Hauptstr. 1, 85406 Zolling", phone="1")
    _customer(session, "Mit allem", address="Hauptstr. 2, 85406 Zolling", phone="2", payment_method="Bar")
    _customer(session, "Ohne PLZ", address="irgendwo", phone="3", payment_method="Bar")
    _customer(session, "Doppelt", phone="4", payment_method="Bar", address="A 1, 85406 Zolling")
    _customer(session, "doppelt ", phone="5", payment_method="Bar", address="B 1, 85406 Zolling")
    session.add(Product(name="Kiste ohne Pfand", unit="Kiste", standard_price_cents=1000, default_deposit_cents=0, is_active=True))
    session.commit()

    gaps = {gap.kind: gap for gap in data_gaps(session)}

    assert [entry.name for entry in gaps["zahlart"].entries] == ["Ohne Zahlart"]
    assert [entry.name for entry in gaps["anschrift"].entries] == ["Ohne PLZ"]
    assert sorted(entry.name for entry in gaps["doppelt"].entries) == ["Doppelt", "doppelt "]
    assert [entry.name for entry in gaps["artikel_ohne_pfand"].entries] == ["Kiste ohne Pfand"]
    assert gaps["zahlart"].entries[0].target == "customer"


def test_self_reporting_is_suggested_from_the_remarks(session):
    a = _customer(session, "Selbst", delivery_notes="meldet sich, Garage")
    _customer(session, "Anrufen", delivery_notes="bitte anrufen")
    _customer(session, "Schon markiert", delivery_notes="meldet sich", self_reporting=True)

    candidates = self_reporting_candidates(session)
    assert [customer.name for customer in candidates] == ["Selbst"]

    apply_self_reporting(session, [a.id])
    session.refresh(a)
    assert a.self_reporting
    assert self_reporting_candidates(session) == []


def test_overdue_follow_ups_are_spread_over_office_days_by_priority(session):
    for index in range(5):
        _customer(session, f"Kunde {index}", next_contact_date=f"2026-07-0{index + 1}", priority=5 - index)
    _customer(session, "Selbstmelder", next_contact_date="2026-07-01", self_reporting=True)
    _customer(session, "Heute", next_contact_date="2026-10-17")
    _customer(session, "Spaeter", next_contact_date="2026-11-30")

    plan = plan_overdue_follow_ups(session, TODAY, per_day=2)

    # Prioritaet 1 zuerst; Start am naechsten Buerotag (Montag), Sonntag frei.
    assert [(entry.name, entry.new_date) for entry in plan] == [
        ("Kunde 4", "2026-10-19"),
        ("Kunde 3", "2026-10-19"),
        ("Kunde 2", "2026-10-20"),
        ("Kunde 1", "2026-10-20"),
        ("Kunde 0", "2026-10-21"),
    ]
    apply_follow_up_plan(session, plan)
    assert session.query(Customer).filter_by(name="Kunde 0").one().next_contact_date == "2026-10-21"
    assert session.query(Customer).filter_by(name="Heute").one().next_contact_date == "2026-10-17"


def test_deposit_stage_candidates_come_from_the_article_list(session):
    for cents, count in ((310, 3), (330, 2), (240, 1), (0, 4)):
        for index in range(count):
            session.add(Product(name=f"Artikel {cents}-{index}", unit="Kiste", standard_price_cents=1000,
                                default_deposit_cents=cents, is_active=True))
    session.commit()
    assert deposit_stage_candidates(session) == [(310, 3), (330, 2), (240, 1)]


def _workbook_with_footer(path, footer):
    workbook = Workbook()
    sheet = workbook.active
    sheet["A1"] = "Cafe Nord"
    sheet["A2"] = "Hauptstr. 1, 85406 Zolling"
    sheet["A40"] = footer
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def test_payment_method_is_suggested_from_the_customer_excel(session, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sepa = _customer(session, "Cafe Nord")
    transfer = _customer(session, "Baeckerei Sued")
    _customer(session, "Ohne Ordner")
    _customer(session, "Schon gesetzt", payment_method="Bar")
    _workbook_with_footer(tmp_path / "Kunden" / "Cafe Nord" / "RE 0925.xlsx", "Rechnungsbetrag wird per Sepa Basis Lastschrift Mandat eingezogen.")
    _workbook_with_footer(tmp_path / "Kunden" / "Baeckerei Sued" / "RE 0925.xlsx", "Bitte überweisen Sie den Betrag bis 30.09.2025.")
    _workbook_with_footer(tmp_path / "Kunden" / "Schon gesetzt" / "RE.xlsx", "Bitte überweisen Sie")

    suggestions = suggest_payment_methods(session)

    assert [(entry.name, entry.method) for entry in suggestions] == [
        ("Baeckerei Sued", "Überweisung"),
        ("Cafe Nord", "SEPA-Lastschrift"),
    ]
    apply_payment_methods(session, [(entry.customer_id, entry.method) for entry in suggestions])
    session.refresh(sepa)
    session.refresh(transfer)
    assert (sepa.payment_method, transfer.payment_method) == ("SEPA-Lastschrift", "Überweisung")


def test_overview_shows_points_and_opens_the_target(session, tmp_path, monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.config import AppConfig
    from getraenkeladen_tool.db import create_session_factory
    from getraenkeladen_tool.ui.main_window import MAIN_TABS, MainWindow

    monkeypatch.chdir(tmp_path)
    customer = _customer(session, "Cafe Nord", payment_method="Überweisung")
    product = Product(name="Wasser", unit="Kiste", standard_price_cents=1000, is_active=True)
    session.add(product)
    session.commit()
    old_day = (date.today() - timedelta(days=12)).isoformat()
    order = create_order(session, OrderCreate(order_number="AUF-1", customer_id=customer.id, order_date=old_day,
                                              delivery_date=old_day, lines=[OrderLineCreate(product_id=product.id, quantity=2)]))
    note = create_order_delivery_order(session, order.id, "LS-1", assets=set())
    window = MainWindow(session_factory=create_session_factory(AppConfig(base_dir=tmp_path)))
    panel = window.work_start_panel
    panel.refresh()
    titles = [panel.clarify_table.item(row, 0).text() for row in range(panel.clarify_table.rowCount())]
    # Der lange liegende Lieferschein steht rot in der Liste daneben, nicht ein zweites Mal hier.
    assert "Lieferschein ohne Rechnung" not in titles
    assert panel.late_return_rows() == [0]

    panel.returns_table.selectRow(0)
    panel.open_return_button.click()

    assert window.navigation.currentRow() == MAIN_TABS.index("Lieferscheine")
    assert window.return_invoice_panel.current_order_id == order.id
    assert note.id
    window.close()


def test_new_customer_warns_about_a_similar_existing_one(session):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    _customer(session, "Gasthof zur Linde", address="Dorfstraße 3, 85406 Zolling")
    panel = CustomerPanel(session_factory=lambda: session)
    asked = []
    panel.confirm_possible_duplicate = lambda names: asked.append(names) or False
    panel.new_customer()
    panel.customer_name.setText("Gasthaus Zur Linde")
    panel.save_customer()

    assert asked and "Gasthof zur Linde" in asked[0][0]
    assert session.query(Customer).filter_by(name="Gasthaus Zur Linde").count() == 0
    panel.confirm_possible_duplicate = lambda names: True
    panel.save_customer()
    assert session.query(Customer).filter_by(name="Gasthaus Zur Linde").count() == 1


def test_datenpflege_page_previews_before_changing(session, tmp_path, monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.services.settings_service import get_deposit_stages
    from getraenkeladen_tool.ui.datenpflege_panel import DatenpflegePanel
    from getraenkeladen_tool.ui.management_home_panel import MANAGEMENT_ROUTES

    assert "Datenpflege" in [route for route, _title, _subtitle in MANAGEMENT_ROUTES]
    monkeypatch.chdir(tmp_path)
    selbst_id = _customer(session, "Selbst", delivery_notes="meldet sich").id
    _customer(session, "Alt", next_contact_date="2026-06-01", priority=1)
    session.add(Product(name="Spezi", unit="Kiste", standard_price_cents=1880, default_deposit_cents=330, is_active=True))
    session.commit()
    panel = DatenpflegePanel(session_factory=lambda: session)
    panel.refresh()
    labels = [panel.gap_table.item(row, 0).text() for row in range(panel.gap_table.rowCount())]
    assert labels[0] == "Zahlart fehlt" and panel.gap_table.item(0, 1).text() == "2"
    panel.gap_table.selectRow(0)
    assert panel.entry_table.rowCount() == 2

    previews = []
    monkeypatch.setattr(panel, "confirm_preview", lambda title, intro, headers, rows: previews.append((title, rows)) or False)
    panel.take_over_self_reporting()
    session.expire_all()
    assert previews[-1][1] == [("Selbst", "meldet sich")] and not session.get(Customer, selbst_id).self_reporting  # abgebrochen
    monkeypatch.setattr(panel, "confirm_preview", lambda title, intro, headers, rows: True)
    panel.take_over_self_reporting()
    session.expire_all()
    assert session.get(Customer, selbst_id).self_reporting

    panel.distribute_follow_ups()
    session.expire_all()
    assert session.query(Customer).filter_by(name="Alt").one().next_contact_date > "2026-10-01"

    monkeypatch.setattr(panel, "ask_deposit_stages", lambda candidates, current: [310, 330])
    panel.choose_deposit_stages()
    assert get_deposit_stages(session) == (310, 330)


def test_many_points_of_one_kind_become_one_line(session, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    customer = _customer(session, "Cafe Nord", payment_method="Bar")
    for index in range(5):
        create_document(
            session,
            DocumentCreate(customer_id=customer.id, document_type="Rechnung", document_number=f"RE-{index}",
                           delivery_date="2026-10-01", document_date="2026-10-01",
                           line_items=[DocumentLineItem(name="Wasser", quantity=1, unit_price_cents=1000)]),
            assets=set(),
        )
    points = [point for point in heute_zu_klaeren(session, TODAY) if point.kind == "rechnung_ohne_pdf"]
    assert len(points) == 1
    assert points[0].title == "5 Rechnungen ohne PDF" and points[0].target == "archive_no_pdf"
