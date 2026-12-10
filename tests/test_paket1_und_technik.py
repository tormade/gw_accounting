"""Tests fuer Paket 1 (Morgen-Stapel, Sammel-Mail, QR-Ruecklauf, Abo-Schutz)
und Abschnitt 3 (Strg+K Schnellsuche, Excel-Tippen, Live-Sync, strukturierte Adressen,
Preisaenderungs-Assistent)."""

from datetime import date, timedelta
from email import policy
from email.parser import BytesParser
from pathlib import Path

from pypdf import PdfReader
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QAbstractItemView, QApplication, QTableWidget, QTableWidgetItem
from sqlalchemy import create_engine, inspect, text

from getraenkeladen_tool.kern.regeln.adresse import fasse_adresse_zusammen, zerlege_adresse
from getraenkeladen_tool.kern.regeln.scan import lieferschein_qr_payload, parse_lieferschein_scan
from getraenkeladen_tool.migrations import migration_20_adresse_und_aboschutz
from getraenkeladen_tool.models import (
    CustomerAssortmentItem,
    DocumentEvent,
    MasterDataChange,
    OpenItem,
)
from getraenkeladen_tool.schemas import CustomerCreate, OrderCreate, OrderLineCreate, ProductCreate
from getraenkeladen_tool.services.abo_service import (
    abo_bestellungen_anlegen,
    copy_last_order_to_abo_items,
    faellige_abo_vorschlaege,
    list_abo_items,
    suggest_abo_delivery_date,
)
from getraenkeladen_tool.services.arbeitsplatz_service import database_change_token
from getraenkeladen_tool.services.customer_service import create_customer, update_customer
from getraenkeladen_tool.services.erinnerung_service import (
    erinnerungen_als_mail_entwuerfe,
    faellige_erinnerungen,
)
from getraenkeladen_tool.services.order_service import (
    create_order,
    create_order_delivery_order,
    create_order_invoice,
)
from getraenkeladen_tool.services.pdf_service import build_document_pdf
from getraenkeladen_tool.services.price_update_service import (
    apply_bulk_price_change,
    preview_bulk_price_change,
)
from getraenkeladen_tool.services.product_service import create_product
from getraenkeladen_tool.services.quick_search_service import quick_search
from getraenkeladen_tool.services.rechnungsmail_service import sammel_rechnungsmail_entwuerfe
from getraenkeladen_tool.services.report_service import list_contacts_due_until
from getraenkeladen_tool.services.sammellieferschein_service import (
    sammel_lieferschein_vorschau,
    sammel_lieferscheine_erstellen,
)
from getraenkeladen_tool.ui.components.excel_table import configure_excel_typing


def _app():
    return QApplication.instance() or QApplication([])


# --- 1. Strukturierte Adressen & Migration 20 -----------------------------------------


def test_structured_address_sync_both_directions(session, tmp_path: Path):
    assert zerlege_adresse("Marktplatz 4, 85354 Freising") == ("Marktplatz 4", "85354", "Freising")
    assert fasse_adresse_zusammen("Hauptstr. 1", "85368", "Moosburg") == "Hauptstr. 1, 85368 Moosburg"

    c1 = create_customer(
        session,
        CustomerCreate(
            name="Bäckerei A",
            folder_path=str(tmp_path / "A"),
            street="Hauptstr. 1",
            postal_code="85368",
            city="Moosburg",
        ),
    )
    assert c1.address == "Hauptstr. 1, 85368 Moosburg"
    assert (c1.street, c1.postal_code, c1.city) == ("Hauptstr. 1", "85368", "Moosburg")

    c2 = create_customer(
        session,
        CustomerCreate(
            name="Café B",
            folder_path=str(tmp_path / "B"),
            address="Marktplatz 4, 85354 Freising",
        ),
    )
    assert (c2.street, c2.postal_code, c2.city) == ("Marktplatz 4", "85354", "Freising")

    updated = update_customer(
        session,
        c2.id,
        CustomerCreate(
            name="Café B",
            folder_path=str(tmp_path / "B"),
            street="Neue Str. 9",
            postal_code="85406",
            city="Zolling",
        ),
    )
    assert updated.address == "Neue Str. 9, 85406 Zolling"


