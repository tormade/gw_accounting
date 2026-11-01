# Installation auf einem Windows-PC

Voraussetzung: Windows 10 (ab Version 1809) oder Windows 11, 64 Bit. Administratorrechte
sind nicht nötig. Internet braucht das Programm nicht.

## Installieren

1. `Getraenke_Winklmeier_Setup_0.1.0.exe` auf den PC kopieren (USB-Stick) und doppelklicken.
2. Windows warnt: „Der Computer wurde durch Windows geschützt“. Das liegt daran, dass das
   Setup nicht digital signiert ist. Auf **Weitere Informationen** und dann
   **Trotzdem ausführen** klicken.
3. Dem Setup folgen. Es legt eine Verknüpfung auf dem Desktop und im Startmenü an.

## Wo was liegt

| Was | Ort |
|---|---|
| Programm | `%LOCALAPPDATA%\Programs\Winklmeier` |
| Datenbank, automatische Sicherungen, Protokoll | `%USERPROFILE%\.getraenkeladen_tool` |
| Kundenordner, Belege, Listen, Tagesdruck (Ablageordner) | `Dokumente\Getränke Winklmeier` |

Ein Update (neues Setup darüber installieren) und die Deinstallation lassen Datenbank,
Sicherungen und Belege unangetastet.

## Daten übernehmen

Das Programm startet mit einer leeren Datenbank. Es gibt zwei Wege:

**Neu aus den Excel-Listen (empfohlen, sobald die neue Lieferkundenliste da ist):**
Verwaltung → Import: Lieferkundenliste und Artikelliste auswählen und einlesen.
Den Ordner `Kunden` mit den Kunden-Excel-Dateien vorher nach
`Dokumente\Getränke Winklmeier\Kunden` kopieren.

**Stand vom Mac übernehmen:**

1. Auf dem Mac: Verwaltung → Datenbank → **Jetzt sichern …**. Die ZIP-Datei auf den PC kopieren.
2. Auf dem PC: Verwaltung → Datenbank → **Sicherung zurückholen …**. Das Programm beendet
   sich danach, bitte neu starten.
3. Beim Neustart meldet es „Ablageordner nicht erreichbar“, weil der Mac-Pfad mitkommt.
   Unter Verwaltung → Einstellungen den Ablageordner auf `Dokumente\Getränke Winklmeier` setzen.
4. Das Programm neu starten (der Ablageordner gilt ab dem nächsten Start) und unter
   Verwaltung → Import die Pfade zu den Excel-Listen neu auswählen.

## Was geprüft ist

Das Setup ist automatisch auf einem echten Windows (Server 2025) installiert, gestartet,
aktualisiert und wieder entfernt worden, mit erfundenen Daten. Noch offen sind ein echter
Kundenordner, der Import der echten Listen, das Drucken und ein Windows-10/11-Arbeitsplatz.

## Wenn etwas nicht klappt

- Startet das Programm gar nicht, erscheint eine Meldung, und die Einzelheiten stehen in
  `%USERPROFILE%\.getraenkeladen_tool\startfehler.log`.
- Fehler im laufenden Betrieb stehen in
  `%USERPROFILE%\.getraenkeladen_tool\data\logs\programm.log`.
