"""Der Belegvorgang haengt nicht mehr fest an Excel und PDF.

Die Ausgabe laeuft ueber den Port `BelegAusgabe`. Ein Test kann deshalb eine
Attrappe einsetzen und den Vorgang pruefen, ohne echte Dateien zu erzeugen.
"""

from pathlib import Path

from getraenkeladen_tool.models import DocumentLine, OpenItem
from getraenkeladen_tool.schemas import CustomerCreate, DepositReturnCreate, DocumentCreate, DocumentLineItem
from getraenkeladen_tool.services.customer_service import create_customer
from getraenkeladen_tool.vorgaenge.beleg_erzeugen import beleg_erzeugen


class AusgabeAttrappe:
    """Merkt sich die Aufrufe, statt Dateien zu schreiben."""

    def __init__(self) -> None:
        self.excel_aufrufe: list[dict] = []
        self.pdf_aufrufe: list[dict] = []

    def schreibe_excel(self, ziel, belegart, kundenname, belegnummer, positionen, **kwargs) -> None:
        self.excel_aufrufe.append(
            {"ziel": ziel, "belegart": belegart, "kundenname": kundenname,
             "belegnummer": belegnummer, "positionen": positionen, **kwargs}
        )

    def schreibe_pdf(self, ziel, belegart, kundenname, belegnummer, positionen, **kwargs) -> None:
        self.pdf_aufrufe.append(
            {"ziel": ziel, "belegart": belegart, "kundenname": kundenname,
             "belegnummer": belegnummer, "positionen": positionen, **kwargs}
        )


def _kunde(session, tmp_path, zahlart="SEPA"):
    return create_customer(
        session,
        CustomerCreate(
            name="Cafe Nord",
            folder_path=str(tmp_path / "Kunden" / "Cafe Nord"),
            payment_method=zahlart,
            address="Marktplatz 4",
        ),
    )


def test_vorgang_nutzt_den_uebergebenen_ausgabe_port(session, tmp_path: Path):
    kunde = _kunde(session, tmp_path)
    ausgabe = AusgabeAttrappe()

    document = beleg_erzeugen(
        session,
        DocumentCreate(
            customer_id=kunde.id,
            document_type="Rechnung",
            document_number="RG-7001",
            delivery_date="2026-07-01",
            line_items=[DocumentLineItem(name="Wasser 12x0,7", quantity=2, unit_price_cents=1299, deposit_cents=330)],
            deposit_returns=[DepositReturnCreate(name="Pfand 3,10 EUR", quantity=1, deposit_cents=310)],
        ),
        ausgabe=ausgabe,
    )

    assert len(ausgabe.excel_aufrufe) == 1
    assert len(ausgabe.pdf_aufrufe) == 1
    assert ausgabe.pdf_aufrufe[0]["belegart"] == "Rechnung"
    assert ausgabe.pdf_aufrufe[0]["kundenname"] == "Cafe Nord"
    assert ausgabe.pdf_aufrufe[0]["kundenadresse"] == "Marktplatz 4"
    assert ausgabe.pdf_aufrufe[0]["pfand_rueckgaben"][0]["name"] == "Pfand 3,10 EUR"

    # Ohne echte Dateien entstehen trotzdem Beleg, Snapshot und offener Posten.
    assert document.document_number == "RG-7001"
    assert session.query(DocumentLine).filter(DocumentLine.document_id == document.id).count() > 0
    assert session.query(OpenItem).count() == 1
    assert not Path(document.excel_path).exists()


def test_zahlart_bestimmt_den_fusstext_ueber_die_kernregel(session, tmp_path: Path):
    kunde = _kunde(session, tmp_path, zahlart="Überweisung")
    ausgabe = AusgabeAttrappe()

    beleg_erzeugen(
        session,
        DocumentCreate(
            customer_id=kunde.id,
            document_type="Rechnung",
            document_number="RG-7002",
            delivery_date="2026-07-01",
            line_items=[DocumentLineItem(name="Wasser 12x0,7", quantity=1, unit_price_cents=1000)],
        ),
        ausgabe=ausgabe,
    )

    assert ausgabe.pdf_aufrufe[0]["fusstext"] == "Bitte überweisen Sie den Rechnungsbetrag bis zum 08.07.2026."
    assert session.query(OpenItem).one().due_date == "2026-07-08"


