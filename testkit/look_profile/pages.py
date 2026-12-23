"""Pictures of the pages of each file, and index.json that lists them."""
import csv
import html
import io
import json
import re
import shutil
import subprocess
import tempfile
import unicodedata
import zipfile
from pathlib import Path

from PIL import Image, ImageChops

from .kit import AR_FONTS, LOOK, fonts_css, office_pdf, page_png

TALL, WIDE, LIMIT = 1000, 1400, 400_000
AR_SLUG = {"ملخص خطة النمو": "growth-plan-summary-arabic", "جدول افتتاح الفروع": "openings-table-arabic"}
KIND = {"docx": "Word document", "xlsx": "Excel workbook", "pptx": "PowerPoint deck", "pdf": "PDF", "csv": "CSV table", "html": "Web page",
        "md": "Note", "png": "Picture", "zip": "Zip folder", "ics": "Calendar file"}


def slug(name):
    stem, ext = name.rsplit(".", 1)
    s = AR_SLUG.get(stem) or re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode().lower()).strip("-")
    return s if ext in ("docx", "xlsx", "pptx") else f"{s}-{ext}"


def save(im, out, width):
    im = im.convert("RGB")
    if im.width != width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.save(out, optimize=True)
    for colors in (256, 128, 64) if out.stat().st_size >= LIMIT else ():
        im.quantize(colors, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(out, optimize=True)
        if out.stat().st_size < LIMIT:
            return


def pdf_images(pdf, last, dpi=170):
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(["pdftoppm", "-png", "-r", str(dpi), "-l", str(last), str(pdf), t + "/p"], check=True)
        return [Image.open(p).copy() for p in sorted(Path(t).glob("p*.png"))]


def trim(im, pad=.03):
    """The used part of a sheet with an even white edge, never narrower than 4:3 or taller than the page."""
    im = im.convert("RGB")
    box = ImageChops.difference(im, Image.new("RGB", im.size, "white")).getbbox() or (0, 0, *im.size)
    im = im.crop(box)
    p = round(max(im.size) * pad)
    w, h = im.width + 2 * p, im.height + 2 * p
    w = max(w, round(h * 1.3))
    h = max(h, round(w * .56))
    out = Image.new("RGB", (w, h), "white")
    out.paste(im, (p, p) if w == im.width + 2 * p else ((w - im.width) // 2, p))
    return out


FRAME = """<meta charset="utf-8"><style>{fonts}*{{box-sizing:border-box}}body{{margin:0;background:#fff;color:#22272E;font:{size}px/1.55 Inter,'Noto Sans Arabic',sans-serif;padding:{pad}px}}
h1{{font-size:1.9em;line-height:1.2;margin:0 0 .5em;font-weight:650;letter-spacing:-.015em}}h2{{font-size:1.3em;margin:1.5em 0 .4em;font-weight:650}}p,ul{{margin:0 0 .8em}}ul{{padding-left:1.3em}}li{{margin:.25em 0}}li.t{{list-style:none;margin-left:-1.3em}}
table{{border-collapse:collapse;width:100%;margin:.4em 0 1em}}th{{text-align:left;font-weight:600;background:#F3F5F7;padding:.5em .75em;border-bottom:1px solid #C3CAD2;white-space:nowrap}}td{{padding:.5em .75em;border-bottom:1px solid #E6E9ED}}.n{{text-align:right;font-variant-numeric:tabular-nums}}
.x{{display:inline-block;width:1.05em;height:1.05em;border:1.5px solid #8A94A0;border-radius:3px;vertical-align:-.15em;margin-right:.5em;text-align:center;line-height:.95em;font-size:.95em}}.x.on{{background:#1C6B50;border-color:#1C6B50;color:#fff}}{css}</style>{body}"""


def inline(t):
    t = html.escape(t, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", t)


def md_html(text):
    out, lst, tab = [], False, []
    for ln in text.splitlines() + [""]:
        if tab and not ln.startswith("|"):
            rows = [[inline(c.strip()) for c in r.strip("|").split("|")] for r in tab if not re.fullmatch(r"[|\-: ]+", r)]
            out.append("<table><tr>" + "".join(f"<th>{c}</th>" for c in rows[0]) + "</tr>" + "".join(
                "<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows[1:]) + "</table>")
            tab = []
        if lst and not ln.startswith("- "):
            out.append("</ul>")
            lst = False
        if ln.startswith("|"):
            tab.append(ln)
        elif ln.startswith("- "):
            if not lst:
                out.append("<ul>")
                lst = True
            box = re.match(r"- \[( |x)\] (.*)", ln)
            out.append(f'<li class="t"><span class="x{" on" if box[1] == "x" else ""}">{"✓" if box[1] == "x" else ""}</span>{inline(box[2])}</li>' if box else f"<li>{inline(ln[2:])}</li>")
        elif ln.startswith("#"):
            n = len(ln) - len(ln.lstrip("#"))
            out.append(f"<h{n}>{inline(ln[n:].strip())}</h{n}>")
        elif ln.strip():
            out.append(f"<p>{inline(ln)}</p>")
    return "".join(out)


def csv_html(path):
    rows = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
    num = [all(re.fullmatch(r"-?[\d,.]+%?", r[j]) for r in rows[1:] if r[j]) for j in range(len(rows[0]))]
    show = lambda v, j: f"{int(v):,}" if num[j] and v.isdigit() and rows[0][j] != "Year" else html.escape(v)
    cell = lambda t, v, j: f'<{t} class="{"n" if num[j] else ""}">{show(v, j)}</{t}>'
    return "<table>" + "".join("<tr>" + "".join(cell("td" if i else "th", v, j) for j, v in enumerate(r)) + "</tr>" for i, r in enumerate(rows[:24])) + "</table>"


def ics_html(path):
    ev, cur = [], {}
    for ln in path.read_text(encoding="utf-8").splitlines():
        k, _, v = ln.partition(":")
        if ln == "BEGIN:VEVENT":
            cur = {}
        elif ln == "END:VEVENT":
            ev.append(cur)
        else:
            cur[k] = v.replace("\\,", ",").replace("\\n", " ").replace("\\;", ";")
    import datetime as dt
    out = []
    for e in ev[:6]:
        a, b = (dt.datetime.strptime(e[k], "%Y%m%dT%H%M%SZ") for k in ("DTSTART", "DTEND"))
        same = a.date() == b.date()
        out.append(f'<div class="ev"><div class="d"><b>{a.day}</b>{a:%B}</div><div><h2>{html.escape(e["SUMMARY"])}</h2><p>{a:%A}, {a:%H:%M} to {b:%H:%M}{"" if same else f" on {b:%A}"}</p>'
                   f'<p class="g">{html.escape(e["LOCATION"])}</p><p class="g">{html.escape(e["DESCRIPTION"])}</p></div></div>')
    return "".join(out)


ICS_CSS = ".ev{display:grid;grid-template-columns:150px 1fr;gap:34px;padding:34px 0;border-bottom:1px solid #E1E5EA}.ev:first-of-type{padding-top:0}.ev:last-child{border:0}.d{color:#5B6470;font-size:.95em}.d b{display:block;font-size:3.2em;line-height:1;color:#INK;font-weight:600}.ev h2{margin:0 0 .3em}.ev p{margin:0 0 .25em}.g{color:#5B6470}"


def zip_html(path):
    size = lambda n: f"{n / 1048576:.1f} MB" if n > 1048576 else f"{max(1, round(n / 1024))} KB"
    with zipfile.ZipFile(path) as z:
        rows = "".join(f'<tr><td>{html.escape(i.filename)}</td><td>{KIND[i.filename.rsplit(".", 1)[-1]]}</td><td class="n">{size(i.file_size)}</td></tr>' for i in z.infolist())
    return f"<h1>{html.escape(path.stem)}</h1><table><tr><th>File</th><th>Type</th><th class=n>Size</th></tr>{rows}</table>"


def shoot(look, item, f, pdf, out):
    """Make the pictures of one file; returns (names, page count)."""
    ext, s, names = f.suffix[1:], slug(f.name), []
    pages = 1

    def put(im, width):
        n = f"{s}-{len(names) + 1}.png"
        save(im, out / n, width)
        names.append(n)
    if ext in ("docx", "pptx", "xlsx", "pdf"):
        import pypdfium2
        src = f if ext == "pdf" else pdf
        doc = pypdfium2.PdfDocument(str(src))
        pages = len(doc)
        doc.close()
        for im in pdf_images(src, max(1, item.pages)):
            put(trim(im) if ext == "xlsx" else im, WIDE if ext in ("pptx", "xlsx") or im.width > im.height else TALL)
    elif ext == "png":
        put(Image.open(f), WIDE)
    else:
        t = out / "_t.png"
        if ext == "html":
            page_png(None, t, 1400, 900, path=f)
            w = WIDE
        else:
            body, size, pad, css, w, h = {
                "md": lambda: (md_html(f.read_text(encoding="utf-8")), 19, 84, "", TALL, 1414), "csv": lambda: (csv_html(f), 17, 34, "td,th{white-space:nowrap}", WIDE, 480),
                "ics": lambda: (ics_html(f), 21, 80, ICS_CSS.replace("INK", LOOK[look]["main"]), TALL, 700), "zip": lambda: (zip_html(f), 20, 70, "", TALL, 440)}[ext]()
            page_png(FRAME.format(fonts=fonts_css(), size=size, pad=pad, css=css, body=body), t, w, h, full=True)
            im = Image.open(t)
            im.crop((0, 0, w, min(im.height, 900 if ext == "csv" else 1414))).save(t)
        put(Image.open(t), w)
        t.unlink()
    return names, pages


def run(made, dest):
    """made: [(look, project folder name, Item, path)]. Copies the files to dest and writes pictures and index.json."""
    dest = Path(dest)
    out = dest / "pages"
    out.mkdir(parents=True, exist_ok=True)
    index = dest / "index.json"
    old = {e["file"]: e for e in (json.loads(index.read_text()) if index.exists() else [])}
    with tempfile.TemporaryDirectory() as t:
        office = [p for _, _, _, p in made if p.suffix in (".docx", ".pptx", ".xlsx")]
        # Two files may share a stem (x.docx, x.xlsx), so each type gets its own folder.
        pdfs = {}
        for ext in (".docx", ".pptx", ".xlsx"):
            some = [p for p in office if p.suffix == ext]
            if some:
                pdfs.update(zip(some, office_pdf(some, Path(t) / ext[1:])))
        for look, project, item, p in made:
            (dest / project).mkdir(parents=True, exist_ok=True)
            if p.parent != dest / project:
                shutil.copy2(p, dest / project / p.name)
            for name in old.get(p.name, {}).get("pictures", []):
                (out / name).unlink(missing_ok=True)
            names, pages = shoot(look, item, p, pdfs.get(p), out)
            old[p.name] = {"file": p.name, "project": project, "type": p.suffix[1:], "title": item.title, "modified": item.at.isoformat(timespec="minutes"),
                           "size": p.stat().st_size, "pages": pages, "pictures": names, "main": bool(item.pages)}
            print(f"{p.name}: {', '.join(names)}", flush=True)
    index.write_text(json.dumps(sorted(old.values(), key=lambda e: e["modified"], reverse=True), ensure_ascii=False, indent=1), encoding="utf-8")
