# Professionalisierung nach Dolibarr-Vorbild (Stand 2026-10-10)

> **STAND 2026-10-11: Q1–Q4 umgesetzt und abgenommen.** 585 Tests grün, Screenshot-Abnahme
> (`scripts/screenshot_smoke.py`) über alle Bereiche und Karten durchgeführt.
>
> - **Offen:** Q0 (Rechnungs-PDF: Lieferdatum nach § 14 UStG, Ersatzumlaute, Farben, Bezug,
>   Kundennummer, "Seite x von y") - von Thomas für diesen Lauf nicht beauftragt.
> - **Nichts committet** (Arbeitsstand enthält auch ältere, nicht committete Änderungen von Thomas).

Frage von Thomas: "Vom Gefühl her fühlt sich meine Software noch an wie in
Kinderschuhen. Wie macht Dolibarr das, und was fehlt mir?"

Grundlage dieser Analyse:
- Dolibarr-Quellcode (Branch `develop`):
  - die Mustervorlagen, nach denen jede Maske gebaut wird
    (`modulebuilder/template/myobject_card.php`, `myobject_list.php`),
  - die zentralen Oberflächenfunktionen (`core/lib/html.lib.php`:
    `dol_banner_tab`, `dolGetButtonAction`, `dolGetStatus`, `dolGetBadge`,
    `setEventMessages`, `print_barre_liste`),
  - die Rechnungs- und die Artikelmaske (`compta/facture/card.php`,
    `product/card.php`),
  - Dolibarrs eigene UI/UX-Dokumentation (`admin/tools/ui/`,
    `langs/en_US/uxdocumentation.lang`).
- Deine Software:
  - alle Bildschirme als Screenshots mit einer Kopie der echten Daten,
  - Messwerte aus dem Code (unten),
  - ein erzeugtes Rechnungs-PDF.

Übernommen werden Prinzipien, kein Code (Dolibarr ist PHP/GPL).

---

## 1. Kurzfassung: Woran das "Kinderschuh"-Gefühl liegt

Es sind keine einzelnen Fehler, sondern acht durchgehende Muster. Dolibarr
löst jedes davon mit einer festen Regel, die in *jeder* Maske gleich ist.

| # | Ursache bei dir | Dolibarr-Regel |
|---|---|---|
| 1 | **Es gibt keine "Karte".** Eine Bestellung ist immer ein offenes Formular, eine Rechnung hat gar keine eigene Ansicht (nur Listenzeile plus Seitenleiste). | Jedes Objekt hat eine **Karte**: Kopf mit Nummer und Status, Felder zum *Ansehen*, unten eine feste Aktionsleiste. Bearbeitet wird erst nach "Ändern". |
| 2 | **Jede Seite ist anders aufgebaut**: mal Formular über Liste, mal Liste mit Seitenleiste, mal Dialogfenster; zwei verschiedene Kundenansichten. | **Ein Muster für alles**: Liste → Karte. Wer eine Maske kennt, kennt alle. |
| 3 | **Erfolg und Fehler melden sich uneinheitlich.** 16 Erfolgs-Popups, die man wegklicken muss; 208 Stellen schreiben in eine graue Zeile ganz unten, die oft außerhalb des Bildschirms liegt. | **Eine Meldungsart**: grüner Hinweis oben, verschwindet nach 3 Sekunden. Fehler rot, bleibt stehen, bis man ihn schließt. Kein Popup für Erfolg. |
| 4 | **Zu groß und zu viel Erklärtext.** Überschriften 40 px, Eingabefelder über die ganze Breite (das Preisfeld ist ca. 1000 px breit), Knöpfe in festen Breiten von 170–220 px, auf fast jeder Fläche Kicker + Titel + Untertitel + Hinweis ("So pflegen Sie Artikel 1. 2. 3."). Man scrollt viel und sieht wenig. | **Kompakt und dicht**: Felder nur so breit wie ihr Inhalt. Hilfe steckt als "?" im Tooltip am Feld, nicht als Absatz. Die Oberfläche erklärt sich durch ihre Ordnung. |
| 5 | **Listen wirken wie eine Tabellenkalkulation.** 16 von 20 Tabellen zeigen Zeilennummern 1, 2, 3; keine einzige lässt sich per Spaltenkopf sortieren; keine Summenzeile; keine Anzahl im Titel. | **Listen mit festen Bestandteilen**: Titel mit Anzahl und "Neu"-Knopf, Sortieren per Klick auf den Spaltenkopf, Summenzeile, Nummer als Link zur Karte, Status als farbige Plakette, "Keine Einträge gefunden". |
| 6 | **Keine Icons.** Im gesamten Programm gibt es 5 Icon-Verwendungen. | **Jeder Objekttyp hat sein Symbol** (Kunde, Bestellung, Lieferschein, Rechnung, Artikel), dazu Statussymbole, z. B. ein Warndreieck bei "überfällig". |
| 7 | **Keine Tastatur-Bedienung, keine Navigation zwischen Datensätzen.** 0 Tastenkürzel; aus einer Bestellung kommt man nicht zur nächsten. | **Kopfbanner mit "Zurück zur Liste" und Vor/Zurück-Pfeilen**; Enter öffnet, Esc schließt. |
| 8 | **Sprachliche Kanten.** Ersatzumlaute in sichtbaren Texten ("zusaetzlich", "Geoeffnet"); "Bestellung" und "Auftrag" für dasselbe; "offen" klein, "Offen" groß; "EUR" neben "€". Im **Rechnungs-PDF** stehen "Empfaenger", "Pfandrueckgabe", "Vielen Dank fuer Ihren Einkauf". | **Ein Begriff pro Objekt**, einheitliche Schreibweise, alle Texte zentral gepflegt. |

