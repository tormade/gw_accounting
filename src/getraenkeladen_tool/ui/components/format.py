"""Einheitliche Darstellung von Betraegen und Daten in der Oberflaeche."""

from datetime import date

LEER = "–"


def euro(cents: int | None) -> str:
    """1234567 -> "12.345,67 €"; None -> "–"."""
    if cents is None:
        return LEER
    sign = "−" if cents < 0 else ""
    value = abs(cents)
    whole, rest = divmod(value, 100)
    whole_text = f"{whole:,}".replace(",", ".")
    return f"{sign}{whole_text},{rest:02d} €"


def datum(iso_value: str | None) -> str:
    """"2026-07-02" -> "02.07.2026"; unbekannt bleibt wie es ist, leer -> "–"."""
    if not iso_value:
        return LEER
    try:
        return date.fromisoformat(iso_value).strftime("%d.%m.%Y")
    except ValueError:
        return iso_value


def text(value: object) -> str:
    rendered = "" if value is None else str(value).strip()
    return rendered or LEER
