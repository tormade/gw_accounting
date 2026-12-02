# E-Rechnung: Rechts- und Programmprüfung (Stand 26.11.2026)

Frage: Erfüllt das Programm die gesetzlichen Anforderungen an die E-Rechnung, und erzeugt es ab dem 01.01.2027 gesetzlich konforme E-Rechnungen?

Keine Steuerberatung. Die steuerlichen Einzelfragen (Pfand bei 7 %, Lieferpauschale bei gemischten Sätzen) mit dem Steuerberater bestätigen.

## Kurzfazit

**Das Format stimmt.** Das Programm erzeugt einen ZUGFeRD/Factur-X-Hybrid im Profil EN 16931. Das ist nach § 14 Abs. 1 UStG und dem BMF-Schreiben vom 15.10.2025 ein zulässiges E-Rechnungsformat. Alle Pflichtangaben nach § 14 Abs. 4 UStG stehen im XML-Teil, auch das Leistungsdatum. Für den Normalfall (alles 19 %, Überweisung) hat der offizielle KoSIT-Prüfer im Sommer 0 Fehler gemeldet. Meine Nachprüfung mit dem heutigen Code bestätigt das.

**Fertig für den 01.01.2027 ist es noch nicht.** Vor dem Jahreswechsel müssen drei Dinge erledigt sein:

1. **Fehler beim 7-%-Steuersatz.** Die XML schreibt `7.000000000000001` statt `7` (Gleitkomma-Rest). Das betrifft jede Rechnung mit H-Milch o. ä. Ein falscher Steuersatz ist laut BMF ein Inhaltsfehler, auch wenn kein Prüfprogramm anschlägt. Die Behebung ist klein.
2. **Versandweg.** Ab 2027 ist eine B2B-Rechnung über 250 € nur dann ordnungsgemäß, wenn die Datei elektronisch beim Kunden ankommt, z. B. per E-Mail. Ein Ausdruck auf Papier ist eine „sonstige Rechnung“, und der Kunde verliert daraus formal den Vorsteuerabzug. Das Programm druckt und legt ab, kann aber nicht versenden. Es weiß auch nicht, welcher Kunde ein Unternehmer ist.
3. **Inbetriebnahme.** Die E-Rechnung ist standardmäßig ausgeschaltet. Laut `FORTSCHRITT.md` ist „echte Firmendaten eintragen, dann E-Rechnung aktivieren“ noch offen. Auf dem Produktivrechner prüfen. Achtung: Dezember-Lieferungen, die erst im Januar 2027 berechnet werden, brauchen schon eine E-Rechnung (siehe 1.1).

Dazu kommen zwei steuerliche Inhaltsfragen (Leergut-Rückgabe und Lieferpauschale immer zu 19 %) und eine Lücke bei der Aufbewahrung („PDF neu erzeugen“ überschreibt ausgestellte Rechnungen).

---

## 1. Rechtslage

### 1.1 Zeitplan (§ 27 Abs. 38 UStG)

Maßgeblich ist, **wann die Lieferung ausgeführt wurde**, nicht das Rechnungsdatum.

| Lieferung ausgeführt | Was erlaubt ist |
|---|---|
| 01.01.2025–31.12.2026 | Papier oder (mit Zustimmung) PDF. Die Rechnung muss **bis 31.12.2026** ausgestellt sein (Nr. 1). |
| 2027, Gesamtumsatz 2026 **über** 800.000 € | **E-Rechnung Pflicht.** Nr. 2 gilt nicht. Laut `FORTSCHRITT.md` trifft das auf Winklmeier zu. |
| 2027, Gesamtumsatz 2026 bis 800.000 € | Papier/PDF noch bis 31.12.2027 (Nr. 2) |
| 2027, EDI-Verfahren | mit Zustimmung bis 31.12.2027 (Nr. 3), egal welcher Umsatz |
| ab 2028 | E-Rechnung Pflicht für alle |

Den **Empfang** von E-Rechnungen (z. B. von Brauerei und Großhandel) muss jedes Unternehmen schon seit 01.01.2025 können. Das gehört nicht zu diesem Programm, sondern zum Betrieb bzw. zur Buchhaltung.

### 1.2 Für welche Rechnungen die Pflicht gilt

