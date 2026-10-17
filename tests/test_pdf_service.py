from pathlib import Path

from pypdf import PdfReader

from getraenkeladen_tool.services.pdf_service import build_document_pdf

MM = 72 / 25.4


def _text(path: Path) -> str:
    with PdfReader(path) as reader:
        return "".join(page.extract_text() for page in reader.pages)


def _positions(path: Path, page: int = 0) -> dict[str, tuple[float, float]]:
    """Grundlinie je Textstueck in mm: x ab linkem, y ab oberem Seitenrand."""
    found: dict[str, tuple[float, float]] = {}

    def visit(text, cm, tm, _font, _size):
        if text.strip():
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            found.setdefault(text.strip(), (x / MM, 297 - y / MM))

    with PdfReader(path) as reader:
        reader.pages[page].extract_text(visitor_text=visit)
    return found


def _metzgerei_karl(tmp_path: Path, title: str = "Rechnung") -> Path:
    """Echte Rechnung 2606196 aus der Ordner-Excel (_ RE 0525 Metzgerei Karl .xlsx)."""
    items = [
        ("Labertaler Apfelschorle 20x0,5", 0, 1398, 310),
        ("Frucade Colamix 20x0,5", 3, 1048, 310),
        ("Coca Cola 20x0,5", 0, 2298, 450),
        ("Frucade Orange 20x0,5", 0, 1048, 310),
        ("Hofbrauhaus Urhell 20x0,5", 0, 1898, 310),
        ("Ignaz Pils 24x0,33", 0, 1998, 342),
        ("Brunnthaler Still 20x0,5", 3, 748, 310),
        ("Brunnthaler Spritzig 20x0,5", 4, 748, 310),
        ("Labert. ACE 20x0,5", 0, 1698, 310),
        ("Auer Radler 20x0,5", 0, 1798, 310),
        ("Auer Dunkel 20x0,5", 0, 1998, 310),
        ("Huber Weisse Cool & fresh 24x0,33", 0, 1998, 342),
        ("Brunnthaler Johannisb. 20x0,5", 0, 1498, 310),
        ("Moy Naturradler 20x0,5", 1, 1998, 310),
        ("Hofbrauhaus Moy Hell 20x0,5", 3, 1998, 310),
        ("Frucade Zitrone 20x0,5", 2, 1048, 310),
    ]
    output_path = tmp_path / f"{title}-2606196.pdf"
    build_document_pdf(
        output_path,
        title,
        "Metzgerei Karl",
        "2606196",
        [{"name": n, "quantity": q, "unit_price_cents": p, "deposit_cents": d} for n, q, p, d in items],
        deposit_returns=[
            {"name": "Kiste 3,10", "quantity": 14, "deposit_cents": 310},
            {"name": "Kiste 1,50", "quantity": 3, "deposit_cents": 150},
        ],
        document_date="2026-06-10",
        customer_address="Moosburger Str. 55, 85406 Zolling",
        footer_text="Rechnungsbetrag wird per Sepa Basis Lastschrift Mandat eingezogen.",
    )
    return output_path


def test_build_document_pdf_uses_letterhead_config(tmp_path: Path):
    output_path = tmp_path / "RG-1001.pdf"

    build_document_pdf(
        output_path=output_path,
        document_title="Rechnung",
        customer_name="Cafe Nord",
        document_number="RG-1001",
        line_items=[{"name": "Wasser", "quantity": 1, "unit_price_cents": 1299}],
    )

    pdf_bytes = output_path.read_bytes()
    assert pdf_bytes.startswith(b"%PDF-")
    # "Getraenke Winklmeier" steht als PDF-Autor-Metadatum (aus briefkopf.json); der
    # Claim "Wir bringen's einfach" ist Teil der Briefbogen-Grafik (assets/brand/
    # briefbogen.png), also nicht als PDF-Text extrahierbar.
    assert b"Getraenke Winklmeier" in pdf_bytes
    assert b"/Image" in pdf_bytes
    assert "Rechnung" in _text(output_path)


