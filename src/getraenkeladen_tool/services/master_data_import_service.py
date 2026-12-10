from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..kern.regeln.betrag import parse_euro_cents
from ..models import Customer, MasterDataChange, Product
from ..schemas import CustomerCreate, ProductCreate
from .customer_service import create_customer, update_customer
from .file_naming_service import default_customer_folder
from .product_service import create_product, update_product
from .settings_service import get_setting, set_setting


ARTICLE_FILE_NAME = "Artikel Liste Preise.xlsx"
CUSTOMER_FILE_NAME = "Lieferkunden Liste.xlsx"

# Programmeinstellung: Pfade zu den beiden Excel-Dateien, die einmalig in den
# Einstellungen verlinkt werden. Solange verlinkt, sind die Excel-Dateien die
# fuehrende Quelle -- das Programm holt sich von dort immer die aktuellen Daten;
# bearbeitet wird vorerst nur in Excel selbst.
ARTICLE_FILE_SETTING_KEY = "master_data.article_file_path"
CUSTOMER_FILE_SETTING_KEY = "master_data.customer_file_path"


@dataclass(slots=True)
class MasterDataImportResult:
    products_created: int = 0
    products_updated: int = 0
    customers_created: int = 0
    customers_updated: int = 0
    products: list[Product] = field(default_factory=list)
    customers: list[Customer] = field(default_factory=list)
    changes: list[MasterDataChange] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class MasterDataPreviewItem:
    entity_type: str
    action: str
    name: str
    source_row: int
    changes: tuple[tuple[str, str | None, str | None], ...] = ()
    message: str | None = None


@dataclass(frozen=True, slots=True)
class MasterDataImportPreview:
    items: tuple[MasterDataPreviewItem, ...]
    missing_required_files: tuple[str, ...] = ()
    products_in_program: int = 0
    customers_in_program: int = 0

    @property
    def can_import(self) -> bool:
        return not self.missing_required_files

    @property
    def products_created(self) -> int:
        return self._count("product", "create")

    @property
    def products_updated(self) -> int:
        return self._count("product", "update")

    @property
    def customers_created(self) -> int:
        return self._count("customer", "create")

    @property
    def customers_updated(self) -> int:
        return self._count("customer", "update")

    @property
    def unclear_rows(self) -> int:
        return self._count_any("skip") + self._count_any("unclear")

    @property
    def summary_text(self) -> str:
        return (
            f"{self.products_created} Produkt neu, {self.products_updated} Produkte aktualisiert, "
            f"{self.customers_created} Kunden neu, {self.customers_updated} Kunden aktualisiert, "
            f"{self.unclear_rows} Zeilen unklar."
        )

    @property
    def safety_groups(self) -> dict[str, int]:
        return {
            "neu": self._count_any("create"),
            "geaendert": self._count_any("update"),
            "unsicher": self._count_any("unclear"),
            "uebersprungen": self._count_any("skip"),
        }

    @property
    def in_program_text(self) -> str:
        return f"Im Programm schon vorhanden: {self.products_in_program} Artikel, {self.customers_in_program} Kunden."

    @property
    def safety_report_text(self) -> str:
        groups = self.safety_groups
        listed_twice = ", ".join(item.name for item in self.items if item.action == "unclear")
        listed_twice_text = f"\n\nMehrfach in der Liste (die letzte Zeile gilt): {listed_twice}" if listed_twice else ""
        missing_files = "\n".join(f"Fehlt: {file_name}" for file_name in self.missing_required_files)
        required_files = f"\n\nBenötigte Dateien fehlen:\n{missing_files}" if missing_files else ""
        return (
            "Import-Sicherheitspruefung:\n"
            f"Neu: {groups['neu']}\n"
            f"Geaendert: {groups['geaendert']}\n"
            f"Unsicher: {groups['unsicher']}\n"
            f"Uebersprungen: {groups['uebersprungen']}\n\n"
            f"{self.summary_text}\n{self.in_program_text}{listed_twice_text}{required_files}"
        )

    def _count(self, entity_type: str, action: str) -> int:
        return sum(1 for item in self.items if item.entity_type == entity_type and item.action == action)

    def _count_any(self, action: str) -> int:
        return sum(1 for item in self.items if item.action == action)