Dazu kommt ein **inhaltlicher Punkt auf der Rechnung** (Abschnitt 4.9): Das
Lieferdatum fehlt als eigene Angabe. Nach § 14 Abs. 4 UStG ist der Zeitpunkt
der Lieferung eine Pflichtangabe. Das ist der wichtigste Einzelpunkt dieser
Analyse.

---

## 2. Wie Dolibarr seine Oberfläche baut (aus dem Code belegt)

### 2.1 Ein Muster: Liste → Karte

Jede Maske folgt derselben Vorlage (`myobject_card.php`). Reihenfolge der
Elemente auf jeder Karte:

1. Bestätigungsdialog (nur wenn eine Aktion das verlangt)
2. Reiter (Karte, Dokumente, Ereignisse, …)
3. **Kopfbanner**: Nummer, Kunde als Link, "Zurück zur Liste", Vor/Zurück-Pfeile, Status rechts
4. **Felder** in zwei Spalten (links Stammdaten, rechts Beträge/Zahlungen)
5. Positionen
6. **Aktionsleiste** (unten rechts, immer an derselben Stelle)
7. Darunter links **Dokumente** (erzeugte PDFs) und **verknüpfte Objekte**, rechts **Ereignisse**

Die Rechnungskarte zeigt rechts Beträge, "Bereits bezahlt" und
"Restbetrag" sowie die Zahlungsliste. Darunter stehen die PDF-Dateien mit
Vorschau, die verknüpften Belege (Auftrag, Lieferung, Gutschrift) und der
Ereignisverlauf.

### 2.2 Ansehen und Bearbeiten sind getrennt

Eine Karte zeigt Werte *zum Lesen*. "Ändern" schaltet in den Bearbeiten-Modus
mit "Speichern" und "Abbrechen". Neue Objekte öffnen direkt im
Anlegen-Modus mit "Anlegen" und "Abbrechen". Dadurch kann man nichts
versehentlich ändern, und der Zustand ist immer eindeutig.

### 2.3 Aktionsknöpfe (`dolGetButtonAction`)

- Gleich große, eher kleine Knöpfe in einer Leiste, in fester Reihenfolge
  (Rechnung: Ändern, Freigeben, Zahlung erfassen, Als bezahlt markieren,
  Kopieren, Löschen).
- **Nicht erlaubte Aktionen werden grau angezeigt** (`butActionRefused`)
  **mit Tooltip, der den Grund nennt**, statt zu verschwinden. Beispiel aus
  der Artikelmaske: Löschen gesperrt, Tooltip "Artikel wird verwendet".
- Löschen ist rot und steht am Ende.
- Unumkehrbares öffnet einen Bestätigungsdialog, der die Nummer nennt
  ("Rechnung FA2410-0001 wirklich freigeben?").

### 2.4 Meldungen (`setEventMessages`)

