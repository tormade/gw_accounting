# Mehrplatzbetrieb: mehrere PCs, eine Datenbank auf der NAS

Stand: 2026-11-04

Im Büro arbeiten mehrere PCs mit denselben Daten. Dafür liegt die Datenbank
(`getraenkeladen.db`) zentral in einem Ordner auf der NAS. Jeder PC hat das
Programm selbst installiert und greift über das Netzwerk auf diese eine Datei zu.

## Einrichten

### 1. Ordner auf der NAS anlegen

* Eine Freigabe bzw. einen Ordner anlegen, z. B. `\\NAS\Getraenke\Daten`.
* Alle Büro-Benutzer brauchen **Lesen und Schreiben, Dateien anlegen und löschen**.
  SQLite legt beim Speichern kurz eine Hilfsdatei (`getraenkeladen.db-journal`) daneben an.
* Empfohlen in den SMB-Einstellungen der NAS:
  * **SMB2/SMB3** verwenden (SMB1 aus).
  * **Opportunistic Locking (Oplocks) für diese Freigabe abschalten** – bei Synology unter
    Systemsteuerung → Dateidienste → SMB → Erweiterte Einstellungen, bei QNAP in den
    Freigabe-Eigenschaften. Das ist die übliche Empfehlung für Datenbankdateien, auf die
    mehrere PCs gleichzeitig zugreifen.
* Auf den PCs für diesen Ordner **keine „Offlinedateien“** (Windows-Synchronisierungscenter)
  und keine Cloud-Synchronisierung (OneDrive, Synology Drive) einschalten. Eine gleichzeitig
  synchronisierte Datenbank wird früher oder später beschädigt.

### 2. Am ersten PC: Datenbank auf die NAS umziehen

Verwaltung → Datenbank → **Mehrere Arbeitsplätze (NAS)** → „Auf die NAS umziehen …“

* Den (leeren) NAS-Ordner wählen – möglichst über **Netzwerk → NAS → Freigabe**, damit
  ein Netzwerkpfad (`\\NAS\...`) gespeichert wird und kein Laufwerksbuchstabe, der nicht
  auf jedem PC gleich ist.
* Das Programm kopiert die Datenbank geprüft dorthin, merkt sich den Ordner und beendet sich.
  Nach dem Neustart arbeitet dieser PC mit der Datenbank auf der NAS.
* Die alte Datenbank bleibt auf dem PC liegen, wird aber nicht mehr benutzt.

### 3. An jedem weiteren PC: verbinden

Verwaltung → Datenbank → „Mit gemeinsamer Datenbank verbinden …“ → denselben NAS-Ordner wählen.
Das Programm prüft die Datenbank dort, merkt sich den Ordner und beendet sich. Nach dem
Neustart sehen alle PCs dieselben Kunden, Bestellungen und Belege.

### 4. Ablageordner und DATEV-Ordner auf die NAS

Verwaltung → Einstellungen:

* **Ablageordner** (enthält den Ordner `Kunden` mit den Excel- und PDF-Dateien) auf einen
  Ordner der NAS stellen, den alle PCs unter **demselben Pfad** erreichen. Liegt er noch auf
  einem PC, den Ordner `Kunden` vorher auf die NAS kopieren.
* **DATEV-Ordner (nur Rechnungen)**: Ohne eigene Wahl liegt er im Mehrplatzbetrieb automatisch
  neben der Datenbank (`…\Daten\DATEV`). Jede Rechnung und Storno-Gutschrift wird dort als PDF
  abgelegt, sortiert nach Monat. Lieferscheine nicht.

## Was das Programm dafür tut

* **Warten statt Fehler:** Schreibt ein anderer PC gerade, wartet das Programm bis zu
  30 Sekunden. Normalerweise merkt man davon nichts (Speichern dauert Sekundenbruchteile).
* **Keine doppelten Nummern:** Kunden-, Auftrags- und Belegnummern werden unter einer
  Schreibsperre geprüft und gespeichert. Speichern zwei PCs im selben Moment dieselbe Nummer,
  gelingt es einem, der andere bekommt „Nummer bereits vorhanden“ und wählt eine neue.