def test_migration_20_backfills_address_and_creates_abo_table(tmp_path: Path):
    db_file = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{db_file}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE customers (id INTEGER PRIMARY KEY, name VARCHAR(200), address TEXT)"))
        conn.execute(text("CREATE TABLE products (id INTEGER PRIMARY KEY, name VARCHAR(200))"))
        conn.execute(text("INSERT INTO customers (id, name, address) VALUES (1, 'Karl', 'Dorfstr. 5, 85354 Freising')"))
        migration_20_adresse_und_aboschutz(conn)

        cols = {c["name"] for c in inspect(conn).get_columns("customers")}
        assert {"street", "postal_code", "city", "pause_until", "abo_weekday"} <= cols
        assert "customer_abo_items" in set(inspect(conn).get_table_names())
        row = conn.execute(text("SELECT street, postal_code, city FROM customers WHERE id = 1")).fetchone()
        assert row == ("Dorfstr. 5", "85354", "Freising")
    engine.dispose()


# --- 2. Abo-Schutz & Urlaubspause ------------------------------------------------------


def test_abo_pause_and_fixed_template_protect_from_special_orders(session, tmp_path: Path):
    today = date(2026, 12, 10)
    wasser = create_product(
        session, ProductCreate(name="Wasser 12x0,7", unit="Kiste", standard_price_cents=690, default_deposit_cents=330)
    )
    bier = create_product(
        session, ProductCreate(name="Helles 20x0,5", unit="Kiste", standard_price_cents=1890, default_deposit_cents=310)
    )
    customer = create_customer(
        session,
        CustomerCreate(
            name="Praxis Sonnenschein",
            folder_path=str(tmp_path / "Praxis"),
            abo_active=True,
            abo_weekday=3,  # Donnerstag
            next_contact_date=today.isoformat(),
        ),
    )
    # 1. Normale Standard-Bestellung als feste Abo-Vorlage speichern
    std_order = create_order(
        session,
        OrderCreate(
            order_number="AUF-STD",
            customer_id=customer.id,
            order_date="2026-11-20",
            delivery_date="2026-11-20",
            status="fakturiert",
            lines=[OrderLineCreate(product_id=wasser.id, quantity=3, deposit_cents=330)],
        ),
    )
    assert std_order.id
    saved_tpl = copy_last_order_to_abo_items(session, customer.id)
    assert len(saved_tpl) == 1 and saved_tpl[0].quantity == 3
    assert len(list_abo_items(session, customer.id)) == 1

    # 2. Spaetere einmalige Sommerfest-Sonderbestellung (20 Kisten Bier!)
    create_order(
        session,
        OrderCreate(
            order_number="AUF-FEST",
            customer_id=customer.id,
            order_date="2026-12-01",
            delivery_date="2026-12-01",
            status="fakturiert",
            lines=[OrderLineCreate(product_id=bier.id, quantity=20, deposit_cents=310)],
        ),
    )
    # Naechsten Kontakt wieder auf heute setzen (Faelligkeitszeitpunkt simulieren)
    customer.next_contact_date = today.isoformat()
    session.commit()

    # 3. Abo-Vorschlag muss die feste Vorlage (3x Wasser) nutzen, NICHT die 20x Bier!
    proposals = faellige_abo_vorschlaege(session, today=today)
    assert len(proposals) == 1
    assert proposals[0].source_label == "Feste Abo-Vorlage"
    assert "3 × Wasser" in proposals[0].summary
    assert "Helles" not in proposals[0].summary

    # 4. Urlaubspause bis 2026-12-20 blendet Kunde aus Abo und Anrufliste aus
    customer.pause_until = "2026-12-20"
    session.commit()
    assert faellige_abo_vorschlaege(session, today=today) == []
    assert all(c.id != customer.id for c in list_contacts_due_until(session, today.isoformat()))

    # Nach Ablauf der Pause (21.12.) taucht er wieder auf
    after_pause = date(2026, 12, 21)
    assert len(faellige_abo_vorschlaege(session, today=after_pause)) == 1
    created = abo_bestellungen_anlegen(session, [customer.id], "2026-12-24", today=after_pause)
    assert len(created) == 1
    assert len(created[0].lines) == 1 and created[0].lines[0].product_id == wasser.id and created[0].lines[0].quantity == 3

    # Wochentag-Vorschlag: 10.12.2026 ist Donnerstag (3) -> Montag (0) ist 14.12.2026
    assert suggest_abo_delivery_date(0, today=today) == "2026-12-14"
    assert suggest_abo_delivery_date(3, today=today) == "2026-12-10"


