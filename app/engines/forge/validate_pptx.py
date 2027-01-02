"""Validate a finished .pptx against the PowerPoint hard rules P1-P18 (rules.yaml). Deterministic; no model calls.

    python -m engines.forge.validate_pptx deck.pptx [--rules client.yaml] [--brief brief.json]
           [--provenance provenance.json] [--storyline storyline.json] [--no-render] [--out report.json]

Output: {"file", "sha256", "rules": {P1: pass|fail|warn|not_run, ...}, "failures": [...], "stats": {...}}
Each failure has a `message` an LLM can act on directly ("Slide 4, Body 2: text overflows by 3 lines at 14pt;
cut to 45 words.") and a `fix_scope` saying whether the content stage, the renderer or the template must fix it.
Exit code 1 when any error-severity failure remains.

Sidecars (written by the engine, optional for third-party decks):
  brief.json       {"slide_count": 12}
  provenance.json  {"slides": {"4": [{"text": "12.5%", "prov": "F12"}, ...]}, "supplied_images": ["image3.png"]}
  storyline.json   {"nodes": [{"id": "1.2", "title": "..."}]}
"""
from __future__ import annotations

import io
import itertools
import json
import math
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

from .common import ARABIC, AR_WORDS, load_rules, soffice_convert, summarize
from .common import candidates as _candidates, numbers as _numbers  # one extractor (render records with it)
from .common import failure as F
from .ooxml_check import Locked, check as ooxml_check
from .measure_pptx import measure, public
from meshpool_harness.core.swallowed import swallowed

RULES = [f"P{i}" for i in range(0, 21)]
# What each rule checks, in plain words: the names the check details show the person ("Chart labels clear of the
# bars: slide 3 ..."), never a rule code alone.
RULE_NAMES = {
    "P0": "The file opens and follows Office's format", "P1": "Nothing overlaps or runs off the page",
    "P2": "Charts are real, editable charts", "P3": "Tables are real, editable tables",
    "P4": "Fonts are the deck's own", "P5": "Text fits its box at a readable size",
    "P6": "Colours come from the theme", "P7": "Shapes sit on the layout grid",
    "P8": "Spacing is even and nothing collides", "P9": "Icons and decoration are restrained",
    "P10": "Slides are not too dense", "P11": "Titles state the takeaway", "P12": "The titles tell the story",
    "P13": "Every number has a source", "P14": "Text agrees with the charts", "P15": "Slides vary in form",
    "P16": "The slide count matches the brief", "P17": "Everything is editable",
    "P18": "Alt text and reading order", "P19": "Slides are consistent with each other",
    "P20": "Blocks line up and fill the page", "P21": "Plain language", "P22": "Charts hold the data asked for",
}

# a small verb lexicon + inflection rules: enough to tell "Revenue grew 12% on pricing" from "Revenue overview"
_VERBS = set("""
accelerate account achieve add affect allow assume avoid be become beat benefit boost break bring build buy can
capture change close come compete concentrate continue contribute convert could cover create cut decline decrease
deliver depend derive destroy double drive drop earn enable end enter erode exceed expand expect explain face fall
fail finance fit fix focus follow fund gain generate get give go grow halve have help hit hold improve include
increase invest is are was were will would lag lead leave lose lower make match may meet might miss move must need
offer offset open outpace outperform overtake own pay peak plan position present produce protect provide push raise
reach realise realize reduce reflect remain represent require reshape restore return rise run save scale secure see
sell shift should show shrink slow spend split stabilise stabilize stall start stay support sustain take target tie
trail transform trigger triple turn underperform unlock outgrow use vary widen win work yield lift narrow command
act adopt align allocate apply automate benchmark build cap centralise centralize consolidate cut defer deploy
digitise digitize divest double-down eliminate establish exit fund hire integrate launch merge modernise modernize
negotiate outsource partner pilot price prioritise prioritize prune redesign refocus reinvest renegotiate replace
reprice restructure rethink shut simplify standardise standardize stop streamline test upgrade
face shape matter drive lack outweigh hinge rest lie set keep put let
jump surge soar climb slip slide slump plunge tumble dip rebound recover edge outstrip top spike bottom flatten level
plateau cluster cost total average comprise outnumber dominate signal suggest indicate point mean imply contract
decelerate collapse explode balloon fade surpass eclipse rank remain persist concentrate account mark
compound span bracket weigh sit straddle clear
absorb retire buy repurchase cover add accrete dilute carry convert free back stretch burn bridge outrun owe pass hand
distribute trim boost dent squeeze ease tighten loosen halt resume close beat lower overshoot undercut outlast cushion
fuel underpin anchor justify warrant favour favor outweigh exceed deserve cost risk threaten justify limit cap free
unlock lock idle shrink compress expand tilt skew depend rely""".split())

# Verbs that count only as written or with -s/-es (imperative and present tense: "Approve the programme ...",
# "Distributors receive discounts ..."), never as -ed or -ing forms, which are mostly adjectives in topic labels
# ("Operating division trends", "Clearly defined hurdles"). Added 2026-11-20 (forge-kb calibration): 7 of 8 P11
# failures on the frozen eval briefs were sentences the lexicon missed. Words that double as nouns in topic labels
# ("review", "update", "report", "track", "measure", "design", "select", "phase", "guide", "release") are left out
# on purpose.
_VERBS_FINITE = set("""approve endorse submit receive land choose decide agree sign confirm commit assign appoint introduce accept adapt
address ask advance aim attract carry clarify combine complete consider define demonstrate develop emerge engage
ensure evolve extend finish gather grant handle identify implement maintain manage migrate operate outline prepare
prove publish rebuild recommend recruit refine reinforce remove reset resolve retain serve settle solve strengthen
succeed tackle translate unify validate""".split())
_AUX = {"is", "are", "was", "were", "be", "been", "has", "have", "had", "will", "would", "can", "could", "should",
        "must", "may", "might", "does", "do", "did"}


# Everyday verbs: the lists above are business ones, so "Nine of 14 incidents happened in the first month" was sent back as a
# topic label. _EVERYDAY counts as written and with -s; _BY_FORM (as often a noun or an adjective in a label: "leave policy",
# "wait times") only with -s; an -ed form only where it stands as a verb ("crossed the sea", never "fixed costs").
_EVERYDAY = set("""happen occur bounce absorb breathe eat swim fly climb arrive depart hear speak tell say explain describe learn teach
remember forget know believe understand wonder imagine enjoy laugh cry smile sing marry adopt celebrate thank invite gather
join belong bring throw grab pour melt freeze boil evaporate condense dissolve bend grow glow reflect refract rotate attract repel
collide erupt bake fix mend draw wear protect defend escape hide seek discover invent explore migrate evolve inherit
infect heal prevent warn injure hurt kill die survive convert contain include connect follow begin finish continue hurry
enter appear disappear vanish exist seem become let make allow want prefer try practise ask solve prove compare write send
receive borrow lend save choose elect govern invade conquer surrender unite divide destroy propose""".split())
_BY_FORM = set("""separate sleep wake walk travel visit listen wait push pull catch touch reach cross pass spill spin orbit pay love help live
leave return cause need share store lead drink feed trap mix wash clean cook paint dress flood cure dance spread stretch rescue repair
play work open close start end talk trade build attack vote release split call name plant carry use drop lift look watch turn
measure count check answer read hope like welcome waste retire study""".split())
_NOUN_S = {"needs", "causes", "stores", "answers", "checks", "visits", "travels", "returns", "releases", "measures", "attacks", "trades",
           "votes", "shares", "cures", "repairs", "lives", "works", "calls", "names", "plants", "uses", "drops", "lifts", "looks", "turns",
           "counts", "ends", "starts", "plays", "talks", "leaves", "leads", "drinks", "feeds", "traps", "dresses", "floods", "dances", "splits",
           "hopes", "likes", "pays", "catches", "crosses", "passes", "spills", "builds", "studies", "watches", "reads", "waits", "walks"}
_PAST = set("""sat sang swam flew spoke told said taught thought knew understood forgot heard slept woke ate drank wore wrote threw caught
fought sought hid froze broke chose rode shone died fed sent lent dug hung tore swore wept shook stole struck stung strung
swept married""".split())
_ED = re.compile(r"(?i)(?<=\s)([a-z]{2,}ed)(?=\s+(?:the|a|an|in|on|at|to|from|by|with|our|their|his|her|its|my|your|into|over|when|after|before|"
                 r"for|because|as|since|and|but|off|out|up|down|through|across|around|together|away|back|every|each|all|no|more|less|"
                 r"\d[\d,.]*)\b|\s*[.,;:]?\s*$)")
_SUBJECTED = re.compile(r"(?i)^(?:[\w'\u2019-]+\s+){1,6}?(?:separate|need|help|love|share|store|lead|drink|sleep|live|cause|return|feed|trap|leave|"
                        r"play|work|open|use|carry|call|build|cross|wait|walk|look|mix|wash|count|release|split|pull|push|catch|touch|reach|"
                        r"visit|clean|measure|needs|causes|leaves|leads|uses|works|carries|calls|builds|crosses|releases|splits|shares|stores|returns|"
                        r"feeds|traps|counts|looks|turns|starts|ends)\s+(?:the|a|an|our|their|his|her|its|us|them|him|you|people|every|each|all|no|"
                        r"more|less|back|together|away)\b")
# words of other languages that settle it: no English verb list can judge "El mercado crece rapido"
_FOREIGN = {"el", "los", "las", "una", "que", "para", "por", "der", "das", "und", "ist", "les", "des", "est", "une", "dans", "della", "il", "het",
            "een", "og", "och", "ile", "dan", "yang"}


def names_a_topic(title) -> bool:
    """The title is a label ("Regional overview"), not a sentence. Only where it can be told: a title in Arabic, Chinese or
    another language than the verb lists' is taken as written."""
    t = str(title or "").strip()
    words = re.findall(r"[^\W\d_]+", t)
    latin = [w for w in words if re.fullmatch(r"[A-Za-z]+", w)]
    if not words or len(latin) < len(words) or _FOREIGN & {w.lower() for w in words}:   # a letter outside plain English: not this list's to judge
        return False
    return not _has_verb(t)


def _everyday(w: str) -> bool:
    """An everyday verb as written or with -s ("needs" and the other plural nouns are left to _SUBJECTED)."""
    if w in _EVERYDAY or w in _PAST:
        return True
    return w not in _NOUN_S and any(w.endswith(suf) and (w[: -len(suf)] + end in _EVERYDAY or w[: -len(suf)] + end in _BY_FORM)
                                    for suf, end in (("s", ""), ("es", ""), ("ies", "y")))


def _has_verb(title: str) -> bool:
    if any(_everyday(w) for w in re.findall(r"[a-z]+(?:'[a-z]+)?", title.lower())):
        return True
    for m in _ED.finditer(title):
        w = m.group(1).lower()
        if any(w[:-n] + e in _EVERYDAY or w[:-n] + e in _BY_FORM for n, e in ((2, ""), (1, ""), (3, "y"), (3, ""))):
            return True
    if _SUBJECTED.search(title):                           # "Three rules separate people from forklifts"
        return True
    for w in re.findall(r"[A-Za-z']+", title.lower()):
        if w in _AUX or w in _VERBS:
            return True
        if w in _VERBS_FINITE or (w.endswith("s") and (w[:-1] in _VERBS_FINITE or w[:-2] in _VERBS_FINITE
                                                       or w[:-3] + "y" in _VERBS_FINITE)):
            return True
        for suf, cut in (("ies", "y"), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e"), ("ing", ""), ("ing", "e"),
                         ("led", "l"), ("ped", "p"), ("ted", "t"), ("ned", "n"), ("ged", "g"), ("ped", "")):
            if w.endswith(suf) and w[: -len(suf)] + cut in _VERBS:
                return True
    irregular = {"grew", "fell", "rose", "won", "lost", "made", "drove", "led", "took", "gave", "held", "paid", "spent",
                 "sold", "built", "brought", "came", "went", "cut", "hit", "beat", "split", "set", "kept", "left", "met",
                 "drew", "sank", "shrank", "swung", "stood", "began", "became", "outgrew", "overtook", "underwent",
                 "saw", "found", "got", "ran", "spun", "slid", "bore"}
    return any(w in irregular for w in re.findall(r"[a-z]+", title.lower()))


def _rounded(raw: str, unit: str, c: float, d: float) -> bool:
    """A percentage quoted as rounded ("+8% p.a." for 8.4%): it matches when the derived value rounds to it at the
    decimals it shows."""
    if unit not in ("%", "pp"):
        return False
    m = re.search(r"\d(?:[\d,]*)(?:\.(\d+))?", raw)
    dec = len(m.group(1)) if m and m.group(1) else 0
    return abs(d - c) <= 0.5 * 10 ** -dec + 1e-9 and (dec > 0 or c >= 1)


def _years(cats: list, j0: int, j1: int) -> float:
    """Periods between two columns: the years between two year labels (2025 to 2032 is 7), else the columns between.
    The same rule as the CAGR arrow draws with (chartforms._years)."""
    from .chartforms import _years as _y
    return _y(list(cats), j0, j1)


def _periods(cats: list, n: int) -> float:
    return _years(cats, 0, n - 1) if len(cats) == n else float(n - 1)


def _chart_derived(c: dict) -> set:
    """Numbers a chart annotation computes from the chart's data (engines/forge/chartforms.py): each category's
    total across series and each value's share of it, the growth rate between any two points of a series or of the
    totals, and the sum of any run of consecutive values."""
    out: set = set()
    rows = [[v for v in se.get("values") or []] for se in c.get("series") or []]
    rows = [r for r in rows if r and all(isinstance(v, (int, float)) for v in r)]
    cats = c.get("categories") or []
    if len(rows) >= 2 and len({len(r) for r in rows}) == 1:
        tots = [sum(col) for col in zip(*rows)]
        out.update(tots)
        for col, t in zip(zip(*rows), tots):
            if t:
                out.update({v / t * 100 for v in col} | {v / t for v in col})
        for a, b in itertools.permutations(tots, 2):
            out.add(a - b)
            if b:
                out.update({(a - b) / b * 100, a / b})
        rows = rows + [tots]
    for r in rows:
        if len(r) > 40:
            continue
        for i in range(len(r)):
            run = 0.0
            for j in range(i, len(r)):
                run += r[j]
                out.add(run)
                if j > i and r[i] > 0 and r[j] > 0:
                    g = (r[j] / r[i]) ** (1 / _years(cats, i, j)) - 1
                    out.update({g, g * 100})
    return out


def _chart_holds(charts: list, allow_derived: bool, ignore=None) -> tuple[set, set]:
    """(values, kinds): every figure a chart holds or a reader can read off it (its values; with derived, the
    differences, changes, multiples, shares, totals, CAGRs and run sums of its values; the numbers its categories
    name) and what it measures, read from its number formats (pct, amount, multiple, plain)."""
    vals = [v for c in charts for se in c.get("series") or [] for v in se.get("values") or []
            if isinstance(v, (int, float))]
    derived = set(vals)
    if allow_derived:
        for a, b in itertools.permutations(vals, 2):
            derived.add(a - b)
            if b:
                derived.update({(a - b) / b, (a - b) / b * 100, a / b, a / b * 100})
        for c in charts:
            for se in c.get("series") or []:
                sv = [v for v in se.get("values") or [] if isinstance(v, (int, float))]
                tot = sum(sv)
                if len(sv) >= 3:      # totals and shares only for compositions, not 2-bar pairs
                    derived.add(tot)
                if tot and len(sv) >= 3:
                    derived.update({v / tot * 100 for v in sv} | {v / tot for v in sv})
                if len(sv) >= 2 and sv[0] > 0 and sv[-1] > 0:
                    k = _periods(c.get("categories") or [], len(sv))   # years when the columns are
                    cagr = (sv[-1] / sv[0]) ** (1 / k) - 1
                    derived.update({cagr, cagr * 100})
            derived |= _chart_derived(c)       # stack totals, shares, CAGRs and sums over any run
    for c in charts:                           # a figure that names a category ("7.5x" exit multiple) is on
        for cat in c.get("categories") or []:  # the chart: its axis says it
            derived.update(v for _, v, _u in _numbers(str(cat), ignore))
    kinds = set()                              # what the chart measures, read from its number formats
    for c in charts:
        for f in c.get("formats") or []:
            kinds.add("pct" if "%" in f else "amount" if re.search(r"[$€£]|\[\$", f) else
                      "multiple" if re.search(r'"x"|x$', f) else "plain")
    return derived, kinds


