"""Which workbook is a budget somebody keeps to spend by, and what such a budget's checks say.

A bank's model needs a checks tab, a master flag and every tolerance in an input cell (X12 and X2 in validate_xlsx.py). A
household, trip or office budget needs none of that. A model that also has a budget tab stays a model: it is known by its
tabs (English or Arabic), by the lines only a model has (EBITDA, total assets), or by years side by side on two tabs."""
from __future__ import annotations

import re

from openpyxl.formula.tokenizer import Token, Tokenizer

from engines.sheets.words import period

_BUDGET = re.compile(r"(?i)\bbudgets?\b|\bexpenses\b|ميزاني[ةه]|مصروفات|موازن[ةه]")
_BANK_TABS = re.compile(
    r"(?i)calc|model|driver|forecast|scenario|valuation|\bdcf\b|\blbo\b|\bwacc\b|p ?& ?l|pnl|\bprofit\b|balance ?sheet|cash ?flow|"
    r"historical|\bcomps\b|precedent|statement|\bdebt\b|sensitivit|\breturns?\b|\bopex\b|\bcapex\b|\bebitda\b|\bcovenants?\b|"
    r"\bequity\b|\bamorti[sz]ation\b|\bdepreciation\b|working capital|^\W*(?:IS|BS|CF|CFS|PL|FCF)\W*$|"
    r"قائم[ةه] (?:ال)?(?:دخل|مركز|تدفق)|قوائم (?:ال)?مالي|(?:ال)?[اأ]رباح|تدفق(?:ات)? (?:ال)?نقدي|(?:ال)?مركز (?:ال)?مالي|عمومي[ةه]|"
    r"(?:ال)?تقييم|نموذج|توقعات|سيناريو|(?:ال)?ديون|(?:ال)?[اإ]هلاك|(?:ال)?عوائد")
# One of these alone may be a tab of a household's budget; two of them are the statements of a company.
_STATEMENTS = [re.compile(p) for p in (r"(?i)^\W*(?:income|revenues?|sales)\W*$|^\W*(?:ال)?(?:دخل|[اإ]يرادات|مبيعات)\W*$",
                                       r"(?i)^\W*balances?\W*$", r"(?i)^\W*cash\W*$|^\W*(?:ال)?نقدي[ةه]\W*$")]
_BANK_TITLE = re.compile(r"(?i)\bmodel\b|\bdcf\b|\blbo\b|\bvaluation\b|نموذج مالي|(?:ال)?تقييم")
_BANK_LINE = re.compile(r"(?i)^\W*(?:adjusted )?(?:ebitda?|ebit|gross profit|cost of (?:goods sold|sales)|cogs|total (?:assets|liabilities)|"
                        r"(?:total )?(?:shareholders|stockholders)['’]? equity|retained earnings|(?:free|operating) cash ?flow|"
                        r"(?:net )?working capital|wacc|npv|irr|moic|terminal value|"
                        r"(?:[اإ]جمالي|مجموع) (?:ال)?(?:[اأ]صول|خصوم)|حقوق (?:ال)?(?:ملكي[ةه]|مساهمين)|مجمل (?:ال)?ربح|"
                        r"(?:ال)?[اأ]رباح (?:ال)?(?:محتجز[ةه]|مبقا[ةه]))(?![\w])")


def bank_tabs(names) -> bool:
    """The tabs of a financial model: a statement, returns, a valuation."""
    names = [str(n) for n in names]
    return any(_BANK_TABS.search(n) for n in names) or sum(any(p.search(n) for n in names) for p in _STATEMENTS) >= 2


def wants_sources(wb) -> bool:
    """Its typed inputs carry a Source: a model, a statement, or any workbook with a Source column of its own. A list of
    guests, stock or hours has none and needs none."""
    from .validate_xlsx import is_model
    return is_model(wb.sheetnames) or bank_tabs(wb.sheetnames) or any(
        isinstance(v, str) and v.strip().lower() in ("source", "sources", "المصدر")
        for ws in wb.worksheets for row in ws.iter_rows(max_row=30, max_col=30, values_only=True) for v in row)


def _title(ws) -> str:
    """The first words of a sheet, wherever in its corner they stand."""
    return next((str(v).strip() for row in ws.iter_rows(min_row=1, max_row=3, max_col=3, values_only=True) for v in row
                 if v not in (None, "")), "")


def _bank_lines(ws) -> bool:
    return any(isinstance(v, str) and _BANK_LINE.search(v) for row in ws.iter_rows(max_row=400, max_col=3, values_only=True) for v in row)


