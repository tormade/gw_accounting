from dataclasses import dataclass
from pathlib import Path
import re


@dataclass(slots=True)
class DocumentPaths:
    excel_path: Path
    pdf_path: Path


DOCUMENT_TYPE_PREFIXES = {
    "Rechnung": "RE",
    "Lieferauftrag": "LS",
    "Lieferschein": "LS",
    "Gutschrift": "GS",
}

# Zeichen, die Windows in Datei- und Ordnernamen nicht zulaesst. Kundennamen aus der
# Lieferkundenliste enthalten sie ("Design >S<", "Habermeier Isabella *1933").
WINDOWS_VERBOTEN = re.compile(r'[<>:"|?*\x00-\x1f]')
WINDOWS_RESERVIERT = {"CON", "PRN", "AUX", "NUL"} | {f"{art}{n}" for art in ("COM", "LPT") for n in range(1, 10)}


def build_document_paths(
    customer_folder: Path,
    document_type: str,
    document_number: str,
    customer_name: str,
    document_date: str,
) -> DocumentPaths:
    prefix = DOCUMENT_TYPE_PREFIXES[document_type]
    number = _safe_filename_part(document_number)
    # Vorgeschlagene Nummern tragen das Kuerzel schon ("RE-20261017-2"); doppelt waere "RE_RE-...".
    traegt_kuerzel = re.match(rf"{prefix}(?![A-Za-z])", number, re.IGNORECASE) is not None
    filename_stem = "_".join(
        [
            _safe_filename_part(document_date),
            *([] if traegt_kuerzel else [prefix]),
            number,
            _safe_filename_part(customer_name),
        ]
    )
    excel_path = customer_folder / f"{filename_stem}.xlsx"
    return DocumentPaths(excel_path=excel_path, pdf_path=excel_path.with_suffix(".pdf"))


def default_customer_folder(name: str) -> str:
    """Kundenordner relativ zum Ablageordner, z. B. "Kunden/Cafe Nord"."""
    cleaned = WINDOWS_VERBOTEN.sub("-", name.replace("/", "-").replace("\\", "-"))
    cleaned = " ".join(cleaned.split()).strip(" .") or "ohne_angabe"
    if cleaned.upper() in WINDOWS_RESERVIERT:
        cleaned += "_"
    return f"Kunden/{cleaned}"


def windows_taugliche_pfadangabe(path: str) -> str:
    """Gespeicherten Ordnerpfad bereinigen; Trenner und Laufwerk ("C:") bleiben."""
    laufwerk = path[:2] if re.match(r"[A-Za-z]:", path) else ""
    return laufwerk + WINDOWS_VERBOTEN.sub("-", path[len(laufwerk):])


def _safe_filename_part(value: str) -> str:
    safe = WINDOWS_VERBOTEN.sub("-", value.strip().replace("/", "-").replace("\\", "-"))
    safe = "_".join(part for part in safe.replace(".", " ").split() if part)
    return safe or "ohne_angabe"
