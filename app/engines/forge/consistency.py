"""Deterministic consistency checks on a deck's slide JSON, the ones an MD runs before reading a word of prose:

1. claims_vs_numbers: a title that compares the slide's subject with another ("in line with PTC", "below the peer
   median", "ahead of the market") is tested against the slide's own chart or table. "Below PTC" over a chart that
   shows it above is a contradiction.
2. text_vs_data: a figure given in words next to a name ("PTC (22.0x)", "Autodesk trades at 22.3x LTM EBITDA") is
   tested against the deck's tables and charts. One company, one metric, two values on two pages is a contradiction.
3. headline_vs_headline: two titles or summary lines that put the same pair in opposite relations ("below its peers"
   on one page, "ahead of its peers" on another).

Every finding names the slides and quotes the phrases. The build sends them to the slide writer as content failures
and to the reviewers as a list to confirm, and fact_sheet() gives the reviewers every page's words and figures at
once, so a contradiction between page 2 and page 9 is visible even when they are reviewed in different batches.
MH_CONSISTENCY=0 turns the checks off (the fact sheet stays).
"""
from __future__ import annotations

import os
import re
import statistics as st

from engines.forge.common import a_check

TAG = "[consistency]"
NUM = re.compile(r"(?<![\w.])(\()?([−\-+])?\$?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\)?\s?(%|x|bn|m|k)?(?![\w])")
GENERIC = {"ev", "ltm", "ntm", "fy", "the", "of", "and", "a", "in", "per", "to", "x", "bn", "m", "k", "share", "value",
           "values", "total", "change", "rate", "s", "vs", "on", "at", "by", "for", "growth"}
REL = re.compile(r"\b(in line with|level with|on par with|similar to|close to|below|lower than|less than|behind|"
                 r"trails|trailing|at a discount to|a discount to|above|higher than|ahead of|exceeds|exceeding|tops|"
                 r"at a premium to|a premium to|beats|outpaces)\s+(?:that of\s+|those of\s+)?"
                 r"(?:the\s+|its\s+|their\s+|his\s+|her\s+)?((?:(?!\s(?:and|but|while|yet|whereas)\s)(?:[^,;:.()]|\.(?=\d)))+)", re.I)
KIND = {"in line with": "eq", "level with": "eq", "on par with": "eq", "similar to": "eq", "close to": "eq",
        "below": "lt", "lower than": "lt", "less than": "lt", "behind": "lt", "trails": "lt", "trailing": "lt",
        "at a discount to": "lt", "a discount to": "lt",
        "above": "gt", "higher than": "gt", "ahead of": "gt", "exceeds": "gt", "exceeding": "gt", "tops": "gt",
        "at a premium to": "gt", "a premium to": "gt", "beats": "gt", "outpaces": "gt"}
GROUP = re.compile(r"\b(peers?|competitors?|rivals?|comparables?|comps|market|sector|industry|index|benchmark)\b", re.I)
# A figure stated on another basis than the deck's data (guided, forward, next year, adjusted, pro forma) is not the
# same figure as the table's LTM value: "FY27 FCF guidance puts Autodesk at 19.4x" next to an 18.2x LTM column.
BASIS = re.compile(r"\b(guid\w*|forward|ntm|next[- ]year|fy\d{2,4}e?|estimate[sd]?|consensus|pro forma|adjusted|"
                   r"after stock|ex[- ]sbc|run[- ]rate|projected|forecast\w*|target)\b")
EQ_TOL, GAP_TOL = 0.05, 0.01      # "in line": within 5%; "below"/"above": at least 1% apart


def on() -> bool:
    return os.environ.get("MH_CONSISTENCY", "1") != "0"


def _plain(t) -> str:
    return re.sub(r"\*\*|\^[\w,]+", "", "" if t is None else str(t))


