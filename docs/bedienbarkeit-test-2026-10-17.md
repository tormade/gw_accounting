# Bedienbarkeits-Test „60-jährige Büroperson“ (Stand 2026-10-17)

## Auftrag

Das ganze Programm so benutzen wie eine etwa 60-jährige Person, die ein wenig
mit Excel arbeitet (keine Formeln) und sich mit PCs nicht gut auskennt. Ziel:
Sie soll das ganze Programm nutzen können.

## Vorgehen

- Programm mit einer **Kopie der echten Datenbank** (861 Kunden, 698 Artikel)
  gestartet, eigener Ablageordner – die echten Daten und Ordner blieben
  unberührt.
- Fenster 1366 × 768 (typischer Laptop), echtes Stylesheet.
- Jeder Schritt per Maus/Tastatur-Simulation, nach jedem Schritt ein
  Bildschirmfoto, das aus Sicht der Person bewertet wurde. Geöffnete PDFs
  wurden abgefangen und als Bild geprüft.
- 14 Alltagsaufgaben: Startseite verstehen, Bestellung am Telefon aufnehmen
  (mit Pfandrückgabe und Tippfehler), Lieferschein erstellen und drucken,
  Rücklauf abrechnen (Menge korrigiert), Rechnung drucken, Zahlung mit
  Skonto-Rest, Anrufliste, Tagesdruck, Zahlart nachtragen, neuen Kunden
  anlegen, Preis ändern, Rechnung stornieren, Sicherung auf USB-Stick, Suche
  ohne Umlaute, Hilfe, Auswertungen, Stammkunde bestellt wieder, mitten in
  der Bestellung wegklicken.

## Was gut funktioniert

- **Hauptweg Stammkunde:** Kunde suchen → „Bestellung neu“ → letzte Mengen
  sind vorbelegt, aktueller Preis schon drin. Genau wie gewünscht.
- Bestellkarte, Rechnungskarte und Lieferscheinkarte sind klar gegliedert;
  Summen, Status-Plaketten und Verlauf sind auf einen Blick verständlich.
- Mengen lassen sich wie in Excel direkt in der Liste ändern (Doppelklick,
  Zahl, Enter), die Summe rechnet sofort mit.
- Zahlung erfassen: kleiner Dialog; bei zu wenig Geld erscheint von selbst
  „Rest 0,80 € ausbuchen: Skonto“. Danach klar „Bezahlt“.
- Anruf erledigt: verständlicher Dialog, „Nicht erreicht“ setzt den nächsten
  Kontakt auf den nächsten Bürotag.
- Preis ändern mit Änderungsverlauf und „Änderung zurücknehmen“.
- Stornieren: verständliche Rückfrage, danach ist alles Unpassende grau.
- Auswertungen und Rechnungsausgangsbuch sind für Excel-Kundige gut lesbar.
- Rückfragen vor dem Erstellen fassen den Beleg zusammen (Positionen,
  Pfand, Lieferpauschale, Gesamt).

## Befunde

Spalte „Stand“: behoben = in diesem Durchgang umgesetzt; offen = braucht
Thomas' Entscheidung oder Daten.

### A. Fehler (die Person kommt nicht weiter oder verliert Arbeit)

