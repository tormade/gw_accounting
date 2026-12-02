"""Paket B aus Christianes Feedback vom 30.11.2026.

- WISAG: Bestell-Nr. und Komm.-Nr. stehen schon auf dem Lieferschein (und auf der Rechnung).
- Abweichende Lieferadressen standen bisher nur in der Excel-Datei des Kunden: In der
  Pruefliste laesst sich die Excel-Adresse als Lieferanschrift uebernehmen.
"""

from pathlib import Path

from pypdf import PdfReader

from getraenkeladen_tool.kern.regeln.rechnungsbezug import Rechnungsbezug, belegkopf_angaben
from getraenkeladen_tool.models import Customer, OnboardingIssue
from getraenkeladen_tool.schemas import CustomerCreate, OrderCreate, OrderLineCreate, ProductCreate
from getraenkeladen_tool.services.checklist_service import resolve_customer_conflict
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.order_service import create_order, create_order_delivery_order, create_order_invoice
from getraenkeladen_tool.services.product_service import create_product


def _pdf_text(path) -> str:
    return "".join(page.extract_text() for page in PdfReader(path).pages)


# --- Kernregel -------------------------------------------------------------------


def test_lieferschein_kopf_nur_bestell_und_kommissionsnummer():
    bezug = Rechnungsbezug.aus(kostenstelle="1234567")
    assert belegkopf_angaben("Lieferschein", bezug, "8878323", "7837125502") == (
        "Ihre Bestellnr.: 8878323",
        "Komm.-Nr.: 7837125502",
    )


def test_rechnung_kopf_mit_kommissionsnummer_hinter_der_bestellnummer():
    bezug = Rechnungsbezug.aus(bestellnummer="8878323", kostenstelle="1234567")
    assert belegkopf_angaben("Rechnung", bezug, None, "7837125502") == (
        "Ihre Bestellnr.: 8878323",
        "Komm.-Nr.: 7837125502",
        "Kostenstelle: 1234567",
    )


def test_ohne_nummern_kein_kopf():
    assert belegkopf_angaben("Lieferschein", Rechnungsbezug(), " ", None) == ()


# --- Belegfluss ------------------------------------------------------------------


def test_wisag_lieferschein_und_rechnung_tragen_beide_nummern(session, tmp_path: Path):
    customer = create_customer(
        session,
        CustomerCreate(
            name="WISAG Produktionsservice GmbH",
            folder_path=str(tmp_path / "Kunden" / "WISAG"),
            address="Mittenheimer Straße 68, 85764 Oberschleißheim",
            payment_method="Überweisung",
        ),
    )
    product = create_product(
        session, ProductCreate(name="Adelh. Sanft 12x0,5 PET", unit="Kiste", standard_price_cents=885, default_deposit_cents=330)
    )
    order = create_order(
        session,
        OrderCreate(
            order_number="B-WISAG-1",
            customer_id=customer.id,
            order_date="2026-11-26",
            delivery_date="2026-11-26",
            customer_order_reference="8878323",
            commission_number=" 7837125502 ",
            lines=[OrderLineCreate(product_id=product.id, quantity=10)],
        ),
    )
    assert order.commission_number == "7837125502"

    note = create_order_delivery_order(session, order.id, "LS-WISAG-1")
    text = _pdf_text(note.pdf_path)
    assert "Ihre Bestellnr.: 8878323" in text
    assert "Komm.-Nr.: 7837125502" in text
    assert note.commission_number == "7837125502"

    invoice = create_order_invoice(session, order.id, "2611622")
    text = _pdf_text(invoice.pdf_path)
    assert "Ihre Bestellnr.: 8878323" in text
    assert "Komm.-Nr.: 7837125502" in text


# --- Pruefliste: Excel-Adresse als Lieferanschrift ---------------------------------


def _address_conflict(session) -> OnboardingIssue:
    session.add(
        Customer(
            name="Acrelec GmbH",
            folder_path="Kunden/Acrelec",
            address="Einsteinstr. 12, 85716 Unterschleißheim",
            is_active=True,
        )
    )
    issue = OnboardingIssue(
        customer_name="Acrelec GmbH",
        source_file="Kunden/Acrelec/RE 2611645.xlsx",
        issue_type="merge_conflict",
        field_name="address",
        list_value="Einsteinstr. 12, 85716 Unterschleißheim",
        folder_value="Gutenbergstr. 5, 85716 Unterschleißheim",
        message="address unterscheidet sich.",
        status="offen",
        created_at="2026-11-30T10:00:00",
    )
    session.add(issue)
    session.commit()
    return issue


def test_pruefliste_macht_excel_adresse_zur_lieferanschrift(session):
    issue = _address_conflict(session)

    resolved = resolve_customer_conflict(session, issue.id, "delivery")

    customer = session.query(Customer).filter_by(name="Acrelec GmbH").one()
    assert resolved.status == "erledigt"
    assert customer.address == "Einsteinstr. 12, 85716 Unterschleißheim"
    assert customer.delivery_address == "Gutenbergstr. 5, 85716 Unterschleißheim"


def test_pruefliste_zeigt_die_knoepfe_fuer_kundendaten():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.checklist_panel import ChecklistPanel

    panel = ChecklistPanel(session_factory=None)
    panel._set_issue_action_visibility("merge_conflict", "address")
    assert not panel.use_folder_value_button.isHidden()
    assert not panel.use_as_delivery_address_button.isHidden()
    panel._set_issue_action_visibility("merge_conflict", "phone")
    assert panel.use_as_delivery_address_button.isHidden()
    panel._set_issue_action_visibility("product_match")
    assert not panel.confirm_product_alias_button.isHidden()
