"""Drucken auf vorgedrucktes Briefbogenpapier (Wunsch Thomas 2026-10-17).

Die abgelegte PDF behaelt den Briefbogen - sie geht per Mail raus und muss nicht
eingescannt werden. Gedruckt wird auf Papier, das den Briefbogen schon traegt; die
Druckfassung kommt deshalb ohne Hintergrundbild.
"""

import os
from pathlib import Path

import pikepdf
from pypdf import PdfReader

from getraenkeladen_tool.models import Customer
from getraenkeladen_tool.schemas import DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.daily_print_service import build_daily_print
from getraenkeladen_tool.services.document_service import create_document
from getraenkeladen_tool.services.druck_service import beleg_drucken, druckfassung
from getraenkeladen_tool.services.pdf_service import build_document_pdf, ohne_briefbogen
from getraenkeladen_tool.services.settings_service import is_letterhead_paper, set_letterhead_paper

MM = 72 / 25.4


def _images_per_page(path: Path) -> list[int]:
    with pikepdf.open(path) as pdf:
        return [
            sum(1 for xobject in page.obj.Resources.get("/XObject", {}).values() if xobject.get("/Subtype") == "/Image")
            for page in pdf.pages
        ]


def _text(path: Path) -> str:
    with PdfReader(path) as reader:
        return "".join(page.extract_text() for page in reader.pages)


def _customer(session, tmp_path) -> Customer:
    customer = Customer(
        name="Cafe Nord",
        folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
        is_active=True,
        payment_method="Überweisung",
        address="Marktplatz 4, 85354 Freising",
    )
    session.add(customer)
    session.commit()
    return customer


def _document(session, customer, document_type="Rechnung", number="RE-1", delivery_date="2026-10-09"):
    return create_document(
        session,
        DocumentCreate(
            customer_id=customer.id,
            document_type=document_type,
            document_number=number,
            document_date="2026-10-11",
            delivery_date=delivery_date,
            line_items=[DocumentLineItem(name="Wasser 12x0,7", quantity=2, unit_price_cents=1000)],
        ),
        assets=set(),
    )


def test_letterhead_paper_is_the_default_and_can_be_switched_off(session):
    assert is_letterhead_paper(session)  # so druckt der Betrieb bisher die Ordner-Excel
    set_letterhead_paper(session, False)
    assert not is_letterhead_paper(session)


def test_print_copy_drops_only_the_letterhead_image(tmp_path):
    archived = tmp_path / "RE-1.pdf"
    build_document_pdf(
        archived, "Rechnung", "Cafe Nord", "RE-1", [{"name": "Wasser", "quantity": 2, "unit_price_cents": 1000}]
    )

    printed = ohne_briefbogen(archived, tmp_path / "Druck" / "RE-1_Druck.pdf")

    assert _images_per_page(archived) == [1]  # die abgelegte PDF behaelt den Briefbogen
    assert _images_per_page(printed) == [0]
    assert _text(printed) == _text(archived)
    with PdfReader(printed) as reader:
        assert len(reader.pages) == 1


def test_print_copy_keeps_the_girocode(tmp_path):
    from getraenkeladen_tool.kern.regeln.girocode import GiroKonto

    archived = tmp_path / "RE-2.pdf"
    build_document_pdf(
        archived, "Rechnung", "Cafe Nord", "RE-2", [{"name": "Wasser", "quantity": 1, "unit_price_cents": 1190}],
        girocode_konto=GiroKonto("Getränke Winklmeier", "DE89370400440532013000", None),
    )
    printed = ohne_briefbogen(archived, tmp_path / "RE-2_Druck.pdf")

    with pikepdf.open(printed) as pdf:
        operators = [str(operator) for _operands, operator in pikepdf.parse_content_stream(pdf.pages[0])]
    assert "re" in operators  # QR-Code-Module sind Rechtecke, kein Bild - sie bleiben
    assert "GiroCode" in _text(printed)


