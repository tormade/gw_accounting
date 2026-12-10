from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile
from xml.etree import ElementTree as ET

from openpyxl import load_workbook

from ..kern.regeln.beleg import BelegParameter, PfandRueckgabe, Position, berechne_beleg
from ..kern.regeln.leergut import lieferschein_leergutzeilen
from .file_service import ensure_parent_folder


NUMMER_LABEL = "Nr."
TEMPLATE_PATH = Path(__file__).resolve().parents[3] / "templates" / "vorlage_liefern_bar.xlsx"
FIRST_ITEM_ROW = 13
MAX_ITEM_ROW = 30
FIRST_RETURN_ROW = 34
MAX_RETURN_ROW = 39
DELIVERY_FEE_CENTS = 390
DELIVERY_NOTE_FOOTER = "Die Ware bleibt bis zur vollstaendigen Bezahlung Eigentum von Getraenke Winklmeier."
THANK_YOU_TEXT = "Vielen Dank fuer Ihren Einkauf"


def build_invoice_workbook(
    output_path: Path,
    customer_name: str,
    document_number: str,
    line_items: list[dict],
    document_date: str | None = None,
    deposit_returns: list[dict] | None = None,
    delivery_fee_enabled: bool = False,
    delivery_fee_cents: int = DELIVERY_FEE_CENTS,
    invoice_footer_text: str | None = None,
    source_workbook_path: Path | None = None,
    document_title: str = "Rechnung",
    preise_netto: bool = False,
) -> None:
    _build_document_workbook(
        output_path,
        document_title,
        customer_name,
        document_number,
        line_items,
        document_date,
        deposit_returns or [],
        delivery_fee_enabled,
        delivery_fee_cents,
        None,
        invoice_footer_text,
        source_workbook_path,
        preise_netto=preise_netto,
    )


def build_delivery_note_workbook(
    output_path: Path,
    customer_name: str,
    document_number: str,
    line_items: list[dict],
    document_date: str | None = None,
    deposit_returns: list[dict] | None = None,
    delivery_fee_enabled: bool = False,
    delivery_fee_cents: int = DELIVERY_FEE_CENTS,
    delivery_comment: str | None = None,
    footer_text: str | None = None,
    source_workbook_path: Path | None = None,
    deposit_stages: tuple[int, ...] = (),
    preise_netto: bool = False,
) -> None:
    _build_document_workbook(
        output_path,
        "Lieferschein",
        customer_name,
        document_number,
        line_items,
        document_date,
        deposit_returns or [],
        delivery_fee_enabled,
        delivery_fee_cents,
        delivery_comment,
        footer_text or DELIVERY_NOTE_FOOTER,
        source_workbook_path,
        deposit_stages=tuple(deposit_stages),
        preise_netto=preise_netto,
    )