Drei Arten: ok (grün), warning (orange), error (rot). Sie erscheinen als
Hinweis am oberen Rand:
- Erfolg verschwindet nach 3 Sekunden, ein Klick schließt ihn sofort.
- Fehler und Warnungen bleiben stehen, bis man sie schließt.

Es gibt keine Popups für Erfolg.

### 2.5 Listen (`myobject_list.php`, `print_barre_liste`)

- **Titelzeile**: Titel, Anzahl ("Rechnungen (128)"), Blättern, Massenaktionen, rechts "Neu".
- **Filterzeile** direkt über den Spaltenköpfen, ein Suchfeld pro Spalte, dazu "Suchen" und "Filter löschen".
- **Sortieren** per Klick auf den Spaltenkopf (Pfeil zeigt die Richtung).
- **Status als Plakette** (`getLibStatut`), **Summenzeile** für Beträge, **"Keine Einträge gefunden"** als eigene Zeile.
- **Spaltenauswahl** pro Liste, Suchzustand bleibt beim Zurückkehren erhalten.
- Wenn die Suche genau einen Treffer hat, öffnet sich direkt die Karte.

### 2.6 Ein kleines Design-System

Dolibarr hat eine eigene UI-Dokumentation mit Komponenten (Badges, Buttons,
Meldungen, Eingabefelder, Tabellen, Titel, Icons) und schreibt dazu:
*"This function is recommended for code uniformisation and easy maintain"*.
Jede Maske benutzt dieselben Helfer. Deshalb sieht alles gleich aus, und
eine Verbesserung wirkt überall.

Status-Plaketten haben **feste Farben je Bedeutung** (Entwurf grau,
freigegeben blau, bezahlt grün, überfällig/Problem rot, storniert
durchgestrichen).

### 2.7 Dichte statt Erklärung

Aus Dolibarrs Entwicklerregeln: Tabellenspalten bekommen *keine erzwungene
Breite*, außer bei Inhalten bekannter Länge (Beträge, Daten). Felder sind
schmal, Beschriftungen kurz. Hilfe steht als "?"-Symbol mit Tooltip direkt am
Feld (`textwithpicto`), nicht als Absatz auf der Seite.

### 2.8 Nachvollziehbarkeit sichtbar

Jede Karte hat einen Reiter "Info" (angelegt von/am, geändert von/am) und
"Ereignisse". Das schafft Vertrauen: Man sieht, was mit einem Beleg passiert
ist.

---

## 3. Was wir bewusst NICHT übernehmen

Leitplanken aus `zielbild.md`, `ux-leitlinien.md` und dem Umsetzungsplan:

- **Keine Modulmenüs und Reiterflut.** Dolibarr ist ein Web-ERP für alle
  Branchen; Winklmeier braucht 5–6 Bereiche. Reiter nur dort, wo sie
  wirklich Inhalt trennen (z. B. Karte / Dateien / Verlauf).
- **Kein Entwurf/Freigeben-Schritt**: "Rechnung erstellen" bleibt die
  Freigabe.
- **Nummern** bleiben vorgeschlagen und frei überschreibbar.
- **Neue Bestellungen** öffnen direkt zum Erfassen (Telefon-Situation).
  Nur bestehende Objekte öffnen zuerst als Karte zum Ansehen.
- Keine Benutzerrechte, kein Lager, keine Massenaktionen, kein Blättern
  (Datenmengen sind klein genug zum Filtern).

---

## 4. Befund im Einzelnen (deine Software heute)

### 4.1 Aufbau der Masken

| Objekt | Heute | Wirkung |
|---|---|---|
| Kunde | Zwei verschiedene Ansichten: "Kunden" (Akte mit Seitenleiste) und "Verwaltung → Kunden" (Formular über Liste). | Unklar, wo man was tut; zwei Bedienlogiken für dasselbe Objekt. |
| Bestellung | Immer offenes Formular (auch bei alten Bestellungen), ca. 1500 px hoch. Neu: Liste davor, Sperre bei "Berechnet". | Kein ruhiger Lesezustand; man sieht nie "die Bestellung", sondern immer eine Eingabemaske. |
| Lieferschein | Keine eigene Ansicht, nur ein Erstellen-Dialog und eine Listenzeile. | Ein erstellter Lieferschein ist nicht "anfassbar". |
| Rechnung | Keine eigene Ansicht; Listenzeile plus Seitenleiste mit Knöpfen. | Wichtigster Beleg ohne eigenes Gesicht; Zahlungen, PDF und Verlauf verteilt. |
| Artikel | Formular über Liste, 8 Knöpfe. | Bearbeiten ohne Karte, Liste weit unten. |