def num(v):
    """(value, unit, decimals) of a cell or phrase ("(18.3%)" -> (-18.3, "%", 1)); None when it holds no number."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v), "", (len(str(v).split(".")[1]) if "." in str(v) else 0)
    m = NUM.search(_plain(v).replace("−", "-"))
    if not m:
        return None
    paren, sign, whole, dec, unit = m.groups()
    x = float(whole.replace(",", "") + ("." + dec if dec else ""))
    neg = bool(paren and _plain(v).strip().endswith(")")) or sign in ("-", "−")
    unit = (unit or "").lower()
    if "$" in m.group(0) and unit not in ("%", "x"):
        unit = "$" + unit
    return (-x if neg else x), unit, len(dec or "")


def _tokens(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", _plain(t).lower()) if w not in GENERIC and len(w) > 1}


def _texts(s: dict) -> list[str]:
    """Every sentence a reader sees on the slide: title, subtitle, bullets, points, takeaway, callouts, parts' text."""
    out = []

    def walk(o, key=""):
        if isinstance(o, str):
            if key in ("title", "subtitle", "text", "lead", "heading", "takeaway", "decision", "label", "body",
                       "claim", "action", "bullets", "points", "items", "callout", "so_what"):
                out.append(_plain(o))
        elif isinstance(o, dict):
            for k, v in o.items():
                if k in ("table", "chart", "series", "categories", "rows", "columns", "prov", "notes", "source",
                         "footnotes", "markers", "annotations", "_qa"):
                    continue
                walk(v, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, key)
    walk(s)
    return [t for t in out if t.strip()]


def _tables(s: dict):
    for o in [s] + [p for p in s.get("parts") or [] if isinstance(p, dict)]:
        if isinstance(o.get("table"), dict):
            yield o["table"]


def _charts(s: dict):
    for o in [s] + [p for p in s.get("parts") or [] if isinstance(p, dict)]:
        c = o.get("chart") if isinstance(o.get("chart"), dict) else (o if o.get("type") == "chart" else None)
        if isinstance(c, dict) and c.get("categories") and c.get("series"):
            yield c
        for c2 in o.get("charts") or []:
            if isinstance(c2, dict) and c2.get("categories") and c2.get("series"):
                yield c2


def facts(s: dict) -> list[dict]:
    """The slide's figures as {entity, metric, tokens, value, unit, dec}: table rows by column, chart points by
    series. A range chart (football field) gives none: its bars are ranges, not one company's figure."""
    out = []
    for t in _tables(s):
        cols = [_plain(c) for c in t.get("columns") or []]
        for r in t.get("rows") or []:
            if not isinstance(r, (list, tuple)) or not r:
                continue
            ent = _plain(r[0]).strip()
            for j, cell in enumerate(r[1:], 1):
                n = num(cell)
                if n and j < len(cols) and ent:
                    out.append({"entity": ent, "metric": cols[j], "tokens": _tokens(cols[j]), "value": n[0],
                                "unit": n[1] or _unit_of(cols[j]), "dec": n[2]})
    for c in _charts(s):
        if str(c.get("kind") or "").lower() in ("range", "football", "waterfall", "pie", "donut"):
            continue
        cats = [_plain(x) for x in c.get("categories") or []]
        u = _unit_of(str(c.get("unit") or ""))
        for se in c.get("series") or []:
            if not isinstance(se, dict):
                continue
            metric = _plain(se.get("name") or c.get("title") or "")
            for cat, v in zip(cats, se.get("values") or []):
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out.append({"entity": cat, "metric": metric, "tokens": _tokens(metric + " " + str(c.get("unit") or "")),
                                "value": float(v), "unit": u, "dec": None})
    return out


def _unit_of(t: str) -> str:
    t = t.lower()
    if "%" in t or "margin" in t or "percent" in t:
        return "%"
    if re.search(r"(^|[^a-z])x($|[^a-z])|multiple", t):
        return "x"
    if "$" in t:
        return "$"
    return ""


def _same(a: float, b: float, dec) -> bool:
    """b as printed matches a: the same at b's precision, or within 0.5%."""
    if dec is not None and round(a, dec) == round(b, dec):
        return True
    return abs(a - b) <= max(0.005 * abs(a), 0.051 if dec is None else 0.5 * 10 ** -dec + 1e-9)


# ---------------------------------------------------------------- 1. a title against the slide's own numbers
def _series_for(s: dict, title: str):
    """{entity: value} the title's comparison is about, and the subject: a one-series chart (subject: the highlighted
    category), or the table column where the highlighted row holds a figure the title quotes."""
    for c in _charts(s):
        ser = [se for se in c.get("series") or [] if isinstance(se, dict)]
        if len(ser) != 1 or str(c.get("kind") or "").lower() in ("range", "waterfall", "pie", "donut"):
            continue
        cats = [_plain(x) for x in c.get("categories") or []]
        vals = {k: float(v) for k, v in zip(cats, ser[0].get("values") or []) if isinstance(v, (int, float))}
        hl = [_plain(x) for x in c.get("highlight_categories") or [] if _plain(x) in vals]
        subj = hl[0] if hl else next((k for k in cats if k and re.search(r"\b" + re.escape(k) + r"\b", title)), None)
        if subj:
            return vals, subj
    for t in _tables(s):
        rows = [r for r in t.get("rows") or [] if isinstance(r, (list, tuple)) and r]
        hl = [i for i in t.get("highlight_rows") or [] if isinstance(i, int) and i < len(rows)]
        if not hl:
            continue
        subj_row = rows[hl[0]]
        quoted = [num(m.group(0)) for m in NUM.finditer(title)]
        for j, cell in enumerate(subj_row[1:], 1):
            n = num(cell)
            if n and any(q and q[1] == n[1] and _same(n[0], q[0], q[2]) for q in quoted):
                vals = {}
                for r in rows:
                    nn = num(r[j]) if j < len(r) else None
                    if nn:
                        vals[_plain(r[0]).strip()] = nn[0]
                return vals, _plain(subj_row[0]).strip()
    return None, None


