"""Liste als Excel (Odoo: Export der Listenansicht, Dolibarr: Export einer Liste).

Bekommt, was eine Liste gerade zeigt (Kopfzeile + sichtbare Zeilen als Text), und
schreibt eine Arbeitsmappe mit echten Werten: Betraege als Zahl mit Euro-Format,
Daten als Datum, ganze Zahlen als Zahl. So kann in Excel weitergerechnet,
gefiltert und sortiert werden.
"""

from datetime import datetime
from pathlib import Path
import re

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from ..kern.regeln.betrag import anzeige_betrag_cents
from .file_service import ensure_parent_folder

EURO_FORMAT = '#,##0.00 "€";-#,##0.00 "€"'
DATE_FORMAT = "DD.MM.YYYY"
_DATE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
_INT = re.compile(r"^-?\d{1,9}$")


class Betrag(int):
    """Cent-Betrag, der als Euro-Zahl mit Euro-Format in die Zelle kommt."""


def write_list_workbook(
    path: Path,
    title: str,
    headers: list[str],
    rows: list[list],
    sum_columns: set[int] | None = None,
) -> Path:
    """Zellen als Text werden erkannt (Betrag, Datum, Zahl); ``sum_columns`` (1-basiert)
    bekommen eine Summenzeile mit Formel, damit Excel nach Aenderungen weiterrechnet."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = _sheet_title(title)
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="EEEEEE")
    widths = [len(header) for header in headers]
    for row_index, row in enumerate(rows, start=2):
        for column_index, text in enumerate(row, start=1):
            cell = sheet.cell(row=row_index, column=column_index)
            cell.value, number_format = _typed(text)
            if number_format:
                cell.number_format = number_format
            if column_index <= len(widths):
                widths[column_index - 1] = max(widths[column_index - 1], len(_shown(text)))
    if sum_columns and rows:
        total_row = len(rows) + 2
        sheet.cell(row=total_row, column=1, value="Summe").font = Font(bold=True)
        for column_index in sorted(sum_columns):
            letter = get_column_letter(column_index)
            cell = sheet.cell(row=total_row, column=column_index, value=f"=SUM({letter}2:{letter}{total_row - 1})")
            cell.number_format = EURO_FORMAT
            cell.font = Font(bold=True)
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = min(max(width + 2, 8), 60)
    sheet.freeze_panes = "A2"
    if headers:
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(len(rows) + 1, 1)}"
    ensure_parent_folder(path)
    workbook.save(path)
    return path


def list_file_name(title: str, now: datetime | None = None) -> str:
    safe = re.sub(r"[^\w\- ]+", "", title, flags=re.UNICODE).strip().replace(" ", "_") or "Liste"
    return f"{safe}_{(now or datetime.now()):%Y-%m-%d_%H%M%S}.xlsx"


def _shown(value) -> str:
    if isinstance(value, Betrag):
        return f"{value / 100:,.2f} €"
    if isinstance(value, datetime):
        return "00.00.0000"
    return "" if value is None else str(value)


def _typed(text) -> tuple[object, str | None]:
    if isinstance(text, Betrag):
        return int(text) / 100, EURO_FORMAT
    if isinstance(text, datetime):
        return text, DATE_FORMAT
    if text is not None and not isinstance(text, str):
        return text, None
    value = (text or "").strip()
    if not value:
        return None, None
    cents = anzeige_betrag_cents(value)
    if cents is not None:
        return cents / 100, EURO_FORMAT
    match = _DATE.match(value)
    if match:
        day, month, year = (int(part) for part in match.groups())
        try:
            return datetime(year, month, day), DATE_FORMAT
        except ValueError:
            return value, None
    if _INT.match(value) and not (len(value) > 1 and value.startswith("0")):
        return int(value), None  # fuehrende Null (PLZ, Telefon) bleibt Text
    return value, None


def _sheet_title(title: str) -> str:
    cleaned = re.sub(r"[\[\]\*\?/\\:]", "", title).strip()
    return (cleaned or "Liste")[:31]