- **Pflicht:** Der Kunde ist ein Unternehmer und kauft für sein Unternehmen, beide sitzen im Inland (Abschn. 14.1 Abs. 4 UStAE n. F.). Bei Winklmeier sind das Gastronomie, Metzgereien, Büros, Handwerker usw.
- **Ausnahmen:**
  - Rechnungen bis **250 € brutto** (Kleinbetragsrechnung, Abschn. 14.6 Abs. 4). Maßgeblich ist der Gesamtbetrag der Rechnung. Viele einzelne Lieferungen liegen darunter; das Golden-Beispiel Metzgerei Karl mit 186,38 € dürfte z. B. auf Papier bleiben.
  - Privatkunden (B2C).
  - Juristische Personen ohne Unternehmen, z. B. Vereine im ideellen Bereich (Abschn. 14.1 Abs. 8).
- Hält man einen Unternehmer für einen Privatkunden und konnte das nicht erkennen, wird das nicht beanstandet (Abschn. 14.1 Abs. 6).
- Eine E-Rechnung darf man auch dort ausstellen, wo sie nicht Pflicht ist. Ein Hybrid-PDF für alle Kunden ist also unschädlich. Nur der **Versandweg** muss für Pflichtfälle elektronisch sein.

### 1.3 Anforderungen an Format und Inhalt (BMF-Schreiben vom 15.10.2025)

- **Zulässiges Format:** EN 16931. Ausdrücklich genannt ist ZUGFeRD ab Version 2.0.1, außer den Profilen MINIMUM und BASIC-WL (Abschn. 14.1 Abs. 14). Unser Profil EN 16931 ist zulässig.
- **Hybrid:** Führend ist der XML-Teil. Weicht das PDF ab, gilt die XML (Abschn. 14.4 n. F.). Ein PDF mit abweichenden Pflichtangaben kann eine zweite Rechnung nach § 14c UStG sein. Rundungsdifferenzen und verkürzte Texte sind unschädlich (Abschn. 14c.1 Abs. 4a).
- **Alle Pflichtangaben gehören in die XML** (Abschn. 14.5 Abs. 1 S. 4–5). Ein Verweis auf eine Anlage oder einen Lieferschein genügt bei der E-Rechnung nicht (Abschn. 14.5 Abs. 1 S. 19).
- **Steuernummer oder USt-IdNr.** muss im strukturierten Teil stehen (Abschn. 14.5 Abs. 9 S. 6).
- **Leistungsdatum** muss im strukturierten Format stehen. Ein Satz wie „Leistungsdatum = Rechnungsdatum“ reicht nur bei sonstigen Rechnungen (Abschn. 14.5 Abs. 16 S. 3–4).
- **Drei Fehlerarten** (Rn. 6a, 6b, 35a):
  - *Formatfehler*: Die Syntax bzw. das Schema ist verletzt. Dann ist das Dokument **keine E-Rechnung**, sondern eine sonstige Rechnung, und bei bestehender Pflicht nicht ordnungsgemäß.
  - *Geschäftsregelfehler* (Schematron-Regeln wie BR-CO-26): umsatzsteuerlich nur schädlich, wenn eine Pflichtangabe betroffen ist. Der Empfänger kann die Rechnung aber trotzdem technisch zurückweisen.
  - *Inhaltsfehler*: Eine Pflichtangabe ist falsch, z. B. **ein falscher Steuersatz**. Das gilt auch dann, wenn der Prüfer nichts meldet.
- **Validierung:** Auf das Ergebnis eines geeigneten Prüfprogramms darf man sich verlassen. Es empfiehlt sich, den Prüfbericht aufzubewahren (Rn. 35a).
- **Berichtigung und Storno** müssen ebenfalls als E-Rechnung mit passendem Rechnungstyp erfolgen (Abschn. 14.11 Abs. 1 S. 7–8). Für Lieferungen, die noch unter die Übergangsregel fallen, ist das nicht nötig (S. 9).
- **Übermittlung:** E-Mail, Portal oder Download sind zulässig. Der Kunde muss nicht zustimmen (Abschn. 14.1 Abs. 4 S. 4–6). Kann der Kunde nicht empfangen, ist die Pflicht trotzdem erfüllt, wenn der Versand nachweisbar ist, z. B. durch ein Sendeprotokoll (Abs. 5 S. 5).
- **Aufbewahrung:** 8 Jahre (§ 14b UStG). Mindestens die XML muss **unverändert in ihrer ursprünglichen Form** vorliegen und maschinell auswertbar sein (Abschn. 14b.1 Abs. 1 S. 2–5, Abs. 5). Die Ablage außerhalb eines GoBD-Systems ist umsatzsteuerlich nicht allein schädlich. Die GoBD gelten für die Abgabenordnung trotzdem.

