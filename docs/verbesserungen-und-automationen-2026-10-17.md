# Verbesserungen und Automationen (Stand 2026-10-17)

Frage von Thomas: Was kann man noch verbessern – und vor allem, wo können
Automationen helfen?

> **Stand der Umsetzung (2026-10-17):** Die Automationen aus den Abschnitten 2
> und 3 sind umgesetzt, ausser 3.7 (SEPA-Datei, Mandate fehlen) und 2.6
> (Prozessleiste, Verlauf und Kennzahl-Knöpfe sind keine Automationen).
> Offene Fragen aus Abschnitt 7 sind mit Standardwerten gelöst, die unter
> Verwaltung → Einstellungen bzw. Datenpflege änderbar sind: 6 Träger,
> 40 Anrufe/Tag, Erinnerung nach 14 und weiteren 14 Tagen, Pfandstufen
> 1,50/3,10/4,50 € bis zur eigenen Auswahl. Die Wiedervorlagen werden mit
> der neuen Lieferkunden-Liste per Import aktualisiert.

## Grundlage

- **Bedienbarkeits-Test vom 17.10.2026** (`docs/bedienbarkeit-test-2026-10-17.md`),
  besonders die offenen Punkte C1–C5.
- **Frühere Berichte im Projekt:**
  - Automationen-Roadmap vom Juli (`docs/automationen-roadmap.md`)
  - Gesamtprüfung mit Dolibarr-Abgleich, D1–D26 und E5–E13
    (`docs/gesamtpruefung-dolibarr-2026-10-11.md`)
  - Odoo-Abgleich, O1–O15 (`docs/odoo-abgleich-2026-10-11.md`)
  - Branchenvergleich IT-tour, Deloma, GESOFT
    (`docs/branchenvergleich-it-tour-deloma-2026-07.md`)
  - Zielbild (`docs/zielbild.md`)
- **Neu geprüft:**
  - **Programmcode:** Welche Prüfungen gibt es schon, und welche davon werden
    tatsächlich angezeigt?
  - **Lieferkunden-Liste:** nur Zählungen, keine Namen.
  - **Dolibarr-Quellcode:** die fest eingebauten zeitgesteuerten Aufgaben.
  - **Odoo-Dokumentation:** Bankabgleich.
  - **Volksbank:** Exportformate im Online-Banking.

## Grundsatz für jede Automation

Aus der Roadmap vom Juli, gilt weiter: **Das Programm bereitet vor und schlägt
vor – entschieden wird mit einem bewussten Klick.** Belege, Zahlungen und Preise
ändern sich nie unbemerkt. Auch Odoo rät beim Bankabgleich ausdrücklich davon ab,
Zuordnungen ohne Bestätigung zu buchen.

---

## 1. Kurzfassung – die sechs Punkte mit dem größten Nutzen

| # | Was | Nutzen | Aufwand | Entscheidung nötig? |
|---|-----|--------|---------|---------------------|
| 1 | **Vorhandene Prüfungen sichtbar machen** – sechs fertige Automatiken laufen heute ins Leere | Fehler fallen auf, bevor sie Arbeit machen | klein | nein |
| 2 | **Start-Aufräumen vor dem Echtbetrieb** – Wiedervorlagen neu verteilen, 140 „meldet sich“-Kunden erkennen, Zahlart und Pfandstufen füllen | Ohne das bleibt die Anrufliste falsch und jede Rechnung ohne Zahlungshinweis | mittel | ja (Variante wählen) |
| 3 | **Morgen-Anrufliste mit fertigem Bestellvorschlag** (Rhythmus und Abo) | Anruf → ein Klick → Bestellung steht | mittel | kurz |
| 4 | **Kontoauszug einlesen, Zahlungen zuordnen** | statt jede Zahlung einzeln zu suchen: Liste prüfen, „übernehmen“ | mittel | ja |
| 5 | **Rückläufe gesammelt abrechnen** + **Lieferpauschale automatisch** | die meisten Lieferscheine kommen unverändert zurück → viele Rechnungen in einem Lauf | mittel | kurz |
| 6 | **Zahlungserinnerung vorbereiten** und **Monatsabschluss-Assistent** | Mahnen und Monatsende ohne Zusammensuchen | klein–mittel | ja (Fristen, Text) |

