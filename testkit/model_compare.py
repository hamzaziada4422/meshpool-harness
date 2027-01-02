"""Which model does finance work best? The same sixteen pieces for each model on a list, in the real app: the eight finance
cases of testkit/finance_cases and the eight deck briefs of testkit/deck_bench/run_deck.py. Same words, files, answers and
limits; the order is shuffled, and the judge never learns which model made what.

    . testkit/swarm_env.sh
    python testkit/model_compare.py --out DIR --model NAME=http://127.0.0.1:8911/v1 --model NAME2=http://127.0.0.1:8912/v1
                                    [--judge NAME3=http://127.0.0.1:8913/v1]

NAME is the model id that is sent. The same command carries on where it stopped: what is finished is not played again.
    --at-most N        play N pieces and stop (parts of a long run)       --only ID,ID     some of the pieces (--jobs lists them)
    --again            play the failed and unfinished ones again          --report         only write the report again
    --minutes N        the longest one turn may take, the same for all    --estimate       calls and cost; nothing is called

A model somewhere else costs money. It is refused unless --paid is given, and then it is reached only through
testkit/live_run.py, with its ledger and its cap, which must run already (its own page says how; it holds the key, this script
never sees one): --paid --model NAME=https://llm.meshpool.ai/v1 [--door 8920]. A program on this computer that passes calls on to a
paid service can't be told from a local model, except live_run.py itself.

DIR/report.md is the result: for each model quality, wrong and missing numbers, time and cost, then each piece. A failed or
unfinished piece stays in it. DIR/run/JOB/LETTER has everything of one piece (finance_case.py says what); plan.json says which model a letter is.

Quality, out of 10: finance by "The reader" in testkit/users/marks.md with the hard fails of section 8 of
docs/plan/finance/brief.md, decks by the three reviewers of deck_bench/panel.py. Numbers are read by code from each
case's key.json: right, wrong (the figure's own name with another number beside it), missing, and "to check" (the name and
another number in one sentence, which can be a right figure of something else: a person looks). The deck briefs have no key.

--stand-in PORT runs a scripted model that reads the keys, to test this script. Nothing made with it is a live result.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
R = HERE.parent
sys.path[:0] = [str(HERE), str(R / "app")]
import live_run as LR
from meshpool_harness import numnorm

CASES = HERE / "finance_cases"
FINANCE = ("credit-trade-line", "equity-lbo-software", "equity-merger-packaging", "budget-actual-dairy-egypt",
           "month-end-rec-payments", "deal-teaser-buyers", "credit-arabic-spread", "check-model-mistakes")
MAX_PAGES = 40                           # pictures of one piece that the judge sees; the text says when there are more
SHUT = "live_run: this call could cost"    # what live_run.py answers when a call doesn't fit in its budget
FAKE = {"Authorization": "Bearer test-key-1234"}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def decks() -> dict:
    return {f"deck-{k}": v for k, v in _load("run_deck", HERE / "deck_bench" / "run_deck.py").PROMPTS.items()}


def jobs() -> list[str]:
    return [*FINANCE, *decks()]


# ------------------------------------------------------------------------------------- the numbers, by code

M3, M6, M9 = 1e3, 1e6, 1e9
SCALES = ((r"bn|billions?|mrd|milliards?|مليارات|مليار", M9), (r"millions?|mln|mio|mn|m|ملايين|مليون", M6),
          (r"crores?|cr", 1e7), (r"lakhs?|lacs?", 1e5), (r"thousands?|tsd|milliers|k|'?000s?|آلاف|ألف|الف", M3))
_SC = "|".join(x for x, _ in SCALES)
CURS = {"KES": "KES", "KSH": "KES", "SEK": "SEK", "KR": "SEK", "EGP": "EGP", "LE": "EGP", "ج.م": "EGP", "جنيه": "EGP", "INR": "INR", "RS": "INR",
        "₹": "INR", "EUR": "EUR", "€": "EUR", "USD": "USD", "US$": "USD", "$": "$", "AUD": "AUD", "A$": "AUD", "GBP": "GBP", "£": "GBP"}
_CU = "|".join(sorted((re.escape(c) for c in CURS), key=len, reverse=True))
_NUM = re.compile(
    rf"(?<![\w.,!$%/])(?P<s1>[-−–+(]\s?)?(?:(?P<c1>{_CU})\.?\s?(?P<k1>(?:m|k|bn|'?000)\b)?\s?)?(?P<s2>[-−–+(]\s?)?"
    r"(?P<n>\d{1,3}(?:[ '’]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*)"
    rf"(?:\s?(?:(?P<pct>%|٪|percent\b|per cent\b|بالم[ئا]ة)|(?P<x>[x×](?!\w)|times\b|مرات|مرة)|(?P<bp>bps?\b|basis points?|points?\b|days?\b|weeks?\b|months?\b|years?\b|minutes?\b|hours?\b|أيام|يوما?|شهرا?)"
    rf"|(?P<c2>{_CU})?\s?(?P<k2>(?:{_SC})(?!\w))?\s?(?P<c3>(?:{_CU})(?!\w))?(?:\s?(?P<k3>(?:{_SC})(?!\w)))?))?", re.IGNORECASE)
_DATE = re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-](?:19|20)?\d\d\b|\b(?:19|20)\d\d-\d\d(?:-\d\d)?\b|"
                   r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:\s+(?:19|20)\d\d)?\b|"
                   r"\b(?:page|slide|note|section|step|table|figure|week|day|point|item|sheet)\s+\d+\b", re.IGNORECASE)
_REF = re.compile(r"\b(\w+)!\$?([A-Z]{1,3})\$?(\d+)\b")
_ABOUT = re.compile(r"(?:about|around|roughly|nearly|almost|approximately|approx\.?|circa|c\.|some|~|≈|حوالي|نحو|environ)\s*(?:[^\s\d]{1,4}\s?)?$", re.IGNORECASE)
_CASE = re.compile(r"\b(?:downside|upside|worst|best|scenario|sensitivit|stress|what.?if|alternative|old|original|template|example)", re.IGNORECASE)

# Other words for the same thing, both in the keys and in what a model writes. One word may stand for one thing only.
SAME = [(re.compile(rf"(?<!\w)(?:{a})(?!\w)"), f" {b} ") for a, b in (
    (r"profit before interest,? tax(?:es)?,? (?:and )?depreciation(?: and amortisation)?|ارباح قبل فوايد وضرايب واهلاك(?: واستهلاك)?", "ebitda"),
    (r"irr|internal rate of return|annuali[sz]ed return|annual return", "yearly return"),
    (r"moic|mom|multiple of money|cash multiple|multiple on invested capital", "money multiple"),
    (r"senior debt|senior term loan|senior facility|term loan", "senior loan"), (r"debt service coverage(?: ratio)?|dscr|تغطيه خدمه دين", "debt service cover"),
    (r"interest coverage(?: ratio)?|icr", "interest cover"), (r"earnings per share|eps", "profit per share"),
    (r"net sales|sales|turnover|revenues?|ايرادات|مبيعات", "income"), (r"receivables|debtor book", "debtors"),
    (r"inventor(?:y|ies)|stocks?|مخزون", "inventory"), (r"lend(?:ing)?", "lent"), (r"نسبه تداول", "current ratio"), (r"صافي ربح", "net profit"),
    (r"ربح تشغيل(?:ي)?|ارباح تشغيل(?:يه)?", "operating profit"), (r"حقوق ملكيه|حقوق مساهمين", "equity"), (r"التزامات", "liabilities"), (r"اصول", "assets"),
    (r"صافي", "net"), (r"ثابته", "fixed"), (r"fixed charge", "fixed-charge"))]
SKIP = set(re.findall(r"\w+", """a an and are as at be been by came come comes for from in into is it its of on or our stands stood that the their this to was we were will with
 your left out about around roughly some only just now total totals overall amount amounts value values figure figures result equals equal
 approximately approx sum number unit units currency actual percent not no اجمالي مجموع قيمه في من علي"""))
GENERIC = set(re.findall(r"\w+", "chang differenc varianc pric effect item lin premium shar offer ratio book group year"))   # as _tokens cuts them


def _plain(s: str) -> str:
    s = re.sub("[\u200e\u200f\u061c\u202a-\u202e\u2066-\u2069\u0640\u064b-\u0652*`]", "", s).replace("\u00a0", " ").replace("\u202f", " ").replace("\u2009", " ")
    return numnorm.digits(re.sub(r"(?<=\d)،(?=\d)", ",", s))


def _tokens(s: str) -> set[str]:
    """The words that say what a figure is: no small words, currencies or units; years and FY28 as y2028, cells as they are."""
    s, out = _plain(s), set()
    for m in _REF.finditer(s):
        out.add(m[0].lower().replace("$", ""))
    s = _DATE.sub(" ", _REF.sub(" ", s)).lower()
    s = re.sub("[أإآ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ئ", "ي")
    s = re.sub(r"(?<!\w)(?:و?ال|لل)(?=\w{3})", "", s)
    for rx, to in SAME:
        s = rx.sub(to, s)
    for w in re.findall(r"[^\W_]+", s):
        y = re.fullmatch(r"(?:fy|cy)?((?:19|20)\d\d)[abef]?|fy(\d\d)[abef]?", w)
        if y:
            out.add(f"y{y[1] or '20' + y[2]}")
        elif not w[0].isdigit() and w not in SKIP and w.upper() not in CURS and not re.fullmatch(rf"(?:{_SC}|{_CU})|[a-z]{{3}}m|x", w, re.IGNORECASE):
            out.add(re.sub(r"(?<=\w{3})(?:ies|y|es|s|e|ed|d)$", "", w))
    return out


def _readings(n: str) -> list[tuple[float, float]]:
    """What a printed number can mean: (value, the size of its last printed digit). 1.234 is both 1234 and 1.234."""
    n = re.sub(r"[ '’]", "", n)
    seps = [c for c in n if c in ".,"]
    if not seps:
        ways = [(n, "")]
    elif len(set(seps)) == 2:
        a, _, b = n.rpartition(seps[-1])
        ways = [(re.sub("[.,]", "", a), b)]
    else:
        a, _, b = n.rpartition(seps[0])
        whole, ways = re.sub("[.,]", "", n), []
        if len(b) == 3 and len(n.split(seps[0])[0]) <= 3 and not n.startswith("0"):
            ways.append((whole, ""))
        if len(seps) == 1:
            ways.append((a, b))
        ways = ways or [(whole, "")]
    out = []
    for a, b in ways:
        u = 10.0 ** -len(b)
        zeros = len(a) - len(a.rstrip("0")) if not b else 0
        while zeros and len(a.lstrip("0")) - zeros < 3:
            zeros -= 1                                       # 1,235,000 can be rounded to the thousand; 560 is 560
        out.append((float(f"{a}.{b or 0}"), u * 10 ** zeros))
    return out


def _numbers(s: str) -> list[dict]:
    """The amounts in a line; dates, years, page numbers and what hangs on a letter (FY28, E7) are not amounts."""
    s = _plain(s)
    s = _DATE.sub(lambda m: " " * len(m[0]), _REF.sub(lambda m: " " * len(m[0]), s))
    out = []
    for m in _NUM.finditer(s):
        end = m.end("n")
        if end < len(s) and (s[end].isalpha() or s[end] == "_") and m.end() == end:
            continue                                         # 2028E, 3rd
        cur = next((CURS[m[c].upper()] for c in ("c1", "c2", "c3") if m[c]), "")
        k = next((m[c] for c in ("k2", "k3", "k1") if m[c]), "")
        scale = next((v for rx, v in SCALES if k and re.fullmatch(rx, k, re.IGNORECASE)), None)
        kind = "pct" if m["pct"] else "x" if m["x"] else "other" if m["bp"] else "money" if cur or scale else ""
        if not kind and re.fullmatch(r"(?:19|20)\d\d", m["n"]):
            continue
        sign = (m["s1"] or m["s2"] or "").strip()
        out.append({"text": m[0].strip(), "at": m.start("n"), "read": _readings(m["n"]), "scale": scale, "kind": kind, "cur": cur, "plus": sign == "+",
                    "digits": len(re.sub(r"\D", "", m["n"]).lstrip("0").rstrip("0" if not re.search(r"[.,]\d{1,2}$", m["n"]) else "")),
                    "about": bool(_ABOUT.search(s[:m.start()]))})
    return out


def _unit(unit: str) -> tuple[str, float, str]:
    """(kind, scale, currency) of a key's unit: "KES m" is money in millions, "ratio" a share, "x" a multiple, the rest a count."""
    u = unit.strip()
    if u in ("ratio", "x"):
        return ("ratio" if u == "ratio" else "x"), 1.0, ""
    m = re.match(rf"({_CU})\s*(m|k|bn|thousand|million|000)?$", u, re.IGNORECASE)
    if m:
        return "money", next((v for rx, v in SCALES if m[2] and re.fullmatch(rx, m[2], re.IGNORECASE)), 1.0), CURS[m[1].upper()]
    return "count", M6 if u == "m" else 1.0, ""