### 1.4 ZUGFeRD-Versionen

- **2.4** (Dezember 2025, gültig seit 15.01.2026): Das Leistungsdatum muss maschinenlesbar sein. Leere Elemente sind veraltet.
- **2.5** (Juni 2026) und Korrigendum **2.5.2** (August 2026): neue Codelisten und Prüfregeln; Neuerungen vor allem im Profil EXTENDED.
- Rechtlich zulässig ist jede Version ab 2.0.1. Unsere XML besteht die Schemaprüfung der **Factur-X 1.09 (= ZUGFeRD 2.5)**, die in `factur-x==6.8` enthalten ist.

---

## 2. Was das Programm heute macht

- `services/e_invoice_service.py` baut die XML mit `drafthorse` (ZUGFeRD-2.3-Modell) und bettet sie mit `factur-x` in das Rechnungs-PDF ein. Vorher prüft `factur-x` gegen das Schema (`check_xsd=True`). Dazu kommen ein PDF/A-3-Farbprofil und eingebettete Schriften.
- Netto und MwSt. kommen für PDF und XML aus derselben Berechnung (`kern/regeln/beleg.berechne_beleg`): je Zeile vom Brutto zurückgerechnet, Rundungsrest auf die größte Zeile.
- Der Rechnungstyp ist 380, eine Storno-„Gutschrift“ ist 381 mit Verweis auf die Originalrechnung (BT-25/26).
- Leistungsdatum (BT-72) = Lieferdatum. Zahlungsart: 58 (Überweisung), 59 (Lastschrift), 10 (bar).
- Der Schalter „E-Rechnung für neue Rechnungen aktivieren“ steht **standardmäßig auf aus**. Mit `TODO:`-Platzhaltern lässt er sich nicht einschalten.
- Einen Versand gibt es nicht. Rechnungen werden gedruckt (Druckfassung ohne Briefbogen) und im Kundenordner bzw. in der DATEV-Kopie abgelegt.

## 3. Prüfung

**Methode:**

- Code gelesen.
- Mit dem echten Programmcode acht Test-E-Rechnungen für kritische Fälle erzeugt: 19 % mit Leergut, 7 %/19 % gemischt mit Pauschale, nur Leergut, Storno, nur Steuernummer, Lastschrift, ohne IBAN, ohne Datum/Adresse.
- Alle gegen das Schema Factur-X 1.09 geprüft. Alle acht bestehen es, also **kein Formatfehler**.
- Die wichtigsten Geschäftsregeln aus dem offiziellen Factur-X-1.09-Schematron nachgebildet (BR-CO-10/14/15/17, BR-S-08, BR-CO-26, BR-61, leere Elemente). Das Schematron liegt in der installierten Bibliothek, braucht zum Ausführen aber Saxon (Java bzw. `saxonche`); beides ist hier nicht installiert.
- Eine echte PDF/A-Prüfung mit veraPDF war hier nicht möglich.
- Prüfskript und erzeugte Dateien liegen nur in der Sitzungsablage, nicht im Projekt.

### 3.1 Pflichtangaben § 14 Abs. 4 UStG in der XML

| Pflichtangabe | XML-Feld | Ergebnis |
|---|---|---|
| Name und Anschrift des Verkäufers | BT-27, BG-5 | ✓ aus den Firmendaten (aktuelle Daten, kein Stand vom Ausstellungstag) |
| Name und Anschrift des Kunden | BT-44, BG-8 | ✓ Freitext wird zerlegt. Ohne erkennbare PLZ steht alles in der Adresszeile (vollständig, aber unstrukturiert) |
| Steuernummer oder USt-IdNr. | BT-31 (VA) / BT-32 (FC) | ✓ beide werden geschrieben |
| Ausstellungsdatum | BT-2 | ✓ Belegdatum (siehe B6 zum Fall ohne Datum) |
| Fortlaufende Nummer | BT-1 | ✓ |
| Menge und Art | BT-129, BT-153 | ✓ Artikelname und Menge. Einheit immer „C62/Stück“ (B8) |
| Zeitpunkt der Lieferung | BT-72 | ✓ (ab ZUGFeRD 2.4 maschinenlesbar Pflicht) |
| Entgelt nach Steuersätzen | BG-23 | ✓ Summen stimmen exakt (BR-CO-10, BR-S-08) |
| Steuersatz und Steuerbetrag | BT-119, BT-117 | ⚠ **bei 7 %: `7.000000000000001`** (A1). Leergut und Pauschale immer 19 % (A4, A5) |
| Im Voraus vereinbarte Entgeltminderung | BT-20 | – das Programm kennt kein Skonto. Gibt es Skonto- oder Bonusabsprachen, gehören sie in die Rechnung (Abschn. 14.5 Abs. 19) |

