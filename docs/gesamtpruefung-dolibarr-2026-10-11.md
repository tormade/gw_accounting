# Gesamtprüfung und Dolibarr-Abgleich (Stand 2026-10-11)

Auftrag von Thomas: die Software vollumfänglich prüfen, den Dolibarr-Code genau
ansehen und herausfinden, was gegenüber Dolibarr noch fehlt und was sich noch
übernehmen lässt.

**Grundlage dieser Prüfung**

- **Dolibarr 24.0.2** (Release vom 02.10.2026), Quellcode gelesen. Übernommen
  werden nur Konzepte, kein Code (Dolibarr ist PHP und GPL). Die gelesenen
  Dateien stehen in Abschnitt 7.
- **Eigene Software:** der komplette Code (rund 21.000 Zeilen, 69 Testdateien,
  585 Tests grün). Die früheren Abgleiche (`dolibarr-abgleich-2026-10-10.md`,
  `professionalisierung-dolibarr-2026-10.md`) sind umgesetzt. Hier geht es nur
  um das, was dort **nicht** behandelt wurde.
- **Echte Daten:** nur eine Kopie der Datenbank, nur Zählungen. Von der
  „Lieferkunden Liste.xlsx“ wurden nur die Kopfzeile und der Füllgrad der
  Spalten gelesen.
- **Jeder Fehler unten ist belegt**, entweder durch ein Prüfskript gegen eine
  frische Testdatenbank oder durch die genannte Code-Stelle.

**Leitplanken bleiben unverändert** (`zielbild.md`, `ux-leitlinien.md`,
Umsetzungsplan Abschnitt 5):

- Der Hauptweg beginnt beim Kunden.
- Nummern werden vorgeschlagen und bleiben frei überschreibbar.
- Es gibt keinen Freigabe-Schritt.
- Kein Lager, keine Rechteverwaltung, keine Mehrfachpreise.
- E-Mail-Versand kommt später.

---

## 1. Kurzfassung

Die Bedienung ist inzwischen auf Dolibarr-Niveau. Die größten Lücken liegen
jetzt **unter** der Oberfläche, in drei Bereichen:

**A. Die Rechnung selbst (Recht und Geld)**

1. **Milch wird mit 19 % statt 7 % berechnet.** Im Artikelstamm stehen vier
   H-Milch-Artikel, zwei davon tragen sogar „7%Mwst“ im Namen. Das Programm
   kennt nur einen festen Satz von 19 %.
2. **PDF und E-Rechnung sagen Verschiedenes.** Betroffen sind:
   - das Netto (bei 38 % aller Mengenkombinationen 1 Cent Unterschied),
   - das Rechnungsdatum,
   - die Zahlungsart: Bei Lastschrift-Kunden steht in der E-Rechnung
     „Überweisung“.
3. **Es gibt kein Rechnungsdatum.** Rechnungsdatum und Fälligkeit hängen am
   Lieferdatum. Eine Rechnung, die beim Rücklauf drei Tage später entsteht,
   ist damit rückdatiert.

**B. Die Datenbasis**

4. **Der Stammdaten-Import verliert Daten.** Es fehlen 826 Telefonnummern,
   83 Rechnungs-Mails und alle 7 ABO-Einträge. Rhythmus und Priorität aller
   Kunden werden gar nicht gespeichert. Folge: Die Anrufliste hat keine
   Telefonnummern, und die Wiedervorlage kann nicht weiterzählen.
5. **Die Warnung „Offene Rechnungen“ beim Kunden rechnet falsch.** Sie zählt
   stornierte Rechnungen mit, rechnet bei Teilzahlungen den vollen Betrag und
   verliert den Bezug, sobald ein Kunde umbenannt wird.

**C. Betriebssicherheit**

6. **Fehler verschwinden spurlos.** Es gibt kein Fehlerprotokoll, und ein
   Doppelstart wird nicht verhindert.
7. **Die Sicherung reicht nicht.** Sie behält nur die letzten 30
   Programmstarts, liegt auf derselben Platte wie die Datenbank, und es gibt
   keine Wiederherstellung.

**Was Dolibarr hat und genau zu den Winklmeier-Abläufen passt:**

- „Anruf erledigt“ mit Kontaktprotokoll und nächstem Termin aus dem Rhythmus
- SEPA-Lastschriftdatei mit Mandaten
- alle Lieferscheine des Tages in einem Druck, dazu eine Ladeliste
- Zahlungsbedingungen
- Restbetrag mit Grund ausbuchen (Skonto, Bankgebühr, Ausfall)
- Kunden zusammenführen
- Kundennummer
- GiroCode auf der Rechnung
- Auswertungen
- ein unveränderbares Protokoll für Rechnungen und Zahlungen

---

## 2. Fehler und Risiken in der Software (belegt)

### F1 – Mehrwertsteuer fest 19 %, Milch hat 7 %  · Schwere: hoch

- **Befund:**
  - Der Rechenkern rechnet den ganzen Beleg mit einem Satz
    (`kern/regeln/beleg.py:24`, `mwst_satz: float = 0.19`).
  - Das PDF rechnet ein zweites Mal selbst und schreibt „MwSt. 19%“ fest
    hinein (`services/pdf_service.py:252`, `:257`).
  - Der Artikel hat kein Feld für den Steuersatz. Die Spalte
    `vat_rate_percent` an Bestell- und Belegzeilen gibt es, sie steht aber
    immer auf 19.
- **Beleg:**
  - Im Artikelstamm stehen „Leberecht Bio Bergbauern H Milch 1,5 %Fett
    7%Mwst“, „… 3,5 %Fett 7%Mwst“ und zwei laktosefreie H-Milch-Artikel.
  - Pfand ist bei allen vier 0,00 €.
- **Folge:** Eine Rechnung mit Milch weist zu viel Umsatzsteuer aus. Nach
  § 14c UStG wird ein zu hoch ausgewiesener Steuerbetrag geschuldet.
  Außerdem rechnet der Kunde mit falschem Netto.