# the renderer's labels written from a chart's own data (bar ends, reference lines): "(13.85 EGP)" at the end of a
# negative football-field bar is the chart, not a quote of it (0.0.37 Edita deck)
_CHART_OWN_LABEL = re.compile(r"^ov_(?:RangeLow|RangeHigh|MarkerLabel)\d+$")


def _in_chart_column(s: dict, sh: dict) -> bool:
    """The text sits in a chart's column (above, beside within, or under it), not in a panel of its own beside the
    chart. 0.0.37: a "What the market already prices" panel (market price, 52-week range, broker targets) next to a
    chart of value by method held the Edita deck as a draft."""
    frames = [x for x in s["shapes"] if x.get("role") == "chart" and x.get("w")]
    if not frames or sh.get("x") is None or not sh.get("w"):
        return True
    for f in frames:
        lo, hi = max(f["x"], sh["x"]), min(f["x"] + f["w"], sh["x"] + sh["w"])
        if hi - lo >= 0.5 * sh["w"]:
            return True
    # beside the chart: commentary on it, unless its column opens with a heading of its own (a second exhibit)
    for hd in s["shapes"]:
        if not re.match(r"(?:Tab|Heading)\d+$", str(hd.get("name") or "")) or hd.get("x") is None or not hd.get("w"):
            continue
        lo, hi = max(hd["x"], sh["x"]), min(hd["x"] + hd["w"], sh["x"] + sh["w"])
        if hi - lo >= 0.5 * sh["w"] and hd["y"] <= sh.get("y", 0) and not any(
                max(hd["x"], f["x"]) < min(hd["x"] + hd["w"], f["x"] + f["w"]) for f in frames):
            return False
    return True


_AMOUNT_LABEL = re.compile(r"(?i)(?:[$€£]|\b(?:EGP|USD|EUR|GBP|SAR|AED|per share|value per share|price)\b)")


def _with_unit(s: dict) -> list:
    """The slide's charts, each with the unit its subtitle names when the chart carries no number format ("Value per
    share, EGP"): a 48.3% share of enterprise value in the title is then another measure, not a misquote of a chart
    in EGP. 0.0.37: the Edita deck was held as a draft for it."""
    sub = " ".join(sh["text"] for sh in s["shapes"] if sh.get("text") and "subtitle" in str(sh.get("name") or "").lower())
    out = []
    for c in s["charts"]:
        if not (c.get("formats") or []) and sub and "%" not in sub and _AMOUNT_LABEL.search(sub):
            c = dict(c, formats=['"$"#,##0'])
        out.append(c)
    return out


def know(rules: dict, facts: list) -> dict:
    """`rules` with every figure the facts state, so that the check of a slide's words against its chart can tell a figure of the
    user's file from one that is in neither."""
    said = {float(n.replace(",", "")) for f in facts or [] if isinstance(f, dict) and not f.get("agent_asserted")
            for n in re.findall(r"(?<![\w.])\d[\d,]*(?:\.\d+)?", str(f.get("text") or ""))}
    rules.setdefault("pptx", {}).setdefault("agreement", {})["known"] = sorted(said)
    return rules


def unplotted(charts: list, texts: list, ignore=None, agreement: dict | None = None) -> list[str]:
    """The figures quoted in texts (a slide's title and body) that its charts do not hold (P14): not a value, not a
    figure read off the chart (_chart_holds), and not a quote of another measure (a "+$3.4B" beside a chart of shares is not a
    quote of that chart). charts: [{"series": [{"values"}], "categories", "formats"}] as measure() reads them."""
    return [raw for raw, _v, _u in unplotted_figures(charts, texts, ignore, agreement)]


_BENCH = re.compile(r"(?i)\b(?:market|share|current|last|closing|traded|trading|spot|offer)\s+price\b|\bprice\s+of\b|"
                    r"\btrades?\s+at\b|\bmarket\s+value\b")


def _benchmark(text: str, raw: str) -> bool:
    """The figure is the share or market price the chart is measured against ("above the EGP 21.20 market price"),
    not a value the chart should plot. 0.0.37: the Edita deck's valuation page was held as a draft for quoting the
    market price beside its football field, and the agent then rebuilt 14 of 15 slides to clear it."""
    for m in re.finditer(re.escape(raw), text):
        win = text[max(0, m.start() - 40):m.end() + 40]
        cut = re.split(r"[.;:\n]", win[:m.start() - max(0, m.start() - 40)])[-1] + raw + \
            re.split(r"[.;:\n]", win[m.start() - max(0, m.start() - 40) + len(raw):])[0]
        if _BENCH.search(cut):
            return True
    return False


_RANGE_LOW = re.compile(r"(?i)^(?:low|lower|min|minimum|start|from|offset|base)\b")
_RANGE_SPAN = re.compile(r"(?i)^(?:range|spread|span|width)\b")
_RANGE_HIGH = re.compile(r"(?i)^(?:high|upper|max|maximum|to)\b")


def _ranges(charts: list) -> list[tuple]:
    """The spans a range chart (football field) draws: an invisible "Low" bar with a "Range" bar stacked on it. A
    figure inside a span is on the chart (the base value of EGP 40.78 sits in the 37.85-44.12 DCF bar). 0.0.37: the
    Edita deck was held as a draft for quoting the DCF base value beside the range it brackets."""
    out = []
    for c in charts:
        se = [x for x in c.get("series") or [] if x.get("values")]
        if len(se) != 2 or not _RANGE_LOW.match(se[0].get("name") or ""):
            continue
        stacked = bool(_RANGE_SPAN.match(se[1].get("name") or ""))       # "Low" + "Range": an offset and a width
        if not stacked and not _RANGE_HIGH.match(se[1].get("name") or ""):   # "Low" + "High": the two ends
            continue
        for lo, w in zip(se[0]["values"], se[1]["values"]):
            if isinstance(lo, (int, float)) and isinstance(w, (int, float)):
                hi = lo + w if stacked else w
                if hi >= lo:
                    out.append((lo, hi))
    return out


_MEASURES = ("revenue", "sales", "margin", "ebitda", "ebit", "profit", "income", "earnings", "eps", "price", "cost",
             "capex", "debt", "cash", "volume", "users", "customers", "employees", "headcount", "dividend", "yield",
             "inflation", "rate", "share", "valuation", "multiple", "return", "orders", "units", "assets")


def _measures(text: str) -> set:
    w = set(re.findall(r"[a-z]+", text.lower()))
    return {m for m in _MEASURES if m in w or m + "s" in w}


def _clause(text: str, raw: str) -> str:
    i = text.find(raw)
    if i < 0:
        return text
    a = max(text.rfind(ch, 0, i) for ch in ".;\n/") + 1
    ends = [j for j in (text.find(ch, i + len(raw)) for ch in ".;\n/") if j >= 0]
    return text[a:min(ends) if ends else len(text)]


def _names_other_measure(charts: list, text: str, raw: str) -> bool:
    """The figure's clause names a measure the chart does not plot ("reported revenue grew 32.6%" beside a chart of
    volume growth by segment): context, not a quote of the chart. Only when the chart's own labels name a measure,
    so a chart labelled "Series 1" is still held to its title."""
    lab = " ".join(str(x) for c in charts for x in [*(se.get("name") or "" for se in c.get("series") or []),
                                                     *(c.get("categories") or [])])
    have = _measures(lab)
    said = _measures(_clause(text, raw))
    return bool(have) and bool(said) and not (said & have)


def unplotted_figures(charts: list, texts: list, ignore=None, agreement: dict | None = None) -> list[tuple]:
    """unplotted() as (figure as written, value, unit), so a message can set each beside the chart's own values."""
    A = agreement or {}
    spans = _ranges(charts)
    derived, kinds = _chart_holds(charts, A.get("allow_derived", True), ignore)
    tol = A.get("rel_tolerance", 0.006)

    def other_measure(raw, u):                 # "+$3.4B" beside a chart of revenue shares is not a quote
        k = "pct" if u in ("%", "pp") else "multiple" if u == "x" else \
            "amount" if re.search(r"[$€£]", raw) or u in ("bn", "b", "mm", "m", "k", "million", "billion") \
            else None
        return bool(kinds) and k is not None and k not in kinds and not (k == "amount" and "plain" in kinds)
    def agree(raw, v, u, c, d):                # the small-number leeway (3.45 shown as 3.4) is for the figure as
        if u not in ("%", "pp") and c != v:    # written: "$282.3M" read as 0.2823bn is not "close" to a 0.26
            return c == d or abs(c - d) <= tol * max(abs(c), abs(d))   # ratio of two bars (live run, Dec 2026)
        return _close(c, d, tol) or _rounded(raw, u, c, d)
    allq = [(str(t or ""), q) for t in texts for q in _numbers(str(t or ""), ignore)]
    bench = {q[0] for t, q in allq if _benchmark(t, q[0])}        # the price named once is the price on every line
    other = {q[0] for t, q in allq if _names_other_measure(charts, t, q[0])}
    inside = {q[0] for _, q in allq if any(lo - 1e-9 <= c <= hi + 1e-9 for lo, hi in spans
                                           for c in _candidates(abs(q[1]), q[2]))}
    quoted = [q for _, q in allq if q[0] not in bench | other | inside]
    held = {abs(x) for x in derived}
    known = A.get("known") or ()
    bars = [abs(d) for c in charts for se in c.get("series") or [] for d in se.get("values") or [] if isinstance(d, (int, float)) and d] if known else []

    def stated(raw, v):                        # a figure of the user's own file, said beside a chart of another column: "14,200 homes" beside
        x = abs(v)                             # the scores. Near a bar's value it may still be that bar misread (24 Dec 2026)
        if "amount" in kinds and re.search(r"[$€£]", raw):      # net debt beside bars of revenue: read as one of them, so it goes under
            return False                                        # the chart
        return any(abs(k - x) <= 1e-9 * max(1.0, x) for k in known) and not any(abs(d - x) <= 0.15 * max(d, x) for d in bars)
    return [(raw, v, u) for raw, v, u in quoted if not other_measure(raw, u) and not stated(raw, v)
            and not any(agree(raw, abs(v), u, c, d) for c in _candidates(abs(v), u) for d in held)]


def _shown(v: float, fmt: str) -> str:
    """A chart value as a reader sees it on the chart: a share as a percent, a multiple with its x, else the number."""
    pct = "%" in fmt and abs(v) <= 1.5
    x = v * 100 if pct else v
    txt = f"{x:,.2f}".rstrip("0").rstrip(".")
    return txt + ("%" if "%" in fmt else "x" if re.search(r'"x"|x$', fmt) else "")


def plotted_values(charts: list) -> list[str]:
    """Every value the charts plot, as shown, in the order drawn (each once)."""
    out = []
    for c in charts:
        fmt = (c.get("formats") or [""])[0] or ""
        for se in c.get("series") or []:
            for v in se.get("values") or []:
                if isinstance(v, (int, float)) and _shown(v, fmt) not in out:
                    out.append(_shown(v, fmt))
    return out


def nearest_plotted(charts: list, v: float, u: str) -> str | None:
    """The plotted value closest to a quoted figure, read at every scale the figure may be written in ($6.8M against a
    chart in $M or in $bn), as the chart shows it: the value the text should have quoted, if it meant this chart."""
    best = None
    for c in charts:
        fmt = (c.get("formats") or [""])[0] or ""
        for se in c.get("series") or []:
            for d in se.get("values") or []:
                if not isinstance(d, (int, float)):
                    continue
                for cand in _candidates(abs(v), u):
                    gap = abs(abs(d) - cand) / max(abs(d), cand, 1e-9)
                    if best is None or gap < best[0]:
                        best = (gap, _shown(d, fmt))
    return best[1] if best else None


_CELL_BOX = re.compile(r"(?:Column|Action|Detail|When)(\d+)$")   # text boxes the grids draw one per row or column
_WHEN_HEAD = re.compile("(?i)^(?:owner|timing|owner and timing|" + "|".join(AR_WORDS[k] for k in ("Owner", "Timing", "Owner and timing")) + ")$")


def _key(t) -> str:
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"\*\*", "", str(t or "")).lower())


def _plan_row(label: str, rows: list) -> list | None:
    """The plan's row a drawn row shows, by its first cell (a shortener may have cut the drawn label)."""
    k = _key(label)
    if not k:
        return None
    for r in rows:
        rk = _key(r[0]) if r else ""
        if rk and (rk == k or (len(k) >= 12 and rk.startswith(k[:24])) or (len(rk) >= 12 and k.startswith(rk[:24]))):
            return r
    return None


def plan_cell_gaps(path: str, plan: dict) -> list[dict]:
    """P24 against the plan: a table cell the page leaves blank where the slide's plan (the cells the writer filled,
    recorded by render.plan_cells) has data. The page-only check cannot tell a hole the plan has from a value the
    drawing lost: rows of an "Owner" column went blank while the plan's rows had their text, and a row the
    writer gave as a dict drew empty (Dec 2026). Native tables are read cell by cell (row by its label, column by its
    heading); the next-steps grid by its Detail and When boxes; any grid box drawn empty on a slide whose plan
    fills its row fails too."""
    from pptx import Presentation
    out = []
    if not plan:
        return out
    prs = Presentation(path)
    for n, sl in enumerate(prs.slides, 1):
        tabs = plan.get(str(n)) or []
        if not tabs:
            continue
        gaps = []
        tables = [t for t in tabs if t.get("kind") == "table"]
        boxes = {}
        heads = set()
        for sh in sl.shapes:
            if getattr(sh, "has_table", False) and sh.has_table and tables:
                tb = sh.table
                cells = [[tb.cell(r, c).text.strip() for c in range(len(tb.columns))] for r in range(len(tb.rows))]
                best = None                                # the plan table and the header row this table shows
                for t in tables:
                    cols = [_key(c) for c in t["columns"]]
                    for h in range(min(2, len(cells))):
                        m = sum(1 for c in cells[h] if _key(c) and _key(c) in cols)
                        if m >= min(2, len(cells[h])) and (best is None or m > best[0]):
                            best = (m, t, h, cols)
                if best is None:
                    continue
                _m, t, h, cols = best
                for r in range(h + 1, len(cells)):
                    prow = _plan_row(cells[r][0], t["rows"])
                    if prow is None:
                        continue
                    for c in range(1, len(cells[r])):
                        hk = _key(cells[h][c])
                        j = cols.index(hk) if hk in cols else -1
                        if j >= 0 and j < len(prow) and prow[j] and not cells[r][c]:
                            gaps.append(f"the cell under '{cells[h][c][:30]}' in the row '{cells[r][0][:40]}' is blank "
                                        f"and the plan gives '{prow[j][:40]}'")
            elif sh.has_text_frame:
                boxes[sh.name] = sh.text_frame.text.strip()
                if sh.name.startswith("role_subtitle_Head"):
                    heads.add(sh.text_frame.text.strip())
        for t in (t for t in tabs if t.get("kind") == "steps"):
            for i, row in enumerate(t["rows"][:6]):       # the page draws six steps at most
                if len(row) > 2 and row[2] and any(_WHEN_HEAD.match(x) for x in heads) and not boxes.get(f"When{i + 1}"):
                    gaps.append(f"step {i + 1} ('{row[0][:40]}') has no owner or timing under that column and the "
                                f"plan gives '{row[2][:40]}'")
                if len(row) > 1 and row[1] and heads & {"What it involves", AR_WORDS["What it involves"]} and not boxes.get(f"Detail{i + 1}"):
                    gaps.append(f"step {i + 1} ('{row[0][:40]}') has nothing under 'What it involves' and the plan "
                                f"gives '{row[1][:40]}'")
        rows = [r for t in tabs for r in t.get("rows") or []]
        for name, txt in sorted(boxes.items()):
            m = _CELL_BOX.match(name)
            if m and not txt and int(m.group(1)) <= len(rows) and any(rows[int(m.group(1)) - 1]):
                r_ = rows[int(m.group(1)) - 1]
                gaps.append(f"the box {name} is blank and the plan's row {m.group(1)} gives "
                            f"'{next(x for x in r_ if x)[:40]}'")
        if gaps:
            out.append(F("P24", "plan_cell_blank", f"Slide {n}: {'; '.join(gaps[:3])}"
                         f"{f' (and {len(gaps) - 3} more)' if len(gaps) > 3 else ''}. A table never ships a blank cell "
                         "the plan fills: draw the value, or drop the column and footnote what it held.", slide=n,
                         measured=len(gaps), limit=0, fix_scope="renderer"))
    return out


