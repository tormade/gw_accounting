# Bedienungsanleitung bauen

Aus diesen Dateien entsteht `docs/Bedienungsanleitung_Getraenke_Winklmeier.pdf`.

## Neu bauen

Aus dem Projektordner:

```bash
.venv/bin/python scripts/anleitung/build_manual.py
```

Unter Windows:

```powershell
.venv\Scripts\python scripts\anleitung\build_manual.py
```

Der Lauf dauert ein bis zwei Minuten. Wurde nur Text in `anleitung.html`
geändert, reicht ein schneller Lauf mit den Bildern vom letzten Mal:

```bash
.venv/bin/python scripts/anleitung/build_manual.py --nur-pdf
```

Voraussetzung ist Google Chrome (oder Microsoft Edge unter Windows). Liegt er
woanders, den Pfad in der Umgebungsvariable `GW_CHROME` angeben.

## Was passiert

1. `seed_demo.py` legt unter `tmp/anleitung/demo` eine eigene Datenbank mit
   erfundenen Kunden an (Bäckerei Sonnenschein, Café am Markt …). Die echte
   Datenbank wird nie geöffnet.
2. `take_screenshots.py` startet das Programm unsichtbar auf diesen Daten,
   klickt sich durch alle Bereiche und Dialoge und speichert die Bilder in
   `tmp/anleitung/img`. Dazu kommen Rechnung, Druckfassung, Ladeliste und
   Zahlungserinnerung als Bild. In `meta.json` steht, wo jeder Knopf liegt.
3. `render_pdf.py` setzt `anleitung.html` mit den Bildern und den roten
   Markierungen und druckt es mit Chrome als PDF. Das Inhaltsverzeichnis
   bekommt seine Seitenzahlen in einem zweiten Durchgang.

## Text ändern

Der ganze Text steht in `anleitung.html`. Eine Abbildung sieht so aus:

```html
<fig src="41_rechnungskarte" w="92" m="1=Zahlung erfassen;2=TAB:Pfand;3=@14,170">Bildunterschrift</fig>
```

- `src`: Bildname aus `tmp/anleitung/img` (ohne `.png`).
- `w`: Breite in Prozent der Seite.
- `m`: rote Markierungen, durch `;` getrennt – an einem Knopf (genau der Text
  im Programm), an einem Reiter (`TAB:` + Reitertext) oder an einer festen
  Stelle (`@x,y` in Bildpunkten des Programmfensters).

Die Nummern der Markierungen gehören zur Liste `<ol class="legend">` direkt
unter dem Bild.

## Wenn sich das Programm ändert

- **Neuer oder umbenannter Knopf:** Der Bau bricht mit
  „Knopf '…' nicht gefunden“ ab. Dann in `anleitung.html` den Text der
  Markierung und die Beschreibung anpassen.
- **Verschobene Bereiche:** Markierungen mit festen Koordinaten (`@x,y`)
  wandern nicht mit. Nach dem Bau die betroffenen Seiten ansehen und die Zahlen
  anpassen.
- **Neuer Bildschirm oder Dialog:** In `take_screenshots.py` ein Bild ergänzen
  (`content_shot`, `window_shot` oder `modal_shot`) und es in `anleitung.html`
  einbauen.
- **Daten:** Die Demo-Daten richten sich nach dem Tag des Baus. Im Text stehen
  Beispieldaten aus Oktober 2026 (z. B. „RE-20261025-1“, „September
  abschließen“); bei einem späteren Bau zeigen die Bilder andere Daten. Wer das
  angleichen will, passt die Beispiele im Text an.