### 4.2 Messwerte aus dem Code

| Merkmal | Wert | Dolibarr-Erwartung |
|---|---|---|
| Tabellen gesamt / davon ohne Zeilennummern | 20 / 4 | alle ohne Zeilennummern |
| Sortierbare Tabellen | 0 | alle Listen |
| Erfolgs-Popups (`QMessageBox.information`) | 16 | 0 (Erfolg als Hinweis, der von selbst verschwindet) |
| Statuszeilen-Meldungen (`status_label`) | 208 | eine zentrale Meldungsleiste |
| Icon-Verwendungen | 5 | jedes Objekt, jede Aktion, jeder Status |
| Tastenkürzel | 0 | Enter, Esc, Strg+F, Strg+N, Strg+S |
| Tooltips | 17 | jede gesperrte Aktion, jedes Hilfefeld |
| Feste Knopf- und Feldbreiten | 31 Stellen | Breite nach Inhalt |
| Größte Überschrift | 40 px | ca. 20–24 px |

### 4.3 Meldungen

Erfolg und Fehler laufen über drei Wege: Popup, graue Statuszeile unten
(oft nicht sichtbar) und gelegentlich Text in der Seitenleiste. Beispiele:
- "Bestellung gespeichert. Was möchten Sie als Nächstes tun?" als Popup mit
  vier Knöpfen,
- "Artikel gespeichert: …" ganz unten auf der Seite.

### 4.4 Dichte und Größen

- **Eingabefelder** 15 px Schrift, ca. 40 px hoch, immer volle Breite.
- **Knöpfe** mindestens 38 px hoch, viele mit fester Breite 170–220 px, oft
  mehrere Reihen untereinander.
- **Seitenleiste** mit 70 px hohen Einträgen.
- **Ergebnis**: Die Bestellmaske braucht auf einem 900-px-Bildschirm etwa
  zwei Bildschirmhöhen, die Artikelseite zeigt die Liste erst nach Scrollen.

### 4.5 Erklärtexte

Fast jede Fläche hat Kicker ("KUNDENSUCHE"), Titel, Untertitel und oft noch
einen Hinweis darunter, zum Beispiel:
- "Aus Liste wählen oder Namen tippen."
- "Alle Aktionen stehen auch als Buttons bereit. Rechtsklick bietet
  zusaetzlich Neu-Erzeugen."
- "So pflegen Sie Artikel: 1. … 2. … 3. …"

Das war für den Einstieg gedacht, wirkt aber wie eine Lernsoftware und
drückt die eigentlichen Daten nach unten.

### 4.6 Listen

- Zeilennummern links.
- Nicht sortierbar.
- Status teils als Text "offen" (klein).
- Keine Summenzeile (Rechnungen: Summe offen fehlt).
- Anzahl nur in der Statuszeile unten.
- Doppelklick öffnet nicht überall; Enter öffnet nirgends.

### 4.7 Icons und Farben

- Keine Objekt- und Statussymbole.
- Rot ist sowohl Markenfarbe als auch Farbe für "Speichern" als auch für
  Gefahr; dadurch fehlt eine klare Signalwirkung.

### 4.8 Sprache

- Ersatzumlaute in sichtbaren Texten ("zusaetzlich", "Geoeffnet: …").
- Begriffe gemischt: Sidebar "Aufträge", Maske "Bestellung aufnehmen",
  Knopf "Neue Bestellung".
- Schreibweisen gemischt: "offen"/"Offen", "EUR"/"€".

### 4.9 Rechnungs-PDF (geht an deine Kunden)

Geprüft an einer erzeugten Beispielrechnung:

| Punkt | Befund | Bewertung |
|---|---|---|
| **Lieferdatum** | Es gibt nur "Datum: 10.10.2026". Ein eigenes Liefer-/Leistungsdatum fehlt. | **Pflichtangabe nach § 14 Abs. 4 Nr. 6 UStG.** Auch wenn es dem Rechnungsdatum entspricht, sollte es als "Lieferdatum" (oder "Lieferdatum = Rechnungsdatum") dastehen. |
| Umlaute | "Empfaenger", "Pfandrueckgabe:", "Vielen Dank fuer Ihren Einkauf" | Wirkt unfertig – auf einem Dokument, das der Kunde in der Hand hält. |
| Farben | Tabellenkopf, Überschrift und Summe in Grün; Briefbogen rot/schwarz/weiß | Zwei Farbwelten auf einer Seite. |
| Bezug | Kein Verweis auf Lieferschein oder Bestellung | Kunden gleichen Rechnung und Lieferschein ab; der Bezug fehlt. |
| Kundennummer | Fehlt | Üblich und hilft bei Rückfragen und Zahlungszuordnung. |
| Fälligkeit | Nur im Fließtext | Besser als eigene Zeile im Kopf ("Zahlbar bis"). |
| Seitenzahl | "Seite 1" | Üblich ist "Seite 1 von 1". |

---

## 5. Zielbild: so fühlt sich die professionelle Version an

Gleiches Muster für Bestellung, Lieferschein, Rechnung, Kunde, Artikel:

```
┌──────────────────────────────────────────────────────────────────────┐
│ ‹ Aufträge   ◂ ▸                                                     │
│ [icon] AUF-2026-0142                                      [Berechnet]│
│        Metzgerei Karl · Lieferung Do 02.07.2026 Vormittag            │
├───────────────────────────────────┬──────────────────────────────────┤
│ Kunde        Metzgerei Karl ›     │ Warenwert          234,28 €      │
│ Lieferdatum  02.07.2026           │ Pfand-Rückgabe     −47,90 €      │
│ Zeitfenster  Vormittag            │ Lieferpauschale      0,00 €      │
│ Zahlart      Überweisung          │ ─────────────────────────────    │
│                                   │ Gesamt (brutto)    186,38 €      │
├───────────────────────────────────┴──────────────────────────────────┤
│ Positionen                                                           │
│  Artikel                     Menge   Preis    Pfand     Summe        │
│  Frucade Colamix 12x0,7          3   10,48 €  3,10 €    40,74 €      │
│  …                                                                   │
├──────────────────────────────────────────────────────────────────────┤
│                    [Ändern] [Lieferschein] [Rechnung] [Kopieren] […] │
├───────────────────────────────────┬──────────────────────────────────┤
│ Dateien                           │ Verlauf                          │
│  📄 LS-2026-0098.pdf   ›          │  02.07. 08:12 Lieferschein erst. │
│  📄 RE-2026-0042.pdf   ›          │  03.07. 16:40 Rechnung erstellt  │
│ Gehört zu                         │  10.07. 09:05 Zahlung 186,38 €   │
│  Lieferschein LS-2026-0098 ›      │                                  │
│  Rechnung RE-2026-0042 ›          │                                  │
└───────────────────────────────────┴──────────────────────────────────┘
          ✓ Bestellung gespeichert                 (Hinweis, 3 s)
```

Merkmale:
- **Ansehen:** ruhige Werte, keine Eingabefelder.
- **"Ändern"** schaltet die Felder frei, unten erscheinen "Speichern" und
  "Abbrechen".
- **Gesperrte Aktionen** bleiben sichtbar und sind grau, mit Tooltip, der den
  Grund nennt ("Bereits berechnet – Korrektur über Stornierung").
- **Meldungen** erscheinen als kurzer Hinweis, nicht als Popup.
- **Navigation:** "‹ Aufträge" führt zur Liste, ◂ ▸ zum vorigen bzw.
  nächsten Datensatz der Liste.

---

## 6. Umsetzungsplan

Gleiches Format wie `umsetzungsplan-fertigstellung-2026-10.md`: jede Aufgabe
einzeln, Test zuerst, volle Suite grün, Leitplanken aus Abschnitt 3 und aus
dem Fertigstellungsplan gelten. Die Prompt-Vorlage aus dem Fertigstellungsplan
kann wiederverwendet werden (Datei- und Aufgabennamen austauschen).

Reihenfolge: Q0 sofort (Außenwirkung und Recht), dann Q1 (Bausteine), dann
Q2 (Karten), Q3 (Listen), Q4 (Feinschliff).

### Q0 – Außenwirkung und Pflichtangaben (sofort)

