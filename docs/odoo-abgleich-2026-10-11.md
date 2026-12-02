# Odoo-Abgleich (Stand 2026-10-11)

Auftrag von Thomas: Odoo umfassend ansehen, vor allem den Code, und
vorschlagen, was das Winklmeier-Programm davon nutzen kann: gute Funktionen,
Abläufe und Muster im Code.

## Grundlage

- **Odoo 20.0 Community.** Commit `eed0ee1` vom 11.10.2026, Quelle
  github.com/odoo/odoo.
- **Gelesene Module:**
  - Buchhaltung und Rechnung: `account`
  - E-Rechnung (Factur-X, XRechnung): `account_edi_ubl_cii`
  - GiroCode: `account_qr_code_sepa`
  - deutsche Lokalisierung: `l10n_de`, `l10n_din5008`
  - Verkauf und Lager: `sale`, `sale_stock`, `stock`, `stock_picking_batch`
  - Artikel und Kontakte: `product`, Kontakte in `base`
  - Aktivitäten und Verlauf: `mail`
  - Import: `base_import`
  - Oberfläche: Statusleiste und Suche aus `web`
- **Lizenz:** Odoo Community steht unter LGPL-3. Übernommen werden nur
  Konzepte und Abläufe, kein Code.
- **Nicht dabei:** Mahnwesen (`account_followup`) und SEPA-Lastschrift
  (`account_sepa_direct_debit`) gehören zu Odoo Enterprise und sind nicht im
  öffentlichen Code.
- **Leitplanken bleiben:**
  - Der Hauptweg beginnt beim Kunden.
  - Nummern werden vorgeschlagen und bleiben frei überschreibbar.
  - Kein Freigabe-Schritt.
  - Kein Lager, keine Rechte, keine Preislisten.
  - E-Mail-Versand kommt später.

---

## 1. Kurzfassung

Odoo ist viel größer als Dolibarr, aber an den Stellen, die für einen
Getränkelieferdienst zählen, sehr sorgfältig gebaut.

**Odoo bestätigt die wichtigsten Befunde der Gesamtprüfung.** Die Belege
stehen in Abschnitt 2.

**Odoo liefert neue, gut übertragbare Ideen** (Abschnitt 3):

1. **„Erledigt und nächsten planen“ für Anrufe.** Rückmeldung eintragen, und
   der nächste Termin wird aus dem Rhythmus vorgeschlagen.
2. **Zahlungsdialog mit Differenz-Behandlung.** Die Wahl lautet „offen
   lassen“ oder „als bezahlt markieren (Grund)“; dafür braucht es keinen
   eigenen Knopf.
3. **Sperrdatum.** Belege bis zu einem Datum (z. B. an das Steuerbüro
   übergeben) sind festgeschrieben. Das löst die Lösch-Frage (E1/E10), ohne
   das Löschen grundsätzlich zu verbieten.
4. **Nummernvorschlag mit Datumserkennung.** Heute schlägt das Programm am
   11.10. `RE-20260903-6` vor, also mit altem Datum in der Nummer.
5. **Hinweis beim Bestellen** pro Kunde (z. B. „nur vormittags“, „Hund im
   Hof“).
6. **Import mit Probelauf** und robuster Spaltenzuordnung.
7. **Prozessleiste, Kennzahl-Knöpfe, Gruppieren und „Liste als Excel“.**
8. **Verlauf an Bestellungen** und ein Protokoll jeder Löschung.

---

## 2. Was Odoo an der Gesamtprüfung bestätigt