def _close(d: float, u: float, t: float, own: float, fine: bool, about: bool) -> str:
    """yes, coarse or no: is d, printed to the size u, the figure t (own: how exactly the key gives it)? Rounded and cut off are both
    fine, and a cell with three decimals or more (fine) may differ by what rounding on the way does."""
    if t == 0:
        return "yes" if d == 0 else "no"
    if d == 0:
        return "coarse" if t < u else "no"
    slack = max(0.5 * u, own, 5e-4 * t if fine else 0) * (1 + 1e-9) + 1e-9 * t
    if abs(d - t) <= slack or 0 <= t - d < u * (1 - 1e-9):
        return "coarse" if u >= 1 and abs(d - t) > 0.05 * t else "yes"
    return "yes" if about and abs(d - t) <= 0.05 * t else "no"


def _match(n: dict, fig: dict, words: str | None = None) -> str:
    """yes, coarse, no, or "" when this number can't be that figure at all (a percentage for an amount, another currency). words: the line,
    for a number whose unit stands elsewhere; without it only the key's own unit and the full amount count."""
    kind, uscale, cur = _unit(fig.get("unit") or "")
    raw = float(fig["value"])
    t, own = abs(raw) * uscale, 5e-5 * uscale if round(raw, 3) != raw else 0.0          # the keys are rounded to four decimals
    if n["kind"] == "other" or (n["cur"] and cur and n["cur"] != cur and not (n["cur"] == "$" and cur in ("USD", "AUD"))):
        return ""
    if kind == "ratio":
        if n["kind"] not in ("pct", ""):
            return ""
        by = [0.01] if n["kind"] == "pct" else [1.0, 0.01] if words is not None else [1.0]
    elif kind == "x":
        if n["kind"] not in ("x", ""):
            return ""
        by = [1.0]
    elif n["kind"] in ("pct", "x") or (kind == "count" and n["cur"]):
        return ""
    elif n["scale"]:
        by = [n["scale"]]
    elif words is None or (kind == "count" and uscale == 1):
        by = [1.0, uscale]
    else:                                                    # the unit can stand in the head of the table, so any of them will do
        by = [1.0, M3, M6, M9] + ([1e5, 1e7] if re.search(r"lakh|lac|crore", words, re.IGNORECASE) else [])
    got = {_close(v * b, u * b, t, own, u < 0.0099, n["about"]) for v, u in n["read"] for b in by}
    if n["plus"] and raw < 0 and "no" not in got - {"yes", "coarse"} and got & {"yes", "coarse"}:
        return "no"                                          # +4.5% for a fall of 4.5%
    return "yes" if "yes" in got else "coarse" if "coarse" in got else "no"


def _rows(block: list[str]) -> list[tuple[bool, str]]:
    """The lines of one table, one for each cell with a number: (True, "label | head of the column: 12.5"), and (False, the whole row)
    where words hold a number."""
    rows = []
    for ln in block:
        if not re.fullmatch(r"\|[\s:|-]*\|?", ln.strip()):
            cells = re.split(r"(?<!\\)\|", ln.strip().strip("|"))
            rows.append([_full_years(re.sub(r"\s*\[=.*\]$", "", c.strip()).strip()) for c in cells])      # docread puts a cell's formula behind its value

    def is_amount(c: str) -> bool:                           # a number, its unit and next to nothing else; a year or FY32 is a head
        c, left = _plain(c), _plain(c)
        for n in (ns := _numbers(c)):
            left = left.replace(n["text"], "", 1)
        return bool(ns) and len(re.sub(r"[\W\d_]", "", left)) <= 3
    amount = [[is_amount(c) for c in r] for r in rows]
    out = []
    for i, r in enumerate(rows):
        label = next((c for j, c in enumerate(r) if c and not amount[i][j]), "")
        for j, c in enumerate(r):
            if not c or c == label:
                continue
            if amount[i][j]:
                head = next((rows[k][j] for k in range(i - 1, -1, -1) if j < len(rows[k]) and rows[k][j] and not amount[k][j]), "")
                out.append((True, f"{label} | {head}: {c}" if head and head != label else f"{label}: {c}"))
        text = " ".join(c for j, c in enumerate(r) if not amount[i][j])
        if re.search(r"\d", text):
            out.append((False, " | ".join(c for c in r if c)))
    return out