- **Dolibarr:**
  - Jeder Artikel hat einen Steuersatz (`product.class.php`, `$tva_tx`).
  - Jede Zeile übernimmt ihn (`getSellPrice` → `get_default_tva`).
  - Das PDF schlüsselt die Steuer je Satz auf.
- **Vorschlag:**
  - Steuersatz am Artikel (19 % oder 7 %), daraus vorbelegt an jeder Zeile.
  - Ein einziger Rechenweg für Karte, PDF, Excel und E-Rechnung (siehe F2).
  - Der Satz „Netto = Brutto / 1,19“ aus AGENTS.md wird zu „Netto = Summe
    je Steuersatz (Brutto / (1 + Satz))“. Bei reinen 19-%-Belegen bleibt
    alles wie bisher, auch die Golden-Werte von Metzgerei Karl.
  - Entscheidung **E5**.

### F2 – PDF und E-Rechnung widersprechen sich  · Schwere: hoch (sobald E-Rechnung aktiv)

Bei ZUGFeRD ist das eingebettete XML die eigentliche Rechnung. Es muss deshalb
mit dem sichtbaren PDF übereinstimmen. Heute gibt es vier Abweichungen:

| | PDF | E-Rechnung (XML) | Code |
|---|---|---|---|
| Netto/MwSt | einmal auf die Summe gerundet | je Position gerundet | `pdf_service.py:252` vs. `e_invoice_service.py:89` |
| Rechnungsdatum | Lieferdatum | Tag der Erzeugung (`date.today()`) | `e_invoice_service.py:69` |
| Zahlungsart | Lastschrift-Text bei SEPA-Kunden | immer „Zahlbar per Ueberweisung“, Code 58 | `e_invoice_service.py:258`, `:266` |
| Käuferanschrift | mehrzeilig | ganze Adresse in *einer* Zeile, ohne PLZ und Ort | `e_invoice_service.py:248` |

- **Beleg für die Rundung:**
  - Simulation mit echten Kistenpreisen inklusive Pfand, 0 bis 3 Kisten je
    Artikel.
  - Bei **1.571 von 4.095** Kombinationen weicht das Netto um 1 Cent ab.
  - Beispiel: Brutto 57,30 € ergibt im PDF 48,15 € Netto, in der E-Rechnung
    48,16 €.
- **Dolibarr:**
  - Jede Zeile speichert Netto, Steuer und Brutto.
  - Alle Summen sind reine Additionen. Im Modus „Rundung der Summe“ wird der
    Rundungsrest auf eine Position verteilt (`commonobject.class.php`,
    `update_price`, Abschnitt `forcedroundingmode == '1'`).
  - PDF, Liste und Buchhaltung zeigen dadurch immer dieselben Zahlen.
- **Vorschlag:**
  - Ein Rechenergebnis je Beleg, gespeichert an den Belegzeilen: Netto,
    Steuer und Brutto je Zeile, Rundungsrest auf die letzte Zeile des Satzes.
  - PDF, Excel, Karte und XML lesen nur noch dieses Ergebnis.
  - Rechnungsdatum aus dem Beleg (siehe F3).
  - Zahlungsart je Kunde: Lastschrift bekommt Code 59 mit Mandatsreferenz
    (BT-89), Gläubiger-ID (BT-90) und belastetem Konto (BT-91).
  - Anschrift in Straße, PLZ und Ort zerlegen (siehe F11).

### F3 – Beleg ohne eigenes Datum  · Schwere: hoch

- **Befund:**
  - `document_service.py:47`: `document_date = payload.delivery_date`.
  - Das Modell `Document` hat kein Rechnungsdatum.
  - Die Fälligkeit (Überweisung + 7 Tage) zählt ab dem Lieferdatum.
- **Folge:**
  - Entsteht die Rechnung beim Rücklauf erst Tage nach der Lieferung, trägt
    sie trotzdem das Lieferdatum.
  - Ihre Fälligkeit liegt dann schon teilweise in der Vergangenheit.
  - § 14 UStG verlangt das Ausstellungsdatum *und* das Lieferdatum. Das PDF
    zeigt heute nur „Datum:“ (Punkt Q0).
- **Dolibarr:** Eine Rechnung hat drei Daten:
  - `datef`, das Rechnungsdatum,
  - `delivery_date`, das Lieferdatum,
  - `date_lim_reglement`, die Fälligkeit aus der Zahlungsbedingung
    (`commoninvoice.class.php`, `calculate_date_lim_reglement`).
- **Vorschlag:**
  - Ein Feld `document_date`, vorbelegt mit dem heutigen Tag und änderbar.
  - Das Lieferdatum bleibt eigenes Feld.
  - Beide Daten auf PDF und XML.
  - Fälligkeit ab Rechnungsdatum.
  - Entscheidung **E6**.

### F4 – Stammdaten-Import verliert Daten  · Schwere: hoch

Prüfskript mit einer Zeile im Aufbau der echten Lieferkunden-Liste:

```
phone=None, invoice_email=None, contact_email='kontakt@…', ABO=None
```

| Spalte der Liste | gefüllt | im Programm | Ursache |
|---|---|---|---|
| Festnetz / Handy | 772 / 54 | **0** | nicht zugeordnet (`master_data_import_service.py:285ff.`) |
| e-mail (Re Versand) | 83 | **0** als Rechnungs-Mail | nur Ersatz für die Kontakt-Mail (`:291`) |
| ABO | 7 | **0** | Spaltenköpfe werden bereinigt (`:348`), Abfrage nutzt aber `"ABO "` mit Leerzeichen (`:295`, `:382`) |
| Rhythmus | 861 | – | kein Feld vorhanden |
| Priorität | 861 | – | kein Feld vorhanden |
| Lieferung (letzte) | 864 | – | kein Feld vorhanden |

- **Folge:**
  - Die Spalte „Telefon“ in „Heute anrufen“ bleibt leer.
  - Der Rechnungsversand per Mail (später) hat keine Adresse.
  - Die Wiedervorlage kann nicht „heute + Rhythmus“ rechnen.
- **Vorschlag:** Den Import korrigieren, die Felder Rhythmus (Tage) und
  Priorität ergänzen und den Import einmal neu laufen lassen. Die
  Änderungen werden wie bisher protokolliert und sind zurücknehmbar.

