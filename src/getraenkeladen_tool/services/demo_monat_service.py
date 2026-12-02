"""Demo-Datenbestand: ein ganzes Geschaeftsjahr mit dem Programm (2.1. bis 2.12.2026).

Fuer Vorfuehrung und Anwender-Smoke. Laeuft ueber dieselben Dienste wie die
Oberflaeche (Bestellung -> Lieferschein -> Rechnung -> Zahlung), damit Belege,
Offene Posten, Wiedervorlagen und Dateien echt entstehen. Kunden sind erfunden
(Mail-Adressen auf ``.example``), Artikel und Preise kommen - wenn vorhanden -
aus der Artikelliste von Winklmeier.

Belegnummern kommen aus dem normalen Nummernvorschlag (RE-2026-000001 ...),
in Datumsreihenfolge. Geliefert wird nicht an Wochenenden und bayerischen
Feiertagen, im Sommer gibt es mehr Bier und Schorle, die Kita pausiert im
August, die Baeckerei Moser schliesst zum 31.10.2026.

Der Ablauf ist fest (Zufall mit festem Startwert): Zwei Laeufe auf leerer
Datenbank ergeben denselben Stand. Auf einer Datenbank mit Belegen laeuft er
nicht, damit nichts mit echten Daten vermischt wird. ``demo_daten_entfernen``
raeumt eine reine Demo-Datenbank wieder leer (Artikel und Einstellungen bleiben).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..kern.regeln.lieferpauschale import lieferpauschale_vorschlag, traeger
from ..kern.regeln.zahlung import ist_bar, ist_sepa
from ..models import (
    Customer,
    CustomerAssortmentItem,
    CustomerContact,
    Document,
    DocumentEvent,
    DocumentLine,
    MasterDataChange,
    OpenItem,
    Order,
    OrderDepositReturn,
    OrderLine,
    Payment,
    Product,
)
from ..schemas import CustomerCreate, DepositReturnCreate, DocumentLineItem, OrderCreate, OrderLineCreate, ProductCreate
from .contact_service import record_contact
from .customer_service import archive_customer, create_customer
from .document_service import cancel_invoice
from .file_naming_service import default_customer_folder
from .master_data_import_service import import_master_data
from .number_suggestion_service import suggest_document_number
from .order_service import _document_line_items, create_order, create_order_delivery_order, create_order_invoice
from .product_service import create_product
from .report_service import record_payment
from .settings_service import get_fee_cents, get_fee_threshold

DEMO_HEUTE = date(2026, 12, 2)
DEMO_START = date(2026, 1, 2)

# Gesetzliche Feiertage Bayern 2026 (Ostersonntag 5.4.2026); an diesen Tagen wird
# nicht geliefert, die Lieferung rutscht auf den naechsten Werktag.
FEIERTAGE = frozenset(
    {
        date(2026, 1, 1), date(2026, 1, 6), date(2026, 4, 3), date(2026, 4, 6), date(2026, 5, 1),
        date(2026, 5, 14), date(2026, 5, 25), date(2026, 6, 4), date(2026, 8, 15), date(2026, 10, 3),
        date(2026, 11, 1), date(2026, 12, 25), date(2026, 12, 26),
    }
)
SOMMER = (6, 7, 8)
# Im Sommer bis zu zwei Kisten mehr von diesen Sorten.
SOMMERSORTEN = ("Hell", "Weiß", "Weisse", "Radler", "Schorle", "Spezi", "Colamix")

# Name, Preis brutto (Cent), Pfand (Cent), MwSt. - Ersatz, falls die Artikelliste fehlt.
ARTIKEL = {
    "Adelholzener Classic 12x0,75 Indi Glas": (870, 330, 19.0),
    "Adelholzener Naturell 12x0,75 Indi Glas": (870, 330, 19.0),
    "Adelholzener Sanft 12x0,75 Indi Glas": (870, 330, 19.0),
    "Adelholzener Apfelschorle 12x1,0 PET": (1680, 480, 19.0),
    "Bionade Holunder 12x0,33": (1480, 246, 19.0),
    "Coca Cola 20x0,5 Glas": (2480, 450, 19.0),
    "Coca Cola Light 20x0,5 Glas": (2480, 450, 19.0),
    "Coca Cola Zero 24x0,33": (2380, 510, 19.0),
    "Fanta 20x0,5 Glas": (2480, 450, 19.0),
    "Paulaner Spezi 20x0,5": (1880, 310, 19.0),
    "Frucade Colamix 20x0,5": (1190, 310, 19.0),
    "Frucade Orangenlimonade 20x0,5": (1190, 310, 19.0),
    "Tegernseer Hell 20x0,5": (2180, 310, 19.0),
    "Tegernseer Spezial 20x0,5": (2180, 310, 19.0),
    "Erdinger Weißbier 20x0,5": (2180, 310, 19.0),
    "Kuchlbauer Weisse 20x0,5": (2180, 310, 19.0),
    "Hacker Pschorr Naturradler alkoholfrei 20x0,5": (2380, 450, 19.0),
    "Lammsbräu alkoholfrei 20x0,5": (2280, 310, 19.0),
    "Leberecht Bio Bergbauern H Milch 3,5%Fett  7%Mwst": (2250, 0, 7.0),
    "Tegernseer Hell KEG Faß 30er": (9300, 3000, 19.0),
}


@dataclass(frozen=True, slots=True)
class DemoKunde:
    stamm: CustomerCreate
    wochentag: int  # 0 = Montag
    sortiment: dict[str, tuple[int, int]]  # Artikel -> (min, max) Kisten
    vormittag: bool = True
    kommission: bool = False
    pausen: tuple[tuple[date, date], ...] = ()  # (von, bis) ohne Lieferung
    bis: date | None = None  # letzte moegliche Lieferung (Betrieb aufgegeben)


@dataclass(slots=True)
class DemoErgebnis:
    kunden: int = 0
    artikel: int = 0
    bestellungen: int = 0
    lieferscheine: int = 0
    rechnungen: int = 0
    gutschriften: int = 0
    zahlungen: int = 0
    offene_posten: int = 0
    hinweise: list[str] = field(default_factory=list)


def _kunde(name: str, **felder) -> CustomerCreate:
    return CustomerCreate(name=name, folder_path=default_customer_folder(name), **felder)


DEMO_KUNDEN: tuple[DemoKunde, ...] = (
    DemoKunde(
        _kunde(
            "Café am Marktplatz",
            address="Marienplatz 7, 85354 Freising",
            phone="08161 123450",
            contact_name="Frau Lindner",
            contact_email="bestellung@cafe-marktplatz.example",
            payment_method="SEPA-Lastschrift",
            rhythm_weeks=1,
            priority=1,
            opening_hours="Di-So 8-18 Uhr",
            delivery_notes="Anlieferung über den Hof, Leergut steht hinter der Küche",
        ),
        wochentag=2,
        sortiment={
            "Adelholzener Naturell 12x0,75 Indi Glas": (3, 6),
            "Adelholzener Sanft 12x0,75 Indi Glas": (2, 4),
            "Bionade Holunder 12x0,33": (1, 2),
            "Paulaner Spezi 20x0,5": (1, 2),
            "Leberecht Bio Bergbauern H Milch 3,5%Fett  7%Mwst": (1, 2),
        },
    ),
    DemoKunde(
        _kunde(
            "Gasthaus Zur Linde",
            address="Hauptstraße 12, 85395 Attenkirchen",
            phone="08168 98760",
            contact_name="Herr Obermaier",
            contact_email="wirt@zurlinde.example",
            payment_method="Überweisung",
            rhythm_weeks=1,
            priority=1,
            no_delivery_fee=True,
            opening_hours="Mi-So ab 11 Uhr, Mo/Di Ruhetag",
            delivery_notes="Nur vormittags, Kellerabgang links",
        ),
        wochentag=3,
        sortiment={
            "Tegernseer Hell 20x0,5": (4, 8),
            "Erdinger Weißbier 20x0,5": (2, 5),
            "Tegernseer Spezial 20x0,5": (1, 3),
            "Coca Cola 20x0,5 Glas": (1, 2),
            "Frucade Orangenlimonade 20x0,5": (1, 2),
            "Adelholzener Classic 12x0,75 Indi Glas": (2, 4),
        },
    ),
    DemoKunde(
        _kunde(
            "Bürotechnik Ampertal GmbH",
            address="Industriestraße 3, 85406 Zolling",
            phone="08167 55120",
            contact_name="Frau Kaiser (Empfang)",
            contact_email="empfang@buerotechnik-ampertal.example",
            invoice_email="buchhaltung@buerotechnik-ampertal.example",
            payment_method="SEPA-Lastschrift",
            rhythm_weeks=2,
            priority=2,
            prices_net=True,
            delivery_address="Lager Halle 2\nGewerbering 9\n85406 Zolling",
            delivery_notes="Bitte an der Warenannahme Halle 2 abgeben",
            buyer_reference="BA-4711",
            order_reference_required=True,
        ),
        wochentag=0,
        sortiment={
            "Adelholzener Classic 12x0,75 Indi Glas": (4, 8),
            "Adelholzener Naturell 12x0,75 Indi Glas": (4, 8),
            "Coca Cola Zero 24x0,33": (1, 3),
            "Adelholzener Apfelschorle 12x1,0 PET": (1, 3),
        },
        kommission=True,
    ),
    DemoKunde(
        _kunde(
            "Autohaus Schmid KG",
            address="Münchner Straße 40, 85354 Freising",
            phone="08161 77880",
            contact_name="Herr Schmid jun.",
            contact_email="info@autohaus-schmid.example",
            payment_method="SEPA-Lastschrift",
            rhythm_weeks=2,
            priority=2,
            prices_net=True,
            surcharge_label="Stockwerkszuschlag",
            surcharge_cents=200,
            delivery_notes="Showroom 1. OG, Aufzug hinten",
        ),
        wochentag=2,
        sortiment={
            "Adelholzener Sanft 12x0,75 Indi Glas": (3, 6),
            "Coca Cola 20x0,5 Glas": (1, 2),
            "Coca Cola Light 20x0,5 Glas": (1, 2),
            "Paulaner Spezi 20x0,5": (1, 1),
        },
    ),
    DemoKunde(
        _kunde(
            "Kanzlei Huber & Partner",
            address="Obere Hauptstraße 21, 85354 Freising",
            phone="08161 40220",
            contact_name="Frau Huber",
            contact_email="kanzlei@huber-partner.example",
            payment_method="Überweisung",
            rhythm_weeks=2,
            priority=3,
        ),
        wochentag=3,
        sortiment={
            "Adelholzener Naturell 12x0,75 Indi Glas": (2, 4),
            "Adelholzener Classic 12x0,75 Indi Glas": (1, 3),
            "Bionade Holunder 12x0,33": (1, 1),
        },
    ),
    DemoKunde(
        _kunde(
            "TSV Zolling e.V.",
            address="Sportplatzweg 1, 85406 Zolling",
            phone="0171 2233445",
            contact_name="Kassier Herr Lechner",
            contact_email="kasse@tsv-zolling.example",
            payment_method="Überweisung",
            rhythm_weeks=2,
            priority=2,
            delivery_notes="Schlüssel für Getränkelager beim Platzwart",
        ),
        wochentag=4,
        vormittag=False,
        sortiment={
            "Tegernseer Hell 20x0,5": (3, 6),
            "Hacker Pschorr Naturradler alkoholfrei 20x0,5": (2, 4),
            "Frucade Colamix 20x0,5": (2, 3),
            "Adelholzener Apfelschorle 12x1,0 PET": (2, 4),
            "Tegernseer Hell KEG Faß 30er": (0, 1),
        },
    ),
    DemoKunde(
        _kunde(
            "Kindergarten Sonnenschein",
            address="Schulstraße 5, 85406 Zolling",
            phone="08167 1550",
            contact_name="Frau Bauer (Leitung)",
            contact_email="kita.sonnenschein@gemeinde.example",
            invoice_email="kasse@gemeinde.example",
            payment_method="Überweisung",
            rhythm_weeks=1,
            priority=2,
            buyer_reference="Kita-2026",
            delivery_notes="Nicht zwischen 11:30 und 13 Uhr (Mittagessen)",
        ),
        wochentag=0,
        sortiment={
            "Leberecht Bio Bergbauern H Milch 3,5%Fett  7%Mwst": (2, 3),
            "Adelholzener Classic 12x0,75 Indi Glas": (2, 3),
            "Adelholzener Apfelschorle 12x1,0 PET": (1, 2),
        },
        pausen=((date(2026, 8, 1), date(2026, 8, 31)), (date(2026, 12, 24), date(2027, 1, 6))),
    ),
    DemoKunde(
        _kunde(
            "Hotel Ampertal garni",
            address="Amperweg 2, 85406 Zolling",
            phone="08167 90900",
            contact_name="Herr Gruber",
            contact_email="rezeption@hotel-ampertal.example",
            payment_method="SEPA-Lastschrift",
            rhythm_weeks=1,
            priority=1,
            opening_hours="Rezeption 7-22 Uhr",
        ),
        wochentag=4,
        sortiment={
            "Adelholzener Classic 12x0,75 Indi Glas": (4, 8),
            "Adelholzener Naturell 12x0,75 Indi Glas": (3, 6),
            "Tegernseer Hell 20x0,5": (2, 4),
            "Kuchlbauer Weisse 20x0,5": (1, 3),
            "Coca Cola 20x0,5 Glas": (1, 2),
            "Fanta 20x0,5 Glas": (1, 1),
            "Lammsbräu alkoholfrei 20x0,5": (1, 2),
        },
    ),
    DemoKunde(
        _kunde(
            "Physiotherapie Isarauen",
            address="Isarstraße 14, 85356 Freising",
            phone="08161 66110",
            contact_name="Herr Wimmer",
            contact_email="praxis@physio-isarauen.example",
            payment_method="Überweisung",
            rhythm_weeks=4,
            priority=3,
        ),
        wochentag=1,
        sortiment={
            "Adelholzener Classic 12x0,75 Indi Glas": (3, 5),
            "Adelholzener Sanft 12x0,75 Indi Glas": (2, 3),
        },
    ),
    DemoKunde(
        _kunde(
            "Zahnarztpraxis Dr. Meier",
            address="Bahnhofstraße 9, 85354 Freising",
            phone="08161 22330",
            contact_name="Praxismanagerin Frau Roth",
            contact_email="info@zahnarzt-meier.example",
            payment_method="Überweisung",
            rhythm_weeks=4,
            priority=3,
        ),
        wochentag=2,
        sortiment={
            "Adelholzener Naturell 12x0,75 Indi Glas": (3, 4),
            "Adelholzener Sanft 12x0,75 Indi Glas": (2, 3),
        },
    ),
    DemoKunde(
        _kunde(
            "Familie Brandl",
            address="Am Anger 3, 85406 Haag an der Amper",
            phone="0160 9988776",
            payment_method="Bar",
            rhythm_weeks=4,
            priority=3,
            surcharge_label="Stockwerkszuschlag 3. OG",
            surcharge_cents=300,
            delivery_notes="Klingel Brandl/Huber, 3. Stock ohne Aufzug",
        ),
        wochentag=3,
        vormittag=False,
        sortiment={
            "Adelholzener Sanft 12x0,75 Indi Glas": (2, 3),
            "Paulaner Spezi 20x0,5": (1, 1),
            "Tegernseer Hell 20x0,5": (1, 1),
        },
    ),
    DemoKunde(
        _kunde(
            "Familie Wagner",
            address="Lindenweg 8, 85406 Zolling",
            phone="08167 4411",
            contact_email="wagner.familie@mail.example",
            payment_method="Überweisung",
            rhythm_weeks=2,
            priority=3,
            delivery_notes="Leergut steht in der Garage",
        ),
        wochentag=4,
        vormittag=False,
        sortiment={
            "Adelholzener Classic 12x0,75 Indi Glas": (2, 3),
            "Frucade Orangenlimonade 20x0,5": (1, 1),
            "Erdinger Weißbier 20x0,5": (0, 1),
        },
    ),
)

# Bis Oktober beliefert, danach archiviert (Betrieb aufgegeben).
ARCHIV_KUNDE = DemoKunde(
    _kunde(
        "Bäckerei Moser (geschlossen)",
        address="Dorfstraße 4, 85406 Zolling",
        phone="08167 3030",
        payment_method="Überweisung",
        rhythm_weeks=2,
        priority=3,
        internal_notes="Betrieb zum 31.10.2026 aufgegeben",
    ),
    wochentag=1,
    sortiment={
        "Adelholzener Classic 12x0,75 Indi Glas": (2, 3),
        "Leberecht Bio Bergbauern H Milch 3,5%Fett  7%Mwst": (1, 2),
        "Frucade Orangenlimonade 20x0,5": (1, 1),
    },
    bis=date(2026, 10, 31),
)

# Besondere Faelle im Herbst, damit jede Liste im Programm etwas zeigt.
UNBEZAHLT = {"TSV Zolling e.V."}  # Rechnungen aus Mitte Oktober offen -> Zahlungserinnerung
UNBEZAHLT_TAGE = (49, 28)  # Lieferung vor 49 bis 28 Tagen
TEILZAHLUNG = "Familie Wagner"  # Rechnungen der letzten 30 Tage nur zur Haelfte bezahlt
TEILZAHLUNG_TAGE = 30
STORNO = "Zahnarztpraxis Dr. Meier"  # letzte Rechnung reklamiert -> Gutschrift, neue Rechnung
STORNO_TAGE = 35


def demo_geschaeftsjahr_anlegen(
    session: Session,
    artikelliste: Path | None = None,
    heute: date = DEMO_HEUTE,
    start: date = DEMO_START,
    dateien_ab: date | None = None,
) -> DemoErgebnis:
    """Legt Kunden, Bestellungen, Belege und Zahlungen von ``start`` bis ``heute`` an.

    Relative Kundenordner ("Kunden/<Name>") gelten ab dem aktuellen Arbeitsordner;
    der Aufrufer wechselt vorher in den Ablageordner. ``dateien_ab``: PDF/Excel erst
    fuer Belege ab diesem Tag (Tests); ohne Angabe fuer alle wie im Programm.
    """
    if session.scalar(select(func.count(Document.id))):
        raise ValueError("In der Datenbank gibt es schon Belege. Demo-Daten nur in eine leere Datenbank.")
    zufall = random.Random(20261130)
    ergebnis = DemoErgebnis()

    if artikelliste is not None and artikelliste.exists():
        import_master_data(session, article_path=artikelliste, customer_path=None)
    artikel = _artikel_sicherstellen(session)
    ergebnis.artikel = session.scalar(select(func.count(Product.id))) or 0

    kunden: list[tuple[DemoKunde, Customer]] = []
    for demo in (*DEMO_KUNDEN, ARCHIV_KUNDE):
        kunden.append((demo, create_customer(session, demo.stamm)))
    ergebnis.kunden = len(DEMO_KUNDEN)

    zaehler = {"auftrag": 0}
    letzte_lieferung: dict[int, dict[int, int]] = {}  # Kunde -> Pfand -> Kisten

    termine = sorted(
        (tag, index)
        for index, (demo, _kunde) in enumerate(kunden)
        for tag in _liefertage(demo, start, heute)
    )
    for tag, index in termine:
        demo, kunde = kunden[index]
        order = _bestellung(session, demo, kunde, artikel, tag, heute, zufall, zaehler, letzte_lieferung)
        ergebnis.bestellungen += 1
        if tag > heute:
            continue  # geplant, noch nicht geliefert
        dateien = None if dateien_ab is None or tag >= dateien_ab else set()
        gebuehr = _gebuehr(session, kunde, order)
        create_order_delivery_order(
            session,
            order.id,
            suggest_document_number(session, "Lieferschein", fallback_date=tag.isoformat()),
            delivery_fee_enabled=gebuehr > 0,
            delivery_fee_cents=gebuehr or 0,
            assets=dateien,
        )
        ergebnis.lieferscheine += 1
        if tag == heute:
            continue  # heute geliefert, Rechnung schreibt der Sachbearbeiter noch
        rechnung = create_order_invoice(
            session,
            order.id,
            suggest_document_number(session, "Rechnung", fallback_date=tag.isoformat()),
            line_items=_rechnungszeilen(order, kunde),
            delivery_fee_enabled=gebuehr > 0,
            delivery_fee_cents=gebuehr or 0,
            document_date=tag.isoformat(),
            assets=dateien,
        )
        ergebnis.rechnungen += 1
        ergebnis.zahlungen += _zahlung(session, kunde, rechnung, tag, heute, zufall)

    ergebnis.gutschriften += _storno_und_neu(session, kunden, heute, dateien_ab)
    archive_customer(session, kunden[-1][1].id)
    _kontakte_datieren(session)
    _anrufe(session, kunden, heute)
    ergebnis.offene_posten = (
        session.scalar(select(func.count(OpenItem.id)).where(OpenItem.status.in_(("offen", "teilbezahlt")))) or 0
    )
    session.commit()
    return ergebnis


# Frueherer Name (Demo-Monat November 2026).
demo_monat_anlegen = demo_geschaeftsjahr_anlegen


@dataclass(slots=True)
class DemoEntfernt:
    kunden: int = 0
    belege: int = 0
    bestellungen: int = 0
    ordner: list[str] = field(default_factory=list)


def demo_daten_entfernen(session: Session) -> DemoEntfernt:
    """Entfernt Kunden, Bestellungen, Belege, Zahlungen und Kontakte der Demo.

    Nur fuer eine reine Demo-Datenbank: Steht ein Kunde darin, der nicht zur Demo
    gehoert, wird nichts geloescht. Artikel, Firmendaten und Einstellungen bleiben.
    Rueckgabe nennt die Kundenordner (relativ zum Ablageordner), damit der Aufrufer
    die Demo-Dateien wegraeumen kann.
    """
    demo_namen = {demo.stamm.name for demo in (*DEMO_KUNDEN, ARCHIV_KUNDE)}
    kunden = session.scalars(select(Customer)).all()
    fremde = sorted(kunde.name for kunde in kunden if kunde.name not in demo_namen)
    if fremde:
        raise ValueError(
            "Nicht nur Demo-Daten in der Datenbank, nichts gelöscht. Fremde Kunden: " + ", ".join(fremde[:5])
        )
    entfernt = DemoEntfernt(
        kunden=len(kunden),
        belege=session.scalar(select(func.count(Document.id))) or 0,
        bestellungen=session.scalar(select(func.count(Order.id))) or 0,
        ordner=sorted({kunde.folder_path for kunde in kunden if kunde.folder_path}),
    )
    session.execute(Document.__table__.update().values(reference_document_id=None))
    for modell in (
        Payment,
        OpenItem,
        DocumentEvent,
        DocumentLine,
        Document,
        OrderDepositReturn,
        OrderLine,
        Order,
        CustomerContact,
        CustomerAssortmentItem,
    ):
        session.execute(delete(modell))
    session.execute(delete(MasterDataChange).where(MasterDataChange.entity_type == "customer"))
    session.execute(delete(Customer))
    session.commit()
    return entfernt


def _artikel_sicherstellen(session: Session) -> dict[str, Product]:
    artikel: dict[str, Product] = {}
    for name, (preis, pfand, satz) in ARTIKEL.items():
        product = session.scalar(select(Product).where(Product.name == name))
        if product is None:
            product = create_product(
                session,
                ProductCreate(
                    name=name,
                    unit="Kiste",
                    standard_price_cents=preis,
                    default_deposit_cents=pfand,
                    vat_rate_percent=satz,
                ),
            )
        artikel[name] = product
    return artikel


def _liefertage(demo: DemoKunde, start: date, heute: date) -> list[date]:
    """Liefertage im Rhythmus ab dem ersten passenden Wochentag; plus die naechste Lieferung.

    Faellt ein Termin auf einen Feiertag, wird am naechsten Werktag geliefert; in
    Pausen und nach dem Ende (``bis``) gar nicht.
    """
    rhythmus = timedelta(weeks=demo.stamm.rhythm_weeks or 2)
    termin = start + timedelta(days=(demo.wochentag - start.weekday()) % 7)
    if (demo.stamm.rhythm_weeks or 2) == 4 and demo.wochentag % 2:
        termin += timedelta(weeks=1)  # 4-Wochen-Kunden nicht alle in derselben Woche
    tage = []
    while termin <= heute + timedelta(days=4):
        tag = _werktag(termin)
        geliefert = not any(von <= tag <= bis for von, bis in demo.pausen) and (demo.bis is None or tag <= demo.bis)
        if geliefert and (tag <= heute or termin > heute):
            tage.append(tag)
        if termin > heute:
            break  # nur die naechste Lieferung ist schon bestellt
        termin += rhythmus
    return tage


def _werktag(tag: date) -> date:
    while tag.weekday() > 4 or tag in FEIERTAGE:
        tag += timedelta(days=1)
    return tag


def _bestellung(session, demo, kunde, artikel, tag, heute, zufall, zaehler, letzte_lieferung) -> Order:
    zaehler["auftrag"] += 1
    zeilen = []
    for name, (minimum, maximum) in demo.sortiment.items():
        if tag.month in SOMMER and any(sorte in name for sorte in SOMMERSORTEN):
            maximum += 2
        menge = zufall.randint(minimum, maximum)
        if menge <= 0:
            continue
        product = artikel[name]
        zeilen.append(
            OrderLineCreate(
                product_id=product.id,
                quantity=menge,
                deposit_cents=product.default_deposit_cents,
                vat_rate_percent=product.vat_rate_percent,
            )
        )
    rueckgabe = [
        DepositReturnCreate(
            name=f"Pfand {cents / 100:.2f} EUR".replace(".", ","),
            quantity=max(1, kisten - zufall.choice((0, 0, 0, 1))),
            deposit_cents=cents,
        )
        for cents, kisten in sorted(letzte_lieferung.get(kunde.id, {}).items())
        if cents > 0
    ]
    letzte_lieferung[kunde.id] = {}
    for zeile in zeilen:
        bisher = letzte_lieferung[kunde.id].get(zeile.deposit_cents, 0)
        letzte_lieferung[kunde.id][zeile.deposit_cents] = bisher + zeile.quantity
    bestelltag = min(tag - timedelta(days=1 if tag.weekday() else 3), heute)
    order = create_order(
        session,
        OrderCreate(
            order_number=f"AUF-{tag:%y%m}-{zaehler['auftrag']:03d}",
            customer_id=kunde.id,
            order_date=bestelltag.isoformat(),
            delivery_date=tag.isoformat(),
            delivery_slot="vormittag" if demo.vormittag else "nachmittag",
            customer_order_reference=f"PO-{tag:%m%d}-{kunde.id:02d}" if demo.kommission else None,
            commission_number=f"K{tag:%W}-{zaehler['auftrag']:03d}" if demo.kommission else None,
            lines=zeilen,
            deposit_returns=rueckgabe,
        ),
    )
    return order


def _gebuehr(session: Session, kunde: Customer, order: Order) -> int:
    kisten = traeger([(line.quantity, line.deposit_cents) for line in order.lines])
    if lieferpauschale_vorschlag(kisten, get_fee_threshold(session), kunde.no_delivery_fee):
        return get_fee_cents(session)
    return 0


def _rechnungszeilen(order: Order, kunde: Customer) -> list[DocumentLineItem]:
    zeilen = _document_line_items(order)
    if kunde.surcharge_label and kunde.surcharge_cents:
        zeilen.append(DocumentLineItem(name=kunde.surcharge_label, quantity=1, unit_price_cents=kunde.surcharge_cents))
    return zeilen


def _zahlung(session, kunde: Customer, rechnung: Document, tag: date, heute: date, zufall) -> int:
    open_item = session.scalar(select(OpenItem).where(OpenItem.document_id == rechnung.id))
    if open_item is None:
        return 0
    if ist_bar(kunde.payment_method):
        record_payment(session, open_item.id, open_item.amount_cents, tag.isoformat(), method="Bar")
        return 1
    if ist_sepa(kunde.payment_method):
        eingang = tag + timedelta(days=5)
        methode = "Lastschrift"
    else:
        eingang = tag + timedelta(days=zufall.randint(3, 12))
        methode = "Überweisung"
    if eingang >= heute or (kunde.name == STORNO and tag >= heute - timedelta(days=STORNO_TAGE)):
        return 0  # STORNO: Kunde hat die Menge reklamiert und wartet auf die Korrektur
    alter = (heute - tag).days
    if kunde.name in UNBEZAHLT and UNBEZAHLT_TAGE[1] <= alter <= UNBEZAHLT_TAGE[0]:
        return 0  # bleibt offen -> ueberfaellig
    if kunde.name == TEILZAHLUNG and alter <= TEILZAHLUNG_TAGE:
        teil = (open_item.amount_cents // 2 // 100) * 100
        record_payment(session, open_item.id, teil, eingang.isoformat(), note="Teilzahlung laut Kontoauszug", method=methode)
        return 1
    record_payment(session, open_item.id, open_item.amount_cents, eingang.isoformat(), method=methode)
    return 1


def _storno_und_neu(session: Session, kunden, heute: date, dateien_ab: date | None) -> int:
    """Zahnarztpraxis: Menge falsch berechnet -> Gutschrift heute, neue Rechnung mit richtiger Menge."""
    kunde = next(kunde for demo, kunde in kunden if kunde.name == STORNO)
    rechnung = session.scalar(
        select(Document)
        .where(Document.customer_id == kunde.id, Document.document_type == "Rechnung")
        .order_by(Document.id.desc())
        .limit(1)
    )
    if rechnung is None:
        return 0
    open_item = session.scalar(select(OpenItem).where(OpenItem.document_id == rechnung.id))
    if open_item is not None and open_item.status != "offen":
        return 0
    dateien = None if dateien_ab is None or heute >= dateien_ab else set()
    cancel_invoice(
        session,
        rechnung.id,
        suggest_document_number(session, "Gutschrift", fallback_date=heute.isoformat()),
        document_date=heute.isoformat(),
        assets=dateien,
    )
    order = session.get(Order, rechnung.order_id)
    zeilen = _document_line_items(order)
    zeilen[0] = zeilen[0].model_copy(update={"quantity": max(1, zeilen[0].quantity - 1)})
    create_order_invoice(
        session,
        order.id,
        suggest_document_number(session, "Rechnung", fallback_date=heute.isoformat()),
        line_items=zeilen,
        document_date=heute.isoformat(),
        assets=dateien,
    )
    return 1


def _kontakte_datieren(session: Session) -> None:
    """Bestellungen schreiben "bestellt" mit dem Tagesdatum - im Demo gilt der Bestelltag."""
    for kontakt in session.scalars(select(CustomerContact).where(CustomerContact.result == "bestellt")):
        nummer = (kontakt.note or "").removeprefix("Bestellung ").strip()
        order = session.scalar(select(Order).where(Order.order_number == nummer))
        if order is not None:
            kontakt.contact_date = order.order_date
    session.commit()


def _anrufe(session: Session, kunden, heute: date) -> None:
    """Ein paar Anrufe im Verlauf, damit die Anrufliste nicht nur aus Bestellungen besteht."""
    namen = {kunde.name: kunde for _demo, kunde in kunden}
    gestern = heute - timedelta(days=1)
    while gestern.weekday() > 4:
        gestern -= timedelta(days=1)
    record_contact(session, namen["Physiotherapie Isarauen"].id, "nicht_erreicht", "Praxis zu, AB besprochen", today=gestern)
    record_contact(
        session,
        namen["Kanzlei Huber & Partner"].id,
        "rueckruf",
        "Frau Huber ruft nach dem Mandantentermin zurück",
        next_contact_date=heute.isoformat(),
        today=gestern,
    )
    record_contact(session, namen["Familie Wagner"].id, "kein_bedarf", "Noch genug da, in zwei Wochen wieder", today=gestern - timedelta(days=3))
