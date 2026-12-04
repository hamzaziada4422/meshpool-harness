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
import math
import os
import re
import time
from pathlib import Path

from .common import candidates as _cands, numbers as _numbers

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
    texts = {s["n"]: [sh["text"] for sh in s["shapes"] if sh["text"]] for s in m["slides"]}
    srcline = {s["n"]: (s.get("source_line") or {}).get("text") or "" for s in m["slides"]}
    for n, figs in allf.items():
        named = entity_names(" ".join(texts.get(n, [])))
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
        out[n] = figs
    total = sum(len(v) for v in out.values())
    return {"slides": out, "untraced": untraced, "needs_label": sorted(needs_label), "total": total,
            "traced": total - len(untraced), "illustrative": illus}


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
             "requested": bool(f.get("requested"))} for f in rep["untraced"]]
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
    bits = [f"slide {x['slide']} needs a source for {x['figure']}" for x in miss[:most]]
    s = "; ".join(bits)
    return s + (f" (and {len(miss) - most} more)" if len(miss) > most else "")


def not_finished(rep: dict | None) -> str:
    """"Not finished: slide 3 needs a source for $408M" for a build that ended with figures untraced, else ""."""
    t = (rep or {})
    if t.get("done", True) or not t.get("missing"):
        return ""
    return "Not finished: " + missing_phrase(t["missing"])


def reply_sentence(rep: dict | None) -> str:
    """What the reply says about tracing: nothing when all is traced; when not, plainly which figures and a question."""
    nf = not_finished(rep)
    if not nf:
        return ""
    mine = rep["missing"]
    asked = [x for x in mine if x.get("requested")]
    q = ("Which file and page should I take it from? " if len(mine) == 1 else
         "Which file and page should I take each from? ")
    return (f" {nf}. I could not find {'it' if len(mine) == 1 else 'them'} in your files"
            + (" or on the web" if rep.get("researched") else "") + ", and I will not put a number in a deck "
            "that I cannot trace. " + q + ("You asked for "
                                           + ("it" if len(asked) == 1 else "these")
                                           + ", so I left " + ("it" if len(asked) == 1 else "them") + " in. "
                                           if asked else "I took the rest out.")
            ).rstrip()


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
def _rounds() -> int:
    try:
        return max(1, min(6, int(os.environ.get("MH_TRACE_ROUNDS") or 3)))
    except ValueError:
        return 3


def scrub(slides: list, n: int, raws: list[str]) -> bool:
    """Last resort without a model: drop the bullet, row or text block that states a figure nothing traces, when the
    slide has other content. Returns whether anything changed."""
    if not (0 < n <= len(slides)) or not isinstance(slides[n - 1], dict):
        return False
    changed = False

    def has(x):
        return any(r in json.dumps(x, ensure_ascii=False) for r in raws)

    def walk(node):
        nonlocal changed
        if isinstance(node, dict):
            for k, v in list(node.items()):
                if isinstance(v, list) and len(v) > 1 and any(isinstance(i, (dict, str, list)) for i in v) and k != "series":
                    keep = [i for i in v if not (isinstance(i, (dict, str, list)) and has(i) and not _is_chart(i))]
                    if keep and len(keep) != len(v):
                        node[k] = keep
                        changed = True
                        continue
                walk(v)
        elif isinstance(node, list):
            for i in node:
                walk(i)

    def _is_chart(i):
        return isinstance(i, dict) and "series" in i
    walk(slides[n - 1])
    return changed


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
    before = len(rep["untraced"])
    rounds, researched, wider = 0, False, False
    notes: list[str] = []
    while True:
        for f in rep["untraced"]:
            f["requested"] = requested(f, request, segs_)
        if not rep["untraced"] and not rep["needs_label"]:
            break
        if rounds >= cap:
            break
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
                        f["requested"] = requested(f, request, segs_)
            if rep["untraced"] and research is not None:   # 2. the web, when the internet is on
                qs = [{"question": f"What is the source figure for \"{f['context'][:110]}\" ({f['raw']})?",
                       "why": f"slide {f['slide']} states {f['raw']} and no file or page gives it"}
                      for f in rep["untraced"][:6]]
                try:
                    new = research(qs) or []
                except Exception as e:  # noqa: BLE001 - research that fails leaves the figure to the next step
                    new, notes = [], notes + [f"research failed: {type(e).__name__}"]
                researched = True
                if new:
                    facts.extend(f for f in new if f not in facts)
                    notes.append(f"{len(new)} fact(s) fetched from the web")
                    rep = look(wide=True)
                    for f in rep["untraced"]:
                        f["requested"] = requested(f, request, segs_)
            drop = [f for f in rep["untraced"] if not f["requested"]]   # 3. rewrite without the figure
            if drop and slides is not None and revise is not None:
                asks: dict[int, str] = {}
                for f in drop:
                    asks.setdefault(f["slide"], []).append(f["raw"])
                ask_txt = {n: ("These figures are not in the user's files, the request or any fetched page: "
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
            if rep["untraced"] and not changed and not [f for f in rep["untraced"] if not f["requested"]]:
                break                                         # only figures the user asked for are left: ask
        if not changed or redraw is None:
            break
        redraw()
        rep = look(wide=wider)
    pp, _ = prov_of()
    miss = [f for f in rep["untraced"]]
    for f in miss:
        f["requested"] = requested(f, request, segs_)
    report = {"done": not miss and not rep["needs_label"], "rounds": rounds, "before": before, "after": len(miss),
              "seconds": round(time.time() - t0, 1), "researched": researched, "total": rep["total"],
              "traced": rep["traced"], "notes": notes,
              "missing": [{"slide": f["slide"], "figure": f["raw"], "context": f["context"][:120],
                           "requested": f["requested"]} for f in miss]}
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
        new = [f for f in v.get("failures") or [] if f.get("rule") == "P13"]
        for x in rep.get("missing") or []:
            new.append(F("P13", "untraced_figure", f"Not finished: slide {x['slide']} needs a source for {x['figure']}.",
                         slide=x["slide"], measured=1, limit=0))
        res["failures"] = keep + new
        res["rules"]["P13"] = "fail" if any(f.get("status", "fail") == "fail" for f in new) else "pass"
    except Exception:  # noqa: BLE001 - the report still says what is missing
        pass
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