| Befund (Gesamtprüfung) | So macht es Odoo (Datei) |
|---|---|
| F3: eigenes Rechnungsdatum | Die Rechnung hat `invoice_date`, `invoice_date_due` und ein eigenes `delivery_date` (`account/models/account_move.py`). Mit Lieferschein kommt das Lieferdatum aus dem *tatsächlichen* Lieferdatum (`sale_stock/models/account_move.py`, `_compute_delivery_date`). Für Deutschland wird das Lieferdatum **immer** gedruckt, und fehlt es, setzt Odoo das Rechnungsdatum ein (`l10n_de/models/account_move.py`) |
| F2: ein Rechenweg für PDF, Bildschirm und E-Rechnung | Global runden, Rundungsrest auf die Zeilen verteilen (`account_tax.py`, `_round_base_lines_tax_details`, `_dispatch_delta…`). Wörtlich im Code: Beträge selbst nachzurunden ist „probably a mistake“. Alle Ausgaben lesen dieselbe Steuersumme (`_get_tax_totals_summary`) |
| F1: Steuersatz je Artikel | Der Artikel trägt seine Steuer (`product`, `taxes_id`); jede Zeile übernimmt sie |
| F2: Zahlungsart in der E-Rechnung | Code 59 (Lastschrift) **nur, wenn ein SEPA-Mandat existiert**, sonst Code 58 (`account_edi_cii.py`, `_cii_get_applicable_header_trade_settlement_node`) |
| F11: Leitweg-ID | XRechnung setzt die Leitweg-ID als `BuyerReference` (`account_edi_xml_ubl_xrechnung.py`, Schema 0204) |
| F12/R1.4: Lieferschein | Der Lieferschein zeigt **keine Preise**: Lieferadresse, Bestellbezug, Lieferdatum, Spalten „Bestellt“ und „Geliefert“, offene Restmengen, Unterschrift (`stock/report/report_deliveryslip.xml`) |
| D11/E10: Löschen | Ohne Sonderrecht darf nur der *letzte* Beleg einer Nummernkette gelöscht werden, sonst kommt „bitte stornieren“ (`_unlink_forbid_parts_of_chain`). **Für deutsche Firmen erzwingt Odoo einen strengen Prüfpfad:** Gebuchte Rechnungen sind nicht löschbar, nur stornierbar (`l10n_de/models/res_company.py`, `force_restrictive_audit_trail`) |
| D12: unveränderbares Protokoll | Hash-Kette über Rechnungen (`inalterable_hash`, `secure_sequence_number`, `_calculate_hashes`) |
| D9: GiroCode | EPC-QR mit vorheriger Prüfung: Euro, SEPA-IBAN, Kontoinhaber gesetzt (`account_qr_code_sepa/models/res_bank.py`) |
| D17: Kunden zusammenführen | Höchstens 3 auf einmal; nur bei gleicher E-Mail (sonst nur Admin); Gruppierung nach Name, E-Mail und Steuernummer; Bankverbindungen werden mitgenommen; alle Verweise werden umgehängt (`base/wizard/base_partner_merge.py`) |
| D18/E9: Rechnungsanschrift | Unterkontakte vom Typ „Rechnung“ bzw. „Lieferung“; jeder Beleg holt sich automatisch die passende Anschrift (`res_partner.py`, `address_get`) |
| D4/D6: Zahlungsziel, Skonto | Die Zahlungsbedingung kennt Tage, Monatsende und **Skonto** (Prozent und Tage, `account_payment_term.py`) |

---

## 3. Neue Ideen aus Odoo

Bewertung: **Übernehmen** heißt passend und ohne Entscheidung von Thomas
machbar; **Option** heißt sinnvoll, wenn der Bedarf bestätigt ist.

### O1 – „Erledigt und nächsten planen“ (Anrufliste)  · Übernehmen

- **Odoo** (`mail/models/mail_activity.py`, `mail_activity_type.py`):
  - Aktivitäten haben eine Art, darunter „Telefonat“
    (`category = 'phonecall'`).
  - Sie haben eine Frist und den Zustand *heute / überfällig / geplant*.
  - „Erledigt“ speichert eine Rückmeldung im Verlauf.
  - „Erledigt und nächste planen“ schlägt die Folgeaktivität mit Abstand vor
    (`delay_count` und `delay_unit` in Tagen, Wochen oder Monaten), wahlweise
    ab heute oder ab der alten Frist.
