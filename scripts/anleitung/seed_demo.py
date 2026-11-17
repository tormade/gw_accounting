"""Demo-Datenbank mit erfundenen Kunden fuer die Bildschirmfotos der Anleitung.

Legt im Arbeitsordner eine eigene Datenbank samt Kundenordnern an: zehn
erfundene Kunden, zwoelf Artikel und Bestellungen in allen Zustaenden (offen,
Lieferschein raus, berechnet, teilbezahlt, ueberfaellig, storniert). Die echte
Datenbank wird nicht angeruehrt. Alle Daten haengen am heutigen Datum.

Aufruf (meist ueber build_manual.py): seed_demo.py <arbeitsordner>
Der Arbeitsordner wird vorher geleert.
"""

from datetime import date, timedelta
import os
from pathlib import Path
import shutil
import sys

WORK = Path(sys.argv[1]).resolve()
if WORK.exists():
    shutil.rmtree(WORK)
(WORK / "data").mkdir(parents=True)
(WORK / "Kunden").mkdir()
os.chdir(WORK)

from getraenkeladen_tool.app import activate_storage_root, create_runtime  # noqa: E402
from getraenkeladen_tool.models import OnboardingIssue  # noqa: E402
from getraenkeladen_tool.schemas import CustomerCreate, OrderCreate, OrderLineCreate, ProductCreate, DepositReturnCreate  # noqa: E402
from getraenkeladen_tool.services.contact_service import record_contact  # noqa: E402
from getraenkeladen_tool.services.customer_service import create_customer  # noqa: E402
from getraenkeladen_tool.services.document_service import cancel_invoice  # noqa: E402
from getraenkeladen_tool.services.order_service import create_order, create_order_delivery_order, create_order_invoice  # noqa: E402
from getraenkeladen_tool.services.product_service import create_product  # noqa: E402
from getraenkeladen_tool.services.report_service import record_payment  # noqa: E402
from getraenkeladen_tool.models import OpenItem  # noqa: E402

TODAY = date.today()


