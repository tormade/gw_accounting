# Umsetzungsplan "Fertigstellung" (Stand 2026-10-10)

Grundlage: vollstaendige Pruefung von Code und Oberflaeche (Screenshots aller
Bereiche mit einer Kopie der echten Datenbank: 861 Kunden, 698 Artikel) und
Abgleich mit Dolibarr. Die Einzelbefunde stehen in
`docs/dolibarr-abgleich-2026-10-10.md`. Dieser Plan ist so geschrieben, dass
jede Aufgabe **einzeln** von Claude Sonnet 5.5 oder Haiku 5.5 umgesetzt werden
kann.

---

## 0. So wird dieser Plan benutzt

### Pro Aufgabe eine eigene Sitzung

1. Neue Sitzung starten, Modell nach der Spalte "Modell" waehlen.
2. Die **Prompt-Vorlage** (unten) mit der Aufgaben-ID abschicken.
3. Nach der Aufgabe: Tests gruen -> Commit -> in dieser Datei die Aufgabe
   abhaken (`[x]`) -> naechste Aufgabe in neuer Sitzung.

Reihenfolge: Phasen von oben nach unten. Innerhalb einer Phase nur auf die
Spalte "Haengt ab von" achten.

### Prompt-Vorlage

```
Lies AGENTS.md, docs/zielbild.md, docs/ux-leitlinien.md und
docs/umsetzungsplan-fertigstellung-2026-10.md.
Setze NUR Aufgabe <ID> aus dem Umsetzungsplan um.
Vorgehen: zuerst einen Test schreiben, der das gewuenschte Verhalten prueft und
aktuell fehlschlaegt; dann umsetzen; dann die volle Testsuite laufen lassen:
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
Halte dich an die Leitplanken in Abschnitt 1 des Plans. Aendere keine
Ablaeufe, die nicht in der Aufgabe stehen. Wenn etwas unklar ist oder eine
Leitplanke verletzt wuerde: stoppen und fragen statt raten.
Am Ende: kurze Zusammenfassung, welche Dateien geaendert wurden, Testergebnis,
und in FORTSCHRITT.md unter "Erledigt" eine Zeile ergaenzen.
```

### Modellwahl

- **Haiku 5.5**: Aufgaben mit Groesse S. Klar umrissen, wenige Dateien, die
  Schritte sind vorgegeben.
- **Sonnet 5.5**: Aufgaben mit Groesse M/L, alles an `document_service.py`,
  Datenbank-Migrationen, neuen Tabellen oder mehreren UI-Seiten zugleich.
- Faustregel: Haengt Haiku zweimal an derselben Stelle, dieselbe Aufgabe mit
  Sonnet neu starten.

### Testbefehl (immer derselbe)

```
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
```

Stand vor Beginn: 456 Tests gruen.

---

## 1. Leitplanken (gelten fuer JEDE Aufgabe)

Diese Regeln kommen aus `zielbild.md`, `ux-leitlinien.md` und `AGENTS.md` und
duerfen nicht veraendert werden:

1. **Hauptweg bleibt:** Kunde suchen -> letzte Mengen -> Bestellung ->
   Lieferschein -> Ruecklauf -> Rechnung -> Zahlung. Keine neuen Pflichtschritte.
2. **Nummern:** Auftrags-, Lieferschein- und Rechnungsnummern werden
   *vorgeschlagen* und bleiben *frei ueberschreibbar*. Kein starrer
   Nummernkreis. Erlaubt sind Pruefungen und Hinweise.
3. **Kein extra "Freigeben"-Klick.** "Rechnung erstellen" ist die Freigabe.
4. **Stammdaten archivieren statt loeschen.**
5. **Preise:** Zentraler Artikelpreis zum Zeitpunkt des Belegs, ausser bei
   ausdruecklichem Sonderpreis (`price_is_override`). Pfand bleibt an der
   Position.
6. **Rechenregeln** (AGENTS.md "Datenmodell und Rechenregeln") und
   Golden-Werte (Metzgerei Karl) bleiben unveraendert.
7. **Excel + PDF** landen weiter im Kundenordner. Excel bleibt bearbeitbar,
   PDF ist verbindlich.
8. **Schichten:** Fachlogik in `kern/` oder `services/`, nie in `ui/`. Der Kern
   importiert nichts aus UI, DB oder Dateisystem.
9. **Deutsche Buerosprache**, keine technischen Fehlermeldungen an die
   Nutzerin. Jede Ausnahme in der UI wird abgefangen und verstaendlich
   angezeigt.
10. **Klein bleiben:** kein Lager, keine Angebote, keine Benutzerrechte, kein
    E-Mail-Versand (bewusst spaeter).

---

## 2. Sofort durch Thomas zu erledigen (keine Programmierung)

- [ ] **E-Rechnung ist in der echten Datenbank aktiv, mit Testdaten.**
  `company_profile` enthaelt "Getraenke Winklmeier GmbH (TESTDATEN)",
  `DE999999999`. Jede jetzt erzeugte Rechnung traegt diese erfundenen Daten
  in der E-Rechnung. -> Unter Verwaltung -> Firmendaten echte Werte eintragen
  oder den Schalter ausschalten.
- [ ] **Bei allen 861 Kunden fehlt die Zahlart.** Folge: Rechnungen bekommen
  weder SEPA- noch Ueberweisungstext, die Faelligkeit bleibt leer, in den
  offenen Posten steht "unbekannt". Die Daten muessen nachgepflegt werden;
  Aufgabe P1.12 macht das Problem sichtbar.

## 3. Entscheidungen von Thomas (getroffen am 2026-10-10)