### 3.2 Befunde

#### A – vor dem 01.01.2027 beheben

**A1. 7-%-Steuersatz wird als `7.000000000000001` geschrieben.** – *Behoben am 26.11.2026:* `e_invoice_service._satz_prozent` rundet den Satz auf zwei Nachkommastellen (XML jetzt `7.0`/`19.0`). Neuer Test `test_xml_steuersatz_7_prozent_ohne_gleitkommarest`, 959 Tests grün. PDF und Belegkarte waren nicht betroffen (Formatierung `:g`). Noch nicht committet.

- *Ursache:* `e_invoice_service.py:122/152` rechnet `zeile.mwst_satz * 100`, und `0.07 * 100` ergibt in Python 7.000000000000001. Bei 19 % passiert das zufällig nicht. Kein Test deckt 7 % in der XML ab. Die externe Validierung stammt aus der Zeit vor der 7-%-Umstellung.
- *Folge:* Das Schema ist zufrieden, weil die Zahl eine gültige Dezimalzahl ist. Der ausgewiesene Steuersatz ist aber formal falsch (BMF: Inhaltsfehler). Die Buchhaltungssoftware der Kunden (DATEV o. ä.) ordnet 7,000000000000001 % oft keinem Steuerschlüssel zu.
- *Behebung:* Satz auf zwei Nachkommastellen runden, besser die Sätze durchgängig als `Decimal` bzw. ganze Prozent führen. Dazu ein Test mit 7 % in der XML.

**A2. Versand: Papier reicht für B2B über 250 € ab 2027 nicht mehr.**

- Ein ausgedrucktes ZUGFeRD-PDF ist eine Papierrechnung, also eine sonstige Rechnung. Ist die E-Rechnung Pflicht, ist eine solche Rechnung nicht ordnungsgemäß, und der Kunde hat daraus formal keinen Vorsteuerabzug (Abschn. 15.2a Abs. 1 S. 3–4).
- Das Programm hat keinen Versand. Es weiß nicht, ob ein Kunde Unternehmer ist (kein Merkmal Geschäfts- oder Privatkunde). Das Feld „Rechnungs-E-Mail“ wird gepflegt, aber nirgends benutzt.
- *Mindestens:* klare Arbeitsanweisung „B2B-Rechnungen über 250 € als PDF-Datei per Mail an die Rechnungs-E-Mail, kein Ausdruck statt Mail“.
- *Besser im Programm:*
  - ein Kundenmerkmal „Geschäftskunde“;
  - bei Rechnungen über 250 € an Geschäftskunden ein Hinweis „muss elektronisch versendet werden“;
  - ein Knopf „per Mail senden“ mit Versandprotokoll (dient auch als Nachweis, falls der Kunde nicht empfangen kann).

**A3. Inbetriebnahme auf dem Produktivrechner.**

- E-Rechnung einschalten und die Firmendaten mit echten Werten füllen (USt-IdNr., Steuernummer, IBAN/BIC, Anschrift).
- Die Testdaten-Firma „TESTDATEN“ sperrt den Schalter nicht, es gibt nur einen Hinweis.
- Spätestens für die erste Rechnung über Lieferungen ab 01.01.2027 muss das fertig sein. Weil Papier für 2026er-Lieferungen nur bis 31.12.2026 ausgestellt werden darf, gilt das auch schon für **Dezember-Lieferungen, die im Januar berechnet werden**.

#### B – steuerlich klären bzw. zeitnah beheben

**B4. Leergut-Rückgaben bekommen immer 19 %.**

- `e_invoice_service.py:102-105` und `kern/regeln/beleg.py` geben Rückgaben keinen eigenen Satz.
- Die Pfanderstattung für Warenumschließungen (Flaschen, Kästen) mindert das Entgelt der ursprünglichen Lieferung und folgt deren Steuersatz (Abschn. 10.1 Abs. 8 UStAE; BMF zu Transportbehältnissen). Ein Milchkasten zurück muss also mit 7 % gemindert werden.
- Mitgeliefertes Pfand ist richtig, weil es am Artikel hängt und dessen Satz bekommt.
- *Behebung:* Steuersatz je Leergut-Art. Für Paletten als Transporthilfsmittel gelten wieder 19 %.