# --- 3. Morgen-Stapel (Sammel-Lieferscheine) -------------------------------------------


def test_sammel_lieferscheine_creates_notes_with_fee_and_surcharge(session, tmp_path: Path):
    wasser = create_product(
        session, ProductCreate(name="Wasser", unit="Kiste", standard_price_cents=1000, default_deposit_cents=310)
    )
    c_small = create_customer(
        session,
        CustomerCreate(
            name="Kanzlei Klein",
            folder_path=str(tmp_path / "Klein"),
            address="Markt 1, 85354 Freising",
            surcharge_label="Stockwerkszuschlag",
            surcharge_cents=200,
        ),
    )
    c_nofee = create_customer(
        session,
        CustomerCreate(
            name="Gasthof Groß",
            folder_path=str(tmp_path / "Gross"),
            address="Dorf 2, 85354 Freising",
            no_delivery_fee=True,
        ),
    )
    create_order(
        session,
        OrderCreate(
            order_number="AUF-1",
            customer_id=c_small.id,
            order_date="2026-12-10",
            delivery_date="2026-12-10",
            lines=[OrderLineCreate(product_id=wasser.id, quantity=2, deposit_cents=310)],
        ),
    )
    create_order(
        session,
        OrderCreate(
            order_number="AUF-2",
            customer_id=c_nofee.id,
            order_date="2026-12-10",
            delivery_date="2026-12-10",
            lines=[OrderLineCreate(product_id=wasser.id, quantity=2, deposit_cents=310)],
        ),
    )

    proposals = sammel_lieferschein_vorschau(session, "2026-12-10")
    assert len(proposals) == 2
    by_name = {p.customer_name: p for p in proposals}
    assert by_name["Kanzlei Klein"].delivery_fee_enabled is True
    assert "Stockwerkszuschlag" in by_name["Kanzlei Klein"].hint
    assert by_name["Gasthof Groß"].delivery_fee_enabled is False

    created = sammel_lieferscheine_erstellen(session, proposals, assets={"pdf"})
    assert len(created) == 2
    assert created[0].document_number != created[1].document_number
    for doc in created:
        assert Path(doc.pdf_path).exists()
    # Zuschlag wurde sauber als surcharge-Snapshot gespeichert
    klein_doc = next(d for d in created if d.customer_id == c_small.id)
    assert any(line.line_type == "surcharge" and line.name == "Stockwerkszuschlag" for line in klein_doc.lines)


# --- 4. Sammel-Mail & Zahlungserinnerung per E-Mail ------------------------------------


