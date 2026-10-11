# Vorschlag: Belege speichern ohne Dateien, PDF und Excel auf Wunsch (Stand 2026-10-11)

Wunsch von Thomas:

- Bestellungen, Lieferscheine und Rechnungen sollen sich auch **ohne** PDF
  und Excel speichern lassen.
- Excel soll nur noch eine Alternative sein.
- Beide Ausgaben sollen auf Wunsch bzw. per Option entstehen.
- Wie machen es Odoo und Dolibarr?

## 1. Heute im Programm (geprüft)

| Vorgang | Dateien heute | Code |
|---|---|---|
| Bestellung speichern | **keine**, nur der Datensatz | `services/order_service.py` (`create_order`, `update_order`) |
| Lieferschein erstellen | **immer Excel + PDF** im Kundenordner | `ui/document_workflow_panel.py:517` → `create_document({"excel", "pdf"})` |
| Rechnung erstellen | **immer Excel + PDF**, dazu eine PDF-Kopie im DATEV-Ordner | dto. und `document_service.py` (`_copy_invoice_pdf_to_datev`) |
| Gutschrift (Stornieren) | **immer Excel + PDF** | `document_service.py` (`cancel_invoice`) |

- **Ohne Dateien geht es nicht.** Eine leere Auswahl wird zu „beides“
  (`document_service.py:31`, `assets or {"excel", "pdf"}`).
- **Die Erzeugung prüft danach, ob beide Dateien da sind.** Fehlt eine,
  gilt das Erstellen als fehlgeschlagen.

**Folgen:**

- Das Erstellen scheitert, wenn der Kundenordner nicht erreichbar ist, eine
  Excel-Datei gerade offen ist oder die Kunden-Excel als Vorlage defekt ist.
- Die Excel-Datei wird aus der jeweils neuesten Excel im Kundenordner
  abgeleitet. Das Ergebnis hängt also vom Ordnerinhalt ab.
- Jeder Lieferschein erzeugt zwei Dateien, auch wenn er nie gedruckt wird.

## 2. So machen es Dolibarr und Odoo (aus dem Code)