| ID | Frage | Entscheidung | Betrifft |
|---|---|---|---|
| E1 | Darf eine Rechnung in "Verwaltung -> Datenbank" noch endgueltig geloescht werden? | **Ja, bleibt vorerst drin.** Nur ein zusaetzlicher Hinweis auf Stornieren (siehe P5.3). | P5.3 |
| E2 | Nummernvorschlag fuer Gutschriften | **`GS-` + laufende Nummer**, gleiche Logik wie bei RE (vorgeschlagen, ueberschreibbar) | P5.2 |
| E3 | Soll eine Gutschrift auch als E-Rechnung (Typ 381) erzeugt werden, wenn die E-Rechnung aktiv ist? | **Ja.** Umsetzung als eigene Aufgabe P5.2b direkt nach P5.2. | P5.2, P5.2b |
| E4 | Ist der Lieferschein nach Erstellung der Rechnung gesperrt? | **Ja.** Nur noch ansehen und Excel/PDF neu ausgeben. | P2.2 |

---

## 4. Aufgaben

Legende Groesse: S = bis ca. 1 Std., M = halber Tag, L = ganzer Tag.

### Phase P0 - Datensicherheit (zuerst!)

- [x] **P0.1 Automatische Datenbank-Sicherung beim Start** - S - Haiku
  - Ziel: Vor jedem Programmstart eine Kopie der SQLite-Datei anlegen.
  - Dateien: `db.py` (`bootstrap_database`), neue Funktion
    `services/backup_service.py::create_startup_backup(db_path)`.
  - Schritte: Existiert die DB, nach
    `<db-ordner>/backups/getraenkeladen-YYYY-MM-DD_HHMMSS.db` kopieren (per
    `sqlite3`-Backup-API, nicht `shutil.copy`, wegen offener Verbindungen). Nur
    die neuesten 30 Sicherungen behalten.
  - Akzeptanz: Test mit tmp_path: zweimal `bootstrap_database` -> 2 Dateien.
    Bei 31 vorhandenen Sicherungen bleiben 30. Neue DB (Datei existiert noch
    nicht) -> keine Sicherung, kein Fehler.

- [x] **P0.2 Schema-Version statt Handliste** - M - Sonnet - haengt ab von P0.1
  - Ziel: `_add_missing_columns` durch nummerierte Migrationen ersetzen.
  - Dateien: `db.py`, neue Datei `migrations.py`.
  - Schritte: Tabelle `schema_version(version INTEGER)` anlegen. Den bisherigen
    Inhalt von `_add_missing_columns` als Migration 1 uebernehmen (bleibt
    idempotent, weil er Spalten vorher prueft). Ab jetzt jede Schemaaenderung als
    neue Funktion `migration_<n>(connection)` in einer geordneten Liste.
    `bootstrap_database` fuehrt alle Migrationen > aktueller Version in einer
    Transaktion aus.
  - Akzeptanz: Alle bestehenden `test_db_bootstrap.py`-Tests gruen. Neuer
    Test: alte DB ohne `schema_version` -> nach Bootstrap Version = hoechste
    Migration. Zweiter Bootstrap aendert nichts.

### Phase P1 - Fehler beheben (keine Ablaufaenderung)

- [x] **P1.1 Eine gemeinsame Eurobetrag-Eingabe** - S - Haiku
  - Problem: `"12.99"` wird zu 1299,00 EUR (Punkt wird entfernt). Dreifach
    kopiert in `ui/product_panel.py`, `ui/order_panel.py`,
    `ui/document_workflow_panel.py` (`_parse_euro_cents`).
  - Schritte: Neue Funktion `kern/regeln/betrag.py::parse_euro_cents(text) -> int`.
    Regeln:
    - `"12,99"`, `"12.99"`, `"12,99 EUR"`, `"12,99 €"`, `" 12 "` sind gueltig.
    - `"1.234,56"` = 123456 Cent und `"1,234.56"` = 123456 Cent: Bei Punkt
      *und* Komma ist das zuletzt stehende Zeichen das Dezimalzeichen.
    - Ein einzelner Punkt mit genau 3 Ziffern danach (`"1.234"`) gilt als
      Tausenderpunkt.
    - Leer -> 0.
    - Sonst `ValueError("Bitte einen Betrag wie 12,99 eingeben.")`.
    - Negative Werte -> `ValueError`.

    Alle drei UI-Kopien durch Aufrufe ersetzen.
  - Akzeptanz: Tabellen-Test (`pytest.mark.parametrize`) fuer alle oben
    genannten Faelle. Golden-Tests unveraendert gruen.

- [x] **P1.2 Artikel speichern zerstoert keine Daten mehr** - S - Haiku - haengt ab von P1.1
  - Problem: `ProductPanel.save_product` schickt immer `unit="Menge"` und
    `source_file/source_row=None`. `update_product` ueberschreibt damit die
    importierten Werte. Bei ungueltigen Eingaben fliegt eine Ausnahme ohne
    Meldung.
  - Schritte: `update_product` aktualisiert nur Felder, die im Formular
    vorkommen (name, standard_price_cents, default_deposit_cents,
    article_number, is_active). Beim Neuanlegen bleibt die Einheit "Menge".
    `save_product` in try/except: `ValueError` -> Feld rot markieren und
    `QMessageBox.warning` mit Klartext.
  - Akzeptanz: Ein Test belegt, dass Einheit und Quelle nach dem Bearbeiten
    erhalten bleiben. Ein weiterer: Eingabe "abc" im Preisfeld -> Warnung,
    nichts gespeichert, keine Ausnahme.

