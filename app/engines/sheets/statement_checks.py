"""Checks on financial statements read from scans: do the numbers hang together?

Used to decide between two readings of a number (the one that makes the page foot wins) and to flag what stays doubtful.
No guessing: a check that fails flags cells, it never changes a value. English and Arabic labels.

    st = Stmt(key="p3", kind="bs", columns=["2024", "2023"], rows=[Row("Total assets", ["1,260,440", "1,182,450"]), ...])
    findings = run_checks({"p3": st, ...})     # footing, balance sheet, cross-statement ties, years, separators, magnitude

Findings carry the cells involved as (page key, row index, column index), so a reconciler can try the other reading of
those cells and keep it only when the failures go down.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from meshpool_harness import numnorm as N

_AR_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ـ": ""})
_DIACRITICS = re.compile("[ً-ٰٟ]")


def fold(label: str) -> str:
    """Lower-case, Arabic letters folded (alef forms, ya, ta marbuta), diacritics and punctuation out."""
    t = _DIACRITICS.sub("", (label or "").lower()).translate(_AR_FOLD)
    t = re.sub(r"[^\w\s']", " ", t)
    return re.sub(r"\s+", " ", t).strip()


@dataclass
class Row:
    label: str
    raw: list                                  # printed strings (None for blank), one per column
    kind: str = ""                             # line | total | head ("" lets total_row() decide)
    vals: list = field(default_factory=list)   # parsed numbers, None where not a number

    def __post_init__(self):
        if not self.vals:
            style = "us"
            self.vals = [(lambda p: p.value if p is not None else None)(N.parse(r, style)) for r in self.raw]


@dataclass
class Stmt:
    key: str                                   # page key, e.g. "p54"
    kind: str                                  # pl | bs | cf | other
    columns: list                              # header strings, nearest the labels first
    rows: list
    units: str = ""

    def __post_init__(self):
        self.reparse()

    def reparse(self) -> None:
        """Read every printed string with the separator style of its own column."""
        ncol = max((len(r.raw) for r in self.rows), default=0)
        for c in range(ncol):
            style = N.column_style([r.raw[c] for r in self.rows if c < len(r.raw) and isinstance(r.raw[c], str)])
            for r in self.rows:
                if c < len(r.raw):
                    while len(r.vals) <= c:
                        r.vals.append(None)
                    p = N.parse(r.raw[c], style) if r.raw[c] not in (None, "") else None
                    r.vals[c] = p.value if p is not None else None


@dataclass
class Finding:
    check: str
    level: str                                 # fail | warn
    message: str
    cells: list = field(default_factory=list)  # (page key, row index, column index)

    def to_dict(self) -> dict:
        return {"check": self.check, "level": self.level, "message": self.message, "cells": [list(c) for c in self.cells]}


# ---------- what a row is -------------------------------------------------------------------------------------------------
_TOTAL_EN = re.compile(r"^(total\b|net (cash|increase|decrease|change|profit|income|loss|revenue)|gross (profit|loss|margin)|"
                       r"operating (profit|income|loss)|(profit|loss|income|earnings) (before|after|for|from operat)|"
                       r"cash (and cash equivalents )?at (the )?end|closing cash|ebitda|equity attributable)")
_TOTAL_AR = re.compile(r"^(اجمالي|مجموع|الاجمالي|المجموع|صافي|الربح (التشغيلي|الاجمالي|قبل|بعد)|اجمالي الربح|ربح (السنه|الفتره)|"
                       r"خساره (السنه|الفتره)|(الربح|الخساره) (للسنه|للفتره)|النقد (وما في حكمه )?في نهايه|الدخل (التشغيلي|قبل))")
# Role of a line, by label (folded): the standard lines a model needs. Order matters: first match wins.
ROLES: list[tuple[str, str]] = [
    ("total_liab_equity", r"(total liabilities and (share ?holders'? )?equity|total equity and liabilities|اجمالي (المطلوبات|الخصوم) وحقوق|"
                          r"مجموع (المطلوبات|الخصوم) وحقوق|اجمالي حقوق الملكيه والمطلوبات|اجمالي حقوق الملكيه والخصوم)"),
    ("total_current_assets", r"(total current assets|اجمالي الاصول المتداوله|مجموع الاصول المتداوله)"),
    ("total_noncurrent_assets", r"(total non.?current assets|اجمالي الاصول غير المتداوله|مجموع الاصول غير المتداوله)"),
    ("total_assets", r"(^total assets|اجمالي الاصول$|مجموع الاصول$|اجمالي الموجودات$|مجموع الموجودات$)"),
    ("total_current_liabilities", r"(total current liabilities|اجمالي (المطلوبات|الخصوم) المتداوله|مجموع (المطلوبات|الخصوم) المتداوله)"),
    ("total_liabilities", r"(^total liabilities$|اجمالي (المطلوبات|الخصوم)$|مجموع (المطلوبات|الخصوم)$)"),
    ("total_equity", r"(^total (share ?holders'? )?equity|اجمالي حقوق (الملكيه|المساهمين)|مجموع حقوق (الملكيه|المساهمين))"),
    ("cfo", r"(net cash (generated )?(from|provided by|flows? from).{0,20}operating|cash (generated )?from operating activities|"
            r"صافي النقد (من|الناتج من|المتوفر من).{0,12}(الانشطه )?التشغيل)"),
    ("cfi", r"(net cash (used in|from|\(used in\)|used for).{0,25}investing|صافي النقد (المستخدم في|من|الناتج من).{0,12}الاستثمار)"),
    ("cff", r"(net cash (used in|from|\(used in\)|used for).{0,25}financing|صافي النقد (المستخدم في|من|الناتج من).{0,12}التمويل)"),
    ("net_change_cash", r"(net (increase|decrease|change).{0,30}cash|صافي (الزياده|النقص|التغير).{0,20}النقد)"),
    ("cash_begin", r"(cash.{0,40}(at )?(the )?beginning|opening cash|النقد.{0,20}(في )?بدايه)"),
    ("cash_end", r"(cash.{0,40}(at )?(the )?end of|closing cash|النقد.{0,20}(في )?نهايه)"),
    ("capex", r"((purchase|acquisition|additions?)( of| to)? (property|plant|fixed assets|equipment|pp&e|tangible)|capital expenditure|"
             r"(شراء|اقتناء|اضافات)( الى)? (ممتلكات|عقارات|اصول ثابته|الاصول الثابته|معدات)|مصروفات رأسماليه|نفقات رأسماليه)"),
    ("da", r"(depreciation|amorti[sz]ation|الاستهلاك|الاطفاء|اهلاك)"),
    ("revenue", r"(^revenues?$|^net revenues?|^sales$|^net sales|^turnover|revenue from contracts|^total revenues?|^الايرادات$|^ايرادات|"
                r"^المبيعات$|^صافي المبيعات|^صافي الايرادات|^اجمالي الايرادات)"),
    ("cogs", r"(cost of (sales|revenues?|goods sold)|تكلفه (المبيعات|الايرادات|البضاعه المباعه)|تكاليف (المبيعات|الايرادات))"),
    ("gross_profit", r"(^gross (profit|margin)|اجمالي الربح|مجمل الربح)"),
    ("operating_income", r"(^operating (profit|income)|الربح التشغيلي|ربح التشغيل|الدخل التشغيلي)"),
    ("interest_expense", r"(finance (costs?|expenses?)|interest expense|تكاليف التمويل|تكلفه التمويل|مصروفات? (الفوائد|التمويل)|اعباء تمويليه)"),
    ("pretax_income", r"((profit|income|loss|earnings) before (income )?(zakat|tax)|الربح قبل (الزكاه|الضريبه)|ربح السنه قبل|الربح قبل)"),
    ("income_tax", r"(income tax|zakat|tax expense|مصروف (ضريبه|الزكاه)|ضريبه الدخل|الزكاه)"),
    ("net_income", r"(^(net )?(profit|income|earnings|loss)( \(loss\))? (for|of) the (year|period)|^net (profit|income)|^profit for|ربح السنه|"
                   r"^صافي (الربح|الدخل|ربح)|خساره السنه|صافي (ربح|خساره) السنه)"),
    ("eps", r"(earnings per share|\beps\b|ربحيه السهم|(ربح|خساره) السهم|نصيب السهم)"),
    ("shares", r"(weighted average (number of )?(ordinary )?shares|number of shares|عدد الاسهم|المتوسط المرجح لعدد الاسهم)"),
    ("cash", r"(^cash( and (cash )?(equivalents|bank balances|balances with banks))|^cash and bank|^النقد|^نقد وما|^النقدييه)"),
    ("receivables", r"(trade (and other )?receivables|accounts receivable|^receivables|ذمم مدينه|مدينون تجاريون|عملاء|حسابات مدينه)"),
    ("inventory", r"(^inventor(y|ies)|المخزون|مخزون)"),
    ("ppe", r"(property,? plant (and|&) equipment|^fixed assets|الممتلكات والاله والمعدات|ممتلكات وآلات|الاصول الثابته)"),
    ("payables", r"(trade (and other )?payables|accounts payable|^payables|ذمم دائنه|دائنون تجاريون|حسابات دائنه)"),
    ("short_debt", r"(short.?term (borrowings?|loans?|debt)|current portion of (long.?term )?(borrowings?|loans?|debt)|bank overdraft|"
                   r"قروض قصيره الاجل|الجزء المتداول من القروض|تمويل قصير الاجل)"),
    ("long_debt", r"(long.?term (borrowings?|loans?|debt)|non.?current (borrowings?|loans?)|قروض طويله الاجل|تمويل طويل الاجل)"),
    ("dividends", r"(dividends? paid|توزيعات (ارباح )?مدفوعه|ارباح موزعه مدفوعه)"),
    ("share_capital", r"(share capital|رأس المال|راس المال)"),
]
_ROLES_C = [(k, re.compile(p)) for k, p in ROLES]


def role_of(label: str) -> str:
    f = fold(label)
    for k, rx in _ROLES_C:
        if rx.search(f):
            return k
    return ""


def is_total(label: str) -> bool:
    f = fold(label)
    return bool(_TOTAL_EN.search(f) or _TOTAL_AR.search(f))


def row_kind(r: Row) -> str:
    if r.kind:
        return r.kind
    if all(v is None for v in r.vals):
        return "head"
    return "total" if is_total(r.label) else "line"


# ---------- units ---------------------------------------------------------------------------------------------------------
_UNITS = [
    (re.compile(r"(?i)(in|\()\s*(sar|aed|usd|us\$|\$|egp|kwd|qar|omr|bhd|jod|eur|gbp)?\s*millions?|\bmillions?\b|\bmn\b|\bm\)|بالملايين|بملايين|ملايين|مليون"), 1e6, "millions"),
    (re.compile(r"(?i)'000|000'|\b000\b|thousands?|\bk\)|بالالاف|بآلاف|بالآلاف|الاف|آلاف|ألف"), 1e3, "thousands"),
    (re.compile(r"(?i)billions?|بالمليارات|مليار"), 1e9, "billions"),
]


def detect_units(text: str) -> tuple[float, str]:
    """(scale, words) from a header line such as "SAR '000" or "بآلاف الريالات": (1000, "thousands"), else (1, "")."""
    t = N.digits(text or "")
    for rx, scale, words in _UNITS:
        if rx.search(t) or rx.search(fold(t)):
            return scale, words
    return 1.0, ""


# ---------- the checks ----------------------------------------------------------------------------------------------------

def _tol(x: float) -> float:
    return max(1.5, 0.0003 * abs(x))


def _num_rows(rows: list, col: int):
    return [(i, r.vals[col]) for i, r in enumerate(rows) if col < len(r.vals) and r.vals[col] is not None]


def foots(rows: list, i: int, col: int) -> tuple[bool, list]:
    """Whether the total in row i adds up in column `col` from rows above it. Tries a block of rows directly above
    in three ways: all rows, only the plain lines, only the earlier totals (a total of totals). Returns (ok, the
    default block of cells the total was expected to add up from)."""
    tot = rows[i].vals[col]
    kinds = [row_kind(r) for r in rows]
    above = [(j, rows[j].vals[col]) for j in range(i) if col < len(rows[j].vals) and rows[j].vals[col] is not None and kinds[j] != "head"]
    block: list = []
    for j, _ in reversed(above):
        if kinds[j] == "total" and block:
            block.append(j)
            break
        block.append(j)
    ok = False
    seq = above[-30:]
    for start in range(len(seq)):
        win = seq[start:]
        for variant in ("all", "lines", "totals"):
            vs = [v for j, v in win if variant == "all" or (variant == "lines") == (kinds[j] != "total")]
            if len(vs) >= 1 and abs(sum(vs) - tot) <= _tol(tot):
                return True, block
    return ok, block


def check_footing(st: Stmt) -> list[Finding]:
    out = []
    ncol = max((len(r.vals) for r in st.rows), default=0)
    for i, r in enumerate(st.rows):
        if row_kind(r) != "total":
            continue
        for c in range(ncol):
            if c >= len(r.vals) or r.vals[c] is None:
                continue
            if not any(rr.vals[c] is not None for rr in st.rows[:i] if c < len(rr.vals)):
                continue
            ok, block = foots(st.rows, i, c)
            if not ok:
                cells = [(st.key, i, c)] + [(st.key, j, c) for j in block]
                col = st.columns[c] if c < len(st.columns) else str(c + 1)
                out.append(Finding("foot", "fail", f"\"{r.label}\" does not add up in column {col}", cells))
    return out


def _find(st: Stmt, role: str):
    for i, r in enumerate(st.rows):
        if role_of(r.label) == role:
            return i
    return None


def _stmt_of(stmts: dict, kind: str):
    return [s for s in stmts.values() if s.kind == kind]


def check_ties(stmts: dict) -> list[Finding]:
    out = []
    for bs in _stmt_of(stmts, "bs"):
        a, le = _find(bs, "total_assets"), _find(bs, "total_liab_equity")
        tl, te = _find(bs, "total_liabilities"), _find(bs, "total_equity")
        for c in range(len(bs.columns)):
            def v(i):
                return bs.rows[i].vals[c] if i is not None and c < len(bs.rows[i].vals) else None
            if v(a) is not None and v(le) is not None and abs(v(a) - v(le)) > _tol(v(a)):
                out.append(Finding("balance", "fail", f"total assets and total liabilities and equity differ ({bs.columns[c]})",
                                   [(bs.key, a, c), (bs.key, le, c)]))
            elif None not in (v(a), v(tl), v(te)) and v(le) is None and abs(v(a) - v(tl) - v(te)) > _tol(v(a)):
                out.append(Finding("balance", "fail", f"assets differ from liabilities plus equity ({bs.columns[c]})",
                                   [(bs.key, a, c), (bs.key, tl, c), (bs.key, te, c)]))
    for cf in _stmt_of(stmts, "cf"):
        n, e = _find(cf, "net_change_cash"), _find(cf, "cash_end")
        b = _find(cf, "cash_begin")
        for c in range(len(cf.columns)):
            def v(i, st=cf):
                return st.rows[i].vals[c] if i is not None and c < len(st.rows[i].vals) else None
            if None not in (n, e, b) and None not in (v(n), v(e), v(b)) and abs(v(b) + v(n) - v(e)) > _tol(v(e)):
                out.append(Finding("cash_roll", "fail", f"opening cash plus the change does not give closing cash ({cf.columns[c]})",
                                   [(cf.key, b, c), (cf.key, n, c), (cf.key, e, c)]))
        # same company: net income and closing cash tie across statements, matched by the year in the header
        for pl in _stmt_of(stmts, "pl"):
            ni_p, ni_c = _find(pl, "net_income"), _find(cf, "net_income")
            if ni_p is None or ni_c is None:
                ni_c = next((i for i, r in enumerate(cf.rows) if row_kind(r) != "head" and role_of(r.label) == ""
                             and re.search(r"(profit|income|loss|ربح|خساره|دخل)", fold(r.label))), None) if ni_c is None else ni_c
            if ni_p is None or ni_c is None:
                continue
            for cp, hp in enumerate(pl.columns):
                for cc, hc in enumerate(cf.columns):
                    yp, yc = N.year_of(hp), N.year_of(hc)
                    if yp and yp == yc and cp < len(pl.rows[ni_p].vals) and cc < len(cf.rows[ni_c].vals):
                        x, y = pl.rows[ni_p].vals[cp], cf.rows[ni_c].vals[cc]
                        if x is not None and y is not None and abs(x - y) > _tol(x):
                            out.append(Finding("net_income", "fail", f"profit for {yp} differs between the income statement and the cash flow",
                                               [(pl.key, ni_p, cp), (cf.key, ni_c, cc)]))
        for bs in _stmt_of(stmts, "bs"):
            ca, ce = _find(bs, "cash"), e
            if ca is None or ce is None:
                continue
            for cb, hb in enumerate(bs.columns):
                for cc, hc in enumerate(cf.columns):
                    yb, yc = N.year_of(hb), N.year_of(hc)
                    if yb and yb == yc and cb < len(bs.rows[ca].vals) and cc < len(cf.rows[ce].vals):
                        x, y = bs.rows[ca].vals[cb], cf.rows[ce].vals[cc]
                        if x is not None and y is not None and abs(x - y) > _tol(x):
                            out.append(Finding("cash_tie", "fail", f"cash at the end of {yb} differs between the balance sheet and the cash flow",
                                               [(bs.key, ca, cb), (cf.key, ce, cc)]))
    return out


def check_years(st: Stmt) -> list[Finding]:
    ys = [N.year_of(h) for h in st.columns]
    ys = [y for y in ys if y]
    if len(ys) >= 2 and len(set(ys)) != len(ys):
        return [Finding("years", "warn", f"two columns carry the same year ({', '.join(map(str, ys))})")]
    if len(ys) >= 3 and not (ys == sorted(ys) or ys == sorted(ys, reverse=True)):
        return [Finding("years", "warn", "the years in the column headings are not in order")]
    return []


def check_separators(st: Stmt) -> list[Finding]:
    out = []
    ncol = max((len(r.raw) for r in st.rows), default=0)
    for c in range(ncol):
        raws = [r.raw[c] for r in st.rows if c < len(r.raw) and r.raw[c] not in (None, "")]
        style = N.column_style([x for x in raws if isinstance(x, str)])
        for i, r in enumerate(st.rows):
            if c >= len(r.raw) or not isinstance(r.raw[c], str):
                continue
            p = N.parse(r.raw[c], style)
            if p is not None and not p.clean:
                out.append(Finding("separator", "warn", f"the thousands marks in \"{r.raw[c]}\" are not like the rest of the column",
                                   [(st.key, i, c)]))
    return out


def check_magnitude(st: Stmt) -> list[Finding]:
    out = []
    for i, r in enumerate(st.rows):
        vs = [(c, v) for c, v in enumerate(r.vals) if v not in (None, 0) and abs(v) >= 1000]
        for (c1, a), (c2, b) in zip(vs, vs[1:]):
            hi, lo = max(abs(a), abs(b)), min(abs(a), abs(b))
            if hi / lo >= 20:
                out.append(Finding("magnitude", "warn", f"\"{r.label}\" changes by a factor of {hi / lo:.0f} between years",
                                   [(st.key, i, c1), (st.key, i, c2)]))
    return out


def run_checks(stmts: dict) -> list[Finding]:
    """All checks over {page key: Stmt}."""
    out: list[Finding] = []
    for st in stmts.values():
        if st.kind in ("pl", "bs", "cf"):
            out += check_footing(st)
        out += check_years(st) + check_separators(st) + check_magnitude(st)
    out += check_ties(stmts)
    return out


def score(findings: list[Finding]) -> float:
    """Lower is better: a failed check counts 1, a warning 0.25."""
    return sum(1.0 if f.level == "fail" else 0.25 for f in findings)
