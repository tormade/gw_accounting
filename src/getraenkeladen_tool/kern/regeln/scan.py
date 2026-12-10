"""QR-Code-Payload und Erkennung fuer den schnellen Lieferschein-Ruecklauf.

Ein kleiner QR-Code auf dem Lieferschein enthaelt ``GW-LS:<Lieferscheinnummer>``.
Scannt der USB-Handscanner den Code im Suchfeld oder in Strg+K, erkennt diese
Regel die Nummer eindeutig (auch wenn ein Scanner Zeichen leicht abwandelt).
"""

LIEFERSCHEIN_QR_PREFIX = "GW-LS:"


def lieferschein_qr_payload(document_number: str) -> str:
    """Eindeutiger QR-Inhalt fuer einen Lieferschein."""
    return f"{LIEFERSCHEIN_QR_PREFIX}{(document_number or '').strip()}"


def parse_lieferschein_scan(text: str | None) -> str | None:
    """Extrahiert die Lieferscheinnummer aus einem gescannten QR-Code oder None."""
    raw = (text or "").strip()
    if not raw:
        return None
    upper = raw.upper()
    if upper.startswith(LIEFERSCHEIN_QR_PREFIX):
        number = raw[len(LIEFERSCHEIN_QR_PREFIX):].strip()
        return number or None
    return None
