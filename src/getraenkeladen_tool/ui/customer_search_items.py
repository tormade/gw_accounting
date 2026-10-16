"""Baut die SearchableSelect-Tupel fuer Kundenauswahl-Felder.

Ein Ort fuer die Frage "was ist sichtbar, was ist nur durchsuchbar" - alle drei
Kundenauswahl-Stellen (Übersicht, Kundenakte, Bestellaufnahme) nutzen dieselbe
Aufbereitung, damit sich Adresse/Telefon/Ansprechpartner ueberall gleich
verhalten, statt an jeder Stelle leicht abweichend zusammengebaut zu werden.
"""

from collections.abc import Iterable

from ..models import Customer


def customer_search_items(customers: Iterable[Customer]) -> list[tuple[str, int, str, str, str]]:
    """(label, value, sichtbarer Untertext, Gruppe, zusaetzlicher Suchtext) je Kunde.

    Der sichtbare Untertext bleibt bewusst kurz (Adresse, erste Zeile · Telefon),
    damit die Zeile in der Liste nicht ueberladen wirkt. Ansprechpartner,
    Kontakt-E-Mail, Lieferhinweise und der Ordnerpfad sind trotzdem auffindbar -
    nur eben nicht permanent sichtbar.
    """
    return [
        (
            customer.name,
            customer.id,
            _visible_subtitle(customer),
            "",
            _search_extra(customer),
        )
        for customer in customers
    ]


def _first_address_line(customer: Customer) -> str:
    if not customer.address:
        return ""
    return customer.address.splitlines()[0].strip()


def _visible_subtitle(customer: Customer) -> str:
    return " · ".join(value for value in (_first_address_line(customer), customer.phone or "") if value)


def _search_extra(customer: Customer) -> str:
    return " | ".join(
        value
        for value in (
            getattr(customer, "customer_number", None) or "",
            customer.address or "",
            customer.phone or "",
            customer.contact_name or "",
            customer.contact_email or "",
            customer.delivery_notes or "",
            customer.folder_path or "",
        )
        if value
    )
