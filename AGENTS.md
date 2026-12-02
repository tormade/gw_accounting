# Arbeitsregeln fuer Codex-Agenten

## Architektur

- Die Anwendung bleibt eine Windows-Desktop-App mit UI-unabhaengigem Kern.
- Schichten bleiben getrennt: Oberflaeche -> Vorgaenge/Services -> Kernlogik -> Datenrueckgrat.
- Fachlogik gehoert nie direkt in die Oberflaeche.
- Vorlagen, Briefkopf, Pfandwerte und Exportpfade sind Konfiguration oder Daten, nicht hart verdrahtete UI-Logik.
- SQLite bleibt offen lesbar. Excel, PDF und CSV-Ausgaben muessen weiterhin exportierbar bleiben.
- Die Zielarchitektur steht in `docs/technische-architektur.md` und ist bei groesseren Umbauten verbindlich.
- Neue groessere Funktionen sollen in Richtung `kern` -> `vorgaenge` -> `adapter` -> `ui` getrennt werden.
- Bestehende `services` werden schrittweise entkoppelt, nicht blind umbenannt.

## Architektur-Invarianten

1. Der Kern haengt von nichts ab: keine UI-, DB- oder Dateisystem-Imports im Kern.
2. Persistenz und Ausgabe laufen hinter Schnittstellen und bleiben austauschbar.
3. Preise werden live beim Erfassen aus dem Artikelstamm gezogen und beim Finalisieren als Snapshot gespeichert. Verbindlich fuer den Beleg ist der zentrale Artikelpreis zum Zeitpunkt der Belegerzeugung, nicht der bei der Bestellaufnahme gespeicherte Wert. Nur eine ausdruecklich als Sonderpreis gekennzeichnete Position (`OrderLine.price_is_override`) behaelt ihren eigenen Preis. Das Pfand bleibt an der Position, weil es an der gelieferten Kiste haengt und zentral oft nicht gepflegt ist.
4. Vorlagen und Einstellungen sind Konfiguration, kein Code.
5. Daten bleiben offen exportierbar: SQLite, Excel, PDF und CSV.
6. Tests sind vor Commit gruen; Golden-Files sind der wichtigste Korrektheitsanker.

## Datenmodell und Rechenregeln

- Zeilensumme = Menge * (Lieferpreis + Pfand).
- Pfand-Rueckgabe wird negativ gerechnet.
- Lieferpauschale wird als eigene Zeile gefuehrt und aktuell bewusst vom Sachbearbeiter gewaehlt.
- Standard-Lieferpauschale: 5,90 EUR (seit 30.11.2026, unter Einstellungen aenderbar); Kunden mit "Zahlt keine Lieferpauschale" bekommen keinen Vorschlag.
- Brutto = Lieferwert + Pfand-Rueckgabe + Lieferpauschale.
- Netto = Brutto / 1,19.
  - Artikel mit 7 % (z. B. H-Milch, Satz aus der Artikelliste abgeleitet) werden je Steuersatz gerechnet: Netto = Summe je Satz (Brutto des Satzes / (1 + Satz)). Reine 19-%-Belege bleiben unveraendert.
  - Netto/MwSt. je Zeile kommen aus `berechne_beleg`; PDF, Excel, Karte und E-Rechnung rechnen nicht selbst.
  - Gewerbekunden mit "Preise netto" (`BelegParameter.preise_netto`, Beispiel Scott): Nettopreis = round(Brutto-Artikelpreis / (1 + Satz)); Pfand bleibt beim Nennbetrag und gilt als netto (Zwischenhandel: Pfand netto zzgl. USt.); MwSt. = round(Netto je Satz * Satz); Brutto = Netto + MwSt. Golden Scott: 417,74 / -61,60 / 356,14 / 67,67 / 423,81.
- MwSt = Brutto - Netto.
- Zahlart steuert Fuss-/Hinweistext: SEPA fuehrt zu Lastschrifttext, Ueberweisung zu Ueberweisungstext mit Faelligkeit.

## Onboarding- und Migrationsprinzip

- Die je-Kunde-Excel im Ordner ist die operative Wahrheit fuer Sortiment, letzte Mengen, letzte Rechnungsnummer, letztes Datum, Zahlart und gedruckte Liefer-/Zugangsnotizen.
- Die zentrale Lieferkunden-Liste ist die Wahrheit fuer Planung und Beziehung: Rhythmus, naechster Kontakt, Prioritaet, Kontakt-Mail, Rechnungs-Mail, Vormittag/Nachmittag, ABO und Bemerkungen.
- Der Kopfbereich der Ordnerdatei ist nicht positionssicher. Felder werden nach Inhalt erkannt: `@` bedeutet Mail, Telefonmuster bedeutet Telefon, Datum bedeutet Belegdatum, `Re. Nr.` plus Nachbarwert bedeutet Belegnummer.
- Ueberschneidungen bei Mail, Telefon und Adresse werden nicht automatisch aufgeloest. Sie landen in der Pruefliste.
- Unsichere Artikel-Treffer landen ebenfalls in der Pruefliste. Bestaetigte Schreibweisen werden spaeter als Alias am Artikel gespeichert.
- Ausreisser-Dateien werden gemeldet und uebersprungen, nicht erraten und nicht zum Absturz gebracht.
- Nach dem Onboarding ist das Programm die Arbeitsquelle. Die Excel-Dateien sind Startpunkt und Nachweis, nicht mehr die laufende Ablage.

## Entwicklungs-Schleife

Jeder Meilenstein laeuft in dieser Reihenfolge:

Plan -> Entwickeln -> Testen -> Review -> Debuggen -> Anwender-Smoke -> Commit -> Checkpoint

- Vor Verhaltenaenderungen zuerst Tests schreiben.
- Golden-File-Tests aus echten Beispieldateien sind das Korrektheitssignal fuer Rechnungen, Lieferscheine und Migration.
- Tests muessen gruen sein, bevor ein Commit erstellt wird.
- Nach jedem Meilenstein `FORTSCHRITT.md` aktualisieren.
- An Meilenstein-Grenzen fuer Thomas' Abnahme anhalten.

## Akzeptanz fuer Onboarding

- Metzgerei Karl muss aus echter Rechnung und Lieferkundenliste zusammengefuehrt werden.
- Erwartete Golden-Werte: Lieferwert 234,28 EUR, Pfand-Rueckgabe -47,90 EUR, Brutto 186,38 EUR, Netto 156,62 EUR, MwSt 29,76 EUR, Lieferpauschale 0.
- Zeilenprobe: Frucade Colamix, Menge 3, Pfand 3,10 EUR, Preis 10,48 EUR -> 40,74 EUR.
- Ueberweiser-Beispiel muss spaeter Fusstext Ueberweisung und Faelligkeit Datum + 7 erkennen.

## Agent skills

### Issue tracker

Issues and PRDs are tracked in GitHub Issues for `tormade/gw_accounting`; external pull requests are not a triage request surface. See `docs/agents/issue-tracker.md`.

### Triage labels

The repo uses the standard Matt Pocock skill label vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, and `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

This is a single-context repo: engineering skills should read root-level `CONTEXT.md` when present and ADRs in `docs/adr/` when relevant. See `docs/agents/domain.md`.
