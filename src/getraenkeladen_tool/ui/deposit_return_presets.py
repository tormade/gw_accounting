from ..services.deposit_service import DEPOSIT_RETURN_PRESETS as SERVICE_DEPOSIT_RETURN_PRESETS
from ..services.deposit_service import deposit_presets


DEPOSIT_RETURN_PRESETS = tuple((preset.label, preset.deposit_cents) for preset in SERVICE_DEPOSIT_RETURN_PRESETS)


def fill_deposit_choices(combo, stages: tuple[int, ...]) -> None:
    """Pfandarten aus den Einstellungen (Verwaltung -> Datenpflege -> Pfandstufen)."""
    current = combo.currentData()
    combo.blockSignals(True)
    combo.clear()
    for preset in deposit_presets(stages):
        combo.addItem(preset.label, preset.deposit_cents)
    index = combo.findData(current)
    combo.setCurrentIndex(index if index >= 0 else 0)
    combo.blockSignals(False)