def get_linked_article_path(session: Session) -> Path | None:
    """Liest den einmalig in den Einstellungen verlinkten Pfad der Artikelliste."""
    value = get_setting(session, ARTICLE_FILE_SETTING_KEY)
    return Path(value) if value else None


def get_linked_customer_path(session: Session) -> Path | None:
    """Liest den einmalig in den Einstellungen verlinkten Pfad der Kundenliste."""
    value = get_setting(session, CUSTOMER_FILE_SETTING_KEY)
    return Path(value) if value else None


def set_linked_article_path(session: Session, path: Path | None) -> None:
    set_setting(session, ARTICLE_FILE_SETTING_KEY, str(path) if path is not None else None)


def set_linked_customer_path(session: Session, path: Path | None) -> None:
    set_setting(session, CUSTOMER_FILE_SETTING_KEY, str(path) if path is not None else None)


def preview_master_data(
    session: Session, *, article_path: Path | None, customer_path: Path | None
) -> MasterDataImportPreview:
    """Vorschau fuer die individuell verlinkten Excel-Dateien.

    Anders als beim Ordner-Import (feste Dateinamen, beide Dateien Pflicht) ist
    hier jede Datei unabhaengig: eine fehlende oder noch nicht verlinkte Datei
    wird einfach uebersprungen, statt den Import zu blockieren. So kann z. B.
    nur die Artikelliste verlinkt sein, waehrend die Kundenliste noch fehlt.
    """
    items: list[MasterDataPreviewItem] = []
    if article_path is not None and article_path.exists():
        items.extend(_preview_products(session, article_path))
    if customer_path is not None and customer_path.exists():
        items.extend(_preview_customers(session, customer_path))
    products_in_program, customers_in_program = count_master_data(session)
    return MasterDataImportPreview(
        tuple(items),
        products_in_program=products_in_program,
        customers_in_program=customers_in_program,
    )


def count_master_data(session: Session) -> tuple[int, int]:
    """Wie viele Artikel und Kunden im Programm sind - die Antwort, die nach einem Import zaehlt."""
    return (
        session.scalar(select(func.count(Product.id))) or 0,
        session.scalar(select(func.count(Customer.id))) or 0,
    )


def import_master_data(
    session: Session, *, article_path: Path | None, customer_path: Path | None
) -> MasterDataImportResult:
    """Holt die aktuellen Daten aus den verlinkten Excel-Dateien in die Datenbank.

    Die Excel-Dateien sind fuehrend: aktuelle Preise werden uebernommen und neue
    Zeilen (Artikel oder Kunden) automatisch angelegt. Fehlt eine der beiden
    Dateien, wird nur mit der jeweils vorhandenen weitergemacht.
    """
    result = MasterDataImportResult()
    first_new_change_id = (session.scalar(select(func.max(MasterDataChange.id))) or 0) + 1
    if article_path is not None and article_path.exists():
        _import_products(session, article_path, result)
    if customer_path is not None and customer_path.exists():
        _import_customers(session, customer_path, result)
    session.commit()
    result.changes = list(
        session.scalars(
            select(MasterDataChange)
            .where(MasterDataChange.id >= first_new_change_id)
            .order_by(MasterDataChange.id)
        )
    )
    return result


def preview_master_data_from_folder(session: Session, input_dir: Path) -> MasterDataImportPreview:
    article_path = input_dir / ARTICLE_FILE_NAME
    customer_path = input_dir / CUSTOMER_FILE_NAME
    preview = preview_master_data(session, article_path=article_path, customer_path=customer_path)
    missing_required_files = tuple(
        file_name
        for file_name, path in ((ARTICLE_FILE_NAME, article_path), (CUSTOMER_FILE_NAME, customer_path))
        if not path.exists()
    )
    return replace(preview, missing_required_files=missing_required_files)


def import_master_data_from_folder(session: Session, input_dir: Path) -> MasterDataImportResult:
    preview = preview_master_data_from_folder(session, input_dir)
    if not preview.can_import:
        missing_files = ", ".join(preview.missing_required_files)
        raise ValueError(f"Import nicht möglich. Benötigte Dateien fehlen: {missing_files}.")
    return import_master_data(
        session,
        article_path=input_dir / ARTICLE_FILE_NAME,
        customer_path=input_dir / CUSTOMER_FILE_NAME,
    )