def _close(a: float, b: float, tol: float) -> bool:
    if a == b:
        return True
    return abs(a - b) <= tol * max(abs(a), abs(b)) or abs(a - b) < 0.051 and max(abs(a), abs(b)) < 10


def _tokens(t: str) -> Counter:
    stop = {"the", "a", "an", "of", "to", "in", "and", "for", "on", "by", "with", "is", "are", "our", "its", "we", "from",
            "at", "as", "that", "this"}
    w = [x for x in re.findall(r"[a-z0-9%]+", t.lower()) if x not in stop]
    return Counter(w + [" ".join(p) for p in zip(w, w[1:])])


def _cos(a: Counter, b: Counter) -> float:
    num = sum(a[k] * b[k] for k in a)
    den = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return num / den if den else 0.0


def _grid(m: dict, R: dict) -> tuple[list[float], tuple[float, float]]:
    """Allowed vertical edges: column edges of the content area, the content area, title box edges and the slide."""
    W, _ = m["slide_size_in"]
    L = R["layout"]
    left, right = L["margin_in"], W - L["margin_in"]
    tmpl = m.get("_template_body")
    cols, gut = L["grid_columns"], L["gutter_in"]
    edges = {0.0, W}
    # the template's body grid, and the renderer's own grid: on a firm master the forge renderer draws on its
    # standard columns while the master's placeholders sit on the firm's (both are grids the deck may use)
    grids = [(tmpl[0], tmpl[1], cols, gut)] if tmpl else [(left, right, cols, gut)]
    if tmpl:
        try:
            from .render import LEFT as _RL, RIGHT as _RR, COLS as _RC, GUT as _RG
            grids.append((_RL, _RR, _RC, _RG))
        except Exception as _e:                            # noqa: BLE001 - the template grid alone
            from meshpool_harness.core.swallowed import swallowed
            swallowed(_e, "forge.validate_pptx.render_grid")
    for lo, hi, cols, gut in grids:
        cw = (hi - lo - gut * (cols - 1)) / cols
        edges.update({lo, hi})
        for i in range(cols):
            a = lo + i * (cw + gut)
            edges.update({a, a + cw})
    if tmpl:
        left, right = tmpl
    for e in m.get("_template_edges", []):
        edges.add(e)
    return sorted(edges), (left, right)


def _template_geometry(path: str, m: dict):
    """Body and title placeholder edges from the slide master: the template's own grid wins over config."""
    from pptx import Presentation
    prs = Presentation(path)
    edges, body = [], None
    for lay in prs.slide_masters[0].slide_layouts:      # every layout placeholder edge is a template grid line
        for ph in lay.placeholders:
            if ph.left is not None:
                edges += [round(ph.left / 914400, 3), round((ph.left + ph.width) / 914400, 3)]
    for ph in prs.slide_masters[0].placeholders:
        if ph.left is None:
            continue
        x0, x1 = ph.left / 914400, (ph.left + ph.width) / 914400
        edges += [round(x0, 3), round(x1, 3)]
        t = ph._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}ph").get("type", "obj")
        if t in ("body", "obj"):
            body = (x0, x1)
    W = prs.slide_width / 914400
    if body and body[1] < 0.8 * W:          # master geometry does not match the slide size: the renderer ignored it
        m["_template_mismatch"] = True
        return
    m["_template_edges"] = edges
    if body:
        m["_template_body"] = body


def _pdf_spans(pdf: str) -> list[tuple[float, list[tuple[str, tuple]]]]:
    """(page width pt, [(text, (x0, top, x1, bottom))]) per page, via pypdfium2 (BSD/Apache; already bundled)."""
    from meshpool_harness import pdfium_lock as PL
    out = []
    with PL.document(pdf) as doc:                   # PDFium under the app-wide lock; pages closed before the doc
        for page in doc:
            w, h = page.get_size()
            tp = page.get_textpage()
            spans, signs = [], None
            for i in range(tp.count_rects()):
                l, b, r, t = tp.get_rect(i)
                said = tp.get_text_bounded(l, b, r, t)
                txt = said.strip()
                if txt and txt != said.strip("\r\n"):    # the space at the end of a broken line hangs out of the box, and no letter does
                    if signs is None:
                        signs = [tp.get_charbox(j) for j in range(tp.count_chars()) if not tp.get_text_range(j, 1).isspace()]
                    mine = [c for c in signs if l <= (c[0] + c[2]) / 2 <= r and b <= (c[1] + c[3]) / 2 <= t]
                    l, r = (min(c[0] for c in mine), max(c[2] for c in mine)) if mine else (l, r)
                if txt:
                    spans.append((txt, (l, h - t, r, h - b)))
            tp.close()
            page.close()
            out.append((w, spans))
    return out


def _within(q: dict, p: dict, share: float) -> bool:
    """q (a shape with area) lies at least `share` inside p."""
    area = q["w"] * q["h"]
    if area <= 0.0025:
        return False
    ix = min(q["x"] + q["w"], p["x"] + p["w"]) - max(q["x"], p["x"])
    iy = min(q["y"] + q["h"], p["y"] + p["h"]) - max(q["y"], p["y"])
    return ix > 0 and iy > 0 and ix * iy >= share * area


def _meet(a: tuple, b: tuple, gap: float = 0.03) -> bool:
    """Two frames (x0, y0, x1, y1) in inches touch, or nearly."""
    return min(a[2], b[2]) - max(a[0], b[0]) > -gap and min(a[3], b[3]) - max(a[1], b[1]) > 0


def _where_powerpoint_puts(own: dict, at: tuple) -> tuple:
    """LibreOffice draws a line that is longer than its box without wrapping over both sides of it. PowerPoint starts it at the box's
    own side."""
    side, ins, wide = own["paras"][0]["algn"], own["insets"], at[2] - at[0]
    x = own["x"] + own["w"] - ins["rIns"] / 914400 - wide if side == "r" else at[0] if side == "ctr" else own["x"] + ins["lIns"] / 914400
    return x, at[1], x + wide, at[3]


def _from_layout(slide, shapes: list) -> list:
    """What the slide shows of its layout and its master besides its own shapes, measured like those (shapes). A placeholder whose fill or edge
    stands in the layout gets "panel": it shows, though the slide says nothing of it."""
    from .measure_pptx import NS, _in, _same_placeholders, _walk

    def shows(els: list, path: str) -> bool:                  # the first that says something of it counts
        for el in els:
            said = next((x.tag.rsplit("}", 1)[-1] for x in el.iterfind(path, NS) if x.tag.endswith(("Fill", "}grpFill"))), None)
            if said or el.find("p:style", NS) is not None:
                return said != "noFill"
        return False
    held = {sh.shape_id: [sh._element, *(x._element for x in _same_placeholders(sh, slide))] for sh in slide.shapes if sh.is_placeholder}
    for s in shapes:
        if s["ph_type"] is not None and s["id"] in held:
            s["panel"] = shows(held[s["id"]], "p:spPr/*") or shows(held[s["id"]], "p:spPr/a:ln/*")
    layout, out = slide.slide_layout, []
    hidden = [x._element.get("showMasterSp") in ("0", "false") for x in (slide, layout)]
    for holder in () if hidden[0] else (layout,) if hidden[1] else (layout, layout.slide_master):
        for sh, _depth, box in _walk(holder.shapes):
            if box and not sh.is_placeholder:
                x, y, w, h = map(_in, box)
                out.append({"x": x, "y": y, "w": w, "h": h, "kind": sh._element.tag.rsplit("}", 1)[-1], "ph_type": None, "text": ""})
    return out


def _stands_free(own: dict, at: tuple, shapes: list, width: float) -> bool:
    """A line of a box without word wrap, which has no fill or edge that shows, may be longer than the box: that is no fault while the
    line is on the slide and meets no other shape. What lies behind the whole line is its ground."""
    if own["filled"] or own["edged"] or own.get("panel") or at[0] < 0 or at[2] > width:
        return False
    for g in shapes:
        if g is own or g["x"] is None or g["kind"] == "grpSp" or (g["ph_type"] is not None and not g["text"] and g["kind"] == "sp"):
            continue
        thin = 0.01 if g["h"] < 0.02 else 0                 # a rule has no height of its own
        box = (g["x"], g["y"] - thin, g["x"] + g["w"], g["y"] + g["h"] + thin)
        if _meet(at, box) and not (box[0] <= at[0] and box[1] <= at[1] and box[2] >= at[2] and box[3] >= at[3]):
            return False
    return True


def _grows_free(own: dict, at: tuple, shapes: list, size: tuple, tol: float) -> bool:
    """Text below the lower edge of a box that has no fill or edge: nobody sees that edge, so it is no fault while the text stays within the
    sides, and no shape and not the slide's margin is met from the edge down to a little under the text."""
    x1, y1 = own["x"] + own["w"], own["y"] + own["h"]
    return (own["kind"] == "sp" and own["x"] - tol <= at[0] and at[2] <= x1 + tol and at[1] >= own["y"] - tol and at[3] <= size[1] - 0.3
            and _stands_free(own, (at[0], min(at[1], y1), at[2], at[3] + 0.06), shapes, size[0]))


def _unavailable(e: BaseException) -> bool:
    """No LibreOffice to run (not installed, or a system copy Meshpool does not use): the rule did not run."""
    from meshpool_harness.office_runtime import is_unavailable
    return is_unavailable(e)


def _why(e: BaseException) -> str:
    """Why LibreOffice did not draw a file, in a few plain words (the error's own text, cut short)."""
    if _unavailable(e):
        try:
            from meshpool_harness.office_runtime import unavailable_reason
            return unavailable_reason() or "LibreOffice is not available"
        except Exception:  # noqa: BLE001
            return "LibreOffice is not available"
    t = " ".join(str(e).split())
    return (t[:160] + "...") if len(t) > 160 else (t or type(e).__name__)


def _unchecked(f: dict, what: str, why: str) -> dict:
    """A not_run failure that was meant to run and could not: it goes to the agent's "Not checked" list and to the line
    under the reply (checks.not_checked), never only into a status code."""
    f["unchecked"] = {"what": what, "why": why}
    return f


def unchecked_list(failures: list) -> list:
    """[(what, why)] of the checks that could not run, each once."""
    out = []
    for f in failures or []:
        u = f.get("unchecked") if f.get("status") == "not_run" else None
        if isinstance(u, dict) and (u.get("what"), u.get("why")) not in out:
            out.append((u.get("what"), u.get("why")))
    return out