def test_sammel_mail_and_email_reminders(session, tmp_path: Path):
    wasser = create_product(
        session, ProductCreate(name="Wasser", unit="Kiste", standard_price_cents=1000, default_deposit_cents=0)
    )
    c_mail = create_customer(
        session,
        CustomerCreate(
            name="Büro Mail",
            folder_path=str(tmp_path / "Mail"),
            payment_method="Überweisung",
            invoice_email="fibu@buero-mail.de",
        ),
    )
    c_nomail = create_customer(
        session,
        CustomerCreate(
            name="Privat OhneMail",
            folder_path=str(tmp_path / "Ohne"),
            payment_method="Überweisung",
        ),
    )
    o1 = create_order(
        session,
        OrderCreate(
            order_number="AUF-M1",
            customer_id=c_mail.id,
            order_date="2026-11-01",
            delivery_date="2026-11-01",
            lines=[OrderLineCreate(product_id=wasser.id, quantity=2)],
        ),
    )
    o2 = create_order(
        session,
        OrderCreate(
            order_number="AUF-M2",
            customer_id=c_nomail.id,
            order_date="2026-11-01",
            delivery_date="2026-11-01",
            lines=[OrderLineCreate(product_id=wasser.id, quantity=1)],
        ),
    )
    inv1 = create_order_invoice(session, o1.id, "RE-2026-M1", document_date="2026-11-01", assets={"pdf"})
    inv2 = create_order_invoice(session, o2.id, "RE-2026-M2", document_date="2026-11-01", assets={"pdf"})

    mail_dir = tmp_path / "mails"
    batch_res = sammel_rechnungsmail_entwuerfe(session, [inv1.id, inv2.id], ziel_ordner=mail_dir)
    assert len(batch_res.erstellt) == 1
    assert len(batch_res.ohne_mail) == 1
    eml = BytesParser(policy=policy.default).parsebytes(batch_res.erstellt[0].read_bytes())
    assert eml["To"] == "fibu@buero-mail.de"
    assert eml["X-Unsent"] == "1"
    assert any(part.get_content_type() == "application/pdf" for part in eml.iter_attachments())

    # Zahlungserinnerung per E-Mail (faellig am 08.11., heute 10.12. -> > 14 Tage ueberfaellig)
    due = faellige_erinnerungen(session, today=date(2026, 12, 10))
    assert len(due) == 2
    by_nr = {d.document_number: d for d in due}
    assert by_nr["RE-2026-M1"].email == "fibu@buero-mail.de"
    assert by_nr["RE-2026-M2"].email is None

    rem_dir = tmp_path / "rem_mails"
    rem_res = erinnerungen_als_mail_entwuerfe(session, due, ziel_ordner=rem_dir, today=date(2026, 12, 10))
    assert len(rem_res.erstellt) == 1
    assert len(rem_res.ohne_mail) == 1
    rem_eml = BytesParser(policy=policy.default).parsebytes(rem_res.erstellt[0].read_bytes())
    assert "Zahlungserinnerung" in rem_eml["Subject"]
    assert rem_eml["X-Unsent"] == "1"
    assert any(part.get_content_type() == "application/pdf" for part in rem_eml.iter_attachments())
    events = session.query(DocumentEvent).filter(DocumentEvent.document_id == inv1.id, DocumentEvent.event == "erinnerung").all()
    assert len(events) == 1 and "E-Mail" in events[0].detail


# --- 5. QR-Code auf Lieferschein, Schnellsuche & Excel-Tippen --------------------------


def test_delivery_note_pdf_with_qr_stays_single_page_and_quick_search_finds_return(session, tmp_path: Path):
    assert lieferschein_qr_payload("LS-2026-42") == "GW-LS:LS-2026-42"
    assert parse_lieferschein_scan("  gw-ls:LS-2026-42 ") == "LS-2026-42"
    assert parse_lieferschein_scan("LS-2026-42") is None

    pdf_path = tmp_path / "ls.pdf"
    build_document_pdf(
        output_path=pdf_path,
        document_title="Lieferschein",
        customer_name="Metzgerei Karl",
        document_number="LS-2026-42",
        line_items=[
            {"name": f"Artikel {i}", "quantity": 1, "unit_price_cents": 1000, "deposit_cents": 310}
            for i in range(1, 16)
        ],
        document_date="2026-12-10",
    )
    reader = PdfReader(str(pdf_path))
    assert len(reader.pages) == 1

    # Quick Search erkennt QR-Scan und springt direkt auf offenen Ruecklauf
    wasser = create_product(
        session, ProductCreate(name="Wasser", unit="Kiste", standard_price_cents=1000, default_deposit_cents=310)
    )
    customer = create_customer(
        session, CustomerCreate(name="Gasthof Linde", folder_path=str(tmp_path / "Linde"), phone="08161 999")
    )
    order = create_order(
        session,
        OrderCreate(
            order_number="AUF-QR-1",
            customer_id=customer.id,
            order_date="2026-12-10",
            delivery_date="2026-12-10",
            lines=[OrderLineCreate(product_id=wasser.id, quantity=3, deposit_cents=310)],
        ),
    )
    create_order_delivery_order(session, order.id, "LS-2026-QR99", assets=set())

    scan_hits = quick_search(session, "GW-LS:LS-2026-QR99")
    assert len(scan_hits) == 1
    assert scan_hits[0].kind == "return_open"
    assert scan_hits[0].entity_id == order.id

    text_hits = quick_search(session, "Linde")
    assert any(h.kind == "customer" and h.entity_id == customer.id for h in text_hits)
    assert any(h.kind == "order" and h.entity_id == order.id for h in text_hits)


