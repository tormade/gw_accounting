"""Kunden zusammenfuehren (Dolibarr D17, Entscheidung E9): Dubletten aufloesen statt nur melden.

Leere Felder ergaenzen, Notizen anhaengen, Bestellungen/Belege/Kontakte umhaengen, den
doppelten Kunden archivieren (nicht loeschen) - alles in einem Schritt.
"""

import pytest

from getraenkeladen_tool.kern.regeln.zusammenfuehren import fuehre_felder_zusammen
from getraenkeladen_tool.models import (
    Customer,
    CustomerAssortmentItem,
    CustomerContact,
    Document,
    MasterDataChange,
    Order,
    Product,
)
from getraenkeladen_tool.schemas import OrderCreate, OrderLineCreate
from getraenkeladen_tool.services.kunden_zusammenfuehren_service import merge_customers, preview_merge
from getraenkeladen_tool.services.order_service import create_order


def test_kern_ergaenzt_leere_felder_und_haengt_notizen_an():
    bleibt = {"phone": "", "address": "Hauptstr. 1", "internal_notes": "zahlt bar", "abo_active": False,
              "last_delivery_date": "2026-10-01", "rhythm_weeks": None}
    entfaellt = {"phone": "089 1", "address": "Nebenweg 2", "internal_notes": "Hund im Hof", "abo_active": True,
                 "last_delivery_date": "2026-11-03", "rhythm_weeks": 4}

    ergebnis = fuehre_felder_zusammen(bleibt, entfaellt)

    assert ergebnis.aenderungen == {
        "phone": "089 1",
        "internal_notes": "zahlt bar | Hund im Hof",
        "abo_active": True,
        "last_delivery_date": "2026-11-03",
        "rhythm_weeks": 4,
    }
    # Unterschiedliche Angaben werden nicht geraten: der bleibende Kunde gilt, der Unterschied wird genannt.
    assert ergebnis.unterschiede == {"address": ("Hauptstr. 1", "Nebenweg 2")}


def test_kern_haengt_gleiche_notiz_nicht_doppelt_an():
    ergebnis = fuehre_felder_zusammen({"delivery_notes": "Hintereingang"}, {"delivery_notes": "hintereingang "})
    assert ergebnis.aenderungen == {} and ergebnis.unterschiede == {}


def _two_customers(session):
    keep = Customer(name="Metzgerei Huber", folder_path="Kunden/Huber", customer_number="K-00001",
                    address="Hauptstr. 1", payment_method="SEPA-Lastschrift")
    duplicate = Customer(name="Metzgerei Huber GmbH", folder_path="Kunden/Huber GmbH", customer_number="K-00002",
                         address="Hauptstr. 1", phone="089 77", internal_notes="Hund im Hof",
                         next_contact_date="2026-11-20")
    water = Product(name="Wasser", unit="Kiste", standard_price_cents=690, default_deposit_cents=330)
    beer = Product(name="Helles", unit="Kiste", standard_price_cents=1890, default_deposit_cents=310)
    session.add_all([keep, duplicate, water, beer])
    session.flush()
    order = create_order(
        session,
        OrderCreate(order_number="AUF-1", customer_id=duplicate.id, order_date="2026-11-01", delivery_date="2026-11-01",
                    lines=[OrderLineCreate(product_id=water.id, product_name="Wasser", quantity=2,
                                           unit_price_cents=690, deposit_cents=330)]),
    )
    session.add_all([
        Document(customer_id=duplicate.id, order_id=order.id, document_type="Rechnung", document_number="RE-1",
                 excel_path="a", pdf_path="b", customer_name="Metzgerei Huber GmbH", customer_address="Hauptstr. 1"),
        CustomerContact(customer_id=duplicate.id, contact_date="2026-10-01", result="bestellt", created_at="2026-10-01T09:00"),
        CustomerAssortmentItem(customer_id=keep.id, product_id=water.id, source_product_name="Wasser", last_quantity=4),
        CustomerAssortmentItem(customer_id=duplicate.id, product_id=water.id, source_product_name="Wasser", last_quantity=9),
        CustomerAssortmentItem(customer_id=duplicate.id, product_id=beer.id, source_product_name="Helles", last_quantity=3),
    ])
    session.commit()
    return keep.id, duplicate.id


def test_preview_names_what_will_move_without_changing_anything(session):
    keep_id, duplicate_id = _two_customers(session)

    preview = preview_merge(session, keep_id, duplicate_id)

    # Zwei Kontakte: der eingetragene Anruf und der Eintrag "bestellt" der Bestellung.
    assert (preview.orders, preview.documents, preview.contacts, preview.assortment_items) == (1, 1, 2, 1)
    assert preview.filled_fields == ["Telefon", "Nächster Kontakt", "Interne Notizen", "Letzte Lieferung"]
    assert preview.differences == []
    assert session.get(Customer, duplicate_id).is_active is True
    assert session.query(Order).filter_by(customer_id=duplicate_id).count() == 1


