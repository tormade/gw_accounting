import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..kern.regeln.zahlung import UEBERWEISUNG_ZAHLUNGSZIEL_TAGE
from ..models import AppSetting, DropdownOption


PRODUCT_UNIT_CATEGORY = "product_unit"
DEFAULT_PRODUCT_UNITS = ("Kiste", "Flasche", "Fass", "Palette", "Stueck", "Karton")

# Schalter fuer die E-Rechnung (ZUGFeRD/Factur-X). Standard: aus, bis die
# Firmendaten echte Werte statt Platzhalter tragen und die Funktion bewusst
# unter Verwaltung -> Firmendaten aktiviert wurde.
E_INVOICE_ENABLED_SETTING_KEY = "e_invoice_enabled"


def get_setting(session: Session, key: str) -> str | None:
    """Liest einen einzelnen Einstellungswert (z. B. einen verlinkten Dateipfad)."""
    return session.scalar(select(AppSetting.value).where(AppSetting.key == key))


def set_setting(session: Session, key: str, value: str | None) -> None:
    """Speichert einen Einstellungswert dauerhaft, damit er den Neustart uebersteht."""
    existing = session.scalar(select(AppSetting).where(AppSetting.key == key))
    if existing is None:
        session.add(AppSetting(key=key, value=value))
    else:
        existing.value = value
    session.commit()


# --- Verwaltung -> Einstellungen ---------------------------------------------------

WINDOW_SIZE_SETTING_KEY = "fenster.startgroesse"
# (Schluessel, Anzeige, Groesse). "automatisch" ist das bisherige Verhalten: so gross,
# wie der Bildschirm erlaubt. Jede Groesse wird auf den Bildschirm begrenzt.
WINDOW_SIZE_OPTIONS: tuple[tuple[str, str, tuple[int, int] | None], ...] = (
    ("automatisch", "Automatisch (so groß wie möglich)", None),
    ("kompakt", "Kompakt (1280 × 800)", (1280, 800)),
    ("mittel", "Mittel (1440 × 900)", (1440, 900)),
    ("gross", "Groß (1680 × 1050)", (1680, 1050)),
    ("maximiert", "Ganzer Bildschirm", None),
)
DEFAULT_RHYTHM_SETTING_KEY = "kunden.standard_rhythmus_wochen"
# 4 Wochen ist der haeufigste Rhythmus in der Lieferkunden-Liste (221 von 861 Kunden).
DEFAULT_RHYTHM_WEEKS = 4
PAYMENT_TERM_SETTING_KEY = "rechnung.zahlungsziel_tage"
STORAGE_ROOT_SETTING_KEY = "ablage.arbeitsordner"
LOCK_DATE_SETTING_KEY = "belege.festgeschrieben_bis"
# Automationen (Vorschlag 2026-10-17): Standardwerte, unter Einstellungen aenderbar.
CALLS_PER_DAY_SETTING_KEY = "kunden.anrufe_pro_tag"
DEFAULT_CALLS_PER_DAY = 40
DEPOSIT_STAGES_SETTING_KEY = "pfand.stufen"
DEFAULT_DEPOSIT_STAGES = (150, 310, 450)
AUTO_FEE_SETTING_KEY = "lieferpauschale.automatisch"
FEE_THRESHOLD_SETTING_KEY = "lieferpauschale.ab_traegern"
DEFAULT_FEE_THRESHOLD = 6
# Betrag der Lieferpauschale (Christiane, 30.11.2026: jetzt 5,90 EUR, vorher 3,90 EUR).
FEE_AMOUNT_SETTING_KEY = "lieferpauschale.betrag_cent"
DEFAULT_FEE_CENTS = 590
REMINDER_DAYS_SETTING_KEY = "erinnerung.tage_erste"
REMINDER_SECOND_DAYS_SETTING_KEY = "erinnerung.tage_zweite"
DEFAULT_REMINDER_DAYS = 14
REMINDER_TEXT_SETTING_KEY = "erinnerung.text"
DEFAULT_REMINDER_TEXT = (
    "sicher ist es Ihrer Aufmerksamkeit entgangen: Für die unten aufgeführte Rechnung "
    "haben wir noch keinen Zahlungseingang festgestellt. Wir bitten Sie, den offenen "
    "Betrag in den nächsten Tagen zu überweisen. Sollte sich Ihre Zahlung mit diesem "
    "Schreiben überschnitten haben, betrachten Sie es bitte als gegenstandslos."
)
AUTO_BACKUP_TARGET_SETTING_KEY = "sicherung.automatisch_ziel"
# Sicherung von Hand: zuletzt gewaehlter Zielordner (z. B. USB-Stick) und Zeitpunkt.
BACKUP_TARGET_SETTING_KEY = "sicherung.zielordner"
LAST_BACKUP_SETTING_KEY = "sicherung.letzte"