### F5 – Warnung „Offene Rechnungen“ beim Kunden falsch  · Schwere: mittel

- **Beleg (Prüfskript):**
  - Rechnung 100 € mit 90 € Teilzahlung, dazu eine stornierte Rechnung
    über 50 €.
  - Die Warnung zeigt **„2 offen, 150,00 €“**. Richtig wäre „1 offen,
    10,00 €“.
  - Nach dem Umbenennen des Kunden zeigt sie **0 offene**.
- **Ursache:**
  - `report_service.py:106–107` filtert nach dem Kundennamen und nur
    `status != "bezahlt"`. Stornierte Posten zählen also mit.
  - Summiert wird der Rechnungsbetrag statt des Restbetrags.
- **Dolibarr:** Offene Posten hängen an der Kunden-ID (`fk_soc`). Der Rest
  ist immer `getRemainToPay()`.
- **Vorschlag:** Über `Document.customer_id` filtern, „storniert“
  ausschließen und den Restbetrag summieren.

### F6 – Überzahlung ohne Rückfrage  · Schwere: mittel

- **Beleg:** 140 € auf eine Rechnung über 100 € werden angenommen. Status
  „bezahlt“, ohne jeden Hinweis (`report_service.py:201` prüft nur `<= 0`).
- **Dolibarr:** Warnung „Zahlungsbetrag übersteigt …“
  (`bills.lang: PaymentHigherThanReminderToPay`) mit Bestätigung.
- **Vorschlag:** Rückfrage „Zahlung ist 40,00 € höher als der Restbetrag.
  Trotzdem erfassen?“

### F7 – Kein Fehlerprotokoll, unbehandelte Fehler verschwinden  · Schwere: hoch

- **Befund:**
  - Im ganzen Code gibt es kein `logging` und keinen `sys.excepthook`.
  - Im gepackten Windows-Programm ohne Konsole geht ein unbehandelter Fehler
    in einem Knopf spurlos verloren. Für die Anwenderin „passiert nichts“.
  - Bei einer Fehlermeldung von dir gibt es keine Spur, was passiert ist.
- **Dolibarr:** `dol_syslog` an jeder wichtigen Stelle, mit Protokolldatei
  und Stufen.
- **Vorschlag:**
  - Protokolldatei `data/logs/app.log`, rotierend und ohne Kundendaten in
    den Meldungstexten.
  - Ein globaler Fehlerfänger zeigt „Es ist ein Fehler aufgetreten. Das
    Protokoll liegt unter …“.

### F8 – Doppelstart nicht verhindert  · Schwere: mittel

- **Befund:**
  - Zweimal Doppelklick auf das Symbol ergibt zwei Fenster auf derselben
    Datenbank.
  - Beide halten eigene, veraltete Listen.
  - Gleichzeitiges Speichern kann „database is locked“ auslösen oder
    Änderungen überdecken.
- **Vorschlag:** Sperrdatei (`QLockFile`) neben der Datenbank. Beim zweiten
  Start erscheint „Das Programm ist schon geöffnet“, und das vorhandene
  Fenster kommt nach vorn.

### F9 – Datei in Excel geöffnet ergibt eine technische Meldung  · Schwere: mittel (nur Windows)

- **Befund:**
  - Unter Windows lässt sich eine in Excel geöffnete Datei nicht ersetzen.
  - Die Meldung zeigt den rohen Systemtext
    (`document_workflow_panel.py:677`, „Grund: {error}“), also etwas wie
    „[WinError 32] …“.
  - Auf dem Mac nicht nachstellbar, deshalb beim Windows-Smoke prüfen.
- **Vorschlag:** `PermissionError` abfangen und melden: „Die Datei … ist
  noch in Excel geöffnet. Bitte schließen und erneut versuchen.“

### F10 – Sicherung zu kurz, kein Zurückholen  · Schwere: hoch

- **Befund:**
  - Je Start entsteht eine Kopie, behalten werden 30
    (`backup_service.py:13`). Bei fünf Starts am Tag reicht das nur sechs
    Tage zurück.
  - Die Kopien liegen auf derselben Platte.
  - Die Kundenordner (Excel/PDF) sind nicht enthalten.
  - Es gibt keine Wiederherstellen-Funktion und keine Integritätsprüfung.
  - SQLite-Fremdschlüssel sind nicht eingeschaltet (`PRAGMA foreign_keys`).
- **Dolibarr:**
  - `admin/tools/dolibarr_export.php` sichert die Datenbank, komprimiert.
  - `export_files.php` packt den Dokumentenordner als ZIP.
  - `dolibarr_import.php` stellt wieder her.
- **Vorschlag:**
  - Aufbewahrung nach Tagen: eine Sicherung je Tag für 30 Tage, eine je
    Monat für 12 Monate.
  - Unter Verwaltung → Datenbank die Knöpfe „Jetzt sichern nach …“
    (USB/NAS, Datenbank plus optional die Kundenordner als ZIP) und
    „Sicherung zurückholen“, mit vorheriger Sicherung des aktuellen
    Stands.
  - `PRAGMA integrity_check` beim Sichern.
  - Fremdschlüssel einschalten. Vorher prüfen, ob verwaiste Zeilen
    existieren; wenn ja, als Prüfpunkt melden.

### F11 – Adresse als ein Textfeld  · Schwere: mittel

- **Befund:**
  - Straße, Hausnummer, PLZ und Ort aus der Liste werden zu „Straße Nr,
    PLZ Ort“ zusammengeklebt.
  - Die E-Rechnung kann daraus weder PLZ noch Ort lesen.
  - Bei Rechnungen an öffentliche Auftraggeber (XRechnung) sind PLZ, Ort
    und die **Leitweg-ID** Pflicht. Unter den Kunden sind Schulen und ein
    Kommunalunternehmen.
- **Dolibarr:** `address`, `zip`, `town` und `country_id` sind getrennte
  Felder. Bei jeder Bestellung und Rechnung gibt es eigene Kontakte für
  Rechnung (`BILLING`) und Lieferung (`SHIPPING`).
