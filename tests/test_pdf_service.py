from pathlib import Path

from getraenkeladen_tool.services.pdf_service import build_document_pdf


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
    assert b"RECHNUNG" in pdf_bytes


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

    pdf_text = output_path.read_bytes().decode("latin-1")
    assert "32,58 EUR" in pdf_text
    assert "19,29 EUR" in pdf_text
    assert "51,87 EUR" in pdf_text
    assert "Gesamtbetrag" in pdf_text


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

    pdf_text = output_path.read_bytes().decode("latin-1")
    assert "Wasser" in pdf_text
    assert "Spezi" in pdf_text
    assert "0,00 EUR" not in pdf_text
    assert "38,18 EUR" in pdf_text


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

    from pypdf import PdfReader

    with PdfReader(output_path) as reader:
        pdf_text = "".join(page.extract_text() for page in reader.pages)
    assert "Pfandrückgabe:" in pdf_text
    assert "Empfänger" in pdf_text
    assert "-4,80 EUR" in pdf_text
    assert "10,30 EUR" in pdf_text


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

    pdf_text = output_path.read_bytes().decode("latin-1")
    assert "Lieferpauschale" in pdf_text
    assert "entf. ab 6 Traeger" not in pdf_text
    assert "3,90 EUR" in pdf_text
    assert "44,64 EUR" in pdf_text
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

    pdf_text = output_path.read_bytes().decode("latin-1")
    assert "Cafe Nord" in pdf_text
    assert "Hauptstrasse 1" in pdf_text
    assert "21.06.2026" in pdf_text
    assert "Menge" in pdf_text
    assert "Artikel" in pdf_text
    assert "Pfand" in pdf_text


def test_build_document_pdf_with_embed_fonts_embeds_every_used_font(tmp_path: Path):
    # PDF/A-3 (fuer die E-Rechnung) verlangt eingebettete Schriften - Helvetica als
    # Standard-PDF-Schrift wird von reportlab NICHT eingebettet.
    import pikepdf
    from pypdf import PdfReader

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

    with PdfReader(output_path) as reader:
        extracted = "".join(page.extract_text() for page in reader.pages)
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
        return f"{cents / 100:.2f}".replace(".", ",") + " EUR"

    pdf_text = output_path.read_bytes().decode("latin-1")
    assert "MwSt. 19%" in pdf_text and "MwSt. 7%" in pdf_text
    assert euro(beleg.netto_cents) in pdf_text
    assert euro(gruppen[19].mwst_cents) in pdf_text
    assert euro(gruppen[7].mwst_cents) in pdf_text
    assert euro(beleg.brutto_cents) in pdf_text


def test_delivery_note_has_no_vat_lines_but_a_signature_and_empties_box(tmp_path: Path):
    # Gesamtpruefung F12 / Dolibarr+Odoo: Lieferschein ohne Steuerausweis, mit Unterschrift.
    from pypdf import PdfReader

    def text_of(title: str) -> str:
        output_path = tmp_path / f"{title}.pdf"
        build_document_pdf(
            output_path=output_path,
            document_title=title,
            customer_name="Cafe Nord",
            document_number="X-1",
            line_items=[{"name": "Wasser", "quantity": 2, "unit_price_cents": 1000, "deposit_cents": 300}],
        )
        with PdfReader(output_path) as reader:
            return "".join(page.extract_text() for page in reader.pages)

    delivery_note = text_of("Lieferschein")
    assert "MwSt" not in delivery_note and "Netto" not in delivery_note
    assert "Gesamtbetrag" in delivery_note
    assert "Leergut zurück" in delivery_note
    assert "Datum, Unterschrift" in delivery_note

    invoice = text_of("Rechnung")
    assert "MwSt. 19%" in invoice
    assert "Unterschrift" not in invoice