---

## 2. Sofort, ohne Entscheidung

### 2.1 Vorhandene Prüfungen sichtbar machen  · Aufwand klein

Im Juli wurden Prüfautomatiken gebaut (`services/automation_service.py`), die
seit dem Umbau der Oberfläche **nirgends mehr angezeigt werden**:

| Fertige Funktion | Was sie findet | Heute sichtbar? |
|------------------|----------------|-----------------|
| `list_work_cockpit_items` | offene Prüfpunkte, fehlende Kundenordner, nicht zugeordnete Kundenartikel, Belegfolge, Preisabweichungen | nein |
| `list_document_sequence_issues` | Lieferschein ohne Rechnung, doppelte Belege, fehlende Dateien | nein |
| `list_customer_price_deviations` | Kundenpreis weicht vom Artikelstamm ab | nein |
| `list_month_end_checks` | überfällige Posten, fehlende PDFs, fehlende DATEV-Kopie | nein |
| `find_duplicate_risks` | ähnliche Kunden, Artikel, schon benutzte Nummern | nein (z. B. kein Hinweis beim Anlegen von „Gasthaus Zur Linde“) |
| `suggest_typical_order_lines` | typische Mengen der letzten Bestellungen | nein |

**Vorschlag:**
- Auf der Übersicht ein Kasten **„Heute zu klären (n)“** mit den wichtigsten
  Punkten; ein Klick öffnet den betroffenen Kunden oder Beleg.
- Beim Anlegen eines Kunden oder Artikels erscheint die Dublettenwarnung
  („Es gibt schon ‚Gasthof zur Linde‘ in Zolling – trotzdem anlegen?“).

### 2.2 Datenpflege-Liste „Was fehlt noch?“  · Aufwand klein

Eine Liste unter Verwaltung, die Lücken zählt und Kunde für Kunde abarbeiten
lässt:

- Zahlart fehlt: **861 Kunden**.
- PLZ/Ort nicht erkennbar (wichtig für die E-Rechnung).
- Name doppelt in der Lieferkunden-Liste: **3 Kunden**; in der Artikelliste
  **5 Artikel**.
- Artikel ohne Pfand: **137**.

Mit jedem gespeicherten Kunden wird die Liste kürzer. So sieht man, wann die
Daten „fertig“ sind.

### 2.3 Sicherung: Erinnerung und automatische Zweitkopie  · Aufwand klein

- **Erinnerung:** Liegt die letzte Sicherung von Hand länger als 7 Tage
  zurück, erscheint auf der Übersicht ein Hinweis mit Knopf „Jetzt sichern“.
- **Zweitkopie (Option):** Ist in den Einstellungen ein zweites Laufwerk
  eingetragen (NAS, USB), legt das Programm beim Beenden zusätzlich eine
  ZIP-Sicherung dort ab.
- **Vorbild Dolibarr:** Dolibarr hat dafür eine fest eingebaute wöchentliche
  Aufgabe („MakeLocalDatabaseDump“).

### 2.4 Ladeliste nach Tour sortieren  · Aufwand klein

Die Stopps stehen heute nach Zeitfenster und Name. Innerhalb eines Zeitfensters
nach **PLZ und Ort** sortieren: Die 861 Kunden verteilen sich auf nur 44
Postleitzahlen, die Reihenfolge wird damit fast von selbst zur Tour. Keine
Routenberechnung, nur eine sinnvolle Sortierung.

### 2.5 Tagesabschluss-Ansicht  · Aufwand klein

**Herkunft:** Branchenvergleich, Pipeline Nr. 2 (beschlossen).

- Alle Lieferscheine eines Tages mit den Spalten zurück / abgerechnet /
  bezahlt; was fehlt, ist rot.
- Abends ein Blick genügt: Ist alles vom Tag erledigt?

### 2.6 Kleinere Verbesserungen aus den Abgleichen (noch offen)