**B5. Lieferpauschale bei gemischten Lieferungen (7 % + 19 %) immer 19 %.**

- Die Pauschale ist eine Nebenleistung und teilt den Steuersatz der Ware. Bei gemischten Lieferungen wird üblicherweise nach dem Verhältnis der Entgelte aufgeteilt.
- Der Betrag ist klein (3,90 €), formal ist der Satz aber falsch, wenn Milch mitgeliefert wurde.
- Mit dem Steuerberater festlegen: aufteilen oder eine abgestimmte Vereinfachung.

**B6. „PDF neu erzeugen“ überschreibt ausgestellte Rechnungen.**

- `document_archive_service._regenerate_document_asset` schreibt das Rechnungs-PDF samt XML neu. Dabei kommen die **aktuellen** Firmendaten zum Einsatz, und die Festschreibung (`kern/regeln/festschreibung.py`) wird nicht geprüft, sie greift nur beim Löschen.
- Die versandte E-Rechnung muss aber unverändert aufbewahrt werden (Abschn. 14b.1). Abweichende Mehrstücke sind ein § 14c-Risiko.
- Teilweiser Schutz: die DATEV-Kopie der ersten PDF.
- *Behebung:* Rechnungs- und Gutschrift-PDF nach dem ersten Erzeugen festschreiben (siehe `docs/vorschlag-belegausgabe-2026-10-11.md`). Ein Neuerzeugen nur, solange nichts versandt bzw. gedruckt wurde. Sonst Storno und neue Rechnung.
- Fehlt das Belegdatum, setzt die XML außerdem den Tag der Erzeugung als Rechnungsdatum und schreibt ein leeres Lieferelement (Warnung PEPPOL-EN16931-R008).

**B7. Erzeugen ohne harte Pflichtdatenprüfung.**

- Die Aktivierung ist abgesichert, die einzelne Erzeugung nicht. Die Hinweise blockieren nichts.
- Ohne USt-IdNr. (nur Steuernummer) verletzt die XML **BR-CO-26**. Ohne IBAN bei Überweisung verletzt sie **BR-61**. Beides sind Fehler (nicht nur Warnungen) im offiziellen Factur-X-1.09-Schematron.
- Umsatzsteuerlich ist das unschädlich, weil die Steuernummer als Pflichtangabe vorhanden ist. Prüfende Kundensysteme lehnen die Rechnung aber ab.
- *Behebung:* Erzeugung bei fehlender USt-IdNr./IBAN sperren oder die Handelsregisternummer als BT-30 mitschreiben. Die Felder gibt es im Firmenprofil schon.

#### C – Qualität und Empfängerfreundlichkeit

**C8. Lastschrift (Code 59):**

- Mandatsreferenz (BT-89), Gläubiger-ID (BT-90) und Kunden-IBAN (BT-91) fehlen. Dafür steht das eigene Konto im Überweisungsfeld (BG-17).
- Umsatzsteuerlich egal. Für die SEPA-Vorabankündigung und die Kundenbuchhaltung gehören die Angaben aber hinein. Datenfelder dafür fehlen noch.

**C9. Pfand ist in den Stückpreis eingerechnet**, das PDF zeigt es dagegen getrennt.

- Rechtlich zulässig, weil Pfand Teil des Entgelts ist.
- Für den Preisabgleich beim Kunden sind eigene Pfandzeilen üblich und klarer. Das löst auch B4 sauber.

**C10. Mengeneinheit immer „C62“ (Stück).**

- Die Artikel kennen schon Kiste, Flasche, Fass, Karton und Palette. Die offiziellen Codes XCR, XBO, XBA, XCT und XPX stehen in der Factur-X-Codeliste.

**C11. Storno heißt „Gutschrift“.**

- Umsatzsteuerlich ist „Gutschrift“ die Abrechnung durch den Kunden (§ 14 Abs. 2 S. 5 UStG). Der Typcode 381 mit Bezug auf die Originalrechnung passt.
- Als Belegtitel wäre „Stornorechnung“ bzw. „Rechnungskorrektur“ eindeutiger.

**C12. Validierung nicht automatisiert.**

