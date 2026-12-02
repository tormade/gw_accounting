"""Baut die Bedienungsanleitung aus anleitung.html und den Bildschirmfotos.

Bilder zuschneiden, Abbildungen mit roten Markierungen einsetzen, mit Chrome
(ohne Fenster) als PDF drucken. Zwei Durchgaenge: Der erste ermittelt, auf
welcher Seite jede Ueberschrift steht, der zweite traegt die Seitenzahlen ins
Inhaltsverzeichnis ein.

In anleitung.html steht eine Abbildung als
    <fig src="bildname" w="92" m="1=Knopftext;2=TAB:Reitertext;3=@x,y">Bildunterschrift</fig>
w = Breite in Prozent, m = Markierungen: an einem Knopf (Text wie im Programm),
an einem Reiter oder an festen Koordinaten (logische Pixel des Bildschirmfotos).

Aufruf (meist ueber build_manual.py): render_pdf.py <arbeitsordner> <ziel.pdf>
Chrome wird gesucht; ein anderer Pfad laesst sich mit GW_CHROME setzen.
"""

from html import escape, unescape
import json
import os
from pathlib import Path
import shutil
import unicodedata
import re
import subprocess
import sys

from PIL import Image, ImageChops
from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "anleitung.html"
WORK = Path(sys.argv[1]).resolve()
TARGET = Path(sys.argv[2]).resolve()
TARGET.parent.mkdir(parents=True, exist_ok=True)
IMG = WORK / "img"
TRIM = WORK / "img_trim"
TRIM.mkdir(exist_ok=True)
META = json.loads((IMG / "meta.json").read_text(encoding="utf-8"))
CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
)


def find_chrome() -> str:
    configured = os.environ.get("GW_CHROME")
    if configured:
        return configured
    for candidate in CHROME_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    for name in ("google-chrome", "chromium", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("Chrome nicht gefunden. Pfad mit der Umgebungsvariable GW_CHROME angeben.")


CHROME = find_chrome()


def save_small(image: Image.Image, target: Path) -> None:
    """256-Farben-PNG: sieht bei Bildschirmfotos gleich aus, macht die PDF etwas kleiner."""
    image.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(target, optimize=True)


def trim(name: str) -> tuple[Path, int, int]:
    """Leeren Hintergrund rechts/unten abschneiden; oben/links bleibt (Markierungen)."""
    source = IMG / f"{name}.png"
    target = TRIM / f"{name}.png"
    image = Image.open(source).convert("RGB")
    if name in ("70_pdf_rechnung", "71_pdf_druckfassung", "70_pdf_lieferschein") or name.startswith("01_"):
        save_small(image, target)
        return target, image.width, image.height
    background = image.getpixel((image.width - 3, image.height - 3))
    diff = ImageChops.difference(image, Image.new("RGB", image.size, background)).convert("L")
    box = diff.point(lambda p: 255 if p > 10 else 0).getbbox()
    margin = 36
    right = image.width if box is None else min(image.width, box[2] + margin)
    bottom = image.height if box is None else min(image.height, box[3] + margin)
    # Breite nur bei Dialogen kuerzen, Seiten behalten ihre volle Breite.
    if META.get(name, {}).get("w", 9999) >= 1000:
        right = image.width
    image = image.crop((0, 0, right, bottom))
    save_small(image, target)
    return target, image.width, image.height


def marker_positions(name: str, spec: str, width: int, height: int) -> list[tuple[str, float, float]]:
    if not spec:
        return []
    meta = META[name]
    scale = Image.open(IMG / f"{name}.png").width / meta["w"]
    found = []
    for part in spec.split(";"):
        number, _, target = part.strip().partition("=")
        nth = 0
        if "#" in target and not target.startswith("@"):
            target, nth_text = target.rsplit("#", 1)
            nth = int(nth_text) - 1
        if target.startswith("@"):
            x, y = (float(v) for v in target[1:].split(","))
        else:
            matches = [b for b in meta["buttons"] if b["text"].split("\n")[0] == target]
            if len(matches) <= nth:
                raise SystemExit(f"{name}: Knopf '{target}' nicht gefunden")
            button = matches[nth]
            # Markierung als Abzeichen auf die linke obere Ecke, damit der Text lesbar bleibt.
            x = button["x"] - 2
            y = button["y"] - (8 if button["text"].startswith("TAB:") else 2)
        found.append((number, x * scale / width * 100, y * scale / height * 100))
    return found


FIG = re.compile(r'<fig\s+(?P<attrs>[^>]*)>(?P<cap>.*?)</fig>', re.S)
ATTR = re.compile(r'(\w+)="([^"]*)"')


def figure(match: re.Match) -> str:
    attrs = dict(ATTR.findall(match.group("attrs")))
    name = attrs["src"]
    width = attrs.get("w", "100")
    path, px_w, px_h = trim(name)
    markers = marker_positions(name, attrs.get("m", ""), px_w, px_h)
    spans = "".join(
        f'<span class="mk" style="left:{x:.2f}%;top:{y:.2f}%">{escape(n)}</span>' for n, x, y in markers
    )
    caption = match.group("cap").strip()
    caption_html = f"<figcaption>{caption}</figcaption>" if caption else ""
    return (
        f'<figure class="shot" style="width:{width}%"><div class="frame">'
        f'<img src="{path.as_uri()}" alt="">{spans}</div>{caption_html}</figure>'
    )


def render(html: str, pdf: Path) -> None:
    # Neben img_trim ablegen: Die Titelseite verweist relativ auf ihr Bild.
    out_html = WORK / "anleitung_build.html"
    out_html.write_text(html, encoding="utf-8")
    subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--allow-file-access-from-files",
         "--generate-pdf-document-outline", f"--print-to-pdf={pdf}", out_html.as_uri()],
        check=True, capture_output=True, timeout=240,
    )