def _preview_products(session: Session, path: Path) -> list[MasterDataPreviewItem]:
    items: list[MasterDataPreviewItem] = []
    rows, listed_twice, nameless_rows = _article_rows(path)
    for row_number, row, name in rows:
        payload = _product_payload_from_row(path, row_number, row, name)
        existing = _find_product_by_name(session, name)
        if existing is None:
            items.append(MasterDataPreviewItem("product", "create", name, row_number))
        else:
            changes = _product_preview_changes(existing, payload)
            if changes:
                items.append(MasterDataPreviewItem("product", "update", name, row_number, changes))
    for row_number, name in listed_twice:
        items.append(MasterDataPreviewItem("product", "unclear", name, row_number, message="Name steht mehrfach in der Liste."))
    for row_number in nameless_rows:
        items.append(MasterDataPreviewItem("product", "skip", "", row_number, message="Produktname fehlt."))
    return items


def _preview_customers(session: Session, path: Path) -> list[MasterDataPreviewItem]:
    items: list[MasterDataPreviewItem] = []
    for row_number, row in _sheet_rows(path):
        name = _clean_text(row.get("Name"))
        if not name:
            items.append(MasterDataPreviewItem("customer", "skip", "", row_number, message="Kundenname fehlt."))
            continue
        payload = _customer_payload_from_row(path, row_number, row, name)
        existing = _find_customer_by_name(session, name)
        if existing is None:
            items.append(MasterDataPreviewItem("customer", "create", name, row_number))
        else:
            changes = _customer_preview_changes(existing, payload)
            if changes:
                items.append(MasterDataPreviewItem("customer", "update", name, row_number, changes))
    return items


def _import_products(session: Session, path: Path, result: MasterDataImportResult) -> None:
    rows, _listed_twice, _nameless_rows = _article_rows(path)
    for row_number, row, name in rows:
        payload = _product_payload_from_row(path, row_number, row, name)
        existing = _find_product_by_name(session, name)
        if existing is None:
            product = create_product(session, payload)
            result.products_created += 1
        elif _product_preview_changes(existing, payload):
            # Die Liste kennt weder Archiv-Status noch Artikelnummer, beide bleiben wie gepflegt.
            payload.is_active = existing.is_active
            payload.article_number = existing.article_number
            product = update_product(session, existing.id, payload)
            result.products_updated += 1
        else:
            product = existing
        result.products.append(product)


def _import_customers(session: Session, path: Path, result: MasterDataImportResult) -> None:
    for row_number, row in _sheet_rows(path):
        name = _clean_text(row.get("Name"))
        if not name:
            continue
        payload = _customer_payload_from_row(path, row_number, row, name)
        existing = _find_customer_by_name(session, name)
        if existing is None:
            customer = create_customer(session, payload)
            result.customers_created += 1
        else:
            list_updates = _customer_list_updates(existing, payload)
            if list_updates or existing.source_file != payload.source_file:
                update = {
                    "name": existing.name,
                    "folder_path": existing.folder_path or payload.folder_path,
                    "source_file": payload.source_file,
                    **list_updates,
                }
                customer = update_customer(session, existing.id, CustomerCreate(**update))
                result.customers_updated += 1
            else:
                customer = existing
        result.customers.append(customer)


def _product_payload_from_row(path: Path, row_number: int, row: dict, name: str) -> ProductCreate:
    return ProductCreate(
        name=name,
        unit=_unit_from_article_row(row),
        standard_price_cents=_price_to_cents(row.get("Liefer Preis") or row.get("Laden VK") or row.get("Re.-Preis")),
        default_deposit_cents=_price_to_cents(row.get("Pfand")),
        vat_rate_percent=_vat_rate_from_article_row(row),
        source_file=str(path),
        source_row=row_number,
    )