def test_nur_angeforderte_ausgabe_wird_erzeugt(session, tmp_path: Path):
    kunde = _kunde(session, tmp_path)
    ausgabe = AusgabeAttrappe()

    beleg_erzeugen(
        session,
        DocumentCreate(
            customer_id=kunde.id,
            document_type="Lieferschein",
            document_number="LS-7003",
            delivery_date="2026-07-01",
            line_items=[DocumentLineItem(name="Wasser 12x0,7", quantity=1, unit_price_cents=1000)],
        ),
        assets={"excel"},
        ausgabe=ausgabe,
    )

    assert len(ausgabe.excel_aufrufe) == 1
    assert ausgabe.excel_aufrufe[0]["belegart"] == "Lieferschein"
    assert ausgabe.pdf_aufrufe == []


class ScheiterndeAusgabe:
    """Schreibt die Excel-Datei wirklich, scheitert dann beim PDF."""

    def schreibe_excel(self, ziel, *args, **kwargs) -> None:
        Path(ziel).write_bytes(b"excel")

    def schreibe_pdf(self, ziel, *args, **kwargs) -> None:
        Path(ziel).write_bytes(b"halbes pdf")
        raise OSError("Drucker-Treiber weg")


def _rechnung(kunde, nummer="RG-7100"):
    return DocumentCreate(
        customer_id=kunde.id,
        document_type="Rechnung",
        document_number=nummer,
        delivery_date="2026-07-01",
        line_items=[DocumentLineItem(name="Wasser 12x0,7", quantity=2, unit_price_cents=1299, deposit_cents=330)],
    )


def test_abbruch_hinterlaesst_weder_dateien_noch_datensatz(session, tmp_path: Path):
    from getraenkeladen_tool.models import Document

    kunde = _kunde(session, tmp_path)
    try:
        beleg_erzeugen(session, _rechnung(kunde), ausgabe=ScheiterndeAusgabe())
    except OSError:
        pass
    else:
        raise AssertionError("Fehler wurde verschluckt")

    assert session.query(Document).count() == 0
    assert session.query(OpenItem).count() == 0
    kundenordner = tmp_path / "Kunden" / "Cafe Nord"
    assert list(kundenordner.rglob("*")) == [] or all(path.is_dir() for path in kundenordner.rglob("*"))

    # Derselbe Beleg laesst sich danach normal erzeugen - keine "Nummer bereits vorhanden"-Sackgasse.
    ausgabe = AusgabeAttrappe()
    document = beleg_erzeugen(session, _rechnung(kunde), ausgabe=ausgabe)
    assert document.document_number == "RG-7100"


def test_dateien_landen_am_endgueltigen_namen(session, tmp_path: Path):
    from getraenkeladen_tool.models import Document

    class EchteAttrappe(ScheiterndeAusgabe):
        def schreibe_pdf(self, ziel, *args, **kwargs) -> None:
            Path(ziel).write_bytes(b"pdf")

    kunde = _kunde(session, tmp_path)
    document = beleg_erzeugen(session, _rechnung(kunde, "RG-7101"), ausgabe=EchteAttrappe())

    assert Path(document.excel_path).read_bytes() == b"excel"
    assert Path(document.pdf_path).read_bytes() == b"pdf"
    kundenordner = tmp_path / "Kunden" / "Cafe Nord"
    assert not [path for path in kundenordner.rglob("*.tmp-*")]
    assert session.query(Document).count() == 1


def test_doppelte_lieferschein_nummer_nennt_den_belegtyp(session, tmp_path: Path):
    kunde = _kunde(session, tmp_path)
    payload = _rechnung(kunde, "LS-7102").model_copy(update={"document_type": "Lieferschein"})
    beleg_erzeugen(session, payload, ausgabe=AusgabeAttrappe())
    try:
        beleg_erzeugen(session, payload, ausgabe=AusgabeAttrappe())
    except ValueError as error:
        assert str(error) == "Lieferschein-Nummer ist bereits vorhanden."
    else:
        raise AssertionError("Doppelte Nummer wurde akzeptiert")