def norm(text: str) -> str:
    return re.sub(r"[\s\-\u2010\u00ad]+", "", unicodedata.normalize("NFKC", text)).lower()


def page_numbers(pdf: Path, headings: dict[str, str]) -> dict[str, int]:
    reader = PdfReader(str(pdf))
    pages = [norm(page.extract_text() or "") for page in reader.pages]
    # Das Inhaltsverzeichnis endet auf der ersten Seite, die den letzten Eintrag enthaelt.
    last_key = norm(list(headings.values())[-1])
    skip_pages = next(i for i, text in enumerate(pages) if last_key in text) + 1
    result = {}
    for anchor, title in headings.items():
        key = norm(title)
        for index, text in enumerate(pages):
            if index < skip_pages:
                continue
            if key in text:
                result[anchor] = index + 1
                break
    return result


source = SOURCE.read_text(encoding="utf-8")
source = re.sub(r"(<table[^>]*>)\s*(<tr><th>.*?</tr>)", r"\1<thead>\2</thead><tbody>", source, flags=re.S)
source = source.replace("</table>", "</tbody></table>")
html = FIG.sub(figure, source)
HEAD = re.compile(r'<h([23]) id="([^"]+)"[^>]*><span class="nr">(.*?)</span>(.*?)</h\1>', re.S)
headings = {m.group(2): unescape(m.group(3) + " " + re.sub(r"<[^>]+>", "", m.group(4))) for m in HEAD.finditer(html)}
toc = ['<nav class="toc">']
for m in HEAD.finditer(html):
    level, anchor, number = m.group(1), m.group(2), unescape(m.group(3))
    rest = unescape(re.sub(r"<[^>]+>", "", m.group(4))).strip()
    toc.append(
        f'<a class="toc{level}" href="#{anchor}"><span class="tn">{escape(number)}</span>'
        f'<span class="tt">{escape(rest)}</span><span class="tp">{{{{PG:{anchor}}}}}</span></a>'
    )
toc.append("</nav>")
html = html.replace("<!--TOC-->", "\n".join(toc))
first_pass = WORK / "pass1.pdf"
render(re.sub(r"\{\{PG:[^}]+\}\}", "00", html), first_pass)
numbers = page_numbers(first_pass, headings)
missing = [a for a in headings if a not in numbers]
if missing:
    print("Seitenzahl nicht gefunden:", missing)
html = re.sub(r"\{\{PG:([^}]+)\}\}", lambda m: str(numbers.get(m.group(1), "")), html)
render(html, TARGET)
reader = PdfReader(str(TARGET))
print("Seiten:", len(reader.pages), "Groesse:", round(TARGET.stat().st_size / 1e6, 1), "MB")