| Nr | Befund | Stand |
|----|--------|-------|
| A1 | **Angefangene Bestellung geht beim Klick in die Seitenleiste ohne Rückfrage verloren** (z. B. mitten im Telefonat auf „Übersicht“). Die Schutzabfrage gab es nur beim Knopf „Zurück“. | behoben – Seitenleiste und Strg+1…6 fragen „Speichern / Verwerfen / Abbrechen“ (Bestellung, Kunden- und Artikelformular) |
| A2 | **Seite wird leer** nach „Jetzt sichern“: Der lange Pfad der Sicherungsdatei ließ die Seitenbreite immer weiter wachsen (rechnerisch 1,5 Mio. Pixel), der Inhalt lag außerhalb des Bildschirms. Betrifft jede Seite mit einer sehr langen, nicht umbrechbaren Zeile. | behoben – Ränder nehmen nur freien Platz; Sicherungsmeldung zeigt nur Dateiname und Ordner; Statuszeilen brechen um |
| A3 | **Englische Knöpfe „Yes / No“** in Rückfragen (z. B. „Trotzdem speichern?“, „Trotzdem erstellen?“). | behoben – deutsche Qt-Übersetzung („Ja/Nein“, „Abbrechen“, Dateidialog „Auswählen“) |
| A4 | **Suche ohne Umlaute findet nichts:** „muller anita“ findet „Müller Anita“ nicht, „Mueller“ liefert fremde Treffer. Mehrere Wörter („Lindenstr Unterschleißheim“) finden nichts. | behoben – gemeinsame tolerante Suche in allen Suchfeldern und Listen |
| A5 | Eine Position mit **Menge 0** wird ohne Hinweis übernommen. | behoben – Meldung „Bitte eine Menge eintragen“, Cursor ins Mengenfeld |
| A6 | **Neuer Kunde lässt sich nicht speichern**, solange „Kundenordner“ leer ist – die Person weiß nicht, was dort hingehört. Bei allen bestehenden Kunden ist es „Kunden/<Name>“. | behoben – leerer Kundenordner wird zu „Kunden/<Name>“ |
| A7 | **Lieferhinweis des Kunden** („Rückgebäude“) steht weder auf dem Lieferschein noch auf der Ladeliste – der Fahrer sieht ihn nicht. | behoben – Ladeliste zeigt den Lieferhinweis und das Telefon. Auf den Lieferschein des Kunden kommt der Hinweis nur, wenn man ihn bewusst einträgt: Die „Lieferhinweise“ stammen aus den Bemerkungen der Lieferkunden-Liste und enthalten auch interne Notizen (z. B. 140 × „meldet sich“) |
| A8 | Rechnung steht auf **„Teilbezahlt“, obwohl noch der volle Betrag offen ist** (Altdaten aus einem früheren Weg ohne Betrag). | behoben – Datenreparatur (Migration 13): „teilbezahlt“ ohne Zahlung → „offen“ |

### B. Hürden (die Person kommt weiter, aber nur mit Raten oder Hilfe)

| Nr | Befund | Stand |
|----|--------|-------|
| B1 | **Nach dem Erstellen fehlt der Weg zum Drucken:** Nach dem Lieferschein landet man auf der Bestellung (kein Druck-Knopf), nach der Rechnung auf der Übersicht – ohne sichtbare Bestätigung. | behoben – nach dem Erstellen öffnet die Belegkarte mit Meldung „Zum Ausdrucken auf „PDF / Drucken“ klicken“; Meldungen bleiben 6 statt 3 Sekunden |
| B2 | Der Knopf heißt nur **„PDF“** – dass man so druckt, muss man wissen. | behoben – Knopf heißt „PDF / Drucken“ |
| B3 | Auf der Bestellkarte ist **„Ändern“ der rote Hauptknopf**, obwohl der nächste Schritt „Lieferschein erstellen“ bzw. „Rücklauf abrechnen“ ist. | behoben – rot ist immer der nächste Schritt (Lieferschein erstellen / Rücklauf abrechnen) |
| B4 | Derselbe Schritt heißt einmal **„Leere Bestellung starten“**, einmal **„Bestellung neu“**, in der Liste „Neue Bestellung“. | behoben – überall „Neue Bestellung“ |
| B5 | **Kein Knopf „Neuer Kunde“** auf der Kundenseite; in der Verwaltung heißt die Kachel „Kunden bearbeiten – Adressen … ändern“ (vom Anlegen steht dort nichts). | behoben – „Neuer Kunde“ oben auf der Kundenseite; Kachel „Kunden anlegen und bearbeiten“ |
| B6 | Im Kundenformular stecken **Telefon und Zahlart im zugeklappten Bereich** „Weitere Kundendaten“ – gerade die Zahlart braucht jede Rechnung. | behoben – Telefon und Zahlart im Hauptteil des Formulars |
| B7 | Nach „+ Artikel hinzufügen“ bzw. „+ Pfand zurück erfassen“ öffnet sich die Eingabe **unterhalb des Bildschirmrands**; die Trefferliste ist nicht zu sehen. Bei offener Artikel- und Pfandeingabe stehen **zwei Felder „Menge“** untereinander. | behoben – Eingabe rückt ins Bild, Cursor im Suchfeld; Pfand-Eingabe schließt die Artikel-Eingabe; Feld heißt „Kisten zurück“ |
| B8 | Rechnungsliste: **„Liste als Excel“ und „Exportieren“** nebeneinander – Unterschied unklar. | behoben – Knopf heißt „Als CSV-Datei“ mit Erklärung |
| B9 | „Neue Bestellung“ in der Bestellliste führt zur Kundenseite, auf der noch der **alte Suchtext** steht; die Karte sagt „Kunde auswählen“. | behoben – leere Suche, Überschrift „Neue Bestellung: Kunde wählen“ |
| B10 | Hilfe erklärt den Ablauf, aber **nicht „Wie drucke ich?“ und „Wie lege ich einen Kunden an?“**. | behoben – Hilfe erklärt Drucken, Neuer Kunde und die Begriffe Rücklauf, Rest ausbuchen, Stornieren |
| B11 | Im Lieferschein-Dialog steht ein **veralteter Satz** („… danach Excel oder PDF erstellen“). | behoben – „Positionen aus der Bestellung übernommen. Bitte prüfen und unten erstellen.“ |
| B12 | Überfällige Anrufe (Fällig 08.10.) sind in der Anrufliste **nicht hervorgehoben**. | behoben – „seit 15.10.2026“ in Rot |
| B13 | Kleinigkeiten: „1 Bestellungen“; Seitenleiste springt beim Bearbeiten von Kundendaten auf „Verwaltung“. | „1 Bestellung“ behoben; Seitenleiste bei Kundendaten bleibt bewusst auf „Verwaltung“ (dort liegen die Stammdaten) |

