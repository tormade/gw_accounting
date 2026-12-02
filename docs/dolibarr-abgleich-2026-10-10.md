# Abgleich mit Dolibarr: Bedienung, Belegfluss, Artikel (Stand 2026-10-10)

Auftrag: Dolibarr (Open-Source-ERP) als Vorbild ansehen und pruefen, was die
Winklmeier-Software stabiler und "fertiger" macht - **ohne** die festgelegten
Prozesse zu aendern. Massstab bleiben `docs/zielbild.md`, `docs/ux-leitlinien.md`
und `AGENTS.md`.

Uebernommen werden nur Konzepte, kein Code (Dolibarr ist PHP/GPL).

## Leitplanken, die nicht angetastet werden

| Winklmeier-Prinzip | Folge fuer die Dolibarr-Ideen |
|---|---|
| Hauptweg startet beim Kunden (Kunde -> letzte Mengen -> Bestellung -> Beleg) | Keine Dolibarr-Modulmenues ("Handel", "Fakturierung"). Die Sidebar bleibt. |
| Nummern werden vorgeschlagen, bleiben aber frei ueberschreibbar | **Kein** starrer Nummernkreis wie in Dolibarr. Stattdessen Pruefung beim Erzeugen (doppelt? Luecke? Format?). |
| Lieferschein -> Ruecklauf -> Rechnung | Passt genau zu Dolibarr "Auftrag -> Versand -> Rechnung". Die Rechnung soll aus dem Lieferschein entstehen. |
| Stammdaten archivieren statt loeschen | Wie Dolibarr ("Nicht mehr verkaufen" statt Loeschen, sobald benutzt). |
| Klein bleiben, kein ERP | Kein Lager, keine Angebote, keine Benutzerrechte, kein extra "Freigeben"-Klick. |
| Excel + PDF im Kundenordner, Excel bearbeitbar, PDF verbindlich | Bleibt. Dolibarr erzeugt Dokumente aus dem gespeicherten Beleg; das tut der Snapshot schon. |

## Wie Dolibarr durchleitet - und was davon passt

1. **Objektkarte mit Statusplakette.** Jeder Auftrag/jede Rechnung hat oben
   Nummer + farbigen Status ("Entwurf", "Freigegeben", "Bezahlt"). Darunter die
   Daten, ganz unten die Aktionen.
   -> **Passt.** Bestellungen und Belege bekommen eine sichtbare Statusplakette
   (geplant / Lieferschein raus / Ruecklauf offen / berechnet / bezahlt /
   storniert).
2. **Nur erlaubte Aktionen sind klickbar.** Dolibarr zeigt z. B. "Aendern" bei
   einer bezahlten Rechnung ausgegraut mit Tooltip "Bereits bezahlt".
   -> **Passt sehr gut** zum Ziel "keine Fehlbedienung". Heute erscheint z. B.
   bei einer berechneten Bestellung nur eine Ja/Nein-Frage.
3. **Verknuepfte Belege.** Auf jeder Karte ein Block "Verknuepfte Objekte":
   Auftrag <-> Versand <-> Rechnung, anklickbar.
   -> **Passt.** In Bestellung, Lieferschein und Rechnung jeweils eine Zeile
   "Gehoert zu: Bestellung AUF-..., Lieferschein LS-..., Rechnung RE-...".
4. **Folgebeleg wird aus dem Vorgaenger kopiert.** "Rechnung erstellen" am
   Versand uebernimmt dessen Positionen.
   -> **Passt und behebt einen Fehler** (siehe B.2).
5. **Bestaetigungsdialog mit Zusammenfassung** vor allem Unumkehrbaren
   ("Rechnung RE-... ueber 186,38 EUR an Metzgerei Karl erzeugen?").
   -> **Passt.** Heute kommt die Rueckfrage nur bei der Sofort-Rechnung.
6. **Gutschrift statt Loeschen.** Eine freigegebene Rechnung ist nicht mehr
   loeschbar, nur stornierbar.
   -> **Passt**, mit einer Vereinfachung: Bei Winklmeier *ist* "Rechnung
   erzeugen" die Freigabe. Ein extra "Freigeben"-Klick wie in Dolibarr waere
   ein neuer Prozessschritt und wird **nicht** eingefuehrt.