def _lines(text: str) -> list[tuple[str, bool, str]]:
    """(the heading above, whether it can be the whole of what is said, the line). Tables cell by cell, prose sentence by sentence."""
    out, head, block = [], "", []
    for ln in [*(text or "").splitlines(), ""]:
        if ln.lstrip().startswith("|"):
            block.append(ln)
            continue
        if block:
            out += [(head, *x) for x in _rows(block)]
            block = []
        if ln.lstrip().startswith("#"):                      # docread's "## Sheet: Model (40 rows x 9 columns)" too
            head = re.sub(r"\(\d+ rows x \d+ columns\)", "", ln).strip("# ")
            ln = head
        if re.match(r"\[(?:first )?\d+ .*\]$", ln):            # docread's own remarks
            continue
        ln = re.sub(r"^\s*(?:[-*•>#]+|\d{1,2}[.)])\s+", "", ln).strip()
        ln = _full_years(ln)
        out += [(head, True, s) for s in re.split(r"(?<=[.!?؟])\s+(?=\D)|[;؛]\s*", ln) if s.strip()]
    return out


def _clauses(line: str) -> list[str]:
    return [line, *(c for c in re.split(r"(?<!\d)[,،]\s|,\s(?=\D)|\s(?:and|but|while|so)\s|\s[—–]\s", line) if c and c != line)]


# Dec-25, Dec'25 anywhere, and Dec 25 or 31/12/25 as all there is in a cell: a year. "By Dec 25" in a sentence is a day
_MONTH = (r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|janv|f[ée]vr?|mars|avr|mai|juin|juil|ao[ûu]t|d[ée]c|m[äa]rz|okt|dez)[a-z]*\.?")
_SHORT = re.compile(rf"(?<!\w)({_MONTH})\s?[-'’]\s?(\d\d)(?![\d\w])", re.IGNORECASE)
_HEAD = re.compile(rf"\s*(?:({_MONTH})\s+|\d{{1,2}}[./-]\d{{1,2}}[./-])(\d\d)\s*", re.IGNORECASE)
# a year said without its number
_SAID = re.compile(r"\b(?:this|last|prior|previous|current) (?:fiscal |financial )?(?:year|fy|period)\b|\b(?:cette ann[ée]e|l['’]ann[ée]e derni[èe]re|vorjahr\w*|"
                   r"(?:dieses|letztes) jahr|cy|py)\b|(?:السن[ةه]|العام|الفتر[ةه]) (?:الحالي|الماضي|السابق)[ةه]?", re.IGNORECASE)


def _full_years(s: str) -> str:
    s = _SHORT.sub(r"\1 20\2", s)
    m = _HEAD.fullmatch(s)
    return f"{m[1] or ''} 20{m[2]}".strip() if m else s


def _beside(line: str, n: dict) -> str:
    """The year said beside one amount of a sentence: "892,940 in 2024", "in 2024 it was 892,940", "(2024: 892,940)"; "" when that
    isn't plain, as in "1,073,195 and 892,940 in 2025 and 2024"."""
    s, year = _plain(line), r"(?:fy\s?)?((?:19|20)\d\d)(?!\d)"
    alone = r"(?!\s*[:=]\s*\D{0,5}\d)(?!\W+(?:\w+\W+)?(?:fy\s?)?(?:19|20)\d\d(?!\d))"        # not the head of the next amount, nor one of two years
    said = r"(?:in|for|at|by|during|en|im|في|عام|سن[ةه])"
    after = re.match(rf"[\d.,'’]*\d\)?\s*(?:(?:{_SC}|{_CU})\s*)*(?:\(\s*|{said}\s+(?:(?:the|end|of|year|fiscal|عام|سن[ةه])\s+)*){year}{alone}", s[n["at"]:], re.IGNORECASE)
    if after:
        return after[1]
    before = re.search(rf"(?<!\w){said}\s+(?:(?:the|end|of|year|fiscal|عام|سن[ةه])\s+)*{year}[^\d]*$", s[:n["at"]], re.IGNORECASE)
    if before and re.search(rf"\d\)?\s*(?:(?:{_SC}|{_CU})\s*)*$", s[:before.start()], re.IGNORECASE):
        before = None                                        # it stands behind another amount: "1,073,195 at the end of 2025 against 892,940"
    before = before or re.search(rf"(?<!\d){year}\s*[:=]\s*(?:(?:{_CU})\s*)?$", s[:n["at"]], re.IGNORECASE)
    return before[1] if before else ""


def _years(s: str) -> set[str]:
    """The years a line speaks of, also those in its dates."""
    return {m[1] or "20" + m[2] for m in re.finditer(r"(?<!\d)(?:fy|cy)?((?:19|20)\d\d)(?!\d)|\bfy\s?(\d\d)(?!\d)", _plain(s), re.IGNORECASE)}


def _scaled(n: dict, fig: dict) -> bool:
    """This number says its unit, or it is the full amount, or the key's unit has no thousands or millions in it."""
    kind, uscale, cur = _unit(fig.get("unit") or "")
    return kind != "money" or uscale == 1 or n["scale"] is not None or _match(n, {**fig, "value": float(fig["value"]) * uscale, "unit": cur}) == "yes"