- [x] **P1.3 Deaktivieren/Wiederherstellen trifft den markierten Artikel/Kunden** - S - Haiku
  - Problem: `deactivate_current_product` nimmt `current_product_id or
    selected`, also den zuletzt geladenen statt des markierten Artikels.
    Ausserdem gibt es keine Rueckfrage. Dasselbe Muster in
    `customer_panel.py` (`archive_selected_customer`) pruefen.
  - Schritte: Die markierte Zeile hat Vorrang; nur ohne Markierung gilt der
    geladene Datensatz. Vorher fragen: "Artikel <Name> deaktivieren? Er
    erscheint dann nicht mehr in neuen Bestellungen."
  - Akzeptanz: Test: A laden, B markieren, deaktivieren -> B ist inaktiv,
    A nicht.

- [x] **P1.4 Belege nehmen den zentralen Preis** - S - Haiku
  - Problem: `DocumentWorkflowPanel.select_order` fuellt die Tabelle mit
    `line.unit_price_cents` (Preis bei Bestellaufnahme). Das verletzt
    Leitplanke 5.
  - Schritte: Dort `resolve_line_unit_price(line)` aus
    `services/order_service.py` verwenden.
  - Akzeptanz: Test: Bestellung anlegen, danach Zentralpreis aendern,
    Lieferschein-Panel oeffnen -> Tabelle zeigt neuen Preis. Mit
    `price_is_override=True` -> alter Preis.

- [x] **P1.5 Rechnung aus dem Ruecklauf = Lieferschein-Stand** - M - Sonnet - haengt ab von P1.4
  - Problem: "Ruecklauf bearbeiten und Rechnung erstellen" fuellt aus der
    Bestellung. Korrekturen, die beim Lieferschein erfasst wurden, fehlen.
  - Schritte:
    1. Neue Service-Funktion
       `order_service.delivery_note_content(session, order_id) -> (line_items,
       deposit_returns, fee_enabled, fee_cents) | None`. Sie liest die
       `DocumentLine`-Snapshotzeilen des neuesten Lieferscheins der Bestellung
       (line_type position/deposit_return/delivery_fee).
    2. In `InvoicePanel`/`ReturnInvoicePanel.select_order`: Gibt es einen
       Lieferschein, diesen Inhalt laden und unter der Auswahl anzeigen:
       "Positionen aus Lieferschein LS-... uebernommen." Ohne Lieferschein
       (Sofort-Rechnung) wie bisher aus der Bestellung, mit P1.4.
  - Akzeptanz: Test: Bestellung mit 5 Kisten -> Lieferschein mit 4 Kisten ->
    Ruecklauf-Panel zeigt 4. Ohne Lieferschein zeigt es 5.
  - Hinweis: Preise auf dem Lieferschein sind schon Snapshot. Die Rechnung
    uebernimmt sie bewusst (die Rechnung bildet die Lieferung ab).

- [x] **P1.6 Neu-Erzeugen behaelt die Lieferpauschale** - S - Haiku
  - Problem: `document_archive_service.regenerate_document_asset` gibt
    `delivery_fee_cents` weder an `build_document_pdf` noch an
    `build_invoice_workbook`, `build_delivery_note_workbook` oder
    `build_and_embed_invoice` weiter. Folge: immer 3,90 EUR.
  - Schritte: An allen vier Aufrufen `delivery_fee_cents=document.delivery_fee_cents`
    bzw. `lieferpauschale_cents=...` ergaenzen.
  - Akzeptanz: Test: Beleg mit 5,00 EUR Pauschale erzeugen, PDF neu erzeugen ->
    die Snapshot-Summe stimmt mit der Summe im neu erzeugten Beleg ueberein
    (fuer Excel die Summenzeile pruefen).

- [x] **P1.7 Erst pruefen, dann Dateien schreiben, dann speichern** - M - Sonnet
  - Problem: `document_service.create_document` schreibt Excel/PDF vor dem
    Commit. Scheitert danach etwas, bleiben Dateien ohne Datensatz liegen,
    und der naechste Versuch meldet "Nummer bereits vorhanden".
  - Schritte:
    1. Alle Pruefungen (Kunde, Belegart, Nummer doppelt, Snapshot-Vergleich)
       vor jeder Dateiausgabe.
    2. Dateien in temporaere Pfade schreiben (`<ziel>.tmp-<uuid>.xlsx/.pdf`).
    3. DB-Aenderungen `flush`en.
    4. Temp-Dateien mit `os.replace` an den Zielpfad verschieben.
    5. `commit`.
    6. Bei jeder Ausnahme: `rollback` und Temp-Dateien loeschen.
  - Akzeptanz: Test mit einer `BelegAusgabe`-Attrappe, deren `schreibe_pdf`
    eine Ausnahme wirft: kein `Document` in der DB, keine Datei im Zielordner,
    zweiter Versuch mit derselben Nummer klappt.

- [x] **P1.8 DATEV-Ordner unabhaengig vom Startordner** - S - Haiku
  - Problem: `InvoicePanel._create_document_for_order` nutzt
    `Path.cwd() / "outputs" / "datev_upload"`.
  - Schritte: Pfad aus `AppConfig` ableiten (`base_dir / "datev_upload"`) oder
    aus einer App-Einstellung `datev_upload_dir`, falls vorhanden. Der Pfad
    wird dem Panel beim Erzeugen aus `MainWindow` uebergeben.
  - Akzeptanz: Test: `InvoicePanel` mit Config auf tmp_path -> Kopie landet
    unter `tmp_path/datev_upload/YYYY-MM/`.

- [x] **P1.9 Faelligkeit nur an einer Stelle berechnen** - S - Haiku
  - Problem: `InvoicePanel._default_note_for_order` rechnet selbst +7 Tage,
    der Kern hat `kern/regeln/zahlung.py::faelligkeitsdatum`/`fusstext`.
  - Schritte: Den Vorschlagstext ueber `fusstext(...)` aus dem Kern erzeugen.
  - Akzeptanz: Bestehende Zahlart-Tests gruen. Neuer Test: UI-Vorschlag ==
    Kern-Fusstext.

