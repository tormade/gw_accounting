# Kritische Analyse und Plan Richtung "Apple-like" (Stand 2026-08-22)

Diese Analyse prüft den tatsächlichen Code- und Dokustand (nicht nur die Absichtserklärungen
in `FORTSCHRITT.md`) gegen die Frage: Kommt ein Excel-Umsteiger zurecht, ist alles durchdacht,
funktioniert es korrekt, und was fehlt bis zu einer wirklich "apple-like" Software?

Grundlage: vollständige Codesichtung von `src/getraenkeladen_tool`, Testlauf (`pytest`, 384/384
grün, Stand 22.08.), Abgleich mit `docs/zielbild.md`, `docs/winklmeier-office-2.0-masterplan.md`,
`docs/a11y-ux-audit-2026-07-05.md`, `docs/automationen-roadmap.md`,
`docs/branchenvergleich-it-tour-deloma-2026-07.md` und der Commit-Historie bis `5ee932e`.

## Gesamturteil

Fachlich ist die App inzwischen deutlich reifer als der Durchschnitt eines Individualprojekts in
diesem Stadium: Belegkette, Preislogik, Pfandstufen, Onboarding/Import und Automationen sind mit
384 grünen Tests, Golden-File-Tests gegen echte Kunden-Excel-Dateien und mehreren dokumentierten
60+-UATs solide abgesichert. Das ist keine Behauptung, sondern in `FORTSCHRITT.md` durchgängig mit
konkreten Testzahlen und UAT-Ergebnissen belegt.

Das größte Risiko liegt nicht mehr in der Fachlogik, sondern in zwei anderen Stellen:

1. **Design-Thrashing statt Konvergenz.** Die Oberfläche wurde seit Projektstart mindestens
   sechsmal grundlegend neu ausgerichtet (Kundenordner-first → Aufgaben-Navigation
   Arbeiten/Rechnungen/Verwaltung → "Betriebs-Cockpit" → verworfen → "Winklmeier Office 2.0 /
   Apple-like" → jetzt am 29.07. erneut verworfen zugunsten einer rot-schwarz-weißen
   "Objektnavigation" nach Vorbild einer vom Nutzer gebauten "Horizons"-App). Jede Iteration hat
   die Bedienung objektiv verbessert, aber es gab noch **keinen einzigen Realtest auf der
   Zielplattform Windows** und **keine EXE-Paketierung** – alle 60+-UATs liefen auf dem
   Mac-Entwicklungsrechner. Das ist das eigentliche Risiko: Die App wird seit Wochen poliert, ohne
   dass die Zielperson (Büro-/Thekennutzer bei Winklmeier) sie je in echt gesehen hat.
2. **Dokumentation ist der Codeänderung hinterher.** `CONTEXT.md` beschreibt noch die alte
   3-Bereiche-Navigation `Arbeiten / Rechnungen / Verwaltung`, der Code (`main_window.py`) nutzt
   seit dem 29.07. aber `Übersicht / Kunden / Aufträge / Lieferscheine / Rechnungen / Verwaltung`.
   `docs/automationen-roadmap.md` führt "Nächste Beleg-Nummer vorschlagen" noch unter Priorität 1
   als offen, obwohl `FORTSCHRITT.md` das bereits als umgesetzt vermerkt. Die vier letzten Commits
   (`4df5c1c`, `16385ef`, `9cfd0df`, `5ee932e`) fehlen komplett in `FORTSCHRITT.md`. Für ein
   Projekt, das so stark auf Doku-getriebene Nachvollziehbarkeit setzt, ist das eine Lücke, die
   sich schnell schließen lässt, aber sonst Fehlentscheidungen auf Basis veralteter Doku begünstigt.

## 1. Wie ist die Bedienung aktuell umgesetzt?

Aktuelle Hauptnavigation (`src/getraenkeladen_tool/ui/main_window.py:34`): sechs Bereiche in
einer linken Sidebar, objektorientiert statt aufgabenorientiert:

`Übersicht → Kunden → Aufträge → Lieferscheine → Rechnungen → Verwaltung`