- **Für Winklmeier:**
  - Ein Knopf „Anruf erledigt“ auf der Übersicht („Heute anrufen“) und auf
    der Kundenkarte.
  - Im Dialog Ergebnis wählen (bestellt / kein Bedarf / nicht erreicht) und
    eine Notiz eintragen.
  - Der nächste Kontakt ist vorbelegt: heute + Rhythmus in Wochen, bei „nicht
    erreicht“ der nächste Werktag.
  - Die Rückmeldung erscheint im Kontaktverlauf der Kundenkarte.
  - Der Rhythmus ist geklärt: In der Liste gilt bei allen 861 Kunden
    „nächster Kontakt = letzte Lieferung + Rhythmus Wochen“.

### O2 – Zahlungsdialog mit Differenz-Behandlung  · Übernehmen

- **Odoo** (`account/wizard/account_payment_register.py`): Ist der Betrag
  kleiner als der offene Rest, fragt der Dialog: „offen lassen“ oder „als
  voll bezahlt markieren“, mit Bezeichnung (z. B. Skonto, Bankgebühr).
- **Für Winklmeier:** genau so in „Zahlung erfassen“. Ein eigener Knopf
  „Rest ausbuchen“ entfällt. Bei Überzahlung kommt eine Rückfrage (F6).

### O3 – Sperrdatum („festgeschrieben bis“)  · Übernehmen

- **Odoo** (`account/models/company.py`):
  - Sperrdaten für Verkauf, Steuer und Geschäftsjahr.
  - Ein unumkehrbares „hartes“ Sperrdatum.
  - Belege davor sind gesperrt (`_can_be_unlinked`, `_get_violated_lock_dates`).
- **Für Winklmeier:**
  - Unter Einstellungen ein Feld „Belege festgeschrieben bis“, z. B. das
    Ende des Monats, der an das Steuerbüro ging.
  - Rechnungen und Gutschriften bis zu diesem Datum lassen sich nicht mehr
    löschen; der Knopf ist gesperrt mit Grund „festgeschrieben – bitte
    stornieren“.
  - Ohne gesetztes Datum bleibt alles wie heute (E1). Damit braucht es keine
    Grundsatzentscheidung.

### O4 – Nummernvorschlag mit Datumserkennung  · Übernehmen

- **Odoo** (`account/models/sequence_mixin.py`):
  - Die Nummer ist frei änderbar.
  - Odoo erkennt im letzten Beleg Präfix, Jahr, Monat und Zähler und leitet
    daraus ab, ob jährlich, monatlich oder nie zurückgesetzt wird
    (`_deduce_sequence_number_reset`).
  - Passt die Nummer nicht zum Belegdatum, kommt ein Hinweis
    (`_constrains_date_sequence`).
- **Bei dir heute** (`services/number_suggestion_service.py`): Es wird nur
  die letzte Ziffernfolge hochgezählt, und der Vorschlag nimmt den zuletzt
  *angelegten* Beleg (`id`), nicht die höchste Nummer. Aus `RE-20260903-5`
  wird deshalb am 11.10. `RE-20260903-6`.
- **Für Winklmeier:**
  - Steckt ein Datum (JJJJMMTT, JJJJMM oder JJJJ) in der Nummer, wird es auf
    das Belegdatum gesetzt, und der Zähler beginnt bei 1, wenn das Datum
    wechselt.
  - Sonst bleibt alles wie bisher.
  - Die Nummer bleibt frei überschreibbar (Leitplanke).

### O5 – Hinweis beim Bestellen  · Übernehmen

- **Odoo** (`sale/models/res_partner.py`, `sale_warn_msg`;
  `stock/models/res_partner.py`, `picking_warn_msg`): Ein Text am Kunden wird
  bei jeder neuen Bestellung bzw. Lieferung eingeblendet.
- **Für Winklmeier:** ein Feld „Hinweis bei Bestellung“ am Kunden, z. B.
  „Nur vormittags“, „Leergut immer mitnehmen“ oder „Hund im Hof“. Es erscheint
  als gelbes Band im Bestell-Editor.

### O6 – Import mit Probelauf und robuster Spaltenzuordnung  · Übernehmen

- **Odoo** (`base_import/models/base_import.py`):
  - `execute_import(..., dryrun=True)` führt alle Prüfungen aus und rollt
    dann zurück. Ergebnis ist eine Fehlerliste je Zeile.
  - Spaltenköpfe werden normalisiert und unscharf zugeordnet, und die
    Zuordnung wird gespeichert (`base_import.mapping`).
