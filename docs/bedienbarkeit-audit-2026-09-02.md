# Bedienbarkeits-Audit für Nutzer ohne IT-Hintergrund (Stand 2026-09-02)

**Update:** Alle Punkte A.1/A.2, B.3-B.6 und C.7/C.8 sind umgesetzt (453 Tests
grün). Details siehe FORTSCHRITT.md. Bei der Nachprüfung per Screenshot wurde
zusätzlich ein durch die C.7-Änderung sichtbar gewordener, unabhängiger Fehler
gefunden und behoben: Die Kennzahl-Kacheln auf der Übersicht ("Offene
Rechnungen") überlappten sich selbst, sobald die Kachel schmaler als die
Beschriftung wurde (`layouts.py`, `MetricTile`).

Auftrag: die App durchgehen und prüfen, was für jemanden mit wenig IT-Erfahrung
noch schwer zu bedienen ist. Vorgehen: die App mit dem echten, korrekt
geladenen Stylesheet und echten Produktivdaten (865 Kunden) gestartet, durch
alle sechs Hauptbereiche plus alle sieben Verwaltungs-Unterseiten geklickt und
Screenshots ausgewertet, dazu die zugehörigen Quelldateien geprüft. Ein erster
Testlauf lief versehentlich ohne das eigentliche `APP_STYLESHEET` (`create_app()`
nicht aufgerufen) – dieser Fehler wurde erkannt, korrigiert und alle
Screenshots wiederholt, bevor Befunde festgehalten wurden. Das ist wichtig zu
wissen, falls ein früherer, informeller Eindruck kursierte: mehrere zunächst
vermutete Probleme (Eingabefeld-Ränder, Sidebar-Farbe, Inspector-Überschriften)
gab es mit dem echten Stylesheet **nicht** – nur die unten aufgeführten Punkte
sind mit korrektem Rendering bestätigt.

## Sofort wichtig, kein Bedienbarkeits-Thema

**Die E-Rechnung ist gerade in der echten, lokalen Datenbank aktiv** –
`e_invoice_enabled = true`, mit den bei der Funktionstest-Sitzung eingetragenen
Fantasiewerten (`Getraenke Winklmeier GmbH (TESTDATEN)`, `DE999999999`, …).
Wird jetzt eine echte Rechnung erzeugt, bekommt der Kunde eine E-Rechnung mit
diesen erfundenen Firmendaten. Bitte vor dem nächsten echten Rechnungslauf
entweder die echten Firmendaten unter Verwaltung → Firmendaten eintragen oder
den Schalter dort abschalten.

## A. Bestätigte Fehler (klare Korrektur, keine Abwägung nötig)

1. **Verweis auf einen nicht mehr existierenden Menüpunkt.**
   `management_home_panel.py:32` sagte bisher *„Für die tägliche Arbeit zuerst
   „Arbeiten“ nutzen.““* – die Seitenleiste heißt seit der Umstellung auf
   Objektnavigation aber „Übersicht“, „Arbeiten“ gibt es nicht mehr. Für
   jemanden, der sich noch nicht auskennt, ist ein Verweis auf einen Menüpunkt,
   den es nicht gibt, genau die Art Reibung, die am meisten verunsichert.
   **Bereits behoben** (in diesem Durchgang direkt korrigiert, 440 Tests weiter
   grün).

2. **Die geschriebene Bedienungsanleitung ist im Programm nicht auffindbar.**
   `docs/bedienhilfe.md` existiert, wird aber nirgends in der Oberfläche verlinkt
   (`grep` über `src/` findet keinen einzigen Verweis darauf). Für die
   Zielgruppe „kommt aus Excel, kennt sich nicht aus“ ist eine Anleitung, die
   niemand im Programm findet, so gut wie nicht vorhanden. Zusätzlich ist der
   Inhalt selbst veraltet (beschreibt noch „Lieferungen heute“, „Kontaktanfragen
   heute“, „drei Startbuttons“ – die alte Startseite vor der Objektnavigation).

## B. Echte Bedienbarkeits-Lücken (bestätigt, aber Abwägungssache)

3. **Kontexthilfe gibt es nur auf einer einzigen Seite.** Das „?“-Hilfe-Symbol
   (`order_panel.py:227-231`, öffnet einen Hilfetext per Klick) existiert nur
   bei der Bestellaufnahme. Kundenakte, Lieferscheine, Rechnungen und alle
   sieben Verwaltungs-Unterseiten haben keine vergleichbare Kontexthilfe –
   ausgerechnet dort, wo ein Excel-Umsteiger am ehesten unsicher ist (z. B.
   „Datenbank & Zurücksetzen“, „Firmendaten & E-Rechnung“).

4. **Leere Tabellen erklären sich nicht selbst.** Ein neuer oder noch nie
   belieferter Kunde zeigt in „Mengenliste bearbeiten“ (Bestellaufnahme) und
   in „Letzte Mengen“ (Kundenakte) eine komplett leere Tabelle – nur
   Spaltenköpfe, sonst weißes Feld. Es gibt keinen Hinweis in der Tabelle
   selbst wie „Noch keine Artikel – unten mit „+ Artikel hinzufügen“
   beginnen“. Für jemanden, der nicht weiß, ob das Programm gerade lädt, kaputt
   ist oder einfach nichts zu zeigen hat, ist das ein Moment der Unsicherheit –
   und betrifft potenziell viele der 865 importierten Kunden, die noch keine
   erste Bestellung haben.

5. **Die gefährlichste Aktion der App sieht aus wie jede andere Kachel.** Auf
   der Verwaltung-Startseite (`management_home_panel.py`) haben alle sieben
   Kacheln exakt dieselbe neutrale weiße Optik – „Kunden bearbeiten“ und
   „Datenbank & Zurücksetzen“ sind auf den ersten Blick nicht zu unterscheiden.
   Erst nach dem Klick wird über Text klargestellt, dass es dort um
   unwiderrufliches Löschen geht.

6. **Die „Gefahr“-Einfärbung von Lösch-/Zurücksetzen-Buttons ist sehr dezent.**
   Bestätigt am echten, korrekt gerenderten Button: `#fff7f7`-Hintergrund mit
   `#f1c5c5`-Rahmen (`theme.py:689-698`) – technisch vorhanden, aber ein sehr
   blasses Rosa, das auf den ersten Blick kaum von einem normalen Button zu
   unterscheiden ist. Bei „Position entfernen“ verschmerzbar, bei „Komplette
   Datenbank zurücksetzen“ (bereits durch Doppelbestätigung + Tippen von
   „LÖSCHEN“ gut abgesichert) wäre für die wichtigste Warnfarbe der ganzen App
   etwas mehr visuelles Gewicht angemessen.

## C. Kleinere Beobachtungen (niedrige Priorität)

7. Auf breiten Bildschirmen bleibt rechts auf fast jeder Seite viel Platz
   ungenutzt (Inhalte enden bei ca. 60–70 % der Fensterbreite). Auf dem
   tatsächlichen Büro-PC mit kleinerem Monitor dürfte das kaum auffallen –
   nicht dringend, aber auf einem großen Bildschirm wirkt es unfertig.
8. Die Kundensuche gibt es doppelt: eingebettet auf der Übersicht (Schnellstart
   für eine Bestellung) und vollständig auf der Kunden-Seite (Stammdaten,
   Historie, Dateien). Beide haben unterschiedliche Zwecke, das wird aber
   nirgends erklärt – könnte am Anfang die Frage aufwerfen „welche benutze ich
   jetzt wofür“.

## Empfehlung für die nächsten Schritte

Punkt 1 ist erledigt. Bei Punkt 2 (Bedienungsanleitung) und den Punkten 3–6
lohnt sich vorher eine Priorisierung, weil sie unterschiedlich große Eingriffe
sind – von „ein Hilfe-Button mehr“ bis „Empty-States in mehreren Panels“. Ich
würde vorschlagen, mit 5+6 (Verwaltung-Kachel visuell absichern, Warnfarbe
verstärken) und 4 (Empty-State-Hinweise) anzufangen, weil die den größten
täglichen Unsicherheits-Faktor für eine ungeübte Person betreffen und sich in
überschaubaren, einzeln testbaren Schritten umsetzen lassen.
