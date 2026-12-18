"""Kopfsache – Nachschub verarbeiten.

Liest alle Aufträge aus neu/*.json (vom n8n-Workflow "Kopfsache Nachschub"),
zeichnet für jedes Rätsel Frage-, Lösungs- und Lösungsweg-Bild (1080x1350),
hängt neue Tage an queue.json an, füllt die Reserve auf, trägt alles in
archiv.json ein und löscht den Auftrag.

Aufruf: python tools/render.py   (aus dem Repo-Hauptordner)
"""
import base64
import glob
import html
import json
import os
import re
import sys
from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "tools", "fonts")
POSTS = os.path.join(ROOT, "posts")
STUFEN = ["leicht", "mittel", "schwer"]
STUFE_TXT = {"leicht": "Leicht", "mittel": "Mittel", "schwer": "Schwer"}
RUBRIKEN = [
    "DER RÄTSELREDAKTEUR", "DER DENKSPORTLER", "DIE MATHELEHRERIN",
    "DER GEDÄCHTNISTRAINER", "DER KREUZWORT-JOURNALIST", "DIE ERGOTHERAPEUTIN",
]
HASHTAGS = ("#rätsel #rätselspaß #gehirnjogging #denksport #knobeln #logikrätsel "
            "#gedächtnistraining #denkaufgabe #rätselzeit #kopfsache")

ARROW = ('<svg width="28" height="28" viewBox="0 0 24 24" style="vertical-align:-3px;margin-left:6px">'
         '<path d="M4 12h15M13 5l7 7-7 7" fill="none" stroke="currentColor" stroke-width="2.6" '
         'stroke-linecap="round" stroke-linejoin="round"/></svg>')