def test_print_button_opens_a_copy_without_letterhead_and_files_the_full_pdf(session, tmp_path):
    customer = _customer(session, tmp_path)
    invoice = _document(session, customer)

    printed = beleg_drucken(session, invoice.id, print_dir=tmp_path / "Druck")

    assert printed.parent == tmp_path / "Druck" and printed.name == "Rechnung_RE-1_Druck.pdf"
    assert _images_per_page(printed) == [0]
    assert _images_per_page(Path(invoice.pdf_path)) == [1]
    session.refresh(invoice)
    assert invoice.pdf_created_at is not None  # Drucken legt die PDF ab wie der Knopf "PDF"


def test_on_plain_paper_the_filed_pdf_is_printed(session, tmp_path):
    set_letterhead_paper(session, False)
    customer = _customer(session, tmp_path)
    invoice = _document(session, customer)

    assert beleg_drucken(session, invoice.id, print_dir=tmp_path / "Druck") == Path(invoice.pdf_path)
    assert not (tmp_path / "Druck").exists()


def test_locked_previous_print_copy_gets_a_new_name(session, tmp_path, monkeypatch):
    from getraenkeladen_tool.services import druck_service

    source = tmp_path / "RE-1.pdf"
    build_document_pdf(source, "Rechnung", "Cafe Nord", "RE-1", [{"name": "Wasser", "quantity": 1, "unit_price_cents": 1000}])
    target = tmp_path / "RE-1_Druck.pdf"
    real = druck_service.ohne_briefbogen

    def locked_once(src, dst):
        if dst == target:
            raise PermissionError(13, "gesperrt", str(dst))
        return real(src, dst)

    monkeypatch.setattr(druck_service, "ohne_briefbogen", locked_once)
    printed = druckfassung(session, source, target)
    assert printed != target and printed.name.startswith("RE-1_Druck_") and printed.exists()


def test_daily_print_on_letterhead_paper_has_no_background_and_clears_the_sidebar(session, tmp_path):
    customer = _customer(session, tmp_path)
    note = _document(session, customer, "Lieferschein", "LS-1", delivery_date="2026-10-16")

    path = build_daily_print(session, "2026-10-16", tmp_path / "Tagesdruck")

    assert _images_per_page(path) == [0, 0]
    assert _images_per_page(Path(note.pdf_path)) == [1]  # abgelegter Lieferschein mit Briefbogen
    lefts = []

    def visit(text, cm, tm, _font, _size):
        if text.strip():
            lefts.append((tm[4] * cm[0] + cm[4]) / MM)

    with PdfReader(path) as reader:
        reader.pages[0].extract_text(visitor_text=visit)
    # Ladeliste rechts neben der roten Seitenleiste (49,4 mm breit).
    assert lefts and min(lefts) > 50


def test_daily_print_on_plain_paper_keeps_the_letterhead(session, tmp_path):
    set_letterhead_paper(session, False)
    customer = _customer(session, tmp_path)
    _document(session, customer, "Lieferschein", "LS-1", delivery_date="2026-10-16")

    path = build_daily_print(session, "2026-10-16", tmp_path / "Tagesdruck")

    assert _images_per_page(path) == [0, 1]


def test_card_print_button_opens_the_print_copy(session, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getraenkeladen_tool.ui.cards.document_cards import DeliveryNoteCard

    customer = _customer(session, tmp_path)
    note = _document(session, customer, "Lieferschein", "LS-7", delivery_date="2026-10-16")
    card = DeliveryNoteCard(session_factory=lambda: session)
    card.print_dir = tmp_path / "Druck"
    opened = []
    monkeypatch.setattr(card, "_open_file", lambda path: opened.append(Path(path)))
    card.load(note.id)
    assert card.action_bar.button("print").isEnabled()
    assert card.action_bar.button("pdf").text() == "PDF"

    card.action_bar.button("print").click()

    assert opened == [tmp_path / "Druck" / "Lieferschein_LS-7_Druck.pdf"]
    assert _images_per_page(opened[0]) == [0]
    assert Path(note.pdf_path).exists()
