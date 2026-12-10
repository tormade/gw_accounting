from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Bis eine Position ausdruecklich einen abweichenden Satz bekommt (z. B. 7%),
# gilt fuer sie der volle Satz. Ein zentraler Ort dafuer, statt verstreuter
# Literale, damit ein spaeterer Wechsel nur an einer Stelle passiert.
DEFAULT_VAT_RATE_PERCENT = 19.0


class Base(DeclarativeBase):
    pass


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    # Vorgeschlagen (K-00001 ...), frei ueberschreibbar, eindeutig (Migration 11).
    customer_number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    folder_path: Mapped[str] = mapped_column(String(500))
    address: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # Strukturierte Adressfelder (Migration 20): fuer E-Rechnung, Briefbogen & Touren.
    # ``address`` bleibt als einzeilige Zusammenfassung rueckwaertskompatibel synchron.
    street: Mapped[str | None] = mapped_column(String(200), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(100), nullable=True)
    contact_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Rechnungsversand kann an eine andere Adresse gehen als der Kundenkontakt
    # (z. B. Steuerbuero oder Zentrale). Beide Adressen bleiben deshalb getrennt.
    invoice_email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    payment_method: Mapped[str | None] = mapped_column(String(50), nullable=True)
    next_contact_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    delivery_notes: Mapped[str | None] = mapped_column(Text(), nullable=True)
    opening_hours: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # Abweichende Lieferanschrift (kern/regeln/lieferanschrift, Migration 17): Der
    # Lieferschein traegt sie, die Rechnung nennt sie oben rechts. Leer = Anschrift.
    delivery_address: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # Vorschlag fuer den Hinweis oben rechts auf dem Lieferschein (Zeitfenster,
    # Stockwerk, Telefon). Getrennt von den internen "Lieferhinweisen".
    # Veraltet seit Stand 19 (02.12.2026): in delivery_notes aufgegangen, wird nicht mehr gelesen.
    delivery_document_note: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # Kunde zahlt grundsaetzlich keine Lieferpauschale (Christiane, 30.11.2026).
    no_delivery_fee: Mapped[bool] = mapped_column(Boolean(), default=False, server_default="0")
    # Fester Zuschlag je Lieferung, z. B. "Stockwerkszuschlag" 2,00 EUR (Christiane):
    # wird im Belegfenster als eigene, aenderbare Zeile vorgeschlagen.
    surcharge_label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    surcharge_cents: Mapped[int] = mapped_column(Integer(), default=0, server_default="0")
    # Gewerbekunde mit Netto-Preisen (kern/regeln/beleg.BelegParameter.preise_netto).
    prices_net: Mapped[bool] = mapped_column(Boolean(), default=False, server_default="0")
    internal_notes: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # Planung aus der Lieferkunden-Liste: Rhythmus in WOCHEN (nachgeprueft: bei allen
    # Kunden gilt dort "naechster Kontakt = Lieferung + Rhythmus Wochen").
    rhythm_weeks: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    priority: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    last_delivery_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    abo_note: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # Hinweis, der bei jeder neuen Bestellung erscheint (wie Odoo sale_warn_msg).
    order_hint: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # Meldet sich selbst: nicht auf die Anrufliste (Zielbild). Abo: liefern ohne
    # Anruf, am Faelligkeitstag steht eine vorbereitete Bestellung bereit (Migration 14).
    self_reporting: Mapped[bool] = mapped_column(Boolean(), default=False, server_default="0")
    abo_active: Mapped[bool] = mapped_column(Boolean(), default=False, server_default="0")
    # Urlaubs-/Pause-Ende (ISO-Datum YYYY-MM-DD, Migration 20): Kunde faellt bis
    # einschliesslich dieses Datums aus Anrufliste und Abo-Vorschlaegen heraus.
    pause_until: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Optionaler fester Abo-Liefertag (0=Montag .. 6=Sonntag, Migration 20).
    abo_weekday: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    # Rechnungsbezug fuer die E-Rechnung (kern/regeln/rechnungsbezug, Migration 16).
    # Allgemein fuer alle Kunden, Anlass waren die Vorgaben der WISAG.
    invoice_recipient_name: Mapped[str | None] = mapped_column(String(200), nullable=True)  # BT-44
    invoice_recipient_line2: Mapped[str | None] = mapped_column(String(200), nullable=True)  # BT-51
    buyer_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)  # BT-10
    cost_center: Mapped[str | None] = mapped_column(String(100), nullable=True)  # BT-19
    supplier_number: Mapped[str | None] = mapped_column(String(100), nullable=True)  # BT-29
    # Kunde verlangt seine Bestellnummer (BT-13) auf jeder Rechnung.
    order_reference_required: Mapped[bool] = mapped_column(Boolean(), default=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean(), default=True)
    source_file: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_row: Mapped[int | None] = mapped_column(Integer(), nullable=True)