- [x] **P1.10 Keine Position faellt still weg** - S - Haiku
  - Problem: `OrderPanel._order_lines_from_table` ueberspringt Zeilen ohne
    Artikelbezug (`continue`). Eine ungueltige Menge erzeugt die Meldung
    "invalid literal for int()".
  - Schritte: Zeilen ohne Artikel oder mit ungueltiger Menge sammeln. Vor dem
    Speichern eine Warnung mit den Artikelnamen zeigen: "Diese Zeilen koennen
    nicht gespeichert werden: ... Bitte Artikel neu auswaehlen oder Menge
    korrigieren." Nicht speichern.
  - Akzeptanz: Test: Zeile mit Menge "x" -> Warnung, kein Speichern.

- [x] **P1.11 Doppelte Belegnummer schon in der Datenbank verhindern** - S - Sonnet - haengt ab von P0.2
  - Schritte: Migration: `CREATE UNIQUE INDEX IF NOT EXISTS
    ux_documents_type_number ON documents(document_type, document_number)
    WHERE number_released = 0`. Dasselbe fuer `orders(order_number)`. Vorher
    vorhandene Dubletten suchen; gibt es welche, wird der Index nicht angelegt,
    sondern eine Pruefliste-Meldung erzeugt.
  - Akzeptanz: Test: zweites Dokument mit gleicher Nummer per Session
    einfuegen -> `IntegrityError`. Im normalen Ablauf meldet der Service vorher
    "Rechnungsnummer ist bereits vorhanden." (die Meldung soll "Lieferschein-"
    bzw. "Rechnungsnummer" je nach Typ sagen, heute steht immer "Rechnungsnummer").

- [x] **P1.12 Fehlende Zahlart sichtbar machen** - S - Haiku
  - Problem: Bei allen Kunden fehlt die Zahlart. Die Rechnung bekommt dann
    keinen Zahlungstext.
  - Schritte: In der Kundenakte (Inspector "Zahlart") bei fehlender Zahlart
    roter Hinweis "Zahlart fehlt - bitte in den Kundendaten eintragen". Im
    Rechnungs-/Ruecklauf-Panel vor dem Erstellen nachfragen: "Fuer <Kunde>
    ist keine Zahlart hinterlegt. Die Rechnung bekommt keinen
    Zahlungshinweis. Trotzdem erstellen?"
  - Akzeptanz: Zwei UI-Tests (Hinweis sichtbar, Rueckfrage erscheint).

### Phase P2 - Ablauf absichern (Dolibarr-Muster "Status + erlaubte Aktionen")

- [x] **P2.1 Statusregeln im Kern** - M - Sonnet
  - Ziel: Eine Stelle entscheidet, was in welchem Zustand erlaubt ist.
  - Dateien: neu `kern/regeln/status.py`.
  - Inhalt: Die DB-Werte bleiben (`geplant`, `lieferauftrag_erstellt`,
    `fakturiert`, `archiviert`). Dazu:
    - `ANZEIGE = {"geplant": "Offen", "lieferauftrag_erstellt": "Lieferschein raus",
      "fakturiert": "Berechnet", "archiviert": "Archiviert"}`
    - `def erlaubte_aktionen(status) -> set[str]` mit den Aktionen
      `bearbeiten`, `lieferschein_erstellen`, `rechnung_erstellen`,
      `ruecklauf_abrechnen`, `archivieren`.
    - `def sperrgrund(status, aktion) -> str | None`, ein deutscher Satz fuer
      Tooltips, z. B. "Bereits berechnet. Korrektur nur ueber Stornierung."

    Regeln:
    - geplant: bearbeiten, lieferschein_erstellen, rechnung_erstellen
      (Sofort-Rechnung), archivieren.
    - lieferauftrag_erstellt: bearbeiten (mit Hinweis),
      lieferschein_erstellen (neu), ruecklauf_abrechnen, archivieren.
    - fakturiert: archivieren.
    - archiviert: nichts.
  - Akzeptanz: Reiner Kern-Test der Tabelle, keine UI.

- [x] **P2.2 Berechnete Bestellung ist schreibgeschuetzt** - M - Sonnet - haengt ab von P2.1, E4
  - Problem: Eine fakturierte Bestellung laesst sich nach Ja/Nein-Frage
    aendern. Danach ist die Rechnung nicht mehr neu erzeugbar (Sackgasse).
  - Schritte:
    - Service: `update_order` wirft `ValueError("Bestellung ist bereits
      berechnet ...")`, wenn `erlaubte_aktionen` "bearbeiten" nicht enthaelt.
    - UI (`order_panel.py`): Beim Laden einer berechneten Bestellung alle
      Eingaben und Tabellen read-only. Banner oben: "Berechnet mit Rechnung
      RE-... am ... Aenderungen nur ueber Stornierung." Speichern-,
      Lieferschein- und Rechnung-Knopf deaktiviert, mit `sperrgrund` als
      Tooltip.
    - Neuer Knopf "Als neue Bestellung kopieren" (Funktion
      `copy_selected_order_as_new` existiert bereits).
    - Gleiches fuer den Lieferschein bei vorhandener Rechnung (E4).
  - Akzeptanz: Service-Test (ValueError) und UI-Test (Felder disabled, Banner
    sichtbar).