def _render_check(path: str, m: dict, R: dict, failures: list, stats: dict):
    """P1: render with LibreOffice; every rendered text span must sit inside some text box on its slide."""
    master_text, prs_ = "", None
    try:                                              # a deck on the company's own master: the master's and layout's
        from .master_check import is_strict_deck      # own words (the confidentiality tag...) belong to the template
        from .common import open_pptx
        prs_ = open_pptx(path)
        strict_ = is_strict_deck(path)
        for mm in prs_.slide_masters:
            for holder in [mm] + list(mm.slide_layouts):
                if strict_:
                    master_text += "".join(t.text or "" for t in holder._element.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}t"))
                    continue
                for sh in holder.shapes:                  # a firm master's artwork text (its tag) on any deck
                    if not sh.is_placeholder and sh.has_text_frame:
                        master_text += sh.text_frame.text or ""
        master_text = re.sub(r"\s+", "", master_text)
    except Exception:  # noqa: BLE001
        master_text = ""
    with tempfile.TemporaryDirectory() as td:
        try:
            pdf = soffice_convert(path, "pdf", td, R["render"]["timeout_s"])
        except Exception as e:
            # LibreOffice did not draw the deck (not installed, did not start, timed out): the render check could not
            # run. That is not a fault found in the deck, and it is not a pass either: it is reported as not checked,
            # with the reason, to the agent and under the reply (0.0.23: LibreOffice failing on a Mac read as "ignore it")
            failures.append(_unchecked(F("P1", "render", "Not checked: LibreOffice could not draw the slides, so how "
                                         f"they look when drawn was not checked ({_why(e)}).", fix_scope="renderer",
                                         status="not_run"), "how the slides look when drawn", _why(e)))
            return
        try:
            pages = _pdf_spans(str(pdf))
        except ImportError:
            failures.append(_unchecked(F("P1", "render_geometry", "Not checked: pypdfium2 is not installed, so the "
                                         "drawn slides were not measured.", fix_scope="renderer", status="not_run"),
                                       "how the slides look when drawn", "pypdfium2 is not installed"))
            return
        except Exception as e:  # noqa: BLE001 - a PDF the reader chokes on is a check not run, never a failed build
            failures.append(_unchecked(F("P1", "render_geometry", "Not checked: the drawn slides could not be read "
                                         f"back to measure them ({_why(e)}).", fix_scope="renderer", status="not_run"),
                                       "how the slides look when drawn", _why(e)))
            return
        stats["rendered_pages"] = len(pages)
        if len(pages) != len(m["slides"]):
            failures.append(F("P1", "render_pages", f"LibreOffice rendered {len(pages)} pages for "
                              f"{len(m['slides'])} slides.", fix_scope="renderer"))
        tol = R["render"]["box_tolerance_in"]
        W, H = m["slide_size_in"]
        for (pw, spans), s, slide in zip(pages, m["slides"], prs_.slides if prs_ else itertools.repeat(None)):
            k = W / pw
            around = s["shapes"] + (_from_layout(slide, s["shapes"]) if slide is not None else [])
            texts = [sh for sh in s["shapes"] if sh["x"] is not None and sh["text"]]
            frames = [sh for sh in s["shapes"] if sh["x"] is not None and sh["role"] in ("chart", "table")]
            norm = lambda t: re.sub(r"\s+", "", t)
            outside, collide, off, loose, grown = [], [], [], [], []
            boxes, tspans = [], []
            for text, (x0, y0, x1, y1) in spans:
                bx0, by0, bx1, by1 = x0 * k, y0 * k, x1 * k, y1 * k
                if bx1 > W + 0.02 or by1 > H + 0.02 or bx0 < -0.02 or by0 < -0.02:
                    off.append(text[:30])
                key = norm(text)[:14]
                if master_text and key and key in master_text:
                    continue
                cx_, cy_ = (bx0 + bx1) / 2, (by0 + by1) / 2
                in_table = any(f["role"] == "table" and f["x"] - tol <= cx_ <= f["x"] + f["w"] + tol and
                               f["y"] - tol <= cy_ <= f["y"] + f["h"] + tol for f in frames)
                in_chart = any(f["role"] == "chart" and f["x"] - tol <= cx_ <= f["x"] + f["w"] + tol and
                               f["y"] - tol <= cy_ <= f["y"] + f["h"] + tol for f in frames)
                if in_table:
                    # words of a text box that stands on the table: they were taken for the table's own, and a line printed
                    # over its last row was not seen (26 Dec 2026). The drawn page gives such lines back joined.
                    pieces = [norm(t) for t in text.splitlines() if norm(t)]
                    other = [t for t in pieces if len(t) >= 5 and not any(t in norm(f["text"] or "").replace("|", "") for f in frames)
                             and any(t[:14] in norm(sh["text"]) and sh["role"] != "table" and sh["y"] - tol <= cy_ <= sh["y"] + sh["h"] + tol
                                     and sh["x"] - tol <= cx_ <= sh["x"] + sh["w"] + tol for sh in texts)]
                    if other and len(pieces) > 1 and len(other) < len(pieces):
                        collide.append(f"'{other[0][:20]}' x table '{next(t for t in pieces if t not in other)[:20]}'")
                    (boxes if other else tspans).append((bx0, by0, bx1, by1, text))
                    continue
                if in_chart:
                    continue                          # chart labels are laid out by their frame
                owners = [sh for sh in texts if len(key) >= 8 and key in norm(sh["text"])]
                if not owners:                       # short spans, chart labels: must sit inside some text box or frame
                    inside = any(f["x"] - tol <= (bx0 + bx1) / 2 <= f["x"] + f["w"] + tol and
                                 f["y"] - tol <= (by0 + by1) / 2 <= f["y"] + f["h"] + tol for f in frames + texts)
                    if not inside:                   # the last word of a text that has grown by a line: each box right above it that says it
                        at = (bx0, by0, bx1, by1)
                        whose = [sh for sh in texts if key and key in norm(sh["text"]) and sh["x"] - tol <= bx0 and bx1 <= sh["x"] + sh["w"] + tol and sh["y"] <= by0]
                        whose = [sh for sh in whose if sh["y"] + sh["h"] > max(x["y"] + x["h"] for x in whose) - 0.5]
                        if whose and all(_grows_free(sh, at, around, (W, H), tol) for sh in whose):
                            grown.append((text[:30], at, whose))
                        else:
                            outside.append(text[:30])
                    boxes.append((bx0, by0, bx1, by1, text))
                    continue
                inside_own = [sh for sh in owners if sh["x"] - tol <= bx0 and bx1 <= sh["x"] + sh["w"] + tol
                              and sh["y"] - tol <= by0 and by1 <= sh["y"] + sh["h"] + tol]
                own = min(owners, key=lambda sh: abs(sh["x"] - bx0) + abs(sh["y"] - by0))
                if not inside_own and (by1 > own["y"] + own["h"] + tol or by0 < own["y"] - tol or
                                       bx1 > own["x"] + own["w"] + tol):
                    label = f"{text[:30]} ({own['name']})"
                    at = (bx0, by0, bx1, by1)
                    places = [at, _where_powerpoint_puts(own, at)] if own.get("wrap") == "none" else []         # a table has no such word
                    if places and by0 >= own["y"] - tol and by1 <= own["y"] + own["h"] + tol and all(_stands_free(own, p, around, W) for p in places):
                        loose.append((label, places))
                    elif _grows_free(own, at, around, (W, H), tol):
                        grown.append((label, at, [own]))
                    else:
                        outside.append(label)
                boxes.append((bx0, by0, bx1, by1, text))
            drawn = [(x0 * k, y0 * k, x1 * k, y1 * k) for _text, (x0, y0, x1, y1) in spans]
            outside += [label for label, places in loose if any(_meet(at, b) for at in places for b in drawn if b != places[0])]
            theirs = [((x0 * k, y0 * k, x1 * k, y1 * k), norm(t)[:14]) for t, (x0, y0, x1, y1) in spans]          # the master's words too
            outside += [label for label, at, whose in grown if any(_meet(at, b) and not any(t in norm(sh["text"]) for sh in whose) for b, t in theirs)]
            for f in frames:                          # a table must render inside its own frame
                if f["role"] != "table":
                    continue
                def holds(sh, t):
                    return any(norm(p)[:14] in norm(sh["text"] or "").replace("|", "") for p in t[4].splitlines() if norm(p))
                # what stands in the frame of another table is a row of that one, unless the words are found in this one only
                mine = [t for t in tspans if f["x"] - tol <= (t[0] + t[2]) / 2 <= f["x"] + f["w"] + tol and t[1] >= f["y"] - tol
                        and not any(g is not f and g["role"] == "table" and g["x"] - tol <= (t[0] + t[2]) / 2 <= g["x"] + g["w"] + tol
                                    and g["y"] - tol <= (t[1] + t[3]) / 2 <= g["y"] + g["h"] + tol
                                    and (holds(g, t) or not holds(f, t)) for g in frames)]
                if mine and max(t[3] for t in mine) > f["y"] + f["h"] + tol:
                    outside.append(f"table rows run {max(t[3] for t in mine) - f['y'] - f['h']:.2f}in past the table frame")
            for a in boxes:                           # and table text must not collide with any other text
                for b in tspans:
                    ix = min(a[2], b[2]) - max(a[0], b[0])
                    iy = min(a[3], b[3]) - max(a[1], b[1])
                    if ix > 0.03 and iy > 0.04:
                        collide.append(f"'{a[4][:20]}' x table '{b[4][:20]}'")
            def one_text(a, b):
                """Two runs of one Arabic text: its letters come back from the drawn page in pieces whose frames cross, and a
                sound deck was built a second time for it (24 December 2026). Text of two boxes is still measured."""
                if not (ARABIC.search(a[4]) or ARABIC.search(b[4])):
                    return False
                if not (re.search(r"\w", a[4]) and re.search(r"\w", b[4])):      # the "/" of a unit comes back as a piece of its own
                    return True
                held = [[i for i, sh in enumerate(texts) if sh["x"] <= (t[0] + t[2]) / 2 <= sh["x"] + sh["w"]
                         and sh["y"] <= (t[1] + t[3]) / 2 <= sh["y"] + sh["h"]] for t in (a, b)]
                return len(held[0]) == 1 and held[0] == held[1]
            for i in range(len(boxes)):
                a = boxes[i]
                for b in boxes[i + 1:]:
                    ix = min(a[2], b[2]) - max(a[0], b[0])
                    iy = min(a[3], b[3]) - max(a[1], b[1])
                    if ix > 0.03 and iy > 0.04 and not one_text(a, b):
                        collide.append(f"'{a[4][:20]}' x '{b[4][:20]}'")
            if outside:
                failures.append(F("P1", "render_outside_box",
                                  f"Slide {s['n']}: after rendering, text runs past its box: {'; '.join(outside[:3])}. "
                                  "Cut words in that box.", slide=s["n"], measured=len(outside)))
            if collide:
                failures.append(F("P1", "render_collision", f"Slide {s['n']}: rendered text overlaps other text: "
                                  f"{'; '.join(collide[:3])}.", slide=s["n"], measured=len(collide), fix_scope="renderer"))
            if off:
                failures.append(F("P1", "render_off_slide", f"Slide {s['n']}: text renders off the slide: "
                                  f"{'; '.join(off[:3])}.", slide=s["n"], measured=len(off)))
        try:                                             # "Undergroun / d": a word broken inside (the owner's deck passed)
            from pptx import Presentation
            from .render_text_check import broken_words
            split: dict = {}
            for n_, w_ in broken_words(Presentation(path), pdf):
                split.setdefault(n_, []).append(w_)
            for n_, ws_ in split.items():
                failures.append(F("P1", "render_broken_word", f"Slide {n_}: {'; '.join(repr(w_) for w_ in ws_[:3])} breaks inside the "
                                  "word when drawn. Widen its box or set it smaller.", slide=n_, measured=len(ws_), fix_scope="renderer"))
        except Exception as e:  # noqa: BLE001 - said, never a pass
            failures.append(_unchecked(F("P1", "render_broken_word", "Not checked: whether a word breaks when drawn "
                                         f"({type(e).__name__}).", fix_scope="renderer", status="not_run", severity="info"),
                                       "words broken when drawn", type(e).__name__))
        _dead_space(str(pdf), m, R, failures, stats)
        _drawn_page(str(pdf), m, master_text, failures, stats)


_PILL = ("ov_CagrLabel", "ov_DeltaLabel", "ov_LevelLabel", "ov_TargetLabel", "ov_StackTotal")


def _drawn_page(pdf: str, m: dict, master_text: str, failures: list, stats: dict):
    """P1 on what is drawn (render_qa.py): other drawing through text, a line through a label, text that hardly
    stands out, text cut at the slide or its frame, labels inside a chart that overlap. Measured on the rendered page,
    so it covers the chart text and the declared overlays the box checks skip. Never breaks validation."""
    from . import render_qa
    try:
        frames = [[(sh["x"], sh["y"], sh["w"], sh["h"], sh["role"]) for sh in s["shapes"]
                   if sh["x"] is not None and sh["role"] in ("chart", "table")] for s in m["slides"]]
        pills = {render_qa.label_key(sh["text"]) for s in m["slides"] for sh in s["shapes"]
                 if sh["text"] and sh["name"].startswith(_PILL)} | {""}
        pills |= {render_qa.label_key(w) for s in m["slides"] for sh in s["shapes"]     # an Arabic label is drawn word by word
                  if sh["text"] and sh["name"].startswith(_PILL) and ARABIC.search(sh["text"]) for w in sh["text"].split()}
        found = render_qa.analyse(pdf, frames, m["slide_size_in"][0], master_text, pills)
    except Exception as e:  # noqa: BLE001 - a check that could not run is said, never a pass
        failures.append(_unchecked(F("P1", "render_pixels", "Not checked: the drawn pages could not be measured for "
                                     f"overlaps ({type(e).__name__}).", fix_scope="renderer", status="not_run",
                                     severity="info"), "overlaps on the drawn slides", type(e).__name__))
        return
    for f in found:
        failures.append(F("P1", f["check"], f["message"] + " Move the label or the line so they do not touch, or "
                          "change the label position.", slide=f["slide"], measured=f["count"], fix_scope="renderer"))
    cut = _cut_text(m)
    for n, items in cut.items():
        failures.append(F("P1", "render_text_cut", f"Slide {n}: text is cut off or ends mid-sentence: "
                          + "; ".join(f"'{i}'" for i in items[:3]) + ". Give it room, or shorten it to a whole sentence.",
                          slide=n, measured=len(items), fix_scope="renderer"))
    stats["drawn_findings"] = len(found) + len(cut)


# "goes out only when it comes in." is a whole sentence: a preposition counts before a semicolon only, where the engine cuts (26 Dec 2026)
_DANGLING = re.compile(r"\b(?:(?:the|a|an|than|as|between|and|or)\s*[;:.]|(?:to|of|in|on|for|with|by|at|from)\s*;)|(?:\u2026|\.\.\.)\s*$|\w(?:\u2026|\.\.\.)")


def _cut_text(m: dict) -> dict[int, list[str]]:
    """Text a person can see was cut: an ellipsis after a word, or a clause ending on a bare preposition or article
    ("The process runs January to;"). Footers, sources and footnotes are not looked at."""
    out: dict[int, list[str]] = {}
    for s in m["slides"]:
        for sh in s["shapes"]:
            if not sh["text"] or sh["role"] in ("footer",) or re.match(r"(?:Source|Footnotes|SourceRule|Firm)", sh["name"]):
                continue
            for line in re.split(r"[\n\r\v]+", sh["text"]):
                hit = _DANGLING.search(line)
                if hit and len(line) > 12:
                    out.setdefault(s["n"], []).append(line.strip()[-60:])
                    break
    return out


def _proportions(path: str, R: dict, failures: list):
    """P20, from the file: thin content must not be disguised. Table rows are not stretched far past their text, and
    bars and columns are not slabs."""
    from pptx import Presentation
    from pptx.util import Emu
    from .common import font_file, wrap_lines
    Wd = R["whitespace"]
    f, _ = font_file("Arial", False, False, (("Arial", "Liberation Sans"),))
    prs = Presentation(path)
    for n, sl in enumerate(prs.slides, 1):
        for sh in sl.shapes:
            if sh.has_table:
                tbl = sh.table
                cw = [Emu(c.width).inches for c in tbl.columns]
                airy = 0
                for r_i, row in enumerate(tbl.rows):
                    if r_i == 0:
                        continue
                    need = 0.0
                    for ci, cell in enumerate(row.cells):
                        txt = cell.text_frame.text
                        sz = next((r.font.size.pt for p in cell.text_frame.paragraphs for r in p.runs if r.font.size), 12)
                        lines = wrap_lines(txt, max(0.3, cw[ci] - 0.12), sz, f, 0.97) if txt.strip() else 1
                        need = max(need, lines * sz * 1.15 / 72 + 0.045)
                    if Emu(row.height).inches > need + Wd["max_row_air_in"]:
                        airy += 1
                if airy:
                    failures.append(F("P20", "stretched_rows", f"Slide {n}, {sh.name}: {airy} table rows are stretched "
                                      f"more than {Wd['max_row_air_in']}in past their text. A short table needs a "
                                      "different composition (beside its argument), not taller rows.", slide=n,
                                      shape=sh.name, fix_scope="renderer"))
            if sh.name.startswith("ov_Panel") and sh.has_text_frame and sh.text_frame.text.strip():
                tf = sh.text_frame                         # the so-what panel fills the body; its text must too
                iw = Emu(sh.width).inches - Emu(tf.margin_left or 0).inches - Emu(tf.margin_right or 0).inches
                ih = Emu(sh.height).inches - Emu(tf.margin_top or 0).inches - Emu(tf.margin_bottom or 0).inches
                need = 0.0
                for p in tf.paragraphs:
                    if not p.text.strip():
                        continue
                    sz = 12.0                              # substance measured at body size: grown type is not
                    need += wrap_lines(p.text, max(0.3, iw - 0.25), sz, f, 0.97) * sz * 1.2 / 72 + 0.06  # content
                if ih > 1.2 and need < Wd.get("min_panel_fill", 0.2) * ih:
                    failures.append(F("P20", "dead_space", f"Slide {n}, {sh.name}: the takeaway panel is "
                                      f"{need / ih:.0%} text; the slide is thin. Add the evidence it is missing (a "
                                      "breakdown, a comparison, the implication) or merge it with its neighbour.",
                                      slide=n, shape=sh.name, measured=round(need / ih, 2)))
            if sh.has_chart:
                ch = sh.chart
                try:
                    ncat = len(ch.plots[0].categories)
                    ctype = str(ch.chart_type)
                except Exception:
                    continue
                if not ncat:
                    continue
                horiz = "BAR" in ctype
                if not (horiz or "COLUMN" in ctype):
                    continue
                gap = ch.plots[0].gap_width if ch.plots[0].gap_width is not None else 150
                nser = len(list(ch.plots[0].series)) if "CLUSTERED" in ctype else 1
                dim = (Emu(sh.height).inches if horiz else Emu(sh.width).inches) * 0.85
                thick = dim / ncat / (1 + gap / 100) / max(1, nser)
                limit = Wd["max_bar_in"] if horiz else Wd["max_column_in"]
                if thick > limit:
                    failures.append(F("P20", "oversized_bars", f"Slide {n}, {sh.name}: {'bars' if horiz else 'columns'} "
                                      f"about {thick:.1f}in thick (limit {limit}in) read as slabs. Size the chart to its "
                                      "data.", slide=n, shape=sh.name, fix_scope="renderer", measured=round(thick, 2),
                                      limit=limit))


