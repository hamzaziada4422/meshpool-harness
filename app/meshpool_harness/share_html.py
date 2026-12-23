"""A chat as one HTML file (the document of share_read.py). It opens in any browser with no internet, reads in light and
dark, prints on A4 and Letter, and holds no script: what a reply says is text here, never a page of its own."""
from __future__ import annotations

import base64
from html import escape

from lxml import etree

from meshpool_harness import share_md as MD
from meshpool_harness.share_read import PHONE, is_rtl
from meshpool_harness.share_svg import clean_math, clean_svg
from meshpool_harness.share_words import NOT_INSIDE, WORDS

CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"
CHECK = ("\u2610", "\u2611")              # to do, done
CSS = """
:root{color-scheme:light dark;--ink:#1c1d20;--soft:#5b5e66;--line:#d9dbe0;--fill:#f4f5f7;--page:#fff;--link:#0b5cad}
@media (prefers-color-scheme:dark){:root{--ink:#e8e9ec;--soft:#a5a8b0;--line:#3a3d44;--fill:#24262b;--page:#17181b;--link:#8ab8f5}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:16px/1.6 "Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,"Noto Sans Arabic",sans-serif;overflow-wrap:anywhere}
main{max-width:46rem;margin:0 auto;padding:2.5rem 1.25rem 4rem}
h1,h2,h3,h4,h5,h6{line-height:1.3;margin:1.6em 0 .5em;font-weight:600}
h1{font-size:1.75rem;margin-top:0}h3{font-size:1.3rem}h4{font-size:1.12rem}h5,h6{font-size:1rem}
.one h2{font-size:1.4rem}.one h3{font-size:1.2rem}.one h4{font-size:1.05rem}
.who{font-size:.875rem;color:var(--soft);margin:0 0 .4rem}
.q{margin:2.25rem 0 0;padding:.9rem 1.1rem;background:var(--fill);border-radius:8px}
.a{margin:1.25rem 0 0}.q>:last-child,.a>:last-child{margin-bottom:0}
p,ul,ol,pre,blockquote,.t,figure{margin:0 0 1em}
ul,ol{padding-inline-start:1.7em}li{margin:.25em 0}li>p{margin:0}li>p~p,li>pre,li>.t{margin-top:.6em}li>ul,li>ol{margin:.25em 0}
.check{list-style:none}.check>span:first-child{margin-inline-start:-1.4em}
blockquote{margin-inline:0;padding-inline-start:1em;border-inline-start:3px solid var(--line);color:var(--soft)}
blockquote>:last-child{margin-bottom:0}
code,pre{font-family:ui-monospace,Consolas,Menlo,"Liberation Mono",monospace;font-size:.875em}
code{background:var(--fill);padding:.1em .3em;border-radius:4px}
pre{background:var(--fill);padding:.8rem 1rem;border-radius:8px;overflow-x:auto;white-space:pre;overflow-wrap:normal;text-align:left;line-height:1.5}
pre code{background:none;padding:0;font-size:1em}.q pre{background:var(--page)}
.t{overflow-x:auto}table{border-collapse:collapse;min-width:100%;font-size:.9375em}
th,td{border-bottom:1px solid var(--line);padding:.45em .7em;text-align:start;vertical-align:top;overflow-wrap:break-word;min-width:3.5em}
th{font-weight:600;border-bottom-width:2px}.r{text-align:right;font-variant-numeric:tabular-nums}.c{text-align:center}
a{color:var(--link)}hr{border:0;border-top:1px solid var(--line);margin:1.8em 0}
img{max-width:100%;height:auto;background:#fff;border-radius:6px}
figure{text-align:center}figure svg{max-width:100%;height:auto}.d{background:#fff;border:1px solid var(--line);border-radius:8px;padding:.8rem}
.m{overflow-x:auto;overflow-y:hidden;text-align:center;margin:0 0 1em}math{font-size:1.1em}
.files,.steps{font-size:.9375rem;color:var(--soft)}.files{margin-top:2.75rem;border-top:1px solid var(--line);padding-top:1rem}
.files h2{font-size:1rem;margin:0 0 .4rem;color:var(--ink)}.att{font-size:.875rem;color:var(--soft);margin:.5rem 0 0}
@page{margin:18mm 16mm}
@media print{:root{color-scheme:light;--ink:#000;--soft:#444;--line:#bbb;--fill:#f4f5f7;--page:#fff;--link:#000}
body{font-size:10.5pt;line-height:1.45}main{max-width:none;padding:0}.q,.d,pre,th{-webkit-print-color-adjust:exact;print-color-adjust:exact}
h1,h2,h3,h4,h5,h6,.who{break-after:avoid}thead{display:table-header-group}tr,img,figure,.m{break-inside:avoid}
pre{white-space:pre-wrap;overflow-wrap:anywhere;overflow:visible}.t,.m{overflow:visible}
table{width:100%;min-width:0}th,td{overflow-wrap:anywhere;min-width:0}.w5{font-size:8pt}.w5 th,.w5 td{padding:.3em .35em}.w9{font-size:6.5pt}.w9 th,.w9 td{padding:.25em .2em}
a{text-decoration:underline}}
"""