- **Übersicht** (`work_start_panel.py`): Kundensuche plus offene Lieferschein-Rückläufe. Guter,
  klar geführter Einstieg.
- **Kunden** (`customer_folder_panel.py`): Kundenakte mit Segmentleiste `Übersicht / Bestellungen
  / Dateien`, Inspector zeigt nur tatsächlich mögliche Aktionen. Frisch entrümpelt (Commit
  `9cfd0df`), wirkt am durchdachtesten.
- **Aufträge** (`order_panel.py`, 1458 Zeilen – die mit Abstand größte UI-Datei): Bestellaufnahme
  mit Mengenliste, Pfand-Rückgabe, Belegaktionen. Fachlich stark (Vorbefüllung aus Sortiment/letzter
  Bestellung, Plausibilitätsprüfung, Kontextmenüs zum Kopieren von Positionen), aber immer noch die
  komplexeste Einzelseite der App.
- **Lieferscheine**: Belegliste plus Rücklauf-Werkstatt in einem Zustands-Stack, gerade entzerrt
  (Commit `5ee932e`).
- **Rechnungen** (`report_panel.py`): **hier klafft die größte Lücke zwischen Anspruch und
  Umsetzung** – siehe Abschnitt 3.
- **Verwaltung**: Startkachel-Seite, dahinter Kunden-Stammdaten, Artikel-Stammdaten, Prüfpunkte,
  Import, Belegarchiv, Datenbank & Zurücksetzen.

Bemerkenswert: Es gibt **zwei verschiedene "Kunden"-Bereiche** – den Kundenordner-Arbeitsplatz in
der Hauptnavigation (`customer_folder_panel.py`, operativ: Bestellung starten) und die
Kunden-Stammdaten unter Verwaltung (`customer_panel.py`, Adresse/Kontakt/Zahlart pflegen). Für
jemanden, der aus Excel kommt und dort "Kunde" mit "eine Zeile in einer Tabelle" gleichsetzt, ist
das nicht selbsterklärend. Es sollte an mindestens einer Stelle sichtbar verlinkt sein
("Stammdaten dieses Kunden bearbeiten" im Inspector der Kundenakte).

Der frühere globale Header mit grober Suche wurde bewusst entfernt (`FORTSCHRITT.md:99`), weil er
nicht wirklich funktionierte. Das ist ehrlicher als eine Suche, die nur vorgibt zu suchen – aber
es bedeutet: Es gibt aktuell **keine einzige globale "Finde irgendwas"-Suche** mehr. Ein
Excel-Umsteiger, der Strg+F gewohnt ist, muss wissen, in welchem der sechs Bereiche er suchen muss.

## 2. Excel-Umsteiger: kommt man zurecht?

Kurz: **Ja, mit hoher Wahrscheinlichkeit besser als in den meisten Individualprogrammen**, weil
genau diese Frage seit Wochen wiederholt mit echten 60+-Personas durchgespielt und nachgeschärft
wurde (siehe `FORTSCHRITT.md`, mehrfach "60+-UAT", "wenig IT-affiner Erstnutzer"). Konkrete
Belege dafür im Code:

- Vorbefüllte Mengenlisten statt Leerformular (`prefill_order_lines_from_customer_assortment`,
  `order_panel.py:706`).
- Sichtbare Warnungen vor stillen Fehlern: Plausibilitätsprüfung vor dem Speichern
  (`confirm_automation_warnings`), Preisabweichungs-Dialog (`confirm_price_mismatch`).
- Klartext-Status statt technischer Codes (siehe `CONTEXT.md`, Abschnitt "Sichtbarer Status").
- Erzwungene helle Palette, damit macOS/Windows-Systemdarkmode Tabellen nicht unlesbar macht
  (`FORTSCHRITT.md:46`).

Was einem Excel-Umsteiger aber wahrscheinlich noch schwerfällt:

- **Kein Freitext-Zellen-Editieren.** In Excel tippt man einfach in eine Zelle. Hier ist vieles
  über Formulare/Dialoge/Picker gelöst – bewusst, um Fehler zu vermeiden, aber es ist ein anderes
  mentales Modell und braucht die erste Einarbeitung.