### C. Braucht Entscheidung oder Daten (nicht umgesetzt)

| Nr | Befund | Vorschlag |
|----|--------|-----------|
| C1 | **845 aktive Kunden haben einen überfälligen „nächsten Kontakt“** (Daten aus der Lieferkunden-Liste vom Juni). Die Anrufliste zeigt bewusst nur die letzten 14 Tage – **die übrigen ~840 Kunden tauchen nirgends mehr zum Anrufen auf** und würden vergessen. | Einmalig neu verteilen (z. B. ab heute gleichmäßig über die nächsten Wochen) oder eine eigene Liste „Überfällig“. |
| C2 | **Bei allen Kunden fehlt die Zahlart.** Jede Rechnung hat deshalb keinen Zahlungshinweis (kein „zahlbar bis“, kein Lastschrifttext), überall steht die rote Warnung. | Zahlart aus den Kunden-Excel-Dateien übernehmen (Onboarding) oder gesammelt nachtragen. |
| C3 | Die **Pfandarten zur Auswahl sind nur 1,50 / 3,10 / 4,50 €**. In der Artikelliste kommen aber auch 3,30 € (102 Artikel), 2,40 € (55), 3,42 €, 5,10 € … vor. | Welche Pfandstufen gibt es wirklich? Dann Auswahl anpassen. |
| C4 | Fachbegriffe: „Rücklauf“, „ausbuchen“, „offener Posten“, „Kundenordner“. Für Büroleute im Betrieb vermutlich bekannt. | Beibehalten, in der Hilfe kurz erklären. |
| C5 | Hinweise zur E-Rechnung („Prüfziffer“, „USt-IdNr.“) erscheinen bei jeder Rechnung, solange Testdaten im Firmenprofil stehen. | Verschwinden mit echten Firmendaten. |

## Nachtest nach den Korrekturen

Mit frischer Kopie der echten Daten erneut durchgespielt: Suche „muller anita“
findet „Müller Anita“; Artikel-Eingabe rückt ins Bild; Menge 0 wird
abgefangen; Pfand-Eingabe mit „Kisten zurück“; Wegklicken mitten in der
Bestellung fragt „Speichern / Verwerfen / Abbrechen“, Rückfrage „Ja / Nein“;
Bestellkarte zeigt „Lieferschein erstellen“ rot; nach dem Erstellen öffnet der
Lieferschein mit „PDF / Drucken“, der Lieferhinweis steht auf der Ladeliste;
„Neuer Kunde“ lässt sich ohne Kundenordner speichern; nach „Jetzt sichern“
bleibt die Seite im Fenster. Nachweis: 722 Tests grün, davon 22 neue in
`tests/test_bedienbarkeit_2026_10_17.py`.

## Ergebnis

Mit den Korrekturen kann die Person alle Alltagsaufgaben allein erledigen:
Kunde finden (auch ohne Umlaute), Bestellung aufnehmen, Lieferschein und
Rechnung erstellen und drucken, Zahlung eintragen, Anrufliste abarbeiten,
Kunden anlegen, Preise ändern, stornieren, sichern. Offen bleiben die Punkte
unter C – vor allem C1 (840 vergessene Wiedervorlagen) und C2 (Zahlart fehlt
bei allen Kunden) sollten vor dem echten Einsatz entschieden werden.
