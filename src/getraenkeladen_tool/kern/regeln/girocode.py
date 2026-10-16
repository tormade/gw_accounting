"""GiroCode (EPC-QR, European Payments Council EPC069-12, Version 002).

Der Text im QR-Code fuellt in der Banking-App Empfaenger, IBAN, Betrag und
Verwendungszweck vor. Kernregel ohne Abhaengigkeiten.
"""

from dataclasses import dataclass

MAX_BETRAG_CENTS = 99_999_999_999  # 999.999.999,99 EUR laut Standard


@dataclass(frozen=True)
class GiroKonto:
    name: str
    iban: str
    bic: str | None = None


def epc_text(konto: GiroKonto, betrag_cents: int, verwendungszweck: str) -> str | None:
    """Inhalt des QR-Codes; None, wenn der Betrag nicht ueberwiesen werden kann."""
    if betrag_cents <= 0 or betrag_cents > MAX_BETRAG_CENTS:
        return None
    euro, cent = divmod(betrag_cents, 100)
    return "\n".join(
        [
            "BCD",
            "002",
            "1",  # UTF-8
            "SCT",
            (konto.bic or "").replace(" ", "").upper(),
            konto.name.strip()[:70],
            konto.iban.replace(" ", "").upper(),
            f"EUR{euro}.{cent:02d}",
            "",  # Zweck-Code
            "",  # strukturierte Referenz
            verwendungszweck.strip()[:140],
        ]
    )
