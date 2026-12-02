"""Prueft das installierte Programm auf einem echten Windows, nur mit erfundenen Daten.

Laeuft mit dem mitgelieferten Python, also genau mit dem, was der Anwender bekommt:

    <Installation>\\python\\python.exe windows_smoke.py <Ablage fuer Bildschirmfotos>
"""

from datetime import date
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import traceback

ausgabe_dir = Path(sys.argv[1])
ausgabe_dir.mkdir(parents=True, exist_ok=True)
fehler: list[str] = []


def pruefe(name: str, ok: object, detail: object = "") -> None:
    print(f"{'ok    ' if ok else 'FEHLER'} {name} {detail}", flush=True)
    if not ok:
        fehler.append(name)


def schritt(funktion):
    print(f"== {funktion.__doc__}", flush=True)
    try:
        funktion()
    except Exception:
        traceback.print_exc()
        fehler.append(funktion.__name__)
    return funktion


# Umlaute, Leerzeichen und "#" wie in einem echten Benutzer- oder Ablagepfad.
wurzel = Path(tempfile.mkdtemp()).resolve() / "Müller & Söhne #1"
basis = wurzel / ".getraenkeladen_tool"
ablage = wurzel / "Dokumente" / "Getränke Winklmeier"
ablage.mkdir(parents=True)
os.chdir(ablage)

from getraenkeladen_tool import app as programm  # noqa: E402

qt_app = programm.create_app()
laufzeit = programm.create_runtime(basis)


@schritt
def umgebung() -> None:
    """Mitgeliefertes Python und mitgelieferte Pakete"""
    import getraenkeladen_tool
    import pikepdf

    installation = Path(sys.executable).parent.parent
    pruefe("Windows", sys.platform == "win32", sys.platform)
    pruefe("Python 3.11", sys.version_info[:2] == (3, 11), sys.version.split()[0])
    pruefe("Programmcode aus der Installation", Path(getraenkeladen_tool.__file__).is_relative_to(installation))
    pruefe("Pakete aus der Installation", Path(pikepdf.__file__).is_relative_to(installation))
    pruefe("Windows-Grafik von Qt", qt_app.platformName() == "windows", qt_app.platformName())
    pruefe("Qt auf Deutsch", getattr(qt_app, "_german_translator", None) is not None)


@schritt
def oberflaeche() -> None:
    """Erster Start, alle Bereiche, Symbole"""
    from getraenkeladen_tool.ui.components.icons import app_icon, icon_path
    from getraenkeladen_tool.ui.main_window import LOGO_PATH, MAIN_TABS

    wurzelordner = programm.activate_storage_root(laufzeit.session_factory)
    pruefe("Startordner wird Ablageordner", wurzelordner == ablage, wurzelordner)
    pruefe("Logo vorhanden", LOGO_PATH.is_file())
    pruefe("SVG-Symbol vorhanden", icon_path("pfeil-unten").is_file())
    pruefe("Programmsymbol zeichnet", not app_icon().pixmap(32, 32).isNull())
    fenster = programm.MainWindow(session_factory=laufzeit.session_factory, config=laufzeit.config)
    fenster.resize(1280, 800)
    fenster.show()
    qt_app.processEvents()
    for nummer, name in enumerate(MAIN_TABS):
        fenster.navigation.setCurrentRow(nummer)
        qt_app.processEvents()
        pruefe(f"Bereich {name}", fenster.grab().save(str(ausgabe_dir / f"bereich_{nummer}.png")))
    fenster.close()


@schritt
def belege() -> None:
    """Kunden mit heiklen Namen, Rechnung mit E-Rechnung, Lieferschein, Druck"""
    import openpyxl
    import pikepdf
    from pypdf import PdfReader

    from getraenkeladen_tool.models import Customer
    from getraenkeladen_tool.schemas import CompanyProfileUpdate, DocumentCreate, DocumentLineItem
    from getraenkeladen_tool.services.belegausgabe_service import beleg_ausgeben
    from getraenkeladen_tool.services.company_profile_service import update_company_profile
    from getraenkeladen_tool.services.daily_print_service import build_daily_print
    from getraenkeladen_tool.services.document_service import create_document
    from getraenkeladen_tool.services.druck_service import beleg_drucken
    from getraenkeladen_tool.services.file_naming_service import default_customer_folder
    from getraenkeladen_tool.services.settings_service import set_e_invoice_enabled

    sitzung = laufzeit.session_factory()
    update_company_profile(
        sitzung,
        CompanyProfileUpdate(
            legal_name="Beispiel GmbH",
            street="Hauptstrasse 1",
            postal_code="85354",
            city="Freising",
            country_code="DE",
            ust_id_nr="DE136695976",
            steuernummer="115/123/45678",
            iban="DE02120300000000202051",
            bic="BYLADEM1001",
        ),
    )
    set_e_invoice_enabled(sitzung, True)
    heute = date.today().isoformat()
    for nummer, name in enumerate(("Design >S<", "Habermeier Isabella  *1933", "Altmann sen.", "Dr. Kasper/Schilling", "Bäcker Süß & Co"), 1):
        kunde = Customer(
            name=name,
            folder_path=default_customer_folder(name),
            is_active=True,
            payment_method="Überweisung",
            address="Marktplatz 4, 85354 Freising",
        )
        sitzung.add(kunde)
        sitzung.commit()
        zeilen = [DocumentLineItem(name="Wasser 12x0,7", quantity=2, unit_price_cents=1000, deposit_cents=310)]
        rechnung = create_document(
            sitzung,
            DocumentCreate(
                customer_id=kunde.id,
                document_type="Rechnung",
                document_number=f"RE-{nummer}",
                document_date=heute,
                delivery_date=heute,
                line_items=zeilen,
            ),
            datev_upload_dir=basis / "datev_upload",
        )
        lieferschein = create_document(
            sitzung,
            DocumentCreate(
                customer_id=kunde.id,
                document_type="Lieferschein",
                document_number=f"LS-{nummer}",
                document_date=heute,
                delivery_date=heute,
                line_items=zeilen,
            ),
            assets={"pdf"},
        )
        pdf = Path(rechnung.pdf_path)
        pruefe(f"Rechnung-PDF {name}", pdf.is_file(), pdf)
        pruefe(f"Lieferschein-PDF {name}", Path(lieferschein.pdf_path).is_file())
        pruefe(f"Rechnung-Excel {name}", openpyxl.load_workbook(rechnung.excel_path).active is not None)
        with pikepdf.open(pdf) as datei:
            pruefe(f"E-Rechnung eingebettet {name}", "factur-x.xml" in datei.attachments)
        pruefe(f"Datei im Ablageordner {name}", pdf.resolve().is_relative_to(ablage.resolve()))
        pruefe(f"PDF-Text {name}", "Wasser" in "".join(s.extract_text() for s in PdfReader(pdf).pages))
        druck = beleg_drucken(sitzung, rechnung.id, print_dir=ablage / "Druck", datev_upload_dir=basis / "datev_upload")
        pruefe(f"Druckfassung {name}", Path(druck).is_file())
        pruefe(f"Datei erneut ausgeben {name}", Path(beleg_ausgeben(sitzung, rechnung.id, "pdf")) == pdf)
    pruefe("Tagesdruck", build_daily_print(sitzung, heute, ablage / "Tagesdruck").is_file())
    sitzung.close()