- **Vorschlag:**
  - Getrennte Felder. Die Migration zerlegt die vorhandenen Adressen nach
    dem Muster „…, 12345 Ort“; was nicht passt, wird Prüfpunkt.
  - Optionales Feld Leitweg-ID.
  - Abweichende Rechnungsanschrift: Entscheidung **E9**.

### F12 – Weitere Punkte (klein, aber im Alltag spürbar)

- **Zahlart ist Freitext.**
  - Erkannt wird sie nur über Wortteile: „sepa“, „lastschrift“,
    „ueberweisung“ (`kern/regeln/zahlung.py`).
  - Ein Tippfehler wie „Uberweisung“ ergibt weder Fußtext noch Fälligkeit.
  - Dolibarr nutzt eine feste Liste (`c_paiement`: Lastschrift,
    Überweisung, Bar …).
  - Vorschlag: feste Auswahl.
- **Belegzeilen speichern keinen Artikelbezug** (`models.py:163`, nur der
  Name). Auswertungen nach Artikel hängen damit am Namen und brechen beim
  Umbenennen. Dolibarr speichert `fk_product` an jeder Rechnungszeile.
- **Lieferschein mit MwSt.-Ausweis.**
  - Das Lieferschein-PDF zeigt Netto, „MwSt. 19%“ und Gesamt wie eine
    Rechnung.
  - Ein Lieferschein mit gesondertem Steuerausweis kann im Zweifel als
    Rechnung gelten.
  - Dolibarr druckt auf Lieferscheinen Mengen, Gewicht und höchstens eine
    Nettosumme, nie eine Steuerzeile (`pdf_espadon`, `_tableau_tot`).
  - Vorschlag: Steuerzeile auf dem Lieferschein weglassen und kurz mit dem
    Steuerbüro abstimmen.
- **SEPA-Fußtext ohne Pflichtangaben einer Vorabankündigung.**
  - Der Text lautet nur „Rechnungsbetrag wird per Sepa Basis Lastschrift
    Mandat eingezogen.“ (`zahlung.py:11`).
  - Eine Vorabankündigung nennt Betrag und Einzugsdatum, üblicherweise auch
    Mandatsreferenz und Gläubiger-ID.
  - Die Firmendaten haben kein Feld für die Gläubiger-ID.
- **Rechnung löschen nimmt Zahlungen mit** (`data_admin_service.py:134`).
  Dolibarr verweigert das Löschen, sobald eine Zahlung existiert
  (`is_erasable`, Rückgabe −4). Siehe Entscheidung **E10**.

---

## 3. Datenlage in der echten Datenbank (nur Zählungen)

| Bereich | Stand | Bemerkung |
|---|---|---|
| Kunden | 861, alle aktiv | |
| Zahlart | 0 von 861 | bekannt, Thomas-Aufgabe |
| Telefon | 0 von 861 | Liste hat 772 Festnetz- und 54 Handynummern (F4) |
| Rechnungs-Mail | 0 von 861 | Liste hat 83 (F4) |
| Kontakt-Mail | 334 | |
| Gemeinsame Adresse | 92 Kunden teilen sich 41 Adressen | Dubletten **oder** abweichende Rechnungsempfänger (E9) |
| Gemeinsame Mail | 14 Kunden teilen sich 7 Mails | Dubletten-Kandidaten |
| Kundensortiment | 0 Einträge | Kundenordner noch nicht eingelesen; der Hauptweg „letzte Mengen“ ist damit noch leer |
| Wiedervorlage | 16 in der Zukunft, 845 überfällig (ältester Stand 09.05.2024) | ohne „Anruf erledigt“ und Rhythmus wird die Liste nie kleiner |
| Artikel | 698, davon 137 ohne Pfand, 0 mit Artikelnummer | |
| 7-%-Artikel | 4 (H-Milch) | F1 |

---

## 4. Dolibarr-Funktionen im Abgleich

Legende:
- **Übernehmen** passt zum Winklmeier-Ablauf und macht ihn sicherer oder
  schneller.
- **Option** ist sinnvoll, wenn Thomas den Bedarf bestätigt.
- **Nicht** widerspricht den Leitplanken.

### 4.1 Rechnung, Steuer, Geld

| # | Dolibarr (Datei) | Bei dir heute | Bewertung |
|---|---|---|---|
| D1 | Steuersatz je Artikel, Aufschlüsselung je Satz (`product.class.php` `$tva_tx`, `pdf_sponge`) | fest 19 % | **Übernehmen** (F1) |
| D2 | Zeilensummen gespeichert, Summe = Addition, Rundungsausgleich (`update_price`) | drei Rechenwege | **Übernehmen** (F2) |
| D3 | Rechnungs-, Liefer- und Fälligkeitsdatum getrennt (`datef`, `delivery_date`, `date_lim_reglement`) | nur Lieferdatum | **Übernehmen** (F3) |
| D4 | Zahlungsbedingungen als Tabelle: Tage, „Monatsende“, Verschiebung (`c_payment_term`, `calculate_date_lim_reglement`) | fest „Überweisung + 7 Tage“ im Code | **Übernehmen**: am Kunden wählbar, Standard 7 Tage |
| D5 | Zahlungsart als feste Liste, an jeder Zahlung gespeichert (`c_paiement`, `paiement.fk_paiement`) | Freitext am Kunden, Zahlung ohne Art | **Übernehmen**: Bar beim Fahrer, Überweisung, Lastschrift |
| D6 | Restbetrag ausbuchen mit Grund: Skonto, Bankgebühr, Forderungsausfall, Sonstiges (`commoninvoice.class.php` `CLOSECODE_*`, `setPaid($close_code)`) | Teilbezahlt bleibt für immer offen | **Übernehmen**: „Rest ausbuchen“ mit Grund und Notiz |
| D7 | Warnung bei Überzahlung | fehlt | **Übernehmen** (F6) |
| D8 | Zahlungserinnerung (`sendEmailsRemindersOnInvoiceDueDate`, Vorlage „Zahlungserinnerung für Rechnung %s“) | fehlt | **Übernehmen** als PDF-Brief „Zahlungserinnerung“; der Mail-Versand kommt später |
| D9 | GiroCode/EPC-QR unter der Bankverbindung, mit Restbetrag (`buildEPCQrCodeString`, `INVOICE_ADD_EPC_QR_CODE`) | fehlt | **Übernehmen** für Überweisungs-Kunden (kleiner Aufwand, weniger Zahlendreher) |
| D10 | SEPA-Lastschrift: Bankverbindung mit Mandat (RUM, Datum, FRST/RCUR) am Kunden, Sammellauf erzeugt pain.008-Datei, Rückläufer (`bonprelevement.class.php`, `companybankaccount.class.php`) | nur ein Fußtext | **Option, hoher Nutzen** (Roadmap-Pipeline Nr. 3). Hängt an E8 |
| D11 | Löschen nur, wenn letzte Nummer, keine Zahlung, nicht verschickt, nicht verbucht (`is_erasable`) | frei löschbar mit Hinweis (E1) | **Vorschlag zu E10** |
| D12 | Unveränderbares Protokoll: jeder Rechnungs-, Zahlungs- und Löschvorgang mit Hash an den vorigen gekettet (`blockedlog.class.php`) | Verlauf ist änderbar | **Option** (GoBD-Nachweis, klein umsetzbar) |
| D13 | Sammelrechnung: mehrere Bestellungen eines Kunden zu einer Rechnung (`commande/list.php` `createbills_onebythird`) | je Lieferung eine Rechnung | **Nur bei Bedarf** (E11) |
| D14 | Wiederkehrende Rechnungen mit Rhythmus, nächstem Datum, „pausiert“, Höchstzahl (`llx_facture_rec`) | ABO steht nur als Text | **Option** als *Abo-Bestellvorschlag* (keine automatische Rechnung), E12 |