- **Prozessleiste auf der Bestellkarte** „Bestellung → Lieferschein → Rücklauf
  → Rechnung → Bezahlt“ (Odoo O8). Man sieht sofort, wo eine Bestellung steht.
- **Verlauf an Bestellungen** (Odoo O7): Änderungen von Lieferdatum, Mengen
  und Status werden mitgeschrieben.
- **Kennzahl-Knöpfe auf der Kundenkarte** (Odoo O9): „3 Bestellungen“,
  „Offen 120 €“, „Umsatz 12 Monate“, jeweils mit Sprung in die Liste.
- **Getrennte Adressfelder** Straße / PLZ / Ort (Dolibarr D18, F11). Wichtig
  für E-Rechnung und Sortierung.

---

## 3. Automationen mit großem Nutzen (kurze Entscheidung nötig)

### 3.1 Start-Aufräumen vor dem Echtbetrieb  · Aufwand mittel

Ein einmaliger Assistent, der die Daten für den ersten echten Arbeitstag
fertig macht. Alles erscheint als Vorschau und wird erst nach Bestätigung
übernommen.

**a) Wiedervorlagen (Befund C1)**

- **Lage:** Die Lieferkunden-Liste ist ein **Stand vom 1. Juli 2026**. Die
  letzte Lieferung darin ist vom 01.07., 548 „nächste Kontakte“ liegen im
  Juni und Juli. Deshalb sind 845 Wiedervorlagen überfällig.
- **Ursache:** Die Liste wurde seit Juli nicht mehr ins Programm übernommen.
  Die Kunden selbst wurden nicht vergessen.
- **Varianten:**
  1. **Aktuelle Liste noch einmal importieren** (beste Lösung, wenn die Excel
     seit Juli weitergeführt wurde). Der Import übernimmt schon heute „das
     spätere Datum gewinnt“.
  2. **Automatisch neu verteilen:** Jeder überfällige Kunde bekommt einen
     Termin ab Montag, gestaffelt nach Rhythmus. Pro Bürotag höchstens
     *n* Anrufe (Vorschlag 40), Priorität 1 zuerst.
  3. **Eigene Liste „Überfällig (845)“** neben „Heute anrufen“, wird nach und
     nach abgearbeitet.
- Ab dem Echtbetrieb hält das Programm die Wiedervorlagen selbst aktuell: Jede
  Bestellung setzt „Lieferung + Rhythmus“, jeder Anruf „heute + Rhythmus“.

**b) „Meldet sich selbst“**

- **Lage:** Laut Zielbild sollen Kunden, die sich selbst melden, nicht auf der
  Anrufliste stehen. In den Bemerkungen steht bei **140 Kunden** „meldet sich“.
  Ein Merkmal dafür gibt es noch nicht.
- **Vorschlag:**
  - Häkchen „meldet sich selbst“ am Kunden.
  - Der Assistent schlägt es für die 140 vor, eine Bestätigung genügt.
  - Diese Kunden fallen aus der Anrufliste; ihre Wiedervorlage dient nur noch
    als Erinnerung („seit 10 Wochen nichts bestellt“).

**c) Bemerkungen aufteilen**

- **Lage:** Die Bemerkungen landen heute komplett im Feld „Lieferhinweise“.
  Darunter sind echte Lieferhinweise („Garage“, „Hinterhof“, „Rückgebäude“),
  aber auch interne Notizen („meldet sich“, „in Rente“).
- **Vorschlag:** Der Assistent sortiert vor, z. B. „meldet sich …“ in die
  internen Notizen. Ein Klick bestätigt. Danach kann der Lieferhinweis
  bedenkenlos auf den Lieferschein.

**d) Zahlart (Befund C2)**

- **Lage:** Laut Projektregel ist die Kunden-Excel im Kundenordner die
  Quelle für die Zahlart. Das Onboarding liest dort schon heute Fußtext,
  „Lastschrift“ und „Überweisung“.
- **Vorschlag:**
  - Ein Durchlauf über die echten Kundenordner schlägt je Kunde die Zahlart
    vor; die Bestätigung geht gesammelt.
  - Wo keine Datei existiert, bleibt der Kunde auf der Datenpflege-Liste.