def _dead_space(pdf_path: str, m: dict, R: dict, failures: list, stats: dict):
    """P20: no large empty block in a content slide's body (measured on the render)."""
    from meshpool_harness import pdfium_lock as PL
    with PL.LOCK:                                   # PDFium is not thread-safe: the app-wide lock
        doc = PL.checkout(pdf_path)
        try:
            _dead_space_doc(doc, m, R, failures, stats)
        finally:
            PL.checkin(doc)


def _dead_space_doc(doc, m: dict, R: dict, failures: list, stats: dict):
    from .whitespace import bottom_blank, page_empty, where
    Wd = R["whitespace"]
    W, H = m["slide_size_in"]
    worst, thin = [], []
    exempt = set(Wd["exempt_archetypes"])
    for i, s in enumerate(m["slides"]):
        if i >= len(doc) or s.get("archetype") in exempt or s["n"] in stats.get("inferred_divider_slides", []):
            continue
        if not s.get("archetype") and _looks_divider(s):
            continue
        charts = [(sh["x"], sh["y"], sh["w"], sh["h"]) for sh in s["shapes"] if sh["role"] == "chart" and sh["x"] is not None]
        pg = doc[i]                                 # one page object per slide, closed before the document
        e = page_empty(pg, W, H, Wd["body_top"], Wd["body_bottom"], filled=charts)
        worst.append(round(e["share"], 2))
        limit = (Wd.get("max_empty_share_by_density") or {}).get(s.get("density"), Wd["max_empty_share"])
        if e["share"] > limit:
            failures.append(F("P20", "dead_space", f"Slide {s['n']}: {e['share']:.0%} of the body is one empty block "
                              f"({e['w_in']:.1f} x {e['h_in']:.1f} in, {where(e, W, H)}). Fill it with substance the "
                              "slide is missing (more evidence, a breakdown, a comparison, the implication), or merge "
                              "this slide with its neighbour. Never pad with filler.", slide=s["n"],
                              measured=round(e["share"], 2), limit=limit))
        # lopsided: one column of the body stops near its top while the column beside it runs to the foot: a lone
        # takeaway over an empty third of the slide beside a full-height diagram (p3 battery; 17% of the body, under
        # the dead-space limit, because the block is narrow)
        lop = Wd.get("max_column_blank")
        if lop and s.get("archetype"):
            from .whitespace import strip_ends
            ends = strip_ends(pg, W, H, Wd.get("body_top_in", 1.55), Wd.get("foot_rule_in", 7.02) - 0.45)
            if min(ends) <= 0.15 and max(ends) >= lop and max(ends) < 1.0:
                k = ends.index(max(ends))
                failures.append(F("P20", "lopsided", f"Slide {s['n']}: the {('left', 'middle', 'right')[k]} third of "
                                  f"the body is blank under its first {1 - max(ends):.0%} while the column beside it "
                                  "runs to the foot. Put the short part under the exhibit or let the exhibit take the "
                                  "width.", slide=s["n"], measured=round(max(ends), 2), limit=lop))
        # thin: the composition ends well above the body's foot (a band of white under it, not a block in it)
        thin_lim = (Wd.get("max_bottom_share_by_density") or {}).get(s.get("density"), Wd.get("max_bottom_share"))
        if thin_lim and s.get("archetype") and s.get("archetype") not in set(Wd.get("bottom_exempt") or []):
            names = {sh.get("name") for sh in s["shapes"]}
            panel = next((sh for sh in s["shapes"] if sh.get("name") == "ov_ArgumentPanel" and sh.get("x")), None)
            b = bottom_blank(pg, W, H, Wd.get("body_top_in", 1.55), Wd.get("foot_rule_in", 7.02),
                             notes="Footnotes" in names, right_in=(panel["x"] - 0.05) if panel else None)
            thin.append(round(float(b["share"]), 2))
            if b["share"] > thin_lim:
                failures.append(F("P20", "thin", f"Slide {s['n']}: the content ends {b['blank_in']:.1f}in above the "
                                  f"foot of the body ({b['share']:.0%} of it blank at the bottom): the slide is thin. "
                                  "Add a real part from evidence the deck has not used (a chart, a stats row, an "
                                  "implication callout), or merge this slide with its neighbour. Never pad.",
                                  slide=s["n"], measured=round(float(b["share"]), 2), limit=thin_lim))
        pg.close()
    stats["empty_share_by_slide"] = worst
    stats["bottom_blank_by_slide"] = thin


def _opens_cleanly(path, failures):
    """P0: the file opens in Office without a repair prompt (schema + cross-part checks, ooxml_check.py)."""
    try:
        r = ooxml_check(path)
    except Locked:
        raise
    except Exception as e:  # a file we cannot even unzip
        failures.append(F("P0", "package", f"Not a readable Office package: {e}", fix_scope="renderer"))
        return
    for pr in r["problems"][:20]:
        failures.append(F("P0", pr["check"], f"{pr['part']}: {pr['detail']}. Office would offer to repair "
                          "this file.", fix_scope="renderer"))
    if r["schema_validation"] == "not_run":
        failures.append(F("P0", "schema", "The file's format rules were not checked; the check that it opens and "
                          "reads correctly did run.", status="not_run",
                          severity="info", fix_scope="renderer"))


def slide_density(s: dict, R: dict, override: str | None = None) -> str:
    """The density mode a slide is checked against: the caller's override, else the slide's own tag
    ("density:present" in its name), else the rules' default ("read": today's dense caps)."""
    D = R["density"]
    if override:
        return override
    m = re.search(D.get("mode_regex") or r"density:([a-z]+)", s.get("name") or "")
    mode = m.group(1) if m else None
    return mode if mode in (D.get("modes") or {}) or mode == "read" else D.get("default_mode", "read")


def density_caps(R: dict, mode: str) -> dict:
    """P10 caps for a density mode: the base (read) caps with the mode's keys merged over them."""
    from .common import _merge
    D = R["density"]
    over = (D.get("modes") or {}).get(mode)
    return _merge(D, over) if over else D


def body_cap(D: dict, s: dict, key: str = "by_archetype", base: str = "max_body_words"):
    """A slide's P10 cap: its archetype's, and for a library layout standing in for a native slide ("as:<archetype>"
    in its tag) the larger of the two: the same words in a template are not denser than in the native slide (0.0.33)."""
    by = D.get(key) or {}
    cap = by.get(s.get("archetype"), D[base])
    if s.get("stands_for"):
        cap = max(cap, by.get(s["stands_for"], D[base]))
    return cap


def _statement_slide(s: dict) -> bool:
    """The executive summary drawn as a statement panel: its title is the panel's large statement (many short lines,
    its own size and margin), by design."""
    return any(str(sh.get("name", "")) == "ov_StatementPanel" for sh in s.get("shapes") or [])