- [x] **P2.3 Statusplakette** - S - Haiku - haengt ab von P2.1
  - Schritte: Neues Widget `ui/layouts.py::StatusBadge(text, tone)`, farbig
    und abgerundet. Farben ueber `theme.py`: Offen grau, Lieferschein raus
    blau, Ruecklauf offen orange, Berechnet gruen, Bezahlt gruen gefuellt,
    Ueberfaellig rot, Storniert durchgestrichen grau. Anzeigen im Kopf des
    Bestelleditors neben "Bestellung bearbeiten: ...".
  - Akzeptanz: UI-Test: Bestellung mit Status `fakturiert` -> Plakette
    "Berechnet".

- [x] **P2.4 Zeile "Gehoert zu"** - M - Sonnet
  - Ziel: Wie Dolibarr "Verknuepfte Objekte".
  - Schritte: Service `document_service.linked_documents(session, order_id) ->
    list[(typ, nummer, datum, pdf_path, document_id)]`. Im Bestelleditor, im
    Lieferschein- und im Rechnungs-Panel eine Zeile "Gehoert zu: Bestellung
    AUF-... - Lieferschein LS-... - Rechnung RE-...". Jede Nummer ist ein
    Link: Bestellung -> Editor, Beleg -> PDF oeffnen.
  - Akzeptanz: UI-Test: Bestellung mit LS und RE -> drei Links sichtbar.

- [x] **P2.5 Bestaetigung mit Zusammenfassung vor dem Erstellen** - S - Haiku
  - Schritte: Vor "Lieferschein erstellen"/"Rechnung erstellen" ein Dialog:
    "Rechnung RE-... fuer <Kunde>, <n> Positionen, Lieferpauschale ja/nein,
    Gesamt 186,38 EUR. Jetzt als Excel + PDF erstellen?" Standardknopf
    "Erstellen".
  - Akzeptanz: UI-Test mit gepatchtem `QMessageBox` (Nein -> kein Beleg).

- [x] **P2.6 Ein Hauptknopf pro Beleg** - M - Sonnet - haengt ab von P2.5
  - Problem: Drei Knoepfe ("Nur Excel", "Nur PDF", "beides") fuehren zu
    Teil-Exporten und Snapshot-Sonderfaellen.
  - Schritte: Im Lieferschein-/Rechnungs-Panel bleibt nur der Hauptknopf
    (Excel + PDF). "Nur Excel neu" und "Nur PDF neu" wandern ins Belegarchiv
    bzw. in die Lieferscheinliste als Aktionen "Excel neu erzeugen" und "PDF
    neu erzeugen". Dafuer gibt es schon `regenerate_document_asset`.
  - Akzeptanz: Bestehende Tests anpassen. Es gibt keinen Weg mehr, aus dem
    Panel einen Teil-Export zu starten.

- [x] **P2.7 Nummer automatisch vorschlagen und pruefen** - S - Haiku
  - Schritte: Beim Oeffnen eines Lieferschein-/Rechnungs-Panels und einer
    neuen Bestellung den Vorschlag direkt ins Feld schreiben (bleibt
    editierbar, Leitplanke 2). Weicht die eingetippte Nummer vom Vorschlag
    ab, unter dem Feld ein gelber Hinweis: "Vorschlag waere RE-...; Ihre
    Nummer wird trotzdem verwendet." Nicht blockieren.
  - Akzeptanz: UI-Test: Panel oeffnen -> Feld nicht leer. Andere Nummer
    eintippen -> Hinweis sichtbar, Erstellen moeglich.

- [x] **P2.8 Archivieren mit Rueckfrage** - S - Haiku
  - Schritte: `archive_selected_order`: "Bestellung <Nr> (<Kunde>,
    <Status>) archivieren? Sie verschwindet aus den offenen Listen." Beim
    Status "Lieferschein raus" zusaetzlich der Satz: "Der Ruecklauf ist noch
    nicht abgerechnet."
  - Akzeptanz: UI-Test (Nein -> Status unveraendert).

### Phase P3 - Navigation und Listen (Dolibarr-Muster "Liste -> Karte")

- [x] **P3.1 "Auftraege" startet mit einer Liste** - L - Sonnet - haengt ab von P2.3
  - Problem: Der Bereich "Auftraege" zeigt direkt die leere Eingabemaske.
    `OrderPanel.orders_table` wird gebaut, aber nie in ein Layout eingefuegt,
    also unsichtbar. Die Kachel "Offene Auftraege: 11" fuehrt nirgendwohin.
  - Schritte: Der Bereich wird ein Stapel aus zwei Seiten:
    1. **Liste**: Suche (Kunde/Nummer), Statusfilter als Segmentleiste
       (Offen | Lieferschein raus | Berechnet | Alle), Spalten Lieferdatum,
       Nummer, Kunde, Positionen, Summe, Status (Plakette). Doppelklick oder
       "Oeffnen" -> Editor. Knopf "Neue Bestellung" (fuehrt zur Kundensuche,
       Leitplanke 1).
    2. **Editor** (bestehender Bestelleditor) mit "Zurueck zur Liste".

    Der Einstieg aus der Kundenakte bleibt unveraendert und oeffnet direkt den
    Editor.
  - Akzeptanz: UI-Test: Bereich oeffnen -> Liste sichtbar mit allen
    nicht-archivierten Bestellungen. Filter "Berechnet" zeigt nur
    fakturierte.