### 4.2 Kunden und Tagesarbeit

| # | Dolibarr (Datei) | Bei dir heute | Bewertung |
|---|---|---|---|
| D15 | Kontaktprotokoll: Ereignis „Telefonat“ mit Datum, Ergebnis, erledigt (`actioncomm`, `AC_TEL`) | nur ein Datum „nächster Kontakt“, manuell | **Übernehmen**: Knopf „Anruf erledigt“ mit Ergebnis (bestellt / kein Bedarf / nicht erreicht). Nächster Kontakt = heute + Rhythmus bzw. morgen bei „nicht erreicht“. Eine neue Bestellung schiebt die Wiedervorlage automatisch |
| D16 | Kundennummer, automatisch nach Muster (`mod_codeclient_*`) | keine | **Übernehmen**: für Mandatsreferenz, DATEV-Debitor und Telefonsuche |
| D17 | Kunden zusammenführen: leere Felder ergänzen, Notizen anhängen, Belege umhängen, alten Kunden löschen, alles in einer Transaktion (`societe.class.php` `mergeCompany`) | Dubletten werden gemeldet, aber nicht aufgelöst | **Übernehmen**: 92/41 Adress- und 14/7 Mail-Gruppen warten |
| D18 | Getrennte Adressfelder, Rechnungs- und Lieferkontakt je Beleg (`BILLING`/`SHIPPING`) | ein Textfeld | **Übernehmen** (Felder); Rechnungsempfänger: E9 |
| D19 | Dateien an jedes Objekt anhängen („Verknüpfte Dateien“) | nur erzeugte Dateien | **Option**: unterschriebenen Lieferschein einscannen und an den Rücklauf hängen (Ablieferungsnachweis) |

### 4.3 Druck, Listen, Auswertung

| # | Dolibarr (Datei) | Bei dir heute | Bewertung |
|---|---|---|---|
| D20 | Markierte Belege zu **einem** PDF zusammenfügen (`actions_massactions.inc.php` `builddoc`, `importPage`) | jeder Lieferschein einzeln | **Übernehmen** als *eine* gezielte Aktion „Lieferscheine von heute drucken“, keine allgemeinen Massenaktionen. Dazu die **Ladeliste** (Summe je Artikel), Roadmap-Pipeline Nr. 1 und 2 |
| D21 | Lieferschein-Vorlage mit „Name und Unterschrift“, bestellt/geliefert getrennt (`pdf_merou`) | Kopie der Rechnung | **Übernehmen**: Unterschriftsfeld, leere Spalten „geliefert / Leergut zurück“ zum Ausfüllen durch den Fahrer, keine Steuerzeile (F12). Passt genau zum Rücklauf |
| D22 | Statistik je Monat/Jahr, je Kunde, je Artikel (`product/stats/facture.php`, `compta/facture/stats`) | keine (Zielbild „Auswertung“ offen) | **Übernehmen**: Umsatz je Monat, Top-Kunden, Mengen je Artikel, als Excel exportierbar. Braucht den Artikelbezug an Belegzeilen (F12) |
| D23 | Frei einstellbarer CSV-Export, Buchhaltungsexporte (`accountancyexport.class.php`; **kein** DATEV-Format im Kern) | CSV nur für offene Posten, Tagesliste, Kontakte | **Übernehmen** klein: „Rechnungsausgangsbuch“ je Monat (Nummer, Datum, Kunde, Netto/Steuer je Satz, Brutto, Gutschriften) für das Steuerbüro |

### 4.4 Betrieb

| # | Dolibarr (Datei) | Bei dir heute | Bewertung |
|---|---|---|---|
| D24 | Protokoll `dol_syslog`, verständliche Fehlermeldungen (`setEventMessages`) | keins (F7, F9) | **Übernehmen** |
| D25 | Sichern, Dokumente-ZIP, Wiederherstellen (`admin/tools/*`) | 30 Startkopien, keine Wiederherstellung (F10) | **Übernehmen** |
| D26 | Mehrbenutzer über Webserver | Einzelplatz | Doppelstart-Sperre jetzt (F8); NAS/Mehrplatz bleibt „später“ (Zielbild) |

### 4.5 Bewusst **nicht** übernehmen (Leitplanken)

- Kundenpreise und Preisstufen (`productcustomerprice`, `PRODUIT_MULTIPRICES`).
  Es bleibt beim zentralen Preis und dem Sonderpreis je Zeile
  (`price_is_override`).
