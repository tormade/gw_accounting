from datetime import date, datetime

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDateEdit


DISPLAY_DATE_FORMAT = "dd.MM.yyyy"


def parse_display_date(value: str) -> str | None:
    text = value.strip()
    if not text:
        return None
    for pattern in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    return None


def to_display_date(value: str | None) -> str:
    if not value:
        return ""
    parsed = parse_display_date(value)
    if parsed is None:
        return value
    return datetime.strptime(parsed, "%Y-%m-%d").strftime("%d.%m.%Y")


def to_iso_date(value: str | None) -> str | None:
    if value is None:
        return None
    return parse_display_date(value)


class DateInput(QDateEdit):
    def __init__(self, iso_date: str | None = None) -> None:
        super().__init__()
        self.setCalendarPopup(True)
        self.setDisplayFormat(DISPLAY_DATE_FORMAT)
        self.setSpecialValueText("kein Termin")
        self.setMinimumDate(QDate(1900, 1, 1))
        self.setMaximumDate(QDate(2999, 12, 31))
        self.set_iso_date(iso_date)

    def iso_date(self) -> str:
        if self.date() == self.minimumDate():
            return ""
        return self.date().toString("yyyy-MM-dd")

    def set_iso_date(self, value: str | None) -> None:
        if value:
            self.setDate(_qdate_from_iso(value))
        else:
            self.setDate(self.minimumDate())


def _qdate_from_iso(value: str) -> QDate:
    parsed = parse_display_date(value) or date.today().isoformat()
    year, month, day = (int(part) for part in parsed.split("-"))
    return QDate(year, month, day)


def ask_date(parent, title: str, label: str, initial: str | None = None) -> str | None:
    """Kleiner Dialog: ein Datum waehlen (vorbelegt heute). None bei Abbruch."""
    from datetime import date as _date

    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout

    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    form = QFormLayout(dialog)
    field = DateInput(initial or _date.today().isoformat())
    form.addRow(label, field)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Drucken")
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
    from .layouts import set_button_role

    set_button_role(buttons.button(QDialogButtonBox.StandardButton.Ok), "primary")
    set_button_role(buttons.button(QDialogButtonBox.StandardButton.Cancel), "quiet")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    from .components.screen_fit import keep_on_screen

    keep_on_screen(dialog)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return field.iso_date() or None