- Die externe Prüfung (KoSIT 0 Fehler, veraPDF PDF/A-3 erfüllt) stammt aus der Zeit vor 7 %, Storno, Lastschrift und Briefbogen-Hintergrund.
- Das Factur-X-1.09-Schematron liegt schon in der Bibliothek. Mit `saxonche` als Testabhängigkeit könnte die Testsuite jede Variante gegen das offizielle Regelwerk prüfen.
- Vor dem Start: je eine echte Rechnung (19 %, gemischt, Storno, Lastschrift) extern validieren und die Prüfberichte aufbewahren (Rn. 35a).

**C13. Bibliotheken.**

- `factur-x` ist auf 6.8 gepinnt (aktuell 7.10), bringt aber schon XSD und Schematron 1.09 mit. Rechtlich ist kein Wechsel nötig.
- `drafthorse 2025.2.0` ist die neueste Version (Modell ZUGFeRD 2.3, Ausgabe valide gegen 1.09).

**Nicht betroffen:**

- XRechnung: laut `FORTSCHRITT.md` keine Behördenkunden. Kommen öffentliche Auftraggeber dazu (Schule, Gemeinde), brauchen die meist XRechnung mit Leitweg-ID (BT-10).
- Rundung: Durch die Rückrechnung vom Brutto weicht die MwSt. je Satz gelegentlich um 1 Cent von „Netto × Satz“ ab. Das offizielle Schematron toleriert bei BR-CO-17 ±1,00. Mustang meldet nur einen Hinweis.
- Negative Mengen bei Leergut (positiver Preis) und negative Rechnungssummen bei reiner Leergut-Abholung sind zulässig.

## 4. Reihenfolge bis zum Jahreswechsel

1. ~~A1 beheben (7 %) mit Test.~~ Erledigt am 26.11.2026.
2. B4 und B5 mit dem Steuerberater klären und umsetzen. A1 und B4 zusammen machen 7-%-Rechnungen korrekt.
3. B6: Rechnungs-PDF nach dem Erzeugen festschreiben.
4. B7: Erzeugung bei fehlender USt-IdNr./IBAN sperren.
5. A2: Kundenmerkmal Geschäftskunde, Pflicht-Hinweis über 250 € und Versand per Mail (mindestens als Arbeitsanweisung).
6. C12: Schematron-Prüfung in die Tests aufnehmen; je Variante eine externe Validierung mit abgelegtem Prüfbericht.
7. A3: auf dem Produktivrechner Firmendaten prüfen, E-Rechnung einschalten, eine Probe-Rechnung an einen Geschäftskunden schicken.
8. Danach C8–C11 nach Bedarf.

## Quellen

- BMF-Schreiben vom 15.10.2025, Einführung der obligatorischen E-Rechnung: https://www.bundesfinanzministerium.de/Content/DE/Downloads/BMF_Schreiben/Steuerarten/Umsatzsteuer/Umsatzsteuer-Anwendungserlass/2025-10-15-einfuehrung-obligatorische-e-rechnung.pdf
- § 27 Abs. 38 UStG: https://www.gesetze-im-internet.de/ustg_1980/__27.html
- § 14 UStG: https://www.gesetze-im-internet.de/ustg_1980/__14.html
- ZUGFeRD 2.4 (FeRD/Community): https://www.zugferd-community.net/en/blog/2025-12-05-ferd_veroeffentlicht_zugferd_2_4_factur-x_1_08
- ZUGFeRD 2.4, Validierungsänderungen (Mustang): https://www.mustangproject.org/whats-new-in-zugferd-2-4-and-else/
- ZUGFeRD 2.5: https://www.zugferd-community.net/en/blog/2026-06-11-zugferd_2_5_veroeffentlicht
- ZUGFeRD 2.5.2: https://rechnex.de/blog/zugferd-2-5
- Pfandrückgabe als Entgeltminderung zum Satz der Ware: https://www.iww.de/mbp/steuern-und-bilanzierung-aktuell/umsatzsteuer-umsatzsteuer-bei-pfandgeldern-fuer-transporthilfsmittel-und-warenumschliessungen-f74100
- factur-x (Changelog): https://github.com/akretion/factur-x · drafthorse: https://pypi.org/project/drafthorse/
- Regeltexte BR-CO-17 (Toleranz ±1), BR-CO-26, BR-61: Factur-X-1.09-Schematron in der installierten Bibliothek (`facturx/xsd_and_schematron/facturx-en16931/Factur-X_1.09_EN16931.xsl`)
