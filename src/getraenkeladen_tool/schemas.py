from pydantic import BaseModel, Field

from .models import DEFAULT_VAT_RATE_PERCENT


class CustomerCreate(BaseModel):
    name: str = Field(min_length=1)
    customer_number: str | None = None
    folder_path: str = Field(min_length=1)
    address: str | None = None
    street: str | None = None
    postal_code: str | None = None
    city: str | None = None
    phone: str | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    invoice_email: str | None = None
    payment_method: str | None = None
    next_contact_date: str | None = None
    delivery_notes: str | None = None
    opening_hours: str | None = None
    internal_notes: str | None = None
    rhythm_weeks: int | None = Field(default=None, ge=1, le=104)
    priority: int | None = None
    last_delivery_date: str | None = None
    abo_note: str | None = None
    order_hint: str | None = None
    self_reporting: bool = False
    abo_active: bool = False
    pause_until: str | None = None
    abo_weekday: int | None = Field(default=None, ge=0, le=6)
    delivery_address: str | None = None
    no_delivery_fee: bool = False
    surcharge_label: str | None = None
    surcharge_cents: int = Field(default=0, ge=0)
    prices_net: bool = False
    invoice_recipient_name: str | None = None
    invoice_recipient_line2: str | None = None
    buyer_reference: str | None = None
    cost_center: str | None = None
    supplier_number: str | None = None
    order_reference_required: bool = False
    is_active: bool = True
    source_file: str | None = None
    source_row: int | None = None


class ProductCreate(BaseModel):
    name: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    standard_price_cents: int = Field(ge=0)
    default_deposit_cents: int = Field(default=0, ge=0)
    article_number: str | None = None
    vat_rate_percent: float = Field(default=DEFAULT_VAT_RATE_PERCENT, ge=0, le=100)
    is_active: bool = True
    source_file: str | None = None
    source_row: int | None = None


class DocumentLineItem(BaseModel):
    name: str = Field(min_length=1)
    quantity: int = Field(ge=0)
    unit_price_cents: int = Field(ge=0)
    deposit_cents: int = Field(ge=0, default=0)
    # Fuer die E-Rechnung. Bis Artikel einzeln einen abweichenden Satz bekommen,
    # gilt fuer jede Position der volle Satz.
    vat_rate_percent: float = Field(default=DEFAULT_VAT_RATE_PERCENT, ge=0, le=100)
    product_id: int | None = None
    # Vermerk rechts neben der Summe, z. B. "nicht lieferbar" (Christiane, 30.11.2026).
    note: str | None = None
    # Zwischenueberschrift (z. B. zweiter Lieferort "Showroom Parkring"): nur Text.
    is_heading: bool = False
    # Zuschlag (z. B. Stockwerkszuschlag): zaehlt im Geldwert mit, nicht in "Anz." / Traegern.
    is_surcharge: bool = False


class DepositReturnCreate(BaseModel):
    name: str = Field(min_length=1)
    quantity: int = Field(gt=0)
    deposit_cents: int = Field(ge=0)


class DocumentCreate(BaseModel):
    customer_id: int = Field(gt=0)
    document_type: str = Field(min_length=1)
    document_number: str = Field(min_length=1)
    # Rechnungsdatum; leer = Lieferdatum (so wie bisher).
    document_date: str | None = None
    delivery_date: str | None = None
    delivery_slot: str | None = None
    line_items: list[DocumentLineItem] = Field(min_length=1)
    deposit_returns: list[DepositReturnCreate] = Field(default_factory=list)
    delivery_fee_enabled: bool = False
    delivery_fee_cents: int = Field(default=390, ge=0)
    # Nur bei Gutschriften: die stornierte Rechnung.
    reference_document_id: int | None = None
    delivery_comment: str | None = None
    footer_text: str | None = None
    order_id: int | None = Field(default=None, gt=0)
    # Bestellnummer des Kunden (BT-13); leer = die der Bestellung.
    customer_order_reference: str | None = None
    commission_number: str | None = None
    # Barzahler-Vorabdruck (Beispiel Pauli): Summenblock unten leer lassen fuer den Fahrer.
    blank_totals_for_driver: bool = False


class OrderLineCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(ge=0)
    unit_price_cents: int | None = Field(default=None, ge=0)
    deposit_cents: int = Field(default=0, ge=0)
    # Nur mit diesem Kennzeichen gilt ein abweichender Preis auch auf dem Beleg.
    price_is_override: bool = False
    vat_rate_percent: float = Field(default=DEFAULT_VAT_RATE_PERCENT, ge=0, le=100)


class OrderCreate(BaseModel):
    order_number: str = Field(min_length=1)
    customer_id: int = Field(gt=0)
    order_date: str = Field(min_length=1)
    delivery_date: str = Field(min_length=1)
    delivery_slot: str | None = None
    tour_area: str | None = None
    customer_order_reference: str | None = None
    commission_number: str | None = None
    status: str = "geplant"
    lines: list[OrderLineCreate] = Field(min_length=1)
    deposit_returns: list[DepositReturnCreate] = Field(default_factory=list)


class CompanyProfileUpdate(BaseModel):
    legal_name: str = Field(min_length=1)
    street: str = Field(min_length=1)
    postal_code: str = Field(min_length=1)
    city: str = Field(min_length=1)
    country_code: str = Field(default="DE", min_length=2, max_length=2)
    ust_id_nr: str | None = None
    steuernummer: str | None = None
    iban: str | None = None
    bic: str | None = None
    bank_name: str | None = None
    email: str | None = None
    phone: str | None = None
    handelsregister_nr: str | None = None
    handelsregistergericht: str | None = None
    geschaeftsfuehrer: str | None = None