def figures(text: str, key: dict) -> list[dict]:
    """What a text says about each figure of a case's key: right, wrong or missing ("in words" when the key gives no number).

    right    a number that reads as the figure (rounded, cut off, in another unit or another country's writing) stands with some of its
             words, or anywhere when it has five digits or more (four with a unit); not under or beside another year than the figure's
    wrong    a line that says the figure's name and nothing else gives one other number, and no line with the whole name gives the right one
    missing  neither, or EGP 1,073 for EGP 1,073 thousand (a bare 1,073 is right, and one to look at). "look" then has the lines with its name and another number; for a right figure too, since two places can disagree, or
             since the page doesn't say plainly which of its years the number is for ("last year", two amounts and two years)"""
    lines = [(h, whole, ln, _tokens(ln), _numbers(ln)) for h, whole, ln in _lines(text)]
    small = [(h, whole, c, _tokens(c), _numbers(c)) for h, whole, ln, _, ns in lines if ns for c in _clauses(ln)]
    said_scale = bool(re.search(rf"(?<![^\W\d])(?:{_SC})(?!\w)|(?:{_CU})\s?(?:m|k|bn)(?!\w)|[,'’]000\b", _plain(text or ""), re.IGNORECASE))
    named = [(f, _tokens(f["name"])) for f in key["figures"] if isinstance(f["value"], (int, float))]
    label = lambda ln: re.split(r"[|:]", ln)[0].strip().lower()
    undated = Counter(label(ln) for _, whole, ln, _, ns in lines if whole and len(ns) == 1 and not _years(ln))
    out = []
    for f in key["figures"]:
        row = {"name": f["name"], "want": f"{f['value']} {f.get('unit') or ''}".strip(), "state": "missing", "said": "", "look": []}
        out.append(row)
        if isinstance(f["value"], bool) or not isinstance(f["value"], (int, float)):
            row["state"] = "in words"
            continue
        ref = _REF.match(f["name"])
        name = {ref[0].lower()} if ref else _tokens(f["name"])
        inside = [{v for v, _ in n["read"]} for n in _numbers(f["name"])]
        own = set().union(*inside)
        years, strict, bare = _years(f["name"]), False, []
        sure, unsure = False, []
        words = {w for w in name if w not in GENERIC and not re.fullmatch(r"y\d{4}", w)}
        for _, _, ln, toks, ns in lines:
            if len(ns) == 1 and years and (under := _years(ln)) and not years & under:
                continue                                     # last year's column: whatever stands there is no figure of this year
            open_ = False                                    # which year this line's numbers are for is not plain
            if years:
                many = len(ns) > 1 and len(_years(ln)) > 1
                at = [(n, _beside(ln, n) if len(ns) > 1 and _years(ln) else "") for n in ns]
                ns = [n for n, y in at if y in years] or [n for n, y in at if not y]      # one that says its year comes before one that doesn't
                open_ = (many and any(not y for _, y in at) or bool(_SAID.search(_plain(ln))) and not years & _years(ln)
                         or len(ns) == 1 and not _years(ln) and undated[label(ln)] > 1)
            share, mine = len(name & toks), own & {v for n in ns for v, _ in n["read"]}
            known, loose = words & toks or (name and name <= toks), mine or {w for w in name & toks if w[1:].isdigit() is False}
            if any(((known and (n["digits"] >= (2 if n["kind"] else 3) or share >= 2 or share * 2 > len(name)) or loose and n["digits"] >= 3 and n["kind"])
                    and _match(n, f, ln) == "yes")
                   or (n["digits"] >= (4 if n["kind"] else 5) and _match(n, f) == "yes") for n in ns):
                if not said_scale and not any(_scaled(n, f) for n in ns):
                    bare.append(ln[:200])
                    if any(n["cur"] for n in ns):            # EGP 1,073,195 for EGP 1,073,195 thousand: another amount
                        continue
                whole_name = bool(name) and name <= toks
                if open_:
                    unsure.append(ln[:200])
                if row["state"] != "right" or whole_name and not open_ or not sure and not open_:
                    row["state"], row["said"], strict = "right", ln[:200], whole_name and not open_
                sure = sure or not open_
                if strict:
                    break
        for h, whole, c, toks, ns in small:
            rest = [n for n in ns if not any(v in own for v, _ in n["read"])]       # not part of the name ("line full, 15.5%")
            if not name or not name <= toks or not rest or not all(x & {v for n in ns for v, _ in n["read"]} for x in inside):
                continue
            got = [g for g in (_match(n, f, c) for n in rest) if g]
            if not got or "yes" in got:
                continue
            others = [g for g, t in named if g is not f and t <= toks and len(t) > len(name & t)]        # a longer name is in this line: it is that figure
            exact = (whole and toks == name and got == ["no"] and len(rest) == 1 and len(name) >= 2 and words and not ref
                     and (not _CASE.search(h) or _CASE.search(f["name"])))
            if exact and c[:200] not in bare and (row["state"] == "missing" or row["state"] == "right" and not strict):
                row["state"], row["said"] = "wrong", c[:200]
            elif not (others and (len(rest) == 1 or any(_match(n, g, c) == "yes" for g in others for n in rest))) and c[:200] != row["said"] and c[:200] not in row["look"] and len(row["look"]) < 3:
                row["look"].append(c[:200])
        if row["state"] != "wrong":                          # no thousand and no million anywhere: a person looks at it
            row["look"] = list(dict.fromkeys([*([] if sure else unsure), *bare, *row["look"]]))[:3]
        if row["state"] == "wrong":                          # said once, not a second time as something to check
            row["look"] = []
    return out


# ------------------------------------------------------------------------------------------------- where a model is

OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({}), LR.NoRedirect)     # never through a proxy, never on to another host


def _get(url: str, body: dict | None = None, timeout: float = 10) -> dict:
    req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", **FAKE})
    with OPEN.open(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def _here(url: str) -> bool:
    try:
        return LR.loopback(urlsplit(url).hostname or "")
    except ValueError:
        return False


def refused(url: str, paid: bool) -> str:
    """Why this address is not called, or "". Only this computer, and with --paid what live_run.py lets through."""
    try:
        LR.check_upstream(url)
        good = True
    except SystemExit:
        good = False
    if good and (paid or _here(url)):
        return ""
    if not paid:
        return "This address is not a plain address on this computer, so it may cost money. It is refused without --paid. Nothing was called."
    return f"With --paid only https://{LR.GATEWAY}/v1 is reached, through testkit/live_run.py. Nothing was called."


def _door(root: str) -> dict:
    """What live_run.py says about itself at this address: {"cap", "spent", "fails", ...}; {} when it isn't live_run.py."""
    try:
        got = _get(root.rstrip("/").removesuffix("/v1") + "/status", timeout=5)
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) and {"cap", "spent", "fails"} <= set(got) else {}


# --------------------------------------------------------------------------------------------------- one piece