def _build_document_workbook(
    output_path: Path,
    document_title: str,
    customer_name: str,
    document_number: str,
    line_items: list[dict],
    document_date: str | None,
    deposit_returns: list[dict],
    delivery_fee_enabled: bool,
    delivery_fee_cents: int,
    delivery_comment: str | None,
    footer_text: str | None,
    source_workbook_path: Path | None,
    deposit_stages: tuple[int, ...] = (),
    preise_netto: bool = False,
) -> None:
    ensure_parent_folder(output_path)

    preserve_customer_template = source_workbook_path is not None and source_workbook_path.exists()
    workbook = load_workbook(source_workbook_path if preserve_customer_template else TEMPLATE_PATH)
    workbook.calculation.calcMode = "auto"
    workbook.calculation.forceFullCalc = True
    workbook.calculation.fullCalcOnLoad = True
    workbook.calculation.calcOnSave = True
    sheet = workbook.active

    sheet["A8"] = document_title
    # Auch in alte Kundendateien ("Re. Nr." stand sogar auf Lieferscheinen): Die Nummer
    # traegt ihr Kuerzel selbst, das Etikett heisst fuer alle Belege nur "Nr.".
    sheet["E8"] = NUMMER_LABEL
    sheet["F8"] = document_number
    sheet["B10"] = customer_name
    sheet["C5"] = _document_date_value(document_date)
    sheet["D1"] = delivery_comment or None
    sheet["A45"] = footer_text or None
    sheet["B48"] = THANK_YOU_TEXT

    if len(line_items) > MAX_ITEM_ROW - FIRST_ITEM_ROW + 1:
        raise ValueError("Die Winklmeier-Vorlage erlaubt maximal 18 Positionszeilen.")
    if len(deposit_returns) > MAX_RETURN_ROW - FIRST_RETURN_ROW + 1:
        raise ValueError("Die Winklmeier-Vorlage erlaubt maximal 6 Pfandrueckgabe-Zeilen.")

    beleg_summen = berechne_beleg(
        positionen=[
            Position(
                bezeichnung=item["name"],
                menge=item["quantity"],
                preis_cents=item["unit_price_cents"],
                pfand_cents=item.get("deposit_cents", 0),
                mwst_satz=item.get("vat_rate_percent", 19.0) / 100,
                ist_zuschlag=bool(item.get("is_surcharge")),
            )
            for item in line_items
        ],
        ruecknahmen=[
            PfandRueckgabe(
                bezeichnung=deposit_return["name"],
                menge=deposit_return["quantity"],
                pfand_cents=deposit_return["deposit_cents"],
            )
            for deposit_return in deposit_returns
        ],
        parameter=BelegParameter(
            lieferpauschale_aktiv=delivery_fee_enabled, lieferpauschale_cents=delivery_fee_cents, preise_netto=preise_netto
        ),
    )

    cached_formula_values = {}
    item_rows_by_name: dict[str, int] = {}
    empty_item_rows: list[int] = []
    for row in range(FIRST_ITEM_ROW, MAX_ITEM_ROW + 1):
        current_name = sheet.cell(row=row, column=2).value
        if preserve_customer_template and current_name:
            item_rows_by_name[_normalize_lookup(str(current_name))] = row
            sheet.cell(row=row, column=1).value = None
        else:
            empty_item_rows.append(row)
            sheet.cell(row=row, column=1).value = None
            sheet.cell(row=row, column=2).value = None
            sheet.cell(row=row, column=3).value = None
            sheet.cell(row=row, column=4).value = None
        sheet.cell(row=row, column=5, value=f"=(C{row}+D{row})*A{row}")
        cached_formula_values[f"E{row}"] = 0

    return_rows_by_deposit: dict[int, int] = {}
    empty_return_rows: list[int] = []
    for row in range(FIRST_RETURN_ROW, MAX_RETURN_ROW + 1):
        deposit_cents = _negative_money_cell_to_positive_cents(sheet.cell(row=row, column=3).value)
        if preserve_customer_template and deposit_cents:
            return_rows_by_deposit[deposit_cents] = row
            sheet.cell(row=row, column=1).value = None
        else:
            empty_return_rows.append(row)
            sheet.cell(row=row, column=1).value = None
            sheet.cell(row=row, column=2).value = None
            sheet.cell(row=row, column=3).value = None
        sheet.cell(row=row, column=5, value=f"=(C{row}+D{row})*A{row}")
        cached_formula_values[f"E{row}"] = 0

    # Zwei Durchgaenge: zuerst bekannte Artikel auf ihre angestammte Zeile der Kunden-Vorlage
    # legen, danach freie Zeilen belegen und notfalls ungenutzte Altzeilen wiederverwenden
    # (verhindert IndexError bei vollen Kundenvorlagen + neuen Artikeln/Zuschlaegen).
    assigned_item_rows: dict[int, int] = {}
    unmatched_item_indices: list[int] = []
    for index, item in enumerate(line_items):
        lookup_name = _normalize_lookup(item["name"])
        target_row = item_rows_by_name.pop(lookup_name, None)
        if target_row is not None:
            assigned_item_rows[index] = target_row
        else:
            unmatched_item_indices.append(index)

    reusable_item_rows = sorted(item_rows_by_name.values())
    for index in unmatched_item_indices:
        if empty_item_rows:
            assigned_item_rows[index] = empty_item_rows.pop(0)
        elif reusable_item_rows:
            target_row = reusable_item_rows.pop(0)
            for col in (1, 2, 3, 4, 6):
                sheet.cell(row=target_row, column=col).value = None
            assigned_item_rows[index] = target_row
        else:
            raise ValueError("Die Winklmeier-Vorlage erlaubt maximal 18 Positionszeilen.")

    for index, item in enumerate(line_items):
        target_row = assigned_item_rows[index]
        quantity = item["quantity"]
        unit_price = item["unit_price_cents"] / 100
        deposit = item.get("deposit_cents", 0) / 100
        line_total_cents = beleg_summen.positionssummen_cents[index]
        sheet.cell(row=target_row, column=2, value=item["name"])
        if item.get("is_heading"):
            # Zwischenueberschrift: nur Text, keine Betraege.
            sheet.cell(row=target_row, column=1, value=None)
            sheet.cell(row=target_row, column=3, value=None)
            sheet.cell(row=target_row, column=4, value=None)
            continue
        if item.get("is_surcharge"):
            # Zuschlag: keine Menge in Spalte A (damit =SUM(A13:A30) ihn nicht als Kiste zaehlt).
            sheet.cell(row=target_row, column=1, value=None)
            sheet.cell(row=target_row, column=3, value=deposit if deposit else None)
            sheet.cell(row=target_row, column=4, value=unit_price)
            if item.get("note"):
                sheet.cell(row=target_row, column=6, value=item["note"])
            formula = f"=D{target_row}" if quantity == 1 else f"=D{target_row}*{quantity}"
            sheet.cell(row=target_row, column=5, value=formula)
            cached_formula_values[f"E{target_row}"] = _cents_to_euro(line_total_cents)
            continue
        sheet.cell(row=target_row, column=1, value=quantity if quantity > 0 else None)
        sheet.cell(row=target_row, column=3, value=deposit)
        sheet.cell(row=target_row, column=4, value=unit_price)
        if item.get("note"):
            sheet.cell(row=target_row, column=6, value=item["note"])
        sheet.cell(row=target_row, column=5, value=f"=(C{target_row}+D{target_row})*A{target_row}")
        cached_formula_values[f"E{target_row}"] = _cents_to_euro(line_total_cents)

    sheet["A31"] = 1 if delivery_fee_enabled else 0
    sheet["B31"] = "Lieferpauschale"
    sheet["C31"] = None
    sheet["D31"] = _cents_to_euro(delivery_fee_cents)
    sheet["E31"] = "=(C31+D31)*A31"
    cached_formula_values["E31"] = _cents_to_euro(beleg_summen.lieferpauschale_cents)

    # Lieferschein: Pfandstufen vorgedruckt (wie in der Ordner-Excel), der Fahrer traegt
    # die Anzahl ein. Stufen, die die Kunden-Excel schon vorgedruckt hat, bleiben stehen.
    reihenfolge = lieferschein_leergutzeilen(
        [deposit_return["deposit_cents"] for deposit_return in deposit_returns],
        deposit_stages,
        max_zeilen=MAX_RETURN_ROW - FIRST_RETURN_ROW + 1,
    )
    # Erst vorhandene Stufen der Kundenvorlage fuer echte Rueckgaben sichern, danach
    # in der Reihenfolge von ``reihenfolge`` die freien Zeilen vergeben (bei voller
    # Kundenvorlage notfalls ungenutzte Altzeilen wiederverwenden, kein IndexError).
    matched_return_rows: dict[int, int] = {}
    for index, cents in reihenfolge:
        if index is not None and cents in return_rows_by_deposit:
            matched_return_rows[index] = return_rows_by_deposit.pop(cents)
    reusable_return_rows = sorted(
        row for cents, row in return_rows_by_deposit.items()
        if all(stage_cents != cents for _idx, stage_cents in reihenfolge)
    )

    for index, cents in reihenfolge:
        if index is None:
            if cents in return_rows_by_deposit or not empty_return_rows:
                continue  # steht in der Kunden-Excel schon vorgedruckt / kein Platz
            target_row = empty_return_rows.pop(0)
            sheet.cell(row=target_row, column=3, value=-cents / 100)
            sheet.cell(row=target_row, column=5, value=f"=(C{target_row}+D{target_row})*A{target_row}")
            cached_formula_values[f"E{target_row}"] = 0
            continue
        deposit_return = deposit_returns[index]
        quantity = deposit_return["quantity"]
        deposit_cents = deposit_return["deposit_cents"]
        target_row = matched_return_rows.get(index)
        if target_row is None:
            if empty_return_rows:
                target_row = empty_return_rows.pop(0)
            elif reusable_return_rows:
                target_row = reusable_return_rows.pop(0)
                for col in (1, 2, 3):
                    sheet.cell(row=target_row, column=col).value = None
            else:
                raise ValueError("Die Winklmeier-Vorlage erlaubt maximal 6 Pfandrueckgabe-Zeilen.")
        line_total_cents = beleg_summen.ruecknahme_summen_cents[index]
        sheet.cell(row=target_row, column=1, value=quantity)
        if not preserve_customer_template:
            sheet.cell(row=target_row, column=2, value=deposit_return["name"])
        sheet.cell(row=target_row, column=3, value=-deposit_cents / 100)
        sheet.cell(row=target_row, column=5, value=f"=(C{target_row}+D{target_row})*A{target_row}")
        cached_formula_values[f"E{target_row}"] = _cents_to_euro(line_total_cents)

    sheet["A32"] = f"=SUM(A{FIRST_ITEM_ROW}:A{MAX_ITEM_ROW})"
    sheet["F32"] = f"=SUM(E{FIRST_ITEM_ROW}:E31)"
    sheet["F40"] = f"=SUM(E{FIRST_RETURN_ROW}:E{MAX_RETURN_ROW})"
    if preise_netto:
        # Netto-Beleg: Summe der Zeilen ist netto, MwSt. obendrauf (gleich wie PDF).
        sheet["F41"] = "=F32+F40"
        sheet["F42"] = (
            "=ROUND(F41*0.19,2)"
            if [gruppe.mwst_satz for gruppe in beleg_summen.mwst_gruppen] in ([], [0.19])
            else _cents_to_euro(beleg_summen.mwst_cents)
        )
    elif [gruppe.mwst_satz for gruppe in beleg_summen.mwst_gruppen] in ([], [0.19]):
        sheet["F41"] = "=ROUND(F43/1.19,2)"
        sheet["F42"] = "=F43-F41"
    else:
        # Gemischte Steuersaetze (z. B. Milch 7 %): Die Vorlagenformel kennt nur 19 %,
        # deshalb die fertig berechneten Werte (gleich wie PDF und E-Rechnung).
        sheet["F41"] = _cents_to_euro(beleg_summen.netto_cents)
        sheet["F42"] = _cents_to_euro(beleg_summen.mwst_cents)
    sheet["F43"] = "=F41+F42" if preise_netto else "=F32+F40"

    cached_formula_values.update(
        {
            "A32": beleg_summen.mengen_summe,
            "F32": _cents_to_euro(beleg_summen.lieferwert_cents + beleg_summen.lieferpauschale_cents),
            "F40": _cents_to_euro(beleg_summen.pfand_rueckgabe_cents),
            "F41": _cents_to_euro(beleg_summen.netto_cents),
            "F42": _cents_to_euro(beleg_summen.mwst_cents),
            "F43": _cents_to_euro(beleg_summen.brutto_cents),
        }
    )

    workbook.save(output_path)
    _store_cached_formula_values(output_path, cached_formula_values)