def _by_year(ws) -> bool:
    return any(sum(v is not None and not isinstance(v, bool) and (period(v) or "?")[0] == "Y" for v in row) >= 3
               for row in ws.iter_rows(max_row=12, max_col=40, values_only=True))


def is_plain_budget(wb) -> bool:
    """A budget, not a financial model: it needs no checks tab and no master flag (X12), and its checks may allow a cent
    (X2). The other rules hold for it, and a check of its own that fails is reported."""
    titles = [t for t in map(_title, wb.worksheets) if len(t) <= 80]
    if not any(_BUDGET.search(t) for t in [*wb.sheetnames, *titles]):
        return False
    return not (bank_tabs(wb.sheetnames) or any(_BANK_TITLE.search(t) for t in titles)
                or any(_bank_lines(ws) for ws in wb.worksheets) or sum(_by_year(ws) for ws in wb.worksheets) >= 2)


# ------------------------------------------------------------------ the numbers typed in a formula (X2)
_COMPARES = ("<", "<=", ">", ">=")


def _tokens(formula: str) -> list:
    try:
        return [t for t in Tokenizer(formula).items if t.type != Token.WSPACE]
    except Exception:  # noqa: BLE001 - a formula the tokenizer cannot read has no numbers to report
        return []


def _side(toks: list, k: int, step: int) -> list:
    """The whole operand that starts at k and runs forward (step 1) or back (-1): up to a comma, a comparison or the
    bracket around it."""
    out, depth = [], 0
    while 0 <= k < len(toks):
        t = toks[k]
        if t.type in (Token.FUNC, Token.PAREN, Token.ARRAY):
            depth += step if t.subtype == Token.OPEN else -step
            if depth < 0:
                break
        elif not depth and (t.type == Token.SEP or t.type == Token.OP_IN and t.value in (*_COMPARES, "=", "<>")):
            break
        out.append(t)
        k += step
    return out


def _is_tolerance(toks: list, k: int, x: float) -> bool:
    """The number at k is what a check allows for rounding: up to 5 against the size of a difference (ABS(a-b)<0.01,
    0.01>ABS(a-b), MAX(x)-MIN(x)<1, ABS(a/b-1)<0.001), a thousandth of a figure against it (ABS(a-b)<0.001*a), or a cent
    against a difference (a-b<0.01, a-b>-0.01), or a thousandth added to a limit or taken from it (a>=b-0.001). Not a share or
    a limit (a/b<3.5)."""
    if x <= 0.001 and k > 1 and toks[k - 1].type == Token.OP_IN and toks[k - 1].value in ("+", "-"):
        ends = (k + len(_side(toks, k, 1)), k - 1 - len(_side(toks, k - 1, -1)))
        if any(0 <= e < len(toks) and toks[e].type == Token.OP_IN and toks[e].value in _COMPARES for e in ends):
            return True
    sign = k and toks[k - 1].type == Token.OP_PRE
    first = k - 1 if sign else k
    if first and toks[first - 1].type == Token.OP_IN and toks[first - 1].value in _COMPARES:
        whole, other = _side(toks, k, 1), _side(toks, first - 2, -1)
    elif k + 1 < len(toks) and toks[k + 1].type == Token.OP_IN and toks[k + 1].value in _COMPARES:
        whole, other = _side(toks, k, -1), _side(toks, k + 2, 1)
    else:
        return False
    alone = [t.value for t in whole if t.type != Token.OP_PRE]
    funcs = {t.value.upper() for t in other if t.type == Token.FUNC and t.subtype == Token.OPEN}
    less = any(t.type == Token.OP_IN and t.value == "-" for t in other)
    over = any(t.type == Token.OP_IN and t.value == "/" for t in other)
    if len(alone) != 1:
        return x <= 0.01 and "*" in alone and "ABS(" in funcs and less
    if over:
        return x <= 0.01 and "ABS(" in funcs and less
    return x <= 5 if "ABS(" in funcs or {"MAX(", "MIN("} <= funcs and less else x <= 0.01 and less


def _is_count(toks: list, k: int, x: float) -> bool:
    """The number at k counts something in a check: periods or items (3*Inputs!C7, COUNTIF(B2:B9,"OK")=8), or is the 0 or 1 of a flag."""
    if not (x == int(x) and 0 <= x <= 60):
        return False
    before, after = (toks[j].value if 0 <= j < len(toks) and toks[j].type == Token.OP_IN else "" for j in (k - 1, k + 1))
    if before == "*" or after == "*":
        return True
    if before in (*_COMPARES, "=", "<>"):
        return any(t.type == Token.FUNC and t.value.upper().startswith("COUNT") for t in _side(toks, k - 2, -1))
    return False