def test_build_document_pdf_includes_line_and_document_totals(tmp_path: Path):
    output_path = tmp_path / "RG-1002.pdf"

    build_document_pdf(
        output_path=output_path,
        document_title="Rechnung",
        customer_name="Cafe Nord",
        document_number="RG-1002",
        line_items=[
            {"name": "Wasser", "quantity": 2, "unit_price_cents": 1299, "deposit_cents": 330},
            {"name": "Spezi", "quantity": 1, "unit_price_cents": 1599, "deposit_cents": 330},
        ],
    )

    pdf_text = _text(output_path)
    assert "32,58 €" in pdf_text
    assert "19,29 €" in pdf_text
    assert "51,87 €" in pdf_text
    assert "Ihr Brutto Rechnungsbetrag" in pdf_text


def test_build_document_pdf_keeps_zero_quantity_lines_without_zero_amount(tmp_path: Path):
    output_path = tmp_path / "RG-NULL.pdf"

    build_document_pdf(
        output_path=output_path,
        document_title="Rechnung",
        customer_name="Cafe Nord",
        document_number="RG-NULL",
        line_items=[
            {"name": "Wasser", "quantity": 0, "unit_price_cents": 1299, "deposit_cents": 330},
            {"name": "Spezi", "quantity": 2, "unit_price_cents": 1599, "deposit_cents": 310},
        ],
    )

    pdf_text = _text(output_path)
    assert "Wasser" in pdf_text
    assert "Spezi" in pdf_text
    assert "0,00 €" not in pdf_text
    assert "38,18 €" in pdf_text


def test_build_document_pdf_reduces_total_by_deposit_returns(tmp_path: Path):
    output_path = tmp_path / "RG-1003.pdf"

    build_document_pdf(
        output_path=output_path,
        document_title="Rechnung",
        customer_name="Cafe Nord",
        document_number="RG-1003",
        line_items=[{"name": "Wasser", "quantity": 1, "unit_price_cents": 1030, "deposit_cents": 480}],
        deposit_returns=[{"name": "Leergut Kiste 4,80", "quantity": 1, "deposit_cents": 480}],
    )

    pdf_text = _text(output_path)
    assert "Pfandrückgabe:" in pdf_text
    assert "Ihre Pfand Rückgabe" in pdf_text
    assert "Cafe Nord" in pdf_text
    assert "-4,80 €" in pdf_text
    assert "10,30 €" in pdf_text


def test_build_document_pdf_includes_delivery_fee_note_and_footer_text(tmp_path: Path):
    output_path = tmp_path / "RG-1005.pdf"

    build_document_pdf(
        output_path=output_path,
        document_title="Rechnung",
        customer_name="Metzgerei Karl",
        document_number="RG-1005",
        line_items=[{"name": "Frucade Colamix 20x0,5", "quantity": 3, "unit_price_cents": 1048, "deposit_cents": 310}],
        delivery_fee_enabled=True,
        note_text="bis13Uhr und ab 15 Uhr",
        footer_text="Rechnungsbetrag wird per Sepa Basis Lastschrift Mandat eingezogen.",
    )

    pdf_text = _text(output_path)
    assert "Lieferpauschale" in pdf_text
    assert "entf. ab 6 Träger" not in pdf_text
    assert "3,90 €" in pdf_text
    assert "44,64 €" in pdf_text
    assert "bis13Uhr und ab 15 Uhr" in pdf_text
    assert "Rechnungsbetrag wird per Sepa Basis Lastschrift Mandat eingezogen." in pdf_text


def test_build_document_pdf_includes_customer_document_date_and_table_headers(tmp_path: Path):
    output_path = tmp_path / "RG-1004.pdf"

    build_document_pdf(
        output_path=output_path,
        document_title="Rechnung",
        customer_name="Cafe Nord",
        document_number="RG-1004",
        line_items=[{"name": "Wasser", "quantity": 1, "unit_price_cents": 1299, "deposit_cents": 330}],
        document_date="2026-06-21",
        customer_address="Hauptstrasse 1",
    )

    pdf_text = _text(output_path)
    assert "Cafe Nord" in pdf_text
    assert "Hauptstrasse 1" in pdf_text
    assert "21.06.2026" in pdf_text
    assert "Sonntag, 21. Juni 2026" in pdf_text  # Datum oben rechts wie in der Ordner-Excel
    assert "Anz." in pdf_text
    assert "Produkt" in pdf_text
    assert "Pfand" in pdf_text