class CustomerContact(Base):
    """Kontaktverlauf: ein Anruf mit Ergebnis (wie Odoo-Aktivitaet / Dolibarr AC_TEL)."""

    __tablename__ = "customer_contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    contact_date: Mapped[str] = mapped_column(String(20))
    result: Mapped[str] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(Text(), nullable=True)
    next_contact_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[str] = mapped_column(String(30))


class CustomerAboItem(Base):
    """Feste Abo-Vorlage eines Kunden (Migration 20): schuetzt vor einmaligen Sonderbestellungen."""

    __tablename__ = "customer_abo_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    product_name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer(), default=1)
    sort_order: Mapped[int] = mapped_column(Integer(), default=0)

    product: Mapped["Product | None"] = relationship()


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(50))
    standard_price_cents: Mapped[int] = mapped_column(Integer())
    default_deposit_cents: Mapped[int] = mapped_column(Integer(), default=0)
    article_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # Steuersatz des Artikels (19 oder 7). Belege nehmen ihn wie den Preis zum
    # Zeitpunkt der Belegerzeugung aus dem Artikelstamm.
    vat_rate_percent: Mapped[float] = mapped_column(Float(), default=DEFAULT_VAT_RATE_PERCENT)
    is_active: Mapped[bool] = mapped_column(Boolean(), default=True)
    source_file: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_row: Mapped[int | None] = mapped_column(Integer(), nullable=True)


class MasterDataChange(Base):
    __tablename__ = "master_data_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[int] = mapped_column(Integer())
    action: Mapped[str] = mapped_column(String(30))
    field_name: Mapped[str] = mapped_column(String(100))
    old_value: Mapped[str | None] = mapped_column(Text(), nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text(), nullable=True)
    source: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[str] = mapped_column(String(30))


class OnboardingIssue(Base):
    __tablename__ = "onboarding_issues"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_name: Mapped[str] = mapped_column(String(200))
    source_file: Mapped[str] = mapped_column(String(500))
    issue_type: Mapped[str] = mapped_column(String(80))
    field_name: Mapped[str] = mapped_column(String(100))
    list_value: Mapped[str | None] = mapped_column(Text(), nullable=True)
    folder_value: Mapped[str | None] = mapped_column(Text(), nullable=True)
    message: Mapped[str] = mapped_column(Text())
    status: Mapped[str] = mapped_column(String(30), default="offen")
    created_at: Mapped[str] = mapped_column(String(30))


class ProductAlias(Base):
    __tablename__ = "product_aliases"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    alias: Mapped[str] = mapped_column(String(200))
    source_file: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="offen")

    product: Mapped["Product | None"] = relationship()


class CustomerAssortmentItem(Base):
    __tablename__ = "customer_assortment_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    source_product_name: Mapped[str] = mapped_column(String(200))
    last_quantity: Mapped[int] = mapped_column(Integer(), default=0)
    last_unit_price_cents: Mapped[int] = mapped_column(Integer(), default=0)
    last_deposit_cents: Mapped[int] = mapped_column(Integer(), default=0)
    price_decision: Mapped[str] = mapped_column(String(30), default="offen")
    sort_order: Mapped[int] = mapped_column(Integer(), default=0)
    is_active: Mapped[bool] = mapped_column(Boolean(), default=True)
    source_file: Mapped[str | None] = mapped_column(String(500), nullable=True)

    customer: Mapped[Customer] = relationship()
    product: Mapped["Product | None"] = relationship()


class AppSetting(Base):
    """Kleine Key-Value-Ablage fuer Programmeinstellungen, z. B. verlinkte Excel-Dateien."""

    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(150), unique=True)
    value: Mapped[str | None] = mapped_column(Text(), nullable=True)


