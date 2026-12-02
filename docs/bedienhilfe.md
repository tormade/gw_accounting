# Bedienhilfe Getraenkeladen Tool

Diese App ist fuer den lokalen Bueroalltag gedacht. Sie soll nicht wie ein
grosses ERP wirken, sondern Schritt fuer Schritt durch die wichtigsten
Aufgaben fuehren. Ueber den Button "Hilfe" unten links in der Seitenleiste ist
eine kurze Fassung dieser Anleitung direkt im Programm erreichbar; hier steht
die ausfuehrlichere Version.

## Die sechs Bereiche in der Seitenleiste

- **Übersicht**: erster Blick in den Arbeitstag. Drei Kennzahlen (Bestellungen
  ohne Lieferschein, Lieferscheine ohne Rechnung, offene Rechnungen) - ein Klick
  darauf oeffnet die passende Liste. Darunter "Heute zu liefern" (mit der
  Angabe, ob der Lieferschein schon erstellt ist) und "Heute anrufen"
  (Wiedervorlagen von heute und den letzten 14 Tagen), die Kundensuche fuer
  eine neue Bestellung und die Lieferscheine ohne Rechnung. Die Spalte "Wartet"
  zeigt, wie lange ein Lieferschein schon liegt; nach 7 Tagen steht sie rot.
- **Kunden**: die Kundenakte. Kunde suchen, Adresse/Kontakt/Zahlart pruefen,
  letzte Mengen und fruehere Bestellungen sehen, Kundenordner oeffnen.
- **Bestellungen**: Liste aller Bestellungen mit Zustand (Bestellt, Geliefert,
  Berechnet, Alle) und Suche. Doppelklick oder Enter oeffnet die Karte der
  Bestellung, "Ändern" den Bearbeitungsmodus, "Zurück" (oder Esc) fuehrt
  wieder zur Liste.
- **Lieferscheine**: erstellte Lieferscheine mit Status ("Geliefert", solange die
  Rechnung fehlt, danach "Berechnet (RE-...)"). "Rücklauf abrechnen" erstellt
  die Rechnung.
- **Rechnungen**: offene Posten mit Restbetrag, Zahlungen erfassen (auch
  Teilzahlungen), PDF oeffnen, zur Bestellung springen, Rechnung stornieren.
- **Verwaltung**: seltener genutzte Pflegeaufgaben (Kunden-/Artikel-
  Stammdaten, Pruefpunkte, Excel-Import, Belegarchiv, Firmendaten &
  E-Rechnung, Einstellungen, Sicherung & mehrere PCs, Daten loeschen &
  zuruecksetzen). Jede Unterseite hat
  oben rechts einen Button "Zurueck zur Verwaltung". Unter "Einstellungen":
  Fenstergroesse beim Start, Schriftgroesse (Normal, Gross, Sehr gross),
  Standard-Rhythmus (Wochen) fuer Kunden ohne
  eigenen Rhythmus, Zahlungsziel bei Ueberweisung, Ablageordner der
  Kundenordner, welche Dateien beim Erstellen automatisch entstehen und bis
  zu welchem Datum Rechnungen festgeschrieben sind. Unter "Sicherung &
  mehrere PCs": Sicherung auf USB-Stick, Zurueckholen und die gemeinsame
  Datenbank auf der NAS.

## Begriffe

Jeder Vorgang durchlaeuft vier Schritte, und genau diese Worte stehen in Listen,
Karten und Knoepfen:

- **Bestellt**: Die Bestellung ist gespeichert, es gibt noch keinen Lieferschein.
- **Geliefert**: Der Lieferschein ist erstellt, es gibt noch keine Rechnung.
- **Berechnet**: Die Rechnung ist erstellt.
- **Bezahlt**: Die Rechnung ist bezahlt.

"Offen" heisst nur noch: Die Rechnung ist noch nicht (ganz) bezahlt.
"Rücklauf abrechnen" ist der Schritt von Geliefert zu Berechnet: Der Fahrer
bringt den Lieferschein zurueck, Mengen und Leergut werden geprueft, die
Rechnung entsteht. "Leergut zurück" sind die leeren Kisten, die der Kunde
zurueckgibt; ihr Pfand wird abgezogen. Eine "Gutschrift" ist nur der Beleg,
der eine falsche Rechnung storniert.

