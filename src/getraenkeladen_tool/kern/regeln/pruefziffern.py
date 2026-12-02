"""Pruefziffern fuer IBAN und deutsche USt-IdNr. (wie Odoo base_iban / base_vat).

Kernregel ohne Abhaengigkeiten: erkennt Tippfehler und Platzhalter, bevor sie in
einer Rechnung oder E-Rechnung landen.
"""


def iban_gueltig(iban: str | None) -> bool:
    """ISO 13616: Laendercode + Pruefziffern, Modulo 97 == 1."""
    value = (iban or "").replace(" ", "").upper()
    if len(value) < 15 or not value[:2].isalpha() or not value[2:4].isdigit() or not value.isalnum():
        return False
    rearranged = value[4:] + value[:4]
    return int("".join(str(int(char, 36)) for char in rearranged)) % 97 == 1


def ust_id_gueltig(ust_id: str | None) -> bool:
    """Deutsche USt-IdNr.: DE + 9 Ziffern, Pruefziffer nach ISO 7064 MOD 11,10.

    Andere Laender werden nur auf das Format (Laendercode + Ziffern/Buchstaben) geprueft."""
    value = (ust_id or "").replace(" ", "").upper()
    if len(value) < 4 or not value[:2].isalpha():
        return False
    if value[:2] != "DE":
        return value[2:].isalnum()
    digits = value[2:]
    if len(digits) != 9 or not digits.isdigit():
        return False
    product = 10
    for char in digits[:8]:
        total = (int(char) + product) % 10
        if total == 0:
            total = 10
        product = (2 * total) % 11
    check = 11 - product
    if check == 10:
        check = 0
    return check == int(digits[8])