def validate(path: str, rules: dict | None = None, brief: dict | None = None, provenance: dict | None = None,
             storyline: dict | None = None, render: bool | None = None, density: str | None = None,
             follow: dict | None = None, any_maker: bool = False) -> dict:
    """any_maker (own_layout.not_engine_made): a deck the slides engine did not draw is held to what is wrong whoever drew it (own_layout.WRONG), never
    to the engine's own house style. density: check every slide against this mode's P10 caps and P20 threshold ("present", "balanced", "read");
    by default each slide's own density tag decides."""
    rules = rules or load_rules()
    R = rules["pptx"]
    failures: list[dict] = []
    _opens_cleanly(path, failures)
    try:
        m = measure(path, rules)
    except Exception as e:  # the package is too broken to read: report P0 and stop
        opens = not any(f.get("rule") == "P0" and f.get("status", "fail") == "fail" for f in failures)
        # a checker that cannot measure a file that opens is the checker's limit, never "the file is broken"
        # (Daniel, 0.0.18: "the deck checker and my reader could not parse it", and the deck was fine)
        failures.append(F("P0", "package", (f"The checker could not measure this deck ({type(e).__name__}: {e}). "
                          "The file itself opens and reads correctly: this is a limit of the checker, not a damaged "
                          "file. Do not tell the user the file is broken.") if opens else
                          f"python-pptx cannot read the deck ({type(e).__name__}: {e}).",
                          status="not_run" if opens else "fail", fix_scope="renderer"))
        status = {r: "not_run" for r in RULES}                # nothing else could be evaluated
        status["P0"] = "not_run" if opens else "fail"         # a file that opens was not measured, not failed
        if opens:                                             # said as not checked, never left out of the line
            _unchecked(failures[-1], "the deck's design rules", "the checker could not read the deck")
            try:
                from meshpool_harness import checks
                checks.not_checked("deck_rules", "the deck's design rules", "the checker could not read the deck",
                                   os.path.basename(str(path)))
            except Exception:  # noqa: BLE001, S110 - the recorder never changes a validation
                pass
        return {"file": str(path), "sha256": None, "rules": status, "failures": failures,
                "stats": {}, "evidence": [], "measurement": {}}
    try:
        _template_geometry(path, m)
    except Exception as _swx:
        swallowed(_swx, "forge.validate_pptx.validate")
    stats = dict(m["summary"])
    W, H = m["slide_size_in"]
    slides = m["slides"]
    theme_faces = {m["theme"]["major"], m["theme"]["minor"]} - {None}
    allowed_faces = theme_faces | set(R["fonts"]["allowlist"])
    title_exempt_arch = set(R["titles"]["exempt_archetypes"])
    exempt_layout = re.compile(R["titles"]["exempt_layouts"])
    ignore = re.compile(R["provenance"]["ignore_numbers"])
    prov = (provenance or {}).get("slides", {})
    supplied = set((provenance or {}).get("supplied_images", []))

    # ---------------- P1 render
    if render is None:
        render = R["render"]["enabled"]
    for s in slides:
        s["density"] = slide_density(s, R, density)
    if render:
        try:
            _render_check(path, m, R, failures, stats)
        except Exception as e:  # noqa: BLE001
            # Any other fault in the render step (a broken PDF, a page the measuring code did not expect) stopped the
            # whole build after the deck was drawn (0.0.32 audit, S6). The deck ships without this check, and the
            # reply's "Not checked" line says so.
            failures.append(_unchecked(F("P1", "render", "Not checked: the render check stopped on an error, so how "
                                         f"the slides look when drawn was not checked ({_why(e)}).",
                                         fix_scope="renderer", status="not_run"),
                                       "how the slides look when drawn", _why(e)))
    else:
        failures.append(F("P1", "render", "Render check skipped (--no-render).", fix_scope="renderer", status="not_run"))
    try:
        _proportions(path, R, failures)
    except Exception as e:  # never let a proportion check break validation
        failures.append(F("P20", "proportions", f"Proportion check could not run: {e}", status="not_run",
                          severity="info", fix_scope="renderer"))

    for s in slides:
        n = s["n"]
        texts = [sh for sh in s["shapes"] if sh["text"]]
        is_title_exempt = (s["archetype"] in title_exempt_arch) or bool(exempt_layout.search(s["layout"] or ""))
        if not s["archetype"] and not is_title_exempt and _looks_divider(s):
            is_title_exempt = True          # undeclared cover/divider in a third-party deck: inferred, reported in stats
            stats.setdefault("inferred_divider_slides", []).append(n)

        # ---------------- P2 charts
        for sh in s["shapes"]:
            if sh["role"] == "picture" and re.search(R["charts"]["picture_name_hints"], f"{sh['name']} {sh['descr']}"):
                failures.append(F("P2", "chart_as_picture", f"Slide {n}, {sh['name']}: a picture stands in for a chart. "
                                  "Supply the chart data so it renders as a native chart.", slide=n, shape=sh["name"]))
        for c in s["charts"]:
            emb = c["embedded"]
            if not emb or not emb.get("blob"):
                failures.append(F("P2", "chart_no_workbook", f"Slide {n}, {c['shape']}: chart has no embedded data "
                                  "workbook.", slide=n, shape=c["shape"], fix_scope="renderer"))
                continue
            _chart_refs(n, c, failures)
            rng = next((se for se in c["series"] if str(se.get("name")) == "Range"), None)
            if rng is not None and any(str(se.get("name")) == "Low" for se in c["series"]) and \
                    not any(v for v in rng["values"] if isinstance(v, (int, float))):
                failures.append(F("P14", "football_field_empty", f"Slide {n}, {c['shape']}: the football field bars are "
                                  "empty (every range is zero, so no bar is drawn). Give each method a low and a high "
                                  "that differ.", slide=n, shape=c["shape"], fix_scope="renderer"))
        lows = {sh["name"].rsplit("RangeLow", 1)[1]: sh["text"].strip() for sh in s["shapes"]
                if "RangeLow" in sh["name"] and sh["text"]}
        twice = [k for k, v in lows.items() if any("RangeHigh" in sh["name"] and sh["name"].endswith("RangeHigh" + k)
                                                    and sh["text"].strip() == v for sh in s["shapes"])]
        if twice:
            failures.append(F("P14", "football_field_labels_twice", f"Slide {n}: the football field prints the same figure "
                              f"as both the low and the high label for {len(twice)} method(s); each figure should show "
                              "once.", slide=n, fix_scope="renderer"))

        # ---------------- P3 tables
        for sh in s["shapes"]:
            if sh["role"] == "picture" and re.search(R["tables"]["picture_name_hints"], f"{sh['name']} {sh['descr']}") \
                    and sh["name"] not in supplied:
                failures.append(F("P3", "table_as_picture", f"Slide {n}, {sh['name']}: a picture stands in for a table. "
                                  "Supply rows and columns so it renders as a native table.", slide=n, shape=sh["name"]))
        if any(sh["role"] == "picture" for sh in s["shapes"]):
            failures.append(F("P3", "image_text_ocr", f"Slide {n}: images were not OCR-checked for embedded text "
                              "(no OCR engine configured).", slide=n, fix_scope="renderer", status="not_run",
                              severity="info"))

        # ---------------- P5 overflow and minimum sizes
        for sh in texts:
            ov = sh.get("overflow") or {}
            scale = sh.get("font_scale", 1.0)
            if ov.get("overflow_lines"):
                size = min(p["size"] for p in sh["paras"]) * scale
                words = len(sh["text"].split())
                keep = max(1, int(words * ov["avail_in"] / ov["need_in"]) - 1) if ov["need_in"] else words
                failures.append(F("P5", "text_overflow", f"Slide {n}, {sh['name']}: text overflows by "
                                  f"{ov['overflow_lines']} line{'s' if ov['overflow_lines'] > 1 else ''} at {size:g}pt; "
                                  f"cut to {keep} words.", slide=n, shape=sh["name"], measured=words, limit=keep))
            if ov.get("grows_to_in") and ov["grows_to_in"] > H - 0.05:
                failures.append(F("P5", "autogrow_off_slide", f"Slide {n}, {sh['name']}: the box grows past the slide "
                                  f"bottom ({ov['grows_to_in']:.2f}in of {H:.2f}in); cut the text.", slide=n,
                                  shape=sh["name"]))
            tf = R["text_fit"]
            body_floor = tf.get("min_dense_pt", tf["min_body_pt"]) if s["archetype"] in tf.get("dense_archetypes", []) \
                else tf["min_body_pt"]
            floor = {"title": tf["min_title_pt"], "title_inferred": tf["min_title_pt"], "footnote": tf["min_footnote_pt"],
                     "footer": tf["min_footnote_pt"]}.get(sh["role"], body_floor)
            small = [p["size"] * scale for p in sh["paras"] if p["size"] * scale < floor - 0.01]
            if small:
                failures.append(F("P5", "font_below_minimum", f"Slide {n}, {sh['name']}: text is {min(small):g}pt, below "
                                  f"the {floor}pt minimum for {sh['role']} text; cut words so it fits at full size.",
                                  slide=n, shape=sh["name"], measured=min(small), limit=floor))

        # ---------------- P6 colours
        from .meaning import FIXED                         # green, amber and red of a status: the same in every palette
        known = {e.upper() for e in R["colors"]["srgb_exceptions"]} | FIXED
        bad = [v for v in s["srgb_values"] if v.upper() not in known]
        if R["colors"]["check_charts"]:
            bad += [v for c in s["charts"] for v in c["srgb_values"] if v.upper() not in known]
        if bad:
            failures.append(F("P6", "hardcoded_color", f"Slide {n}: {len(bad)} hardcoded colours "
                              f"({', '.join(sorted(set(bad))[:5])}); use theme colour slots.", slide=n,
                              measured=len(bad), limit=0, fix_scope="renderer"))

        # ---------------- P7 master usage and grid snap
        if not is_title_exempt or not re.search(R["layout"]["title_exempt_layouts"], s["layout"] or ""):
            tph = [sh for sh in s["shapes"] if sh["role"] == "title" and sh["ph_type"] is not None]
            if not tph:
                failures.append(F("P7", "no_title_placeholder", f"Slide {n}: no filled title placeholder (layout "
                                  f"'{s['layout']}').", slide=n, fix_scope="renderer"))
        edges, (cl, cr) = _grid(m, R)
        tol = R["layout"]["snap_tolerance_in"]
        on_grid = lambda v: min(abs(v - e) for e in edges) <= tol                        # noqa: E731
        shapes = s["shapes"]
        if any(str(c.get("name") or "").startswith("rtl:mirrored") for c in shapes):    # a page turned for Arabic: measured as it was laid out
            shapes = [c if c["x"] is None or c["w"] is None else dict(c, x=m["slide_size_in"][0] - c["x"] - c["w"]) for c in shapes]
        cards = [c for c in shapes if c.get("filled") and not (c.get("text") or "").strip() and c["x"] is not None
                 and c["w"] and on_grid(c["x"]) and on_grid(c["x"] + c["w"])]          # filled, text-free, on grid

        def in_card(sh, v, left):
            """v is a padded edge inside a card on the grid (a card's content sits up to 0.3in in from its edge)."""
            for c in cards:
                if c is sh or not (c["x"] - tol <= sh["x"] and sh["x"] + sh["w"] <= c["x"] + c["w"] + tol
                                   and c["y"] - tol <= sh["y"] <= c["y"] + c["h"]):
                    continue
                if (left and 0 <= v - c["x"] <= 0.3 + tol) or (not left and 0 <= c["x"] + c["w"] - v <= 0.3 + tol):
                    return True
            return False

        def by_icon(sh):
            """Words that stand beside an icon or a number which is on the grid itself: a step and its mark."""
            return any(str(c["name"]).startswith(("ov_Icon", "role_numeral_")) and c["x"] is not None and on_grid(c["x"]) and -tol <= sh["x"] - c["x"] - c["w"] <= 0.25
                       and c["y"] < sh["y"] + sh["h"] and sh["y"] < c["y"] + c["h"] for c in shapes)
        for sh in shapes:
            if sh["depth"] or sh["x"] is None or sh["role"] in ("footer", "line") or \
                    sh["name"].startswith(R["layout"]["overlap_declare_prefix"]):
                continue                      # declared overlays (labels, icons, callouts) sit where the data puts them
            if sh["ph_type"] is not None and not sh.get("own_xfrm"):
                continue                      # geometry inherited from the layout: on the template by definition
            off = []
            if "left" in R["layout"]["edge_check"] and not on_grid(sh["x"]) and not in_card(sh, sh["x"], True) and not by_icon(sh):
                off.append(f"left {sh['x']:.2f}in")
            if "right" in R["layout"]["edge_check"] and not on_grid(sh["x"] + sh["w"]) and \
                    not in_card(sh, sh["x"] + sh["w"], False):
                off.append(f"right {sh['x'] + sh['w']:.2f}in")
            if off:
                failures.append(F("P7", "off_grid", f"Slide {n}, {sh['name']}: edge off the grid ({', '.join(off)}).",
                                  slide=n, shape=sh["name"], fix_scope="renderer"))

        # ---------------- P8 spacing and overlaps
        if len(s["left_edges"]) > R["layout"]["grid_columns"]:
            failures.append(F("P8", "left_edges", f"Slide {n}: {len(s['left_edges'])} distinct left edges, more than "
                              f"{R['layout']['grid_columns']} grid columns.", slide=n, fix_scope="renderer"))
        top = [sh for sh in s["shapes"] if sh["depth"] == 0 and sh["x"] is not None]
        for sh in top:
            if sh["role"] in ("footer",) or (sh["x"] <= 0.01 and sh["w"] >= W - 0.02) or \
                    sh["name"].startswith(R["layout"]["overlap_declare_prefix"]) or sh["x"] + sh["w"] >= W - 0.01:
                continue           # full-bleed bands and declared overlays (labels, callouts) are allowed
            if sh["x"] < cl - tol or sh["x"] + sh["w"] > cr + tol:
                if sh["role"] not in ("picture",) and not (sh["x"] <= 0.01 or sh["x"] + sh["w"] >= W - 0.01):
                    failures.append(F("P8", "outside_margin", f"Slide {n}, {sh['name']}: outside the safe margins.",
                                      slide=n, shape=sh["name"], fix_scope="renderer"))
        mn = R["layout"]["overlap_min_in"]
        for a, b in itertools.combinations(top, 2):
            if a["name"].startswith(R["layout"]["overlap_declare_prefix"]) or b["name"].startswith(R["layout"]["overlap_declare_prefix"]):
                continue
            ox = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
            oy = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
            if ox <= mn or oy <= mn:
                continue
            if R["layout"]["allow_panel_containment"]:
                def contains(p, q):
                    return (not p["text"] and p["x"] <= q["x"] + 0.01 and p["y"] <= q["y"] + 0.01 and
                            p["x"] + p["w"] >= q["x"] + q["w"] - 0.01 and p["y"] + p["h"] >= q["y"] + q["h"] - 0.01)
                if contains(a, b) or contains(b, a):
                    continue
            failures.append(F("P8", "overlap", f"Slide {n}: {a['name']} overlaps {b['name']} "
                              f"({ox:.2f}in x {oy:.2f}in) without a declared overlay.", slide=n,
                              shape=f"{a['name']} x {b['name']}", fix_scope="renderer"))

        # ---------------- P9 icons and decoration
        if not R.get("images", {}).get("allow_pictures", True) and s.get("pictures"):
            failures.append(F("P9", "pictures", f"Slide {n}: {s['pictures']} picture(s); this deck allows no images. "
                              "Draw icons and logos as native vector shapes, charts as native charts and text as "
                              "text.", slide=n, measured=s["pictures"], limit=0, fix_scope="renderer"))
        icons = s["icons"]
        icap = (R["icons"].get("max_per_slide_by_archetype") or {}).get(s["archetype"], R["icons"]["max_per_slide"])
        if len(icons) > icap:
            failures.append(F("P9", "too_many_icons", f"Slide {n}: {len(icons)} icons; keep at most "
                              f"{icap}, only where they carry meaning.", slide=n, measured=len(icons), limit=icap))
        for ic in icons:
            if ic["set"] not in R["icons"]["allowed_sets"]:
                failures.append(F("P9", "icon_set", f"Slide {n}, {ic['shape']}: icon is not from the approved set "
                                  f"({', '.join(R['icons']['allowed_sets'])}).", slide=n, shape=ic["shape"],
                                  fix_scope="renderer"))
        if R["icons"]["forbid_gradients"] and s["gradients"]:
            failures.append(F("P9", "gradient", f"Slide {n}: {s['gradients']} gradient fills; use flat theme colours.",
                              slide=n, fix_scope="renderer"))
        if R["icons"]["forbid_decorative_lines"] and s["decorative_lines"]:
            failures.append(F("P9", "decorative_line", f"Slide {n}: {s['decorative_lines']} unconnected lines; remove "
                              "decorative lines.", slide=n, fix_scope="renderer"))
        if R["icons"]["forbid_emoji"] and s["emoji"]:
            failures.append(F("P9", "emoji", f"Slide {n}: remove {s['emoji']} emoji from the text.", slide=n))

        # ---------------- P21 language lint (banned phrases, em dashes, exclamation marks, shouting)
        L = R.get("language") or {}
        if L:
            ban = [b for b in L.get("banned_phrases") or [] if b]
            ban_re = re.compile(r"(?i)(?<![\w-])(" + "|".join(b[3:] if b.startswith("re:") else re.escape(b)
                                                              for b in ban) + r")(?![\w-])") if ban else None
            for sh in texts:
                t = sh["text"]
                found = sorted({m.group(1).lower() for m in ban_re.finditer(t)}) if ban_re else []
                if found:
                    banned = '", "'.join(found)
                    failures.append(F("P21", "banned_phrase", f"Slide {n}, {sh['name']}: \"{banned}\" "
                                      "reads as machine-written; say it plainly.", slide=n, shape=sh["name"]))
                if L.get("forbid_em_dash", True) and "\u2014" in t:
                    failures.append(F("P21", "em_dash", f"Slide {n}, {sh['name']}: em dash; use a comma, colon or "
                                      "two sentences.", slide=n, shape=sh["name"]))
                if L.get("forbid_exclamation", True) and re.search(r"!(\s|$)", t):
                    failures.append(F("P21", "exclamation", f"Slide {n}, {sh['name']}: exclamation mark; state it "
                                      "plainly.", slide=n, shape=sh["name"]))
                caps = int(L.get("max_caps_words", 2))
                if re.search(r"(?:\b[A-Z]{6,}\b[\s,]+){" + str(caps) + r"}\b[A-Z]{6,}\b", t):
                    failures.append(F("P21", "all_caps", f"Slide {n}, {sh['name']}: words in capitals for emphasis; "
                                      "use sentence case.", slide=n, shape=sh["name"]))

        # ---------------- P10 density (caps per density mode: the slide's "density:<mode>" tag, or the call's)
        D = density_caps(R, slide_density(s, R, density))
        cap = body_cap(D, s)
        if s["body_words"] > cap:
            failures.append(F("P10", "body_words", f"Slide {n}: {s['body_words']} words of body text; cut to "
                              f"{cap} and move detail to the notes or appendix.", slide=n,
                              measured=s["body_words"], limit=cap))
        bcap = body_cap(D, s, "bullets_by_archetype", "max_bullets")
        if s["bullets"] > bcap:
            failures.append(F("P10", "bullets", f"Slide {n}: {s['bullets']} bullets; keep {bcap} or fewer.",
                              slide=n, measured=s["bullets"], limit=bcap))
        if s["bullet_levels"] > D["max_bullet_levels"]:
            failures.append(F("P10", "bullet_levels", f"Slide {n}: {s['bullet_levels']} bullet levels; flatten to "
                              f"{D['max_bullet_levels']}.", slide=n, measured=s["bullet_levels"],
                              limit=D["max_bullet_levels"]))

        # ---------------- P11 action titles
        T = R["titles"]
        if not is_title_exempt:
            t = s["title"]
            tsh = next((sh for sh in s["shapes"] if sh["role"] in ("title", "title_inferred")), None)
            if not t:
                failures.append(F("P11", "no_title", f"Slide {n}: no title. Write a one-sentence takeaway title.", slide=n))
            else:
                if s["title_words"] > T["max_words"]:
                    failures.append(F("P11", "title_words", f"Slide {n}: title has {s['title_words']} words; cut to "
                                      f"{T['max_words']}.", slide=n, measured=s["title_words"], limit=T["max_words"]))
                if T["require_verb"] and names_a_topic(t):
                    failures.append(F("P11", "title_no_verb", f"Slide {n}: title \"{t[:80]}\" is a topic label. "
                                      "Rewrite it as a sentence that states the takeaway, with a verb.", slide=n))
                if tsh and (tsh.get("overflow") or {}).get("lines", 0) > T["max_lines"] and not _statement_slide(s):
                    failures.append(F("P11", "title_lines", f"Slide {n}: title runs to {tsh['overflow']['lines']} lines; "
                                      f"keep it to {T['max_lines']}.", slide=n, measured=tsh["overflow"]["lines"],
                                      limit=T["max_lines"]))

        # ---------------- P13 provenance and source line
        P = R["provenance"]
        sourced = {str(e.get("text")).strip() for e in prov.get(str(n), []) if e.get("prov")}
        sourced_vals = []
        for e in prov.get(str(n), []):
            for _, v, u in _numbers(str(e.get("text", "")), ignore):
                sourced_vals += _candidates(v, u)
        nums = []
        for sh in s["shapes"]:
            if sh["role"] in ("footer", "footnote") or not sh["text"]:
                continue
            nums += _numbers(sh["text"], ignore)
        unsourced = [raw for raw, v, u in nums if raw not in sourced and not any(
            _close(c, sv, 1e-9) for c in _candidates(v, u) for sv in sourced_vals)]
        if nums and provenance is None:
            failures.append(F("P13", "no_provenance", f"Slide {n}: {len(nums)} numbers and no provenance map; every "
                              "number must trace to a source.", slide=n, status="not_run", severity="error"))
        elif unsourced:
            failures.append(F("P13", "unsourced_number", f"Slide {n}: numbers without a source: "
                              f"{', '.join(unsourced[:6])}. Cite a provenance ID or replace with a gap marker.",
                              slide=n, measured=len(unsourced), limit=0))
        gaps = sum(sh["text"].count(P["gap_marker"]) for sh in s["shapes"] if sh["text"])
        if gaps:
            failures.append(F("P13", "gap_marker", f"Slide {n}: {gaps} blocked number(s) shown as gap markers; supply "
                              "a sourced value.", slide=n, measured=gaps))
        is_data = bool(s["charts"] or s["tables"] or nums)
        if P["require_source_line"] and is_data and not is_title_exempt and not (brief or {}).get("no_source_lines"):
            sl = s["source_line"]
            if not sl["present"]:
                failures.append(F("P13", "no_source_line", f"Slide {n}: data slide without a source line. Add "
                                  "'Source: ...' naming where the numbers come from.", slide=n))
            elif sl["y"] is not None and sl["y"] < H * P["source_band_top_frac"]:
                failures.append(F("P13", "source_position", f"Slide {n}: the source line is not at the bottom of the "
                                  "slide.", slide=n, fix_scope="renderer"))

        # ---------------- P14 text agrees with chart (pages computed from a model are traced cell by cell instead)
        if s["charts"] and "computed:1" not in (s.get("name") or ""):
            quoted = [sh["text"] for sh in s["shapes"]
                      if sh["role"] in ("title", "title_inferred", "body", "subtitle") and sh["text"]
                      and (sh["role"] in ("title", "title_inferred") or _in_chart_column(s, sh))
                      and not _CHART_OWN_LABEL.match(str(sh.get("name") or ""))]
            mismatch = unplotted_figures(_with_unit(s), quoted, ignore, R["agreement"])
            if mismatch:
                # each figure beside the chart value nearest to it, and what the chart plots: "Slide 5: 25M" alone did
                # not say the chart counted companies (15, 13, 10) while the text quoted funding (live run, Dec 2026)
                said = "; ".join(f"{raw} (nearest chart value {nearest_plotted(s['charts'], v, u)})"
                                 for raw, v, u in mismatch[:5])
                vals = plotted_values(s["charts"])
                failures.append(F("P14", "text_chart_mismatch", f"Slide {n}: the text quotes figures the chart does "
                                  f"not plot: {said}. The chart plots {', '.join(vals[:8])}"
                                  f"{' and more' if len(vals) > 8 else ''}. Quote the chart's values, rounded as shown; "
                                  "a figure the chart does not plot moves to a footnote or to a slide without a chart, "
                                  "or is dropped.", slide=n, measured=len(mismatch), limit=0))

        # ---------------- P20 aligned feet: blocks side by side share their top and bottom edges (house style).
        # A panel that stops short of the table or chart beside it leaves a block of white under it.
        un = _unaligned_feet(s, n)
        if un:
            failures.append(un)

        # ---------------- P17 editability
        if s["max_group_depth"] > R["editability"]["max_group_depth"]:
            failures.append(F("P17", "group_depth", f"Slide {n}: groups nested {s['max_group_depth']} levels deep; "
                              f"flatten to {R['editability']['max_group_depth']}.", slide=n, fix_scope="renderer"))
        for lk in s["locks"]:
            bad_l = [x for x in lk["locks"] if x in R["editability"]["forbidden_locks"]]
            if bad_l:
                failures.append(F("P17", "locked", f"Slide {n}, {lk['shape']}: locked ({', '.join(bad_l)}).", slide=n,
                                  shape=lk["shape"], fix_scope="renderer"))

        boxes = [sh for sh in s["shapes"] if sh["depth"] == 0 and sh["x"] is not None]
        for tb in boxes:                                 # text laid over a box instead of written into it
            if not tb["text"].strip() or tb["filled"] or tb["role"] in ("title", "footer", "footnote", "table", "chart"):
                continue
            for bx in boxes:
                if bx is tb or not bx["filled"] or bx["text"].strip() or bx["role"] in ("picture", "icon", "chart"):
                    continue
                if bx["w"] * bx["h"] > 0.6 * W * H:          # a full-slide background is not a text container
                    continue
                ix = min(tb["x"] + tb["w"], bx["x"] + bx["w"]) - max(tb["x"], bx["x"])
                iy = min(tb["y"] + tb["h"], bx["y"] + bx["h"]) - max(tb["y"], bx["y"])
                if ix > 0 and iy > 0 and ix * iy >= R["editability"]["text_in_shape_overlap"] * tb["w"] * tb["h"]:
                    if any(o is not bx and o is not tb and _within(o, bx, R["editability"]["text_in_shape_overlap"])
                           for o in boxes if o["role"] != "line"):
                        continue                         # a card holding several elements, not one text's shape
                    failures.append(F("P17", "text_over_shape", f"Slide {n}: '{tb['name']}' is a text box laid over "
                                      f"'{bx['name']}'. Write the text into the shape itself so it moves and edits "
                                      "with it.", slide=n, shape=tb["name"], fix_scope="renderer"))
                    break

        # ---------------- P18 accessibility
        for sh in s["shapes"]:
            if sh["role"] in ("picture", "icon", "chart") and (not sh["descr"].strip() or re.search(
                    r"(?i)^[\w ./-]+\.(png|jpe?g|gif|svg|emf|wmf|bmp|tiff?)$", sh["descr"].strip())):
                failures.append(F("P18", "alt_text", f"Slide {n}, {sh['name']}: no alt text. Describe what it shows "
                                  "in one sentence.", slide=n, shape=sh["name"]))
            if sh["role"] == "icon" and sh["descr"].startswith(R["icons"]["tag_prefix"]) and sh["descr"].count(":") < 3:
                pass  # icon tag alone is a set label, not a description; covered when the renderer adds ":<meaning>"
        ordered = [sh for sh in s["shapes"] if sh["depth"] == 0 and sh["text"] and sh["role"] not in ("footer", "footnote")]
        first_title = next((i for i, sh in enumerate(ordered) if sh["role"] in ("title", "title_inferred")), None)
        inv = 0
        if first_title not in (None, 0):
            inv += 1
        for a, b in itertools.combinations(ordered, 2):
            if a["x"] is None or b["x"] is None:
                continue
            h_overlap = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]) > 0.1
            if h_overlap and b["y"] + b["h"] <= a["y"] - 0.05:
                inv += 1
        if inv > R["accessibility"]["max_reading_order_inversions"]:
            failures.append(F("P18", "reading_order", f"Slide {n}: {inv} reading-order inversions (title must come "
                              "first, then top to bottom).", slide=n, measured=inv, fix_scope="renderer"))

    if m.get("_template_mismatch"):
        failures.append(F("P7", "master_ignored", "The slide master's placeholders do not match the slide size; slides "
                          "are drawn outside the template's layouts.", fix_scope="renderer"))

    # ---------------- P4 fonts (deck level)
    faces = {f for f in m["typefaces"] if f}
    off = sorted(faces - allowed_faces) if allowed_faces else []
    if off:
        failures.append(F("P4", "font_not_allowed", f"Fonts outside the theme/allowlist: {', '.join(off)}.",
                          fix_scope="renderer"))
    if len(faces) > R["fonts"]["max_families"]:
        failures.append(F("P4", "font_families", f"{len(faces)} font families ({', '.join(sorted(faces))}); use at most "
                          f"{R['fonts']['max_families']}.", fix_scope="renderer", measured=len(faces),
                          limit=R["fonts"]["max_families"]))
    # sizes per role are counted per density mode: a forge slide tagged "density:<mode>" (or the call's override) is
    # held to that mode's cap; untagged slides (reference / hand-made decks) share the base cap
    tag_re = re.compile(R["density"].get("mode_regex") or r"density:([a-z]+)")
    by_mode: dict = {}
    for s in slides:
        mode = s["density"] if (density or tag_re.search(s.get("name") or "")) else None
        for role, c in (s.get("font_sizes") or {}).items():
            by_mode.setdefault(mode, {}).setdefault(role, set()).update(c)
    mode_caps = R["fonts"].get("max_sizes_per_role_by_density") or {}
    for mode, roles in by_mode.items():
        for role, sizes in roles.items():
            cap = (mode_caps.get(mode) or {}).get(role, R["fonts"]["max_sizes_per_role"])
            if len(sizes) > cap:
                hist = [str(z) for z in sorted(sizes)]
                where = f" on {mode}-density slides" if mode else ""
                failures.append(F("P4", "font_sizes", f"{role} text uses {len(hist)} sizes{where} ({', '.join(hist)}pt); "
                                  f"use at most {cap}.", fix_scope="renderer", measured=len(hist), limit=cap))
    if R["fonts"]["require_embedding"] and not m["embedded_fonts"]:
        failures.append(F("P4", "fonts_not_embedded", "Fonts are not embedded.", fix_scope="template"))

    # ---------------- P12 storyline
    S = R["storyline"]
    content = [s for s in slides if s["title"] and s["archetype"] not in title_exempt_arch
               and not exempt_layout.search(s["layout"] or "")]
    if S["require_outline_node"]:
        nodes = {nd["id"] for nd in (storyline or {}).get("nodes", [])}
        for s in content:
            if not s["node"]:
                failures.append(F("P12", "no_outline_node", f"Slide {s['n']}: not mapped to an outline node.",
                                  slide=s["n"], fix_scope="renderer"))
            elif nodes and s["node"] not in nodes:
                failures.append(F("P12", "unknown_node", f"Slide {s['n']}: node {s['node']} is not in the approved "
                                  "outline.", slide=s["n"]))
    for a, b in itertools.combinations(content, 2):
        sim = _cos(_tokens(a["title"]), _tokens(b["title"]))
        if sim > S["max_title_similarity"]:
            failures.append(F("P12", "repeated_point", f"Slides {a['n']} and {b['n']} make the same point (title "
                              f"similarity {sim:.2f}). Merge them or sharpen the second title.", slide=b["n"],
                              measured=round(sim, 2), limit=S["max_title_similarity"]))

    # 0.0.33 e2e: a revision rebuilt a slide that repeated another's figures row for row (10,000 / 3,500 / 200 / 100
    # years on slides 5 and 7) under a different title; three or more of the same figures on two slides is one point
    def _figs(s_):
        if s_.get("archetype") in ("executive_summary", "agenda", "cover", "end") or \
                re.search(r"(?i)summary|agenda|takeaway", str(s_.get("layout") or "")):
            return set()                                   # a summary restates the deck's figures on purpose
        return {re.sub(r"\s+", " ", m_.group(0)).strip().lower() for sh in s_.get("shapes") or [] if sh.get("role") != "title"
                for m_ in re.finditer(r"\d[\d,.]*\s*(%|years?|days?|months?|x\b|bn|billion|million|m\b)?",
                                      str(sh.get("text") or "")) if len(m_.group(0).strip()) >= 3}
    figs_ = {s_["n"]: _figs(s_) for s_ in content}
    for a, b in itertools.combinations(content, 2):
        same = figs_[a["n"]] & figs_[b["n"]]
        if len(same) >= 4 and len(same) >= 0.6 * min(len(figs_[a["n"]]), len(figs_[b["n"]])):
            # four or more shared figures, most of one slide: a valuation slide repeating price, value and WACC is not
            failures.append(F("P12", "repeated_figures", f"Slides {a['n']} and {b['n']} show the same figures "
                              f"({', '.join(sorted(same)[:4])}). Keep them on one slide and give the other its own "
                              "point.", slide=b["n"], measured=len(same), limit=2))

    # ---------------- P15 archetypes
    A = R["archetypes"]
    run, prev = 0, None
    for s in slides:
        if not s["archetype"]:
            failures.append(F("P15", "no_archetype", f"Slide {s['n']}: no declared archetype.", slide=s["n"],
                              fix_scope="renderer"))
        run = run + 1 if s["archetype"] and s["archetype"] == prev else 1
        prev = s["archetype"]
        if s["archetype"] and run > A["max_consecutive_same"]:
            failures.append(F("P15", "archetype_repeat", f"Slide {s['n']}: archetype '{s['archetype']}' used {run} times "
                              "in a row; pick the archetype that best proves this title.", slide=s["n"]))

    # ---------------- P15 looks: two slides in a row never look alike (house style: rows of text across the page
    # next to rows of text, or a chart with a column beside it next to another one)
    content = [s for s in slides if s["archetype"] not in ("cover", "section_divider", "agenda", "end")]
    for a_, b_ in zip(content, content[1:]):
        la, lb = _look(a_), _look(b_)
        if la and la == lb and b_["n"] == a_["n"] + 1:
            what = {"rows": "rows of text across the page", "chart_side": "a chart with a column of text beside it",
                    "chart_band": "a chart across the page with a row of cards under it"}[la]
            failures.append(F("P15", "same_look", f"Slide {b_['n']}: looks like slide {a_['n']} ({what}). Show one of "
                              "them another way: a chart, big numbers, cards, a process or a 2x2.", slide=b_["n"]))

    # ---------------- P16 slide count
    want = (brief or {}).get("slide_count")
    app_re = re.compile(R["slide_count"]["appendix_section_regex"])
    appendix_ids = {i for sec in m["sections"] if app_re.search(sec["name"] or "") for i in sec["slide_ids"]}
    main = [s for s in slides if s["slide_id"] not in appendix_ids]
    stats["main_slides"] = len(main)
    if want is None:
        failures.append(F("P16", "slide_count", "No brief slide count supplied; count not checked.", status="not_run",
                          severity="info"))
    elif len(main) != want:
        failures.append(F("P16", "slide_count", f"The main section has {len(main)} slides; the brief asks for {want}. "
                          "Move backup material to the appendix section.", measured=len(main), limit=want))
    B = R["bookends"]
    if (brief or {}).get("opening") and slides and not ({slides[0].get("archetype"), slides[0].get("stands_for")} & set(B["opening_archetypes"])):
        failures.append(F("P16", "opening_slide", "The brief asks for an opening (title) slide and slide 1 is not one. "
                          "Add a cover slide first: title, subtitle, date.", slide=1))
    if (brief or {}).get("closing") and slides and not ({slides[-1].get("archetype"), slides[-1].get("stands_for")} & set(B["closing_archetypes"])):
        failures.append(F("P16", "closing_slide", "The brief asks for a closing slide and the last slide is not one. "
                          "End with a 'closing' slide: the next steps (action, detail, owner/timing) or the close the "
                          "brief names.", slide=len(slides)))

    # ---------------- P19 cross-slide consistency
    K = R["consistency"]
    body_slides = [s for s in content if s.get("consistency") and s["n"] not in stats.get("inferred_divider_slides", [])
                   and not _statement_slide(s)]          # a statement-panel summary has its own title frame
    if len(body_slides) >= K["min_slides"]:
        tol = K["geometry_tol_in"]

        def spread(key, idx=None):
            vals = [(s["n"], s["consistency"][key] if idx is None else s["consistency"][key][idx])
                    for s in body_slides if s["consistency"].get(key) is not None]
            if len(vals) < 2:
                return None, []
            mode = Counter(round(v, 2) for _, v in vals).most_common(1)[0][0]
            return mode, [n for n, v in vals if abs(v - mode) > tol]
        for i, name in enumerate(("left edge",)):      # top, width and height vary with subtitle and archetype
            mode, odd = spread("title_box", i)
            if odd:
                failures.append(F("P19", "title_position", f"Title {name} differs from the deck's {mode:.2f}in on slides "
                                  f"{', '.join(map(str, odd[:8]))}. Every title sits in the same place.",
                                  slide=odd[0], measured=len(odd), limit=0, fix_scope="renderer"))
        sizes = Counter(s["consistency"]["title_size"] for s in body_slides if s["consistency"]["title_size"])
        if len(sizes) > K["title_sizes_max"]:
            mode = sizes.most_common(1)[0][0]
            odd = [s["n"] for s in body_slides if s["consistency"]["title_size"] not in (None, mode)]
            failures.append(F("P19", "title_size", f"Titles use {len(sizes)} sizes ({', '.join(f'{x:g}' for x in sizes)}pt); "
                              f"slides {', '.join(map(str, odd[:8]))} differ from {mode:g}pt. Shorten those titles "
                              "instead of shrinking them.", slide=odd[0] if odd else None, measured=len(sizes),
                              limit=K["title_sizes_max"]))
        tfaces = {s["consistency"]["title_face"] for s in body_slides if s["consistency"]["title_face"]}
        if len(tfaces) > K["title_faces_max"]:
            failures.append(F("P19", "title_face", f"Titles use {len(tfaces)} typefaces ({', '.join(sorted(tfaces))}).",
                              fix_scope="renderer", measured=len(tfaces), limit=K["title_faces_max"]))
        bfaces = {f for s in body_slides for f in s["consistency"]["body_faces"]}
        if m["theme"].get("major") and m["theme"].get("major") != m["theme"].get("minor"):
            bfaces -= {m["theme"]["major"]}       # the theme's heading face on numerals and leads is the pairing the
            # deck asked for (Georgia headings, Segoe UI body), not a second body face (Daniel, 0.0.19)
        if len(bfaces) > K["body_faces_max"]:
            failures.append(F("P19", "body_face", f"Body text uses {len(bfaces)} typefaces ({', '.join(sorted(bfaces))}).",
                              fix_scope="renderer", measured=len(bfaces), limit=K["body_faces_max"]))
        mode, odd = spread("content_left")
        if odd:
            failures.append(F("P19", "content_margin", f"Content starts at a different left margin from the deck's "
                              f"{mode:.2f}in on slides {', '.join(map(str, odd[:8]))}.", slide=odd[0],
                              measured=len(odd), limit=0, fix_scope="renderer"))
        mode, odd = spread("source_y")
        if odd:
            failures.append(F("P19", "source_position", f"Source line sits at a different height from the deck's "
                              f"{mode:.2f}in on slides {', '.join(map(str, odd[:8]))}.", slide=odd[0],
                              fix_scope="renderer"))
        cl = {x for s in body_slides for x in s["consistency"]["chart_label_sizes"]}
        if len(cl) > K["chart_label_sizes_max"]:
            failures.append(F("P19", "chart_labels", f"Chart labels use {len(cl)} sizes ({', '.join(f'{x:g}' for x in sorted(cl))}pt).",
                              fix_scope="renderer", measured=len(cl), limit=K["chart_label_sizes_max"]))
    else:
        failures.append(F("P19", "consistency", f"Only {len(body_slides)} content slides; cross-slide consistency not "
                          "checked.", status="not_run", severity="info"))

    # ---------------- P23-P27 what a reader sees at a glance (visual_check.py); P28 the brand the request asks for
    from .visual_check import RULES as _VRULES, check as _visual
    try:
        failures += _visual(str(path), brief)
    except Exception as e:  # noqa: BLE001 - a visual check that cannot run is reported, never a pass
        failures += [_unchecked(F(r, "visual", f"Not checked: the visual check could not run ({type(e).__name__}).",
                                  status="not_run", severity="info", fix_scope="renderer"),
                                "what a reader sees at a glance", f"the check could not run: {type(e).__name__}")
                     for r in ("P23", "P24", "P25", "P26")]
    try:                                    # P24 against the plan: a blank cell where the writer gave a value
        failures += plan_cell_gaps(str(path), (provenance or {}).get("plan") or {})
    except Exception as e:  # noqa: BLE001 - reported, never a pass
        failures.append(_unchecked(F("P24", "plan_cell_blank", f"Not checked against the plan: the check could not "
                                     f"run ({type(e).__name__}).", status="not_run", severity="info",
                                     fix_scope="renderer"),
                                   "that no table cell is blank where the plan fills it",
                                   f"the check could not run: {type(e).__name__}"))
    from .table_check import RULES as _TRULES, deck_failures as _table_failures
    try:                                    # P38-P41 the figures in each table: totals, units, size, alignment
        failures += _table_failures(str(path), (provenance or {}).get("plan") or {})
    except Exception as e:  # noqa: BLE001 - reported, never a pass
        failures += [_unchecked(F(r, "table", f"Not checked: the table check could not run ({type(e).__name__}).",
                                  status="not_run", severity="info", fix_scope="renderer"),
                                "the figures in each table", f"the check could not run: {type(e).__name__}")
                     for r in _TRULES]
    if (brief or {}).get("brand"):
        from .requested import check as _brand_check
        failures += _brand_check(str(path), brief["brand"])
    else:
        failures.append(F("P28", "brand", "The request named no brand items; none were checked.", status="not_run",
                          severity="info", fix_scope="renderer"))
    if (brief or {}).get("corpus"):                       # P29: nothing on a slide the sources or request do not state
        from .grounded import check as _grounded
        import datetime as _dt
        try:
            when = _dt.date.fromisoformat(brief["today"]) if brief.get("today") else None
            failures += _grounded(str(path), brief["corpus"], brief.get("request") or "", provenance, when)
        except Exception as e:  # noqa: BLE001 - reported, never a pass
            failures.append(F("P29", "invented", f"Could not run: {type(e).__name__}.", status="not_run",
                              severity="info", fix_scope="content"))
    else:
        failures.append(F("P29", "invented", "No sources given; slides were not checked against them.",
                          status="not_run", severity="info", fix_scope="content"))

    try:                                    # the hand-drawn look: shadowed cards, accent bars (handmade.py)
        from .handmade import findings as _handmade
        for hf in _handmade(str(path)):
            failures.append(F("P9", hf["check"], hf["message"], slide=hf["slide"]))
    except Exception as e:  # noqa: BLE001 - a check that cannot run never stops the others
        failures.append(F("P9", "handmade", f"Not checked: the look check could not run ({type(e).__name__}).",
                          status="not_run", severity="info", fix_scope="renderer"))
    try:                                    # one figure, one value on every slide (one_value.py)
        from .one_value import two_values
        failures += [F("P42", "two_values", said, slide=n, severity="warning", fix_scope="person") for n, said in two_values(path)]
    except Exception as e:  # noqa: BLE001 - reported, never a pass
        failures.append(_unchecked(F("P42", "two_values", f"Not checked: the slides could not be compared ({type(e).__name__}).",
                                     status="not_run", severity="info", fix_scope="content"),
                                   "that each figure has one value on every slide", f"the check could not run: {type(e).__name__}"))
    follows = False
    try:                                    # a deck built on the company's own master: does it obey it? (master_check.py)
        from .master_check import is_strict_deck, check as _master_check
        follows = bool(follow) or is_strict_deck(str(path))
        if follows:
            mres = _master_check(str(path), (follow or {}).get("template"), (follow or {}).get("rules"))
            for mf in mres["findings"]:
                failures.append(F("P30", mf["rule"], mf["message"], slide=mf["slide"], fix_scope="renderer"))
    except Exception as e:  # noqa: BLE001 - reported, never a pass
        if follow:
            failures.append(_unchecked(F("P30", "template", f"Not checked: the template check could not run ({type(e).__name__}).",
                                         status="not_run", severity="info", fix_scope="renderer"),
                                       "that the deck follows your template", f"the check could not run: {type(e).__name__}"))
    if follows:                              # the template decides these: its grid, margins, small print and artwork
        def _template_owned(f):
            msg = f.get("message", "")
            return (f["rule"] in ("P7", "P9", "P20", "P18") or
                    (f["rule"] == "P19" and re.search(r"left edge|left margin|Titles use \d+ sizes|Source line sits", msg)) or
                    (f["rule"] == "P5" and re.search(r"text is (?:9|10)pt, below", msg)))
        failures = [f for f in failures if not _template_owned(f)]
    ran = RULES + _VRULES + _TRULES + ["P42"] + (["P30"] if follows else [])
    if any_maker and provenance is None and storyline is None:
        from .own_layout import ASKED, WRONG, past_edge, wrong
        failures += [F("P1", "off_slide", said, slide=n, shape=name) for n, name, said in past_edge(m)]
        failures, ran = [f for f in failures if wrong(f) or f.get("check") in ASKED], [r for r in ran if r in WRONG]
    rules_status = summarize(failures, ran)
    try:                                    # the visible-checks recorder: the rules that ran (no-op when idle)
        from meshpool_harness import checks
        from .findings import proven
        told, names_ = proven(failures, rules_status)
        checks.rules_ran("deck_rules", "design rules", told, subject=os.path.basename(str(path)), names=names_,
                         unchecked=unchecked_list(failures))
    except Exception:  # noqa: BLE001, S110 - the recorder never changes a validation
        pass
    return {"file": str(path), "sha256": m["sha256"], "rules": rules_status, "failures": failures, "stats": stats,
            "evidence": m["evidence"], "measurement": public(m)}