## Listen und Karten

Die Suchfelder sind tolerant: "muller anita" findet "Müller Anita", ebenso
"Mueller" oder "anita müller" - Umlaute, Gross/Klein und die Reihenfolge der
Woerter spielen keine Rolle.

Jeder Bereich beginnt mit einer Liste. Ein Klick auf eine Spaltenueberschrift
sortiert, die Fusszeile zeigt Anzahl und - wo sinnvoll - die Summe der
sichtbaren Zeilen. Doppelklick oder Enter oeffnet die **Karte** des Eintrags
(Bestellung, Lieferschein, Rechnung, Kunde, Artikel). Die Karte ist immer
gleich aufgebaut:

- oben der Kopf mit Name/Nummer, Status und den Pfeilen zum Blaettern durch
  die zuletzt gezeigte Liste ("3 von 12");
- bei Bestellung, Lieferschein und Rechnung darunter die Fortschrittsanzeige
  Bestellt → Geliefert → Berechnet → Bezahlt: erledigte Schritte mit gruenem
  Haken, der naechste rot umrandet, darunter ein Satz, was als Naechstes zu tun
  ist;
- links die Stammdaten, rechts die Betraege;
- darunter die Positionen;
- die Aktionsknoepfe in einer Reihe. Ein grauer Knopf ist gerade nicht
  moeglich - der Grund steht im Hinweis, wenn man mit der Maus darauf zeigt.
  Unter Listen steht neben grauen Knoepfen "Erst ... anklicken": Sie werden
  aktiv, sobald eine Zeile markiert ist;
- unten Dateien (PDF/Excel), "Gehört zu" mit den verbundenen Belegen zum
  Anklicken und der Verlauf.

"Liste als Excel" unter Kunden, Artikeln, Bestellungen, Rechnungen und
Belegen oeffnet genau das, was die Liste gerade zeigt (Suche, Filter,
Sortierung), als Excel-Datei - mit echten Zahlen, Betraegen und Daten, also
zum Weiterrechnen und Filtern. Die Dateien liegen im Ablageordner unter
"Listen".

Rueckmeldungen erscheinen oben als Leiste: Erfolg verschwindet nach wenigen
Sekunden, Fehler bleiben stehen, bis man sie schliesst.

## Auswertungen

Verwaltung -> Auswertungen zeigt fuer ein Jahr:

- **Umsatz je Monat**: Anzahl Rechnungen und Gutschriften, Netto, MwSt. und
  Brutto. Gezaehlt wird nach Rechnungsdatum; eine Gutschrift zieht im Monat
  ihres Datums ab.
- **Rechnungsausgangsbuch**: Monat (oder ganzes Jahr) waehlen, "Als Excel
  oeffnen". Jede Rechnung und Gutschrift mit Netto und MwSt. getrennt nach
  19 % und 7 %, Zahlart und Status, unten eine Summenzeile - fuer den
  Steuerberater oder die Umsatzsteuer-Voranmeldung.
- **Kunden nach Umsatz** (die 25 groessten) und **Mengen je Artikel**
  (berechnete Mengen; Netto ohne Pfand).

Grundlage sind nur erstellte Rechnungen und Gutschriften, keine Bestellungen
oder Lieferscheine.

## Tastatur

- **Strg+F**: Suchfeld des aktuellen Bereichs
- **Strg+N**: neuer Eintrag im aktuellen Bereich (z. B. neue Bestellung)
- **Strg+S**: speichern in der gerade offenen Bearbeitung
- **Strg+1 bis Strg+6**: Bereiche der Seitenleiste
- Die Kuerzel stehen auch als Hinweis an den Knoepfen und Suchfeldern, wenn
  die Maus kurz darauf stehen bleibt.
- **Enter** in der Suche oder Liste: Treffer bzw. markierte Zeile oeffnen
- **Esc**: zurueck (von der Karte zur Liste)

## Anrufliste und Wiedervorlage

