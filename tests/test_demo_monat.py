"""Demo-Datenbestand: ein ganzes Geschaeftsjahr 2026 fuer Vorfuehrung und Smoke.

Der Lauf ueber ein Jahr ist teuer; er wird je Modul einmal angelegt. PDF/Excel
entstehen im Test nur fuer den letzten Monat (``dateien_ab``), im Skript fuer alle.
"""

from datetime import date, timedelta
import os
from pathlib import Path
import re

import pytest
from sqlalchemy import func, select

from getraenkeladen_tool.config import AppConfig
from getraenkeladen_tool.db import bootstrap_database, create_session_factory
from getraenkeladen_tool.models import Customer, CustomerContact, Document, OpenItem, Order, Product
from getraenkeladen_tool.schemas import CustomerCreate
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.services.demo_monat_service import (
    DEMO_HEUTE,
    DEMO_START,
    FEIERTAGE,
    demo_daten_entfernen,
    demo_geschaeftsjahr_anlegen,
)
from getraenkeladen_tool.services.erinnerung_service import faellige_erinnerungen

DATEIEN_AB = DEMO_HEUTE - timedelta(days=30)


@pytest.fixture(scope="module")
def jahr(tmp_path_factory):
    ordner = tmp_path_factory.mktemp("demo_jahr")
    config = AppConfig(base_dir=ordner)
    bootstrap_database(config)
    session = create_session_factory(config)()
    vorher = Path.cwd()
    os.chdir(ordner)
    try:
        ergebnis = demo_geschaeftsjahr_anlegen(session, dateien_ab=DATEIEN_AB)
        yield session, ergebnis
    finally:
        os.chdir(vorher)
        session.close()


def _belege(session, document_type: str) -> list[Document]:
    return list(
        session.scalars(select(Document).where(Document.document_type == document_type).order_by(Document.id))
    )


def test_geschaeftsjahr_von_januar_bis_heute(jahr):
    session, demo = jahr
    assert DEMO_START == date(2026, 1, 2) and DEMO_HEUTE == date(2026, 12, 2)
    assert demo.kunden == 12
    assert session.scalar(select(func.count(Customer.id)).where(Customer.is_active == False)) == 1  # noqa: E712
    rechnungen = _belege(session, "Rechnung")
    monate = {beleg.document_date[:7] for beleg in rechnungen}
    assert monate == {f"2026-{monat:02d}" for monat in range(1, 13)}
    assert demo.rechnungen >= 300
    assert demo.lieferscheine > demo.rechnungen  # heutige Lieferungen noch ohne Rechnung
    for beleg in session.scalars(select(Document)):
        assert DEMO_START.isoformat() <= (beleg.document_date or beleg.delivery_date) <= DEMO_HEUTE.isoformat()


@pytest.mark.parametrize(("belegart", "kuerzel"), [("Rechnung", "RE"), ("Lieferschein", "LS"), ("Gutschrift", "GS")])
def test_nummern_fortlaufend_im_neuen_format(jahr, belegart, kuerzel):
    session, _demo = jahr
    belege = _belege(session, belegart)
    nummern = [beleg.document_number for beleg in belege]
    assert nummern == [f"{kuerzel}-2026-{zaehler:06d}" for zaehler in range(1, len(belege) + 1)]
    daten = [beleg.document_date or beleg.delivery_date for beleg in belege]
    assert daten == sorted(daten)  # Nummer und Datum laufen gemeinsam


def test_keine_lieferung_an_feiertagen_oder_wochenenden(jahr):
    session, _demo = jahr
    for beleg in _belege(session, "Lieferschein"):
        tag = date.fromisoformat(beleg.delivery_date)
        assert tag.weekday() < 5 and tag not in FEIERTAGE, beleg.document_number


def test_kita_pausiert_im_august_und_baeckerei_endet_im_oktober(jahr):
    session, _demo = jahr

    def liefertage(name):
        kunde = session.scalar(select(Customer).where(Customer.name.startswith(name)))
        return [beleg.delivery_date for beleg in _belege(session, "Lieferschein") if beleg.customer_id == kunde.id]

    assert not [tag for tag in liefertage("Kindergarten") if tag.startswith("2026-08")]
    baeckerei = liefertage("Bäckerei Moser")
    assert baeckerei and max(baeckerei) <= "2026-10-31"