| | Dolibarr 24.0.2 | Odoo 20.0 |
|---|---|---|
| Was „Speichern/Freigeben“ erzeugt | Datensatz. Die PDF entsteht beim Freigeben automatisch, **abschaltbar** über `MAIN_DISABLE_PDF_AUTOUPDATE` (`compta/facture/card.php`, `expedition/card.php`) | **Nur der Datensatz.** Buchen erzeugt keine Datei |
| PDF auf Wunsch | Bereich „Dokumente erzeugen“ auf jeder Karte, mit Vorlage und Knopf „Erzeugen“ (`core/actions_builddoc.inc.php`, `showdocuments`) | Knöpfe „Drucken“ bzw. „Senden und Drucken“ |
| Verbindliche Rechnungs-PDF | wird bei Änderung neu erzeugt (Schwäche) | **beim ersten Drucken/Senden festgehalten, danach nie neu erzeugt** (`account_move_send.py:749`: „we don't regenerate pdf if it already exists“; Bericht mit `attachment_use`) |
| Lieferschein-PDF | auf Wunsch bzw. automatisch | **jedes Mal frisch** aus dem Datensatz, nicht gespeichert |
| Excel | keine Beleg-Excel, nur Listen-Export | keine Beleg-Excel, nur Listen-Export |
| Sammelweise | mehrere PDFs zusammenfügen (`builddoc`) | PDFs stapelweise erzeugen (`pdf_generation_batch`) |

**Gemeinsamer Grundsatz:** Der **Beleg ist der Datensatz**. Die PDF ist eine
**Ausgabe** davon. Excel ist kein Beleg, sondern ein Export.

## 3. Vorschlag

**Speichern = Datensatz. Ausgabe = Knopf, oder automatisch nach Einstellung.**

### 3.1 Erstellen speichert nur den Beleg

- „Lieferschein erstellen“, „Rechnung erstellen“ und „Stornieren“ speichern:
  - Nummer,
  - Positionen und Summen,
  - offenen Posten,
  - Verlauf.
- Kein Dateizugriff mehr. Das Erstellen kann deshalb nicht mehr an Ordner,
  offener Excel oder Vorlage scheitern. Das behebt F9 der Gesamtprüfung an
  der Wurzel.
- Rücklauf, offene Posten, E-Rechnungsdaten und Gutschrift arbeiten schon
  heute mit dem gespeicherten Beleg (Snapshot), nicht mit der Datei.

### 3.2 Kopfdaten mitspeichern (damit jede spätere PDF gleich aussieht)

- Beim Erstellen werden zusätzlich am Beleg gespeichert:
  - Kundenname und Anschrift,
  - Zahlart, Fälligkeit und Fußtext,
  - Rechnungsdatum.
- Ändert sich später die Adresse des Kunden, zeigt eine spätere PDF trotzdem
  die Anschrift vom Tag der Rechnung.
- Dolibarr hat diese Schwäche (es nimmt immer die aktuellen Kundendaten),
  Odoo umgeht sie über das Festhalten der PDF. Wir machen beides.

### 3.3 PDF auf jeder Karte, Rechnungs-PDF wird festgeschrieben

- **Knopf „PDF“** auf Lieferschein-, Rechnungs- und Gutschrift-Karte. Er
  öffnet die PDF und erzeugt sie beim ersten Mal.
- **Rechnung und Gutschrift:** Die erste erzeugte PDF ist die verbindliche
  Fassung (wie bei Odoo). Danach öffnet „PDF“ immer diese Datei.
  - Neu erzeugt wird nur, wenn die Datei fehlt. So ist es heute schon im
    Belegarchiv.
  - Darin steckt auch die E-Rechnung (ZUGFeRD).
- **Lieferschein:** Die PDF darf jederzeit neu erzeugt werden, solange noch
  keine Rechnung existiert. Danach ist auch er festgeschrieben (E4).

### 3.4 Excel nur noch als Alternative

- Auf der Karte unter „Weitere Ausgaben“: **„Als Excel ausgeben“**. Das
  erzeugt die gewohnte Excel im Kundenordner, wie bisher aus der
  Kunden-Vorlage.
- Damit bleibt die Regel aus AGENTS.md erfüllt: „Excel, PDF und CSV müssen
  exportierbar bleiben.“

### 3.5 Einstellung „Beim Erstellen automatisch erzeugen“

Unter Verwaltung → Einstellungen, je Belegart:

| Belegart | PDF | Excel |
|---|---|---|
| Lieferschein | ☐ | ☐ |
| Rechnung | ☑ | ☐ |
| Gutschrift | ☑ | ☐ |

**Empfohlene Voreinstellung** wie in der Tabelle: Nur Rechnung und
Gutschrift bekommen automatisch eine PDF. Gründe:

- Die Rechnung geht an den Kunden.
- Die E-Rechnung steckt in der PDF.
- DATEV bekommt die PDF.

Wer „generell erst einmal ohne Dateien“ arbeiten will, nimmt alle Haken
heraus. Dann entstehen Dateien nur noch per Knopf. Wer es wie bisher will,
setzt alle Haken.

### 3.6 Tagesdruck und DATEV-Übergabe erzeugen fehlende PDFs gesammelt

- **„Lieferscheine von heute drucken“** (Plan R3.2) erzeugt die fehlenden
  Lieferschein-PDFs in einem Rutsch und fügt sie zu *einem* Druck zusammen,
  mit der Ladeliste vorneweg.
- **DATEV:**
  - Die PDF-Kopie in den DATEV-Ordner entsteht, sobald die Rechnungs-PDF zum
    ersten Mal erzeugt wird.
  - Dazu kommt der Knopf **„Monat an DATEV übergeben“**. Er erzeugt alle
    fehlenden Rechnungs- und Gutschrift-PDFs des Monats und legt sie in den
    DATEV-Ordner.
  - Optional setzt er das Sperrdatum (Odoo-Idee O3).

### 3.7 Listen zeigen, was es gibt, statt „fehlt“

- Die Spalte „Dateien“ in Belegarchiv und Lieferscheinliste zeigt:
  - „–“ (noch keine),
  - „PDF“,
  - „PDF + Excel“.
- Eine Warnung erscheint nur noch, wenn eine **schon erzeugte** Datei
  verschwunden ist.
- Filter „Rechnungen ohne PDF“, damit nichts vergessen wird.

## 4. Was sich für die Anwenderin ändert

- „Rechnung erstellen“ ist schneller und bricht nicht mehr wegen Dateien ab.
- Auf jeder Belegkarte gibt es einen klaren Knopf „PDF“. Excel liegt unter
  „Weitere Ausgaben“.
- Im Kundenordner liegt nur noch, was wirklich gebraucht wird.
- Mit der Voreinstellung aus 3.5 bleibt die Rechnung wie gewohnt: Sie hat
  sofort ihre PDF. Nur die Excel entfällt, bis man sie anfordert.

## 5. Risiken und Absicherung

| Risiko | Absicherung |
|---|---|
| Eine später erzeugte PDF sieht anders aus als die verschickte | Kopfdaten-Snapshot (3.2) und Festschreiben der Rechnungs-PDF (3.3) |
| Eine Rechnung bleibt ohne PDF und fehlt bei DATEV | Voreinstellung „Rechnung: PDF automatisch“, Filter „ohne PDF“, „Monat an DATEV übergeben“ |
| Gewohnte Excel fehlt | Knopf „Als Excel ausgeben“; Häkchen in den Einstellungen stellt den alten Ablauf wieder her |
| Ältere Belege | Migration: Vorhandene Dateien werden als „erzeugt“ eingetragen, es ändert sich nichts |

## 6. Umsetzung (Aufgaben, je mit Test zuerst)

- [ ] **B1 Datenmodell** – M – S
  - Neue Felder an `documents`: `pdf_created_at` und `excel_created_at`
    (leer = noch nicht erzeugt) sowie den Kopfdaten-Snapshot
    (`customer_name`, `customer_address`, `payment_method`, `document_date`,
    `due_date`).
  - Migration: Für vorhandene Belege wird das Datum gesetzt, wenn die Datei
    existiert, und der Snapshot aus den heutigen Werten gefüllt.
- [ ] **B2 Erstellen ohne Dateien** – M – S
  - `create_document(..., assets=set())` speichert nur den Datensatz.
  - Neue Funktion `beleg_ausgeben(document_id, "pdf" | "excel")` arbeitet
    nur mit dem Snapshot und hält die Rechnungs-PDF fest.
  - Abnahme:
    - Beleg ohne Dateien erstellt.
    - Die PDF ist nach einer Adressänderung inhaltlich gleich.
    - Eine zweite Ausgabe überschreibt die Rechnungs-PDF nicht.
    - Die Golden-Files bleiben gleich.
- [ ] **B3 Einstellung „automatisch erzeugen“** – S – H
  - Je Belegart PDF/Excel, auf der Seite Verwaltung → Einstellungen.
  - Standard wie 3.5.
- [ ] **B4 Karten und Listen** – M – S
  - Knopf „PDF“ und „Weitere Ausgaben → Als Excel ausgeben“ auf den
    Belegkarten.
  - Spalte „Dateien“ und Filter „ohne PDF“.
  - Die Prüfung nach dem Erstellen erwartet nur noch, was angefordert wurde.
- [ ] **B5 Tagesdruck und DATEV-Übergabe** – M – S
  - zusammen mit R3.2.