- Auf der Übersicht steht unter "Heute anrufen", wer heute (oder in den
  letzten 14 Tagen) angerufen werden sollte. Nach dem Telefonat die Zeile
  markieren und "Anruf erledigt" klicken: Ergebnis waehlen (bestellt, kein
  Bedarf, nicht erreicht, Rückruf vereinbart), Notiz eintragen. Der naechste
  Kontakt ist vorgeschlagen - aus dem Rhythmus des Kunden in Wochen, bei
  "nicht erreicht" der naechste Buerotag - und laesst sich aendern.
- Dasselbe geht auf der Kundenkarte ("Anruf erledigt"). Der Reiter "Kontakte"
  zeigt den Verlauf, die Zeile "Wiedervorlage" das naechste Datum und den
  Rhythmus.
- Eine neue Bestellung schiebt die Wiedervorlage automatisch auf
  Lieferdatum + Rhythmus, genau wie bisher in der Lieferkunden-Liste, und
  steht im Kontaktverlauf als "bestellt".
- "Bestellung vorbereiten" neben "Anruf erledigt": oeffnet fuer den
  markierten Kunden eine neue Bestellung mit den letzten Mengen und dem
  aktuellen Preis - beim Telefonat nur noch Abweichungen aendern.
- Im Kundenformular unter "Anrufliste": "meldet sich selbst" nimmt den Kunden
  aus der Anrufliste. "Abo" heisst: im Rhythmus liefern, ohne anzurufen - der
  Kunde steht dann mit "(Abo)" in der Liste, "Bestellung vorbereiten"
  genuegt.
- Ueberfaellige Anrufe stehen rot ("seit 08.10.2026").
- Rhythmus (Wochen), Prioritaet, Abo und "Hinweis bei Bestellung" stehen im
  Kundenformular. Der Hinweis bei Bestellung (z. B. "nur vormittags liefern")
  erscheint gelb, sobald fuer diesen Kunden eine Bestellung erfasst wird.

## Tagesdruck und Ladeliste

"Tagesdruck …" in der Lieferscheinliste (mit Datumswahl) bzw. "Tagesdruck heute"
auf der Übersicht erzeugt ein PDF: vorne die Ladeliste (Summe je Artikel und
alle Stopps in Tour-Reihenfolge, vormittags zuerst), danach alle Lieferscheine
des Tages. Fehlende Lieferschein-PDFs werden dabei erzeugt. Die Datei liegt im
Ablageordner unter "Tagesdruck". Innerhalb eines Zeitfensters sind die Stopps
nach Postleitzahl und Ort sortiert; jeder Stopp zeigt Lieferhinweis und
Telefon.

"Tagesabschluss" in der Lieferscheinliste zeigt fuer einen Liefertag alle
Lieferscheine: berechnet? bezahlt? Was fehlt, ist rot.

## Automatik: was das Programm vorbereitet

Das Programm schlaegt vor - entschieden wird immer mit einem Klick. Belege,
Zahlungen und Preise aendern sich nie unbemerkt.

- **Heute zu klaeren** (Übersicht): Rechnungen ohne PDF, doppelte Rechnungen, ueberfaellige Rechnungen, faellige
  Zahlungserinnerungen, offene Pruefpunkte, Monatsabschluss, faellige
  Sicherung. Doppelklick fuehrt zum Kunden, Beleg oder zur passenden Liste.
  Lieferscheine, die seit ueber 7 Tagen auf die Rechnung warten, stehen nicht
  hier, sondern rot in der Liste "Lieferscheine ohne Rechnung" daneben.
- **Lieferpauschale:** Im Lieferschein-Dialog ist der Haken unter 6 Traegern
  (Kisten/Faesser mit Pfand) von selbst gesetzt, ab 6 nicht. Daneben steht
  z. B. "4 Träger – unter 6 wird die Lieferpauschale berechnet". Wer den Haken selbst setzt, wird nicht
  mehr ueberstimmt. Schwelle und an/aus unter Einstellungen.