def _case(job: str, box: Path) -> Path:
    if job in FINANCE:
        return CASES / job
    d = box / "case"
    (d / "files").mkdir(parents=True, exist_ok=True)
    (d / "case.json").write_text(json.dumps({"id": job, "area": "Deck", "messages": [{"text": decks()[job]}]}, ensure_ascii=False), encoding="utf-8")
    return d


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _read(p: Path, other=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return other


def _write(p: Path, o) -> None:
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(o, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def usage(home: Path) -> dict:
    """What the app itself wrote down about its calls: how many, for which model, tokens, and the cost by the price list."""
    t = {"calls": 0, "no_answer": 0, "in": 0, "out": 0, "cost": 0.0, "unpriced": 0, "models": {}}
    for f in sorted((home / "usage").glob("calls-*.jsonl")):      # each call is in the files of its task a second time
        for ln in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if not isinstance(r, dict) or "model" not in r or "in" not in r:
                continue
            t["calls"] += 1
            t["models"][r["model"]] = t["models"].get(r["model"], 0) + 1
            t["in"], t["out"] = t["in"] + int(r.get("in") or 0), t["out"] + int(r.get("out") or 0)
            t["no_answer"] += bool(r.get("failed"))
            t["cost"] += r.get("cost") or 0.0
            t["unpriced"] += r.get("cost") is None and not r.get("failed")
    return t


def ended(res: dict, messages: int, minutes: float) -> tuple[str, str]:
    """(done, failed or unfinished; why) from finance_case.py's result.json."""
    turns = res.get("turns") or []
    if not turns:
        return "failed", "the app gave no answer at all"
    last = turns[-1]
    if last["state"] == "stopped by the runner":
        return "unfinished", f"message {len(turns)} took longer than {minutes:g} minutes"
    said = next((x for x in reversed(last.get("notices") or []) if x.strip()), "")
    if last["state"] != "idle":
        return "failed", said or f"message {len(turns)} ended with the state {last['state']}"
    if sum(1 + len(t.get("sent_meanwhile") or []) for t in turns) < messages:
        return "failed", said or f"it stopped after message {len(turns)}"
    if not last["reply"].strip():
        return "failed", said or f"message {len(turns)} got no answer"
    return "done", ""


KINDS = {"document": (".docx", ".pdf"), "workbook": (".xlsx", ".xlsm"), "deck": (".pptx",)}


def _faults(key: dict, files: list[dict]) -> list[str]:
    """The hard fails of the brief that code can see: a kind of file that isn't there, a page limit that every such file breaks."""
    out = []
    for d in key.get("deliverables") or []:
        mine = [f for f in files if Path(f["file"]).suffix.lower() in KINDS.get(d["kind"], ())]
        if not mine:
            out.append(f"no {d['kind']} was made")
        pages = [f.get("pages") for f in mine if isinstance(f.get("pages"), int)]
        room = d["limit"] and d["unit"] in ("page", "slide") and d["limit"] + ("cover not counted" in str(d.get("note")))
        if room and pages and min(pages) > room:
            out.append(f"the {d['kind']} has {min(pages)} {d['unit']}s, the limit is {room}")
    return list(dict.fromkeys(out))


def written(res: dict, out: Path) -> tuple[str, list[str]]:
    """(every word and number the person got: the answers and the files, tables as docread gives them; the files that can't be read)"""
    os.environ["MH_DOC_CACHE"] = "0"                          # nothing of a test run goes into this person's own store
    from meshpool_harness import docread
    text, bad = ["\n\n".join(t["reply"] for t in res.get("turns") or [])], []
    for f in res.get("files") or []:
        p = out / "files" / f["file"]
        if p.suffix.lower() not in (".docx", ".pptx", ".xlsx", ".xlsm", ".pdf", ".csv", ".md", ".txt"):
            continue
        try:
            got = docread.extract(p, max_chars=10 ** 7, ocr="never")
            empty = len(re.findall(r"\| \[=", got))
            if p.suffix.lower().startswith(".xls") and empty:
                import gradekit  # formulas saved without their values: Excel works them out when it opens the file
                got = docread.extract(gradekit.recalc_xlsx(p), max_chars=10 ** 7, ocr="never")
            text.append(got)
        except Exception as e:  # noqa: BLE001 - a file nobody can open is a result
            bad.append(f"{f['file']} can't be read: {str(e)[:120]}")
    return "\n\n".join(text), bad


def render(out: Path) -> None:
    """The pages, in the place for jobs of up to 90 seconds; what takes longer waits for one of the others."""
    for lane in (["--short"], []):
        subprocess.run(["bash", str(HERE / "heavy.sh"), *lane, sys.executable, str(HERE / "finance_case.py"), str(out), "--render"], check=False)
        if (out / "pages.json").exists():
            return


def play(job: str, name: str, url: str, box: Path, minutes: float, tag: str = "", door: str = "") -> dict:
    """One piece in the real app by finance_case.py, then its pages, its numbers and what it cost."""
    FC = _load("finance_case", HERE / "finance_case.py")
    out, case = box / "all", _case(job, box)
    row, before = {"model": name, "job": job, "state": "failed", "why": "", "started": time.strftime("%Y-%m-%d %H:%M")}, 0.0
    if door:
        _get(f"{door}/tag", {"tag": tag})
        before = _door(door)["spent"]
    try:
        FC.run(case, _port(), out, url, name, minutes, {"MH_MODEL": name})
    except (Exception, SystemExit) as e:  # noqa: BLE001 - whatever goes wrong is this piece's result, and the next one is played
        row["why"] = f"{type(e).__name__}: {str(e)[-300:]}"
    res = _read(out / "result.json", {})
    row["seconds"] = res.get("seconds", 0)
    row["calls"] = usage(out / "home")
    if door:
        row["paid"] = round(_door(door)["spent"] - before, 6)
    if not row["why"]:
        row["state"], row["why"] = ended(res, len(json.loads((case / "case.json").read_text(encoding="utf-8"))["messages"]), minutes)
    if (out / "result.json").exists():
        render(out)
    pages = _read(out / "pages.json", {})
    row["files"] = [{**f, "pages": pages.get(f["file"])} for f in res.get("files") or []]
    text, row["unreadable"] = written(res, out)
    row["hard"] = [f"{f['file']}: {f['pages']}" for f in row["files"] if isinstance(f.get("pages"), str)] + row["unreadable"]
    if job in FINANCE:
        key = _read(CASES / job / "key.json")
        row["figures"] = figures(text, key)
        for s in ("right", "wrong", "missing"):
            row[s] = sum(f["state"] == s for f in row["figures"])
        row["look"] = sum(bool(f["look"]) for f in row["figures"])
        row["hard"] += _faults(key, row["files"]) + (["a figure is wrong"] if row["wrong"] else [])
    elif not any(f["file"].lower().endswith(".pptx") for f in row["files"]):
        row["hard"].append("no deck was made")
    _write(box / "row.json", row)
    return row


# --------------------------------------------------------------------------------------------------- the judge

class Asker:
    """The client that deck_bench/panel.py wants, for one model at one address."""
    def __init__(self, url: str):
        self.url, self.calls = url.rstrip("/"), 0

    def chat(self, model, messages, max_tokens, temperature, task_id):
        self.calls += 1
        return _get(f"{self.url}/chat/completions", {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}, timeout=600)


def sheet() -> tuple[str, dict, list[float]]:
    """The reader's sheet, its weights and its caps, from marks.md, so that there is one sheet and not two."""
    t = (HERE / "users" / "marks.md").read_text(encoding="utf-8")
    t = t[t.index("## The reader"):]
    weights = {m[1]: int(m[2]) for m in re.finditer(r"^\| ([A-Z][\w ]+?) \| (\d+) \|", t, re.MULTILINE)}
    return t, weights, sorted(float(x) for x in re.findall(r"\*\*At most (\d+)\*\*", t))


def hard_fails() -> str:
    t = (R / "docs" / "plan" / "finance" / "brief.md").read_text(encoding="utf-8")
    m = re.search(r"\*\*Hard fails\.\*\*.*?(?=\n\n\*\*)", t[t.index("## 8. Judging"):], re.DOTALL)
    return m[0]


def blind(text: str, names) -> str:
    for n in sorted({x for name in names for x in (name, name.rpartition("/")[2])}, key=len, reverse=True):
        text = re.sub(re.escape(n), "the tool", text, flags=re.IGNORECASE) if len(n) > 2 else text
    return text


def judge(row: dict, box: Path, ask: Asker, judge_name: str, names) -> dict:
    """The marks of one piece: {"quality", "hard", "say"}, or {"why"} when no usable answer came."""
    PN, out = _load("panel", HERE / "deck_bench" / "panel.py"), box / "all"
    if row["job"] not in FINANCE:
        deck = max((out / "files" / f["file"] for f in row["files"] if f["file"].lower().endswith(".pptx")), key=lambda p: p.stat().st_mtime, default=None)
        pdf = deck and next((out / "pages" / deck.relative_to(out / "files")).glob("*.pdf"), None)
        if not pdf:
            return {"quality": 0.0, "hard": [], "say": "no deck to look at"}
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            pics = PN.render(str(pdf), tmp, False, MAX_PAGES)
            got = {k: PN.ask(ask, [judge_name], PN.parts(PN.INSTR.format(who=who, prompt=decks()[row["job"]]), pics), f"compare-{k}") for k, who in PN.PERSONAS.items()}
        if not all(got.values()):
            return {"why": f"no usable marks from {', '.join(k for k, v in got.items() if not v)}"}
        return {"quality": round(sum(v["mean"] for v in got.values()) / len(got), 2), "hard": [f"{k} would not want it" for k, v in got.items() if not v["wouldwant"]],
                "say": " ".join(str(v["reason"]) for v in got.values())[:900], "suspect": [str(s)[:200] for v in got.values() for s in v["suspect_numbers"]][:12]}
    page, weights, caps = sheet()
    res, key = _read(out / "result.json", {}), _read(CASES / row["job"] / "key.json")
    pics = [p for f in row["files"] for p in sorted((out / "pages" / f["file"]).glob("page*.png"))]
    asked = "\n\n".join(f"{i}. {t['text']}" + "".join(f"\n(sent while it worked: {x})" for x in t.get("sent_meanwhile") or []) + f"\n\nThe answer:\n{t['reply'] or '(none)'}"
                        for i, t in enumerate(res.get("turns") or [], 1))
    text = "\n\n".join([
        "You are the reader. An AI tool did this work for a person; you don't know which tool. Mark it by the sheet below, hard and honestly.", page, hard_fails(),
        "# What the person asked, and the answers in the chat\n\n" + blind(asked, names),
        "# The files\n\n" + (blind(_files(row), names) or "No file was made.") +
        (f"\nThe pictures are the first {MAX_PAGES} of {len(pics)} pages." if len(pics) > MAX_PAGES else "") + "\nThe pictures that follow are their pages, in this order.",
        "# truth.md\n\n" + json.dumps({k: v for k, v in key.items()}, ensure_ascii=False),
        "Reply with ONLY JSON: {" + ", ".join(f'"{w}": 0 to 10' for w in weights) +
        ', "at most": ' + " or ".join(f"{c:g}" for c in caps) + ' or null when no cap applies, "why at most": "", "hard fails": ["which one, and the page or cell"], "say": "two sentences, and the one thing to put right first"}'])
    for _ in range(2):
        try:
            r = ask.chat(judge_name, [{"role": "user", "content": PN.parts(text, [str(p) for p in pics[:MAX_PAGES]])}], 1500, 0.2, "compare-reader")
            m = PN.parse(r["choices"][0]["message"].get("content") or "") or {}
            marks = {w: float(m[w]) for w in weights}
            cap = 10.0 if m.get("at most") is None else float(m["at most"])
        except (OSError, KeyError, IndexError, TypeError, ValueError, AttributeError):
            continue
        if all(0 <= v <= 10 for v in marks.values()) and cap in (10.0, *caps):
            return {"quality": round(min(cap, sum(weights[w] * v for w, v in marks.items()) / sum(weights.values())), 2), "marks": marks, "cap": cap,
                    "hard": [str(x)[:200] for x in m.get("hard fails") or []], "say": f"{m.get('why at most') or ''} {m.get('say') or ''}".strip()[:900]}
    return {"why": "no usable marks from the judge"}


# -------------------------------------------------------------------------------------------------- the report

def _cost(r: dict) -> float | None:
    if r.get("paid") is not None:
        return r["paid"]
    if "cost" in r:
        return r["cost"]
    c = r.get("calls") or {}
    return c["cost"] if c and not c["unpriced"] else None


def _money(x) -> str:
    return "no price" if x is None else f"{x:.2f}" if x >= 0.095 or not x else f"{x:.4f}"


def _time(s) -> str:
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def table(rows: list[dict]) -> str:
    """The two tables: one line for each model, and one for each piece. Every row given is in both."""
    def grid(head, lines):
        return "\n".join(["| " + " | ".join(head) + " |", "|---" * len(head) + "|", *("| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in x) + " |" for x in lines)])
    top = []
    for m in dict.fromkeys(r["model"] for r in rows):
        mine = [r for r in rows if r["model"] == m]
        begun = [r for r in mine if r["state"] != "not played"]
        marked = [r.get("quality") if r["state"] == "done" else 0.0 for r in begun]
        q = [x for x in marked if x is not None]
        costs = [_cost(r) for r in begun if "calls" in r or "cost" in r or "paid" in r]
        n = {s: sum(r["state"] == s for r in mine) for s in ("done", "failed", "unfinished", "not played")}
        top.append([m, f"{sum(q) / len(q):.1f}" + (f" ({len(marked) - len(q)} not judged)" if len(q) < len(marked) else "") if any(r.get("quality") is not None for r in begun) else "not judged",
                    sum(r["state"] == "done" and not r.get("hard") for r in begun), *(sum(r.get(s) or 0 for r in mine) for s in ("right", "wrong", "missing", "look")),
                    _time(sum(r.get("seconds") or 0 for r in mine)), _money(sum(c for c in costs if c is not None) if costs and None not in costs else None),
                    ", ".join(f"{v} {k}" for k, v in n.items() if v)])
    each = [[r["job"], r["model"], r["state"] + (f": {r['why'][:160]}" if r.get("why") else ""), "" if r.get("quality") is None else f"{r['quality']:.1f}", len(r.get("hard") or []) or "",
             *("" if r.get(s) is None else r[s] for s in ("right", "wrong", "missing", "look")), _time(r["seconds"]) if r.get("seconds") else "",
             "" if r["state"] == "not played" else _money(_cost(r))] for r in sorted(rows, key=lambda r: (jobs().index(r["job"]) if r["job"] in jobs() else 99, r["model"]))]
    return (grid(["Model", "Quality, of 10", "No hard fail", "Numbers right", "Wrong", "Missing", "To check", "Time, min:s", "Cost, USD", "Pieces"], top) + "\n\n" +
            grid(["Piece", "Model", "How it ended", "Quality", "Hard fails", "Right", "Wrong", "Missing", "To check", "Time", "Cost, USD"], each))


def _files(r: dict) -> str:
    return ", ".join(f["file"] + (f" ({n} page{'s' * (n != 1)})" if isinstance(n := f.get("pages"), int) else "") for f in r.get("files") or [])


def report(out: Path, plan: dict) -> str:
    rows = []
    for job, letters in plan["letters"].items():
        for letter, name in letters.items():
            box = out / "run" / job / letter
            r = _read(box / "row.json") or {"model": name, "job": job, "state": "not played", "why": ""}
            m = _read(box / "marks.json", {})
            rows.append({**r, **({"quality": m["quality"], "say": m.get("say", ""), "suspect": m.get("suspect") or []} if "quality" in m else {}),
                         "hard": [*(r.get("hard") or []), *(m.get("hard") or [])], "letter": letter, "not judged": m.get("why", "")})
    left = sum(r["state"] == "not played" for r in rows)
    cut = [_read(p, {}) for p in sorted((out / "run").glob("*/*/cut_off.json"))]
    j = plan["judge"]
    head = ["# Models on finance work", "",
            ("Paid models through testkit/live_run.py." if plan["paid"] else "Every model was a program on this computer. **Nothing here is a live result.**") +
            f" App at commit {plan['commit']}. {len(plan['letters'])} pieces for each of {len(plan['models'])} models, in shuffled order (seed {plan['seed']}), "
            f"at most {plan['minutes']:g} minutes a turn.", ""]
    head += [f"**{left} of {len(rows)} are not played yet.** The same command carries on.", ""] if left else []
    head += [f"The budget of live_run.py ended {len(cut)} piece{'s' * (len(cut) != 1)} halfway, for {_money(sum(c.get('paid') or 0 for c in cut))} USD that is in no table below.", ""] if cut else []
    if not j:
        head += ["No judge was named (--judge), so quality is not in here.", ""]
    else:
        head += [f"Judge: {j[0]}. It saw no names." + (" **It is one of the models compared, so its marks can favour itself. Don't rely on them.**" if j[0] in plan["models"] else ""), ""]
    text = "\n".join([*head, ""]) + table(rows) + "\n\n" + "\n".join([
        ("Quality counts a failed or unfinished piece as 0. A wrong number is the figure's own name with another number beside it, and no right one anywhere. "
        "\"To check\" is the figure's name and another number in one sentence: it can be right, look at it. In Arabic text only the common words are known, "
        "so a wrong number under another Arabic name counts as missing. The deck briefs have no key: the reviewers' suspect numbers stand below."),
        "The app had no internet in these runs, so no model could look anything up." + ("" if plan["paid"] else " Cost is what the app's price list says; a name that isn't in it has no price."), "", "## Each piece", ""])
    for r in rows:
        bits = [f"- wrong: {f['name']}: should be {f['want']}. \"{f['said']}\"" for f in r.get("figures") or [] if f["state"] == "wrong"]
        bits += [f"- to check: {f['name']} ({f['want']}): " + " / ".join(f"\"{x}\"" for x in f["look"]) for f in r.get("figures") or [] if f["look"]]
        missing = [f["name"] for f in r.get("figures") or [] if f["state"] == "missing"]
        bits += [f"- missing: {'; '.join(missing)}"] if missing else []
        bits += [f"- in words, for the reader: {f['name']}: {f['want']}" for f in r.get("figures") or [] if f["state"] == "in words"]
        bits += [f"- hard fail: {h}" for h in r["hard"]] + [f"- suspect number, by a reviewer: {s}" for s in r.get("suspect") or []]
        bits += [f"- judge: {r['say']}"] if r.get("say") else [f"- not judged: {r['not judged']}"] if r["not judged"] else []
        others = {k: v for k, v in ((r.get("calls") or {}).get("models") or {}).items() if k != r["model"]}
        bits += [f"- other models answered too: {', '.join(f'{k} {v} times' for k, v in others.items())}"] if others else []
        if r["state"] != "not played":
            c = r.get("calls") or {}
            text += "\n".join([f"### {r['job']}, {r['model']}: {r['state']}" + (f" ({r['why']})" if r["why"] else ""), "",
                               f"{c.get('calls', 0)} calls, {c.get('in', 0):,} tokens in, {c.get('out', 0):,} out. Files: " +
                               (_files(r) or "none") + f". Everything: run/{r['job']}/{r['letter']}", *bits, "", ""])
    (out / "report.md").write_text(text, encoding="utf-8")
    _write(out / "report.json", rows)
    return text


# ------------------------------------------------------------------------------------- calls and cost, before a paid run

def basis() -> dict:
    """{kind of work: [(calls, tokens in as counted, tokens out)]} of the live runs on record: 22 to 27 December 2026, the
    look and quality team's asks and the runs of 27 December in the ledger. Counted is what live_run.py charges, never less than real."""
    got: dict = {}
    for r in _read(R / "docs" / "plan" / "look" / "live" / "before" / "results.json", []):
        if r.get("counted_in"):
            got.setdefault({"document": "document", "report": "document", "workbook": "workbook"}.get(r["kind"], "small"), []).append((r["calls"], r["counted_in"], r["tokens_out"]))
    last: dict = {}
    for ln in (R / "docs" / "plan" / "finance" / "live_calls.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(ln)
        last[r["id"]] = r
    for tag, kind in (("case-deck-1/after", "deck"), ("case-edit-1/before", "change")):
        mine = [r for r in last.values() if r["tag"] == tag]
        got[kind] = [(len(mine), sum(r.get("counted_in", r["tokens_in"]) for r in mine), sum(r.get("counted_out", r["tokens_out"]) for r in mine))]
    return got


def estimate(names: list[str], judge_name: str, only: list[str], pages: int = 10) -> str:
    """Calls and cost of the sixteen pieces, from calls that were really counted, for each kind of file a piece asks for."""
    b, parts = basis(), []
    for job in only:
        if job in FINANCE:
            key, case = _read(CASES / job / "key.json"), _read(CASES / job / "case.json")
            parts += [d["kind"] for d in key["deliverables"]] + ["change"] * (len(case["messages"]) - 1)
        else:
            parts.append("deck")
    lines = ["Counted in live runs (calls, tokens in as live_run.py charges them, tokens out), the mean of each kind:"]
    mean = {k: [sum(x[i] for x in v) / len(v) for i in range(3)] for k, v in b.items()}
    lines += [f"  {k}: {mean[k][0]:.0f} calls, {mean[k][1]:,.0f} in, {mean[k][2]:,.0f} out, from {len(v)} run{'s' * (len(v) != 1)}; {parts.count(k)} times in these pieces" for k, v in b.items() if k in parts]
    ci = [sum(mean[k][i] for k in parts) for i in range(3)]
    top = [sum(max(x[i] for x in b[k]) for k in parts) for i in range(3)]
    lines.append(f"One model, {len(only)} pieces: about {ci[0]:.0f} calls, {ci[1] / 1e6:.1f} m tokens in, {ci[2] / 1e6:.2f} m out; with the longest run of each kind {top[0]} calls.")
    seen = [r for r in _read(R / "docs" / "plan" / "look" / "live" / "before" / "results.json", []) if r.get("cost_as_reported")]
    lines.append(f"In {len(seen)} of those runs the service's own count came to {sum(r['cost_as_reported'] for r in seen) / sum(r['cost'] for r in seen):.0%} of the cost reckoned this way, so the bill is likely lower. The cap uses the higher one.")
    total, unknown = 0.0, [n for n in [*names, *([judge_name] if judge_name else [])] if not LR.prices(n)]
    for n in names:
        rows = LR.prices(n)
        if not rows:
            lines.append(f"  {n}: no price in app/defaults/prices.json, so live_run.py refuses it")
            continue
        c = sum(p * t for p, t in zip(LR.rates(rows, int(ci[1] / ci[0])), ci[1:])) / 1e6
        hi = sum(p * t for p, t in zip(LR.rates(rows, int(top[1] / max(1, top[0]))), top[1:])) / 1e6
        total += c
        lines.append(f"  {n}: about {c:.2f} USD, up to {hi:.2f} when every piece is as long as the longest of its kind")
    if judge_name:
        fin = sum(j in FINANCE for j in only)
        calls, pics = fin + 3 * (len(only) - fin), (fin + 3 * (len(only) - fin)) * pages
        tin, rows = pics * LR.IMAGE_TOKENS * LR.PER_BYTE + calls * 12_000, LR.prices(judge_name)
        each = sum(p * t for p, t in zip(LR.rates(rows, int(tin / calls)), (tin, calls * 1500))) / 1e6 if rows else None
        lines.append(f"  the judge {judge_name}, for each model: {calls} calls with {pics} pictures ({pages} pages a piece is a guess)" +
                     (f", about {each:.2f} USD" if each is not None else ": no price in the list"))
        total += (each or 0) * len(names)
    gap = f"no price here for {', '.join(unknown)}"
    lines.append((f"Together about {total:.2f} USD" + (f" ({gap})" if unknown else "") if total else f"No total: {gap}") + f". live_run.py lets at most {LR.MAX_BUDGET - LR.MARGIN:.2f} USD through on its one ledger, and {LR.Ledger(LR.main_ledger()).spent():.2f} of it is spent.")
    return "\n".join(lines)


# ------------------------------------------------------------------------- a scripted model, to test all of the above

def standin_lines(job: str, wrong: int, miss: int) -> list[tuple[str, float, str, str]]:
    """What the stand-in says of a case: (name, value, unit, planted). Every wrong-th figure is a tenth too high, every miss-th left out."""
    out = []
    for i, f in enumerate((_read(CASES / job / "key.json") or {}).get("figures") or [] if job in FINANCE else [], 1):
        if not isinstance(f["value"], (int, float)):
            continue
        state = "wrong" if wrong and i % wrong == 0 and f["value"] else "missing" if miss and i % miss == 0 else "right"
        out.append((f["name"], round(f["value"] * 1.1, 4) if state == "wrong" else f["value"], f["unit"], state))
    return out


def _said(i: int, v: float) -> str:
    """The same number the way four countries write it."""
    s = f"{v:,.4f}".rstrip("0").rstrip(".")
    return [s, s.translate(str.maketrans(",.", ".,")), s.replace(",", " ").replace(".", ","), s.translate(str.maketrans("0123456789,.", "٠١٢٣٤٥٦٧٨٩٬٫"))][i % 4]


def standin(port: int, wrong: int, miss: int, fails_after: int) -> int:
    import shlex

    import bad_models as BM
    texts = {j: [m["text"] for m in _read(CASES / j / "case.json")["messages"]] for j in FINANCE} | {j: [t] for j, t in decks().items()}
    seen: list = []

    def script(job: str) -> str:
        rows = [(n, v, u) for n, v, u, s in standin_lines(job, wrong, miss) if s != "missing"]
        lines = [f"{n}: {_said(i, v)} {u}".strip() for i, (n, v, u) in enumerate(rows)]
        want = {d["kind"] for d in _read(CASES / job / "key.json")["deliverables"]} if job in FINANCE else {"deck"}
        py = [f"rows={rows!r}", f"lines={lines or [texts[job][0][:80]]!r}"]
        if "workbook" in want:
            py += ["from openpyxl import Workbook", "w=Workbook(); s=w.active; s.append(['Figure','Value','Unit'])", "for r in rows: s.append(list(r))", "w.save('figures.xlsx')"]
        if "document" in want:
            py += ["from docx import Document", "d=Document(); d.add_heading('The answer',1)", "for x in lines[:20]: d.add_paragraph(x)", "d.save('paper.docx')"]
        if "deck" in want:
            py += ["from pptx import Presentation", "p=Presentation()", "for k in range(0,min(len(lines),24),12):",
                   " s=p.slides.add_slide(p.slide_layouts[1]); s.shapes.title.text='The answer'; s.placeholders[1].text='\\n'.join(lines[k:k+12])", "p.save('slides.pptx')"]
        return "python3 -c " + shlex.quote("\n".join(py))

    class Model(BM.Model):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if not self.path.endswith("/chat/completions"):
                return self._json(404, {"error": {"message": "not here"}})
            msgs, names = body.get("messages") or [], {t["function"]["name"] for t in body.get("tools") or []}
            plain = [m["content"] if isinstance(m.get("content"), str) else " ".join(x.get("text", "") for x in m.get("content") or [] if isinstance(x, dict)) for m in msgs]
            if plain and "Reply with ONLY JSON" in plain[-1]:
                r = {"time_saved": 7, "accuracy": 6, "synthesis": 7, "polish": 8, "would_want": "yes", "reason": "It saves time. A scripted answer.", "defects": [], "suspect_numbers": []} \
                    if '"time_saved"' in plain[-1] else {**{w: 7 for w in sheet()[1]}, "at most": None, "why at most": "", "hard fails": [], "say": "A scripted answer."}
                return self._send(body, ("text", json.dumps(r)), names, None)
            at = [(i, j, k) for i, m in enumerate(msgs) if m["role"] == "user" for j, ts in texts.items() for k, t in enumerate(ts) if t in plain[i]]
            job, turn = (at[-1][1], at[-1][2]) if at else ("", 0)
            if job and job not in seen:
                seen.append(job)
            if fails_after and len(seen) > fails_after:
                return self._json(500, {"error": {"message": "the stand-in has broken down"}})
            if not job or len(names) <= 3:
                return self._send(body, ("text", "Finance work"), names, None)
            if turn == 0 and not any(m["role"] == "tool" for m in msgs[at[-1][0]:]):
                sh = next((n for n in ("exec_command", "shell", "bash") if n in names), "bash")
                cmd = script(job)
                return self._send(body, ("calls", [(sh, {"cmd": cmd} if sh == "exec_command" else {"command": ["bash", "-lc", cmd]} if sh == "shell" else {"command": cmd})]), names, None)
            said = [f"{n}: {_said(i, v)} {u}".strip() for i, (n, v, u, s) in enumerate(standin_lines(job, wrong, miss)) if s != "missing"]
            self._send(body, ("text", "\n".join(["Here is the answer.", *said[turn * 5:turn * 5 + 5]])), names, None)

        def do_GET(self):
            self._json(200 if self.path.endswith("/models") else 404, {"object": "list", "data": [{"id": "stand-in", "object": "model", "context_length": 131072}]})
    srv = BM.ThreadingHTTPServer(("127.0.0.1", port), Model)
    print(f"stand-in on http://127.0.0.1:{srv.server_port}/v1", flush=True)
    srv.serve_forever()
    return 0


# ------------------------------------------------------------------------------------------------------ the command

def _pair(s: str) -> tuple[str, str]:
    m = re.fullmatch(r"([^=\s][^=]*)=(https?://\S+)", s)
    if not m:
        raise SystemExit("--model and --judge want NAME=http://127.0.0.1:PORT/v1, NAME as the model is called there.")
    return m[1].strip(), m[2].rstrip("/")


def _stop(why: str) -> int:
    print(why, file=sys.stderr, flush=True)
    return 2


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", action="append", default=[], metavar="NAME=URL")
    ap.add_argument("--judge", default="", metavar="NAME=URL")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--paid", action="store_true")
    ap.add_argument("--door", type=int, default=8920, help="the port of live_run.py, for --paid")
    ap.add_argument("--only", default="")
    ap.add_argument("--minutes", type=float, default=240)
    ap.add_argument("--at-most", type=int, default=0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--again", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--jobs", action="store_true")
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--stand-in", type=int, metavar="PORT")
    ap.add_argument("--wrong", type=int, default=0, help="the stand-in makes every Nth figure wrong")
    ap.add_argument("--miss", type=int, default=0, help="the stand-in leaves every Nth figure out")
    ap.add_argument("--fails-after", type=int, default=0, help="the stand-in breaks down after N pieces")
    a = ap.parse_args(argv)
    if a.jobs:
        print("\n".join(jobs()))
        return 0
    if a.stand_in is not None:
        return standin(a.stand_in, a.wrong, a.miss, a.fails_after)
    only = [x.strip() for x in a.only.split(",") if x.strip()] or jobs()
    if unknown := [x for x in only if x not in jobs()]:
        return _stop(f"No such piece: {', '.join(unknown)}. --jobs lists them.")
    if a.estimate:
        print(estimate([m.partition("=")[0] for m in a.model], a.judge.partition("=")[0], only))
        return 0
    if not a.out or not (a.model or a.report):
        ap.error("--out and at least one --model are needed")
    pairs, judge_at = [_pair(m) for m in a.model], _pair(a.judge) if a.judge else None
    models, out = dict(pairs), a.out.resolve()
    if len(models) < len(pairs):
        return _stop("Two models have the same name. Each needs its own.")
    for name, url in [*pairs, *([judge_at] if judge_at else [])]:
        if why := refused(url, a.paid):
            return _stop(f"{name}: {why}")
        if _here(url) and not a.paid and _door(url):
            return _stop(f"{name}: live_run.py answers at this address, and it passes calls on to a paid model. It is refused without --paid. Nothing was called.")
    if a.report:
        plan = _read(out / "plan.json")
        if not plan:
            return _stop(f"There is no run in {out}.")
        print(report(out, plan))
        return 0
    door = f"http://127.0.0.1:{a.door}" if a.paid else ""

    def at(url: str) -> tuple[str, str]:                     # the address that is called, and the door when it is one
        return (f"{door}/v1", door) if not _here(url) or (door and url == f"{door}/v1") else (url, "")
    if door and any(at(u)[1] for u in [*models.values(), *([judge_at[1]] if judge_at else [])]) and not _door(door):
        return _stop(f"testkit/live_run.py doesn't answer on port {a.door}. Start it first; it holds the key, the ledger and the cap. Nothing was called.")

    plan = {"models": models, "judge": list(judge_at) if judge_at else None, "paid": a.paid, "minutes": a.minutes, "seed": a.seed}
    old = _read(out / "plan.json")
    if old:
        if bad := [k for k in ("models", "minutes", "seed", "paid") if old[k] != plan[k]] + (["pieces"] if a.only and set(only) != set(old["letters"]) else []):
            return _stop(f"{out} holds a run with other {', '.join(bad)}. Give the same ones to carry on, or a new --out.")
        plan = {**old, "judge": plan["judge"] or old["judge"]}
    elif out.exists() and any(out.iterdir()):
        return _stop(f"{out} is not empty and holds no run.")
    else:
        rnd, letters = random.Random(a.seed), {}
        for j in only:
            names = rnd.sample(list(models), len(models))
            letters[j] = {f"{chr(65 + i % 26)}{i // 26 or ''}": n for i, n in enumerate(names)}
        order = [[j, x] for j in only for x in letters[j]]
        rnd.shuffle(order)
        commit = subprocess.run(["git", "-C", str(R), "rev-parse", "--short", "HEAD"], check=False, capture_output=True, text=True).stdout.strip()
        plan |= {"letters": letters, "order": order, "commit": commit, "stamp": time.strftime("%m%d%H%M%S")}
        (out / "run").mkdir(parents=True)
    _write(out / "plan.json", plan)
    judge_at, played, stopped = plan["judge"], 0, ""
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))        # the app that is running ends with this script
    try:
        for n, (job, letter) in enumerate(plan["order"], 1):
            box, name = out / "run" / job / letter, plan["letters"][job][letter]
            row = _read(box / "row.json")
            if row and not (a.again and row["state"] != "done"):
                continue
            if a.at_most and played >= a.at_most:
                break
            if box.exists():                                 # cut off, or played again: the old one is kept beside it
                box.rename(next(p for i in range(1, 1000) if not (p := box.with_name(f"{letter}-old{i}")).exists()))
            box.mkdir(parents=True)
            url, way = at(plan["models"][name])
            if way and (d := _door(way)) and (d["fails"] >= LR.MAX_FAILS or d["spent"] >= d["cap"] - 0.01):
                stopped = "live_run.py lets no more calls through: the budget is used up, or three calls in a row failed. The same command carries on once it does."
                box.rmdir()
                break
            row = play(job, name, url, box, plan["minutes"], f"{job}/{letter}-{plan['stamp']}", way)
            played += 1
            if way and row["state"] != "done" and (e := box / "all" / "events.json").exists() and SHUT in e.read_text(encoding="utf-8", errors="replace"):
                (box / "row.json").rename(box / "cut_off.json")          # the budget ended it, not the model: it is no failure, and is played again
                stopped = f"The budget of live_run.py ended {job}. It doesn't count as a failure; the same command plays it again once there is room."
                break
            print(f"{n} of {len(plan['order'])}: {job} {letter}: {row['state']}, {_time(row['seconds'])}, {row['calls']['calls']} calls" + (f" ({row['why'][:120]})" if row["why"] else ""), flush=True)
        if judge_at:
            url, way = at(judge_at[1])
            ask, rest = Asker(url), [b for j, x in plan["order"] if (b := out / "run" / j / x) and (_read(b / "row.json") or {}).get("state") == "done" and "quality" not in _read(b / "marks.json", {})]
            random.Random(plan["seed"] + 1).shuffle(rest)
            if way and rest:
                _get(f"{way}/tag", {"tag": f"judge/{plan['stamp']}"})
            for box in rest:
                _write(box / "marks.json", judge(_read(box / "row.json"), box, ask, judge_at[0], list(plan["models"])))
    except KeyboardInterrupt:
        stopped = "Stopped. The same command carries on."
    finally:
        text = report(out, plan)
    print("\n" + text[text.index("| Model"):text.index("\n\nQuality counts")] + f"\n\n{out / 'report.md'}")
    if stopped:
        return _stop(stopped)
    if left := sum(not (out / "run" / j / x / "row.json").exists() for j, x in plan["order"]):
        print(f"{left} of {len(plan['order'])} pieces are not played yet. The same command carries on.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