- **Für Winklmeier:**
  - Die vorhandene Vorschau rechnet künftig mit derselben Regel wie der
    echte Import. Das ist seit heute so umgesetzt.
  - Zusätzlich eine Zählung „Diese Spalten der Liste werden nicht
    übernommen“. Damit fällt eine fehlende Zuordnung wie beim
    Telefon-Fehler sofort auf.

### O7 – Verlauf an Bestellungen  · Übernehmen

- **Odoo** (`mail/models/mail_thread.py`, `tracking=True`): Änderungen an
  markierten Feldern landen automatisch im Verlauf, z. B. „Lieferdatum:
  04.09. → 05.09.“.
- **Für Winklmeier:** Lieferdatum, Zeitfenster, Mengen und Status einer
  Bestellung werden beim Speichern verglichen, die Unterschiede erscheinen
  im Verlauf der Bestellkarte. Heute ist der Verlauf dort leer.

### O8 – Prozessleiste auf der Bestellkarte  · Übernehmen

- **Odoo** (`web/.../statusbar`): Der Kopf jedes Belegs zeigt alle Stufen
  des Ablaufs, die aktuelle hervorgehoben.
- **Für Winklmeier:** „Bestellung → Lieferschein → Rücklauf → Rechnung →
  Bezahlt“ im Kopf der Bestellkarte. Man sieht sofort, wo eine Bestellung
  steht.

### O9 – Kennzahl-Knöpfe auf der Kundenkarte  · Übernehmen

- **Odoo:** Kennzahl-Knöpfe oben rechts auf dem Kontakt, z. B.
  „3 Verkäufe“, „2 Rechnungen“, „Fällig 120 €“; ein Klick öffnet die
  gefilterte Liste.
- **Für Winklmeier:** „Bestellungen“, „Offen 120,00 €“ und „Umsatz
  (12 Monate)“, jeweils mit Sprung in die gefilterte Liste.

### O10 – Listen: Gruppieren, Favoriten, „Als Excel“  · Übernehmen (Excel), Option (Rest)

- **Odoo** (`web/static/src/search`): Filter, Gruppieren mit Zwischensummen,
  gespeicherte Suchen und Export jeder Liste.
- **Für Winklmeier:**
  - **„Liste als Excel“ in jeder Liste.** Einmal in `DataTable` gebaut,
    wirkt es überall und passt zur Invariante „Daten offen exportierbar“.
  - Gruppieren (z. B. Lieferscheine nach Tag) ist eine Option.

### O11 – Vorabprüfung der E-Rechnung, Prüfziffern  · Übernehmen

- **Odoo:**
  - Vor dem Erzeugen sammelt `_export_invoice_constraints` alle fehlenden
    Pflichtangaben als lesbare Liste (Postanschrift, Steuernummer, IBAN,
    Telefon/E-Mail …).
  - `base_vat` und `base_iban` prüfen USt-IdNr. und IBAN mit Prüfziffer.
- **Für Winklmeier:**
  - In Firmendaten USt-IdNr. und IBAN mit Prüfziffer prüfen. Die heutigen
    TESTDATEN fallen dann sofort auf.
  - Vor jeder Rechnung mit E-Rechnung prüfen und alle Lücken auf einmal
    nennen.

### O12 – Ladeliste und Lieferschein „Bestellt/Geliefert“  · Übernehmen

- **Odoo:**
  - `stock_picking_batch` fasst alle Lieferungen einer Tour zusammen; der
    Bericht summiert je Artikel.
  - Der Lieferschein trennt „Bestellt“ und „Geliefert“.
- **Für Winklmeier:**
  - „Lieferscheine von heute drucken“: ein PDF mit allen Lieferscheinen,
    davor die Ladeliste (Summe je Artikel, Stopps mit Zeitfenster).
  - Der Lieferschein bekommt eine leere Spalte „geliefert / Leergut zurück“
    für den Fahrer.

### O13 – Protokoll jeder Löschung  · Übernehmen

- **Odoo** (`account_move.py`, `unlink` → `_get_unlink_logger_message`):
  Jede Löschung eines Belegs wird mit Nummer, Partner und Betrag
  protokolliert.
