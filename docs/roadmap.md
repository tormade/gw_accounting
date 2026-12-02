# Roadmap

Diese Roadmap uebersetzt den Umsetzungsplan in den aktuellen Projektstand. Sie ist bewusst praktisch gehalten: Was ist da, was ist in Arbeit, was kommt spaeter?

| Meilenstein | Ziel | Status |
| --- | --- | --- |
| Meilenstein 0 | Projektbasis, Datenbank, lokale App-Struktur, Beispieldaten | weitgehend umgesetzt |
| Meilenstein 1 | Kunden- und Produktstammdaten mit Bearbeiten, Archivieren und Wiederherstellen | umgesetzt, UX weiter verbessern |
| Meilenstein 2 | Gefuehrter Ablauf: Lieferung erfassen, Excel und PDF erzeugen | in Arbeit |
| Meilenstein 3 | Offene Posten automatisch anzeigen und als bezahlt markieren | teilweise umgesetzt |
| Meilenstein 4 | Lieferliste pro Tag mit Tour-/Zeitinformationen | teilweise umgesetzt |
| Meilenstein 5 | Auswertungen, Serienbriefe, E-Mail-Komfort | spaeter; E-Mail vorerst ausgeklammert |
| Meilenstein 6 | Aufraeumen, Einstellungen, Bedienfuehrung fuer nicht-technische Nutzer | laufend |
| Meilenstein 7 | E-Rechnung / ZUGFeRD | spaeter, nach stabiler PDF-/Rechnungslogik |
| Meilenstein 8 | NAS-/Mehrbenutzerbetrieb im lokalen Netzwerk | spaeter, nach lokaler Einzelplatzversion |

## Technische Architektur

Die Zielarchitektur ist in `docs/technische-architektur.md` festgehalten. Der aktuelle Code wird
nicht per grossem Schnitt umgebaut; stattdessen werden neue oder groessere Aenderungen schrittweise
in Kernregeln, Vorgaenge, Adapter und UI-Schale getrennt. Wichtigster naechster Architekturpunkt:
Beleg-Snapshots und Ausgabe-Adapter weiter aus breit gewachsenen Services loesen. Die
Belegberechnung selbst liegt bereits als Kernregel vor; offene Posten, Excel, PDF und UI-Vorschau
nutzen dieselben geprueften Belegdaten.

## Branchen-Pipeline (aus IT-tour/Deloma/GESOFT-Vergleich, noch nicht umsetzen)

Details in `branchenvergleich-it-tour-deloma-2026-07.md`.

1. Druckbare Tagesliste + Ladeliste (Stopps je Tag plus summierte Artikel).
2. Tagesabschluss-Ansicht fuer alle Lieferscheine eines Tages.
3. SEPA-/Ueberweisungs-Banklauf-Export aus den offenen Posten.
4. Lieferpauschale-Automatik ab 6 Traegern als ueberschreibbarer Vorschlag.
5. Anrufliste/Wiedervorlage auf der Startseite.

## Naechste fachliche Schritte

1. `Letzte Bestellung uebernehmen` fuer Kundenauftraege konzipieren und danach umsetzen.
2. Beleg-Snapshot-Datenmodell vorbereiten, damit alte Rechnungen reproduzierbar bleiben.
3. Belegerzeugung an die echte Excel-Vorlage und das Winklmeier-Briefpapier weiter angleichen.
4. Listenbereich vereinfachen: weniger Tabellen gleichzeitig, mehr gefuehrte Auswahl.
5. PDF-Vorschau oder Belegkontrolle vor dem Speichern pruefen.
6. Windows-Test durchfuehren, sobald ein Zielrechner verfuegbar ist.