def _vat_rate_from_article_row(row: dict) -> float:
    """Die Artikelliste rechnet ihre Netto-Spalten selbst mit 1,07 bzw. 1,19 - daraus
    wird der Satz abgeleitet: 7 %, wenn die Liste 1,07 zeigt und nirgends 1,19."""
    factors = set()
    for gross_key, net_key in (("Liefer Preis", "Liefern Netto"), ("Laden VK", "Netto VK")):
        try:
            factors.add(round(float(row.get(gross_key)) / float(row.get(net_key)), 2))
        except (TypeError, ValueError, ZeroDivisionError):
            continue
    return 7.0 if 1.07 in factors and 1.19 not in factors else 19.0


def _row_value(row: dict, *aliases: str):
    """Liest den ersten nicht-leeren Zellwert fuer eine Liste moeglicher Spaltennamen (case-insensitiv)."""
    by_lower = {str(key).strip().casefold(): val for key, val in row.items() if key}
    for alias in aliases:
        val = by_lower.get(alias.casefold())
        if val is not None and str(val).strip() != "":
            return val
    return None


def _bool_flag_from_row(row: dict, *aliases: str) -> bool | None:
    raw = _row_value(row, *aliases)
    if raw is None:
        return None
    text = str(raw).strip().casefold()
    if text in {"ja", "j", "x", "1", "true", "wahr", "netto", "b2b", "frei", "keine"}:
        return True
    if text in {"nein", "n", "0", "false", "falsch", "brutto"}:
        return False
    return None


def _surcharge_from_row(row: dict) -> tuple[str | None, int]:
    raw_amount = _row_value(row, "Zuschlag Betrag", "Stockwerkszuschlag", "Zuschlag €", "Zuschlag EUR")
    raw_label = _row_value(row, "Zuschlag", "Zuschlag Text", "Zuschlag Bezeichnung")
    cents = _price_to_cents(raw_amount) if raw_amount is not None else 0
    if cents == 0 and raw_label is not None:
        # Manchmal steht direkt "2,00" in der Spalte "Zuschlag"
        cents = _price_to_cents(raw_label)
        if cents > 0:
            return "Zuschlag", cents
    label = _clean_text(raw_label) or ("Stockwerkszuschlag" if cents > 0 and _row_value(row, "Stockwerkszuschlag") else None)
    return label, cents


def _customer_payload_from_row(path: Path, row_number: int, row: dict, name: str) -> CustomerCreate:
    # Spaltenkoepfe sind beim Einlesen schon ohne Randleerzeichen ("ABO ", "Festnetz ").
    delivery_address = _clean_text(
        _row_value(row, "Lieferanschrift", "Lieferadresse", "Abweichende Lieferadresse", "Abweichende Lieferanschrift")
    )
    invoice_recipient_name = _clean_text(
        _row_value(row, "Rechnungsempfänger", "Firmenbezeichnung", "Rechnungsanschrift", "Re. Anschrift", "Re.-Anschrift", "Re Anschrift")
    )
    invoice_recipient_line2 = _clean_text(
        _row_value(row, "Empfänger Zusatz", "Empfänger Zusatzzeile", "Firmenzusatz")
    )
    buyer_reference = _clean_text(_row_value(row, "Käuferreferenz", "Leitweg-ID"))
    cost_center = _clean_text(_row_value(row, "Kostenstelle"))
    supplier_number = _clean_text(_row_value(row, "Lieferantennummer", "Kreditorennummer", "Unsere Lieferantennr."))
    prices_net_flag = _bool_flag_from_row(row, "Preise netto", "Netto", "Nettopreise", "B2B", "Gewerbe netto")
    no_delivery_fee_flag = _bool_flag_from_row(row, "Keine Lieferpauschale", "Ohne Lieferpauschale", "Lieferpauschale frei")
    surcharge_label, surcharge_cents = _surcharge_from_row(row)

    payload_kwargs = dict(
        name=name,
        folder_path=default_customer_folder(name),
        address=_address_from_customer_row(row),
        phone=_phone_from_customer_row(row),
        contact_name=_clean_text(row.get("Ansprechpartner")),
        contact_email=_clean_text(row.get("e-mail (Kontakt)")) or _clean_text(row.get("e-mail (Re Versand)")),
        invoice_email=_clean_text(row.get("e-mail (Re Versand)")),
        next_contact_date=_date_to_iso(row.get("nächster Kontakt")),
        delivery_notes=_delivery_notes_from_customer_row(row),
        opening_hours=_opening_hours_from_customer_row(row),
        abo_note=_clean_text(row.get("ABO")),
        rhythm_weeks=_positive_int_or_none(row.get("Rhythmus")),
        priority=_positive_int_or_none(row.get("Priorität")),
        last_delivery_date=_date_or_none(row.get("Lieferung")),
        delivery_address=delivery_address,
        invoice_recipient_name=invoice_recipient_name,
        invoice_recipient_line2=invoice_recipient_line2,
        buyer_reference=buyer_reference,
        cost_center=cost_center,
        supplier_number=supplier_number,
        source_file=str(path),
        source_row=row_number,
    )
    if prices_net_flag is not None:
        payload_kwargs["prices_net"] = prices_net_flag
    if no_delivery_fee_flag is not None:
        payload_kwargs["no_delivery_fee"] = no_delivery_fee_flag
    if surcharge_cents > 0:
        payload_kwargs["surcharge_label"] = surcharge_label
        payload_kwargs["surcharge_cents"] = surcharge_cents
    return CustomerCreate(**payload_kwargs)