class _Page:
    def __init__(self, doc: dict, rich: dict):
        self.doc, self.rich, self.rtl = doc, rich, doc["rtl"]
        self.maths: dict = {}
        self.svgs: dict = {}

    def dir(self, bl) -> str:
        """dir=... for a block that goes the other way than the document."""
        r = is_rtl(MD.words(bl), self.rtl)
        return "" if r == self.rtl else f' dir="{"rtl" if r else "ltr"}"'

    def ins(self, xs) -> str:
        out = []
        for x in xs:
            k = x[0]
            if k == "text":
                s = escape(x[1], quote=False)
                out.append(PHONE.sub(r'<bdi dir="ltr">\g<0></bdi>', s) if self.rtl else s)
            elif k == "br":
                out.append("<br>\n")
            elif k == "code":
                out.append(f'<code dir="ltr">{escape(x[1], quote=False)}</code>' if self.rtl else f"<code>{escape(x[1], quote=False)}</code>")
            elif k == "math":
                out.append(self.math(x[1], x[2]))
            elif k == "img":
                src = f"data:image/{x[1]['ext']};base64,{base64.b64encode(x[1]['data']).decode()}"
                out.append(f'<img src="{src}" alt="{escape(x[2])}" width="{x[1]["w"]}">')
            elif k == "a":
                out.append(f'<a href="{escape(x[1])}" rel="noopener noreferrer">{self.ins(x[2])}</a>')
            else:
                t = {"b": "strong", "i": "em", "s": "s", "sub": "sub", "sup": "sup"}[k]
                out.append(f"<{t}>{self.ins(x[1])}</{t}>")
        return "".join(out)

    def math(self, tex: str, display: bool) -> str:
        if (tex, display) not in self.maths:
            m = clean_math(self.rich["math"].get(tex))
            if m is None:
                self.maths[tex, display] = f'<code dir="ltr">{escape(tex, quote=False)}</code>'
            else:
                if display:
                    m.set("display", "block")
                m.set("dir", "ltr")
                self.maths[tex, display] = etree.tostring(m, encoding="unicode")
        return self.maths[tex, display]

    def block(self, b, up: int) -> str:
        t = b["t"]
        if t == "p":
            return f"<p{self.dir(b['in'])}>{self.ins(b['in'])}</p>"
        if t == "h":
            n = min(6, b["level"] + up)
            return f"<h{n}{self.dir(b['in'])}>{self.ins(b['in'])}</h{n}>"
        if t == "hr":
            return "<hr>"
        if t == "code":
            return f'<pre dir="ltr"><code>{escape(b["text"], quote=False)}</code></pre>'
        if t == "math":
            return f'<div class="m">{self.math(b["tex"], True)}</div>'
        if t == "quote":
            return f"<blockquote{self.dir(b['blocks'])}>{self.blocks(b['blocks'], up)}</blockquote>"
        if t == "diagram":
            return self.diagram(b["src"])
        if t == "list":
            tag, start = "ol" if b["ordered"] else "ul", f' start="{b["start"]}"' if b["ordered"] and b["start"] != 1 else ""
            rows = []
            for it in b["items"]:
                inner = it["blocks"]
                lone = inner and inner[0]["t"] == "p"      # its words need no paragraph of their own
                body = self.ins(inner[0]["in"]) + self.blocks(inner[1:], up) if lone else self.blocks(inner, up)
                box = "" if it["check"] is None else f"<span>{CHECK[bool(it['check'])]}</span> "
                rows.append(f"<li{' class=' + chr(34) + 'check' + chr(34) if box else ''}>{box}{body}</li>")
            return f"<{tag}{start}{self.dir([b])}>\n" + "\n".join(rows) + f"\n</{tag}>"
        if t == "table":
            wide = len(b["head"])
            cls = [{"right": ' class="r"', "center": ' class="c"'}.get(a, "") for a in b["align"]]
            row = lambda r, tag: "<tr>" + "".join(f"<{tag}{cls[i]}>{self.ins(c)}</{tag}>" for i, c in enumerate(r)) + "</tr>"   # noqa: E731
            size = ' class="w9"' if wide > 8 else ' class="w5"' if wide > 5 else ""
            return (f'<div class="t"{self.dir([b])}><table{size}>\n<thead>{row(b["head"], "th")}</thead>\n<tbody>\n'
                    + "\n".join(row(r, "td") for r in b["rows"]) + "\n</tbody></table></div>")
        return ""

    def diagram(self, src: str) -> str:
        if src not in self.svgs:
            d = self.rich["diagrams"].get(src) or {}
            svg = clean_svg(d.get("svg"))
            if svg:
                self.svgs[src] = f'<figure class="d" dir="ltr">{svg}</figure>'
            elif pic := d.get("picture"):
                self.svgs[src] = f'<figure class="d"><img src="data:image/png;base64,{base64.b64encode(pic["data"]).decode()}" alt="{escape(src[:500])}" width="{pic["w"] // 2}"></figure>'
            else:
                self.svgs[src] = f'<pre dir="ltr"><code>{escape(src, quote=False)}</code></pre>'
        return self.svgs[src]

    def blocks(self, bl, up: int) -> str:
        return "\n".join(self.block(b, up) for b in bl)


