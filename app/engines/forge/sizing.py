"""Market sizes that reconcile: the bands of a sizing exhibit nest, and the arithmetic a slide states holds.

Release report, Nov 2026 (a TAM, SAM and SOM slide for SME lending in Egypt). The slide was clean and still wrong:
the title said "demand is US$190bn, but banks hold only US$11.6bn, so a US$46bn gap remains" (190 less 11.6 is not 46),
and the SOM (the microfinance portfolio) was not a part of the SAM (bank credit). Nothing checked either.

    msgs = slide_checks(slides, sizing_asked=True)   # {slide no: ["SAM US$11.6bn and SOM US$2.0bn do not nest: ..."]}
    notes = fact_notes(facts)                         # the same checks on the facts the planner gets
    failures = deck_failures(path)                    # rule P34 on a built .pptx (a hand edit is caught too)

What is checked, only where the figures clearly refer to one quantity in one unit (false positives stay low):
- bands nest: TAM, SAM, SOM (or the stages of a funnel, widest first) each no larger than the band above, in one
  currency (or converted at the rate the slide states), and each band a part of the one above: a SOM drawn from a
  different lender group than the SAM (microfinance against bank credit) is not a part of it;
- a gap in one sentence with its two figures: "A, but B, so a Z gap" holds when A less B is Z;
- a share: "B is P% of C" holds when B / C is P%, and "Nx" multiples the same way;
- a conversion: "US$11.6bn (EGP 630bn)" holds at the rate the slide states ("EGP 54.2 per US$");
- a sized market that shows no figures (the request asked for a sized market) fails: size it from labelled
  assumptions instead (assumption_facts());
- one basis for every band: a stock (outstanding at a date) against a flow (per year) does not nest (basis_issues()).
Every value is compared within the rounding it is shown with.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from engines.forge.common import a_check

# ------------------------------------------------------------------ amounts
_CUR_WORDS = {
    "us$": "USD", "usd": "USD", "$": "USD", "dollars": "USD", "us dollars": "USD",
    "egp": "EGP", "e£": "EGP", "le": "EGP", "egyptian pounds": "EGP",
    "eur": "EUR", "€": "EUR", "euros": "EUR", "gbp": "GBP", "£": "GBP", "sar": "SAR", "aed": "AED", "ngn": "NGN",
    "₦": "NGN", "kes": "KES", "ksh": "KES", "zar": "ZAR", "inr": "INR", "₹": "INR", "rs": "INR", "pkr": "PKR",
    "mad": "MAD", "try": "TRY", "jpy": "JPY", "¥": "JPY", "cny": "CNY", "rmb": "CNY", "brl": "BRL", "r$": "BRL",
    "idr": "IDR", "rp": "IDR", "vnd": "VND", "php": "PHP", "₱": "PHP", "ghs": "GHS", "qar": "QAR", "kwd": "KWD",
}
_PRE = r"US\$|USD|R\$|E£|EGP|EUR|GBP|SAR|AED|NGN|KES|KSh|ZAR|INR|PKR|MAD|JPY|CNY|RMB|BRL|IDR|VND|PHP|GHS|QAR|KWD|Rs\.?|Rp|LE|[$€£₦₹¥₱]"
_POST = r"USD|EGP|EUR|GBP|SAR|AED|NGN|KES|ZAR|INR|PKR|MAD|JPY|CNY|BRL|IDR|VND|PHP|GHS|QAR|KWD|dollars|euros"
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "mm": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9,
          "billion": 1e9, "tn": 1e12, "trn": 1e12, "trillion": 1e12, "t": 1e12}
_SC = r"tn|trn|trillion|bn|billion|mn|mm|million|thousand|[kKmMbBtT]"
_NUM = r"\d[\d,]*(?:\.\d+)?"
_MONEY = re.compile(
    rf"(?<![\w.])(?P<pre>{_PRE})\s?(?P<n1>{_NUM})\s?(?P<s1>{_SC})?(?![\w])"
    rf"|(?<![\w.$])(?P<n2>{_NUM})\s?(?P<s2>{_SC})?\s?(?P<post>{_POST})\b")
_RATE = [   # local currency per US dollar, as slides write it
    re.compile(rf"(?P<loc>{_PRE})\s?(?P<r>{_NUM})\s*(?:per|/|to|a|=)\s*(?:one\s+|1\s+)?(?:US\$|USD|\$|US dollar|dollar)", re.I),
    re.compile(rf"(?P<r>{_NUM})\s*(?P<loc>{_POST})\s*(?:per|/|to|=)\s*(?:one\s+|1\s+)?(?:US\$|USD|\$|dollar)", re.I),
    re.compile(rf"(?:US\$|USD|\$)\s?1\s*(?:=|:|buys)\s*(?P<loc>{_PRE})\s?(?P<r>{_NUM})", re.I),
    re.compile(rf"(?:USD|US\$)\s?/\s?(?P<loc>{_POST})\s*(?:of|at|=|:)?\s*(?P<r>{_NUM})", re.I),
    re.compile(rf"(?P<loc>{_POST})\s?/\s?(?:USD|US\$)\s*(?:of|at|=|:)?\s*(?P<r>{_NUM})", re.I),
]


@dataclass
class Amount:
    value: float      # in currency units
    cur: str          # ISO code
    start: int
    end: int
    raw: str
    hu: float         # half a unit of the last digit shown, in currency units (the rounding it is shown with)


def _cur(tok: str) -> str:
    t = (tok or "").strip().rstrip(".").lower()
    return _CUR_WORDS.get(t, t.upper())


def _num(s: str) -> tuple[float, int]:
    s = s.replace(",", "")
    return float(s), len(s.split(".")[1]) if "." in s else 0


def rates(text: str) -> dict[str, tuple[float, float]]:
    """{currency: (local units per US dollar, half a unit of the rate's last digit)} the text states."""
    out: dict[str, tuple[float, float]] = {}
    for rx in _RATE:
        for m in rx.finditer(text or ""):
            loc = _cur(m.group("loc"))
            if loc == "USD":
                continue
            v, d = _num(m.group("r"))
            if v <= 0:
                continue
            hu = 0.5 * 10 ** -d
            if v < 1 and loc not in out:              # "USD/EGP 0.018": dollars per local unit
                v, hu = 1 / v, hu / v / v
            out.setdefault(loc, (v, hu))
    return out


def _rate_spans(text: str) -> list[tuple[int, int]]:
    return [m.span() for rx in _RATE for m in rx.finditer(text or "")]


def amounts(text: str) -> list[Amount]:
    """Money amounts with their currency, value and shown rounding; exchange rates are not amounts."""
    text = text or ""
    skip = _rate_spans(text)
    out = []
    for m in _MONEY.finditer(text):
        if any(a <= m.start() < b or a < m.end() <= b for a, b in skip):
            continue
        num, sc, cur = (m.group("n1"), m.group("s1"), m.group("pre")) if m.group("n1") else \
            (m.group("n2"), m.group("s2"), m.group("post"))
        v, d = _num(num)
        mult = _SCALE.get((sc or "").lower(), 1.0)
        if sc and sc in ("T", "t") and not m.group("n1"):
            continue                                       # "5t" with a trailing code: too ambiguous
        out.append(Amount(v * mult, _cur(cur), m.start(), m.end(), m.group(0).strip(), 0.5 * 10 ** -d * mult))
    return out


def fmt(v: float, cur: str = "USD") -> str:
    """A value the way a slide writes it: US$178bn, US$1.9bn, EGP 630bn."""
    sym = "US$" if cur == "USD" else f"{cur} "
    a = abs(v)
    for div, suf in ((1e12, "tn"), (1e9, "bn"), (1e6, "m"), (1e3, "k")):
        if a >= div:
            x = v / div
            return f"{sym}{x:,.1f}{suf}".replace(".0" + suf, suf) if x < 100 else f"{sym}{x:,.0f}{suf}"
    return f"{sym}{v:,.0f}"


def _in_usd(a: Amount, fx: dict) -> tuple[float, float] | None:
    if a.cur == "USD":
        return a.value, a.hu
    if a.cur in fx:
        r, rh = fx[a.cur]
        v = a.value / r
        return v, a.hu / r + v * rh / r
    return None


def _common(xs: list, fx: dict) -> list[tuple[float, float]] | None:
    """The amounts in one unit: their own currency when they share one, else US dollars at the stated rates."""
    if len({x.cur for x in xs}) == 1:
        return [(x.value, x.hu) for x in xs]
    got = [_in_usd(x, fx) for x in xs]
    return None if any(g is None for g in got) else got


def _same_unit(a: Amount, b: Amount, fx: dict) -> tuple[float, float, float, float] | None:
    """(a, a's rounding, b, b's rounding) in one currency, or None when they cannot be compared."""
    c = _common([a, b], fx)
    return (c[0][0], c[0][1], c[1][0], c[1][1]) if c else None


# ------------------------------------------------------------------ text checks
_SENT = re.compile(r"(?<=[.!?;])\s+(?=[A-Z(\"'*])|\n+")
_GAP_AFTER = re.compile(r"^(?:[\s,]*[A-Za-z'-]+){0,4}?[\s,]*\b(gap|shortfall|unmet|unfunded|unserved)\b", re.I)
_GAP_BEFORE = re.compile(r"\b(gap|shortfall)\s+(?:of|is|was|at|stands at|remains at|totals|=)\s*"
                         r"(?:about|around|roughly|nearly|some|an estimated|~)?\s*$", re.I)
_LESS = re.compile(r"(?i)\b(?:less|minus|between|from|against|versus|vs|with|of|is)\b|[(:=\u2212\u2013-]")   # what ties a gap to figures after it
_COMPARE = re.compile(r"(?i)\b(?:larger|bigger|greater|smaller|higher|lower|more|less|fewer) than\b|\bdwarfs?\b|"
                      r"\bexceeds?\b|\btimes\b")


def sentences(text: str) -> list[str]:
    t = re.sub(r"\*\*|\^\d+|\[\d+\]", "", text or "")
    return [s.strip() for s in _SENT.split(t) if s and s.strip()]


def _tol(*hus: float, rel: float = 0.0, base: float = 0.0) -> float:
    return sum(hus) + rel * abs(base) + 1e-9


def gap_issues(sentence: str, fx: dict) -> list[str]:
    """'A ... B ... a Z gap': Z is A less B (only with exactly two other figures in the sentence, one unit)."""
    am = amounts(sentence)
    out = []
    for z in am:
        after = sentence[z.end:z.end + 60]
        before = sentence[max(0, z.start - 40):z.start]
        gb = _GAP_BEFORE.search(before)
        if gb and amounts(before[:gb.start()]) and len(before[:gb.start()].split()) <= 5 and \
                not re.search(r"[.;:]", before[amounts(before[:gb.start()])[-1].end:gb.start()]):
            gb = None                                  # "US$46bn gap is US$190bn less ...": the gap is the first one
        if not (_GAP_AFTER.match(after) or gb):
            continue
        others = [a for a in am if a is not z and _same_unit(a, z, fx)]
        if len(others) != 2 or _COMPARE.search(sentence):
            continue                                   # "a gap larger than A and B" compares, it does not subtract
        if all(a.start > z.start for a in others) and not _LESS.search(sentence[z.end:max(a.start for a in others)]):
            continue                                   # "funds the Z gap, pays 6.5x above A, and B waits in escrow": three terms
        c = _common([z] + others, fx)
        if not c:
            continue
        (zv, zh), x, y = c[0], c[1], c[2]
        (av, ah, a), (bv, bh, b) = sorted([(x[0], x[1], others[0]), (y[0], y[1], others[1])], key=lambda t: -t[0])
        diff = av - bv
        if abs(diff - zv) > _tol(ah, bh, zh, rel=0.01, base=av):
            unit = a.cur if len({z.cur, a.cur, b.cur}) == 1 else "USD"
            out.append(f"'{sentence[:160]}': {a.raw} less {b.raw} is {fmt(diff, unit)}, not the {z.raw} gap it "
                       f"states. State the gap these two figures give, or name the figure the {z.raw} gap is "
                       "measured against and show that one instead")
    return out


_PCT = re.compile(r"(?P<cmp>more than|over|above|at least|less than|under|below|about|around|roughly|nearly|almost|"
                  r"approximately|some|~)?\s*(?P<p>\d+(?:\.\d+)?)\s?%\s+of\s+(?:the\s+|all\s+|its\s+)?", re.I)
_MULT = re.compile(r"(?P<cmp>more than|over|about|around|roughly|nearly|almost|some|~)?\s*(?P<p>\d+(?:\.\d+)?)\s?"
                   r"(?:x|×|times)\s+(?:the\s+|as (?:large|big) as\s+(?:the\s+)?|larger than\s+(?:the\s+)?)?", re.I)


def _ref_after(sentence: str, pos: int, fx, tiers: dict) -> Amount | None:
    """The figure a share refers to: an amount right after 'of' (no more than 5 words on), or a band named there."""
    tail = sentence[pos:pos + 70]
    am = [a for a in amounts(tail) if len(tail[:a.start].split()) <= 5]
    if am:
        a = am[0]
        return Amount(a.value, a.cur, pos + a.start, pos + a.end, a.raw, a.hu)
    words = re.sub(r"[^\w ]", " ", tail.lower()).split()[:4]
    for name, t in tiers.items():
        if t.get("amount") is None:
            continue
        lab = [w for w in re.sub(r"[^\w ]", " ", (t.get("label") or "").lower()).split() if w != name.lower()]
        if words and (words[0] == name.lower() or (lab and words[:len(lab)] == lab[:len(words)] and len(lab) <= 4
                                                   and len(words) >= min(2, len(lab)))):
            return t["amount"]
    return None


def _ref_before(sentence: str, pos: int, tiers: dict) -> Amount | None:
    am = [a for a in amounts(sentence[:pos])]
    if am:
        return am[-1]
    names = re.findall(r"\b(TAM|SAM|SOM)\b", sentence[:pos])
    if names and tiers.get(names[-1], {}).get("amount") is not None:
        return tiers[names[-1]]["amount"]
    return None


def _scaled(raw: str, k: float) -> str | None:
    """'$1.42B' scaled by k in the form it is written: ('$1.42B', 0.55) -> '$0.78B'."""
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)", raw or "")
    if not m:
        return None
    v = float(m.group(1).replace(",", "")) * k
    d = len(m.group(1).split(".")[1]) if "." in m.group(1) else 0
    d = d or (1 if v < 10 else 0)
    num = f"{v:,.{d}f}" if "," in m.group(1) or v >= 1000 else f"{v:.{d}f}"
    return raw[:m.start()] + num + raw[m.end():]


def share_issues(sentence: str, fx: dict, tiers: dict | None = None) -> list[str]:
    """'B, P% of C' and 'B is N times C': P is B / C (within the rounding shown; 'about' and 'over' read as such)."""
    tiers = tiers or {}
    out = []
    for rx, kind in ((_PCT, "%"), (_MULT, "x")):
        for m in rx.finditer(sentence):
            c = _ref_after(sentence, m.end(), fx, tiers)
            b = _ref_before(sentence, m.start("p"), tiers)
            if not (b and c) or b.raw == c.raw:
                continue
            u = _same_unit(b, c, fx)
            if not u or u[2] <= 0:
                continue
            bv, bh, cv, ch = u
            p, d = _num(m.group("p"))
            if kind == "x" and re.match(r"on\b", sentence[m.end():]):
                continue                             # "pays 6.5x on EBITDA above C": a price for something, not B against C
            if kind == "x" and hasattr(b, "end") and re.search(r"\bat\s+(?:[\w-]+\s+){0,3}$", sentence[b.end:m.start("p")], re.I):
                # "EBITDA of B at the same 6.5x is C": B times the multiple (live deck, 27 Dec 2026: 97m at 6.5x is 632m was
                # called wrong, under a deck that had it right)
                if abs(bv * p - cv) > p * bh + ch + bv * 0.5 * 10 ** -d + 0.01 * cv:
                    out.append(f"'{sentence[:160]}': {b.raw} at {m.group('p')}x is {fmt(bv * p, b.cur if b.cur == c.cur else 'USD')}, not "
                               f"{c.raw}. Fix the multiple or the figures so they agree")
                continue
            got = bv / cv * (100 if kind == "%" else 1)
            per = [re.match(r"\s*(?:/\s*(?:share|sh)\b|per\s+(?:share|unit|tonne|ton|unit))", sentence[a.end:a.end + 14], re.I)
                   for a in (b, c) if hasattr(a, "end")]
            if any(per):
                continue                             # a per-share price beside a total: not the two terms of the ratio
            if kind == "x" and not (0.05 <= got <= 500) and p >= 0.1:
                continue                             # "12x EBITDA of $329M" after a share price: the multiple's terms are not both on the page
            spread = got * (bh / max(bv, 1e-9) + ch / max(cv, 1e-9))
            tol = 0.5 * 10 ** -d + spread + (0.02 if kind == "%" else 0.05) * max(p, got)
            cmp_ = (m.group("cmp") or "").lower()
            if cmp_ in ("about", "around", "roughly", "nearly", "almost", "approximately", "some", "~"):
                tol *= 2
            if cmp_ in ("more than", "over", "above", "at least"):
                bad = got < p - tol
            elif cmp_ in ("less than", "under", "below"):
                bad = got > p + tol
            else:
                bad = abs(got - p) > tol
            if bad:
                shown = f"{got:.1f}% of" if kind == "%" else f"{got:.1f}x"
                what = "share" if kind == "%" else "multiple"
                said = f"{m.group('p')}{kind}" + (" of" if kind == "%" else "")
                alt = _scaled(b.raw, p / got) if got > 0 else None
                out.append(f"'{sentence[:160]}': {b.raw} is {shown} {c.raw}, not {m.group('p')}{kind}"
                           + (f"; {said} {c.raw} would be {alt}" if alt else "")
                           + f". Fix the {what} or the figures so they agree")
    return out


def conversion_issues(sentence: str, fx: dict) -> list[str]:
    """'US$11.6bn (EGP 630bn)': the two figures agree at the rate the slide states."""
    am = amounts(sentence)
    out = []
    for x, y in zip(am, am[1:]):
        if x.cur == y.cur:
            continue
        between = sentence[x.end:y.start]
        if not re.fullmatch(r"\s*(?:\(|,?\s*or\s+|/\s*|\s*=\s*)\s*(?:~|about|around|c\.|approx\.?|roughly)?\s*", between) \
                and not re.fullmatch(r"[^()$€£\d]{0,80}\(\s*(?:~|about|around|c\.|approx\.?)?\s*", between):
            continue
        a, b = _in_usd(x, fx), _in_usd(y, fx)
        if not (a and b):
            continue
        if abs(a[0] - b[0]) > _tol(a[1], b[1], rel=0.01, base=max(a[0], b[0])):
            loc = x if x.cur != "USD" else y
            usd = y if loc is x else x
            r = fx[loc.cur][0]
            out.append(f"'{sentence[:160]}': {loc.raw} at {loc.cur} {r:g} per US$ is {fmt(loc.value / r)}, not "
                       f"{usd.raw}. Convert at the rate the slide states")
    return out


def text_issues(texts: list[str], tiers: dict | None = None, fx: dict | None = None) -> list[str]:
    fx = fx if fx is not None else rates(" \n".join(texts))
    out: list[str] = []
    for t in texts:
        for s in sentences(t):
            for msg in gap_issues(s, fx) + share_issues(s, fx, tiers) + conversion_issues(s, fx):
                if msg not in out:
                    out.append(msg)
    return out


# ------------------------------------------------------------------ bands
TIER = re.compile(r"\b(TAM|SAM|SOM)\b")
ORDER = ["TAM", "SAM", "SOM"]
NAMES = {"TAM": "total addressable market", "SAM": "serviceable market", "SOM": "obtainable market"}
WHAT = {"banks": "bank credit", "microfinance": "microfinance", "fintech": "fintech lending",
        "non-bank lenders": "non-bank lending", "leasing": "leasing", "factoring": "factoring",
        "informal lenders": "informal lending"}
# who lends or sells: a band drawn from one group is not a part of a band drawn from another
PROVIDERS = {
    "banks": re.compile(r"(?<!non-)(?<!non )\bbank(?:s|ing)?\b(?![- ]?(?:of|statistics)\b)", re.I),
    "microfinance": re.compile(r"\bmicro-?financ\w*|\bMFIs?\b|\bmicro-?lend\w*", re.I),
    "fintech": re.compile(r"\bfin-?techs?\b|\bdigital lenders?\b|\bBNPL\b", re.I),
    "non-bank lenders": re.compile(r"\bnon-?bank\w*|\bNBFIs?\b|\bNBFCs?\b", re.I),
    "leasing": re.compile(r"\bleasing\b", re.I),
    "factoring": re.compile(r"\bfactoring\b", re.I),
    "informal lenders": re.compile(r"\binformal (?:lend\w*|credit|financ\w*)|\bmoney-?lenders?\b", re.I),
}
_NOT_PROVIDER = re.compile(r"(?i)\b(?:world|central|national|development|investment|african|asian|european|"
                           r"inter-american|reserve) bank\b(?: of [A-Z]\w+)?|\bbank of [A-Z]\w+")
_PART_OF = re.compile(r"(?i)\b(?:share|slice|part|portion|subset|fraction) of\b|\bof (?:the )?(?:SAM|TAM)\b|"
                      r"\bwithin\b|\binside\b|%\s*of\b")


def defining(text: str) -> str:
    """The clause that says what a band is: up to the first ';', ' - ', a sentence end or an aside in brackets."""
    t = re.sub(r"\([^)]*\)", " ", re.sub(r"\*\*", "", text or ""))
    t = re.split(r";|\s[-–—]\s|(?<=[a-z0-9%)])\.\s+(?=[A-Z])", t)[0]
    return re.sub(r"\s+", " ", t).strip()


def providers(text: str) -> set[str]:
    t = _NOT_PROVIDER.sub(" ", text or "")
    return {k for k, rx in PROVIDERS.items() if rx.search(t)}


def _tier_from(label: str, value, body: str) -> dict:
    amt = None
    for src in (value, label, body):
        if isinstance(src, (int, float)) and not isinstance(src, bool):
            continue
        am = amounts(str(src or ""))
        if am:
            amt = am[0]
            break
    lab = TIER.sub("", re.sub(r"\*\*", "", str(label or ""))).strip(" :-=–")
    if amt is not None:
        lab = lab.replace(amt.raw, "").strip(" :-=–,")
    return {"label": lab, "amount": amt, "text": str(body or ""),
            "define": " ".join(x for x in (lab, defining(str(body or "")) if body else "") if x)}


def _scan(text: str) -> dict:
    """Bands named in one line: 'TAM = US$190bn. Egypt's 3.86m MSMEs need ...', 'US$190bn TAM: total demand'."""
    found: dict = {}
    hits = list(TIER.finditer(text or ""))
    for i, m in enumerate(hits):
        end = hits[i + 1].start() if i + 1 < len(hits) else len(text)
        seg = text[m.end():end]
        am = [a for a in amounts(seg)]
        pre_from = hits[i - 1].end() if i else 0
        amt = None
        if am and len(seg[:am[0].start].split()) <= 3:
            amt = am[0]
            rest = seg[am[0].end:]
        else:
            before = amounts(text[pre_from:m.start()])
            if before and len(text[pre_from:m.start()][before[-1].end:].split()) <= 1:
                amt = before[-1]
            rest = seg
        lab = re.split(r"[.;:(]|\s[-–—]\s", rest.strip(" :=-–"), maxsplit=1)[0].strip() if not am or amt is not am[0] \
            else ""
        rest = re.sub(r"^\s*\([^)]*\)", "", rest).strip(" :=-–,")
        found.setdefault(m.group(1), {"label": lab[:60], "amount": amt, "text": rest,
                                      "define": defining(rest) or lab})
    return found


def tiers_from_slide(sl: dict) -> list[tuple[str, dict]]:
    """The bands of a sizing exhibit on a slide, widest first: TAM, SAM, SOM by name (stages, items, rows, chart
    categories or a line that names them), else the stages of a funnel."""
    named: dict = {}
    funnel: list[tuple[str, dict]] = []

    def walk(node):
        if isinstance(node, dict):
            if (node.get("type") in ("market_sizing", "tam_sam_som") or node.get("archetype") in (
                    "market_sizing", "tam_sam_som")) and node.get("unit"):
                # the diagram's own tiers: a number and the diagram's unit ({"value": 56.8} in "US$bn"). Read as
                # "56.8" alone they carried no figure, and a live revision was flagged for unsized bands.
                from .diagrams.sizing import money
                for t in node.get("tiers") or node.get("levels") or []:
                    if not isinstance(t, dict) or not isinstance(t.get("value"), (int, float)):
                        continue
                    lab = str(t.get("label") or t.get("name") or "")
                    m = TIER.search(lab)
                    if m and m.group(1) not in named:
                        v = float(t["value"])
                        named[m.group(1)] = _tier_from(lab, money(v, str(node["unit"]), 1 if v < 100 else 0),
                                                       t.get("basis") or t.get("text") or "")
            if node.get("type") == "funnel" or (node is sl and sl.get("archetype") == "funnel"):
                for st in node.get("stages") or []:
                    if isinstance(st, dict):
                        t = _tier_from(st.get("label") or st.get("title") or "", st.get("value"),
                                       st.get("text") or st.get("detail") or "")
                        funnel.append((str(st.get("label") or ""), t))
            lab = str(node.get("label") or node.get("title") or node.get("name") or node.get("lead") or "")
            val = node.get("value")
            m = TIER.search(lab) or (TIER.search(str(val)) if isinstance(val, str) else None)
            if m and m.group(1) not in named:
                named[m.group(1)] = _tier_from(lab, val, node.get("text") or node.get("detail") or node.get("body")
                                               or "")
            ch = node.get("chart")
            if isinstance(ch, dict):
                cats = [str(c) for c in ch.get("categories") or []]
                ser = (ch.get("series") or [{}])[0] if isinstance((ch.get("series") or [{}])[0], dict) else {}
                vals = ser.get("values") or []
                unit = str(ch.get("unit") or ser.get("name") or "")
                um = re.search(rf"({_PRE}|{_POST})\s*({_SC})?", unit)
                for c, v in zip(cats, vals):
                    tm = TIER.search(c)
                    if tm and um and isinstance(v, (int, float)) and tm.group(1) not in named:
                        mult = _SCALE.get((um.group(2) or "").lower(), 1.0)
                        named[tm.group(1)] = {"label": TIER.sub("", c).strip(" :-"), "text": "",
                                              "define": TIER.sub("", c).strip(" :-"),
                                              "amount": Amount(float(v) * mult, _cur(um.group(1)), 0, 0,
                                                               f"{v:g} {unit}", 0.5 * mult)}
            for k, v in node.items():
                if k not in ("prov", "notes", "title_prov", "source", "footnotes"):
                    walk(v)
        elif isinstance(node, list):
            if node and all(isinstance(x, (str, int, float)) or isinstance(x, dict) for x in node) and node and \
                    isinstance(node[0], str) and TIER.fullmatch(str(node[0]).strip()):
                body = " ".join(str(x.get("text") if isinstance(x, dict) else x) for x in node[1:])
                named.setdefault(node[0].strip(), _tier_from(node[0], body, body))
            for v in node:
                walk(v)
    walk(sl)
    if not named:                                  # a line that names the bands: "TAM US$190bn, SAM ..."
        for t in [str(x) for x in _texts(sl)]:
            for k, v in _scan(t).items():
                named.setdefault(k, v)
    if len(named) >= 2:
        return [(k, named[k]) for k in ORDER if k in named]
    return funnel if len(funnel) >= 2 else []


def _texts(node) -> list[str]:
    out = []
    if isinstance(node, str):
        out.append(node)
    elif isinstance(node, dict):
        for k, v in node.items():
            if k not in ("prov", "notes", "node", "id", "archetype", "layout", "look", "kind", "title_prov", "type",
                         "icon", "highlight_categories", "_qa"):
                out += _texts(v)
    elif isinstance(node, list):
        for v in node:
            out += _texts(v)
    return out


def tier_issues(tiers: list[tuple[str, dict]], fx: dict, sizing_asked: bool = False) -> list[str]:
    out = []
    empty = [n for n, t in tiers if t.get("amount") is None]
    if sizing_asked and tiers and empty:
        names = ", ".join(empty)
        out.append(f"the request asks for a sized market and {'the bands' if len(empty) > 1 else 'the band'} "
                   f"({names}) carry no figure. Size every band: with the sourced figures, or from the assumption "
                   "facts with the method in a footnote and each estimate labelled as one. A slide that says the "
                   "market is not sized is not the answer")
        if len(empty) == len(tiers):
            return out
    for (un, up), (ln, lo) in zip(tiers, tiers[1:]):
        a, b = up.get("amount"), lo.get("amount")
        uname = un if un in NAMES else f"'{un}'"
        lname = ln if ln in NAMES else f"'{ln}'"
        if a is not None and b is not None:
            u = _same_unit(a, b, fx)
            if u and u[2] > u[0] + u[1] + u[3]:
                out.append(f"{uname} {a.raw} and {lname} {b.raw} do not nest: {lname} is larger than {uname}. Each "
                           f"band must be no larger than the one above; pick a {lname} inside {uname}")
                continue
        pu, pl = providers(up.get("define") or ""), providers(lo.get("define") or "")
        if pu and pl and not (pu & pl) and not _PART_OF.search(lo.get("define") or ""):
            what_l = " and ".join(WHAT[x] for x in sorted(pl))
            what_u = " and ".join(WHAT[x] for x in sorted(pu))
            out.append(f"{uname} {a.raw if a else ''} and {lname} {b.raw if b else ''}".replace("  ", " ")
                       + f" do not nest: {lname} is {what_l}, not a part of {what_u} ({uname}). Pick a {lname} "
                       f"inside {uname} (a share of {what_u}), or define {uname} so it contains {lname}, and say on "
                       "the slide what each band is a part of")
    return out


# ------------------------------------------------------------------ one basis for every band
# Phase 3 (a real slide, Nov 2026): TAM was "US$13.4bn credit outstanding plus the US$43.4bn gap" and SAM "the MSME
# lending and financing market in 2026, growing 13.8% a year"; the footnote said "TAM is a stock of credit plus the
# measured gap; SAM is annual market size". A stock and a yearly flow do not nest, and the share between them means
# nothing. A band's kind is read from its basis line (or a line that says "TAM is ..."): a stock (outstanding, a
# portfolio or loan book, held at a date) or a flow (a year's market, per year, annual sales or lending). A growth
# rate ("growing 13.8% a year") says nothing about the kind. Only a stock against a flow is flagged; a basis that says
# neither, or both, is left alone.
_GROWTH = re.compile(r"(?i)\b(?:grow(?:s|ing|th)?|ris(?:es|ing)|r[io]se|up|down|increas\w*|declin\w*|expand\w*|fall\w*)"
                     r"\b[^.;,()]{0,40}?\b(?:a|per|each|every)\s+(?:year|annum)\b"
                     r"|\d+(?:\.\d+)?\s*%\s*(?:a|per|each|every)\s+(?:year|annum)\b|\b(?:cagr|annual growth|yearly growth|"
                     r"growth rate)\b")
_STOCK = re.compile(r"(?i)\b(?:stock|outstanding|portfolios?|loan ?books?|books?|balances?|held|holds?|installed base|"
                    r"cumulative|as of|as at|at (?:the )?end of|year[- ]end|end[- ]of[- ](?:year|period))\b")
_FLOW = re.compile(r"(?i)\b(?:annual(?:ly)?|per (?:year|annum|month)|a year|each year|every year|yearly|p\.a\.|"
                   r"run[- ]rate|revenues?|sales|spend(?:ing)?|disburse(?:d|ments?)|originat(?:ed|ions?)|turnover|"
                   r"flows?|new (?:loans|lending)|market(?: size)?,? (?:in|for) (?:FY ?)?(?:19|20)\d\d)\b")
_KIND_WORDS = {"stock": "a stock (an amount outstanding at one date)", "flow": "a flow (an amount per year)"}


def basis_kind(text: str) -> str:
    """"stock", "flow" or "" for one basis line."""
    t = _GROWTH.sub(" ", str(text or ""))
    st, fl = bool(_STOCK.search(t)), bool(_FLOW.search(t))
    return "stock" if st and not fl else "flow" if fl and not st else ""


def _stated_kinds(texts: list[str]) -> dict:
    """{tier: kind} from lines that say what a band is: "TAM is a stock of credit ...; SAM is annual market size"."""
    out: dict = {}
    for t in texts:
        for clause in re.split(r"[.;]\s+|\n", str(t or "")):
            names = set(TIER.findall(clause))
            if len(names) != 1:
                continue
            name = names.pop()
            m = re.search(rf"\b{name}\b\s*(?:is|=|:|counts|measures|means)\s+(.+)", clause)
            k = basis_kind(m.group(1)) if m else ""
            if k:
                out.setdefault(name, k)
    return out


def basis_issues(tiers: list[tuple[str, dict]], texts: list[str] | None = None,
                 bases: dict | None = None) -> list[str]:
    """One message when the bands mix a stock and a flow, with the fix: one basis for all of them. bases: {tier: its
    whole row of text} on a built page, where a row also names the tier above ("24% of TAM")."""
    stated = _stated_kinds(texts or [])
    kinds = []
    for name, t in tiers:
        k = stated.get(name) or basis_kind((bases or {}).get(name) or t.get("text") or "")
        if k:
            kinds.append((name, k))
    stock = [n for n, k in kinds if k == "stock"]
    flow = [n for n, k in kinds if k == "flow"]
    if not stock or not flow:
        return []
    num = {2: "both", 3: "all three", 4: "all four"}.get(len(tiers), "all the")
    nm = lambda xs: " and ".join(xs)                                              # noqa: E731
    return [f"{nm(stock)} {'is' if len(stock) == 1 else 'are'} {_KIND_WORDS['stock']} and {nm(flow)} "
            f"{'is' if len(flow) == 1 else 'are'} {_KIND_WORDS['flow']}: they do not nest and the share between them "
            f"means nothing. Use the same basis for {num} tiers: all outstanding at one date, or all per year, "
            "and say it in each basis line"]


# ------------------------------------------------------------------ the deck spec (before rendering)
SIZING_ASK = re.compile(r"\b(?:TAM|SAM|SOM)\b|(?i:\bmarket[- ]siz\w*|\bsiz(?:e|ing)\b[^.?!]{0,40}\bmarket\b|"
                        r"\bhow (?:big|large)\b[^.?!]{0,40}\bmarket\b|\baddressable market\b)")


def sizing_asked(request: str) -> bool:
    return bool(SIZING_ASK.search(request or ""))


def bands_asked(request: str) -> bool:
    """The request names the bands (TAM, SAM, SOM): the deck must show them, each with its figure."""
    return len(set(TIER.findall(request or ""))) >= 2


BANDS_NOTE = ("The request asks for TAM, SAM and SOM: plan them as three nested bands on one exhibit (a market_sizing "
              "part with tiers TAM, SAM and SOM, largest first, drawn as nested circles), each with its figure and a "
              "basis line saying what it is a part of, all three on the same basis (all a stock at one date, or all "
              "per year).")


_MARKET = [re.compile(r"(?i)\bmarket (?:for|of) (?:the )?(?P<m>[\w&/-]+(?: [\w&/-]+){0,4}?) in "
                      r"(?P<g>[A-Z][\w-]+(?: [A-Z][\w-]+){0,2})"),
           re.compile(r"(?P<m>\b[\w&/-]+(?: [\w&/-]+){0,3}?) market (?:in|of) (?P<g>[A-Z][\w-]+(?: [A-Z][\w-]+){0,2})"),
           re.compile(r"(?P<g>\b[A-Z][\w-]+(?:'s)?) (?P<m>[\w&/-]+(?: [\w&/-]+){0,3}?) market\b")]
_GENERIC = re.compile(r"(?i)^(?:the|a|an|total|whole|entire|this|that|our|final|slide|of|shows?|like|size|sizing|"
                      r"sized|how|big|large|is|what)$")


def market_of(request: str) -> tuple[str, str]:
    """(market, geography) the request names: 'the market for SME lending in Egypt' -> ('SME lending', 'Egypt')."""
    for rx in _MARKET:
        m = rx.search(request or "")
        if m:
            words = [w for w in m.group("m").split() if not _GENERIC.match(w)]
            if words:
                return " ".join(words), m.group("g").replace("'s", "")
    return "", ""


def slide_issues(sl: dict, sizing_asked: bool = False, deck_fx: dict | None = None) -> list[str]:
    texts = _texts(sl)
    fx = dict(deck_fx or {})
    fx.update(rates(" \n".join(texts)))
    tiers = tiers_from_slide(sl)
    named = {n: t for n, t in tiers if n in NAMES}
    return tier_issues(tiers, fx, sizing_asked) + basis_issues(tiers, texts) + text_issues(texts, named, fx)


@a_check(dict)
def slide_checks(slides: list, sizing_asked: bool = False, bands: bool = False) -> dict[int, list[str]]:
    """{slide no: messages} for every slide of the spec: bands that do not nest and arithmetic that does not hold.
    bands: the request names TAM, SAM and SOM, so a deck that shows no bands goes back too (a live build drew a
    bank portfolio chart instead)."""
    deck_fx: dict = {}
    for sl in slides:
        if isinstance(sl, dict):
            for k, v in rates(" \n".join(_texts(sl))).items():
                deck_fx.setdefault(k, v)
    if sizing_asked:                               # one slide that sizes every band is enough: a method page may not
        sizing_asked = not any((lambda ts: ts and all(t.get("amount") is not None for _, t in ts))(tiers_from_slide(sl))
                               for sl in slides if isinstance(sl, dict))
    out: dict[int, list[str]] = {}
    for n, sl in enumerate(slides, 1):
        if not isinstance(sl, dict) or sl.get("fixed") or sl.get("archetype") in ("agenda", "section_divider"):
            continue
        msgs = slide_issues(sl, sizing_asked, deck_fx)
        if msgs:
            out[n] = msgs
    if bands and not any(len(tiers_from_slide(sl)) >= 2 for sl in slides if isinstance(sl, dict)):
        n = next((i for i, sl in enumerate(slides, 1) if isinstance(sl, dict) and not sl.get("fixed")
                  and sl.get("archetype") not in ("cover", "agenda", "section_divider", "closing", "end")), None)
        if n:
            out.setdefault(n, []).append(
                "the request asks for TAM, SAM and SOM and no slide shows them: draw the three bands on this slide "
                "(a market_sizing part with tiers TAM, SAM and SOM, largest first), each with its figure and what "
                "it is a part of, and keep the point of the title")
    return out


def fact_notes(facts: list[dict]) -> list[str]:
    """The same checks on the facts the planner is given (the agent's own figures arrive as facts): bands named in
    the facts that do not nest, and gaps or shares in one fact that do not hold."""
    texts = [str(f.get("text") or "") for f in facts if isinstance(f, dict)]
    fx = rates(" \n".join(texts))
    named: dict = {}
    for t in texts:
        for k, v in _scan(t).items():
            if v.get("amount") is not None:
                named.setdefault(k, v)
    tiers = [(k, named[k]) for k in ORDER if k in named]
    out = tier_issues(tiers, fx) if len(tiers) >= 2 else []
    for t in texts:
        for s in sentences(t):
            out += [m for m in gap_issues(s, fx) + conversion_issues(s, fx) if m not in out]
    return out


def market_facts(facts: list[dict], words: list[str]) -> list[dict]:
    """Facts with a money amount that name the market (its words, e.g. 'Egypt', 'SME', 'lending')."""
    ws = [w.lower() for w in words if len(w) >= 3]
    out = []
    for f in facts:
        t = str(f.get("text") or "")
        if f.get("company") or f.get("assumption") or not amounts(t):   # a filing's figures are a company's
            continue
        low = t.lower()
        if not ws or sum(1 for w in ws if w in low) >= min(2, len(ws)):
            out.append(f)
    return out


def sized_by(facts: list[dict], words: list[str]) -> bool:
    """The facts size all three bands: TAM, SAM and SOM named with figures, or at least three distinct figures for
    the market. One bank portfolio is not a sizing (live run: the plan then said the SOM "cannot be sized")."""
    mf = market_facts(facts, words)
    named: dict = {}
    for f in mf:
        for k, v in _scan(str(f.get("text") or "")).items():
            if v.get("amount") is not None:
                named.setdefault(k, v)
    if len(named) == 3:
        return True
    vals = {round(a.value / 10 ** max(0, len(str(int(a.value))) - 3)) * 10 ** max(0, len(str(int(a.value))) - 3)
            for f in mf for a in amounts(str(f.get("text") or "").split(" (Source:")[0])}
    return len(vals) >= 3


def has_figures(facts: list[dict], words: list[str]) -> bool:
    return bool(market_facts(facts, words))


# ------------------------------------------------------------------ sizing from assumptions
ASSUME = """You size a market for a consulting slide when no published figure sizes it. Build TAM, SAM and SOM
bottom-up from a few inputs, each a reasonable, clearly labelled assumption for the market and geography given (a
count of buyers or firms, the share that buys or borrows, an average ticket or loan size in US dollars, the share a
serviceable offer reaches, the share a new entrant can win in 3 to 5 years). Say the basis of each input in a few
words (e.g. "typical for emerging markets", "the request's scope"). Return ONLY JSON:
{"market": "<market and geography, a few words>",
 "units": {"name": "<what is counted, plural, e.g. SMEs>", "count": <number>, "basis": str},
 "need_share": {"value": <0-1, share of them that need the product>, "basis": str},
 "ticket_usd": {"value": <average annual amount per buyer in US$>, "basis": str},
 "serviceable_share": {"value": <0-1, share of TAM a serviceable offer reaches>, "what": "<who that is>", "basis": str},
 "obtainable_share": {"value": <0-1, share of SAM winnable in 3 to 5 years>, "basis": str}}"""


def _share(d) -> float | None:
    try:
        v = float((d or {}).get("value"))
    except (TypeError, ValueError):
        return None
    return v / 100 if 1 < v <= 100 else v if 0 < v <= 1 else None


def assumption_facts(market: str, client, models: list[str], no: int, task_id: str = "sizing",
                     known: list[dict] | None = None) -> list[dict]:
    """TAM, SAM and SOM computed from labelled assumptions (a model proposes the inputs; the arithmetic is done here,
    so the bands nest and the sums hold). Facts F<no>..., each saying it is an assumption or an estimate. known: the
    sourced figures for the market, so the inputs agree with them."""
    got = None
    ask = f"Market: {market[:400]}"
    if known:
        ask += ("\nSourced figures for this market (choose inputs that agree with them, e.g. a SAM that holds a "
                "portfolio it contains):\n" + "\n".join(f"- {str(f.get('text') or '')[:300]}" for f in known[:6]))
    for m in models or []:
        try:
            r = client.chat(model=m, messages=[{"role": "system", "content": ASSUME},
                                               {"role": "user", "content": ask}],
                            max_tokens=1200, temperature=0.1, task_id=f"{task_id}-assume",
                            extra={"response_format": {"type": "json_object"}})
            txt = (((r or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            got = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
            break
        except Exception:  # noqa: BLE001 - the next model, then none
            continue
    return assumptions_to_facts(got or {}, no)


def assumptions_to_facts(got: dict, no: int) -> list[dict]:
    try:
        units = got["units"]
        count = float(units["count"])
        need = _share(got.get("need_share"))
        ticket = float(got["ticket_usd"]["value"])
        sv, ob = _share(got.get("serviceable_share")), _share(got.get("obtainable_share"))
    except (KeyError, TypeError, ValueError):
        return []
    if not (count > 0 and ticket > 0 and need and sv and ob):
        return []
    name = str(units.get("name") or "buyers")
    mk = str(got.get("market") or "the market")
    tam = count * need * ticket
    sam, som = tam * sv, tam * sv * ob

    def cnt(v):
        return f"{v / 1e6:,.1f}m" if v >= 1e6 else f"{v:,.0f}"
    rows = [
        f"Assumption (not a published figure): {mk} has about {cnt(count)} {name} ({units.get('basis') or 'estimate'}).",
        f"Assumption (not a published figure): {need:.0%} of them need it ({(got.get('need_share') or {}).get('basis') or 'estimate'}).",
        f"Assumption (not a published figure): the average ticket is {fmt(ticket)} a year ({got['ticket_usd'].get('basis') or 'estimate'}).",
        f"Assumption (not a published figure): a serviceable offer reaches {sv:.0%} of TAM: "
        f"{(got.get('serviceable_share') or {}).get('what') or 'the segment served'} ({(got.get('serviceable_share') or {}).get('basis') or 'estimate'}).",
        f"Assumption (not a published figure): a new entrant can win {ob:.0%} of SAM in 3 to 5 years ({(got.get('obtainable_share') or {}).get('basis') or 'estimate'}).",
        f"Estimate from the assumptions above: TAM = {cnt(count)} {name} x {need:.0%} x {fmt(ticket)} = {fmt(tam)}.",
        f"Estimate from the assumptions above: SAM = TAM {fmt(tam)} x {sv:.0%} = {fmt(sam)}, a part of TAM.",
        f"Estimate from the assumptions above: SOM = SAM {fmt(sam)} x {ob:.0%} = {fmt(som)}, a part of SAM.",
        "Method: TAM, SAM and SOM are sized bottom-up from the assumptions above, not from a published market size; "
        "say so on the slide (a footnote with the method) and label the figures as estimates.",
    ]
    return [{"id": f"F{no + i}", "text": t, "assumption": True} for i, t in enumerate(rows)]


SIZING_NOTE = ("No published figure in the facts sizes all of this market, so it is also sized from labelled "
               "assumptions (the 'Assumption' and 'Estimate' facts). Use a sourced figure where it sizes a band and "
               "cite it; size every other band from the estimates, keep the bands nested, show the method in a "
               "footnote, and label the estimates as estimates. This is the one estimate allowed, because it is "
               "labelled as one. Never deliver a sizing without figures.")


# ------------------------------------------------------------------ the built deck (rule P34)
def _shape_rows(sl) -> list[dict]:
    rows = []
    for sh in sl.shapes:
        if not getattr(sh, "has_text_frame", False) or not sh.has_text_frame:
            continue
        txt = " ".join(p.text for p in sh.text_frame.paragraphs).strip()
        if not txt or sh.left is None or sh.top is None:
            continue
        rows.append({"name": sh.name, "text": txt, "x": sh.left / 914400, "y": sh.top / 914400,
                     "w": (sh.width or 0) / 914400, "h": (sh.height or 0) / 914400})
    return rows


def _tiers_on_page(rows: list[dict]) -> list[tuple[str, dict]]:
    named: dict = {}
    for r in rows:
        found = _scan(r["text"])
        for k, v in found.items():
            if k in named and (named[k].get("amount") is not None or v.get("amount") is None):
                continue                             # a band with its figure wins over a footnote that names it
            if v.get("amount") is None:              # the value in its own box just above or to the left
                near = [o for o in rows if o is not r and amounts(o["text"]) and not TIER.search(o["text"])
                        and len(amounts(o["text"])) == 1 and len(o["text"].split()) <= 3
                        and ((abs(o["x"] - r["x"]) < 0.3 and 0 <= r["y"] - o["y"] < 1.2)
                             or (abs(o["y"] - r["y"]) < 0.3 and 0 <= r["x"] - o["x"] < 3))]
                if near:
                    v["amount"] = amounts(near[0]["text"])[0]
            cy = r["y"] + r["h"] / 2
            right = [o for o in rows if o is not r and not TIER.search(o["text"]) and o["x"] >= r["x"] + 0.5 * r["w"]
                     and o["y"] <= cy <= o["y"] + o["h"] and len(o["text"].split()) >= 3]
            if right:
                o = min(right, key=lambda o: o["x"])
                v["text"] = (v.get("text") or "") + " " + o["text"]
                v["define"] = " ".join(x for x in (v.get("label") or "", defining(o["text"])) if x)
            named[k] = v
    return [(k, named[k]) for k in ORDER if k in named] if len(named) >= 2 else []


def deck_failures(path: str, prs=None) -> list[dict]:
    """Rule P34 on a built deck: the market-sizing bands nest and the arithmetic stated on each slide holds."""
    from .common import failure as F
    if prs is None:
        from pptx import Presentation
        prs = Presentation(path)
    pages = [_shape_rows(sl) for sl in prs.slides]
    deck_fx: dict = {}
    for rows in pages:
        for k, v in rates(" \n".join(r["text"] for r in rows)).items():
            deck_fx.setdefault(k, v)
    out = []
    for n, rows in enumerate(pages, 1):
        texts = [r["text"] for r in rows]
        fx = dict(deck_fx, **rates(" \n".join(texts)))
        tiers = _tiers_on_page(rows)
        named = {k: v for k, v in tiers}
        rows_of = {m.group(1): r["text"] for r in rows if (m := re.match(r"\s*(TAM|SAM|SOM)\b", r["text"]))
                   and len(r["text"].split()) > 3}
        msgs = tier_issues(tiers, fx) + basis_issues(tiers, texts, rows_of) + text_issues(texts, named, fx)
        if msgs:
            out.append(F("P34", "market_sizes", f"Slide {n}: " + "; ".join(msgs[:3]) + ".", slide=n,
                         measured=len(msgs), fix_scope="content"))
    return out