# Schriftgroesse der Oberflaeche: (Schluessel, Anzeige, Faktor auf die Grundschrift).
FONT_SIZE_SETTING_KEY = "oberflaeche.schriftgroesse"
FONT_SIZE_OPTIONS: tuple[tuple[str, str, float], ...] = (
    ("normal", "Normal", 1.0),
    ("gross", "Groß", 1.15),
    ("sehr_gross", "Sehr groß", 1.3),
)


def font_scale_for(option: str) -> float:
    return next((scale for key, _label, scale in FONT_SIZE_OPTIONS if key == option), 1.0)


def get_font_size_option(session: Session) -> str:
    value = get_setting(session, FONT_SIZE_SETTING_KEY)
    return value if value in {key for key, _label, _scale in FONT_SIZE_OPTIONS} else "normal"


def set_font_size_option(session: Session, option: str) -> None:
    set_setting(session, FONT_SIZE_SETTING_KEY, option)


def get_window_size_option(session: Session) -> str:
    value = get_setting(session, WINDOW_SIZE_SETTING_KEY)
    return value if value in {key for key, _label, _size in WINDOW_SIZE_OPTIONS} else "automatisch"


def set_window_size_option(session: Session, option: str) -> None:
    set_setting(session, WINDOW_SIZE_SETTING_KEY, option)


def get_default_rhythm_weeks(session: Session) -> int:
    return _positive_int_setting(session, DEFAULT_RHYTHM_SETTING_KEY, DEFAULT_RHYTHM_WEEKS)


def set_default_rhythm_weeks(session: Session, weeks: int) -> None:
    set_setting(session, DEFAULT_RHYTHM_SETTING_KEY, str(max(1, int(weeks))))


def get_payment_term_days(session: Session) -> int:
    value = get_setting(session, PAYMENT_TERM_SETTING_KEY)
    try:
        return max(0, int(value)) if value is not None else UEBERWEISUNG_ZAHLUNGSZIEL_TAGE
    except ValueError:
        return UEBERWEISUNG_ZAHLUNGSZIEL_TAGE


def set_payment_term_days(session: Session, days: int) -> None:
    set_setting(session, PAYMENT_TERM_SETTING_KEY, str(max(0, int(days))))


def get_storage_root(session: Session) -> Path | None:
    """Arbeitsordner, in dem der Ordner "Kunden" liegt (Basis fuer relative Kundenpfade)."""
    value = get_setting(session, STORAGE_ROOT_SETTING_KEY)
    return Path(value) if value else None


def set_storage_root(session: Session, path: Path) -> None:
    set_setting(session, STORAGE_ROOT_SETTING_KEY, str(path))


def ensure_storage_root(session: Session, current_dir: Path) -> Path:
    """Beim ersten Start wird der bisherige Startordner festgeschrieben.

    Damit aendert sich fuer eine laufende Installation nichts, aber der Ablageort
    haengt ab jetzt nicht mehr davon ab, wie das Programm gestartet wird.
    """
    root = get_storage_root(session)
    if root is None:
        root = current_dir
        set_storage_root(session, root)
    return root