- Entwurf/Freigabe, starre Nummernkreise, Rechteverwaltung, Lager, Angebote,
  Projekte, Mehrwährung, Online-Zahlung, Buchhaltungsmodul.
- Allgemeine Massenaktionen in jeder Liste. Nur die eine gezielte
  Druckaktion aus D20.
- E-Mail-Versand aus dem Programm bleibt laut Zielbild „später“. D8 und D20
  sind so geschnitten, dass er sich später einfach anhängen lässt.
- E-Rechnung: Dolibarr hat sie im Kern **nicht** (nur über Zusatzmodule).
  Hier ist dein Programm weiter. F2 und F11 machen es nur korrekt.

---

## 5. Entscheidungen von Thomas

| ID | Frage | Empfehlung |
|---|---|---|
| E5 | Wird H-Milch (7 %) an Lieferkunden berechnet? | Ja: Steuersatz je Artikel (F1). Wenn nein: die vier Artikel deaktivieren, und der Satz bleibt bis auf Weiteres fest |
| E6 | Rechnungsdatum = Tag der Erstellung (änderbar) statt Lieferdatum? | Ja, mit beiden Daten auf der Rechnung (F3) |
| E7 | Steuerzeile vom Lieferschein entfernen? | Ja, nach kurzer Rückfrage beim Steuerbüro (F12) |
| E8 | Wie werden Lastschriften heute eingezogen (Bankprogramm, Excel, Steuerbüro)? Liegen Mandate mit Referenz und Datum vor? | Wenn ja: SEPA-Datei aus den offenen Posten (D10) spart den Banklauf |
| E9 | Gibt es abweichende Rechnungsempfänger (Verein, Schule, Hausverwaltung, Kassier)? 92 Kunden teilen 41 Adressen | Bei Ja: Feld „Rechnungsanschrift“ am Kunden; bei Nein: Dubletten über D17 zusammenführen |
| E10 | Rechnung löschen: Dolibarr-Regel „nur die zuletzt vergebene Rechnung, ohne Zahlung“ statt freiem Löschen (Änderung zu E1)? | Ja. Alles andere läuft über Stornieren |
| E11 | Gibt es Monats- bzw. Sammelrechnungen für mehrere Lieferungen? | Nur bauen, wenn ja (D13) |
| E12 | Sollen ABO-Kunden automatisch einen Bestellvorschlag zur Wiedervorlage bekommen? | Ja, als Vorschlag ohne Automatik (D14) |
| E13 | Verlangen öffentliche Kunden (Schulen, Kommune) eine XRechnung mit Leitweg-ID? | Abfragen; das Feld wird ohnehin vorgesehen (F11) |

---

## 6. Umsetzungsplan (für Sonnet 5.5 / Haiku 5.5)

Arbeitsweise wie in `umsetzungsplan-fertigstellung-2026-10.md` Abschnitt 0:

- Eine Aufgabe je Sitzung.
- Zuerst ein Test, der den Fehler oder die Lücke zeigt.
- Dann die Änderung, dann die volle Suite:
  `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -o faulthandler_timeout=60`.
- Nach jeder Phase das Screenshot-Skript laufen lassen und FORTSCHRITT.md
  ergänzen.
- An der Phasengrenze für Thomas' Abnahme anhalten.
- Schemaänderungen nur als neue nummerierte Migration in `migrations.py`.

Modell: **S** = Sonnet, **H** = Haiku. Größe: **S/M/L**.

### Phase R0 – Fehler beheben (ohne Ablaufänderung, ohne Entscheidung)

- [ ] **R0.1 Import: Telefon, Rechnungs-Mail, ABO** – S – H
  - Dateien: `services/master_data_import_service.py`, Test
    `tests/test_master_data_import_service.py`.
  - „Festnetz“ und „Handy“ nach `phone` übernehmen, beide mit „ / “
    getrennt, wenn beide gefüllt sind. „e-mail (Re Versand)“ nach
    `invoice_email`.
  - Spaltenköpfe überall ohne Randleerzeichen abfragen (`"ABO"`,
    `"Nachmittag"`).
  - Abnahme: Test mit dem echten Kopfzeilenaufbau aus Abschnitt 2 (F4)
    füllt alle Felder.
- [ ] **R0.2 Warnung „Offene Rechnungen“** – S – H
  - Datei: `services/report_service.py` (`get_customer_invoice_warning`
    bekommt die `customer_id`), Aufrufer in `ui/customer_folder_panel.py`.
  - Abnahme: Das Prüfskript-Szenario aus F5 ergibt „1 offen, 10,00 €“,
    auch nach dem Umbenennen.
- [ ] **R0.3 Überzahlung nachfragen** – S – H
  - Dateien: `services/report_service.py` (Restbetrag zurückgeben),
    `ui/invoice_dialogs.py` (Rückfrage).
  - Abnahme: Test für den Dienst plus Dialog-Test mit gepatchter Rückfrage.
- [ ] **R0.4 Fehlerprotokoll und globaler Fehlerfänger** – M – S
  - Neue Datei `services/log_service.py` (rotierende Datei unter
    `data/logs`). `app.py` setzt `sys.excepthook` und zeigt eine
    verständliche Meldung.
  - Abnahme: Test löst eine Ausnahme in einem Slot aus. Danach existiert
    der Protokolleintrag, und die Meldung wurde gezeigt (gepatcht).
- [ ] **R0.5 Doppelstart-Sperre** – S – S
  - `app.py`: `QLockFile` im Datenordner.
  - Abnahme: Ein zweiter Start mit derselben Basis gibt eine Meldung aus
    und beendet sich.
- [ ] **R0.6 Gesperrte Datei verständlich melden** – S – H
  - `services/document_service.py` wandelt `PermissionError` in einen
    deutschen Satz mit Dateinamen um.
  - Abnahme: Test mit gepatchtem `os.replace`, das `PermissionError`
    wirft.