class DropdownOption(Base):
    __tablename__ = "dropdown_options"

    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(80))
    value: Mapped[str] = mapped_column(String(120))
    sort_order: Mapped[int] = mapped_column(Integer(), default=0)
    is_active: Mapped[bool] = mapped_column(Boolean(), default=True)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), nullable=True)
    document_type: Mapped[str] = mapped_column(String(30))
    document_number: Mapped[str] = mapped_column(String(50))
    excel_path: Mapped[str] = mapped_column(String(500))
    pdf_path: Mapped[str] = mapped_column(String(500))
    datev_export_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Rechnungs-/Belegdatum (Ausstellung). Getrennt vom Lieferdatum (§ 14 UStG).
    document_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    delivery_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    delivery_slot: Mapped[str | None] = mapped_column(String(30), nullable=True)
    delivery_fee_enabled: Mapped[bool] = mapped_column(Boolean(), default=False)
    # Frei einstellbar (nicht mehr immer 3,90 EUR) - der Haken entscheidet, OB
    # ueberhaupt eine Pauschale berechnet wird, dieses Feld WIEVIEL.
    delivery_fee_cents: Mapped[int] = mapped_column(Integer(), default=390)
    delivery_comment: Mapped[str | None] = mapped_column(Text(), nullable=True)
    footer_text: Mapped[str | None] = mapped_column(Text(), nullable=True)
    number_released: Mapped[bool] = mapped_column(Boolean(), default=False)
    # Gutschrift -> die stornierte Rechnung (Verknuepfung wie in Dolibarr).
    reference_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"), nullable=True)
    # Belegausgabe: Der Beleg ist der Datensatz, PDF/Excel sind Ausgaben davon.
    # Leer = (noch) nicht erzeugt. Eine einmal erzeugte Datei wird nicht ueberschrieben.
    pdf_created_at: Mapped[str | None] = mapped_column(String(30), nullable=True)
    excel_created_at: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # Kopfdaten vom Tag der Erstellung: Jede spaetere Ausgabe zeigt dieselbe Anschrift,
    # auch wenn sich die Kundendaten inzwischen geaendert haben.
    customer_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    customer_address: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # Lieferanschrift vom Tag der Erstellung (Migration 17); leer = keine abweichende.
    delivery_address: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # Netto-Beleg: gespeicherte Zeilen sind Nettobetraege, MwSt. obendrauf (Migration 17).
    prices_net: Mapped[bool] = mapped_column(Boolean(), default=False, server_default="0")
    payment_method: Mapped[str | None] = mapped_column(String(50), nullable=True)
    due_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Rechnungsbezug vom Tag der Erstellung (nur Rechnung/Gutschrift, Migration 16).
    invoice_recipient_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    invoice_recipient_line2: Mapped[str | None] = mapped_column(String(200), nullable=True)
    buyer_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    customer_order_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Kommissionsnummer des Kunden (WISAG "Komm.-Nr."), Stand bei Erstellung (Migration 17).
    commission_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cost_center: Mapped[str | None] = mapped_column(String(100), nullable=True)
    supplier_number: Mapped[str | None] = mapped_column(String(100), nullable=True)

    customer: Mapped[Customer] = relationship()
    order: Mapped["Order | None"] = relationship()
    lines: Mapped[list["DocumentLine"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="DocumentLine.sort_order",
    )


class DocumentLine(Base):
    __tablename__ = "document_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    line_type: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer())
    unit_price_cents: Mapped[int] = mapped_column(Integer(), default=0)
    deposit_cents: Mapped[int] = mapped_column(Integer(), default=0)
    total_cents: Mapped[int] = mapped_column(Integer())
    sort_order: Mapped[int] = mapped_column(Integer(), default=0)
    vat_rate_percent: Mapped[float] = mapped_column(Float(), default=DEFAULT_VAT_RATE_PERCENT)
    # Artikelbezug (Dolibarr fk_product): Name/Preis bleiben Snapshot, der Bezug
    # haelt Auswertungen auch nach einer Umbenennung zusammen. Leer bei Freitext.
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    # Vermerk neben der Summe ("nicht lieferbar"); Zwischenueberschriften haben line_type "heading".
    note: Mapped[str | None] = mapped_column(Text(), nullable=True)

    document: Mapped[Document] = relationship(back_populates="lines")


class OpenItem(Base):
    __tablename__ = "open_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    customer_name: Mapped[str] = mapped_column(String(200))
    document_number: Mapped[str] = mapped_column(String(50))
    document_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    due_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    amount_cents: Mapped[int] = mapped_column(Integer())
    payment_method: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(30), default="offen")
    # Ausgebuchter Rest (Skonto, Bankgebuehr, Forderungsausfall ...) wie Odoo
    # "als voll bezahlt markieren" / Dolibarr close_code.
    write_off_cents: Mapped[int] = mapped_column(Integer(), default=0)
    write_off_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)