def test_sommer_bringt_mehr_bier(jahr):
    session, _demo = jahr
    kunde = session.scalar(select(Customer).where(Customer.name == "TSV Zolling e.V."))

    def kisten(monate):
        orders = session.scalars(select(Order).where(Order.customer_id == kunde.id)).all()
        return sum(
            line.quantity
            for order in orders
            if order.delivery_date[5:7] in monate
            for line in order.lines
            if "Hell" in (line.product_name or "")
        ) / max(1, sum(1 for order in orders if order.delivery_date[5:7] in monate))

    assert kisten({"06", "07", "08"}) > kisten({"01", "02", "11"})


def test_besondere_faelle_im_herbst(jahr):
    session, demo = jahr
    statuses = {item.status for item in session.scalars(select(OpenItem))}
    assert {"bezahlt", "offen", "teilbezahlt", "storniert"} <= statuses
    assert 3 <= demo.offene_posten <= 40  # fast alles ist bezahlt
    erinnerungen = faellige_erinnerungen(session, today=DEMO_HEUTE)
    assert any(r.customer_name.startswith("TSV") for r in erinnerungen)
    netto = session.scalars(select(Document).where(Document.prices_net == True)).all()  # noqa: E712
    assert netto and all(doc.customer.prices_net for doc in netto)
    assert session.scalar(select(func.count(Document.id)).where(Document.commission_number.is_not(None))) > 0
    assert session.scalar(select(func.count(Document.id)).where(Document.delivery_address.is_not(None))) > 0


def test_dateien_ab_dem_stichtag(jahr):
    session, _demo = jahr
    for beleg in session.scalars(select(Document).where(Document.document_type != "Lieferschein")):
        if (beleg.document_date or "") >= DATEIEN_AB.isoformat():
            assert Path(beleg.pdf_path).exists(), beleg.document_number


def test_geplante_bestellungen_und_wiedervorlagen(jahr):
    session, _demo = jahr
    geplant = session.scalars(select(Order).where(Order.status == "geplant")).all()
    assert geplant and all(order.delivery_date > DEMO_HEUTE.isoformat() for order in geplant)
    kontakte = session.scalars(select(CustomerContact)).all()
    assert all(kontakt.contact_date <= DEMO_HEUTE.isoformat() for kontakt in kontakte)
    assert {kontakt.result for kontakt in kontakte} >= {"bestellt", "nicht_erreicht", "rueckruf", "kein_bedarf"}


def test_nicht_in_eine_datenbank_mit_belegen(jahr):
    session, _demo = jahr
    with pytest.raises(ValueError, match="schon Belege"):
        demo_geschaeftsjahr_anlegen(session)


# --- Entfernen (eigene Datenbanken, kleiner Zeitraum) ----------------------------------


def _kurz(session, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    demo_geschaeftsjahr_anlegen(session, start=DEMO_HEUTE - timedelta(days=21), dateien_ab=DEMO_HEUTE)


def test_entfernen_raeumt_alle_demo_daten_und_laesst_artikel(session, tmp_path, monkeypatch):
    _kurz(session, tmp_path, monkeypatch)
    artikel = session.scalar(select(func.count(Product.id)))
    entfernt = demo_daten_entfernen(session)
    assert entfernt.kunden == 13 and entfernt.belege > 0
    for modell in (Customer, Document, Order, OpenItem, CustomerContact):
        assert session.scalar(select(func.count(modell.id))) == 0
    assert session.scalar(select(func.count(Product.id))) == artikel
    # Danach laesst sich die Demo neu anlegen.
    demo_geschaeftsjahr_anlegen(session, start=DEMO_HEUTE - timedelta(days=7), dateien_ab=DEMO_HEUTE)
    nummern = [beleg.document_number for beleg in _belege(session, "Rechnung")]
    assert nummern[0] == "RE-2026-000001"


def test_entfernen_verweigert_bei_fremden_kunden(session, tmp_path, monkeypatch):
    _kurz(session, tmp_path, monkeypatch)
    create_customer(session, CustomerCreate(name="Echter Kunde", folder_path="Kunden/Echter Kunde"))
    with pytest.raises(ValueError, match="Echter Kunde"):
        demo_daten_entfernen(session)
    assert session.scalar(select(func.count(Document.id))) > 0


def test_demo_namen_sind_eindeutig():
    from getraenkeladen_tool.services.demo_monat_service import DEMO_KUNDEN

    namen = [demo.stamm.name for demo in DEMO_KUNDEN]
    assert len(namen) == len(set(namen))
    assert all(re.fullmatch(r"[^/\\]+", name) for name in namen)