def _look(s: dict) -> str | None:
    """The slide's composition family when it is one that repeats badly: "rows" (a table across the page, or three or
    more full-width bands or rules stacked in the body) or "chart_side" (a chart on the left with a column beside
    it). None otherwise."""
    body = [sh for sh in s["shapes"] if not sh.get("depth") and sh.get("x") is not None and sh.get("w")
            and sh.get("y") is not None and 1.3 < sh["y"] < 6.9]
    if any(sh["kind"] == "graphicFrame" and sh.get("role") != "chart" and sh["w"] > 10 for sh in body):
        return "rows"
    exhibit = any(sh.get("role") == "chart" or sh["name"].startswith(("ov_TimelineAxis", "ov_TL", "ov_Quad", "ov_M3"))
                  for sh in body)                          # a chart, roadmap or matrix is not rows of text
    bands = [sh for sh in body if sh["w"] > 10 and (sh.get("h") or 0) < 1.6
             and not sh["name"].startswith(("Tab", "Heading"))
             and (sh.get("filled") or sh.get("role") == "line" or sh["kind"] == "cxnSp")]
    if len(bands) >= 3 and not exhibit:
        return "rows"
    wide = [sh for sh in body if sh.get("role") == "chart" and sh["w"] > 10]
    if wide:
        under = [sh for sh in body if sh.get("filled") and sh["y"] > wide[0]["y"] + (wide[0].get("h") or 0) - 0.1
                 and (sh.get("h") or 0) > 0.8 and sh["w"] < 6.5]
        if len(under) >= 2:
            return "chart_band"                          # a chart across the page with a row of cards under it
    charts = [sh for sh in body if sh.get("role") == "chart" and sh["x"] < 1.0 and 4.5 < sh["w"] < 9.5
              and (sh.get("h") or 0) > 3.0]
    if charts:
        right = charts[0]["x"] + charts[0]["w"]
        if any(sh["x"] >= right - 0.1 and (sh.get("filled") or (sh.get("text") or "").strip()) for sh in body):
            return "chart_side"
    return None