def get_calls_per_day(session: Session) -> int:
    return _positive_int_setting(session, CALLS_PER_DAY_SETTING_KEY, DEFAULT_CALLS_PER_DAY)


def set_calls_per_day(session: Session, value: int) -> None:
    set_setting(session, CALLS_PER_DAY_SETTING_KEY, str(max(1, int(value))))


def get_deposit_stages(session: Session) -> tuple[int, ...]:
    """Pfandstufen in Cent fuer die Pfand-Rueckgabe-Auswahl."""
    value = get_setting(session, DEPOSIT_STAGES_SETTING_KEY)
    if not value:
        return DEFAULT_DEPOSIT_STAGES
    stages = sorted({int(part) for part in value.split(",") if part.strip().isdigit() and int(part) > 0})
    return tuple(stages) or DEFAULT_DEPOSIT_STAGES


def set_deposit_stages(session: Session, stages: list[int] | tuple[int, ...]) -> None:
    set_setting(session, DEPOSIT_STAGES_SETTING_KEY, ",".join(str(stage) for stage in sorted(set(stages)) if stage > 0))


def is_auto_fee_enabled(session: Session) -> bool:
    return get_setting(session, AUTO_FEE_SETTING_KEY) != "false"


def set_auto_fee_enabled(session: Session, enabled: bool) -> None:
    set_setting(session, AUTO_FEE_SETTING_KEY, "true" if enabled else "false")


def get_fee_threshold(session: Session) -> int:
    return _positive_int_setting(session, FEE_THRESHOLD_SETTING_KEY, DEFAULT_FEE_THRESHOLD)


def set_fee_threshold(session: Session, value: int) -> None:
    set_setting(session, FEE_THRESHOLD_SETTING_KEY, str(max(1, int(value))))


def get_fee_cents(session: Session) -> int:
    return _positive_int_setting(session, FEE_AMOUNT_SETTING_KEY, DEFAULT_FEE_CENTS)


def set_fee_cents(session: Session, cents: int) -> None:
    set_setting(session, FEE_AMOUNT_SETTING_KEY, str(max(1, int(cents))))


def get_reminder_days(session: Session) -> tuple[int, int]:
    return (
        _positive_int_setting(session, REMINDER_DAYS_SETTING_KEY, DEFAULT_REMINDER_DAYS),
        _positive_int_setting(session, REMINDER_SECOND_DAYS_SETTING_KEY, DEFAULT_REMINDER_DAYS),
    )


def set_reminder_days(session: Session, first: int, second: int) -> None:
    set_setting(session, REMINDER_DAYS_SETTING_KEY, str(max(1, int(first))))
    set_setting(session, REMINDER_SECOND_DAYS_SETTING_KEY, str(max(1, int(second))))


def get_reminder_text(session: Session) -> str:
    return get_setting(session, REMINDER_TEXT_SETTING_KEY) or DEFAULT_REMINDER_TEXT


def set_reminder_text(session: Session, text: str | None) -> None:
    set_setting(session, REMINDER_TEXT_SETTING_KEY, (text or "").strip() or None)


# Ordner, in den jede Rechnungs-/Gutschrift-PDF zusaetzlich fuer den DATEV-Export
# kopiert wird (Lieferscheine nie). Leer = Standard neben der Datenbank.
DATEV_FOLDER_SETTING_KEY = "datev.ordner"


def get_datev_folder(session: Session) -> Path | None:
    value = get_setting(session, DATEV_FOLDER_SETTING_KEY)
    return Path(value) if value else None


def set_datev_folder(session: Session, path: Path | None) -> None:
    set_setting(session, DATEV_FOLDER_SETTING_KEY, str(path) if path else None)