def test_build_document_pdf_with_embed_fonts_embeds_every_used_font(tmp_path: Path):
    # PDF/A-3 (fuer die E-Rechnung) verlangt eingebettete Schriften - Helvetica als
    # Standard-PDF-Schrift wird von reportlab NICHT eingebettet.
    import pikepdf

    output_path = tmp_path / "RG-1005.pdf"
    build_document_pdf(
        output_path=output_path,
        document_title="Rechnung",
        customer_name="Cafe Nord",
        document_number="RG-1005",
        line_items=[{"name": "Wasser", "quantity": 2, "unit_price_cents": 1299, "deposit_cents": 330}],
        document_date="2026-06-21",
        footer_text="Bitte ueberweisen.",
        embed_fonts=True,
    )

    extracted = _text(output_path)
    # Der sichtbare Text bleibt inhaltlich gleich - nur die Kodierung im PDF
    # aendert sich (eingebettete Schrift statt Standard-14-Schrift).
    assert "Cafe Nord" in extracted
    assert "Wasser" in extracted

    with pikepdf.open(output_path) as pdf:
        for page in pdf.pages:
            for _name, font in page.Resources.get("/Font", {}).items():
                if font.get("/BaseFont") in ("/Helvetica", "/Helvetica-Bold"):
                    continue  # bekannte reportlab-Einschraenkung, siehe pdf_service.py Kommentar
                descriptor = font.get("/FontDescriptor")
                assert descriptor is not None
                assert "/FontFile2" in descriptor


def test_build_document_pdf_shows_vat_per_rate_from_the_shared_calculation(tmp_path: Path):
    # Gesamtpruefung F1/F2: Steueraufschluesselung je Satz, Werte aus berechne_beleg.
    from getraenkeladen_tool.kern.regeln.beleg import BelegParameter, Position, berechne_beleg

    output_path = tmp_path / "RG-7.pdf"
    line_items = [
        {"name": "Wasser", "quantity": 2, "unit_price_cents": 1000, "deposit_cents": 300, "vat_rate_percent": 19.0},
        {"name": "H-Milch", "quantity": 1, "unit_price_cents": 2150, "deposit_cents": 0, "vat_rate_percent": 7.0},
    ]
    build_document_pdf(
        output_path=output_path,
        document_title="Rechnung",
        customer_name="Cafe Nord",
        document_number="RG-7",
        line_items=line_items,
    )
    beleg = berechne_beleg(
        [Position("Wasser", 2, 1000, 300, 0.19), Position("H-Milch", 1, 2150, 0, 0.07)], [], BelegParameter()
    )
    gruppen = {round(g.mwst_satz * 100): g for g in beleg.mwst_gruppen}

    def euro(cents: int) -> str:
        return f"{cents / 100:.2f}".replace(".", ",") + " €"

    pdf_text = _text(output_path)
    assert "19% Mehrwertsteuer" in pdf_text and "7% Mehrwertsteuer" in pdf_text
    assert "Netto Rechnungsbetrag" in pdf_text
    assert euro(beleg.netto_cents) in pdf_text
    assert euro(gruppen[19].mwst_cents) in pdf_text
    assert euro(gruppen[7].mwst_cents) in pdf_text
    assert euro(beleg.brutto_cents) in pdf_text


def test_delivery_note_has_no_vat_lines_but_a_signature_and_empties_box(tmp_path: Path):
    # Gesamtpruefung F12 / Dolibarr+Odoo: Lieferschein ohne Steuerausweis, mit Unterschrift.
    def text_of(title: str) -> str:
        output_path = tmp_path / f"{title}.pdf"
        build_document_pdf(
            output_path=output_path,
            document_title=title,
            customer_name="Cafe Nord",
            document_number="X-1",
            line_items=[{"name": "Wasser", "quantity": 2, "unit_price_cents": 1000, "deposit_cents": 300}],
        )
        return _text(output_path)

    delivery_note = text_of("Lieferschein")
    assert "Mehrwertsteuer" not in delivery_note and "Netto" not in delivery_note
    assert "Gesamtbetrag" in delivery_note
    assert "Leergut zurück" in delivery_note
    assert "Bemerkungen" in delivery_note
    assert "Datum, Unterschrift" in delivery_note

    invoice = text_of("Rechnung")
    assert "19% Mehrwertsteuer" in invoice
    assert "Unterschrift" not in invoice