- [ ] **R0.7 E-Rechnung = PDF** – M – S
  - Zahlungsart je Kunde: Lastschrift ergibt Code 59 und den passenden
    Text, Überweisung bleibt Code 58.
  - Rechnungsdatum gleich dem PDF-Datum.
  - Abnahme: Ein Test liest XML und PDF-Text derselben Rechnung und
    vergleicht Datum, Zahlungsart, Netto und Steuer.
- [ ] **R0.8 Ein Rechenweg mit Rundungsausgleich** – M – S
  - `kern/regeln/beleg.py` liefert Netto/Steuer je Zeile und je Satz. Der
    Rundungsrest geht auf die letzte Zeile des Satzes, so dass die
    Satzsumme `round(Brutto/(1+Satz))` entspricht.
  - `pdf_service.py` und `e_invoice_service.py` rechnen nicht mehr selbst.
  - Abnahme:
    - Die Golden-Werte von Metzgerei Karl bleiben unverändert.
    - Die Simulation aus F2 ergibt 0 Abweichungen.
    - Der EN16931-Validator-Test bleibt grün.

### Phase R1 – Rechnung rechtssicher (nach E5, E6, E7; zusammen mit Q0)

- [ ] **R1.1 Steuersatz am Artikel** (E5) – M – S
  - Migration: `products.vat_rate_percent` mit Standard 19. Der Import
    erkennt „7%“ im Namen als Vorschlag und legt dafür einen Prüfpunkt an.
  - Artikelkarte und Formular zeigen den Satz.
  - Bestellzeilen übernehmen ihn. Pfand folgt dem Satz der Ware, die
    Pfand-Rückgabe ohne Artikel nimmt 19 %.
  - PDF und Karte zeigen die Aufschlüsselung je Satz.
  - Abnahme: Golden-Test mit einer Rechnung aus 19 % und 7 %.
- [ ] **R1.2 Rechnungsdatum** (E6) – M – S
  - Migration `documents.document_date`; für Altbelege gleich dem
    Lieferdatum.
  - Feld im Erstellen-Dialog, vorbelegt mit heute.
  - Fälligkeit ab Rechnungsdatum.
  - PDF zeigt „Rechnungsdatum“ und „Lieferdatum“ (deckt Q0
    „Lieferdatum“ ab).
- [ ] **R1.3 Zahlungsbedingung am Kunden** – S – H
  - Feld „Zahlungsziel (Tage)“, Standard 7. Die Konstante
    `UEBERWEISUNG_ZAHLUNGSZIEL_TAGE` wird Standardwert statt fester Regel.
- [ ] **R1.4 Lieferschein ohne Steuerzeile, mit Unterschrift und
  Rücklauf-Spalten** (E7) – M – S
  - `pdf_service.py`: Für den Typ Lieferschein eigene Fußzeile („Ware
    erhalten: Datum / Unterschrift“) und leere Spalten „geliefert“ und
    „Leergut zurück“.
- [ ] **R1.5 SEPA-Vorabankündigung** – S – H
  - Firmendaten bekommen ein Feld „Gläubiger-ID“.
  - Der SEPA-Fußtext nennt Einzugsdatum, Betrag und Gläubiger-ID, die
    Mandatsreferenz sobald vorhanden (R2.1).

### Phase R2 – Kundenstamm (nach E9)

- [ ] **R2.1 Kundennummer, Rhythmus, Priorität, Telefon sichtbar** – M – S
  - Migration mit den Feldern und einer automatischen Kundennummer nach
    Muster `K-00001`, frei überschreibbar wie bei den Belegnummern.
  - Rhythmus und Priorität kommen aus dem Import (R0.1 erweitern).
- [ ] **R2.2 Getrennte Adressfelder, Leitweg-ID** – M – S
  - Die Migration zerlegt Adressen nach dem Muster „…, PLZ Ort“; der Rest
    wird Prüfpunkt.
  - Die E-Rechnung füllt PLZ und Ort, mit Leitweg-ID als Käuferreferenz
    (BT-10).
- [ ] **R2.3 Zahlart als feste Auswahl** – S – H
  - Lastschrift, Überweisung, Bar. Die Migration ordnet vorhandene Texte
    zu; Unklares wird Prüfpunkt.
- [ ] **R2.4 Kunden zusammenführen** – M – S
  - Aus der Prüfliste bzw. der Kundenkarte: Zielkunde wählen, Vorschau der
    übernommenen Felder, dann Bestellungen, Belege, Sortiment und
    Wiedervorlage umhängen. Den alten Kunden archivieren statt löschen
    (Leitplanke).
- [ ] **R2.5 Artikelbezug an Belegzeilen** – S – S
  - Migration `document_lines.product_id`. Neue Belege setzen ihn,
    Altbelege bleiben leer.

### Phase R3 – Tagesarbeit

- [ ] **R3.1 „Anruf erledigt“ mit Kontaktprotokoll** – M – S
  - Neue Tabelle `customer_contacts` (Datum, Ergebnis, Notiz).
  - Knopf auf der Übersicht („Heute anrufen“) und auf der Kundenkarte.
  - Nächster Kontakt nach Ergebnis und Rhythmus. Das Speichern einer
    Bestellung setzt „nächster Kontakt = Lieferdatum + Rhythmus“.
  - Der Verlauf erscheint auf der Kundenkarte.
- [ ] **R3.2 Lieferscheine des Tages in einem PDF und Ladeliste** – M – S
  - Auf der Liste „Lieferscheine“ und der Übersicht: „Heute drucken“.
    Das fügt die PDFs des Tages zusammen (pypdf) und erzeugt dazu eine
    Ladeliste: Summe je Artikel, Stopps in Lieferreihenfolge, Zeitfenster.
- [ ] **R3.3 Abo-Bestellvorschlag** (E12) – M – S
  - Am Kunden „Abo“ mit Artikeln, Mengen und Rhythmus.
  - Wird es fällig, erscheint ein Vorschlag auf der Übersicht. „Übernehmen“
    öffnet eine vorbefüllte Bestellung. Keine automatische Rechnung.

### Phase R4 – Geld

