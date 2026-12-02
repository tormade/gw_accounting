from dataclasses import dataclass

from ..schemas import DepositReturnCreate, OrderCreate


@dataclass(frozen=True, slots=True)
class DepositPreset:
    label: str
    deposit_cents: int


@dataclass(frozen=True, slots=True)
class DepositWarning:
    code: str
    message: str


def deposit_presets(stages: tuple[int, ...] | list[int]) -> tuple[DepositPreset, ...]:
    """Pfandstufen (Cent) als Auswahl, z. B. 330 -> "Pfand 3,30 EUR"."""
    return tuple(DepositPreset(f"Pfand {cents / 100:.2f} EUR".replace(".", ","), cents) for cents in sorted(set(stages)))


# Standard, solange unter Verwaltung -> Datenpflege keine Stufen festgelegt sind.
DEPOSIT_RETURN_PRESETS: tuple[DepositPreset, ...] = deposit_presets((150, 310, 450))


def build_deposit_return_line(deposit_cents: int, quantity: int) -> DepositReturnCreate:
    preset = _preset_for_cents(deposit_cents)
    if preset is None:
        raise ValueError("Unbekannte Pfandstufe.")
    return DepositReturnCreate(name=preset.label, quantity=quantity, deposit_cents=preset.deposit_cents)


def validate_deposit_returns(order: OrderCreate, stages: tuple[int, ...] | None = None) -> list[DepositWarning]:
    warnings: list[DepositWarning] = []
    known_stages = set(stages) if stages else {preset.deposit_cents for preset in DEPOSIT_RETURN_PRESETS}
    delivered_carriers = sum(line.quantity for line in order.lines if line.deposit_cents > 0)
    for deposit_return in order.deposit_returns:
        if deposit_return.deposit_cents not in known_stages:
            warnings.append(
                DepositWarning(
                    "unknown_deposit_stage",
                    f"Unbekannte Pfandstufe: {deposit_return.deposit_cents} Cent.",
                )
            )
        if delivered_carriers and deposit_return.quantity > delivered_carriers * 3:
            warnings.append(
                DepositWarning(
                    "high_deposit_return",
                    f"Sehr hohe Pfandrueckgabe: {deposit_return.quantity} x {deposit_return.deposit_cents / 100:.2f} EUR.",
                )
            )
    return warnings


def _preset_for_cents(deposit_cents: int) -> DepositPreset | None:
    for preset in DEPOSIT_RETURN_PRESETS:
        if preset.deposit_cents == deposit_cents:
            return preset
    return None


def lieferschein_pfandstufen(session) -> tuple[int, ...]:
    """Pfandstufen fuer den Vordruck auf dem Lieferschein, die haeufigste zuerst.

    Grundlage sind die Stufen aus Verwaltung -> Datenpflege -> Pfandstufen; sortiert
    nach Anzahl der Artikel mit diesem Pfand (bei Winklmeier z. B. 3,10 / 4,50 / 1,50).
    """
    from .datenpflege_service import deposit_stage_candidates
    from .settings_service import get_deposit_stages

    stufen = get_deposit_stages(session)
    anzahl = dict(deposit_stage_candidates(session))
    return tuple(sorted(stufen, key=lambda cents: (-anzahl.get(cents, 0), cents)))
