from pathlib import Path

import pytest

from getraenkeladen_tool.services.file_naming_service import (
    build_document_paths,
    default_customer_folder,
    windows_taugliche_pfadangabe,
)


def test_build_document_paths_uses_concept_file_schema():
    paths = build_document_paths(
        customer_folder=Path("Kunden/Cafe Nord"),
        document_type="Rechnung",
        document_number="RG/1001",
        customer_name="Cafe Nord GmbH",
        document_date="2026-06-21",
    )

    assert paths.excel_path == Path("Kunden/Cafe Nord/2026-06-21_RE_RG-1001_Cafe_Nord_GmbH.xlsx")
    assert paths.pdf_path == Path("Kunden/Cafe Nord/2026-06-21_RE_RG-1001_Cafe_Nord_GmbH.pdf")


def test_build_document_paths_uses_delivery_order_ls_prefix():
    paths = build_document_paths(
        customer_folder=Path("Kunden/Gasthof Sued"),
        document_type="Lieferauftrag",
        document_number="42",
        customer_name="Gasthof Sued",
        document_date="2026-06-21",
    )

    assert paths.excel_path.name == "2026-06-21_LS_42_Gasthof_Sued.xlsx"


@pytest.mark.parametrize(
    ("document_type", "document_number", "expected"),
    [
        # Die vorgeschlagenen Nummern tragen das Kuerzel schon: kein "RE_RE" / "LS_LS".
        ("Rechnung", "RE-20261017-2", "2026-10-17_RE-20261017-2_Cafe_Nord.pdf"),
        ("Lieferschein", "LS-20261017-1", "2026-10-17_LS-20261017-1_Cafe_Nord.pdf"),
        ("Lieferauftrag", "LS 42", "2026-10-17_LS_42_Cafe_Nord.pdf"),
        ("Gutschrift", "GS-1", "2026-10-17_GS-1_Cafe_Nord.pdf"),
        ("Rechnung", "re-7", "2026-10-17_re-7_Cafe_Nord.pdf"),
        # Ohne eigenes Kuerzel bleibt die Belegart im Namen erkennbar.
        ("Rechnung", "12345", "2026-10-17_RE_12345_Cafe_Nord.pdf"),
        ("Rechnung", "REWE-7", "2026-10-17_RE_REWE-7_Cafe_Nord.pdf"),
        ("Lieferschein", "RE-20261017-2", "2026-10-17_LS_RE-20261017-2_Cafe_Nord.pdf"),
    ],
)
def test_document_type_prefix_is_not_repeated_when_the_number_carries_it(document_type, document_number, expected):
    paths = build_document_paths(
        customer_folder=Path("Kunden/Cafe Nord"),
        document_type=document_type,
        document_number=document_number,
        customer_name="Cafe Nord",
        document_date="2026-10-17",
    )

    assert paths.pdf_path.name == expected


def test_build_document_paths_removes_characters_windows_forbids():
    paths = build_document_paths(
        customer_folder=Path("Kunden/Design -S-"),
        document_type="Rechnung",
        document_number="RE:1?",
        customer_name='Design >S< "Habermeier" *1933 | Nord',
        document_date="2026-06-21",
    )

    assert not set('<>:"|?*') & set(paths.pdf_path.name)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Cafe Nord", "Kunden/Cafe Nord"),
        ("Design >S<", "Kunden/Design -S-"),
        ("Habermeier Isabella  *1933", "Kunden/Habermeier Isabella -1933"),
        ("Dr. Kasper/Schilling", "Kunden/Dr. Kasper-Schilling"),
        ("Altmann sen.", "Kunden/Altmann sen"),
        ("  Bengler Fam. ", "Kunden/Bengler Fam"),
        ("CON", "Kunden/CON_"),
        ("...", "Kunden/ohne_angabe"),
    ],
)
def test_default_customer_folder_is_valid_on_windows(name, expected):
    assert default_customer_folder(name) == expected


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        ("Kunden/Cafe Nord", "Kunden/Cafe Nord"),
        ("Kunden/Design >S<", "Kunden/Design -S-"),
        ("Kunden/Habermeier Isabella  *1933", "Kunden/Habermeier Isabella  -1933"),
        ("C:\\Kunden\\Cafe Nord", "C:\\Kunden\\Cafe Nord"),
        ("D:/Kunden/Wer? Wo:", "D:/Kunden/Wer- Wo-"),
    ],
)
def test_stored_folder_paths_keep_drive_and_lose_forbidden_characters(stored, expected):
    assert windows_taugliche_pfadangabe(stored) == expected