- [ ] **Q0.1 Lieferdatum auf Rechnung und Gutschrift** - S - Sonnet
  - Kopfblock des PDFs: "Rechnungsdatum", "Lieferdatum" (aus `delivery_date`), bei Überweisung "Zahlbar bis".
  - Datei: `services/pdf_service.py` (Kopfblock).
  - Das Rechnungsdatum ist heute gleich dem Lieferdatum. Steht beides gleich da, ist das korrekt. Ein abweichendes Rechnungsdatum wäre eine spätere Erweiterung.
  - Akzeptanz: Test liest den PDF-Text (pymupdf ist schon installiert) und findet "Lieferdatum: 02.07.2026".
- [ ] **Q0.2 Umlaute und Texte im PDF** - S - Haiku
  - "Empfänger", "Pfandrückgabe", "Vielen Dank für Ihren Einkauf" usw.
  - Alle festen PDF-Texte in eine Konstante bündeln.
  - Akzeptanz: Test durchsucht den PDF-Text nach "ae|oe|ue" in deutschen Wörtern der Vorlage. Golden-Werte bleiben unverändert.
- [ ] **Q0.3 PDF-Farben an den Briefbogen anpassen** - S - Haiku
  - Grün durch Markenrot/Schwarz ersetzen (Farben als Konstanten, keine Literale verstreut).
  - Akzeptanz: Sichtprüfung; die Konstanten werden im Code nur einmal definiert.
- [ ] **Q0.4 Bezug, Kundennummer, Seitenzahl** - S - Sonnet
  - "zu Lieferschein LS-…" (falls vorhanden) und Kundennummer (Kunden-ID, solange es keine eigene Nummer gibt) in den Kopf.
  - "Seite x von y".
  - Akzeptanz: PDF-Text-Test.
- [ ] **Q0.5 Ersatzumlaute in sichtbaren Programmtexten** - S - Haiku
  - Alle Zeichenketten, die angezeigt werden (nicht Kommentare oder Docstrings), auf echte Umlaute umstellen ("zusätzlich", "Geöffnet").
  - Akzeptanz: Ein Test sammelt alle `setText`/`QLabel`/`QPushButton`/`QMessageBox`-Literale in `ui/` und prüft auf typische Ersatzschreibungen.

### Q1 – Bausteine (Design-System, wie Dolibarr-Helfer)

Alle in `ui/components/` (neues Paket), je mit eigenem Test.

- [x] **Q1.1 Design-Tokens** - M - Sonnet
  - Größen, Abstände und Farben zentral in `theme.py`:
    - Grundschrift 13–14 px, Seitentitel 22 px, Abschnittstitel 15 px,
    - Eingabefelder 32 px hoch, Knöpfe 32 px hoch,
    - Tabellenzeilen 30 px, Seitenleisteneinträge 40 px,
    - Markenrot nur für Marke und *eine* Hauptaktion pro Seite; Gefahr als eigenes Rot mit Umrandung.
  - Akzeptanz: Screenshot-Skript (`scripts/screenshot_smoke.py`) vorher/nachher; die Bestellkarte passt bei 1440×900 ohne Scrollen bis zur Aktionsleiste.
- [x] **Q1.2 Meldungsleiste (`MessageBar`)** - M - Sonnet
  - Hinweis oben im Hauptfenster: grün 3 s, Klick schließt; Warnung orange und Fehler rot bleiben bis zum Schließen.
  - API `notify(text, kind)`, erreichbar über ein gemeinsames Signal (z. B. `MainWindow.notify`).
  - Alle Erfolgs-Popups und Statuszeilen-Erfolge nach und nach darauf umstellen. Rückfragen (Ja/Nein) bleiben Dialoge.
  - Akzeptanz: Test mit `QTest.qWait` (Hinweis verschwindet nach 3 s); `grep QMessageBox.information` in `ui/` ergibt nur noch die "?"-Hilfen.
- [x] **Q1.3 Aktionsleiste (`ActionBar`, `ActionButton`)** - M - Sonnet
  - Feste Reihenfolge, gleich große Knöpfe, rechtsbündig.
  - Gesperrte Aktion bleibt sichtbar, ist grau und zeigt den Grund im Tooltip.
  - Destruktive Aktionen rot und am Ende.
  - Die Statusregeln aus `kern/regeln/status.py` (`sperrgrund`) liefern den Grund.
  - Akzeptanz: Test: gesperrter Knopf ist `isVisible()` und `not isEnabled()`, Tooltip gesetzt.