def d(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


runtime = create_runtime(WORK)
activate_storage_root(runtime.session_factory)
datev = WORK / "datev_upload"
session = runtime.session_factory()

products = {}
for name, price, deposit, vat, number in [
    ("Mineralwasser Classic 12x0,7", 690, 330, 19, "1001"),
    ("Mineralwasser Medium 12x0,7", 690, 330, 19, "1002"),
    ("Mineralwasser Still 12x0,7", 690, 330, 19, "1003"),
    ("Apfelschorle 12x1,0", 1290, 330, 19, "1101"),
    ("Cola-Mix 20x0,5", 1048, 310, 19, "1201"),
    ("Zitronenlimonade 20x0,5", 1048, 310, 19, "1202"),
    ("Orangensaft 6x1,0", 1150, 240, 19, "1301"),
    ("Helles 20x0,5", 1890, 310, 19, "2001"),
    ("Weißbier 20x0,5", 1990, 310, 19, "2002"),
    ("Weißbier alkoholfrei 20x0,5", 1990, 310, 19, "2003"),
    ("H-Milch 3,5% 12x1,0", 1380, 0, 7, "3001"),
    ("Helles Fass 30 l", 6900, 3000, 19, "4001"),
]:
    products[name] = create_product(
        session,
        ProductCreate(name=name, unit="Kiste" if "Fass" not in name else "Fass", standard_price_cents=price,
                      default_deposit_cents=deposit, vat_rate_percent=vat, article_number=number),
    )

customers = {}
for spec in [
    dict(name="Bäckerei Sonnenschein", address="Hauptstraße 12, 85354 Freising", phone="08161 123450",
         payment_method="SEPA-Lastschrift", rhythm_weeks=1, priority=1, next_contact_date=d(0),
         delivery_notes="Über den Hof liefern, Klingel Backstube", contact_name="Frau Sonnenschein"),
    dict(name="Café am Markt", address="Marktplatz 3, 85354 Freising", phone="08161 223344",
         payment_method="Überweisung", rhythm_weeks=2, priority=1, next_contact_date=d(-3),
         order_hint="Nur vormittags liefern – ab 12 Uhr kein Parkplatz", contact_email="info@cafe-am-markt.test"),
    dict(name="Gasthof Zur Linde", address="Dorfstraße 8, 85391 Allershausen", phone="08166 9876",
         payment_method="SEPA-Lastschrift", rhythm_weeks=1, priority=1, next_contact_date=d(0),
         delivery_notes="Leergut steht im Keller"),
    dict(name="Grundschule Am Bach", address="Schulweg 1, 85356 Freising", phone="08161 554433",
         payment_method="Überweisung", rhythm_weeks=4, priority=2, next_contact_date=d(9),
         invoice_email="verwaltung@grundschule-am-bach.test"),
    dict(name="Hotel Bergblick", address="Bergstraße 20, 85406 Zolling", phone="08167 1212",
         payment_method="Überweisung", rhythm_weeks=2, priority=1, abo_active=True, next_contact_date=d(0),
         abo_note="alle 2 Wochen 6 Kisten Wasser, 2 Kisten Apfelschorle"),
    dict(name="Kanzlei Weber & Partner", address="Bahnhofstraße 5, 85354 Freising", phone="08161 778899",
         payment_method="Überweisung", rhythm_weeks=3, priority=2, next_contact_date=d(-1)),
    dict(name="Sportverein Eintracht", address="Am Sportplatz 2, 85391 Allershausen", phone="0171 2345678",
         payment_method="Bar", rhythm_weeks=2, priority=3, self_reporting=True),
    dict(name="Familie Muster", address="Lindenweg 4, 85354 Freising", phone="08161 101010",
         payment_method="Bar", rhythm_weeks=2, priority=3, next_contact_date=d(4)),
    dict(name="Autohaus Sommer", address="Industriestraße 11, 85356 Freising", phone="08161 303030",
         payment_method="SEPA-Lastschrift", rhythm_weeks=2, priority=2, next_contact_date=d(-6)),
    dict(name="Blumen Rosa", address="Gartenweg 7, 85354 Freising", phone="08161 404040",
         rhythm_weeks=4, priority=3, next_contact_date=d(12)),
]:
    folder = WORK / "Kunden" / spec["name"]
    folder.mkdir(parents=True, exist_ok=True)
    customers[spec["name"]] = create_customer(session, CustomerCreate(folder_path=f"Kunden/{spec['name']}", **spec))

W, M, S, A, C, Z, O, H, WB, WA, MI, F = (products[n] for n in products)


def line(p, qty, deposit=None):
    return OrderLineCreate(product_id=p.id, quantity=qty, unit_price_cents=p.standard_price_cents,
                           deposit_cents=p.default_deposit_cents if deposit is None else deposit,
                           vat_rate_percent=p.vat_rate_percent)


def order(number, customer, delivery, lines, returns=(), slot="vormittag"):
    return create_order(session, OrderCreate(
        order_number=number, customer_id=customers[customer].id, order_date=delivery, delivery_date=delivery,
        delivery_slot=slot, lines=lines,
        deposit_returns=[DepositReturnCreate(name=n, quantity=q, deposit_cents=c) for n, q, c in returns]))


def stamp(iso: str) -> str:
    return iso.replace("-", "")


counter = {}


def num(prefix, iso):
    key = (prefix, iso)
    counter[key] = counter.get(key, 0) + 1
    return f"{prefix}-{stamp(iso)}-{counter[key]}"


def full(customer, delivery, lines, returns=(), invoice_days=1, fee=False, pay=None, method=None, slot="vormittag"):
    o = order(num("AUF", delivery), customer, delivery, lines, returns, slot)
    create_order_delivery_order(session, o.id, num("LS", delivery), delivery_fee_enabled=fee)
    inv_date = (date.fromisoformat(delivery) + timedelta(days=invoice_days)).isoformat()
    inv = create_order_invoice(session, o.id, num("RE", inv_date), delivery_fee_enabled=fee,
                               datev_upload_dir=datev, document_date=inv_date)
    item = session.query(OpenItem).filter(OpenItem.document_id == inv.id).one()
    if pay == "full":
        record_payment(session, item.id, item.amount_cents, payment_date=d(-2), method=method)
    elif isinstance(pay, int):
        record_payment(session, item.id, pay, payment_date=d(-2), method=method, note="Teilbetrag")
    return o, inv


# Rechnungen der letzten Monate (fuer Auswertungen), bezahlt.
for months_back, cust in [(3, "Bäckerei Sonnenschein"), (3, "Gasthof Zur Linde"), (2, "Hotel Bergblick"),
                          (2, "Bäckerei Sonnenschein"), (2, "Kanzlei Weber & Partner"), (1, "Gasthof Zur Linde"),
                          (1, "Grundschule Am Bach"), (1, "Hotel Bergblick")]:
    day = d(-30 * months_back - 2)
    method = "Lastschrift" if "Bäckerei" in cust or "Gasthof" in cust else "Überweisung"
    full(cust, day, [line(W, 6), line(A, 3), line(H, 2), line(MI, 1)], [("Pfand 3,30 EUR", 4, 330)], pay="full", method=method)

# Oktober: bezahlt, teilbezahlt, offen, ueberfaellig
full("Bäckerei Sonnenschein", d(-11), [line(W, 5), line(S, 2), line(O, 2), line(MI, 2)], [("Pfand 3,30 EUR", 5, 330)],
     pay="full", method="Lastschrift")
full("Gasthof Zur Linde", d(-11), [line(H, 8), line(WB, 4), line(C, 3), line(F, 1)], [("Pfand 3,10 EUR", 10, 310)],
     pay=10000, method="Lastschrift")
full("Café am Markt", d(-36), [line(W, 3), line(C, 2), line(Z, 2), line(O, 1)], [("Pfand 3,10 EUR", 3, 310)], fee=True)
full("Kanzlei Weber & Partner", d(-9), [line(W, 4), line(M, 2), line(A, 1)], fee=True)
full("Blumen Rosa", d(-8), [line(S, 2), line(A, 1)], fee=True)

# Stornierte Rechnung mit Gutschrift
o_storno, inv_storno = full("Autohaus Sommer", d(-14), [line(W, 4), line(C, 2)], fee=True)
cancel_invoice(session, inv_storno.id, num("GS", d(-12)), datev_upload_dir=datev)

# Offene Ruecklaeufe (Lieferschein raus, noch keine Rechnung)
for cust, delivery, lines, returns in [
    ("Grundschule Am Bach", d(-10), [line(W, 6), line(A, 4), line(O, 2)], [("Pfand 3,30 EUR", 6, 330)]),
    ("Kanzlei Weber & Partner", d(-2), [line(W, 3), line(M, 2)], []),
    ("Hotel Bergblick", d(-2), [line(W, 6), line(A, 2), line(H, 2)], [("Pfand 3,30 EUR", 6, 330)]),
    ("Familie Muster", d(-2), [line(S, 2), line(C, 1)], [("Pfand 3,30 EUR", 2, 330)]),
]:
    o = order(num("AUF", delivery), cust, delivery, lines, returns)
    create_order_delivery_order(session, o.id, num("LS", delivery), delivery_fee_enabled=len(lines) < 3)

# Heute zu liefern: einer mit Lieferschein, zwei nur gespeichert
o = order(num("AUF", d(0)), "Bäckerei Sonnenschein", d(0), [line(W, 5), line(S, 2), line(O, 2), line(MI, 2)],
          [("Pfand 3,30 EUR", 5, 330)])
create_order_delivery_order(session, o.id, num("LS", d(0)))
order(num("AUF", d(0)), "Gasthof Zur Linde", d(0), [line(H, 8), line(WB, 4), line(WA, 2), line(C, 3)],
      [("Pfand 3,10 EUR", 12, 310)], slot="nachmittag")
order(num("AUF", d(0)), "Autohaus Sommer", d(0), [line(W, 4), line(C, 2)], slot="nachmittag")
order(num("AUF", d(1)), "Sportverein Eintracht", d(1), [line(H, 10), line(Z, 4), line(F, 2)])

# Kontaktverlauf
record_contact(session, customers["Café am Markt"].id, "nicht_erreicht", "Mailbox, morgen nochmal",
               next_contact_date=d(-3), today=TODAY - timedelta(days=4))
record_contact(session, customers["Hotel Bergblick"].id, "bestellt", "wie immer, 6 Kisten Wasser",
               next_contact_date=d(0), today=TODAY - timedelta(days=14))

# Ein offener Pruefpunkt aus dem Import
session.add(OnboardingIssue(customer_name="Café am Markt", source_file="_ RE 0925 Café am Markt.xlsx",
                            issue_type="price_mismatch", field_name="Preis Cola-Mix 20x0,5",
                            folder_value="9,98", list_value="10,48",
                            message="Preis in der Kunden-Excel weicht vom Artikelstamm ab.",
                            status="offen", created_at=d(-5)))
session.commit()
session.close()
print("Demo-Daten angelegt:", WORK)