# Ordner fuer Rechnungen mit SEPA-Lastschrift (Christiane, 30.11.2026): Von dort
# werden die Lastschriften eingezogen. Leer = keine Kopie.
SEPA_FOLDER_SETTING_KEY = "sepa.ordner"


def get_sepa_folder(session: Session) -> Path | None:
    value = get_setting(session, SEPA_FOLDER_SETTING_KEY)
    return Path(value) if value else None


def set_sepa_folder(session: Session, path: Path | None) -> None:
    set_setting(session, SEPA_FOLDER_SETTING_KEY, str(path) if path else None)


def get_auto_backup_target(session: Session) -> Path | None:
    value = get_setting(session, AUTO_BACKUP_TARGET_SETTING_KEY)
    return Path(value) if value else None


def set_auto_backup_target(session: Session, path: Path | None) -> None:
    set_setting(session, AUTO_BACKUP_TARGET_SETTING_KEY, str(path) if path else None)


def get_lock_date(session: Session) -> str | None:
    """Rechnungen/Gutschriften bis zu diesem Datum (ISO) sind festgeschrieben; None = aus."""
    return get_setting(session, LOCK_DATE_SETTING_KEY) or None


def set_lock_date(session: Session, iso_date: str | None) -> None:
    set_setting(session, LOCK_DATE_SETTING_KEY, iso_date or None)


# Belegausgabe: was beim Erstellen automatisch entsteht (Vorschlag Belegausgabe).
# Rechnung/Gutschrift bekommen ihre PDF sofort (geht an Kunde und DATEV, enthaelt die
# E-Rechnung); Lieferschein und Excel nur per Knopf.
AUTO_OUTPUT_DEFAULTS = {"Rechnung": {"pdf"}, "Gutschrift": {"pdf"}, "Lieferschein": set()}


def get_auto_outputs(session: Session, document_type: str) -> set[str]:
    value = get_setting(session, f"ausgabe.automatisch.{document_type}")
    if value is None:
        return set(AUTO_OUTPUT_DEFAULTS.get(document_type, set()))
    return {part for part in value.split(",") if part in {"pdf", "excel"}}


def set_auto_outputs(session: Session, document_type: str, assets: set[str]) -> None:
    set_setting(session, f"ausgabe.automatisch.{document_type}", ",".join(sorted(assets & {"pdf", "excel"})))


def _positive_int_setting(session: Session, key: str, default: int) -> int:
    value = get_setting(session, key)
    try:
        number = int(value) if value is not None else default
    except ValueError:
        return default
    return number if number > 0 else default


GIROCODE_SETTING_KEY = "rechnung.girocode"


def is_girocode_enabled(session: Session) -> bool:
    """GiroCode auf Ueberweisungs-Rechnungen; Standard aus."""
    return get_setting(session, GIROCODE_SETTING_KEY) == "true"


def set_girocode_enabled(session: Session, enabled: bool) -> None:
    set_setting(session, GIROCODE_SETTING_KEY, "true" if enabled else "false")


LETTERHEAD_PAPER_SETTING_KEY = "druck.briefbogenpapier"


def is_letterhead_paper(session: Session) -> bool:
    """Liegt vorgedrucktes Briefbogenpapier im Drucker? Standard ja - so druckt der
    Betrieb bisher die Ordner-Excel. Dann wird ohne Briefbogen-Hintergrund gedruckt;
    die abgelegten PDFs behalten ihn (Mail, Archiv)."""
    return get_setting(session, LETTERHEAD_PAPER_SETTING_KEY) != "false"


def set_letterhead_paper(session: Session, enabled: bool) -> None:
    set_setting(session, LETTERHEAD_PAPER_SETTING_KEY, "true" if enabled else "false")


def is_e_invoice_enabled(session: Session) -> bool:
    return get_setting(session, E_INVOICE_ENABLED_SETTING_KEY) == "true"


