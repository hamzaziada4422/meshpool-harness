"""Every figure on every slide traces to a source, or the deck is not finished.

The owner's rule: "If there are things that can't be traced, that's not done." Today a deck could end with "slides 2
and 3 have figures that could not be traced to your files" and still be handed over. This module makes that a
completion condition:

    rep = complete(pptx, brief=..., facts=..., rules=..., redraw=..., revise=..., research=...)

For each number on each slide (text, tables and chart values; years, slide numbers, page numbers, footnote markers and
dates are not figures) it finds a source, in this order:

    a. the user's files and the pages fetched this turn: an exact match, or one that differs only in unit, scale or
       rounding (a PDF page, a sheet and cell, a paragraph of a document, a web address);
    b. a calculation from traced inputs (a sum, a difference, a share, a margin, a growth rate, a CAGR, a multiple),
       recorded with its inputs and recomputed here, not trusted;
    c. the user's own words in the request;
    d. when the user asked for illustrative or hypothetical numbers: "illustrative, as you asked", and the slide then
       carries a visible "Illustrative" source line (traced, not merely flagged).

What is resolved is written into the signed provenance sidecar (slides -> figure -> file and page, sheet and cell, or
web address), where the checker (P13) and the Sources view read it. A figure nothing gives is repaired in rounds: a
wider search of the sources, then research on the web when the internet is on, then the slide is rewritten without
the figure (never one the user asked for: that goes back to the user as a question). If the round cap is reached with
figures still untraced the deck is reported as not finished: which figure on which slide, and a question.
"""
from __future__ import annotations

import itertools
import json
import os
import re
import time
from pathlib import Path

from .common import candidates as _cands, numbers as _numbers


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


