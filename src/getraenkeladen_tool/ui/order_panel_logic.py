"""Ausgelagerte Konstanten, Datenstrukturen und reine Pruef-/Formatierlogik fuer ``OrderPanel``.

Trennt textliche Vorgaben, Zeilenvalidierung und Warnungsgruppierung vom Qt-Widget-Aufbau.
"""

from dataclasses import dataclass

from ..kern.regeln import begriffe
from ..kern.regeln.betrag import parse_euro_cents

ORDER_PANEL_ACTIONS = {
    "orderHelpButton": "?",
    "newOrderButton": "Neue Bestellung",
    "copyOrderButton": "Als neue Bestellung kopieren",
    "refreshOrderDataButton": "Daten neu laden",
    "suggestOrderNumberButton": "Vorschlagen",
    "addOrderLineButton": "Hinzufügen",
    "removeOrderLineButton": "Markierten Artikel entfernen",
    "saveOrderButton": "Bestellung speichern",
    # Ein Klick fuer den haeufigsten Weg: speichern und gleich den Lieferschein oeffnen.
    "createDeliveryNoteFromOrderButton": begriffe.SPEICHERN_UND_LIEFERSCHEIN,
    "createInvoiceFromOrderButton": "Rechnung erstellen",
}
ORDER_BUTTON_ROLES = {
    "newOrderButton": "secondary",
    "copyOrderButton": "quiet",
    "refreshOrderDataButton": "quiet",
    "suggestOrderNumberButton": "quiet",
    "addOrderLineButton": "secondary",
    "removeOrderLineButton": "danger",
    "saveOrderButton": "primary",
    "createDeliveryNoteFromOrderButton": "secondary",
    "createInvoiceFromOrderButton": "secondary",
}

ORDER_LINE_COLUMNS = ("Artikel", "Menge", "Preis €", "Pfand je Stück €", "Summe €")
ASSORTMENT_COLUMNS = ("Artikel", "Letzte Menge", "Preis aktuell", "Preis Excel", "Hinweis")
ORDER_COLUMNS = ("Bestellung", "Kunde", "Lieferdatum", "Zeitfenster", "Status")
MORE_DETAILS_TITLE = "Weitere Angaben"
NEXT_STEP_NEW_ORDER = (
    "Lieferung erst später? „Bestellung speichern“. Geht sie gleich raus? "
    "„Speichern und Lieferschein erstellen“."
)
ORDER_PANEL_SECTIONS = (
    "Kunde und Lieferdatum",
    "Artikel (Vollgut)",
    "↩ Leergut zurück",
)
ORDER_HELP_TEXT = (
    "Kunde und Lieferdatum: Kunde, Lieferdatum und Zeitfenster prüfen. Das Zeitfenster ist aus der letzten "
    "Bestellung vorbelegt. Die Bestellnummer wird vorgeschlagen und steht unter „Weitere Angaben“.\n\n"
    "Artikel (Vollgut): was geliefert wird. Die letzten Mengen stehen schon da; Menge direkt in der Tabelle "
    "ändern, weitere Artikel unten über „Artikel hinzufügen“. Preis und Pfand kommen aus dem Artikelstamm.\n\n"
    "Leergut zurück: leere Kisten, die der Kunde zurückgibt. Je Pfandstufe nur die Anzahl eintippen – "
    "das wird abgezogen. Meist erst, wenn der Lieferschein zurück ist.\n\n"
    "Unten: Die Leiste mit Summe und „Bestellung speichern“ bleibt immer sichtbar (Strg+S speichert). "
    "„Speichern und Lieferschein erstellen“ speichert und öffnet gleich den Lieferschein. "
    "Frühere Bestellungen stehen im Kundenbereich."
)
ORDER_GUIDANCE_STEPS = (
    "Kunde suchen und letzte Mengen als Vorlage sehen.",
    "Neue Mengen und Artikel erfassen, Leergut getrennt darunter.",
    "Bestellung speichern und danach den Lieferschein erstellen.",
)
ORDER_CONTEXT_ACTIONS = {
    "open": "Bestellung öffnen",
    "copy": "Als neue Bestellung kopieren",
    "create_delivery_note": "Lieferschein erstellen",
    "create_invoice": "Rechnung erstellen",
    "archive": "Bestellung archivieren",
}
DATE_FIELD_WIDGETS = ("delivery_date",)


@dataclass(frozen=True, slots=True)
class PreviousOrderSuggestionRow:
    product_id: int | None
    source_product_name: str
    product_name: str | None
    last_quantity: int
    excel_price_cents: int
    excel_deposit_cents: int
    current_price_cents: int
    current_deposit_cents: int
    price_decision: str = "letzte_bestellung"
    price_differs_from_central: bool = False
    needs_review: bool = False
    price_is_override: bool = False


def is_quantity(text: str, *, allow_zero: bool) -> bool:
    value = text.strip()
    if not value.isdigit():
        return False
    return allow_zero or int(value) > 0


def format_automation_warnings(warnings) -> str:
    grouped = {
        "Blocker": [warning for warning in warnings if getattr(warning, "severity", "") == "error"],
        "Warnungen": [warning for warning in warnings if getattr(warning, "severity", "warning") == "warning"],
        "Hinweise": [
            warning
            for warning in warnings
            if getattr(warning, "severity", "") not in {"error", "warning"}
        ],
    }
    message = "Prüfung vor dem Speichern:\n\n"
    for title, entries in grouped.items():
        if not entries:
            continue
        message += f"{title}:\n"
        message += "\n".join(f"- {warning.message}" for warning in entries)
        message += "\n\n"
    return message + "\n\nTrotzdem speichern?"


def validate_order_table_rows(rows: list[tuple[int, str, int | None, str | None, str, str]]) -> list[str]:
    """Prueft Tabellenzeilen (row_index, name, resolved_product_id, qty_text, price_text, deposit_text)."""
    problems: list[str] = []
    for row_index, name, product_id, qty_text, price_text, deposit_text in rows:
        clean_name = name.strip()
        label = clean_name or f"Zeile {row_index + 1}"
        if not clean_name:
            problems.append(f"{label}: kein Artikel eingetragen.")
            continue
        if product_id is None:
            problems.append(f"{label}: Artikel ist nicht in der Artikelliste. Bitte neu auswählen.")
        if qty_text is not None and not is_quantity(qty_text, allow_zero=True):
            problems.append(f'{label}: Menge "{qty_text}" ist keine ganze Zahl.')
        for field, value in (("Preis", price_text), ("Pfand", deposit_text)):
            try:
                parse_euro_cents(value)
            except ValueError:
                problems.append(f'{label}: {field} "{value}" ist kein gültiger Betrag.')
    return problems