def set_e_invoice_enabled(session: Session, enabled: bool) -> None:
    set_setting(session, E_INVOICE_ENABLED_SETTING_KEY, "true" if enabled else "false")


def ensure_default_product_units(session: Session) -> None:
    for sort_order, value in enumerate(DEFAULT_PRODUCT_UNITS):
        _add_option_if_missing(session, PRODUCT_UNIT_CATEGORY, value, sort_order)
    session.commit()


def list_product_units(session: Session) -> list[str]:
    ensure_default_product_units(session)
    return list(
        session.scalars(
            select(DropdownOption.value)
            .where(DropdownOption.category == PRODUCT_UNIT_CATEGORY)
            .where(DropdownOption.is_active == True)  # noqa: E712
            .order_by(DropdownOption.sort_order, DropdownOption.value)
        )
    )


def add_product_unit(session: Session, value: str) -> DropdownOption:
    clean_value = value.strip()
    if not clean_value:
        raise ValueError("Einheit darf nicht leer sein.")
    existing = session.scalar(
        select(DropdownOption)
        .where(DropdownOption.category == PRODUCT_UNIT_CATEGORY)
        .where(DropdownOption.value == clean_value)
        .limit(1)
    )
    if existing is not None:
        existing.is_active = True
        session.commit()
        session.refresh(existing)
        return existing

    max_sort_order = len(list_product_units(session))
    option = DropdownOption(
        category=PRODUCT_UNIT_CATEGORY,
        value=clean_value,
        sort_order=max_sort_order,
        is_active=True,
    )
    session.add(option)
    session.commit()
    session.refresh(option)
    return option


def _add_option_if_missing(session: Session, category: str, value: str, sort_order: int) -> None:
    exists = (
        session.scalar(
            select(DropdownOption.id)
            .where(DropdownOption.category == category)
            .where(DropdownOption.value == value)
            .limit(1)
        )
        is not None
    )
    if not exists:
        session.add(DropdownOption(category=category, value=value, sort_order=sort_order, is_active=True))


# Belegnummern-Format je Geschaeftsjahr (JSON-Liste von Staenden "gilt ab Jahr").
# Ohne Eintrag gilt der Standard RE-2027-000001. Aendern nur ueber
# number_suggestion_service.aendere_belegnummer_format (Geschaeftsjahr-Sperre).
NUMBER_FORMAT_SETTING_KEY = "belegnummer.format"


def get_number_format_staende(session: Session) -> tuple["FormatStand", ...]:
    from ..kern.regeln.belegnummer import FormatStand, Nummernformat

    value = get_setting(session, NUMBER_FORMAT_SETTING_KEY)
    if not value:
        return ()
    try:
        eintraege = json.loads(value)
        staende = []
        for eintrag in eintraege:
            fmt = Nummernformat(
                rechnung=str(eintrag["rechnung"]),
                lieferschein=str(eintrag["lieferschein"]),
                gutschrift=str(eintrag["gutschrift"]),
                trenner=str(eintrag["trenner"]),
                stellen=int(eintrag["stellen"]),
            )
            if not fmt.fehler():
                staende.append(FormatStand(int(eintrag["ab_jahr"]), fmt))
    except (ValueError, KeyError, TypeError):
        return ()
    return tuple(sorted(staende, key=lambda stand: stand.ab_jahr))


def set_number_format_staende(session: Session, staende, geaendert_am: str) -> None:
    eintraege = [
        {
            "ab_jahr": stand.ab_jahr,
            "rechnung": stand.format.rechnung,
            "lieferschein": stand.format.lieferschein,
            "gutschrift": stand.format.gutschrift,
            "trenner": stand.format.trenner,
            "stellen": stand.format.stellen,
            "geaendert_am": geaendert_am,
        }
        for stand in staende
    ]
    set_setting(session, NUMBER_FORMAT_SETTING_KEY, json.dumps(eintraege, ensure_ascii=False))