def _unaligned_feet(s: dict, n: int):
    """The first pair of side-by-side blocks (tables, charts, filled panels and cards of real size) that start
    together but whose feet differ by more than 0.45in, with nothing under the shorter one: a P20 failure, or None."""
    blocks = []
    for sh in s["shapes"]:
        if sh.get("depth") or sh.get("x") is None or not sh.get("w") or not sh.get("h"):
            continue
        big = sh["kind"] == "graphicFrame" or (sh.get("filled") and sh["w"] * sh["h"] >= 1.5)
        if big and sh["h"] >= 1.0 and sh["h"] < 6.0 and sh["w"] < 11.0 and sh["y"] > 1.2:
            blocks.append(sh)
    tol = 0.05
    inside = lambda a, b: (a is not b and b["x"] - tol <= a["x"] and a["x"] + a["w"] <= b["x"] + b["w"] + tol  # noqa
                           and b["y"] - tol <= a["y"] and a["y"] + a["h"] <= b["y"] + b["h"] + tol)
    blocks = [a for a in blocks if not any(inside(a, b) for b in blocks)]
    others = [sh for sh in s["shapes"] if not sh.get("depth") and sh.get("x") is not None and sh.get("h")
              and sh.get("role") not in ("footer", "line", "title") and ((sh.get("text") or "").strip() or sh.get("filled")
                                                                        or sh["kind"] == "graphicFrame")]
    for i, a in enumerate(blocks):
        for b in blocks[i + 1:]:
            if not (a["x"] + a["w"] <= b["x"] + tol or b["x"] + b["w"] <= a["x"] + tol):
                continue                                   # not side by side
            if abs(a["y"] - b["y"]) > 0.6:                 # a heading tab may sit over one of them
                continue                                   # not started together
            lo, hi = (a, b) if a["y"] + a["h"] < b["y"] + b["h"] else (b, a)
            diff = (hi["y"] + hi["h"]) - (lo["y"] + lo["h"])
            if diff <= 0.45:
                continue
            below = [o for o in others if o is not lo and o["y"] >= lo["y"] + lo["h"] - tol
                     and o["x"] < lo["x"] + lo["w"] - tol and o["x"] + o["w"] > lo["x"] + tol
                     and o["y"] < hi["y"] + hi["h"] - 0.2 and o["y"] + o["h"] >= hi["y"] + hi["h"] - 0.45]
            if below:
                continue                                   # the shorter column goes on with another part
            return F("P20", "unaligned_feet", f"Slide {n}: '{lo['name']}' ends {diff:.1f}in above '{hi['name']}' "
                     "beside it. Blocks side by side share their top and bottom edges: give the shorter one the "
                     "height (more substance, or its points as cards), or put it under the exhibit.", slide=n,
                     shape=lo["name"], measured=round(diff, 2), limit=0.45, fix_scope="renderer")
    return None


def _looks_divider(s: dict) -> bool:
    """Cover or section divider without a declared archetype: little text, no chart or table, one large headline."""
    if s["charts"] or s["tables"] or s["body_words"] > 30:
        return False
    sizes = [p["size"] for sh in s["shapes"] for p in sh["paras"]]
    return bool(sizes) and max(sizes) >= 32


def _chart_refs(n: int, c: dict, failures: list):
    """Every series formula must point at cells in the embedded workbook, and the cached values must match them."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(c["embedded"]["blob"]), data_only=True)
    except Exception as e:
        failures.append(F("P2", "chart_workbook_unreadable", f"Slide {n}, {c['shape']}: embedded workbook unreadable "
                          f"({type(e).__name__}).", slide=n, shape=c["shape"], fix_scope="renderer"))
        return
    for se in c["series"]:
        if se["literal"] or not se["ref"]:
            failures.append(F("P2", "series_literal", f"Slide {n}, {c['shape']}: series '{se['name']}' holds literal "
                              "values, not cell references.", slide=n, shape=c["shape"], fix_scope="renderer"))
            continue
        ref = se["ref"].replace("$", "")
        sheet, _, rng = ref.rpartition("!")
        sheet = sheet.strip("'")
        if sheet not in wb.sheetnames:
            failures.append(F("P2", "series_ref", f"Slide {n}, {c['shape']}: series '{se['name']}' points at missing "
                              f"sheet '{sheet}'.", slide=n, shape=c["shape"], fix_scope="renderer"))
            continue
        try:
            cells = [x for row in wb[sheet][rng] for x in (row if isinstance(row, tuple) else (row,))] \
                if ":" in rng else [wb[sheet][rng]]
        except Exception:
            failures.append(F("P2", "series_ref", f"Slide {n}, {c['shape']}: series ref {se['ref']} does not resolve.",
                              slide=n, shape=c["shape"], fix_scope="renderer"))
            continue
        got = [None if x.value in (None, "") else x.value for x in cells]       # a blank cell is a missing point
        pts = se.get("points", dict(enumerate(se["values"])))
        n_ = se.get("count") if se.get("count") is not None else len(got)
        if n_ != len(got) or set(pts) - set(range(len(got))) or any(
                (g is None) != (pts.get(i) is None) or g is not None and (
                    not isinstance(g, (int, float)) or abs(g - pts[i]) > 1e-9 * max(1, abs(pts[i])))
                for i, g in enumerate(got)):
            failures.append(F("P2", "series_cache_mismatch", f"Slide {n}, {c['shape']}: series '{se['name']}' cached "
                              f"values differ from the embedded cells {se['ref']}.", slide=n, shape=c["shape"],
                              fix_scope="renderer"))


def report_text(res: dict, limit: int = 40) -> str:
    """What is wrong and on which slide, in plain words (engines/forge/findings.py): what the author can fix first, then
    what could not be looked at, so a skipped render is never left out."""
    from .findings import report
    fs = [f for f in res["failures"] if f["status"] == "fail"]
    return report(res, sorted(fs, key=lambda f: (f["fix_scope"] != "content", f.get("slide") or 0)), limit)


def _load(p):
    return json.loads(Path(p).read_text()) if p else None


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--rules")
    ap.add_argument("--brief")
    ap.add_argument("--provenance")
    ap.add_argument("--storyline")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--text", action="store_true", help="print the compact repair text instead of JSON")
    ap.add_argument("--density", choices=["present", "balanced", "read"],
                    help="check against this density mode (default: each slide's own density tag, else read)")
    a = ap.parse_args()
    from .integrity import CUSTOM_RULES_NOTE, load_signed
    res = validate(a.pptx, load_rules(a.rules), load_signed(a.brief, a.pptx), load_signed(a.provenance, a.pptx),
                   load_signed(a.storyline, a.pptx), render=False if a.no_render else None, density=a.density)
    res.pop("measurement")
    if a.rules:                                  # a lax rules file never reads as meshpool's own check
        res["custom_rules"] = CUSTOM_RULES_NOTE
        res["failures"].append(F("P0", "custom_rules", CUSTOM_RULES_NOTE, fix_scope="renderer"))
        res["rules"]["P0"] = "fail"
        res["verified"] = False
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1, default=str))
    print(report_text(res) if a.text or a.out else json.dumps(res, indent=1, default=str))
    sys.exit(1 if any(v == "fail" for v in res["rules"].values()) else 0)