- **Kein Undo.** Es gibt keinen `QUndoStack`, keine Tastenkürzel (`grep` auf `QShortcut` im
  gesamten `ui`-Ordner: 0 Treffer). Ein Excel-Umsteiger drückt reflexhaft Strg+Z – das tut in
  dieser App nichts. Stattdessen gibt es nur den harten Weg über "Verwaltung → Datenbank &
  Zurücksetzen", der bewusst mit Sicherheitsabfragen abgeriegelt ist. Für versehentliche
  Einzelfeld-Korrekturen fehlt eine leichte Rücknahme.
- **Zwei Kunden-Konzepte** (siehe oben) sind erklärungsbedürftig.
- **Rechnungen-Seite ist noch keine "eine Aufgabe pro Seite"** – siehe unten, das ist im Alltag
  vermutlich die Seite mit der höchsten Nutzungsfrequenz (Zahlungen prüfen), also besonders
  relevant für die Excel-Analogie ("offene Posten-Liste").

## 3. Ist alles durchdacht, oder fehlen Funktionen?

Die Produktdokumentation selbst benennt die fachlichen Lücken schon sehr genau
(`docs/branchenvergleich-it-tour-deloma-2026-07.md`); ich habe das gegen den Code verifiziert statt
nur die Doku zu zitieren:

| Baustein | Geprüfter Codebefund |
| --- | --- |
| SEPA-/Überweisungs-Banklauf-Export | Kein Treffer für CSV-Export von fälligen Posten; `zahlung.py` erkennt SEPA nur für Fußtexte, keine Exportfunktion. Fehlt wirklich. |
| Tagesliste/Ladeliste für Fahrer | Kein Treffer für "Ladeliste"/"Tourenplan" im Code. Nur Datenfelder (`tour_area`, `delivery_slot`) vorhanden, keine Ansicht/kein Druck. Fehlt wirklich. |
| Lieferpauschale-Automatik ab 6 Trägern | Bestätigt manuell, kein automatischer Trigger im Code. |
| Anrufliste/Wiedervorlage | `next_contact_date` wird importiert, aber keine UI-Liste dafür gefunden. |
| Leergutkonto je Kunde | Nicht vorhanden, bewusst als "Kandidat für später" vermerkt – nachvollziehbar zurückgestellt. |
| E-Mail-Versand aus der App | Bewusst nicht umgesetzt (Zielbild "bewusst später") – konsistent. |
| Windows-Paketierung/EXE-Test | Skript vorhanden (`scripts/package_windows.ps1`), aber laut `FORTSCHRITT.md` letzte Zeile explizit noch nicht durchgeführt. |

Das ist alles bereits als "beschlossene Pipeline, noch nicht umgesetzt" dokumentiert – insofern
nichts Neues, aber die Codesichtung bestätigt: Es ist wirklich nichts davon heimlich schon fertig
oder halb angefangen liegen geblieben. Sauberer Rückstand, keine Bauruine.

**Neu identifiziert (nicht in der bestehenden Doku):**

- Kein Tastatur-Zugang für Kernaktionen (kein `QShortcut` im gesamten UI-Code). Für eine Software,
  die "apple-like" werden soll, ist das ein Muss – macOS-/Windows-Nutzer erwarten mindestens
  Strg/Cmd+S, Enter zum Bestätigen, Esc zum Abbrechen.
- `setAccessibleName`/`setAccessibleDescription` wird nur in 3 von 20 UI-Dateien verwendet – der
  a11y-Audit vom 05.07. hat das als P2-Punkt #10 vermerkt, es ist seither nicht spürbar
  vorangekommen.
- `report_panel.py` enthält weiterhin `seed_demo_data()` als aufrufbare Aktion in der
  Produktionsseite "Rechnungen" – der a11y-Audit forderte explizit, Demodaten nur im
  Test-/Entwicklermodus zu zeigen; das ist die einzige P1-Empfehlung aus dem Audit, die noch
  nicht umgesetzt ist (die anderen vier – Bestellaufnahme, Belegdialoge, Prüfpunkte, Kundenakte,
  Belegarchiv – sind laut Commit-Historie inzwischen abgearbeitet).