def is_check(formula: str) -> bool:
    """A cell that answers yes or no: a comparison, or AND, OR and NOT over comparisons."""
    toks = _tokens(formula)
    if toks and toks[0].type == Token.FUNC and toks[0].value.upper() in ("AND(", "OR(", "NOT("):
        return True
    if toks and toks[0].type == Token.FUNC and toks[0].value.upper() == "IF(":           # a comparison that answers in words
        said = _args(toks)
        return len(said) == 3 and all(len(a) == 1 and a[0].type == Token.OPERAND and a[0].subtype in (Token.TEXT, Token.LOGICAL) for a in said[1:])
    depth = 0
    for t in toks:
        if t.type in (Token.FUNC, Token.PAREN, Token.ARRAY):
            depth += 1 if t.subtype == Token.OPEN else -1
        elif not depth and t.type == Token.OP_IN and t.value in (*_COMPARES, "=", "<>"):
            return True
    return False


def _is_years(toks: list, k: int, x: float) -> bool:
    """The number at k is how many periods a rate runs: (1+r)^3, or the 5 of ^(1/5)."""
    if not (x == int(x) and 1 <= x <= 60):
        return False
    before = [t.value for t in toks[max(0, k - 4):k]]
    return before[-1:] == ["^"] or before[-4:] == ["^", "(", "1", "/"]


_DATED = ("DATE(", "EDATE(", "EOMONTH(", "WORKDAY(", "WORKDAY.INTL(", "NETWORKDAYS(", "NETWORKDAYS.INTL(")


def _is_days(toks: list, k: int, x: float, dated: bool) -> bool:
    """The number at k counts days: 6 added to a date gives another date, and 180 or 360 under the line is the basis of an interest."""
    before, after = (toks[j].value if 0 <= j < len(toks) and toks[j].type == Token.OP_IN else "" for j in (k - 1, k + 1))
    return before == "/" and x in (180, 360, 365, 366) or dated and x == int(x) and x <= 366 and (before in ("+", "-") or after == "+") and after not in ("*", "/")


def gives_date(formula: str) -> bool:
    toks = _tokens(formula)
    return bool(toks) and toks[0].type == Token.FUNC and toks[0].value.upper() in (*_DATED[:5], "TODAY(") and toks[-1].subtype == Token.CLOSE


def adds_days(formula: str) -> bool:
    """One cell plus or less a number: =B8-5."""
    toks = _tokens(formula)
    return len(toks) == 3 and toks[1].value in ("+", "-") and [t.subtype for t in toks[::2]] == [Token.RANGE, Token.NUMBER]


def said_in(x: float, names: str) -> bool:
    """The number stands in the name of the row or column: 0.2 under "Rents fall 20%", 0.01 beside "Yields +100bps"."""
    return any(abs(float(n) - x * k) < 1e-9 for n in re.findall(r"\d+(?:\.\d+)?", names) for k in ((1, 100, 10000) if 0 < x < 1 else ()))


# What a function looks for, by the place of the argument: an account, a code or a year is a label there, not an assumption.
_KEYS = {**dict.fromkeys(("SUMIF(", "COUNTIF(", "AVERAGEIF("), (1,)), **dict.fromkeys(("SUMIFS(", "AVERAGEIFS(", "MAXIFS(", "MINIFS("), range(2, 254, 2)),
         "COUNTIFS(": range(1, 254, 2), **dict.fromkeys(("MATCH(", "XMATCH(", "LOOKUP(", "XLOOKUP("), (0,)), "VLOOKUP(": (0, 2), "HLOOKUP(": (0, 2)}


def _is_key(toks: list, k: int, x: float, func: str, place: int) -> bool:
    """The number at k is the whole of what a lookup looks for: the 1310 of SUMIF(B4:B17,1310,E4:E17)."""
    beside = [toks[j].type for j in (k - 1, k + 1) if 0 <= j < len(toks)]
    return x == int(x) and place in _KEYS.get(func.replace("_XLFN.", ""), ()) and len(beside) == 2 and set(beside) <= {Token.SEP, Token.FUNC}