- **Voraussetzung:** der echte Kundenordner auf dem Windows-Rechner (ohnehin
  offener Punkt „Importlauf mit echtem Kundenordner“).

**e) Pfandstufen (Befund C3)**

- **Lage:** Die Auswahl kennt nur 1,50 / 3,10 / 4,50 €. Im Artikelstamm kommen
  vor:

  | Pfand | Artikel |
  |-------|---------|
  | 3,10 € | 209 |
  | 3,30 € | 102 |
  | 2,40 € | 55 |
  | 4,50 € | 53 |
  | 3,42 € | 36 |
  | 5,10 € | 24 |
  | 2,30 € | 18 |
  | 30,00 € (Fass) | 17 |
  | … | |

- **Vorschlag:** Der Assistent zeigt diese Liste, Thomas hakt die echten
  Stufen einmal ab. Ungewöhnliche Werte wie 3,42 € (vermutlich Kiste +
  Flaschen) landen in der Prüfliste. Das ist Punkt 3 der Roadmap vom Juli.

### 3.2 Morgen-Anrufliste mit fertigem Bestellvorschlag  · Aufwand mittel

**Herkunft:** Dolibarr D14 (wiederkehrende Rechnungen), Entscheidung E12,
Odoo O1, Deloma (Nachbestellung, Abo).

- **Neben jedem Kunden auf „Heute anrufen“** ein Knopf **„Bestellung
  vorbereitet“**: Die letzten Mengen und der aktuelle Preis stehen schon drin.
  Beim Anruf nur Abweichungen ändern und speichern. „Anruf erledigt“ wird
  dabei automatisch mit „bestellt“ eingetragen.
- **Abo-Kunden:** 7 Kunden haben einen Abo-Text (z. B. „alle 2 Wochen
  4 Adelh. Sanft“).
  - Abo als Artikel, Menge und Abstand erfassen.
  - Am Fälligkeitstag legt das Programm die Bestellung als **Entwurf** an, der
    morgens auf der Übersicht steht („2 Abo-Bestellungen bestätigen“).
- **Vorbild Dolibarr:** Dort erzeugt eine tägliche Aufgabe
  („RecurringInvoicesJob“) sogar fertige Rechnungen. Das übernehmen wir
  bewusst **nicht**: Es entsteht nur ein Bestellentwurf, keine Rechnung.

### 3.3 Kontoauszug einlesen, Zahlungen zuordnen  · Aufwand mittel

- **Heute:** Jede Zahlung wird einzeln gesucht und eingetragen
  (Rechnungen → Rechnung öffnen → Zahlung erfassen).
- **Vorschlag:**
  1. Im Online-Banking die Umsätze als CSV speichern. Volksbanken bieten
     standardmäßig PDF, CSV und MT940 an; CAMT nur nach Freischaltung.
  2. Im Programm „Kontoauszug einlesen“ wählen.
  3. Das Programm sucht in jedem Zahlungseingang die **Rechnungsnummer im
     Verwendungszweck** und vergleicht den **Betrag** mit dem offenen Rest.
- **Ergebnisliste:**
  - „RE-20261017-1 · 53,80 € · passt“ ✔
  - „RE-… · 52,73 € · 2 % weniger → Rest als Skonto ausbuchen?“
  - „Kein Treffer: Müller, 120,00 € → Kunde wählen“
- **Übernehmen:** Ein Klick auf „Ausgewählte übernehmen“ trägt alle Zahlungen
  mit Datum und Zahlungsart ein. Nichts wird ohne diesen Klick gebucht.
- **Vorbild Odoo:** Die Bankabgleich-Regeln suchen die Rechnungsnummer im
  Buchungstext und erlauben eine Toleranz bei Unterzahlung. Odoo rät davon ab,
  ohne Bestätigung zu buchen.
- **Zusammenspiel mit dem GiroCode:** Der Code füllt die Rechnungsnummer im
  Verwendungszweck vor. Damit steigt die Trefferquote.