def test_excel_typing_triggers_and_live_sync_token(tmp_path: Path):
    _app()
    table = QTableWidget(3, 2)
    for row in range(3):
        table.setItem(row, 0, QTableWidgetItem(f"Item {row}"))
        table.setItem(row, 1, QTableWidgetItem("1"))
    configure_excel_typing(table, {1})
    assert bool(table.editTriggers() & QAbstractItemView.EditTrigger.AnyKeyPressed)

    table.setCurrentCell(0, 1)
    event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(table, event)
    QApplication.processEvents()
    assert table.currentRow() == 1 and table.currentColumn() == 1

    # Mehrplatz-Live-Sync Fingerabdruck
    db_file = tmp_path / "sync.db"
    db_file.write_bytes(b"v1")
    t1 = database_change_token(db_file)
    db_file.write_bytes(b"v1-longer-update")
    t2 = database_change_token(db_file)
    assert t1 is not None and t2 is not None and t1 != t2


# --- 6. Preisaenderungs-Assistent (Brauerei-Preiserhoehung) ----------------------------


def test_bulk_price_update_preview_and_audit(session, tmp_path: Path):
    helles = create_product(
        session, ProductCreate(name="Helles 20x0,5", unit="Kiste", standard_price_cents=1890, default_deposit_cents=310)
    )
    weissbier = create_product(
        session, ProductCreate(name="Weißbier 20x0,5", unit="Kiste", standard_price_cents=1990, default_deposit_cents=310)
    )
    customer = create_customer(session, CustomerCreate(name="Stammkunde", folder_path=str(tmp_path / "Stamm")))
    session.add(
        CustomerAssortmentItem(
            customer_id=customer.id,
            product_id=helles.id,
            source_product_name=helles.name,
            last_quantity=5,
            last_unit_price_cents=1790,
            last_deposit_cents=310,
            price_decision="excel",
        )
    )
    session.commit()
    create_order(
        session,
        OrderCreate(
            order_number="AUF-PREIS-1",
            customer_id=customer.id,
            order_date="2026-12-10",
            delivery_date="2026-12-11",
            lines=[OrderLineCreate(product_id=helles.id, quantity=4, deposit_cents=310)],
        ),
    )

    previews_euro = preview_bulk_price_change(session, [helles.id, weissbier.id], delta_cents=50)
    by_id = {p.product_id: p for p in previews_euro}
    assert by_id[helles.id].new_price_cents == 1940
    assert by_id[helles.id].custom_price_customers == ["Stammkunde"]
    assert by_id[helles.id].open_order_count == 1
    assert by_id[weissbier.id].new_price_cents == 2040

    # Prozent-Test: 1890 * 1.05 = 1984.5 -> kaufmaennisch 1985
    previews_pct = preview_bulk_price_change(session, [helles.id], percent=5.0)
    assert previews_pct[0].new_price_cents == 1985

    changed = apply_bulk_price_change(session, previews_euro)
    assert changed == 2
    session.refresh(helles)
    session.refresh(weissbier)
    assert helles.standard_price_cents == 1940
    assert weissbier.standard_price_cents == 2040

    # Aenderungen stehen im Audit-Log (rueckgaengig machbar)
    logs = session.query(MasterDataChange).filter(
        MasterDataChange.entity_type == "product",
        MasterDataChange.field_name == "standard_price_cents",
    ).all()
    assert len(logs) == 2