@schritt
def artikelimport() -> None:
    """Artikelliste einlesen, wie sie beim Auswaehlen der Datei eingelesen wird"""
    import openpyxl

    from getraenkeladen_tool.services.master_data_import_service import (
        count_master_data,
        import_master_data,
        preview_master_data,
    )

    liste = wurzel / "Artikel Liste Preise.xlsx"
    mappe = openpyxl.Workbook()
    mappe.active.title = "Tabelle1"
    mappe.active.append(["Prudukt Bezeichnung", "Fl.", "Menge", "Pfand", "Liefer Preis"])
    mappe.active.append(["Testwasser still 12x1,0", 12, 1, 4.8, 10.3])
    mappe.active.append(["Testwasser still 12x1,0", 12, 1, 4.8, 10.5])
    mappe.active.append(["Testsaft Äpfel 12x0,5", 12, 0.5, 3.3, 11.3])
    mappe.save(liste)

    sitzung = laufzeit.session_factory()
    vorher, _kunden = count_master_data(sitzung)
    ergebnis = import_master_data(sitzung, article_path=liste, customer_path=None)
    pruefe("Artikel angelegt", ergebnis.products_created == 2, ergebnis.products_created)
    pruefe("Artikel in der Datenbank", count_master_data(sitzung)[0] == vorher + 2)
    vorschau = preview_master_data(sitzung, article_path=liste, customer_path=None)
    pruefe("Zweite Pruefung meldet nichts Neues", vorschau.products_created + vorschau.products_updated == 0)
    sitzung.close()


@schritt
def sicherung() -> None:
    """Sicherung mit Kundenordnern, Mac-Sicherung zurueckholen"""
    import zipfile

    from getraenkeladen_tool.services.backup_service import create_manual_backup, restore_backup
    from getraenkeladen_tool.services.settings_service import get_storage_root

    db = laufzeit.config.database_path
    archiv = create_manual_backup(db, wurzel / "Stick", customer_root=ablage / "Kunden")
    with zipfile.ZipFile(archiv) as datei:
        namen = datei.namelist()
    pruefe("Sicherung enthaelt Kundenordner", any("Altmann" in n for n in namen), f"{len(namen)} Dateien")

    # Eine Sicherung vom Mac: Mac-Pfad als Ablageordner, Kundenordner mit ">".
    mac = sqlite3.connect(archiv_kopie := wurzel / "mac.db")
    quelle = sqlite3.connect(db)
    quelle.backup(mac)
    quelle.close()
    mac.execute("UPDATE app_settings SET value = '/Users/thomas/GW-Projekt' WHERE key = 'ablage.arbeitsordner'")
    mac.execute("UPDATE customers SET folder_path = 'Kunden/Design >S<' WHERE name = 'Design >S<'")
    mac.execute("UPDATE schema_version SET version = 14")
    mac.commit()
    mac.close()

    pruefe("Zurueckholen legt Kopie an", restore_backup(db, archiv_kopie).is_file())
    neu = programm.create_runtime(basis)
    pruefe("Mac-Pfad wird als unerreichbar erkannt", programm.activate_storage_root(neu.session_factory) is None)
    sitzung = neu.session_factory()
    pruefe("Ablage-Einstellung noch der Mac-Pfad", "GW-Projekt" in str(get_storage_root(sitzung)))
    sitzung.close()
    verbindung = sqlite3.connect(db)
    ordner = verbindung.execute("SELECT folder_path FROM customers WHERE name = 'Design >S<'").fetchone()[0]
    verbindung.close()
    pruefe("Migration bereinigt Kundenordner", ordner == "Kunden/Design -S-", ordner)
    pruefe("Arbeitsordner bleibt der Startordner", Path.cwd() == ablage, Path.cwd())


print()
if fehler:
    print(f"{len(fehler)} Pruefung(en) fehlgeschlagen: {', '.join(fehler)}")
    sys.exit(1)
print("Alle Pruefungen bestanden.")