7. **Listen mit Suchzeile je Spalte, Statusfilter, gemerkte Filter.**
   -> **Teilweise.** Eine einzige Suchzeile ueber der Artikelliste und ein
   Filter "aktiv/archiviert" reichen. Spaltenfilter waeren zu viel.
8. **Artikelkarte mit Reitern** (Preise, Preisverlauf, "Wird verwendet in").
   -> **Teilweise.** Der Preisverlauf existiert schon als Aenderungsprotokoll,
   ist aber nicht sichtbar. "Wird verwendet in N Kundensortimenten / offenen
   Bestellungen" hilft beim Preisaendern und Archivieren.
9. **Zahlungen als eigene Eintraege, Restbetrag automatisch.**
   -> **Passt** (offene Posten, Teilzahlung).
10. **Modulmenues, Rechteverwaltung, Lager, Angebote, Projekte.**
    -> **Passt nicht.** Bleibt draussen.

## A. Artikel anlegen, bearbeiten, archivieren - Befunde

Gepruefte Dateien: `ui/product_panel.py`, `services/product_service.py`.

**Fehler (Korrektur ohne Abwaegung):**

1. **Preis mit Punkt wird verhundertfacht.** `_parse_euro_cents` entfernt jeden
   Punkt: Die Eingabe `12.99` ergibt **1299,00 EUR** (nachgeprueft). Dieselbe
   Funktion steckt in `order_panel.py` und `document_workflow_panel.py`.
   Wer am Ziffernblock den Punkt tippt, setzt still einen falschen
   Zentralpreis, und der wirkt sofort auf alle offenen Bestellungen.
2. **Speichern ueberschreibt die Einheit mit "Menge"** und loescht
   `source_file`/`source_row`. Das Formular hat kein Einheitenfeld, schickt
   aber immer `unit="Menge"`. Beim Import gelesene Einheiten gehen beim
   ersten Bearbeiten verloren und werden ins Protokoll geschrieben.
3. **Ungueltige Eingaben ohne Rueckmeldung.** `abc` oder ein negativer Preis
   werfen eine Ausnahme ohne Meldung. Fuer die Nutzerin "passiert einfach
   nichts".
4. **Deaktivieren trifft ggf. den falschen Artikel.** Die Aktion nimmt den
   *zuletzt ins Formular geladenen* Artikel vor der markierten Zeile. Wer A
   bearbeitet, dann B markiert und "Deaktivieren" klickt, deaktiviert A.
   Ohne Rueckfrage.

**Bedienluecken:**

5. Keine Suche in der Artikelliste (bei Hunderten Artikeln).
6. Keine Pruefung auf doppelte Namen oder Artikelnummern.
7. Ungespeicherte Aenderungen gehen beim Laden eines anderen Artikels still
   verloren.
8. Der Haken "Aktiv" und der Knopf "Deaktivieren" machen dasselbe - zwei Wege,
   ein Ergebnis. Der Haken soll weg.
9. Preisaenderung ohne Hinweis auf Folgen. Laut Invariante 3 gilt der neue
   Preis fuer alle noch nicht berechneten Bestellungen. Vorschlag nach
   Dolibarr-Muster: "Neuer Preis gilt fuer 12 offene Bestellungen und 48
   Kundensortimente. Uebernehmen?"
10. Der Preisverlauf existiert im Protokoll, ist aber nirgends sichtbar.

## B. Bestellung -> Lieferschein -> Ruecklauf -> Rechnung - Befunde

Gepruefte Dateien: `ui/order_panel.py`, `ui/document_workflow_panel.py`,
`services/order_service.py`, `services/document_service.py`.

**Fehler:**

1. **Belege nutzen den alten Bestellpreis statt des Zentralpreises.** Beim
   Oeffnen einer Bestellung im Lieferschein-/Rechnungsfenster fuellt
   `select_order` die Tabelle mit `line.unit_price_cents` (Preis bei
   Bestellaufnahme). `resolve_line_unit_price` wird dort nicht genutzt.
   Das verletzt Invariante 3: Aendert sich der Zentralpreis zwischen Bestellung
   und Beleg, steht der alte Preis auf der Rechnung.