# Felder, fuer die die Lieferkunden-Liste die Wahrheit ist (AGENTS.md, Onboarding).
# Leere Zellen loeschen nichts. Zahlart, Ordner und eigene Notizen stehen nicht in
# der Liste und bleiben beim erneuten Import unberuehrt.
LIST_OWNED_CUSTOMER_FIELDS = (
    "address",
    "phone",
    "contact_name",
    "contact_email",
    "invoice_email",
    "delivery_notes",
    "opening_hours",
    "abo_note",
    "rhythm_weeks",
    "priority",
    "delivery_address",
    "invoice_recipient_name",
    "invoice_recipient_line2",
    "buyer_reference",
    "cost_center",
    "supplier_number",
    "surcharge_label",
    "source_row",
)
# Optionale boolesche/numerische Spalten aus neueren Masterlisten: nur uebernehmen,
# wenn sie ausdruecklich in der Excel gesetzt wurden (sonst bestehenden Stand belassen).
OPTIONAL_EXPLICIT_FIELDS = ("prices_net", "no_delivery_fee", "surcharge_cents")
# Termine schreibt nach dem Onboarding das Programm fort ("Anruf erledigt",
# Lieferung). Ein aelterer Stand aus der Liste darf sie nicht zurueckdrehen.
LATER_DATE_WINS_FIELDS = ("next_contact_date", "last_delivery_date")


def _customer_list_updates(customer: Customer, payload: CustomerCreate) -> dict:
    updates = {}
    for field_name in LIST_OWNED_CUSTOMER_FIELDS:
        value = getattr(payload, field_name)
        if value not in (None, "") and value != getattr(customer, field_name):
            updates[field_name] = value
    explicit = payload.model_fields_set
    for field_name in OPTIONAL_EXPLICIT_FIELDS:
        if field_name in explicit:
            value = getattr(payload, field_name)
            if value != getattr(customer, field_name):
                updates[field_name] = value
    for field_name in LATER_DATE_WINS_FIELDS:
        value = getattr(payload, field_name)
        current = getattr(customer, field_name)
        if value and (not current or value > current):
            updates[field_name] = value
    if not customer.folder_path and payload.folder_path:
        updates["folder_path"] = payload.folder_path
    return updates


def _phone_from_customer_row(row: dict) -> str | None:
    numbers = [_clean_text(row.get("Festnetz")), _clean_text(row.get("Handy"))]
    return " / ".join(number for number in numbers if number) or None


def _positive_int_or_none(value) -> int | None:
    try:
        number = int(float(str(value).replace(",", ".")))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _date_or_none(value) -> str | None:
    if isinstance(value, (datetime, date)):
        return _date_to_iso(value)
    return None


def _product_preview_changes(product: Product, payload: ProductCreate) -> tuple[tuple[str, str | None, str | None], ...]:
    return _preview_changes(
        product,
        payload,
        ("unit", "standard_price_cents", "default_deposit_cents", "vat_rate_percent", "source_file", "source_row"),
    )