- [x] **P3.2 Lieferscheinliste mit Ruecklaufstatus** - M - Sonnet
  - Befunde aus den Screenshots: Der Text sagt "Rechnungen und Lieferscheine
    gemeinsam durchsuchen" (falsch). Der Filter "Alle" ist sinnlos. Die
    Spalten "Excel-Datei/PDF-Datei/Kundenordner: vorhanden" sind technisches
    Rauschen. Belegnummer und Status sind abgeschnitten. Der Knopf "Ruecklauf
    abrechnen" fehlt, obwohl der Untertitel ihn verspricht.
  - Schritte: Eigene Spalten fuer die Lieferschein-Instanz: Lieferdatum,
    Nummer, Kunde, Summe, Ruecklauf (Plakette "offen" oder "abgerechnet mit
    RE-..."). Fehlende Dateien nur als Warnsymbol mit Tooltip. Filter:
    Ruecklauf offen | Alle. Knopf "Ruecklauf abrechnen" (signalisiert
    `return_selected` wie auf der Uebersicht), deaktiviert bei bereits
    abgerechneten. Spaltenbreiten: Nummer und Status `ResizeToContents`.
  - Akzeptanz: UI-Test fuer Filter und Knopf-Zustand.

- [x] **P3.3 Rechnungsbereich aufraeumen** - M - Sonnet - haengt ab von P5.1 (oder zuerst ohne Zahlungsbetrag)
  - Befunde: Der Filter "Stichtag fuer Lieferungen und Wiedervorlagen" passt
    nicht zu Rechnungen. Bezahlte Rechnungen erscheinen nirgends. Es gibt
    keinen Weg zum PDF oder zur Bestellung. Der Knopf "Aktualisieren" haengt
    lose, der Status lautet "0 Kontakte geladen".
  - Schritte: Segmentleiste Offen | Ueberfaellig | Bezahlt | Alle. Spalten
    wie bisher plus "Rest". Aktionen im Inspector: "PDF oeffnen", "Zur
    Bestellung", "Zahlung erfassen" (P5.1), "Stornieren" (P5.2). Den
    Stichtag nur fuer die Nebenlisten zeigen; die Nebenlisten wandern auf die
    Uebersicht (P3.4).
  - Akzeptanz: UI-Tests fuer Filter und Aktionen.

- [x] **P3.4 Uebersicht nach Zielbild** - M - Sonnet
  - Problem: Laut `zielbild.md` zeigt der Start "Heute zu liefern", offene
    Posten und faellige Kontakte. Heute stecken Tageslieferungen und
    Kontaktliste unter Rechnungen -> "Nebenlisten".
  - Schritte: Auf der Uebersicht neben "Offene Ruecklaeufe" zwei kompakte
    Listen: "Heute zu liefern" (`report_service.list_daily_deliveries`, heute)
    und "Heute anrufen" (`list_due_contacts`). Die drei Kennzahl-Kacheln
    werden klickbar und fuehren zur passend gefilterten Liste (Auftraege
    Offen / Lieferscheine Ruecklauf offen / Rechnungen Offen).
  - Akzeptanz: UI-Test: Klick auf Kachel -> richtiger Bereich und Filter.

- [x] **P3.5 Artikelliste benutzbar machen** - M - Sonnet - haengt ab von P1.2, P1.3
  - Befunde: 698 Artikel ohne Suche. "Produkte" und "Artikel" werden gemischt
    benannt. Der Haken "Aktiv" doppelt den Knopf "Deaktivieren". "Produktliste
    laden" ist unnoetig. Nummerierte Ueberschriften widersprechen dem Commit
    5ee932e ("Schrittnummern entfernen"). Acht Knoepfe.
  - Schritte:
    - Suchfeld ueber der Liste (Name/Artikelnummer, filtert live) und
      Segmentleiste Aktiv | Archiviert | Alle.
    - Die Liste laedt automatisch.
    - Ueberall "Artikel" statt "Produkt" (Seitentitel, Knoepfe, Meldungen,
      Hilfetext).
    - Haken "Aktiv" entfernen.
    - Ueberschriften ohne Nummern.
    - Knoepfe: oben "Neuer Artikel", im Formular "Speichern" und "Verwerfen",
      an der Liste "Deaktivieren"/"Wiederherstellen" (je nach Auswahl nur
      einer sichtbar). "Rueckgaengig" wird zu "Aenderungen anzeigen" (P4.3).
  - Akzeptanz: UI-Test: "Adelh" eintippen -> nur passende Zeilen sichtbar.
    `test_button_roles.py` angepasst.

- [x] **P3.6 Kundenstammdaten: Suche und ein Weg aus der Kundenakte** - M - Sonnet
  - Befunde: 861 Kunden in "Verwaltung -> Kunden" ohne Suche. Kundenakte und
    Stammdaten sind zwei getrennte Bereiche ohne Verbindung.
  - Schritte: Suchfeld und Filter wie P3.5. In der Kundenakte (Inspector)
    Knopf "Kundendaten bearbeiten": springt zu Verwaltung -> Kunden, laedt den
    Kunden ins Formular und bietet "Zurueck zur Kundenakte".
  - Akzeptanz: UI-Test fuer den Sprung.

- [x] **P3.7 Warnung bei ungespeicherten Aenderungen** - M - Sonnet
  - Schritte: Artikel-, Kunden- und Bestelleditor merken sich den geladenen
    Stand (fuer Artikel/Kunde gibt es schon `loaded_form_snapshot`). Beim
    Laden eines anderen Datensatzes, bei "Neu" und beim Bereichswechsel
    fragen: "Aenderungen an <Name> speichern?" mit Speichern / Verwerfen /
    Abbrechen.
  - Akzeptanz: UI-Test pro Editor.

- [x] **P3.8 Abgeschnittene Spalten und falsche Texte** - S - Haiku
  - Stellen:
    - Ruecklauf-/Rechnungs-Panel: Spalte "Artikel" auf `Stretch`, die anderen
      auf `ResizeToContents`.
    - Uebersicht "Offene Ruecklaeufe": Spalten Lieferschein/Datum
      `ResizeToContents`.
    - Untertitel Ruecklauf-Panel: "Die Bestellung kommt aus der
      Kunden-Excel/Vorlage" -> "Mengen vom zurueckgebrachten Lieferschein
      pruefen und Rechnung erstellen."
    - Lieferscheinliste: Such-Hilfetext nur "Kunde, Nummer oder Datum".
    - Kundenakte: Inspector-Titel zeigt waehrend des Ladens "Kunde
      auswaehlen", obwohl der Kunde gewaehlt ist -> "Wird geladen ...".
  - Akzeptanz: Screenshot-Pruefung mit dem Skript aus P6.3.

### Phase P4 - Artikelpflege mit Folgenabschaetzung

- [x] **P4.1 Doppelte Artikel verhindern** - S - Haiku
  - Schritte: Vor dem Speichern pruefen: gleicher Name (ohne Gross-/
    Kleinschreibung, Leerzeichen getrimmt) oder gleiche Artikelnummer bei
    einem anderen Artikel -> Warnung mit Name des vorhandenen Artikels.
    "Trotzdem speichern" ist nur bei gleichem Namen erlaubt, nicht bei
    gleicher Artikelnummer.
  - Akzeptanz: Service-Test `find_duplicate_products` und UI-Test.

- [x] **P4.2 Hinweis bei Preisaenderung** - S - Sonnet
  - Schritte: Service `product_service.price_change_impact(session,
    product_id) -> (offene_bestellungen, kundensortimente)`. Offene
    Bestellungen sind alle Bestellungen mit Status geplant oder
    lieferauftrag_erstellt, die die Position ohne Sonderpreis enthalten.
    Aendert sich der Preis, vor dem Speichern: "Neuer Preis 12,99 EUR (bisher
    12,50 EUR) gilt fuer 3 offene Bestellungen und 41 Kundensortimente.
    Uebernehmen?"
  - Akzeptanz: Service-Test mit Beispieldaten.