- [ ] **R4.1 Zahlungsart je Zahlung, Rest ausbuchen** – M – S
  - Zahlung bekommt eine Art (Bar/Überweisung/Lastschrift).
  - „Rest ausbuchen“ mit Grund (Skonto, Bankgebühr, Forderungsausfall,
    Sonstiges) und Notiz. Neuer Status „ausgebucht“ mit Grund in Karte und
    Verlauf.
- [ ] **R4.2 Zahlungserinnerung als PDF** – M – S
  - Auf der Rechnungskarte bei überfälligen Rechnungen: „Zahlungserinnerung
    erstellen“. Ein PDF im Kundenordner, mit Eintrag im Verlauf.
- [ ] **R4.3 GiroCode auf Überweisungs-Rechnungen** – S – S
  - EPC-QR (BCD/002/1/SCT, BIC, Name, IBAN, Betrag, Verwendungszweck =
    Rechnungsnummer) unter dem Fußtext. Nur bei Überweisung und Restbetrag
    größer 0.
- [ ] **R4.4 SEPA-Lastschriftdatei** (E8) – L – S
  - Am Kunden: IBAN, BIC, Mandatsreferenz (vorbelegt aus der
    Kundennummer), Mandatsdatum, Erst- oder Folgelastschrift.
  - Unter „Rechnungen“: „Lastschriften einziehen“. Auswahl der offenen
    Lastschrift-Posten, Einzugsdatum, Datei pain.008.001.08.
  - Danach sind die Posten „eingereicht“, und „Zahlung erhalten“ bucht sie
    gesammelt.
  - Abnahme: Schema-Validierung der Datei im Test.

### Phase R5 – Sicherheit und Nachweis

- [ ] **R5.1 Sicherung nach Tagen, Sichern und Zurückholen** – M – S
  - Siehe F10.
  - Abnahme: Test sichert, verändert, holt zurück und prüft. Vor dem
    Zurückholen entsteht automatisch eine Sicherung des aktuellen Stands.
- [ ] **R5.2 Fremdschlüssel und Integritätsprüfung** – S – S
  - Verwaiste Zeilen werden vorher als Prüfpunkt gemeldet.
- [ ] **R5.3 Löschregel nach Dolibarr** (E10) – S – H
  - Nur die zuletzt vergebene Rechnung, ohne Zahlung. Sonst Knopf gesperrt
    mit Grund „Bitte stornieren“.
- [ ] **R5.4 Unveränderbares Protokoll** (optional) – M – S
  - Tabelle `audit_chain`: Ereignis, Beleg, Betrag, Zeit, Hash (SHA-256
    über die Daten plus den vorigen Hash).
  - Erfasst Rechnung, Gutschrift, Zahlung, Ausbuchung und Löschung.
  - „Kette prüfen“ unter Verwaltung → Datenbank.

### Phase R6 – Auswertung und Export

- [ ] **R6.1 Auswertungen** – M – S
  - Umsatz je Monat (netto/brutto, Gutschriften abgezogen), Top-Kunden,
    Mengen je Artikel, Stopps je Tag.
  - Excel-Export. Liste in Verwaltung oder Übersicht.
- [ ] **R6.2 Rechnungsausgangsbuch je Monat (CSV/Excel)** – S – H
  - Für das Steuerbüro: Nummer, Rechnungsdatum, Lieferdatum, Kunde,
    Kundennummer, Netto und Steuer je Satz, Brutto, Zahlart, Status.

**Reihenfolge-Empfehlung:**

1. R0 sofort; es braucht keine Entscheidung.
2. Danach R1 zusammen mit Q0. Beides betrifft die Rechnung, die an die
   Kunden geht.
3. Dann R2.1 und R3.1, die den Arbeitstag am meisten verändern
   (Anrufliste).
4. R4.4 (SEPA) erst nach E8.

---

## 7. Gelesene Dolibarr-Dateien (Version 24.0.2)

- `core/class/commonobject.class.php`: `update_price`, Rundungsausgleich
- `core/lib/price.lib.php`: `calcul_price_total`
- `core/class/commoninvoice.class.php`:
  - `is_erasable`, `CLOSECODE_*`, `getRemainToPay`
  - `calculate_date_lim_reglement`, `buildEPCQrCodeString`
- `compta/facture/class/facture.class.php`:
  - Typen, Status, `setPaid`, `setCanceled`, `validate`
  - `sendEmailsRemindersOnInvoiceDueDate`
- `compta/facture/class/facture-rec.class.php`, `install/mysql/tables/llx_facture_rec.sql`:
  wiederkehrende Rechnungen
- `core/modules/facture/doc/pdf_sponge.modules.php`: Zahlungsart, Lastschrift-Konto,
  EPC-QR, Kundennummer, Fälligkeit, Leistungsdatum
- `core/modules/expedition/doc/pdf_espadon|rouget|merou.modules.php`:
  Lieferschein-Layouts, Unterschrift, keine Steuerzeile
- `compta/prelevement/class/bonprelevement.class.php`: pain.008/pain.001,
  FRST/RCUR, MndtId, CdtrSchmeId
- `societe/class/companybankaccount.class.php`, `install/mysql/tables/llx_societe_rib.sql`:
  RUM, Mandatsdatum, FRST/RCUR
- `societe/class/societe.class.php`: `mergeCompany`, `verify`, Kundennummer
- `core/modules/societe/mod_codeclient_*.php`: Kundennummern-Muster
- `product/class/product.class.php`: `$tva_tx`, `getSellPrice`
- `product/class/productcustomerprice.class.php`: Kundenpreise (bewusst nicht)
- `core/actions_massactions.inc.php`: `builddoc` (PDF zusammenfügen), Mail-Massenversand
- `commande/list.php`: `createbills_onebythird` (Sammelrechnung)
- `blockedlog/class/blockedlog.class.php`, `blockedlog/README.md`: Hash-Kette
- `comm/action/class/actioncomm.class.php`: Ereignisse/Telefonate
- `accountancy/class/accountancyexport.class.php`: Exportformate (kein DATEV)
- `admin/tools/dolibarr_export.php`, `dolibarr_import.php`, `export_files.php`: Sicherung
- `langs/de_DE/bills.lang`: deutsche Begriffe (Zahlungserinnerung, Lastschrift,
  Überzahlung)