def _resolve(phrase: str, vals: dict, subj: str):
    """The value a comparison's object names: an entity on the slide, a statistic of the others ("peer median",
    "average"), or the others as a group ("peers": their median). None when it names nothing on the slide."""
    p = phrase.lower()
    others = {k: v for k, v in vals.items() if k != subj and not re.search(r"(?i)\b(mean|median|average)\b", k)}
    stat_rows = {k.lower(): v for k, v in vals.items() if re.search(r"(?i)\b(mean|median|average)\b", k)}
    for want in ("median", "mean", "average"):
        if re.search(r"\b" + want + r"\b", p):
            row = next((v for k, v in stat_rows.items() if want in k or (want == "average" and "mean" in k)), None)
            if row is not None:
                return row, f"the {want}"
            if others:
                return (st.median if want == "median" else st.mean)(list(others.values())), f"the {want}"
    for k in sorted(others, key=len, reverse=True):
        words = [w for w in re.findall(r"[A-Za-z][\w&.-]+", k) if len(w) >= 3]
        if re.search(r"\b" + re.escape(k.lower()) + r"\b", p) or (words and re.search(
                r"\b" + re.escape(words[0].lower()) + r"\b", p)):
            return others[k], k
    if GROUP.search(p) and len(others) >= 2 and not re.search(r"\d", p):
        return st.median(list(others.values())), "the others' median"
    return None


def claims_vs_numbers(s: dict) -> list[str]:
    title = _plain(s.get("title") or "")
    if not title or not REL.search(title):
        return []
    vals, subj = _series_for(s, title)
    if not vals or subj not in vals:
        return []
    out = []
    for m in REL.finditer(title):
        rel, phrase = m.group(1).lower(), re.split(r"\s+(?:and|but|while|yet|as)\s+", m.group(2))[0]
        if phrase.strip().lower().startswith(subj.lower()):
            continue
        hit = _resolve(phrase, vals, subj)
        if hit is None:
            continue
        ov, oname = hit
        sv, kind = vals[subj], KIND[rel]
        gap = (sv - ov) / abs(ov) if ov else (sv - ov)
        bad = (kind == "eq" and abs(gap) > EQ_TOL) or (kind == "lt" and gap > -GAP_TOL) or \
              (kind == "gt" and gap < GAP_TOL)
        if bad:
            out.append(f'{TAG} the title says {subj} is "{m.group(1)} {phrase.strip()}", but the slide\'s own figures '
                       f"give {subj} {_fmt(sv)} against {_fmt(ov)} for {oname}: correct the title or the figures")
    return out


def _fmt(v: float) -> str:
    return f"{v:,.1f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:,.0f}"