def shift(bl: list, first: int) -> int:
    """How far the headings of an answer move so that its highest one is level `first`."""
    levels = [b["level"] for b in bl if b["t"] == "h"]
    return first - min(levels) if levels else 0


def write(doc: dict, rich: dict) -> str:
    p, say = _Page(doc, rich), WORDS["ar" if doc["rtl"] else "en"]
    title, out, last = doc["title"] or say["chat"], [], "q"
    for part in doc["parts"]:
        kind = part["kind"]
        if kind == "q":
            out.append(f'<section class="q"><h2 class="who">{say["question"]}</h2>\n{p.blocks(part["blocks"], shift(part["blocks"], 3))}')
            if part.get("files"):
                out.append(f'<p class="att">{say["attached"]}: {escape(", ".join(part["files"]), quote=False)}</p>')
            out.append("</section>")
        else:
            head = "" if last != "q" or doc["one"] else f'<h2 class="who">{say["answer"]}</h2>\n'
            if kind == "steps":
                body = f'<div class="steps"><p>{say["steps"]}</p><ul>' + "".join(f"<li>{escape(s, quote=False)}</li>" for s in part["steps"]) + "</ul></div>"
            else:
                body = p.blocks(part["blocks"], shift(part["blocks"], 2 if doc["one"] else 3))
            out.append(f'<section class="a">{head}{body}</section>')
        last = kind
    if doc["not_inside"]:
        out.append(f'<section class="files"><h2>{say[NOT_INSIDE]}</h2><ul>' + "".join(f"<li><bdi>{escape(n, quote=False)}</bdi></li>" for n in doc["not_inside"]) + "</ul></section>")
    lang, way = ("ar", "rtl") if doc["rtl"] else ("en", "ltr")
    return (f'<!doctype html>\n<html lang="{lang}" dir="{way}">\n<head>\n<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{escape(title, quote=False)}</title>\n<style>{CSS}</style>\n</head>\n'
            f'<body{" class=" + chr(34) + "one" + chr(34) if doc["one"] else ""}>\n<main>\n<h1>{escape(title, quote=False)}</h1>\n' + "\n".join(out) + "\n</main>\n</body>\n</html>\n")