- **Mehrere wie geliefert abrechnen:** In der Lieferscheinliste mehrere
  zurueckgekommene Lieferscheine mit Strg-Klick markieren, "Mehrere wie
  geliefert abrechnen" - die Vorschau zeigt alle Rechnungen, ein Klick erstellt sie.
  Lieferscheine, deren Bestellung danach geaendert wurde, bleiben Einzelfall
  ("Rücklauf abrechnen").
- **Kontoauszug einlesen** (Rechnungen): Im Online-Banking die Umsaetze als
  CSV speichern, hier einlesen. Das Programm sucht die Rechnungsnummer im
  Verwendungszweck und vergleicht den Betrag: "passt", "Skonto" (bis 3 %
  weniger, Rest wird ausgebucht), "Teilzahlung", "vermutlich" (Betrag und
  Name passen, keine Nummer - bitte pruefen). Angehakte Zeilen werden mit
  "Ausgewählte übernehmen" als Zahlung eingetragen; doppelt Eingelesenes
  erkennt das Programm.
- **Zahlungserinnerungen** (Rechnungen): 14 Tage nach Faelligkeit die erste,
  14 Tage spaeter die zweite (einstellbar). Es entsteht ein PDF mit einem
  Brief je Rechnung (mit GiroCode, wenn eingeschaltet); im Verlauf der
  Rechnung steht "Zahlungserinnerung". Nur Rechnungen mit Faelligkeit
  (Ueberweisung) - Lastschriften nicht.
- **Monatsabschluss:** Steht "September abschließen" unter "Heute zu
  klaeren", fuehrt ein Doppelklick durch drei Schritte: pruefen (fehlende
  PDFs, Lieferscheine ohne Rechnung), Rechnungsausgangsbuch oeffnen, festschreiben.

## Datenpflege (Verwaltung)

- "Was fehlt noch?": Zahlart, PLZ/Ort, Telefon, doppelte Namen, Artikel ohne
  Pfand - Zeile anklicken, Doppelklick auf einen Eintrag oeffnet ihn zum
  Ergaenzen.
- "Meldet sich selbst" aus den Bemerkungen uebernehmen (Vorschau, dann
  Übernehmen).
- Ueberfaellige Wiedervorlagen verteilen: ab dem naechsten Buerotag, hoechstens
  *n* pro Tag, Prioritaet 1 zuerst - z. B. nach dem Import einer alten Liste.
- Zahlart aus den Kunden-Excel-Dateien: liest in jedem Kundenordner die
  neueste Excel (Lastschrift oder Ueberweisung im Fusstext) und schlaegt die
  Zahlart vor.
- Pfandstufen: zeigt die Pfandbetraege aus dem Artikelstamm mit Anzahl;
  angehakte stehen bei "Leergut zurück" zur Auswahl.
- Beim Anlegen eines Kunden warnt das Programm, wenn es einen aehnlichen schon
  gibt.

## Bestellung aufnehmen (normaler Ablauf)

1. Auf "Übersicht" oder "Kunden" den Kunden suchen und anklicken.
2. In der Kundenakte "Neue Bestellung" waehlen.
3. Auf der Seite "Bestellungen": Bestellnummer, Lieferdatum und Zeitfenster
   pruefen. Gibt es noch keine frueheren Mengen, ist die Liste leer - dann
   unter der Mengenliste mit "+ Artikel hinzufügen" beginnen: Artikel suchen,
   anklicken, Menge eintragen, "Position hinzufügen". Ohne Menge nimmt das
   Programm die Position nicht an. Leergut, das der Kunde zurueckgibt, im
   Bereich "Leergut zurück": je Pfandstufe die Anzahl eintragen.
4. Mengen pruefen bzw. eintragen - direkt in der Liste wie in Excel
   (Doppelklick, Zahl, Enter). 0 bleibt auf dem Beleg sichtbar, nur was
   tatsaechlich geliefert wird, bekommt eine Menge groesser 0.
   Wer mitten in der Bestellung auf einen anderen Bereich klickt, wird
   gefragt: "Speichern / Verwerfen / Abbrechen".