- **Abgrenzung:** Der Odoo-Abgleich hatte „Bankabgleich“ als Teil der
  Buchhaltung ausgeschlossen. Dieser Vorschlag ist bewusst schmal: nur
  Zahlungseingänge zu offenen Rechnungen. Kein Kontenrahmen, DATEV bleibt
  das Archiv.

### 3.4 Rückläufe gesammelt abrechnen + Lieferpauschale automatisch  · Aufwand mittel

**a) Lieferpauschale automatisch** (Branchenvergleich Nr. 4 und Zielbild,
beschlossen, noch nicht gebaut)

- Unter 6 Trägern ist der Haken „Lieferpauschale 3,90 €“ von selbst gesetzt,
  ab 6 Trägern aus.
- Der Wert ist sichtbar und überschreibbar.
- **Offen:** Was zählt als „Träger“ – jede Kiste mit Pfand? Zählen Fässer
  mit?

**b) Rücklauf „wie geliefert“**

- Der häufigste Fall: Der Lieferschein kommt **unverändert** zurück.
- In der Lieferscheinliste die zurückgekommenen Lieferscheine markieren →
  **„Wie geliefert abrechnen“**.
- Vorschau aller Rechnungen mit Kunde, Nummer und Summe; ein Klick erstellt
  alle (Roadmap Punkt 8).
- Lieferscheine mit Abweichungen werden wie heute einzeln abgerechnet.

### 3.5 Zahlungserinnerung vorbereiten  · Aufwand klein–mittel

**Herkunft:** Dolibarr D8, fest eingebaute Aufgabe
„SendEmailsRemindersOnInvoiceDueDate“: *n* Tage vor oder nach Fälligkeit,
wählbar je Zahlungsart, mit Textvorlage.

- Morgens auf der Übersicht: **„3 Rechnungen seit 14 Tagen überfällig“** →
  „Erinnerungen drucken“.
- Es entsteht ein PDF-Brief je Kunde: offener Betrag, Rechnungsnummer,
  GiroCode, freundlicher Text.
- Im Verlauf der Rechnung steht danach „1. Erinnerung am …“.
- Zweite Stufe nach weiteren *n* Tagen. Per E-Mail erst, wenn der Mailversand
  kommt.
- **Entscheidung:** Tage bis zur ersten und zweiten Erinnerung, Text,
  Lastschrift-Kunden ausnehmen.

### 3.6 Monatsabschluss-Assistent  · Aufwand klein

- Am Monatsanfang erscheint auf der Übersicht: **„September abschließen“**.
  Der Assistent geht drei Schritte durch:
  1. Prüfen: fehlende PDFs, fehlende DATEV-Kopien, Lieferscheine ohne
     Rechnung. Diese Prüfung existiert schon (`list_month_end_checks`).
  2. Rechnungsausgangsbuch des Monats als Excel erzeugen (existiert seit
     heute).
  3. „Rechnungen festschreiben bis 30.09.“ anbieten (existiert seit gestern).
- Drei vorhandene Bausteine werden zu einem geführten Ablauf zusammengesetzt.

### 3.7 SEPA-Lastschrift-Datei  · Aufwand mittel (Dolibarr D10, Entscheidung E8)

- Die fälligen Lastschrift-Rechnungen werden als Bankdatei (pain.008)
  gesammelt und im Online-Banking hochgeladen.
- **Voraussetzungen:** Mandate (Referenz, Datum) und Zahlart bei den Kunden
  (3.1 d). Bleibt zurückgestellt, bis klar ist, wie heute eingezogen wird.

---

## 4. Später oder nur bei Bedarf

- **E-Mail-Versand:**
  - Rechnung, Erinnerung und Abo-Bestätigung direkt aus dem Programm (Zielbild:
    „später“).
  - 83 Kunden haben eine Rechnungs-Mail.
  - Mit E-Mail werden 3.5 und die Rechnungszustellung voll automatisch
    (nach Klick).
- **Leergutkonto je Kunde** (Branche, Deloma, GESOFT): Pfandsaldo aus
  Lieferungen und Rückgaben läuft automatisch mit. Neue Datenhaltung, deshalb
  erst nach dem Echtbetrieb.