def test_merge_moves_everything_and_archives_the_duplicate(session):
    keep_id, duplicate_id = _two_customers(session)

    merge_customers(session, keep_id, duplicate_id)

    keep, duplicate = session.get(Customer, keep_id), session.get(Customer, duplicate_id)
    assert keep.phone == "089 77" and keep.internal_notes == "Hund im Hof"
    assert keep.payment_method == "SEPA-Lastschrift"
    # Die Wiedervorlage des doppelten Kunden (Lieferung + Rhythmus) geht auf den bleibenden ueber.
    assert keep.next_contact_date == "2026-11-29"
    assert session.query(Order).filter_by(customer_id=keep_id).count() == 1
    assert session.query(Order).filter_by(customer_id=duplicate_id).count() == 0
    document = session.query(Document).one()
    assert document.customer_id == keep_id
    assert document.customer_name == "Metzgerei Huber GmbH"  # der gedruckte Beleg bleibt, wie er war
    assert {contact.customer_id for contact in session.query(CustomerContact)} == {keep_id}
    # Letzte Mengen: Was der bleibende Kunde schon hat, gilt; Neues kommt dazu.
    kept_items = {item.source_product_name: item.last_quantity
                  for item in session.query(CustomerAssortmentItem).filter_by(customer_id=keep_id)}
    assert kept_items == {"Wasser": 4, "Helles": 3}
    # Der doppelte Kunde ist archiviert, nicht geloescht, und steht nicht mehr auf der Anrufliste.
    assert duplicate.is_active is False and duplicate.next_contact_date is None
    assert "Zusammengeführt mit K-00001 Metzgerei Huber" in duplicate.internal_notes
    assert session.query(MasterDataChange).filter_by(entity_type="customer", action="merge").count() >= 1


def test_merge_rejects_same_or_unknown_customer(session):
    keep_id, duplicate_id = _two_customers(session)

    with pytest.raises(ValueError, match="mit sich selbst"):
        merge_customers(session, keep_id, keep_id)
    with pytest.raises(ValueError, match="nicht gefunden"):
        merge_customers(session, keep_id, 9999)
    assert session.get(Customer, duplicate_id).is_active is True


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_customer_list_offers_merging_the_selected_customer(session, monkeypatch):
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    _app()
    keep_id, duplicate_id = _two_customers(session)
    panel = CustomerPanel(session_factory=lambda: session)
    panel.refresh_customers()
    row = next(row for row, customer_id in panel.customer_ids_by_row.items() if customer_id == duplicate_id)
    panel.customers_table.selectRow(row)
    asked: list[tuple[int, str]] = []
    monkeypatch.setattr(panel, "ask_merge_target", lambda remove_id, name: asked.append((remove_id, name)) or keep_id)
    changed: list[bool] = []
    panel.customers_changed.connect(lambda: changed.append(True))

    panel.merge_button.click()

    assert asked == [(duplicate_id, "Metzgerei Huber GmbH")]
    assert session.get(Customer, duplicate_id).is_active is False
    assert session.query(Order).filter_by(customer_id=keep_id).count() == 1
    assert "zusammengeführt" in panel.status_label.text().lower()
    assert changed == [True]


def test_merge_is_cancelled_when_no_target_is_chosen(session, monkeypatch):
    from getraenkeladen_tool.ui.customer_panel import CustomerPanel

    _app()
    _keep_id, duplicate_id = _two_customers(session)
    panel = CustomerPanel(session_factory=lambda: session)
    panel.refresh_customers()
    row = next(row for row, customer_id in panel.customer_ids_by_row.items() if customer_id == duplicate_id)
    panel.customers_table.selectRow(row)
    monkeypatch.setattr(panel, "ask_merge_target", lambda remove_id, name: None)

    panel.merge_button.click()

    assert session.get(Customer, duplicate_id).is_active is True


def test_merge_preview_reads_as_plain_sentences(session):
    from getraenkeladen_tool.ui.kunden_zusammenfuehren_dialog import preview_text

    keep_id, duplicate_id = _two_customers(session)
    text = preview_text(preview_merge(session, keep_id, duplicate_id))

    assert "Es bleibt: Metzgerei Huber." in text
    assert "Archiviert wird: Metzgerei Huber GmbH." in text
    assert "1 Bestellung, 1 Beleg, 2 Kontakteinträge, 1 Artikel der letzten Mengen" in text
    assert "Ergänzt wird beim bleibenden Kunden: Telefon" in text