SCALE = {"": 1.0, "k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}
_PCT = ("%", "pp")
ILLUSTRATIVE_LINE = "Source: Illustrative figures, as you asked"
_ILLUS_ASK = re.compile(r"(?i)\b(?:illustrative|hypothetical|dummy|placeholder|fictional|fictitious|made[- ]up|mock|"
                        r"sample (?:data|numbers|figures)|example (?:data|numbers|figures)|for illustration|"
                        r"illustration purposes|invent (?:some )?(?:numbers|figures|data)|"
                        r"use (?:any|some) (?:numbers|figures))\b")
_STOP = set("the a an of to in and for on by with is are our its we from at as that this these those their it be was "
            "were has have had not but or into over under per than then also more most less very will would can "
            "could should about across after before between during each both any all only same other such".split())


# ------------------------------------------------------------------ the sources
def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _seg(kind: str, file: str, where: str, text: str, **kw) -> dict:
    return dict({"kind": kind, "file": file, "where": where, "text": text}, **kw)


def _file_segments(name: str, content: str) -> list[dict]:
    """The lines of one attached file with where each sits: the page of a PDF ("## Page 4"), the sheet and cell of a
    workbook ("## Sheet: Model", a table row and column), the paragraph of a document (as meshpool_harness.docread
    writes them), the row and column of a CSV."""
    out: list[dict] = []
    ext = Path(name).suffix.lower()
    page = sheet = None
    row = para = 0
    label = ""
    for ln, line in enumerate(content.splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^##\s*Page\s+(\d+)", s)
        if m:
            page, para = int(m.group(1)), 0
            continue
        m = re.match(r"^##\s*Sheet:\s*(.+?)(?:\s+\(\d+ rows|\s+\[|$)", s)
        if m:
            sheet, row = m.group(1).strip(), 0
            continue
        m = re.match(r"^##\s*Slide\s+(\d+)", s)
        if m:
            page, para = int(m.group(1)), 0
            continue
        if s.startswith("#"):
            continue
        if ext == ".csv" or s.startswith("|"):
            if re.match(r"^\|[\s:|-]+\|$", s):
                continue
            row += 1
            cells = [c.strip() for c in (s.strip("|").split("|") if s.startswith("|") else s.split(","))]
            label = cells[0] if cells else ""
            for ci, cell in enumerate(cells):
                if not re.search(r"\d", cell):
                    continue
                if sheet:
                    where = f"sheet {sheet}, cell {_col(ci)}{row}"
                elif ext == ".csv":
                    where = f"cell {_col(ci)}{row}"
                else:
                    where = f"table row {row}, column {ci + 1}"
                out.append(_seg("file", name, where, cell, row=label))
            continue
        para += 1
        if page:
            where = f"page {page}"
        elif ext in (".docx", ".doc", ".odt", ".rtf"):
            where = f"paragraph {para}"
        else:
            where = f"line {ln}"
        out.append(_seg("file", name, where, s))
    return out


def segments(brief: str, facts: list | None = None) -> list[dict]:
    """Every place a figure can come from: the user's request (and the facts the user wrote in it), each attached
    file, and the facts research fetched (with their web address)."""
    brief = str(brief or "")
    segs: list[dict] = []
    head, sep, tail = brief.partition("\n--- ")
    for line in head.splitlines():
        s = line.strip()
        if not s or s.startswith("(Today is"):
            continue
        m = re.match(r"^\W*(F\d+)\s*[:=.)-]", s)
        segs.append(_seg("request", "", f"your request, fact {m.group(1)}" if m else "your request", s))
    if sep:
        text = sep + tail
        marks = list(re.finditer(r"(?m)^--- (.+?) ---[ \t]*$", text))
        for i, mk in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            segs += _file_segments(mk.group(1).strip(), text[mk.end():end])
    in_head = {re.sub(r"\W+", "", ln.lower()) for ln in head.splitlines() if ln.strip()}
    for f in facts or []:
        if not isinstance(f, dict) or f.get("agent_asserted"):
            continue
        t = str(f.get("text") or "")
        key = re.sub(r"\W+", "", t.lower())
        url = f.get("url") or (re.search(r"https?://[^\s;)]+", t) or [None])[0]
        if f.get("calc"):
            segs.append(_seg("calc", "", f"calculation {f.get('id')}", t, fact=f.get("id")))
        elif url:
            src = str(f.get("source") or "")
            segs.append(_seg("web", src, "a page fetched for this deck", t, url=url, fact=f.get("id")))
        elif key and not any(key in h or h in key for h in in_head if len(h) > 12):
            segs.append(_seg("fact", str(f.get("source") or ""), f"fact {f.get('id')}", t, fact=f.get("id")))
    return segs


def _units(raw: str, v: float, u: str) -> tuple[float, str]:
    return abs(v), u


class Index:
    """The numbers of the sources, each with where it is."""

    def __init__(self, segs: list[dict]):
        self.entries: list[dict] = []
        for sg in segs:
            for raw, v, u in _numbers(sg["text"], None):
                self.entries.append({"raw": raw, "v": abs(v), "u": u, "cands": _cands(abs(v), u), "seg": sg,
                                     "words": _words(sg["text"] + " " + str(sg.get("row") or ""))})

    def find(self, raw: str, v: float, u: str, context: str, wide: bool = False, entities: list | None = None,
             subject: list | None = None) -> dict | None:
        """The best source line giving this figure: the same value within the rounding it is written with (or 0.6%;
        2% in the wider search), in any unit scale, never a percentage for an amount. Best = the line sharing most
        words with the text around the figure on the slide."""
        m = re.search(r"\.(\d+)", raw)
        half = 0.5 * 10 ** -(len(m.group(1)) if m else 0) + 1e-9
        rel = 0.006                      # a wider search never loosens the numbers: 336 is not 340
        mine = _words(context)
        best, best_s = None, -1
        for e in self.entries:
            if u and e["u"] and (u in _PCT) != (e["u"] in _PCT):
                continue
            if e["seg"]["kind"] == "web" and not about_entity(e["seg"], (subject or []) + (entities or [])):
                continue                                  # a page about another company is no source for this one
            if not wide and u == "x" and e["u"] and e["u"] != "x":
                continue
            ok = False
            for c in _cands(abs(v), u):
                scale = c / abs(v) if v else 1.0
                for k in e["cands"]:
                    if abs(c - k) <= max(half * scale, rel * abs(k)):
                        ok = True
                        break
                if ok:
                    break
            if not ok and u in _PCT and e["u"] not in _PCT:        # 35% in the deck, 0.35 in the file
                ok = abs(abs(v) / 100 - e["v"]) <= max(rel * e["v"], half / 100)
            if not ok:
                continue
            s = len(mine & e["words"])
            if s > best_s:
                best, best_s = e, s
        return best


_ORG = (r"Management|Capital|Partners|Group|Holdings|Bank|Foods|Inc|Corp|Corporation|Ltd|Limited|Fund|Funds|Trust|"
        r"Advisors|Advisers|Investments|Asset|Assets|Securities|Insurance|Financial|Energy|Pharma|Technologies|"
        r"Systems|Industries|Company|Co|PLC|AG|SA|LLC|LP")
_ENT = re.compile(r"\b((?:[A-Z][\w&.'-]+\s+){0,3}[A-Z][\w&.'-]+\s+(?:" + _ORG + r")(?:\s+(?:" + _ORG + r"))*\b)")


def entity_names(text: str) -> list[str]:
    """Company names written in a text ("Meridian Asset Management", "Alderbrook Foods"): capitalised words ending in
    an organisation word. Used to say which entity a page or a slide is about."""
    out = []
    for m in _ENT.finditer(str(text or "")):
        n = re.sub(r"\s+", " ", m.group(1)).strip()
        if n not in out and len(n.split()) >= 2:
            out.append(n)
    return out


# bodies that publish what a deck cites: naming one says where a figure comes from, not which company the slide is about
_PUBLISHER = re.compile(r"(?i)\b(?:working group|(?:world|central|reserve|development|investment) bank(?: group)?|bank of [a-z]+|"
                        r"trust fund|monetary fund|expert group|task ?force|advisory group)\b")


def subjects_of(shapes: list[dict]) -> list[str]:
    """The companies a slide is about, from its own words. The source line is left out: "IPCC Working Group I" in it was read
    as a company, every fact not about that "company" was refused, and right figures were taken off the page (0.0.52)."""
    said = [str(sh.get("text") or "") for sh in shapes if sh.get("role") not in ("footer", "footnote", "source")
            and not re.match(r"(?i)\s*sources?\s*:", str(sh.get("text") or ""))]
    return [n for n in entity_names(" ".join(said)) if not _PUBLISHER.search(n)]


def about_entity(seg: dict, names: list[str]) -> bool:
    """A fetched page counts for a figure only when it is about the deck's subject or an entity the slide names: the
    full name appears in the page (its text, source name or address). A page that names only a different company with
    the same first word (Meridian Bank for Meridian Asset Management) does not. With no company named anywhere there
    is nothing to judge and the page is accepted."""
    if not names:
        return True
    hay = re.sub(r"\s+", " ", f"{seg.get('text', '')} {seg.get('file', '')} {seg.get('url', '')}").lower()
    return any(re.sub(r"\s+", " ", n).lower() in hay for n in names)


def _words(t: str) -> set:
    return {w for w in re.findall(r"[a-z]{3,}", str(t).lower()) if w not in _STOP}


def _ref(e: dict) -> dict:
    sg = e["seg"]
    r = {"kind": sg["kind"], "where": sg["where"], "quote": re.sub(r"\s+", " ", sg["text"])[:160]}
    if sg.get("file"):
        r["file"] = sg["file"]
    if sg.get("url"):
        r["url"] = sg["url"]
    if sg.get("fact"):
        r["fact"] = sg["fact"]
    return r


# ------------------------------------------------------------------ calculations
def _decimals(raw: str) -> int:
    m = re.search(r"\.(\d+)", raw)
    return len(m.group(1)) if m else 0


def _item(raw: str, v: float, u: str, ref: dict | None) -> dict:
    return {"raw": raw, "v": abs(v), "u": u, "ref": ref, "base": abs(v) * SCALE.get(u, 1.0),
            "scaled": u in SCALE and u != ""}


_G = (1.0, 1e3, 1e6, 1e9)


def find_calc(fig: dict, pool: list[dict], periods: list[float]) -> dict | None:
    """A calculation from the traced figures of the slide that gives this figure, as the figure is rounded: a sum, a
    difference, a share or margin, a growth rate, a CAGR, a multiple, a percentage of an amount. Returns the calc
    with its inputs, or None. Nothing is guessed: the result is recomputed and must equal the figure as written."""
    raw, u = fig["raw"], fig["u"]
    t = abs(fig["v"])
    dec = _decimals(raw)
    half = 0.5 * 10 ** -dec + 1e-9
    seen, items = set(), []
    for p in pool:
        k = (round(p["base"], 6), p["u"])
        if k not in seen and p["v"]:
            seen.add(k)
            items.append(p)
    items = items[:40]
    pct = u in _PCT
    mult = u == "x"
    amts = [p for p in items if p["u"] not in _PCT and p["u"] != "x"]
    pcts = [p for p in items if p["u"] in _PCT]
    ts = 1.0 if (pct or mult) else SCALE.get(u, 1.0)

    def calc(op, ins, formula, res):
        return {"op": op, "formula": formula, "result": res,
                "inputs": [{"value": i["raw"], "ref": i["ref"]} for i in ins]}

    if pct:
        for a, b in itertools.permutations(amts, 2):
            for g in _G if a["scaled"] != b["scaled"] else (1.0,):
                an, bn = a["base"] * (1 if a["scaled"] else g), b["base"] * (1 if b["scaled"] else g)
                if not bn:
                    continue
                if abs(an / bn * 100 - t) <= half:
                    return calc("share", [a, b], f"{a['raw']} / {b['raw']} * 100", an / bn * 100)
                if an > 0 and abs((an / bn - 1) * 100 - t) <= half:
                    return calc("growth", [b, a], f"({a['raw']} / {b['raw']} - 1) * 100", (an / bn - 1) * 100)
                for n in periods:
                    if an > 0 and bn > 0 and n > 0 and abs(((an / bn) ** (1 / n) - 1) * 100 - t) <= half:
                        return calc("cagr", [b, a], f"({a['raw']} / {b['raw']}) ^ (1 / {n:g}) - 1",
                                    ((an / bn) ** (1 / n) - 1) * 100)
        for a, b in itertools.permutations(pcts, 2):
            if abs(a["v"] - b["v"] - t) <= half:
                return calc("difference", [a, b], f"{a['raw']} - {b['raw']}", a["v"] - b["v"])
        for a, b in itertools.combinations(pcts, 2):
            if abs(a["v"] + b["v"] - t) <= half:
                return calc("sum", [a, b], f"{a['raw']} + {b['raw']}", a["v"] + b["v"])
        return None
    if mult:
        for a, b in itertools.permutations(amts, 2):
            for g in _G if a["scaled"] != b["scaled"] else (1.0,):
                an, bn = a["base"] * (1 if a["scaled"] else g), b["base"] * (1 if b["scaled"] else g)
                if bn and abs(an / bn - t) <= half:
                    return calc("multiple", [a, b], f"{a['raw']} / {b['raw']}", an / bn)
        return None
    if u == "":                                  # "a 1.9-point gap": the difference of two percentages on the slide
        for a, b in itertools.permutations(pcts, 2):
            if abs(a["v"] - b["v"] - t) <= half:
                return calc("difference", [a, b], f"{a['raw']} - {b['raw']}", a["v"] - b["v"])
    for g in _G:
        def val(p):
            return p["base"] * (1 if p["scaled"] else g)
        tol = half * ts * (1 if u in SCALE and u != "" else g)
        tv = t * ts * (1 if (u in SCALE and u != "") else g)
        for a, b in itertools.combinations(amts, 2):
            if abs(val(a) + val(b) - tv) <= tol:
                return calc("sum", [a, b], f"{a['raw']} + {b['raw']}", (val(a) + val(b)) / ts)
        for a, b in itertools.permutations(amts, 2):
            if abs(val(a) - val(b) - tv) <= tol:
                return calc("difference", [a, b], f"{a['raw']} - {b['raw']}", (val(a) - val(b)) / ts)
        if len(amts) <= 10:
            for a, b, c in itertools.combinations(amts, 3):
                if abs(val(a) + val(b) + val(c) - tv) <= tol:
                    return calc("sum", [a, b, c], f"{a['raw']} + {b['raw']} + {c['raw']}",
                                (val(a) + val(b) + val(c)) / ts)
        for a, b in itertools.combinations(amts, 2):
            if abs((val(a) + val(b)) / 2 - tv) <= tol:
                return calc("midpoint", [a, b], f"({a['raw']} + {b['raw']}) / 2", (val(a) + val(b)) / 2 / ts)
        for a in amts:
            for p in pcts:
                if abs(val(a) * p["v"] / 100 - tv) <= tol:
                    return calc("percentage of", [p, a], f"{p['raw']} of {a['raw']}", val(a) * p["v"] / 100 / ts)
                if abs(val(a) * (1 + p["v"] / 100) - tv) <= tol:
                    return calc("growth applied", [a, p], f"{a['raw']} * (1 + {p['raw']})",
                                val(a) * (1 + p["v"] / 100) / ts)
    return None


def recompute(c: dict) -> float | None:
    """The calculation's result from its recorded inputs, for a check that does not trust the sidecar's own number."""
    try:
        vals = []
        for i in c["inputs"]:
            n = _numbers(str(i["value"]), None)
            vals.append((abs(n[0][1]), n[0][2]) if n else (None, ""))
        op = c["op"]
        base = [v * SCALE.get(u, 1.0) if u not in _PCT else v for v, u in vals]
        if op == "sum":
            return sum(v for v, _ in vals)
        if op == "difference":
            return vals[0][0] - vals[1][0]
        if op == "share" or op == "margin":
            return base[0] / base[1] * 100
        if op == "growth":
            return (base[1] / base[0] - 1) * 100
        if op == "multiple":
            return base[0] / base[1]
        if op == "cagr":
            n = float(re.search(r"\^ \(1 / ([\d.]+)\)", c["formula"]).group(1))
            return ((base[1] / base[0]) ** (1 / n) - 1) * 100
        if op == "midpoint":
            return (vals[0][0] + vals[1][0]) / 2
        if op == "percentage of":
            return vals[0][0] / 100 * vals[1][0]
        if op == "growth applied":
            return vals[0][0] * (1 + vals[1][0] / 100)
    except Exception:  # noqa: BLE001 - a recorded calc that cannot be recomputed is not trusted
        return None
    return None


# ------------------------------------------------------------------ the figures on the slides
def _ignore(rules: dict | None):
    pat = ((rules or {}).get("pptx", {}).get("provenance", {}) or {}).get("ignore_numbers") \
        or r"^(19|20)\d{2}$|^[0-9]{1,2}$"
    return re.compile(pat)


def _context(text: str, raw: str) -> str:
    i = text.find(raw)
    return re.sub(r"\s+", " ", text[max(0, i - 90): i + len(raw) + 60]) if i >= 0 else text[:150]


def figures_of(m: dict, rules: dict | None = None) -> dict[int, list[dict]]:
    """{slide: [figure]} from the checker's measurement of the deck: the text, table cells and chart values of every
    slide, except the footer and the footnotes (the source line). Years, small numbers and page markers are not
    figures (the same rule P13 reads with)."""
    ig = _ignore(rules)
    out: dict[int, list[dict]] = {}
    for s in m["slides"]:
        n = s["n"]
        figs, seen = [], set()
        if "computed:1" in (s.get("name") or ""):          # a page drawn from a model: traced cell by cell elsewhere
            out[n] = figs
            continue
        for sh in s["shapes"]:
            if sh["role"] in ("footer", "footnote") or not sh["text"]:
                continue
            text = re.sub(r"\*\*|\^\w+", "", sh["text"])
            for raw, v, u in _numbers(text, ig):
                if (raw, "text") in seen:
                    continue
                seen.add((raw, "text"))
                if raw.endswith(")") and "(" not in raw:
                    raw = raw.rstrip(") ")
                figs.append({"slide": n, "raw": raw, "v": v, "u": u, "where": "text",
                             "context": _context(text, raw)})
        for ch in s["charts"]:
            cats = [str(c) for c in ch.get("categories") or []]
            for se in ch.get("series") or []:
                for j, x in enumerate(se.get("values") or []):
                    if not isinstance(x, (int, float)) or isinstance(x, bool) or not x:
                        continue
                    if float(x).is_integer() and abs(x) < 100:
                        continue
                    raw = f"{x:g}"
                    if (raw, "chart") in seen:
                        continue
                    seen.add((raw, "chart"))
                    lab = (cats[j] if j < len(cats) else "") + " " + str(se.get("name") or "")
                    figs.append({"slide": n, "raw": raw, "v": float(x), "u": "", "where": "chart",
                                 "context": lab.strip(), "series": se.get("name"), "pos": j, "cats": cats})
        out[n] = figs
    return out


def _years(texts: list[str]) -> list[int]:
    ys = sorted({int(y) for t in texts for y in re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", t)})
    return ys


def _periods(slide_texts: list[str], figs: list[dict]) -> list[float]:
    ys = _years(slide_texts)
    ps = {float(b - a) for a, b in itertools.combinations(ys, 2) if 0 < b - a <= 30}
    for f in figs:
        if f.get("where") == "chart" and f.get("cats"):
            ps.add(float(len(f["cats"]) - 1))
            cy = _years(f["cats"])
            ps |= {float(b - a) for a, b in itertools.combinations(cy, 2) if 0 < b - a <= 30}
    return sorted(p for p in ps if p > 0)[:12]


def asked_illustrative(request: str) -> bool:
    return bool(_ILLUS_ASK.search(str(request or "")))


def _label(fig: dict) -> list[str]:
    """The words naming a figure on the page: the (up to) three content words just before it, else just after."""
    ctx = fig["context"]
    i = ctx.find(fig["raw"])
    before = [w for w in re.findall(r"[a-z]{3,}", ctx[:i].lower()) if w not in _STOP][-3:] if i >= 0 else []
    after = [w for w in re.findall(r"[a-z]{3,}", ctx[i + len(fig["raw"]):].lower()) if w not in _STOP][:3] if i >= 0 else []
    return before or after or sorted(_words(ctx))[:3]


def requested(fig: dict, request: str, segs: list | None = None) -> bool:
    """The user asked for this figure by name ("include the EBITDA margin") and nothing gives it: never dropped,
    asked about instead. A figure for a metric the sources DO state, with another value (a first draft's wrong equity
    range), is wrong, not requested: it is rewritten to the source's value."""
    rw = {w.rstrip("s") for w in _words(request)}
    lab = [w.rstrip("s") for w in _label(fig)]
    hit = [w for w in lab if w in rw]
    if not (len(hit) >= 2 or (len(lab) == 1 and len(hit) == 1 and len(lab[0]) >= 6)):
        return False
    for sg in segs or []:
        if sg["kind"] in ("calc",) or not re.search(r"\d", sg["text"]):
            continue
        sw = {w.rstrip("s") for w in _words(sg["text"] + " " + str(sg.get("row") or ""))}
        if len(set(hit) & sw) >= 2 or (len(hit) == 1 and hit[0] in sw and len(lab) == 1):
            return False
    return True


# ------------------------------------------------------------------ the scan
def scan(m: dict, brief: str, facts: list | None, prov: dict | None, rules: dict | None = None,
         request: str | None = None, wide: bool = False, segs: list | None = None) -> dict:
    """Resolve every figure of the deck. Returns {"slides": {n: [figure with "source"]}, "untraced": [figure],
    "needs_label": [slide], "total": n, "traced": n}."""
    segs = segs if segs is not None else segments(brief, facts)
    idx = Index(segs)
    request = request if request is not None else str(brief or "").split("\n--- ", 1)[0]
    illus = asked_illustrative(request)
    by_fact = {str(f.get("id")): f for f in facts or [] if isinstance(f, dict)}
    allf = figures_of(m, rules)
    subject = entity_names(request)
    out: dict[int, list[dict]] = {}
    untraced: list[dict] = []
    needs_label: list[int] = []
    subject = [x for x in subject if not _PUBLISHER.search(x)]
    texts = {s["n"]: [sh["text"] for sh in s["shapes"] if sh["text"]] for s in m["slides"]}
    srcline = {s["n"]: (s.get("source_line") or {}).get("text") or "" for s in m["slides"]}
    for n, figs in allf.items():
        named = subjects_of(next((s_["shapes"] for s_ in m["slides"] if s_["n"] == n), []))
        for f in figs:
            e = idx.find(f["raw"], f["v"], f["u"], f["context"], wide=wide, entities=named, subject=subject)
            if e is not None:
                f["source"] = _ref(e)
                f["wide"] = wide and idx.find(f["raw"], f["v"], f["u"], f["context"], entities=named,
                                              subject=subject) is None
        cited = []
        for e in ((prov or {}).get("slides") or {}).get(str(n), []) or []:
            fid = str(e.get("prov") or "")
            if fid in by_fact:
                cited.append(by_fact[fid])
        pool = [_item(f["raw"], f["v"], f["u"], f["source"]) for f in figs if f.get("source")]
        for cf in cited:
            for raw, v, u in _numbers(str(cf.get("text") or ""), None):
                pool.append(_item(raw, v, u, {"kind": "fact", "where": f"fact {cf.get('id')}", "fact": cf.get("id"),
                                              "quote": str(cf.get("text") or "")[:160]}))
        if wide:                                  # the wider search: the source lines closest to the slide's words too
            sw = _words(" ".join(texts.get(n, [])))
            near = sorted((sg for sg in segs if sg["kind"] != "calc"),
                          key=lambda sg: -len(sw & _words(sg["text"] + " " + str(sg.get("row") or ""))))[:3]
            for sg in near:
                if len(sw & _words(sg["text"])) >= 2:
                    for raw, v, u in _numbers(sg["text"], None):
                        pool.append(_item(raw, v, u, {"kind": sg["kind"], "where": sg["where"], "file": sg.get("file"),
                                                      "quote": sg["text"][:160]}))
        periods = _periods(texts.get(n, []) + [f["context"] for f in figs], figs)
        for _ in range(2):                                     # a calculation of calculations
            for f in figs:
                if f.get("source"):
                    continue
                c = find_calc(f, pool, periods)
                if c is not None:
                    f["source"] = {"kind": "calc", "where": f"calculated: {c['formula']}", "calc": c,
                                   "quote": f"{c['formula']} = {c['result']:.4g}"}
                    pool.append(_item(f["raw"], f["v"], f["u"], f["source"]))
        for f in figs:
            if f.get("source"):
                continue
            if illus:
                f["source"] = {"kind": "illustrative", "where": "illustrative, as you asked",
                               "quote": "you asked for illustrative numbers"}
                if "illustrative" not in srcline.get(n, "").lower() and n not in needs_label:
                    needs_label.append(n)
            else:
                untraced.append(f)
        hay = " ".join(sg["text"] for sg in segs).lower()
        for t in (sh["text"] for s_ in m["slides"] if s_["n"] == n for sh in s_["shapes"]
                  if sh["role"] not in ("footer", "footnote") and sh["text"]):
            for term, stem in invented_names(re.sub(r"\*\*|\^\w+", "", t)):
                if any(x["raw"] == term and x["u"] == "name" for x in figs):
                    continue
                rec = {"slide": n, "raw": term, "v": 0.0, "u": "name", "where": "name", "context": _context(t, term)}
                if illus:                                  # an illustrative deck may name what it likes
                    rec["source"] = {"kind": "illustrative", "where": "illustrative, as you asked",
                                     "quote": "you asked for illustrative content"}
                elif name_in_sources(term, stem, hay):
                    sg = next((g for g in segs if re.search(r"(?<![a-z0-9])" + re.escape(term.lower()[:6]),
                                                              g["text"].lower())), None)
                    rec["source"] = {"kind": sg["kind"] if sg else "request", "where": sg["where"] if sg else "your request",
                                     "quote": (sg["text"][:160] if sg else ""), **({"file": sg["file"]} if sg and sg.get("file") else {})}
                else:
                    untraced.append(rec)
                figs.append(rec)
        out[n] = figs
    conflicts = consistency(m, out, " ".join(sg["text"] for sg in segs).lower())
    total = sum(len(v) for v in out.values())
    return {"slides": out, "untraced": untraced, "needs_label": sorted(needs_label), "total": total,
            "traced": total - len(untraced), "illustrative": illus, "conflicts": conflicts}


# ------------------------------------------------------------------ one value for one quantity across the deck
_RNG = re.compile(r"(\$?\s?\d[\d,]*(?:\.\d+)?)\s?(bn|billion|mm|million|thousand|b|m|k)?\s*(?:to|-|–|—)\s*"
                  r"(\$?\s?\d[\d,]*(?:\.\d+)?)\s?(bn|billion|mm|million|thousand|b|m|k)\b", re.I)
_RNGX = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s?x?\s*(?:to|-|–|—)\s*(\d+(?:\.\d+)?)\s?x\b", re.I)
_ROLE = re.compile(r"(?i)\b(methods?|comparables?|precedents?|dcf|discounted|trading|peers?|median|scenarios?|cases?|"
                   r"low|high|base|upside|downside|floor|bids?|offers?)\b")
_NARROW = re.compile(r"(?i)\b(narrow|narrows|narrowed|narrowing|tighten\w*|refine\w*|revis\w*|updat\w*|raise[sd]?|"
                     r"lower\w*)\b")


def _rng_of(text: str) -> list[dict]:
    """The ranges a text states: "$1.18B to $1.35B", "$1,100M to $1,300M", "11.3x to 13.4x", each with its values in one
    scale, the decimals it is written with, the sentence it is in and the role words around it."""
    out = []
    for si, sent in enumerate(re.split(r"(?<=[.;!?])\s+|\n", str(text or ""))):
        for m in _RNG.finditer(sent):
            if "$" not in m.group(0):
                continue
            u2 = m.group(4).lower()
            u1 = (m.group(2) or m.group(4)).lower()
            a, b = m.group(1).replace("$", "").replace(",", "").strip(), m.group(3).replace("$", "").replace(",", "").strip()
            try:
                lo, hi = float(a) * SCALE[u1], float(b) * SCALE[u2]
            except (ValueError, KeyError):
                continue
            out.append({"span": m.group(0).strip(), "lo": lo, "hi": hi, "unit": "$", "sent": si, "sentence": sent,
                        "before": sent[max(0, m.start() - 45): m.start()], "after": sent[m.end(): m.end() + 14],
                        "dlo": _decimals(a), "dhi": _decimals(b),
                        "ulo": SCALE[u1], "uhi": SCALE[u2]})
        for m in _RNGX.finditer(sent):
            out.append({"span": m.group(0).strip(), "lo": float(m.group(1)), "hi": float(m.group(2)), "unit": "x",
                        "sent": si, "sentence": sent, "before": sent[max(0, m.start() - 45): m.start()], "after": sent[m.end(): m.end() + 14], "dlo": _decimals(m.group(1)), "dhi": _decimals(m.group(2)),
                        "ulo": 1.0, "uhi": 1.0})
    for r in out:
        near = r["before"][-26:] + " " + r["after"]
        r["role"] = frozenset({"guide"}) if re.search(r"(?i)\bguide|asking price|price range", near) else \
            frozenset(w.lower() for w in _ROLE.findall(r["before"]))
    return out


def _same(a: float, da: int, ua: float, b: float, db: int, ub: float) -> bool:
    """Equal as written: within the rounding of the less precise of the two ($1.12B is $1.1B; $1.18B is not)."""
    return abs(a - b) <= max(0.5 * 10 ** -da * ua, 0.5 * 10 ** -db * ub) + 1e-9


def _near(a: float, b: float, rel: float = 0.15) -> bool:
    return abs(a - b) <= rel * max(abs(a), abs(b))


def consistency(m: dict, slides_figs: dict[int, list[dict]], hay: str = "") -> list[dict]:
    """The same quantity stated with different values on different slides (a price guide of $1.18B to $1.35B on the
    title, $1.1B to $1.3B in the summary, $1,100M to $1,300M on a chart page, $1.12B to $1.24B at the end). Ranges that
    sit near each other in value, with the same role words, are one quantity (never two ranges of one sentence: "methods
    put it at A to B, so we set the guide at C to D"). The value kept is the traced one, else the most repeated, else the
    first; the others come back as conflicts with the value to use. A change the slide explains ("we narrow to") stays
    when both its ends are traced."""
    occ = []
    for s in m["slides"]:
        n = s["n"]
        texts = [(sh["text"], "text") for sh in s["shapes"] if sh["role"] not in ("footer", "footnote") and sh["text"]]
        if s.get("notes_text"):
            texts.append((s["notes_text"], "notes"))
        for t, where in texts:
            for r in _rng_of(re.sub(r"\*\*|\^\w+", "", t)):
                r.update(slide=n, where=where)
                occ.append(r)
    def traced(r):
        have = [abs(x["v"]) * SCALE.get(x["u"], 1.0) for x in slides_figs.get(r["slide"], []) if x.get("source")]
        return all(any(abs(h - v) <= max(0.5 * 10 ** -d * u, 1e-9) + 1e-9 for h in have)
                   for v, d, u in ((r["lo"], r["dlo"], r["ulo"]), (r["hi"], r["dhi"], r["uhi"])))
    parent = list(range(len(occ)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, a in enumerate(occ):
        for j in range(i + 1, len(occ)):
            b = occ[j]
            if a["unit"] != b["unit"] or (a["slide"], a["sent"]) == (b["slide"], b["sent"]) and a["where"] == b["where"]:
                continue
            ra, rb = a["role"], b["role"]
            if not (ra == rb or (not ra and rb == {"guide"}) or (not rb and ra == {"guide"})) or \
                    not (_near(a["lo"], b["lo"]) and _near(a["hi"], b["hi"])):
                continue
            parent[find(i)] = find(j)
    groups: dict[int, list[dict]] = {}
    for i, r in enumerate(occ):
        groups.setdefault(find(i), []).append(r)
    out = []
    for g in groups.values():
        if len(g) < 2:
            continue
        clusters: list[list[dict]] = []
        for r in g:                                              # equal as written, scale aware
            for c in clusters:
                k = c[0]
                if _same(r["lo"], r["dlo"], r["ulo"], k["lo"], k["dlo"], k["ulo"]) and \
                        _same(r["hi"], r["dhi"], r["uhi"], k["hi"], k["dhi"], k["uhi"]):
                    c.append(r)
                    break
            else:
                clusters.append([r])
        if len(clusters) < 2:
            continue
        best = max(clusters, key=lambda c: (sum(1 for r in c if r["where"] == "text" and traced(r)), len(c),
                                            -min(r["slide"] for r in c)))
        canon = next((r for r in best if r["span"].lower() in hay), None) or \
            next((r for r in best if r["where"] == "text"), best[0])
        for c in clusters:
            if c is best:
                continue
            for r in c:
                if _NARROW.search(r["sentence"]) and traced(r):
                    continue                                     # a narrowing the slide says and the sources give
                out.append({"slide": r["slide"], "raw": r["span"], "expected": canon["span"], "where": r["where"],
                            "context": r["sentence"][:150], "conflict": True, "kind": "range"})
    seen, uniq = set(), []
    for c in out:
        if (c["slide"], c["raw"], c["where"]) not in seen:
            seen.add((c["slide"], c["raw"], c["where"]))
            uniq.append(c)
    return uniq


# ------------------------------------------------------------------ names that no source gives
_CCY = {"naira": "niger", "rupee": "india", "rupiah": "indones", "peso": "mexic", "rand": "south afric",
        "yen": "japan", "yuan": "china", "renminbi": "china", "franc": "switz", "krona": "sweden", "krone": "norw",
        "rouble": "russia", "ruble": "russia", "dirham": "emirates", "riyal": "saudi", "shilling": "kenya",
        "cedi": "ghana", "baht": "thai", "ringgit": "malays", "dong": "vietnam", "lira": "turk", "euro": "euro",
        "sterling": "sterling", "zloty": "poland", "forint": "hungar", "shekel": "israel", "taka": "bangladesh",
        "kwacha": "zambia", "birr": "ethiop"}
_REG = re.compile(r"\b(SEC|FCA|FINRA|CBN|FDIC|OCC|ESMA|SFC|MAS|SEBI|RBI|CFPB|PRA|BaFin|FSA|CMA|CBUAE|CSRC|ASIC|OSFI|"
                  r"Basel III|MiFID|GDPR|SOX|Dodd-Frank|IFRS 17|Solvency II)\b")


def _geo_terms() -> list[str]:
    t = ("Nigeria Kenya Ghana Egypt Morocco Ethiopia Tanzania Uganda Angola Senegal Algeria Tunisia India China Japan "
         "Korea Singapore Indonesia Malaysia Thailand Vietnam Philippines Pakistan Bangladesh Australia Brazil "
         "Argentina Mexico Chile Colombia Peru Canada Russia Turkey Israel Qatar Kuwait Oman Bahrain Jordan Lebanon "
         "Iran Iraq Germany France Italy Spain Portugal Netherlands Belgium Switzerland Austria Sweden Norway Denmark "
         "Finland Ireland Poland Hungary Greece Luxembourg Ukraine Taiwan Dubai Africa Asia Europe").split()
    return t + ["South Africa", "Saudi Arabia", "United Kingdom", "United States", "Hong Kong"]


def invented_names(text: str) -> list[tuple[str, str]]:
    """(term, stem to look for in the sources) for each currency, country, regulator or company name a slide text
    writes. A currency is backed by its country too (a naira is Nigeria's)."""
    out: list[tuple[str, str]] = []
    low = text.lower()
    for ccy, stem in _CCY.items():
        if re.search(r"(?<![a-z])" + ccy + r"s?(?![a-z])", low):
            out.append((ccy, ccy))
    for c in _geo_terms():
        if re.search(r"(?<![A-Za-z])" + re.escape(c) + r"(?:n|ns|ese|ian|ians|an|ans|ish)?(?![A-Za-z])", text):
            out.append((c, c))
    for m in _REG.finditer(text):
        out.append((m.group(1), m.group(1)))
    for n in entity_names(text):
        out.append((n, n))
    seen, res = set(), []
    for t in out:
        if t[0].lower() not in seen:
            seen.add(t[0].lower())
            res.append(t)
    return res


def name_in_sources(term: str, stem: str, hay: str) -> bool:
    """The sources (or the request) mention it: the name itself, its adjective ("Nigerian"), or, for a currency, its
    country."""
    t = term.lower()
    if t in _CCY:
        alt = _CCY[t]
        return bool(re.search(r"(?<![a-z])" + re.escape(t), hay)) or bool(re.search(r"(?<![a-z])" + re.escape(alt), hay))
    words = t.split()
    for i in range(0, max(1, len(words) - 1)):            # "Selling Meridian Asset Management": the name is the tail
        cand = " ".join(words[i:])
        base = cand[:-1] if len(cand) > 6 and cand.endswith("a") else cand
        if re.search(r"(?<![a-z0-9])" + re.escape(base), hay):
            return True
        if len(words) - i <= 2:
            break
    return False


def _id(src: dict, raw: str) -> str:
    k = src["kind"]
    if k == "file":
        return f"T:{src.get('file')}#{src['where']}"
    if k == "web":
        return f"T:{src.get('url')}"
    if k == "calc":
        return f"T:calc:{src['calc']['op']}"
    return f"T:{k}"


def stamp(pptx: str | Path, prov_path: str | Path, rep: dict, done: bool | None = None, extra: dict | None = None) -> None:
    """Write what was resolved into the signed provenance sidecar: for each slide, each traced figure with its source
    (file and page, sheet and cell, web address, calculation with its inputs), so the checker's P13 reads it and the
    Sources view shows it. Signed again for this exact file."""
    p = Path(prov_path)
    try:
        prov = json.loads(p.read_text())
    except (OSError, ValueError):
        prov = {}
    slides = prov.setdefault("slides", {})
    for n, figs in rep["slides"].items():
        old = slides.get(str(n)) or []
        keep_id = {}
        for e in old:
            keep_id.setdefault(str(e.get("text")), e.get("prov"))
        scanned = {f["raw"] for f in figs}
        new = [e for e in old if str(e.get("text")) not in scanned]
        for f in figs:
            src = f.get("source")
            if not src:
                continue
            ent = {"text": f["raw"], "prov": keep_id.get(f["raw"]) or _id(src, f["raw"]), "source": src}
            new.append(ent)
        slides[str(n)] = new
    miss = [{"slide": f["slide"], "figure": f["raw"], "context": f["context"][:120],
             "requested": bool(f.get("requested")), **({"conflict": f["expected"]} if f.get("expected") else {})} for f in rep["untraced"]]
    prov["trace"] = dict({"version": 1, "done": (not miss) if done is None else bool(done), "figures": rep["total"],
                          "traced": rep["traced"], "untraced": miss}, **(extra or {}))
    p.write_text(json.dumps(prov, indent=1))
    from .integrity import sign
    sign(p, pptx)


def sources_for_slide(prov: dict, n: int) -> list[dict]:
    """For the Sources view: [{figure, kind, file, where, url, quote}] of one slide."""
    out = []
    for e in ((prov or {}).get("slides") or {}).get(str(n), []) or []:
        s = e.get("source")
        if s:
            out.append({"figure": e.get("text"), "kind": s.get("kind"), "file": s.get("file"),
                        "where": s.get("where"), "url": s.get("url"), "quote": s.get("quote")})
    return out


# ------------------------------------------------------------------ the sentence for the user
def missing_phrase(miss: list[dict], most: int = 3) -> str:
    bits = [(f"slide {x['slide']} says {x['figure']} but the deck's value is {x['conflict']}" if x.get("conflict")
             else f"slide {x['slide']} needs a source for {x['figure']}") for x in miss[:most]]
    s = "; ".join(bits)
    return s + (f" (and {len(miss) - most} more)" if len(miss) > most else "")


def not_finished(rep: dict | None) -> str:
    """"Not finished: slide 3 needs a source for $408M" for a build that ended with figures untraced, else ""."""
    t = (rep or {})
    if t.get("done", True) or not t.get("missing"):
        return ""
    return "Not finished: " + missing_phrase(t["missing"])


def _slide_list(ns: list[int]) -> str:
    ns = sorted(set(ns))
    return ("Slide " if len(ns) == 1 else "Slides ") + (", ".join(map(str, ns[:-1])) + " and " + str(ns[-1])
                                                          if len(ns) > 1 else str(ns[0]))


def reply_sentence(rep: dict | None) -> str:
    """What the reply says when figures are untraced: one plain sentence on what is missing and one question. No check
    names, no file names of ours. Nothing when all is traced."""
    if not not_finished(rep):
        return ""
    mine = rep["missing"]
    if all(x.get("conflict") for x in mine):                    # the deck disagrees with itself
        return (f" {_slide_list([x['slide'] for x in mine])} give a different value for the same number. "
                "Which value should every slide use?")
    mine = [x for x in mine if not x.get("conflict")]
    asked = [x for x in mine if x.get("requested")]
    if asked:
        x = asked[0]
        return (f" You asked for {x['figure']} on slide {x['slide']}, but I could not find where it comes from, so I "
                "left it in. Which file should I take it from, or should I take it out?")
    ns = [x["slide"] for x in mine]
    return (f" {_slide_list(ns)} need{'s' if len(set(ns)) == 1 else ''} numbers I could not find in your files"
            + (" or on the web" if rep.get("researched") else "") + ". Do you have a report or file I should use, "
            "or should I leave those numbers out?")


def read_report(pptx: str | Path) -> dict | None:
    """The trace block of a deck's signed sidecar, or None (an unsigned or older sidecar is not believed)."""
    try:
        from . import tools
        prov = tools._sidecar(Path(pptx), "provenance")
    except Exception:  # noqa: BLE001
        return None
    t = (prov or {}).get("trace")
    if not isinstance(t, dict):
        return None
    return {"done": bool(t.get("done")), "missing": list(t.get("untraced") or []), "figures": t.get("figures"),
            "researched": bool(t.get("researched"))}


# ------------------------------------------------------------------ the repair loop
def _over_budget(what: str) -> bool:
    try:
        from . import timeline as _TLN
        return _TLN.over_budget(what)
    except Exception:  # noqa: BLE001 - no budget known: the round cap alone
        return False


def _rounds() -> int:
    try:
        return max(1, min(6, int(os.environ.get("MH_TRACE_ROUNDS") or 3)))
    except ValueError:
        return 3


def _rows_dropped(t: dict, gone: list[int]) -> None:
    """A table that lost rows: its highlighted and italic rows keep pointing at the same rows, and a total row that
    went takes "total_row" with it, so the row above is never read as the total (P38)."""
    n = len(t.get("rows") or [])
    if t.get("total_row") and n - 1 in gone:
        t["total_row"] = False
    remap = {old: old - sum(1 for g in gone if g < old) for old in range(n) if old not in gone}
    for key in ("highlight_rows", "italic_rows"):
        if isinstance(t.get(key), list):
            t[key] = [remap[i] for i in t[key] if isinstance(i, int) and i in remap]


_STAGES = {"cycle": "steps", "process": "steps", "timeline": "milestones", "hub_spoke": "spokes"}


def _said(x, key="") -> list[str]:
    if isinstance(x, str):
        return [] if key in ("prov", "title_prov", "id", "node", "icon", "from") else [x]
    if isinstance(x, bool) or x is None:
        return []
    if isinstance(x, (int, float)):
        return [f"{x:g}", f"{x:,}"]
    if isinstance(x, dict):
        return [t for k, v in x.items() for t in _said(v, k)]
    return [t for v in x for t in _said(v, key)] if isinstance(x, list) else []


def scrub(slides: list, n: int, raws: list[str]) -> bool:
    """Last resort without a model: take out the chart, block, bullet or row that states a figure nothing traces. A
    block left empty goes too. Returns whether anything changed."""
    if not (0 < n <= len(slides)) or not isinstance(slides[n - 1], dict):
        return False
    changed = False
    pats = [re.compile(r"(?<![\d.,])" + re.escape(r) + r"(?!\d)") for r in raws if str(r).strip()]

    def has(x):                                            # the figure itself, in words that are drawn: "80" is not in "1,800",
        return any(p.search(t) for t in _said(x) for p in pats)     # nor in a source's id

    s0 = slides[n - 1]
    stages = _STAGES.get(str(s0.get("archetype") or ""))
    for node in [(s0, stages)] + [(p, _STAGES.get(str(p.get("type") or ""))) for p in s0.get("parts") or [] if isinstance(p, dict)]:
        for st in (node[0].get(node[1]) or []) if node[1] and isinstance(node[0].get(node[1]), list) else []:
            if isinstance(st, dict) and has({k: v for k, v in st.items() if k != "title"}) and not has(st.get("title")):
                for k in [k for k, v in st.items() if k not in ("title", "icon", "prov") and has(v)]:
                    st.pop(k)                              # a stage keeps its place in the picture, without the figure: a
                    changed = True                         # cycle of five stages shipped with two

    def walk(node):
        nonlocal changed
        if isinstance(node, dict):
            if isinstance(node.get("chart"), dict) and has(node["chart"]):
                node.pop("chart")
                changed = True
            for k, v in list(node.items()):
                if k == "series":
                    continue
                if isinstance(v, list):
                    for i in v:
                        walk(i)
                    keep = [i for i in v if not (isinstance(i, (dict, str, list)) and has(i))]
                    keep = [i for i in keep if not (isinstance(i, dict) and i.get("type") and
                                                    ("items" in i or "chart" in i) and not i.get("items")
                                                    and not i.get("chart") and not i.get("rows"))] \
                        if k == "parts" else keep
                    if len(keep) != len(v):
                        if k == "rows" and "columns" in node:     # a table: its row marks follow the rows kept
                            _rows_dropped(node, [j for j, i in enumerate(v) if not any(i is x for x in keep)])
                        node[k] = keep
                        changed = True
                elif isinstance(v, dict):
                    walk(v)
        elif isinstance(node, list):
            for i in node:
                walk(i)
    s = slides[n - 1]
    told = [p for p in s.get("points") or [] if isinstance(p, dict) and p.get("bullets")] if s.get("archetype") == "executive_summary" else []
    walk(s)
    _refill_points(slides, s, [p for p in told if not p.get("bullets")], has)
    return changed


def _refill_points(slides: list, s: dict, bare: list[dict], has) -> None:
    """A summary point whose only line went takes a sourced line of the slide it sums up; with none, the point goes too.
    A bare heading in a list of explained ones read as a fault of the page (live deck, Dec 2026)."""
    if not bare:
        return
    from .build import _evidence, _terms
    for p in bare:
        lead, ids = _terms(p.get("lead", "")), set(map(str, p.get("prov") or []))
        best = max((t for t in slides if isinstance(t, dict) and t is not s and t.get("archetype") not in (
            "cover", "agenda", "section_divider", "executive_summary", "closing", "end")), default=None,
            key=lambda t: len(lead & (_terms(t.get("title")) | _terms(t.get("section"))))
            + 0.5 * len(ids & set(map(str, t.get("title_prov") or []))))
        near = best is not None and (lead & (_terms(best.get("title")) | _terms(best.get("section")))
                                     or ids & set(map(str, best.get("title_prov") or [])))
        lines = [b for b in _evidence(best, 4) if b.get("prov") and not has(b)] if near else []
        if lines:
            p["bullets"] = lines[:1]
        elif len(s.get("points") or []) > 3:
            s["points"] = [q for q in s["points"] if q is not p]


def drop_unbacked_source(slides: list, n: int, brief: str, facts: list) -> bool:
    """A source line that names a document nobody gave (nothing in the request or the facts backs it) comes off."""
    try:
        from . import grounded as GR
        sl = slides[n - 1]
        src = sl.get("source")
        txt = src.get("text") if isinstance(src, dict) else src if isinstance(src, str) else ""
        if not txt or GR.source_named(txt, GR.Known(GR.sources(brief, facts), GR.request_of(brief))):
            return False
        sl.pop("source")
        return True
    except Exception:  # noqa: BLE001
        return False


def replace_text(slides: list, n: int, old: str, new: str) -> bool:
    """Write the deck's one value where a slide has another: every string of the slide's spec that holds `old`."""
    if not (0 < n <= len(slides)) or not isinstance(slides[n - 1], dict):
        return False
    hit = False

    def walk(x):
        nonlocal hit
        if isinstance(x, dict):
            for k, v in x.items():
                if isinstance(v, str) and old in v and k not in ("id", "node", "archetype"):
                    x[k] = v.replace(old, new)
                    hit = True
                else:
                    walk(v)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                if isinstance(v, str) and old in v:
                    x[i] = v.replace(old, new)
                    hit = True
                else:
                    walk(v)
    walk(slides[n - 1])
    return hit


def put_illustrative_line(slides: list, ns: list[int]) -> None:
    """The slides carrying figures traced to "illustrative, as you asked" get a visible "Illustrative" source line."""
    for n in ns:
        if 0 < n <= len(slides) and isinstance(slides[n - 1], dict):
            s = slides[n - 1]
            old = s.get("source")
            txt = "Illustrative figures, as you asked"
            s["source"] = {"text": txt, "prov": []} if isinstance(old, dict) else txt


def complete(pptx: str | Path, *, brief: str, facts: list, rules: dict, slides: list | None = None,
             redraw=None, revise=None, research=None, measure_fn=None, max_rounds: int | None = None,
             log=None) -> dict:
    """Trace every figure of the deck at `pptx` and repair until none is untraced or the round cap is reached.

    redraw()        -> (render result with "provenance", validation result): draws slides[] again to the same file
    revise(asks)    -> {slide index} rewrites slides (1-based keys) as asked, in place (the build's own revise path)
    research(qs)    -> new facts found on the web (each with "url"), or None when research is not allowed
    Returns {"done", "rounds", "before", "after", "seconds", "missing", "researched", "total", "traced"}."""
    from .measure_pptx import measure
    t0 = time.time()
    cap = max_rounds or _rounds()
    mf = measure_fn or (lambda p: measure(str(p), rules))
    request = str(brief or "").split("\n--- ", 1)[0]
    segs_ = segments(brief, facts)

    def prov_of():
        pp = Path(str(pptx)).with_suffix("").as_posix() + ".provenance.json"
        try:
            return pp, json.loads(Path(pp).read_text())
        except (OSError, ValueError):
            return pp, {}

    def look(wide=False):
        pp, prov = prov_of()
        return scan(mf(pptx), brief, facts, prov, rules, request=request, wide=wide)

    rep = look()
    before = len(rep["untraced"]) + len(rep.get("conflicts") or [])
    rounds, researched, wider, by_code = 0, False, False, False
    notes: list[str] = []
    while True:
        for f in rep["untraced"]:
            f["requested"] = f["u"] != "name" and requested(f, request, segs_)
        if not rep["untraced"] and not rep["needs_label"] and not rep.get("conflicts"):
            break
        if rounds >= cap:
            break
        if not by_code and _over_budget("figure tracing"):
            by_code = True
            # the build's time or cost budget is spent: one last round by code only (no research, no rewrite call):
            # what nothing traces is taken out, never left in silently
            research, revise, cap = None, (lambda _asks: set()), rounds + 1
            notes.append("the build's budget was spent: the last round took untraced figures out by code")
        rounds += 1
        changed = False
        if rep["needs_label"] and slides is not None:
            put_illustrative_line(slides, rep["needs_label"])
            notes.append(f"illustrative source line on slide(s) {', '.join(map(str, rep['needs_label']))}")
            changed = True
        if rep["untraced"]:
            if not wider:                                   # 1. a wider search of the sources
                wider = True
                w = look(wide=True)
                if len(w["untraced"]) < len(rep["untraced"]):
                    notes.append("found with a wider search")
                    rep = w
                    for f in rep["untraced"]:
                        f["requested"] = f["u"] != "name" and requested(f, request, segs_)
            if rep["untraced"] and research is not None:   # 2. the web, when the internet is on
                qs = [{"question": f"What is the source figure for \"{f['context'][:110]}\" ({f['raw']})?",
                       "why": f"slide {f['slide']} states {f['raw']} and no file or page gives it"}
                      for f in rep["untraced"] if f["u"] != "name"][:6]
                try:
                    new = (research(qs) if qs else []) or []
                except Exception as e:  # noqa: BLE001 - research that fails leaves the figure to the next step
                    new, notes = [], notes + [f"research failed: {type(e).__name__}"]
                researched = True
                if new:
                    facts.extend(f for f in new if f not in facts)
                    notes.append(f"{len(new)} fact(s) fetched from the web")
                    rep = look(wide=True)
                    for f in rep["untraced"]:
                        f["requested"] = f["u"] != "name" and requested(f, request, segs_)
            drop = [f for f in rep["untraced"] if not f["requested"]]   # 3. rewrite without the figure
            if drop and slides is not None and revise is not None:
                asks: dict[int, str] = {}
                for f in drop:
                    asks.setdefault(f["slide"], []).append(f["raw"])
                ask_txt = {n: ("These figures or names are not in the user's files, the request or any fetched page: "
                               + ", ".join(rs) + ". Take each out: rewrite the sentence, bullet or chart without it, "
                               "or use a figure that is in the facts (cite its prov id). Never write a figure that no "
                               "fact gives, and do not put a [GAP] marker in its place.") for n, rs in asks.items()}
                try:
                    done_ = revise(ask_txt)
                except Exception as e:  # noqa: BLE001
                    done_ = set()
                    notes.append(f"rewrite failed: {type(e).__name__}")
                changed = changed or bool(done_)
                if rounds == cap or not done_:             # no model, or the last round: take the statement out by code
                    for n, rs in asks.items():
                        changed = scrub(slides, n, rs) or changed
                        changed = drop_unbacked_source(slides, n, brief, facts) or changed
            if rep["untraced"] and not changed and not [f for f in rep["untraced"] if not f["requested"]] \
                    and not rep.get("conflicts"):
                break                                         # only figures the user asked for are left: ask
        if rep.get("conflicts") and slides is not None:       # one value for one quantity: the traced one everywhere
            asks2: dict = {}
            for c in rep["conflicts"]:
                asks2.setdefault(c["slide"], []).append(f"\"{c['raw']}\" must read \"{c['expected']}\"")
            if revise is not None:
                try:
                    done2 = revise({n: "The same quantity must have one value across the deck. On this slide, and in "
                                       "its notes: " + "; ".join(v) + ". Change only those figures, keep the rest."
                                    for n, v in asks2.items()})
                except Exception:  # noqa: BLE001
                    done2 = set()
                changed = changed or bool(done2)
            for c in rep["conflicts"]:                        # by code too: the slide's words stay, the value is the deck's
                if replace_text(slides, c["slide"], c["raw"], c["expected"]):
                    changed = True
            notes.append(f"{len(rep['conflicts'])} figure(s) made consistent across slides")
        if not changed or redraw is None:
            break
        redraw()
        rep = look(wide=wider)
    pp, _ = prov_of()
    miss = [f for f in rep["untraced"]]
    conf = list(rep.get("conflicts") or [])
    for f in miss:
        f["requested"] = f["u"] != "name" and requested(f, request, segs_)
    report = {"done": not miss and not conf and not rep["needs_label"], "rounds": rounds, "before": before,
              "after": len(miss) + len(conf),
              "seconds": round(time.time() - t0, 1), "researched": researched, "total": rep["total"],
              "traced": rep["traced"], "notes": notes,
              "missing": [{"slide": f["slide"], "figure": f["raw"], "context": f["context"][:120],
                           "requested": f["requested"]} for f in miss] +
                         [{"slide": c["slide"], "figure": c["raw"], "context": c["context"][:120], "requested": False,
                           "conflict": c["expected"]} for c in conf]}
    rep = dict(rep, untraced=list(rep["untraced"]) + [dict(c, u="", requested=False) for c in conf])
    stamp(pptx, pp, rep, done=report["done"], extra={"researched": researched, "rounds": rounds})
    return report


def refresh_p13(res: dict, pptx: str | Path, rules: dict, rep: dict) -> dict:
    """The build's validation result after tracing: P13 is judged again against the stamped sidecar, and a figure that
    is still untraced is a failure the receipt and the final check both see."""
    try:
        from .common import failure as F
        from . import tools
        from .validate_pptx import validate
        prov = tools._sidecar(Path(pptx), "provenance")
        v = validate(str(pptx), rules, provenance=prov, render=False)
        keep = [f for f in res.get("failures") or [] if f.get("rule") != "P13"]
        said = {f.get("check") for f in res.get("failures") or [] if f.get("rule") == "P13"}
        new = [f for f in v.get("failures") or [] if f.get("rule") == "P13" and (      # this reading has no brief: a deck whose
            f.get("check") != "no_source_line" or "no_source_line" in said)]           # request names no source needs no line
        for x in rep.get("missing") or []:
            new.append(F("P13", "untraced_figure", f"Not finished: {missing_phrase([x])}.",
                         slide=x["slide"], measured=1, limit=0))
        res["failures"] = keep + new
        res["rules"]["P13"] = "fail" if any(f.get("status", "fail") == "fail" for f in new) else "pass"
    except Exception as _e:  # noqa: BLE001 - the report still says what is missing
        swallowed(_e, "engines.forge.trace.refresh_p13")
    return res


def finish_build(pptx, r, res, *, slides, brief, facts, rules, draw, revise, research_fn, rs_ok) -> tuple:
    """The build's one call site: trace the finished deck, repair until traced, and return (render result, validation
    result, report). Off with MH_TRACE=0. Never raises: a tracer that cannot run says so and changes nothing."""
    if os.environ.get("MH_TRACE", "1") == "0":
        return r, res, None
    try:
        def redraw():
            nonlocal r, res
            r, res = draw()
        rep = complete(pptx, brief=brief, facts=facts, rules=rules, slides=slides, redraw=redraw, revise=revise,
                       research=research_fn if rs_ok else None)
        refresh_p13(res, pptx, rules, rep)
        return r, res, rep
    except Exception as e:  # noqa: BLE001
        return r, res, {"done": True, "skipped": f"{type(e).__name__}: {e}", "missing": []}
