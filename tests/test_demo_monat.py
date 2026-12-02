"""Demo-Datenbestand: ein Monat Arbeit (November 2026) fuer Vorfuehrung und Smoke."""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select

from getraenkeladen_tool.models import Customer, CustomerContact, Document, OpenItem, Order
from getraenkeladen_tool.services.demo_monat_service import DEMO_HEUTE, demo_monat_anlegen
from getraenkeladen_tool.services.erinnerung_service import faellige_erinnerungen


@pytest.fixture
def demo(session, tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return demo_monat_anlegen(session)


def _anzahl(session, document_type: str) -> int:
    return session.scalar(select(func.count(Document.id)).where(Document.document_type == document_type))


def test_monat_mit_kunden_belegen_und_zahlungen(session, demo):
    assert demo.kunden == 12
    assert session.scalar(select(func.count(Customer.id)).where(Customer.is_active == False)) == 1  # noqa: E712
    assert demo.rechnungen >= 25
    assert demo.lieferscheine > demo.rechnungen  # heutige Lieferungen noch ohne Rechnung
    assert _anzahl(session, "Rechnung") == demo.rechnungen + demo.gutschriften
    assert _anzahl(session, "Gutschrift") == 1
    assert demo.zahlungen > demo.rechnungen // 2
    assert 3 <= demo.offene_posten < demo.rechnungen


def test_alle_belege_liegen_im_november_oder_heute(session, demo):
    for document in session.scalars(select(Document)):
        datum = document.document_date or document.delivery_date
        assert "2026-11-02" <= datum <= DEMO_HEUTE.isoformat(), document.document_number
        assert Path(document.pdf_path).exists()


def test_besondere_faelle(session, demo):
    statuses = {item.status for item in session.scalars(select(OpenItem))}
    assert {"bezahlt", "offen", "teilbezahlt", "storniert"} <= statuses
    netto = session.scalars(select(Document).where(Document.prices_net == True)).all()  # noqa: E712
    assert netto and all(doc.customer.prices_net for doc in netto)
    assert session.scalar(select(func.count(Document.id)).where(Document.commission_number.is_not(None))) > 0
    assert session.scalar(select(func.count(Document.id)).where(Document.delivery_address.is_not(None))) > 0
    # Der TSV hat die erste Rechnung nicht bezahlt -> Zahlungserinnerung faellig.
    assert any(r.customer_name.startswith("TSV") for r in faellige_erinnerungen(session, today=DEMO_HEUTE))


def test_geplante_bestellungen_und_wiedervorlagen(session, demo):
    geplant = session.scalars(select(Order).where(Order.status == "geplant")).all()
    assert geplant and all(order.delivery_date > DEMO_HEUTE.isoformat() for order in geplant)
    kontakte = session.scalars(select(CustomerContact)).all()
    assert all(kontakt.contact_date <= DEMO_HEUTE.isoformat() for kontakt in kontakte)
    assert {kontakt.result for kontakt in kontakte} >= {"bestellt", "nicht_erreicht", "rueckruf", "kein_bedarf"}


def test_nicht_in_eine_datenbank_mit_belegen(session, demo):
    with pytest.raises(ValueError, match="schon Belege"):
        demo_monat_anlegen(session)