def _customer_preview_changes(customer: Customer, payload: CustomerCreate) -> tuple[tuple[str, str | None, str | None], ...]:
    # Dieselbe Regel wie beim echten Import, damit die Vorschau nichts anderes zeigt.
    return tuple(
        (field_name, _string_or_none(getattr(customer, field_name)), _string_or_none(value))
        for field_name, value in _customer_list_updates(customer, payload).items()
    )


def _preview_changes(entity, payload, fields: tuple[str, ...]) -> tuple[tuple[str, str | None, str | None], ...]:
    changes = []
    for field_name in fields:
        old_value = getattr(entity, field_name)
        new_value = getattr(payload, field_name)
        if old_value != new_value:
            changes.append((field_name, _string_or_none(old_value), _string_or_none(new_value)))
    return tuple(changes)


def _string_or_none(value) -> str | None:
    return None if value is None else str(value)


def _sheet_rows(path: Path):
    workbook = load_workbook(path, read_only=False, data_only=True)
    sheet = workbook["Tabelle1"] if "Tabelle1" in workbook.sheetnames else workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        return
    headers = [_clean_text(value) for value in rows[0]]
    for row_number, values in enumerate(rows[1:], start=2):
        yield row_number, {header: values[index] if index < len(values) else None for index, header in enumerate(headers) if header}


def _article_rows(path: Path) -> tuple[list[tuple[int, dict, str]], list[tuple[int, str]], list[int]]:
    """Zeilen der Artikelliste: gueltige Zeilen, ueberholte Mehrfach-Zeilen, Zeilen ohne Namen.

    Steht ein Name mehrfach in der Liste, gilt die letzte Zeile. So zaehlt der Artikel
    einmal, und ein neuer Abgleich meldet keine Aenderung, wo gar keine ist.
    """
    last_row_by_name: dict[str, tuple[int, dict]] = {}
    listed_twice: list[tuple[int, str]] = []
    nameless_rows: list[int] = []
    for row_number, row in _sheet_rows(path):
        name = _clean_text(row.get("Prudukt Bezeichnung"))
        if not name:
            nameless_rows.append(row_number)
            continue
        if name in last_row_by_name:
            listed_twice.append((last_row_by_name[name][0], name))
        last_row_by_name[name] = (row_number, row)
    rows = [(row_number, row, name) for name, (row_number, row) in last_row_by_name.items()]
    return rows, listed_twice, nameless_rows


def _find_product_by_name(session: Session, name: str) -> Product | None:
    return session.scalar(select(Product).where(Product.name == name))


def _find_customer_by_name(session: Session, name: str) -> Customer | None:
    return session.scalar(select(Customer).where(Customer.name == name))


def _unit_from_article_row(row: dict) -> str:
    bottle_count = _clean_text(row.get("Fl."))
    amount = _clean_text(row.get("Menge"))
    if bottle_count and amount:
        return f"Kiste {bottle_count}x{amount}"
    return "Kiste"


def _address_from_customer_row(row: dict) -> str | None:
    street = _clean_text(row.get("Straße"))
    house_number = _clean_text(row.get("Hausnummer"))
    postal_code = _clean_text(row.get("PLZ"))
    city = _clean_text(row.get("Ort"))
    street_part = " ".join(part for part in (street, house_number) if part)
    city_part = " ".join(part for part in (postal_code, city) if part)
    return ", ".join(part for part in (street_part, city_part) if part) or None


def _delivery_notes_from_customer_row(row: dict) -> str | None:
    notes = [
        _clean_text(row.get("Bemerkungen")),
        _clean_text(row.get(None)),
    ]
    if _clean_text(row.get("Vormittag")):
        notes.append("vormittag")
    return " | ".join(note for note in notes if note) or None


def _opening_hours_from_customer_row(row: dict) -> str | None:
    if _clean_text(row.get("Vormittag")):
        return "vormittag"
    return None


def _date_to_iso(value) -> str | None:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return _clean_text(value)


def _price_to_cents(value) -> int:
    if value in (None, ""):
        return 0
    if isinstance(value, str):
        return parse_euro_cents(value)
    return int(round(float(value) * 100))


def _clean_text(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