5. Geht die Lieferung gleich raus: "Speichern und Lieferschein erstellen" -
   ein Klick speichert und oeffnet den Lieferschein. Wird spaeter geliefert:
   "Bestellung speichern"; den Lieferschein dann auf der Karte der Bestellung.
6. Lieferschein pruefen und erstellen. Vor dem Erstellen zeigt das Programm eine
   Zusammenfassung (Kunde, Positionen, Lieferpauschale, Gesamtsumme). Ein
   Hinweis fuer den Kunden ("Hinweis auf dem Lieferschein") wird nur gedruckt,
   wenn man ihn eintraegt; der Lieferhinweis des Kunden steht fuer den Fahrer
   auf der Ladeliste ("Tagesdruck"). Danach oeffnet sich der fertige Lieferschein:
   Zum Ausdrucken "PDF / Drucken" klicken (siehe "Belege und Dateien").
7. Wenn der Lieferschein zurueckkommt: unter "Lieferscheine" (oder auf der
   Übersicht) "Rücklauf abrechnen". Die Mengen vom Lieferschein sind
   vorbelegt; Korrekturen eintragen und die Rechnung erstellen. Das
   Rechnungsdatum ist mit heute vorbelegt und laesst sich aendern; das
   Lieferdatum bleibt das der Bestellung, beide stehen auf der Rechnung. Wurde
   die Bestellung nach dem Lieferschein noch geaendert, fragt das Programm,
   welcher Stand gelten soll.
8. Zahlungseingang unter "Rechnungen" mit "Zahlung erfassen" eintragen:
   Betrag, Datum, Zahlungsart (Ueberweisung, Lastschrift, Bar, Sonstiges)
   und eine Notiz. Ist der Betrag kleiner als der Rest, bleibt der Rest offen
   - ausser man setzt das Haekchen "Rest ... ausbuchen" und waehlt einen Grund
   (Skonto, Bankgebuehr, Forderungsausfall, Sonstiges); dann ist die Rechnung
   bezahlt und der Grund steht bei der Zahlung. Wird die Zahlung geloescht,
   ist auch die Ausbuchung zurueckgenommen. Mehr als den Rest nimmt das
   Programm nur nach Rueckfrage an.

Bestell-, Lieferschein- und Rechnungsnummern werden automatisch vorgeschlagen
und bleiben frei ueberschreibbar - die App uebernimmt genau die Nummer, die im
Feld steht. Weicht die Nummer vom Vorschlag ab, erscheint nur ein Hinweis.

Preise und Pfand lassen sich mit Komma oder Punkt eingeben (12,99 oder
12.99). Belege nehmen immer den aktuellen Preis aus der Artikelliste, ausser
eine Position ist ausdruecklich als Sonderpreis gekennzeichnet. Genauso der
Steuersatz: Jeder Artikel hat 19 % oder 7 % (z. B. H-Milch); der Import
uebernimmt ihn aus der Artikelliste, aendern laesst er sich im Artikel. Die
Rechnung schluesselt die Mehrwertsteuer dann je Satz auf.

## Belege und Dateien

Ein Lieferschein, eine Rechnung oder eine Gutschrift ist der gespeicherte
Beleg im Programm - die PDF- oder Excel-Datei ist nur eine Ausgabe davon.

- Auf jeder Belegkarte gibt es "PDF / Drucken" und "Als Excel". Gibt es die Datei schon,
  wird sie geoeffnet; sonst wird sie aus dem gespeicherten Beleg erzeugt und
  danach geoeffnet. Eine einmal erzeugte Datei wird nicht mehr ueberschrieben.
- Was beim Erstellen automatisch entsteht, steht unter Verwaltung ->
  Einstellungen ("automatisch erzeugen"). Voreingestellt: Rechnung und
  Gutschrift bekommen sofort ihre PDF (geht an den Kunden und an DATEV),
  Lieferschein und Excel nur per Knopf.
- Kann eine Datei nicht erzeugt werden (z. B. weil sie in Excel offen ist),
  bleibt der Beleg trotzdem gespeichert; die Meldung sagt, was zu tun ist.