CHECK = ('<svg width="34" height="34" viewBox="0 0 24 24" style="vertical-align:middle;margin-left:10px">'
         '<path d="M4 12.5l5 5L20 6.5" fill="none" stroke="currentColor" stroke-width="2.4" '
         'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def font_face():
    def ff(name, weight, file):
        data = base64.b64encode(open(os.path.join(FONTS, file), "rb").read()).decode()
        return (f"@font-face{{font-family:'{name}';font-weight:{weight};font-style:normal;"
                f"src:url(data:font/woff2;base64,{data}) format('woff2');}}")
    out = [ff("Playfair Display", w, f"playfair-display-latin-{w}-normal.woff2") for w in (700, 800, 900)]
    out += [ff("Inter", w, f"inter-latin-{w}-normal.woff2") for w in (400, 500, 600, 700)]
    return "\n".join(out)


BASE_CSS = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1350px}
body{font-family:'Inter',sans-serif;-webkit-font-smoothing:antialiased;font-variant-numeric:lining-nums}
.page{position:relative;width:1080px;height:1350px;padding:0 80px;display:flex;flex-direction:column}
.head{display:flex;justify-content:space-between;align-items:flex-end;padding-top:76px;padding-bottom:26px;border-bottom:4px solid currentColor}
.logo{font-family:'Playfair Display',serif;font-weight:800;font-size:38px;letter-spacing:2.5px}
.meta{font-size:29px;font-weight:500}
.rubrik{margin-top:48px;font-size:27px;font-weight:700;letter-spacing:3.6px}
h1{font-family:'Playfair Display',serif;font-weight:900;font-size:70px;line-height:1.08;letter-spacing:-1.2px;margin-top:14px}
.foot{position:absolute;left:80px;right:80px;bottom:62px;border-top:2px solid currentColor;padding-top:26px;display:flex;justify-content:space-between;align-items:center;font-size:29px}
.foot .cta{font-weight:700}
b{font-weight:700}
"""

FRAGE_CSS = """
body{background:#F3EFE6;color:#1B1A16}
.rubrik,.cta{color:#B23B1D}
.mid{position:absolute;left:80px;right:80px;top:380px;bottom:170px;display:flex;align-items:center;justify-content:center}
.box{width:840px;background:#fff;border:3px solid #1B1A16;padding:46px 50px;font-size:42px;line-height:1.5}
.box p+p{margin-top:34px}
.dots{display:inline-flex;gap:12px;margin-left:20px;vertical-align:middle}
.dots i{display:inline-block;width:22px;height:22px;border-radius:50%;background:#D8D0C5}
.dots i.on{background:#B23B1D}
"""

LOESUNG_CSS = """
body{background:#1B1A16;color:#F3EFE6}
.rubrik,.cta,.antwort{color:#FF8F52}
.mid{position:absolute;left:80px;right:80px;top:330px;bottom:170px;display:flex;flex-direction:column;justify-content:center}
.antwort{font-family:'Playfair Display',serif;font-weight:900;font-size:120px;line-height:1.05;letter-spacing:-2px}
.erkl{margin-top:34px;font-size:37px;line-height:1.52}
.foot .l{font-size:28px}
"""

WEG_CSS = """
body{background:#F3EFE6;color:#1B1A16}
.tag{display:inline-block;margin-top:46px;background:#B23B1D;color:#fff;font-size:25px;font-weight:700;letter-spacing:3.4px;padding:11px 18px}
h1{font-size:60px;margin-top:24px}
ol{list-style:none;margin-top:36px}
li{display:flex;gap:22px;font-size:32px;line-height:1.38;margin-bottom:26px}
li .n{flex:0 0 48px;height:48px;border-radius:50%;background:#1B1A16;color:#fff;font-size:24px;font-weight:700;display:flex;align-items:center;justify-content:center;margin-top:-1px}
.sol{margin-top:14px;border:3px solid #B23B1D;padding:24px 28px;display:flex;justify-content:space-between;align-items:center;gap:20px}
.sol .k{font-size:31px;white-space:nowrap}
.sol .v{font-family:'Playfair Display',serif;font-weight:800;font-size:50px;color:#B23B1D;text-align:right;line-height:1.1;display:flex;align-items:center}
.foot .l{font-size:27px;max-width:760px}
.cta{color:#B23B1D}
"""

# Schrift verkleinern, bis alles passt
FIT_JS = """
() => {
  const fit = (sel, min, test) => {
    document.querySelectorAll(sel).forEach(el => {
      let fs = parseFloat(getComputedStyle(el).fontSize);
      let guard = 0;
      while (test(el) && fs > min && guard++ < 80) { fs -= 1; el.style.fontSize = fs + 'px'; }
    });
  };
  const over = el => el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1;
  fit('h1', 44, el => el.getBoundingClientRect().height > parseFloat(getComputedStyle(el).lineHeight) * 2 + 4);
  fit('.box', 28, el => el.getBoundingClientRect().height > (el.parentElement.getBoundingClientRect().height));
  fit('.antwort', 56, el => el.scrollWidth > el.clientWidth + 1 || el.getBoundingClientRect().height > parseFloat(getComputedStyle(el).lineHeight) * 2 + 4);
  fit('.erkl', 28, el => el.parentElement.scrollHeight > el.parentElement.clientHeight + 1);
  fit('.sol .v', 30, el => el.getBoundingClientRect().height > parseFloat(getComputedStyle(el).lineHeight) * 2 + 6);
  const page = document.querySelector('.page.weg');
  if (page) {
    const foot = document.querySelector('.foot');
    const tooLow = () => document.querySelector('.sol').getBoundingClientRect().bottom > foot.getBoundingClientRect().top - 30;
    let fs = 32, guard = 0;
    while (tooLow() && fs > 22 && guard++ < 20) { fs -= 1; document.querySelectorAll('li').forEach(li => li.style.fontSize = fs + 'px'); }
  }
  fit('.foot .l', 20, el => el.getBoundingClientRect().height > 44);
}
"""


def inline(text):
    """Text sicher machen, **fett** umsetzen, Zahl + Einheit nicht trennen."""
    t = html.escape(str(text or "").strip())
    t = re.sub(r"(\d) (?=[A-Za-zÄÖÜäöü€%])", "\\1&nbsp;", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return t.replace("\n", "<br>")


def plain(text):
    return re.sub(r"\*\*(.+?)\*\*", r"\1", str(text or "")).strip()


def absaetze(text):
    teile = [p.strip() for p in re.split(r"\n\s*\n", str(text or "")) if p.strip()]
    return "".join(f"<p>{inline(p)}</p>" for p in teile)


def doc(css, body):
    return (f"<!doctype html><html lang='de'><head><meta charset='utf-8'><style>{FONT_CSS}{BASE_CSS}{css}"
            f"</style></head><body>{body}</body></html>")


def meta_text(kind, pos, stufe):
    s = STUFE_TXT[stufe]
    if pos is None:  # Reserve-Rätsel: Position steht erst beim Tausch fest
        return {"frage": s, "loesung": f"Lösung · {s}", "weg": f"Lösungsweg · {s}"}[kind]
    return {"frage": f"{pos}/3 · {s}", "loesung": f"Lösung {pos}/3 · {s}", "weg": f"Lösungsweg {pos}/3 · {s}"}[kind]


def html_frage(r, pos):
    stufe = r["schwierigkeit"]
    n = STUFEN.index(stufe) + 1
    dots = "".join(f"<i class='{'on' if i < n else ''}'></i>" for i in range(3))
    if pos is None:
        cta = f"Lösung{ARROW}"
    else:
        cta = f"Lösungen{ARROW}" if pos == 3 else f"Nächstes Rätsel{ARROW}"
    body = f"""<div class='page'>
<div class='head'><div class='logo'>KOPFSACHE</div><div class='meta'>{meta_text('frage', pos, stufe)}</div></div>
<div class='rubrik'>{inline(r['rubrik'])}</div>
<h1>{inline(r['titel'])}</h1>
<div class='mid'><div class='box'>{absaetze(r['frage'])}</div></div>
<div class='foot'><div>Schwierigkeit<span class='dots'>{dots}</span></div><div class='cta'>{cta}</div></div>
</div>"""
    return doc(FRAGE_CSS, body)


def html_loesung(r, pos):
    stufe = r["schwierigkeit"]
    if pos is None:
        cta = "Morgen: neues Rätsel"
    else:
        cta = "Morgen: 3 neue Rätsel" if pos == 3 else f"Nächste Lösung{ARROW}"
    body = f"""<div class='page'>
<div class='head'><div class='logo'>KOPFSACHE</div><div class='meta'>{meta_text('loesung', pos, stufe)}</div></div>
<div class='rubrik'>DIE LÖSUNG</div>
<div class='mid'><div class='antwort'>{inline(r['loesung_kurz'])}</div><div class='erkl'>{inline(r['loesung_text'])}</div></div>
<div class='foot'><div class='l'>Richtig gelegen? Ab in die Kommentare!</div><div class='cta'>{cta}</div></div>
</div>"""
    return doc(LOESUNG_CSS, body)


def html_weg(r, pos):
    stufe = r["schwierigkeit"]
    schritte = "".join(f"<li><span class='n'>{i}</span><span>{inline(s)}</span></li>"
                       for i, s in enumerate(r.get("schritte") or [], 1))
    fehler = r.get("typischer_fehler") or ""
    links = f"Typischer Fehler: {inline(fehler)}" if fehler else "Nur zur Kontrolle"
    body = f"""<div class='page weg'>
<div class='head'><div class='logo'>KOPFSACHE</div><div class='meta'>{meta_text('weg', pos, stufe)}</div></div>
<div><span class='tag'>NUR FÜR DICH · NICHT POSTEN</span></div>
<h1>{inline(r['titel'])}</h1>
<ol>{schritte}</ol>
<div class='sol'><span class='k'>Lösung auf der Folie</span><span class='v'>{inline(r['loesung_kurz'])}{CHECK}</span></div>
<div class='foot'><div class='l'>{links}</div><div class='cta'>KI-geprüft</div></div>
</div>"""
    return doc(WEG_CSS, body)


def caption(raetsel):
    zeilen = [f"{e} {STUFE_TXT[r['schwierigkeit']]}: {plain(r['titel'])}"
              for e, r in zip(["1️⃣", "2️⃣", "3️⃣"], raetsel)]
    return ("3 Rätsel – wie weit kommst du? 🧠\n\n" + "\n".join(zeilen) +
            "\n\nWisch dich durch – die Lösungen kommen ganz am Ende 👉\n"
            "Schreib in die Kommentare, wie viele du geschafft hast: 1, 2 oder alle 3?\n\n" + HASHTAGS)


def pruefe(r):
    for k in ("schwierigkeit", "titel", "frage", "loesung_kurz", "loesung_text"):
        if not str(r.get(k) or "").strip():
            raise ValueError(f"Feld '{k}' fehlt: {r}")
    if r["schwierigkeit"] not in STUFEN:
        raise ValueError(f"Unbekannte Schwierigkeit: {r['schwierigkeit']}")
    if r.get("rubrik") not in RUBRIKEN:
        r["rubrik"] = "DER DENKSPORTLER"


def main():
    auftraege = sorted(glob.glob(os.path.join(ROOT, "neu", "*.json")))
    if not auftraege:
        print("Keine neuen Aufträge.")
        return

    qpath, apath = os.path.join(ROOT, "queue.json"), os.path.join(ROOT, "archiv.json")
    queue = json.load(open(qpath, encoding="utf-8"))
    archiv = json.load(open(apath, encoding="utf-8")) if os.path.exists(apath) else {"version": 1, "raetsel": []}

    vorhandene = [int(m.group(1)) for f in os.listdir(POSTS) if (m := re.match(r"(\d+)-", f))]
    naechste_nr = max(vorhandene + [r["nr"] for r in archiv["raetsel"]] + [0]) + 1
    naechster_tag = max([t["tag"] for t in queue["tage"]] + [0]) + 1
    queue.setdefault("reserve", {"1": [], "2": [], "3": []})
    queue.setdefault("reserve_nr", [])

    global FONT_CSS
    FONT_CSS = font_face()

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1350}, device_scale_factor=1)

        def render(r, pos):
            nonlocal naechste_nr
            pruefe(r)
            nr = naechste_nr
            naechste_nr += 1
            for kind, fn in (("frage", html_frage), ("loesung", html_loesung), ("weg", html_weg)):
                page.set_content(fn(r, pos))
                page.evaluate("document.fonts.ready")
                page.evaluate(FIT_JS)
                page.screenshot(path=os.path.join(POSTS, f"{nr:02d}-{kind}.jpg"), type="jpeg", quality=92)
            archiv["raetsel"].append({
                "nr": nr, "schwierigkeit": r["schwierigkeit"], "titel": plain(r["titel"]),
                "rubrik": r.get("rubrik", ""), "frage": plain(r["frage"]).replace("\n", " "),
                "loesung": f"{plain(r['loesung_kurz'])} {plain(r['loesung_text'])}",
                "quelle": "n8n", "erstellt": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            })
            return nr

        for pfad in auftraege:
            auftrag = json.load(open(pfad, encoding="utf-8"))
            for tag in auftrag.get("tage", []):
                tag = sorted(tag, key=lambda r: STUFEN.index(r["schwierigkeit"]))
                if [r["schwierigkeit"] for r in tag] != STUFEN:
                    print(f"Übersprungen (nicht leicht/mittel/schwer): {pfad}")
                    continue
                nrs = [render(r, i) for i, r in enumerate(tag, 1)]
                queue["tage"].append({
                    "tag": naechster_tag,
                    "raetsel_nr": nrs,
                    "titel": " · ".join(plain(r["titel"]) for r in tag),
                    "bilder": [f"posts/{n:02d}-frage.jpg" for n in nrs] + [f"posts/{n:02d}-loesung.jpg" for n in nrs],
                    "caption": caption(tag),
                    "wege": [f"posts/{n:02d}-weg.jpg" for n in nrs],
                })
                print(f"Tag {naechster_tag}: Rätsel {nrs}")
                naechster_tag += 1
            for r in auftrag.get("reserve", []):
                nr = render(r, None)
                key = str(STUFEN.index(r["schwierigkeit"]) + 1)
                queue["reserve"].setdefault(key, []).append({
                    "nr": nr, "titel": plain(r["titel"]),
                    "frage": f"posts/{nr:02d}-frage.jpg", "loesung": f"posts/{nr:02d}-loesung.jpg",
                    "weg": f"posts/{nr:02d}-weg.jpg",
                })
                queue["reserve_nr"].append(nr)
                print(f"Reserve {r['schwierigkeit']}: Rätsel {nr}")
            os.remove(pfad)
        browser.close()

    json.dump(queue, open(qpath, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    json.dump(archiv, open(apath, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


FONT_CSS = ""

if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # sichtbar im Actions-Log
        print(f"FEHLER: {e}", file=sys.stderr)
        raise