def test_invoice_matches_the_golden_values_of_the_real_folder_invoice(tmp_path: Path):
    # Golden-File: Metzgerei Karl, Rechnung 2606196 (siehe AGENTS.md, Akzeptanz Onboarding).
    pdf_text = _text(_metzgerei_karl(tmp_path))

    assert "40,74 €" in pdf_text  # Frucade Colamix: 3 x (10,48 + 3,10)
    assert "234,28 €" in pdf_text  # Ihr Lieferwert
    assert "-47,90 €" in pdf_text  # Ihre Pfand Rueckgabe
    assert "156,62 €" in pdf_text  # Netto
    assert "29,76 €" in pdf_text  # 19 % MwSt.
    assert "186,38 €" in pdf_text  # Brutto
    assert "Lieferpauschale" not in pdf_text


def test_invoice_sits_on_the_letterhead_like_the_folder_excel(tmp_path: Path):
    """Die Ordner-Excel wird auf den Briefbogen gedruckt: A4, 95 %, Rand links 5,5 cm,
    oben 2,5 cm. Erwartete Zeilenbaender (mm ab Oberkante) aus deren Zeilenhoehen."""
    positions = _positions(_metzgerei_karl(tmp_path))

    def in_row(text: str, top: float, bottom: float) -> None:
        _x, baseline = positions[text]
        assert top < baseline <= bottom, (text, baseline)

    in_row("Metzgerei Karl", 30.0, 35.1)  # Zeile 2
    in_row("Moosburger Str. 55", 35.1, 40.1)  # Zeile 3
    in_row("85406 Zolling", 45.1, 50.1)  # Zeile 5, neben dem Datum
    in_row("Mittwoch, 10. Juni 2026", 45.1, 50.1)
    in_row("Rechnung", 59.4, 65.5)  # Zeile 8, Titelband
    in_row("2606196", 59.4, 65.5)
    in_row("Anz.", 78.3, 82.6)  # Zeile 12, Tabellenkopf
    in_row("Ihr Lieferwert", 163.7, 169.0)  # Zeile 32
    in_row("Ihre Pfand Rückgabe", 214.7, 221.5)  # Zeile 40
    in_row("Ihr Brutto Rechnungsbetrag", 233.5, 240.3)  # Zeile 43

    # Linke Rasterkante 5,5 cm - rechts neben der roten Seitenleiste (49,4 mm).
    assert 55.0 <= positions["Anz."][0] < 56.5
    assert 55.0 <= positions["Metzgerei Karl"][0] < 56.5


def test_long_product_names_do_not_move_the_totals(tmp_path: Path):
    def gross_baseline(name: str) -> float:
        output_path = tmp_path / f"{len(name)}.pdf"
        build_document_pdf(
            output_path,
            "Rechnung",
            "Cafe Nord",
            "RE-1",
            [{"name": name, "quantity": 1, "unit_price_cents": 1000, "deposit_cents": 0}],
        )
        return _positions(output_path)["Ihr Brutto Rechnungsbetrag"][1]

    short = gross_baseline("Wasser")
    wrapped = gross_baseline("Bio-Apfelschorle naturtrüb aus Streuobstwiesen, Mehrweg-Glasflasche 12x0,7")
    assert abs(short - wrapped) < 0.5


def test_delivery_note_of_a_full_customer_assortment_fits_on_one_page(tmp_path: Path):
    # Fruehere Fassung lief bei 16 Artikeln + Pfand auf eine zweite Seite (Tagesdruck!).
    with PdfReader(_metzgerei_karl(tmp_path, "Lieferschein")) as reader:
        assert len(reader.pages) == 1


def test_address_from_the_customer_list_is_split_into_street_and_town(tmp_path: Path):
    output_path = tmp_path / "RE-2.pdf"
    build_document_pdf(
        output_path,
        "Rechnung",
        "Cafe Nord",
        "RE-2",
        [{"name": "Wasser", "quantity": 1, "unit_price_cents": 1000}],
        customer_address="Marktplatz 4, 85354 Freising",
    )
    positions = _positions(output_path)
    assert positions["Marktplatz 4"][1] < positions["85354 Freising"][1]