- Im Belegarchiv zeigt die Spalte "Dateien", was es gibt ("–", "PDF",
  "PDF + Excel"). "fehlt" erscheint nur, wenn eine schon erzeugte Datei
  verschwunden ist. Der Filter "Ohne PDF" zeigt Belege ohne PDF.
- Der Lieferschein hat keine Mehrwertsteuer-Zeilen, dafuer unten ein Feld
  "Leergut zurück / Bemerkungen" und "Ware erhalten - Datum, Unterschrift"
  fuer den Fahrer.

## Berechnete Bestellungen und Korrekturen

Sobald die Rechnung erstellt ist, ist die Bestellung schreibgeschuetzt (gelber
Hinweis oben) und der Lieferschein gesperrt. Fuer eine weitere Lieferung
"Als neue Bestellung kopieren" nutzen.

Ist auf einer Rechnung etwas falsch: unter "Rechnungen" die Rechnung anklicken
und "Rechnung stornieren" waehlen. Es entsteht eine Gutschrift (Nummer GS-...,
PDF laut Einstellungen im Kundenordner, bei aktiver E-Rechnung auch als
E-Rechnung). Der
offene Posten wird storniert, die Bestellung kann danach mit einer neuen
Rechnungsnummer abgerechnet werden. Sind schon Zahlungen erfasst, muessen sie
vorher geloescht werden.

Unter Verwaltung -> Einstellungen laesst sich ein Zeitraum abschliessen
("Rechnungen festschreiben bis", z. B. nach der Umsatzsteuer-Voranmeldung
das Monatsende). Rechnungen und Gutschriften bis zu diesem Datum lassen sich
dann nicht mehr loeschen - das Programm bietet nur noch "Stornieren" an. Ohne
Haekchen bleibt es wie bisher: Loeschen ist mit Hinweis moeglich. Datumsfelder lassen sich per Kalender oder direkt im Format
TT.MM.JJJJ ausfuellen, zum Beispiel 21.06.2026.

## Kunden und Produkte pflegen

Unter Verwaltung -> Kunden bzw. Artikel: vorhandene Eintraege ueber die Suche
finden, Doppelklick oder Enter oeffnet die Karte. Bei Artikeln fuehrt dort
"Ändern" ins Formular; die Artikelkarte zeigt Preis, Pfand, wie oft der Artikel
in offenen Bestellungen und Kundensortimenten steckt, und den
Aenderungsverlauf. Bei Kunden oeffnet sich die Kundenakte, "Kundendaten
bearbeiten" fuehrt ins Formular und wieder zurueck. Neue Kunden legt man am
einfachsten auf der Seite "Kunden" oben rechts mit "Neuer Kunde" an (Name,
Adresse, Telefon, Zahlart; der Kundenordner "Kunden/<Name>" entsteht von
selbst). In der Verwaltung legen "Neu" bzw. "Neuer Artikel" (oder Strg+N)
neue Eintraege an. Die Reiter "Aktiv / Archiviert /
Alle" grenzen die Liste ein.

Jeder Kunde hat eine Kundennummer (K-00001, K-00002 ...). Fuer einen neuen
Kunden ist die naechste freie Nummer vorgeschlagen; sie laesst sich
ueberschreiben, darf aber nicht doppelt vergeben sein. Die Kundenkarte zeigt
sie oben, und die Kundensuche findet Kunden auch ueber die Nummer. Die Zahlart
waehlt man aus "SEPA-Lastschrift", "Überweisung" oder "Bar" - genau diese
Schreibweisen steuern Zahlungshinweis und Faelligkeit auf der Rechnung; eine
eigene Schreibweise bleibt moeglich.

Ungespeicherte Aenderungen gehen nicht verloren: Beim Wechsel fragt das
Programm "Speichern / Verwerfen / Abbrechen". Bei einer Preisaenderung zeigt
es, wie viele offene Bestellungen und Kundensortimente betroffen sind;
"Änderungen anzeigen" listet den Preisverlauf.

Wichtig: Archivieren statt loeschen. Dadurch verschwinden Kunden oder
Produkte aus dem normalen Alltag, koennen aber bei einem Fehler ueber
"Wiederherstellen" zurueckgeholt werden. Nur unter Verwaltung -> "Daten
loeschen & zuruecksetzen" lassen sich Daten wirklich unwiderruflich loeschen - das ist bewusst
abgesichert (Bestaetigung plus Eintippen von "LOESCHEN").