- [x] **Q1.4 Kopfbanner (`ObjectBanner`)** - M - Sonnet
  - Symbol, Nummer (groß), Untertitel (Kunde als Link, Datum), Status-Plakette rechts, "‹ Zurück zur Liste", ◂ ▸ für vorigen/nächsten Datensatz der zuletzt gezeigten Liste.
  - Akzeptanz: Test: Vor/Zurück wechselt den Datensatz in Listenreihenfolge.
- [x] **Q1.5 Feldraster (`FieldGrid`)** - S - Haiku
  - Zweispaltige Label/Wert-Darstellung zum *Ansehen*, Beträge rechtsbündig, leere Werte als "–".
  - Akzeptanz: Test für Formatierung (Euro, Datum, leer).
- [x] **Q1.6 Datenliste (`DataTable`)** - L - Sonnet
  - Ohne Zeilennummern, sortierbar per Spaltenkopf (Beträge und Daten numerisch sortiert, nicht als Text), Beträge rechtsbündig.
  - Status als Plakette, optionale Summenzeile, Anzahl im Titel, Leerzustand als Zeile.
  - Doppelklick und Enter öffnen; die Suchzeile filtert live.
  - Akzeptanz: Tests für Sortierung (10,00 € < 9,00 € darf nicht passieren), Summe, Enter.
- [x] **Q1.7 Icons** - S - Sonnet
  - Ein freies SVG-Iconset (z. B. Lucide, ISC-Lizenz) als Dateien unter `assets/icons/` mitliefern, kein Netz zur Laufzeit.
  - Je Objekt ein Symbol (Kunde, Bestellung, Lieferschein, Rechnung, Gutschrift, Artikel), dazu Status-Symbole (überfällig = Warndreieck).
  - Lizenzdatei mitliefern.
  - Akzeptanz: Test lädt alle verwendeten Icons (keine fehlende Datei).

### Q2 – Karten für jedes Objekt (Liste → Karte)

Jede Karte nutzt Q1.3–Q1.5 und hat dieselbe Reihenfolge wie Abschnitt 2.1.

- [x] **Q2.1 Bestellkarte** - L - Sonnet
  - Bestehende Bestellung öffnet als Karte (Ansehen). "Ändern" schaltet in den bestehenden Editor; "Speichern"/"Abbrechen" führen zur Karte zurück.
  - Neue Bestellung öffnet weiterhin direkt im Editor (Leitplanke).
  - Rechte Spalte: Summen. Unten: Dateien, "Gehört zu", Verlauf.
  - Aktionen: Ändern, Lieferschein, Rechnung, Kopieren, Archivieren.
- [x] **Q2.2 Lieferscheinkarte** - M - Sonnet
  - Positionen (Snapshot), Rücklauf-Status, Aktionen: Rücklauf abrechnen, PDF öffnen, Excel öffnen, Datei neu erzeugen.
- [x] **Q2.3 Rechnungskarte** - L - Sonnet
  - Wie Dolibarr: rechte Spalte Beträge, "Bereits bezahlt", "Restbetrag", Zahlungsliste.
  - Aktionen: Zahlung erfassen, Als bezahlt markieren, PDF, Stornieren.
  - Gutschrift als eigene Karte mit Verweis auf die Rechnung.
  - Die Rechnungsseite wird zur Liste, die Seitenleiste entfällt.
- [x] **Q2.4 Eine Kundenkarte statt zwei Ansichten** - L - Sonnet
  - Kopf: Name, Adresse, Telefon, Zahlart (rot, wenn sie fehlt).
  - Reiter: Übersicht (letzte Mengen, offene Rechnungen), Bestellungen, Belege, Dateien (Kundenordner).
  - "Ändern" bearbeitet die Stammdaten direkt dort. "Verwaltung → Kunden" wird zur reinen Liste, die dieselbe Karte öffnet.
  - Hauptaktion: "Bestellung neu".
- [x] **Q2.5 Artikelkarte** - M - Sonnet
  - Preis, Pfand, Artikelnummer, Status, "Verwendet in" (offene Bestellungen, Sortimente) und Preisverlauf als Reiter.
  - Aktionen: Ändern, Deaktivieren/Wiederherstellen.
  - "Verwaltung → Artikel" wird zur Liste.