class DocumentEvent(Base):
    """Verlauf eines Belegs: erstellt, neu erzeugt, Zahlung, storniert (wie Dolibarr-Ereignisse)."""

    __tablename__ = "document_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    event: Mapped[str] = mapped_column(String(50))
    detail: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[str] = mapped_column(String(30))


class Payment(Base):
    """Ein Zahlungseingang zu einem offenen Posten (Dolibarr-Muster: Zahlungen als Eintraege).

    Der Status des offenen Postens ergibt sich aus der Summe der Zahlungen:
    nichts gezahlt = offen, teilweise = teilbezahlt, alles = bezahlt.
    """

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    open_item_id: Mapped[int] = mapped_column(ForeignKey("open_items.id"))
    payment_date: Mapped[str] = mapped_column(String(20))
    amount_cents: Mapped[int] = mapped_column(Integer())
    # Wie gezahlt wurde (Ueberweisung, Lastschrift, Bar ...).
    method: Mapped[str | None] = mapped_column(String(30), nullable=True)
    note: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[str] = mapped_column(String(30))


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(50))
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    order_date: Mapped[str] = mapped_column(String(20))
    delivery_date: Mapped[str] = mapped_column(String(20))
    delivery_slot: Mapped[str | None] = mapped_column(String(30), nullable=True)
    tour_area: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Bestellnummer des Kunden (BT-13), z. B. aus dessen Einkaufssystem.
    customer_order_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Kommissionsnummer des Kunden, steht wie die Bestellnummer auf Lieferschein und Rechnung.
    commission_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="geplant")
    number_released: Mapped[bool] = mapped_column(Boolean(), default=False)

    customer: Mapped[Customer] = relationship()
    lines: Mapped[list["OrderLine"]] = relationship(cascade="all, delete-orphan", order_by="OrderLine.id")
    deposit_returns: Mapped[list["OrderDepositReturn"]] = relationship(
        cascade="all, delete-orphan",
        order_by="OrderDepositReturn.id",
    )


class OrderLine(Base):
    __tablename__ = "order_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    product_name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer())
    unit_price_cents: Mapped[int] = mapped_column(Integer())
    deposit_cents: Mapped[int] = mapped_column(Integer(), default=0)
    # Sonderpreis: Nur wenn gesetzt, gilt der hier gespeicherte Preis auch auf dem
    # Beleg. Sonst zieht die Belegerzeugung den aktuellen zentralen Artikelpreis.
    price_is_override: Mapped[bool] = mapped_column(Boolean(), default=False)
    # Fuer die E-Rechnung: Satz je Position, damit ein spaeterer Wechsel auf
    # gemischte Saetze (7%/19%) keine weitere Datenbankaenderung braucht.
    vat_rate_percent: Mapped[float] = mapped_column(Float(), default=DEFAULT_VAT_RATE_PERCENT)

    product: Mapped[Product | None] = relationship()


class OrderDepositReturn(Base):
    __tablename__ = "order_deposit_returns"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer())
    deposit_cents: Mapped[int] = mapped_column(Integer())


class CompanyProfile(Base):
    """Firmenstammdaten fuer den Rechnungskopf und die E-Rechnung (ZUGFeRD/Factur-X).

    Es gibt bewusst genau eine Zeile (id=1): ein Wechsel des Rechnungsstellers
    ist hier nicht vorgesehen. Wird beim ersten Start mit Platzhalterwerten
    angelegt (siehe db.py::_seed_defaults) und unter Verwaltung -> Firmendaten
    mit den echten Werten befuellt, bevor die E-Rechnung aktiviert wird.
    """

    __tablename__ = "company_profile"

    id: Mapped[int] = mapped_column(primary_key=True)
    legal_name: Mapped[str] = mapped_column(String(200))
    street: Mapped[str] = mapped_column(String(200))
    postal_code: Mapped[str] = mapped_column(String(20))
    city: Mapped[str] = mapped_column(String(100))
    country_code: Mapped[str] = mapped_column(String(2), default="DE")
    ust_id_nr: Mapped[str | None] = mapped_column(String(30), nullable=True)
    steuernummer: Mapped[str | None] = mapped_column(String(30), nullable=True)
    iban: Mapped[str | None] = mapped_column(String(40), nullable=True)
    bic: Mapped[str | None] = mapped_column(String(20), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(100), nullable=True)
    handelsregister_nr: Mapped[str | None] = mapped_column(String(50), nullable=True)
    handelsregistergericht: Mapped[str | None] = mapped_column(String(100), nullable=True)
    geschaeftsfuehrer: Mapped[str | None] = mapped_column(String(200), nullable=True)