## 4. Ist alles funktionell und korrekt umgesetzt?

- `pytest`: **384 von 384 Tests grün** (lokaler Lauf, 22.08., ca. 62 s).
- `compileall` wird laut `FORTSCHRITT.md` regelmäßig als Zusatznachweis mitgeführt.
- Die fachlich heikelste Stelle – zentraler Artikelpreis vs. Kunden-Excel-Altpreis, Pfandstufen,
  Lieferpauschalen-Übernahme vom Lieferschein auf die Rechnung – ist mit Golden-File-Tests gegen
  eine echte Kunden-Datei (Metzgerei Karl) abgesichert. Das ist ein ungewöhnlich hohes
  Absicherungsniveau für ein Solo-/Kleinprojekt.
- Einzige tatsächlich offene Korrektheitsfrage laut eigener Doku: Excel-Fortschreibung wurde noch
  nicht "im nächsten UAT mit echten Kundenordnern visuell gegen Originalausdruck" geprüft
  (`FORTSCHRITT.md`, Abschnitt "In Arbeit"). Das ist der einzige verbliebene Nachweis, der noch
  aussteht, bevor man von "fachlich fertig geprüft" sprechen kann.

**Fazit Korrektheit:** technisch sehr solide, keine Hinweise auf stille Bugs. Das eigentliche
Risiko ist nicht Korrektheit, sondern fehlender Realitätstest auf Windows (siehe Gesamturteil).

## 5. Automatisierung und Arbeitserleichterung: was geht noch?

Bereits umgesetzt (Auszug, mit Fundstelle geprüft): Kunden-Schnellstart, Dublettenwarnung,
Plausibilitätsprüfung vor dem Speichern, Belegprüfung nach Export, Kundenordner-Excel-Scan,
Zahlungshinweis-Vorschau, Monatsabschluss-Checks, typische Mengen als Vorschlag,
Beleg-/Bestellnummernvorschlag, Arbeits-Cockpit-Service (`services/automation_service.py`,
`services/workload_service.py`).

Konkrete nächste Automationen mit dem besten Aufwand/Nutzen-Verhältnis:

1. **Rechnungen-Seite entflechten und dabei "Fällig/überfällig" prominent nach oben** – bringt
   sofortigen Nutzen für die tägliche Zahlungskontrolle, kein neues fachliches Konzept nötig.
2. **SEPA-/Überweisung-CSV-Export** – reiner Exportschritt auf Basis vorhandener Daten
   (`open_items`), kein neues Datenmodell nötig, spart am Monatsende echte Handarbeit.
3. **Tagesliste + Ladeliste als PDF/Druck** – Datenfelder existieren bereits (`tour_area`,
   `delivery_slot`), es fehlt "nur" die Auswertungsansicht plus Summierung über alle
   Tagesbestellungen. Größter Hebel laut Branchenvergleich, weil alle drei Referenzsysteme das als
   Herzstück führen.
4. **Sammelbeleg-Lauf** ("mehrere fertige Bestellungen in einem Klick abrechnen") – in der
   Automationen-Roadmap als Priorität 3 eingestuft, würde ich nach den ersten drei Punkten aber
   höher hängen, sobald ein Betrieb mehrere Kunden pro Tourtag hat.
5. **Wiedervorlage-/Anrufliste** auf der Übersicht – Datenfeld (`next_contact_date`) ist da, UI
   fehlt.

## 6. Plan Richtung "apple-like" Software

Zwei Dinge vorweg, die geklärt werden sollten, bevor weiter am visuellen Feinschliff gearbeitet
wird:

**A. Design-Richtung endgültig festlegen.** "Apple-like" wurde im Projekt bereits einmal als
Zielbild definiert (`docs/designkonzept-winklmeier-office-apple-like-2026.md`,
`docs/zielbild.md`), dann am 29.07. zugunsten einer rot-schwarz-weißen Marken-Objektnavigation
verworfen. Das sind keine Gegensätze, aber sie ziehen in unterschiedliche Richtungen: Apple-HIG
bedeutet zurückhaltende Systemfarben, viel Weißraum, dezente Akzentfarbe nur für Aktionen; die
aktuelle Markenentscheidung setzt Signalrot `#d1050c` als durchgängige Aktionsfarbe. Empfehlung:
**Apple-like als Interaktions- und Struktur-Vorbild** (Bedienlogik, Abstände, Typografie,
Rückmeldungen, Bewegungsarmut, Klarheit) übernehmen, **Winklmeier-Rot/Schwarz nur als
Markenakzent** (Sidebar-Indikator, Primärbutton, Logo) beibehalten – nicht als flächige
Cockpit-Farbe. Das sollte einmal bewusst entschieden und dokumentiert werden, damit es keine
siebte Kehrtwende gibt.

**B. Erst auf Windows real testen, dann weiter am Feinschliff arbeiten.** Jede weitere
UI-Iteration ohne Windows-Realtest erhöht das Risiko, dass am Ende alles nochmal angepasst werden
muss (Schriftrendering, DPI-Skalierung, Dateidialoge, Pfade unterscheiden sich zwischen macOS und
Windows).

### Priorität 0 – vor dem nächsten Feinschliff

- Windows-Realtest mit `scripts/package_windows.ps1` und einem echten Kundenordner durchführen
  (steht bereits so in `FORTSCHRITT.md`, sollte aber jetzt Priorität vor weiterem Redesign haben).
- `report_panel.py` ("Rechnungen") auf Kassenarbeit fokussieren: `seed_demo_data` aus der
  Produktionsseite entfernen, Tageslieferungen/Kontakte nach "Übersicht" verschieben (letzter
  offener Punkt aus dem a11y-Audit vom 05.07.).
- Doku synchronisieren: `CONTEXT.md` an die Objektnavigation anpassen, die letzten vier Commits in
  `FORTSCHRITT.md` nachtragen, `docs/automationen-roadmap.md` um bereits umgesetzte Punkte
  bereinigen.

### Priorität 1 – Apple-like Bedienqualität

- Tastaturkürzel für Kernaktionen (Speichern, Beleg erzeugen, Suche fokussieren, Dialog
  abbrechen/bestätigen) einführen – aktuell 0 `QShortcut`-Vorkommen im gesamten UI-Code.
- Leichte Rücknahme für Einzelfeld-Korrekturen (z. B. "Letzte Änderung rückgängig" auf
  Zeilenebene in der Bestellaufnahme), ohne den harten Reset in der Verwaltung zu ersetzen.
- Verbindung zwischen Kundenordner-Arbeitsplatz und Kunden-Stammdaten sichtbar machen (Link
  "Stammdaten bearbeiten" im Inspector).
- `setAccessibleName`/`setAccessibleDescription` flächendeckend nachziehen (aktuell 3 von 20
  Dateien).

### Priorität 2 – Branchenlücken schließen (bereits beschlossene Pipeline)

1. Tagesliste + Ladeliste (PDF/Druck).
2. Tagesabschluss-Ansicht pro Tag (Rücklauf/Rechnung/Bezahlt).
3. SEPA-/Überweisungs-Banklauf-Export (CSV).
4. Lieferpauschale-Automatik ab 6 Trägern als überschreibbarer Vorschlag.
5. Anrufliste/Wiedervorlage auf der Übersicht.

### Priorität 3 – später, bewusst zurückgestellt

Leergutkonto je Kunde, E-Mail-Versand aus der App, ZUGFeRD/E-Rechnung, Mehrplatzbetrieb/NAS –
alles bereits im Zielbild korrekt als "bewusst später" markiert, daran nichts ändern.

## Kurzfassung für die nächste Sitzung

1. Windows-Realtest vor weiterem visuellen Feinschliff.
2. Rechnungen-Seite entflechten (letzter offener a11y-P1-Punkt).
3. Design-Richtung "Apple-like Struktur + Winklmeier-Akzentfarbe" einmal verbindlich festhalten,
   damit keine achte Kehrtwende folgt.
4. Tastaturkürzel + Accessibility-Namen nachziehen.
5. Danach die Branchenlücken-Pipeline (Tagesliste, SEPA-Export, Anrufliste) abarbeiten.