# ---------------------------------------------------------------- 2. a figure in words against the deck's data
def text_vs_data(slides: list[dict]) -> dict[int, list[str]]:
    table = {}                                                     # (entity lower) -> [(fact, slide no)]
    for i, s in enumerate(slides, 1):
        if isinstance(s, dict):
            for f in facts(s):
                table.setdefault(f["entity"].lower(), []).append((f, i))
    if not table:
        return {}
    names = sorted(table, key=len, reverse=True)
    out: dict[int, list[str]] = {}
    for i, s in enumerate(slides, 1):
        if not isinstance(s, dict):
            continue
        for sent in _texts(s):
            toks = _tokens(sent)
            for clause in re.split(r"[;,]|\band\b", sent):
                low = clause.lower()
                for m in NUM.finditer(clause):
                    n = num(m.group(0))
                    if not n or n[1] not in ("%", "x"):
                        continue
                    before = low[:m.start()]
                    ent = max(((before.rfind(e), e) for e in names if re.search(r"\b" + re.escape(e) + r"\b", before)),
                              default=(-1, None))[1]
                    if not ent:
                        continue
                    between = clause[before.rfind(ent) + len(ent):m.start()]
                    if REL.search(between) or NUM.search(between):   # "A's 29% sits below the 33% median": the
                        continue                                    # figure belongs to what A is compared with
                    basis = BASIS.findall(low)                  # "on FY27 guidance ... 19.4x": another basis than
                    cands = [(f, j) for f, j in table[ent] if f["unit"] == n[1] and f["tokens"] and f["tokens"] <= toks
                             and not (basis and not BASIS.search(f["metric"].lower()))]   # the LTM column
                    if not cands or any(_same(f["value"], n[0], n[2]) for f, _ in cands):
                        continue
                    if len({round(f["value"], 3) for f, _ in cands}) != 1:
                        continue                                    # two different figures fit: not ours to judge
                    f, j = cands[0]
                    where = "this slide" if j == i else f"slide {j}"
                    out.setdefault(i, []).append(
                        f'{TAG} "{clause.strip()}" gives {f["entity"]} {m.group(0).strip(" ()")}, but {where} shows '
                        f'{f["entity"]} {f["metric"]} at {_fmt(f["value"])}{f["unit"]}: one figure, one value')
    return out


# ---------------------------------------------------------------- 3. headline against headline
def _relations(slides: list[dict]):
    """(slide, subject, kind, object key, phrase) from titles and summary lines."""
    ents = set()
    for s in slides:
        if isinstance(s, dict):
            ents |= {f["entity"].lower() for f in facts(s)}
    for i, s in enumerate(slides, 1):
        if not isinstance(s, dict):
            continue
        lines = [_plain(s.get("title") or "")] + ([t for t in _texts(s)[1:]] if s.get("archetype") in (
            "executive_summary", "summary", "key_messages") else [])
        for line in lines:
            for m in REL.finditer(line):
                before = line[:m.start()].lower()
                subj = max(((before.rfind(e), e) for e in ents if re.search(r"\b" + re.escape(e) + r"\b", before)),
                           default=(-1, ""))[1]
                obj = re.split(r"\s+(?:and|but|while|yet|as|on|in|over|at|by|for)\s+", m.group(2).lower())[0]
                key = " ".join(sorted(_tokens(re.sub(r"\d[\d.,]*\s?[%x]?", "", obj))))
                if key:
                    yield i, subj, KIND[m.group(1).lower()], key, m.group(0).strip()


def headline_vs_headline(slides: list[dict]) -> dict[int, list[str]]:
    seen: dict[tuple, tuple] = {}
    out: dict[int, list[str]] = {}
    for i, subj, kind, key, phrase in _relations(slides):
        k = (subj, key)
        if k in seen and seen[k][1] != kind and seen[k][0] != i:
            j, _, ph = seen[k]
            out.setdefault(i, []).append(f'{TAG} slide {j} says "{ph}" but this slide says "{phrase}": the deck must '
                                         "tell one story; make them agree (or say why they differ)")
        else:
            seen.setdefault(k, (i, kind, phrase))
    return out


@a_check(dict)
def check(slides: list[dict]) -> dict[int, list[str]]:
    """All findings, by slide number (1-based). {} when off."""
    if not on():
        return {}
    out: dict[int, list[str]] = {}
    for i, s in enumerate(slides or [], 1):
        if isinstance(s, dict):
            try:
                for m in claims_vs_numbers(s):
                    out.setdefault(i, []).append(m)
            except Exception:  # noqa: BLE001, S112 - a check never stops a build
                continue
    for fn in (text_vs_data, headline_vs_headline):
        try:
            for n, ms in fn(slides or []).items():
                out.setdefault(n, []).extend(m for m in ms if m not in out.get(n, []))
        except Exception:  # noqa: BLE001, S112
            continue
    return out


def fact_sheet(slides: list[dict], per_slide: int = 700) -> str:
    """Every page's words and figures in one block, for the reviewers' cross-page read."""
    lines = []
    for i, s in enumerate(slides or [], 1):
        if not isinstance(s, dict):
            continue
        words = " | ".join(dict.fromkeys(_texts(s)))
        figs = "; ".join(f'{f["entity"]} {f["metric"]} {_fmt(f["value"])}{f["unit"]}' for f in facts(s)[:40])
        body = words + (f" || figures: {figs}" if figs else "")
        lines.append(f"{i}. [{s.get('archetype', '?')}] " + (body[:per_slide] + ("..." if len(body) > per_slide else "")))
    return "\n".join(lines)