def literals(formula: str, tolerance: bool = False, check: bool = False, dated: bool = False) -> list[float]:
    """The numbers typed in a formula. Not the parts of a DATE(2026,12,31), which are one date, or the months of an EDATE, nor the places a ROUND rounds to, nor what a lookup looks for; with
    `tolerance`, not what a check allows for rounding either; with `check` (the cell is a check), not what it counts either; with
    `dated` (the cell is a date), not the days added to one."""
    tolerance = tolerance or check
    toks, out, funcs, place = _tokens(formula), [], [], []
    for k, t in enumerate(toks):
        if t.type in (Token.FUNC, Token.PAREN):
            if t.subtype == Token.OPEN:
                funcs.append(t.value.upper())
                place.append(0)
            elif funcs:
                funcs.pop()
                place.pop()
        elif t.type == Token.SEP and place:
            place[-1] += 1
        elif t.type == Token.OPERAND and t.subtype == Token.NUMBER:
            try:
                x = float(t.value)
            except ValueError:
                continue
            places = funcs and funcs[-1] in ("ROUND(", "ROUNDUP(", "ROUNDDOWN(") and Token.SEP in (toks[k - 1].type, toks[k - 2].type)
            if not (funcs and funcs[-1] in _DATED) and not places and not (funcs and _is_key(toks, k, x, funcs[-1], place[-1])) \
                    and not _is_days(toks, k, x, dated) and not (tolerance and _is_tolerance(toks, k, x)) \
                    and not (check and _is_count(toks, k, x)) and not _is_years(toks, k, x):
                out.append(x)
    return out


# ------------------------------------------------------------------ what a check cell says (X12)
_HOLDS = re.compile(r"(?i)\b(?:ok|okay|pass(?:ed|es)?|true)\b")
_FAILS = re.compile(r"(?i)\b(?:fail(?:s|ed|ure)?|errors?|false|wrong|check|review)\b")
_NEVER = re.compile(r"(?i)\b(?:not|no|never|isn['’]t|doesn['’]t|does not|did not|didn['’]t)\b[^.,;:]*\b(?:ok|okay|pass(?:ed|es)?|true)\b")
_OPEN = re.compile(r"(?i)^\W*(?:n/?a|not applicable|not (?:yet )?(?:run|checked)|pending|skip(?:ped)?)?\W*$")


def _args(toks: list) -> list:
    """The arguments of the call that opens at toks[0], each a list of tokens."""
    out, depth = [[]], 0
    for t in toks[1:]:
        if t.type in (Token.FUNC, Token.PAREN, Token.ARRAY):
            depth += 1 if t.subtype == Token.OPEN else -1
            if depth < 0:
                break
        if t.type == Token.SEP and not depth:
            out.append([])
        else:
            out[-1].append(t)
    return out


def _answers(toks: list) -> list:
    """The answers an IF can give, those of an IF inside it too: (text, is it the whole answer). ("CHECK "&C4 is not.)"""
    if not (toks and toks[0].type == Token.FUNC and toks[0].value.upper() == "IF(" and toks[-1].subtype == Token.CLOSE):
        text = next((t.value[1:-1].replace('""', '"') for t in toks if t.type == Token.OPERAND and t.subtype == Token.TEXT), None)
        return [] if text is None else [(text.strip(), len(toks) == 1)]
    return [a for arg in _args(toks)[1:3] for a in _answers(arg)]


def verdict(value, formula=None) -> bool | None:
    """What a check cell says: True, False, or None for a cell that is no verdict. The words of a cell's own IF count too:
    which of its answers is shown, and whether that is the one that says it holds. Its words are read beside each other,
    since "Check OK", "All OK - no errors" and "Pass, nothing to review" are good answers with bad words in them."""
    if isinstance(value, bool):
        return value
    if not isinstance(value, str):
        return None
    shown = value.strip().casefold()
    if shown.upper() in ("OK", "PASS", "ERROR", "FAIL"):
        return shown.upper() in ("OK", "PASS")
    if not isinstance(formula, str) or not formula.startswith("=") or _OPEN.match(shown):
        return None
    toks = _tokens(formula)
    answers = [a for a in _answers(toks) if not _OPEN.match(a[0])] if toks and toks[0].value.upper() == "IF(" else []
    mine = next((t for t, whole in answers if whole and t.casefold() == shown), None) \
        or next((t for t, whole in answers if not whole and shown.startswith(t.casefold())), None)
    good = {t for t, _ in answers if _HOLDS.search(t) and not _NEVER.search(t)}
    if mine is None or not good or len({t for t, _ in answers}) == len(good) == 1:
        return None
    if mine not in good:
        return False
    clean = {t for t in good if not _FAILS.search(t)}
    return True if len(good) == 1 or mine in clean else None      # "OK" beside "OK, but review": the second is no clear answer