- [x] **P4.3 Aenderungsverlauf anzeigen** - S - Haiku
  - Schritte: Knopf "Aenderungen anzeigen" oeffnet einen Dialog mit
    `list_product_changes`: Datum, Feld (deutsch: Preis/Pfand/Name/Status),
    alt, neu. Euro-Felder formatiert. Zeile markieren -> "Diese Aenderung
    zuruecknehmen" (`revert_product_change` existiert).
  - Akzeptanz: UI-Test.

- [x] **P4.4 Hinweis beim Deaktivieren** - S - Haiku - haengt ab von P1.3
  - Schritte: Die Rueckfrage aus P1.3 ergaenzt: "Steht in 41 Kundensortimenten
    und 2 offenen Bestellungen." Offene Bestellungen behalten die Position.

### Phase P5 - Geld und Korrektur

- [x] **P5.1 Zahlungen mit Betrag** - L - Sonnet - haengt ab von P0.2
  - Problem: "Teilzahlung" ist nur ein Status ohne Betrag.
  - Schritte:
    - Neue Tabelle `payments(id, open_item_id, payment_date, amount_cents,
      note, created_at)` per Migration.
    - Service `report_service.record_payment(session, open_item_id,
      amount_cents, payment_date, note)` und `delete_payment(...)`.
    - Der Status wird abgeleitet: Rest == Betrag -> "offen", 0 < Rest <
      Betrag -> "teilbezahlt", Rest <= 0 -> "bezahlt".
    - Bestehende "bezahlt"-Eintraege: per Migration eine Zahlung ueber den
      vollen Betrag anlegen. Bestehende "teilbezahlt": Status lassen, Hinweis
      in der Pruefliste.
    - UI: Dialog "Zahlung erfassen" (Betrag vorbelegt mit Rest, Datum heute,
      Notiz) und Zahlungsliste im Rechnungs-Inspector mit "Zahlung loeschen".
    - CSV-Export um "Bezahlt" und "Rest" erweitern.
  - Akzeptanz: Service-Tests fuer alle drei Status und fuer das Loeschen.
    UI-Test fuer den Dialog.

- [x] **P5.2 Rechnung stornieren (Gutschrift)** - L - Sonnet - haengt ab von E2, E3, P1.7, P2.1
  - Schritte:
    - Belegart "Gutschrift" in `document_service`. Die Snapshotzeilen sind
      die negierten Zeilen der Originalrechnung; Nummernvorschlag `GS-...`
      (E2); der Fusstext "Gutschrift zu Rechnung RE-... vom ...".
    - Excel- und PDF-Ausgabe: gleiche Vorlage, Titel "Gutschrift". Die
      E-Rechnung (Typ 381) folgt in P5.2b (E3). In dieser Aufgabe wird an
      eine Gutschrift noch keine XML angehaengt.
    - Der offene Posten der Originalrechnung bekommt den Status "storniert";
      die Gutschrift erzeugt keinen neuen offenen Posten.
    - Die Bestellung geht zurueck auf `lieferauftrag_erstellt` (bzw.
      `geplant` ohne Lieferschein), damit eine korrigierte Rechnung mit
      *neuer* Nummer moeglich ist.
    - UI: "Rechnung stornieren" im Rechnungs-Inspector und im Belegarchiv.
      Rueckfrage mit Zusammenfassung. Nicht moeglich bei Zahlungen > 0; dann
      erscheint der Hinweis "Erst Zahlung loeschen oder Gutschrift
      verrechnen".
  - Akzeptanz: Service-Test: Storno -> Gutschrift mit negativem Brutto,
    Original-OP storniert, Bestellung wieder abrechenbar, neue Rechnung mit
    anderer Nummer erstellbar.