## Excel-Import

Unter Verwaltung -> Import werden Stammdaten aus den Dateien "Artikel Liste
Preise.xlsx" und "Lieferkunden Liste.xlsx" gepruefte und uebernommen. Die App
liest diese Dateien nur, sie schreibt nichts in die Originaldateien zurueck.
Neue Kunden/Produkte werden angelegt, vorhandene anhand des Namens
aktualisiert; archivierte Kunden und deaktivierte Produkte bleiben so. Jede
Preis-, Pfand- oder Adressaenderung wird protokolliert und laesst sich
gezielt zuruecknehmen.

## Firmendaten & E-Rechnung

Ab 01.01.2027 muessen inlaendische B2B-Rechnungen als E-Rechnung (ZUGFeRD/
Factur-X) versendbar sein. Unter Verwaltung -> Firmendaten muessen dafuer
USt-IdNr, Steuernummer und IBAN echte Werte enthalten - erst dann laesst
sich der Schalter "E-Rechnung fuer neue Rechnungen aktivieren" einschalten.
Solange er aus ist, aendert sich am gewohnten Rechnungs-PDF nichts.

GiroCode: Unter Verwaltung -> Einstellungen laesst sich ein QR-Code zum
Bezahlen auf Rechnungen mit Zahlart Ueberweisung einschalten (Standard: aus).
Der Kunde scannt ihn mit der Banking-App; Empfaenger, IBAN, Betrag und
Rechnungsnummer sind dann ausgefuellt. Er erscheint nur mit echten
Firmendaten und einer IBAN mit gueltiger Pruefziffer; die Einstellung zeigt,
welches Konto im Code steht - bitte mit der Bankverbindung auf dem Briefbogen
vergleichen.

## Windows

Die App laeuft lokal auf einem Windows-PC. Der erste echte Einsatz sollte auf
einem einzelnen Rechner mit lokalen Daten erfolgen; ein NAS-Pfad oder ein
gemeinsam genutzter Ordner ist erst danach sinnvoll auszuprobieren.
Installation und Datenuebernahme: `docs/windows-installation.md`.


## Datensicherung

Unter Verwaltung -> Einstellungen "Beim Beenden sichern nach": Ist dort ein
Ordner (USB-Stick, NAS) eingetragen, legt das Programm beim Beenden eine
ZIP-Sicherung der Datenbank dort ab und behaelt die letzten 10. Ist das
Laufwerk nicht da, passiert nichts. Liegt die letzte Sicherung von Hand
laenger als 7 Tage zurueck, erinnert "Heute zu klären" daran.

Bei jedem Programmstart legt die App automatisch eine Kopie der Datenbank im
Ordner `data/backups` neben der Datenbank an. Aufbewahrt werden die Kopien
von heute, je Tag die letzte fuer 30 Tage und je Monat die letzte fuer 12
Monate.

Diese Kopien liegen auf demselben Rechner. Fuer den Ernstfall (Festplatte
defekt, Diebstahl) unter Verwaltung -> Sicherung "Jetzt sichern ..." nutzen
und einen USB-Stick oder ein anderes Laufwerk waehlen. Es entsteht eine
ZIP-Datei `Sicherung_Getraenke_<Datum>_<Uhrzeit>.zip` mit der geprueften
Datenbank und - wenn das Haekchen gesetzt ist - den Kundenordnern mit allen
Excel- und PDF-Dateien. Der Zielordner wird fuer das naechste Mal gemerkt;
die Seite zeigt, wann zuletzt von Hand gesichert wurde.

"Sicherung zurueckholen ..." spielt eine solche ZIP-Datei (oder eine Kopie aus
`data/backups`) wieder ein. Vorher sichert das Programm den aktuellen Stand;
danach muss es neu gestartet werden. Die Kundenordner werden dabei nicht
veraendert - wer Dateien aus der ZIP braucht, kopiert sie von Hand heraus.