### Q3 – Listen vereinheitlichen

- [x] **Q3.1 Alle Listen auf `DataTable`** - L - Sonnet
  - Aufträge, Lieferscheine, Rechnungen, Kunden, Artikel, Belegarchiv, Prüfpunkte.
  - Je: Titel mit Anzahl, rechts "Neu …" (wo sinnvoll), Filter-Reiter, Suche.
  - Summenzeile bei Rechnungen ("Offen gesamt") und Aufträgen.
- [x] **Q3.2 Zustand merken** - S - Haiku
  - Filter, Suche und Sortierung je Liste bleiben beim Zurückkehren erhalten (im Speicher, nicht in der Datenbank).
  - Ein Treffer in der Suche plus Enter öffnet direkt die Karte.

### Q4 – Feinschliff

- [x] **Q4.1 Erklärtexte abbauen** - M - Haiku
  - Kicker, Untertitel und Anleitungskästen entfernen, wo die Struktur selbst erklärt.
  - Hilfe als "?" mit Tooltip an Feldern, die es brauchen (Lieferpauschale, Sonderpreis, Zahlart).
  - Seiten-"?" bleibt.
- [x] **Q4.2 Begriffe vereinheitlichen** - S - Haiku
  - Ein Begriff je Objekt (Vorschlag: "Bestellung" überall, auch in der Seitenleiste – das Wort, das im Telefonat fällt).
  - Status groß ("Offen", "Bezahlt"), Beträge einheitlich "1.234,56 €".
- [x] **Q4.3 Tastatur** - S - Sonnet
  - Enter öffnet, Esc schließt bzw. bricht ab, Strg+F springt in die Suche, Strg+S speichert, Strg+N "Neu" im aktuellen Bereich.
  - Sinnvolle Tab-Reihenfolge in der Bestellerfassung.
- [x] **Q4.4 Fenster und Programm** - S - Haiku
  - App-Icon, Fenstertitel mit aktuellem Bereich bzw. Beleg ("RE-2026-0042 – Winklmeier"), Ladeanzeige (dezenter Spinner) statt Text "wird geladen …".
- [x] **Q4.5 Abnahme-Durchgang** - M - Sonnet
  - Screenshot-Skript über alle Bereiche gegen eine Checkliste aus Abschnitt 1 (acht Punkte).
  - Pro Bildschirm: Gibt es ihn als Liste und als Karte? Eine Hauptaktion? Keine Ersatzumlaute? Keine Zeilennummern? Meldung oben?
  - Ergebnis 2026-10-11 - dabei behoben: Lieferscheine/Belegarchiv ohne Rahmenkarten und Erklärsätze
    (Filter + Suche in einer Zeile, Spalten "Summe" und "Dateien" statt dreier "vorhanden"-Spalten,
    Fußzeile mit Anzahl); Kundenkarte im Feldraster (Beschriftung links, Wert rechts);
    Bestell-Editor mit "Zurück", ohne Zeilennummern, Positions-Knöpfe in einer Reihe, volle Tabellenbreite;
    Auswahlpfeil als SVG statt dunklem Balken; ruhige Linkfarbe; Artikelkarte ohne doppelten Rand;
    Feldraster ohne auseinanderrückende Zeilen.

---

## 7. Empfehlung zur Reihenfolge

1. **Q0 sofort.** Das betrifft deine Kunden und eine Pflichtangabe.
2. **Q1.1 bis Q1.3** (Größen, Meldungen, Aktionsleiste). Diese drei
   verändern das Gefühl am stärksten, mit wenig Risiko für die Abläufe.
3. **Q2.3 Rechnungskarte** als Pilot für das Karten-Muster, dann Bestellung,
   Kunde, Lieferschein, Artikel.
4. **Q3 und Q4.**

Quellen:
- [Dolibarr auf GitHub](https://github.com/Dolibarr/dolibarr) (Branch `develop`, Dateien siehe oben)
- [Dolibarr Wiki – Language and development rules](https://wiki.dolibarr.org/index.php/Language_and_development_rules)
- [Dolibarr Wiki – Customers Invoices](https://wiki.dolibarr.org/index.php/Customers_Invoices)