- **Fahreransicht am Handy, Mehrplatz/NAS** (Zielbild „später“).
- **Weitere Punkte, nur bei Bedarf:**
  - Sammelrechnung (E11)
  - Kunden zusammenführen (E9)
  - XRechnung mit Leitweg-ID für Schulen und Gemeinde (E13)
  - Kreditlimit (O15)
  - unveränderbares Protokoll (D12)
  - unterschriebenen Lieferschein einscannen und anhängen (D19)

## 5. Bewusst nicht automatisieren

Gilt wie in der Roadmap, ergänzt:

- **Keine Rechnung ohne Klick.** Auch nicht aus Abos oder Sammelläufen; es
  gibt immer eine Vorschau.
- **Keine Zahlung ohne Klick.** Auch beim Kontoauszug nur Vorschläge.
- **Keine Preis- oder Pfandänderung im Hintergrund.**
- **Keine automatische Kundenzusammenführung**, keine automatische
  Artikelzuordnung bei unsicheren Treffern.
- **Keine Routenberechnung, kein Online-Shop, keine Cloud.**

## 6. Vorgeschlagene Reihenfolge

1. **Vor dem Echtbetrieb:**
   - 2.1 Prüfungen sichtbar
   - 2.2 Datenpflege-Liste
   - 3.1 Start-Aufräumen (Wiedervorlagen, „meldet sich“, Bemerkungen,
     Zahlart, Pfandstufen)
2. **Tagesgeschäft:**
   - 3.2 Anrufliste mit Bestellvorschlag
   - 3.4 Lieferpauschale und Sammel-Rücklauf
   - 2.4 Ladeliste nach Tour
   - 2.5 Tagesabschluss
3. **Geld:**
   - 3.3 Kontoauszug
   - 3.5 Zahlungserinnerung
   - 3.6 Monatsabschluss
   - 2.3 Sicherungs-Erinnerung
4. **Später:** Abschnitt 4

## 7. Fragen an Thomas

1. **Wiedervorlagen:** Gibt es eine aktuellere Lieferkunden-Liste als vom
   Juli (dann einfach neu importieren)? Sonst: neu verteilen (wie viele
   Anrufe pro Tag?) oder eigene Liste „Überfällig“?
2. **„Meldet sich selbst“:** Sollen diese 140 Kunden aus der Anrufliste
   fallen?
3. **Priorität 1–6** in der Lieferkunden-Liste: Was bedeutet sie? Soll sie die
   Reihenfolge der Anrufe bestimmen?
4. **Lieferpauschale:** Was zählt als „Träger“?
5. **Kontoauszug-Abgleich:** gewünscht? Kommen die Umsätze als CSV aus dem
   Online-Banking der Freisinger Bank?
6. **Zahlungserinnerung:** Nach wie vielen Tagen, wie viele Stufen? Gibt es
   einen gewohnten Text?
7. **Pfandstufen:** Welche Beträge sind echte Stufen?

## Quellen außerhalb des Projekts

- Dolibarr-Quellcode, eingebaute zeitgesteuerte Aufgaben:
  - `htdocs/core/modules/modFacture.class.php`: „RecurringInvoicesJob“ und
    „SendEmailsRemindersOnInvoiceDueDate“
  - `modCron.class.php`: „MakeLocalDatabaseDump“
  - `modAgenda.class.php`: Termin-Erinnerungen
  - https://github.com/Dolibarr/dolibarr
- Dolibarr-Wiki, Modul Scheduled jobs:
  https://wiki.dolibarr.org/index.php/Module_Scheduled_jobs
- Odoo-Dokumentation, Bankabgleich:
  https://www.odoo.com/documentation/master/applications/finance/accounting/bank/reconciliation.html
- Volksbank Backnang, Anleitung Umsatz-Export (PDF/CSV/MT940, CAMT nach
  Freischaltung):
  https://www.volksbank-backnang.de/content/dam/f0012-0/cloud-transfer/dokumente/downloads---leitfäden/Anleitung%20zum%20Export%20von%20Umsätzen%20im%20OnlineBanking.pdf