* **Kein WAL-Modus:** Die Datenbank bleibt im klassischen Journal-Modus, der über
  Netzlaufwerke funktioniert.
* **Updates nacheinander:** Startet ein aktualisiertes Programm, bringt es die Datenbank auf
  den neuen Stand – exklusiv, ein PC nach dem anderen. Ein PC mit älterer Version startet
  danach nicht mehr mit der gemeinsamen Datenbank, sondern bietet direkt das Update an.
  **Darum alle PCs zeitnah auf dieselbe Version bringen.**
* **NAS aus oder Netzwerk weg:** Das Programm startet nicht mit einer leeren oder alten
  Datenbank, sondern meldet „Gemeinsame Datenbank nicht erreichbar“ mit „Erneut versuchen“,
  „Anderen Ordner wählen“ oder „Beenden“. Bricht die Verbindung während der Arbeit ab, kommt
  eine verständliche Meldung; die letzte Aktion ist dann nicht gespeichert.
* **Sicherungen:** Bei jedem Start entsteht eine Kopie im Ordner `backups` neben der
  Datenbank auf der NAS. Zusätzlich legt jeder PC einmal am Tag eine Kopie bei sich ab
  (`…\.getraenkeladen_tool\data\nas-kopien`) – falls die NAS ausfällt. Die Sicherung beim
  Beenden (Einstellungen) und „Jetzt sichern“ (USB-Stick) funktionieren wie bisher.
* **Prüfung beim Start:** Die gemeinsame Datenbank wird beim Start kurz geprüft. Ist sie
  auffällig, erscheint eine rote Meldung.

## Notfall: NAS defekt

Verwaltung → Datenbank → „Wieder nur auf diesem PC arbeiten …“ holt den letzten Stand von der
NAS auf diesen PC. Ist die NAS gar nicht mehr erreichbar: Beim Start „Beenden“, dann die
Datei `arbeitsplatz.json` im Ordner `%USERPROFILE%\.getraenkeladen_tool` löschen und die
neueste Tageskopie aus `nas-kopien` über Verwaltung → Datenbank → „Sicherung zurückholen“
einspielen.

## Grenzen

* **Gleichzeitiges Bearbeiten desselben Datensatzes:** Haben zwei PCs denselben Kunden,
  Artikel oder dieselbe Bestellung offen, warnt das Programm beim Speichern: „… wurde
  inzwischen an einem anderen Arbeitsplatz geändert“, mit den betroffenen Feldern. „Abbrechen“
  speichert nichts (Datensatz neu öffnen), „Trotzdem speichern“ ersetzt die fremde Änderung
  bewusst. Verglichen wird der beim Öffnen gemerkte Stand mit der Datenbank
  (`kern/regeln/konflikt.py`); eine Sperre gibt es nicht. Neue Bestellungen, Belege und
  Zahlungen verschiedener Kunden stören sich nicht.
* **Andere Listen aktualisieren:** Was ein anderer PC gerade angelegt hat, erscheint beim
  Wechsel in den Bereich bzw. mit „Aktualisieren“.
* **Sicherung zurückholen:** Vorher das Programm auf allen anderen PCs schließen.
* SQLite über das Netzwerk ist für ein kleines Büro mit wenigen PCs gedacht. Für viele
  gleichzeitige Arbeitsplätze wäre ein Datenbankserver (z. B. PostgreSQL auf der NAS) der
  nächste Schritt.

## Technik

* Ort der Datenbank je PC: `%USERPROFILE%\.getraenkeladen_tool\arbeitsplatz.json`
  (`{"datenordner": "\\\\NAS\\Getraenke\\Daten"}`); fehlt die Datei, arbeitet der PC lokal.
* Code: `services/arbeitsplatz_service.py` (Umzug/Verbinden/Zurück), `db.py` (Start,
  Sperre, Prüfung), `services/schreibsperre.py` (Nummernvergabe), `ui/mehrplatz_dialoge.py`.
* Tests: `tests/test_mehrplatz.py` – drei Prozesse schreiben gleichzeitig; im Windows-Test
  (`.github/workflows/windows-oberflaeche.yml`, Job `nas`) dieselben Tests über eine echte
  SMB-Freigabe `\\localhost\gwnas`.