2. **Die Rechnung aus dem Ruecklauf ignoriert den Lieferschein.** Auch
   "Ruecklauf bearbeiten und Rechnung erstellen" fuellt aus der *Bestellung*,
   nicht aus dem Lieferschein-Snapshot. Am Lieferschein erfasste Korrekturen
   ("nur 4 statt 5 Kisten") muessen erneut eingetippt werden, sonst stimmt
   die Rechnung nicht.
3. **Eine berechnete Bestellung laesst sich aendern.** Nach "Ja" wird die
   Bestellung geaendert. Die Meldung sagt "Dateien bitte neu erstellen",
   die Rechnungsnummer ist aber belegt ("bereits vorhanden"). Eine Sackgasse.
4. **Die Lieferpauschale wird beim Neu-Erzeugen falsch.** Siehe
   `document_archive_service.regenerate_document_asset`: Der Betrag wird nicht
   weitergereicht, also immer 3,90 EUR, auch in der E-Rechnung.
5. **Dateien werden vor dem Speichern in der Datenbank geschrieben.** Ein Fehler
   dazwischen hinterlaesst Dateien ohne Datensatz oder umgekehrt.
6. **Der DATEV-Ordner haengt vom Startordner ab** (`Path.cwd()/outputs/...`).
   Unter Windows per Verknuepfung gestartet landet er an einer
   unvorhersehbaren Stelle.
7. **Die Faelligkeit wird zweimal berechnet.** Einmal in der UI (+7 Tage, im
   Hinweistext), einmal im Kern (`faelligkeitsdatum`). Bei einer Aenderung
   laufen beide auseinander.
8. **Positionen ohne Artikelbezug fallen still weg** (`continue` in
   `_order_lines_from_table`).
9. Bestellung archivieren ohne Rueckfrage, auch wenn sie schon berechnet ist.
10. Fehlermeldungen sind teils technisch (`invalid literal for int()`).

**Bedienluecken:**

11. Drei Erzeugen-Knoepfe (nur Excel / nur PDF / beides). Dolibarr kennt nur
    einen. Vorschlag: ein Hauptknopf "Lieferschein erstellen" bzw. "Rechnung
    erstellen" (immer Excel + PDF). Das einzelne Neu-Erzeugen gehoert ins
    Belegarchiv.
12. Kein sichtbarer Status und keine Verknuepfung der Belege (siehe Dolibarr 1-3).
13. Rechnungen sind ueber Verwaltung -> Datenbank hart loeschbar. Das
    widerspricht der GoBD. Ersatz: "Rechnung stornieren" (Gutschrift mit
    eigener Nummer, offener Posten wird ausgeglichen).

## C. Belegnummern - im Rahmen der Winklmeier-Regel

Die Regel "vorgeschlagen, frei ueberschreibbar, das Programm zaehlt weiter"
bleibt. Ergaenzt wird nur eine Pruefung beim Erzeugen:

- doppelte Nummer -> klare Meldung *vor* dem Schreiben (zusaetzlich als
  Unique-Regel in der Datenbank),
- Nummer weicht vom Vorschlag ab (Luecke oder Ruecksprung) -> gelbe
  Hinweiszeile, kein Blockieren,
- nach dem Erzeugen ist die Rechnungsnummer gesperrt.

## Umsetzungsplan

**Stufe 1 - Fehler beheben (keine Prozessaenderung)**
A.1-A.4, B.1, B.2, B.4-B.8. Jeweils zuerst ein Test, der den Fehler zeigt.
Eine gemeinsame Eurobetrag-Eingabe fuer alle drei Fenster statt dreier Kopien.

**Stufe 2 - Fuehrung nach Dolibarr-Muster (gleicher Prozess, weniger Fehlbedienung)**
Statusplakette und statusabhaengige Aktionen (B.3, B.9, B.12), Block
"Gehoert zu", Bestaetigung mit Zusammenfassung, ein Hauptknopf je Beleg (B.11),
Artikelliste mit Suche, Duplikat-Pruefung, Warnung bei ungespeicherten
Aenderungen und Preisaenderungs-Hinweis (A.5-A.9).

**Stufe 3 - Abschluss**
Stornierung/Gutschrift statt Loeschen (B.13), Zahlungen mit Betrag und
Restbetrag, sichtbarer Preisverlauf, Nummernpruefung (C), Datenbank-Sicherung
und versionierte Updates.