- [x] **P5.2b Gutschrift als E-Rechnung (Typ 381)** - M - Sonnet - haengt ab von P5.2, E3
  - Ziel: Ist die E-Rechnung aktiv, bekommt das Gutschrift-PDF wie eine
    Rechnung die eingebettete ZUGFeRD/Factur-X-XML.
  - Dateien: `services/e_invoice_service.py` (`build_and_embed_invoice`),
    `adapter/beleg_ausgabe.py` (`e_rechnung_folgt` gilt auch fuer Belegart
    "Gutschrift"), `document_archive_service.regenerate_document_asset`.
  - Schritte:
    - Neuer Parameter `belegtyp_code` mit Standard "380" (Rechnung); fuer
      Gutschriften "381".
    - Bei 381 die Referenz auf die Originalrechnung setzen (BT-25 "Preceding
      invoice reference" mit Nummer und Datum der Originalrechnung).
    - Betraege stehen in der XML **positiv**. Die Art "Gutschrift" ergibt
      sich aus dem Typcode 381, nicht aus negativen Zahlen. Negative
      Snapshot-Zeilen deshalb vor dem Aufbau der XML umdrehen.
    - Zahlungsbedingungen: keine Faelligkeit, Hinweistext "Betrag wird
      erstattet bzw. verrechnet".
  - Akzeptanz:
    - Test: Gutschrift erzeugen -> XML aus dem PDF lesen -> TypeCode 381,
      Referenz auf RE-Nummer, Summen positiv und gleich der Originalrechnung
      (bei Vollstorno).
    - Die bestehenden E-Rechnungs-Tests fuer 380 bleiben gruen.
    - Wenn ein Validator in den Tests genutzt wird (siehe
      `test_e_invoice_service.py`), auch die 381-XML validieren.

- [x] **P5.3 Hinweis beim Loeschen von Rechnungen** - S - Haiku - haengt ab von P5.2
  - Entscheidung E1: Endgueltiges Loeschen bleibt vorerst moeglich.
  - Schritte: Im Bereich "Verwaltung -> Datenbank" vor dem Loeschen einer
    Rechnung (bzw. einer Bestellung mit Rechnung) zusaetzlich zur
    bestehenden Absicherung der Hinweis: "Rechnungen sollten normalerweise
    storniert werden (Rechnungen -> Stornieren). Loeschen entfernt die
    Rechnung und den offenen Posten endgueltig, die Nummer fehlt danach in
    der Reihe." Knoepfe "Stattdessen stornieren" (oeffnet den Storno-Dialog
    aus P5.2) und "Trotzdem loeschen". An `data_admin_service` aendert sich
    nichts.
  - Akzeptanz: UI-Test: Hinweis erscheint nur bei Rechnungen, nicht bei
    Lieferscheinen oder Bestellungen ohne Rechnung.

- [x] **P5.4 Beleg-Protokoll** - M - Sonnet - haengt ab von P0.2
  - Schritte: Tabelle `document_events(id, document_id, event, detail,
    created_at)`. Eintraege bei erstellt, neu erzeugt (Excel/PDF), Zahlung
    erfasst/geloescht, storniert. Anzeige im Belegarchiv-Inspector als kurze
    Liste.
  - Akzeptanz: Service-Tests je Ereignis.

### Phase P6 - Abschluss

- [x] **P6.1 Ende-zu-Ende-Test des kompletten Wegs** - M - Sonnet - nach P1-P5
  - Ablauf in einem Test:
    1. Kunde -> Bestellung mit 5 Kisten -> Lieferschein.
    2. Ruecklauf mit 4 Kisten -> Rechnung.
    3. Teilzahlung -> Restzahlung -> bezahlt.
    4. Zweite Bestellung -> Rechnung -> Storno -> neue Rechnung.

    Summen gegen Kernberechnung pruefen; Dateien existieren.

- [x] **P6.2 Hilfetexte und Bedienhilfe aktualisieren** - S - Haiku - zuletzt
  - `docs/bedienhilfe.md`, `GENERAL_HELP_TEXT` in `main_window.py` und die
    "?"-Texte der geaenderten Seiten an die neue Bedienung anpassen (Liste
    zuerst, Status, Ruecklauf, Zahlung erfassen, Stornieren).

- [x] **P6.3 Screenshot-Pruefskript** - S - Haiku
  - Datei `scripts/screenshot_smoke.py`:
    - kopiert die echte DB (`~/.getraenkeladen_tool/data/getraenkeladen.db`)
      in einen Temp-Ordner,
    - startet `MainWindow` mit `QT_QPA_PLATFORM=offscreen`,
    - schaltet durch alle sechs Bereiche und alle Verwaltungsseiten,
    - speichert pro Seite ein PNG unter `tmp/screenshots/<datum>/`.

    Ladezeit abwarten: `processEvents` in einer Schleife ca. 1,5 s. Wichtig:
    Niemals gegen die Original-DB laufen.

---

## 5. Was wir von Dolibarr bewusst NICHT uebernehmen

- Modulmenues (Handel/Fakturierung/Produkte) -> Sidebar nach Aufgaben bleibt.
- Entwurfsstatus mit "Freigeben"-Knopf -> "Erstellen" ist die Freigabe.
- Starrer Nummernkreis -> Vorschlag + Pruefung.
- Lager, Angebote, Projekte, Benutzerrechte, Mehrfachpreise, Varianten.
- E-Mail-Versand aus der App (laut Zielbild spaeter).

## 6. Fortschritt

Nach jeder Aufgabe hier abhaken und in `FORTSCHRITT.md` eine Zeile ergaenzen.
Nach jeder Phase: volle Tests, Screenshot-Skript (ab P6.3) laufen lassen und
Thomas zur Abnahme zeigen (Meilenstein-Grenze laut AGENTS.md).