def _document_date_value(document_date: str | None) -> datetime:
    if document_date:
        try:
            return datetime.strptime(document_date, "%Y-%m-%d")
        except ValueError:
            pass
    return datetime.combine(date.today(), datetime.min.time())


def _cents_to_euro(cents: int) -> int | float:
    euros = cents / 100
    return int(euros) if cents % 100 == 0 else euros


def _normalize_lookup(value: str) -> str:
    return " ".join(value.strip().casefold().split())


def _negative_money_cell_to_positive_cents(value) -> int:
    if value is None:
        return 0
    try:
        cents = round(float(value) * 100)
    except (TypeError, ValueError):
        return 0
    return abs(cents) if cents < 0 else 0


def _store_cached_formula_values(output_path: Path, cached_formula_values: dict[str, int | float]) -> None:
    worksheet_path = "xl/worksheets/sheet1.xml"
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ET.register_namespace("", namespace)

    with NamedTemporaryFile(delete=False, dir=output_path.parent, suffix=".xlsx") as tmp_file:
        tmp_path = Path(tmp_file.name)
    try:
        with ZipFile(output_path, "r") as source_zip:
            with ZipFile(tmp_path, "w", ZIP_DEFLATED) as target_zip:
                for item in source_zip.infolist():
                    data = source_zip.read(item.filename)
                    if item.filename == worksheet_path:
                        data = _worksheet_xml_with_cached_values(data, cached_formula_values, namespace)
                    target_zip.writestr(item, data)
        tmp_path.replace(output_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def _worksheet_xml_with_cached_values(
    worksheet_xml: bytes,
    cached_formula_values: dict[str, int | float],
    namespace: str,
) -> bytes:
    root = ET.fromstring(worksheet_xml)
    ns = f"{{{namespace}}}"
    for cell in root.findall(f".//{ns}c"):
        coordinate = cell.attrib.get("r")
        if coordinate not in cached_formula_values:
            continue
        if cell.find(f"{ns}f") is None:
            continue
        cell.attrib.pop("t", None)
        value = cell.find(f"{ns}v")
        if value is None:
            value = ET.SubElement(cell, f"{ns}v")
        value.text = str(cached_formula_values[coordinate])
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