- **Für Winklmeier:** Jede Löschung unter Verwaltung → Datenbank landet im
  Programmprotokoll und in einer eigenen Tabelle (Nummer, Betrag, Zeit). Das
  passt zu F7, dem Fehlerprotokoll.

### O14 – Einstellungen mit Erklärsatz  · Übernehmen (klein)

- **Odoo** (`res.config.settings`): Jede Einstellung hat einen Titel und
  einen Satz, was sie bewirkt.
- **Für Winklmeier:** die neue Seite Verwaltung → Einstellungen genauso
  aufbauen.

### O15 – Kreditlimit-Warnung  · Option

- **Odoo** (`account/models/partner.py`, `credit_limit`): Eine Warnung bei
  der Bestellung, wenn die offenen Posten das Limit übersteigen.
- **Für Winklmeier:** Die Kundenkarte warnt schon bei offenen Rechnungen.
  Ein Limit lohnt sich nur, wenn Thomas es braucht.

---

## 4. Muster im Odoo-Code, die die Stabilität erhöhen

| Odoo-Muster | Wofür | Übertragen auf dein Programm |
|---|---|---|
| Eine Rechenfunktion, in Python und JS gespiegelt („keep both consistent“) | identische Zahlen überall | Ein Belegergebnis für Karte, PDF, Excel und XML (R0.8) |
| `ondelete='restrict'` an Fremdschlüsseln | verweisende Daten schützen | SQLite-Fremdschlüssel einschalten (F10/R5.2) |
| `copy=False` an Nummer, Datum, Status | eine Kopie übernimmt nichts Belegspezifisches | beim „Als neue Bestellung kopieren“ prüfen (ist so umgesetzt) |
| `@api.constrains` im Modell | Regeln an einer Stelle, egal welcher Weg | Prüfungen in den Diensten bündeln, nicht in Fenstern |
| Savepoint und Rollback beim Probelauf | prüfen ohne Schaden | `session.begin_nested()` für Import-Probelauf und Zusammenführen |
| `_logger` bei Löschung | Nachvollziehbarkeit | Programmprotokoll (F7) |
| `tracking=True` | Änderungen sichtbar | Verlauf an Bestellungen (O7) |

---

## 5. Bewusst **nicht** übernehmen

- **Das Odoo-Framework selbst:** ORM, Module, Webclient, Mehrmandanten,
  Benutzerrechte.
- **Buchhaltung mit Konten, Journalen und Bankabgleich.** DATEV bleibt das
  Archiv.
- **Lager mit Lagerorten, Routen und Chargen**, Preislisten und
  Kundenpreise, Angebote, Portal, Chat, Automatisierungsregeln,
  Mehrwährung.
- **E-Mail-Versand („Senden und Drucken“)** bleibt laut Zielbild „später“.

---

## 6. Einordnung in den Plan

| Odoo-Idee | Plan (Gesamtprüfung) | Entscheidung nötig? |
|---|---|---|
| O1 Anruf erledigt | R3.1 | nein (Rhythmus geklärt) |
| O2 Zahlungsdialog | R4.1 + R0.3 | nein |
| O3 Sperrdatum | neu, R5.3 (statt fester Löschregel) | nein (ohne Datum alles wie heute) |
| O4 Nummernvorschlag | neu, R0 | nein (bleibt überschreibbar) |
| O5 Hinweis beim Bestellen | neu, R2 | nein |
| O6 Import-Probelauf | R0.1 (Regel ist umgesetzt) | nein |
| O7 Verlauf an Bestellungen | neu, R3 | nein |
| O8 Prozessleiste | neu, R3 | nein |
| O9 Kennzahl-Knöpfe | R6.1 | nein |
| O10 Liste als Excel | R6 | nein |
| O11 Vorabprüfung, Prüfziffern | R1 | nein |
| O12 Ladeliste, Lieferschein | R1.4 + R3.2 | nein |
| O13 Lösch-Protokoll | R0.4 | nein |
| O14 Einstellungen mit Erklärsatz | Einstellungsseite | nein |
