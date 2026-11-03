# Installation auf einem Windows-PC

Voraussetzung: Windows 10 (ab Version 1809) oder Windows 11, 64 Bit. Administratorrechte
sind nicht nötig. Internet braucht das Programm nur für Updates aus dem Programm heraus.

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

Ein Update und die Deinstallation lassen Datenbank, Sicherungen und Belege unangetastet.

## Updates installieren

**Aus dem Programm heraus (ab Version 0.1.2):** Das Programm sucht beim Start nach einer neuen
Version und meldet sie. Unter Verwaltung → Einstellungen → Programm-Update auf
**Jetzt aktualisieren** klicken und bestätigen. Das Programm schließt sich, das Update läuft
etwa eine Minute mit Fortschrittsbalken, danach startet das Programm von selbst neu.
Es installiert nur Setups, deren Signatur zum eingebauten Schlüssel passt.

**Von Hand** (die erste Version mit Update-Funktion, oder ohne Internet):

1. Das neue Setup (`Getraenke_Winklmeier_Setup_<Version>.exe`) auf den PC kopieren,
   zum Beispiel per USB-Stick.
2. Das Programm schließen. Ist es noch offen, meldet das Setup das und wartet.
3. Das Setup per Doppelklick starten und durchlaufen lassen. Es installiert über die
   alte Version, deinstallieren ist nicht nötig.
4. Das Programm wie gewohnt starten. Beim Start sichert es die Datenbank und passt sie
   bei Bedarf an die neue Version an.

Kunden, Artikel, Belege und Einstellungen bleiben erhalten. Welche Version installiert ist,
steht unter Verwaltung → Einstellungen.

### Update bereitstellen (auf dem Mac)

Version in `pyproject.toml` und `src/getraenkeladen_tool/__init__.py` erhöhen, dann:

```bash
.venv/bin/python scripts/windows/build_setup.py
```

```bash
.venv/bin/python scripts/windows/update_veroeffentlichen.py senden --notizen "Was neu ist"
```

Der Signaturschlüssel liegt nur in `~/.getraenkeladen_release/update_signatur.key`. Geht er
verloren, braucht es einen neuen Schlüssel und einmal ein Setup von Hand.

Die Updates liegen im privaten Repo `tormade/gw_accounting_updates`. Das Programm liest es mit
einem eigenen Zugang, der nur dieses Repo lesen darf (nie den vollen GitHub-Zugang des Macs
nehmen). Einmalig anlegen:

1. Auf GitHub unter Settings → Developer settings → Fine-grained tokens einen Zugang
   anlegen: Repository access „Only select repositories“ → `gw_accounting_updates`,
   Permissions → Contents „Read-only“, Ablauf „No expiration“. Läuft er ab, braucht es
   wieder ein Setup von Hand.
2. Den angezeigten Zugang kopieren und auf dem Mac ausführen:

```bash
.venv/bin/python scripts/windows/update_veroeffentlichen.py zugang
```

Der Befehl prüft den Zugang gegen das Repo und lehnt ihn ab, wenn er weitere private Repos
sieht oder schreiben darf. Sonst legt er ihn in
`~/.getraenkeladen_release/update_zugang.txt` ab und leert die Zwischenablage. Jedes danach
gebaute Setup enthält ihn.

## Daten übernehmen

Das Programm startet mit einer leeren Datenbank. Es gibt zwei Wege:

**Neu aus den Excel-Listen (empfohlen, sobald die neue Lieferkundenliste da ist):**
Verwaltung → Import: Lieferkundenliste und Artikelliste auswählen. Das Programm liest eine
Liste schon beim Auswählen ein und zeigt danach, wie viele Artikel und Kunden es jetzt hat.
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
aktualisiert und wieder entfernt worden, mit erfundenen Daten. Auch das Update aus dem Programm
heraus ist dort durchgespielt: Eine ältere Version fand die neue im privaten Update-Repo, der Test
klickte auf „Jetzt aktualisieren“ und „Ja“, das Programm startete in der neuen Version neu, die
Daten blieben erhalten (`windows_echtes_update_check.ps1`, Workflow „Windows-Update pruefen“
im privaten Test-Repo). Noch offen sind ein echter
Kundenordner, der Import der echten Listen, das Drucken und ein Windows-10/11-Arbeitsplatz.

## Wenn etwas nicht klappt

- Startet das Programm gar nicht, erscheint eine Meldung, und die Einzelheiten stehen in
  `%USERPROFILE%\.getraenkeladen_tool\startfehler.log`.
- Fehler im laufenden Betrieb stehen in
  `%USERPROFILE%\.getraenkeladen_tool\data\logs\programm.log`.
