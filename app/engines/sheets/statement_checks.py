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
    flipped: bool = False                      # a cost printed without brackets: vals holds it as a deduction (see Stmt.conventions)
    members: list = field(default_factory=list)  # for a subtotal printed without a label: the rows above it that it adds up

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
        self.conventions()

    def conventions(self) -> None:
        """Two habits of printed statements that a plain sum cannot follow. A subtotal can have no label at all (the total
        of the expense lines above it); it is a total when its numbers add up from the lines above. Costs can be printed
        without brackets (cost of sales 4,252,986,620 under sales 4,608,942,531): the cost lines that a total proves are
        deductions are held as negative numbers here, in every column, and marked `flipped`. Nothing is changed unless a
        total adds up exactly (a rounding difference) that did not add up as printed."""
        rows = self.rows
        ncol = max((len(r.vals) for r in rows), default=0)
        if len(rows) < 3 or ncol == 0:
            return
        for i, r in enumerate(rows):
            if r.kind or r.label.strip(" :-.\u200f\u200e") or all(v is None for v in r.vals):
                continue
            block = []
            for j in range(i - 1, max(-1, i - 16), -1):
                if all(v is None for v in rows[j].vals):
                    if block:
                        break
                    continue
                if rows[j].kind == "total" or is_total(rows[j].label):
                    break
                block.append(j)
                if len(block) >= 2 and all(abs(sum(rows[k].vals[c] for k in block if c < len(rows[k].vals) and rows[k].vals[c] is not None) - r.vals[c])
                                           <= _tight(r.vals[c]) for c in range(ncol) if c < len(r.vals) and r.vals[c] is not None):
                    r.kind, r.members = "total", sorted(block)
                    break
        flipped: set = set()
        for i, r in enumerate(rows):
            if row_kind(r) != "total":
                continue
            for c in range(ncol):
                if c >= len(r.vals) or r.vals[c] is None or abs(r.vals[c]) < 1000:
                    continue
                if not any(rr.vals[c] is not None for rr in rows[:i] if c < len(rr.vals)):
                    continue
                if foots(rows, i, c)[0]:
                    continue
                hit = _signed_hit(rows, i, c, flipped)
                if hit:
                    flipped |= hit
                    break
        for j in sorted(flipped):
            rows[j].flipped = True
            rows[j].vals = [(-v if v is not None and v > 0 else v) for v in rows[j].vals]
        for r in rows:
            if r.members and r.members and all(rows[j].flipped for j in r.members if any(v is not None for v in rows[j].vals)) and not r.flipped:
                r.flipped = True
                r.vals = [(-v if v is not None and v > 0 else v) for v in r.vals]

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
                       r"خساره (السنه|الفتره)|(الربح|الخساره) (للسنه|للفتره)|النقد (وما في حكمه )?في نهايه|الدخل (التشغيلي|قبل)|"
                       r"مجمل الربح|(الدخل|الربح) من العمليات|ربح العمليات|نتيجه التشغيل)")
# Role of a line, by label (folded): the standard lines a model needs. Order matters: first match wins. Arabic wording covers
# IFRS style (الاصول, المطلوبات) and Saudi SOCPA / local style (الموجودات, الخصوم, مجموع, الدخل من العمليات).
_A = r"(الاصول|الموجودات)"
_L = r"(المطلوبات|الخصوم|الالتزامات)"
_Q = r"(حقوق (الملكيه|المساهمين|الشركاء|الملاك))"
_T = r"(اجمالي|مجموع|الاجمالي|المجموع)"
ROLES: list[tuple[str, str]] = [
    ("disposal_gains", r"(^capital gains?|gains? on (the )?(sale|disposal)|profit on (sale|disposal)|ارباح (بيع|رأسمالية|راسماليه)|"
                       r"أرباح رأسمالية)"),
    ("other_income", r"(^other (operating )?(income|revenues?|gains?)$|^ايرادات اخري|^ايرادات اخرى|^دخل اخر)"),
    ("total_liab_equity", r"(total (liabilities and (share ?holders'? |owners'? )?equity|equity and liabilities)|" + _T + " " + _L + r" و" + _Q
                          + "|" + _T + " " + _Q + r" و" + _L + ")"),
    ("total_current_assets", r"(total current assets|" + _T + " " + _A + r" (المتداوله|المتداوله)|" + _A + r" المتداوله " + _T + ")"),
    ("total_noncurrent_assets", r"(total non.?current assets|" + _T + " " + _A + r" (غير المتداوله|طويله الاجل)|" + _T + " " + _A + r" الثابته)"),
    ("total_assets", r"(^total assets|^" + _T + " " + _A + r"$|^" + _A + r" " + _T + "$)"),
    ("total_current_liabilities", r"(total current liabilities|" + _T + " " + _L + r" (المتداوله|قصيره الاجل))"),
    ("total_noncurrent_liabilities", r"(total non.?current liabilities|" + _T + " " + _L + r" (غير المتداوله|طويله الاجل))"),
    ("total_liabilities", r"(^total liabilities$|^" + _T + " " + _L + "$)"),
    ("total_equity", r"(^total (share ?holders'? |owners'? )?equity|^" + _T + " " + _Q + r"|^" + _T + r" حقوق الملكيه العائده)"),
    ("cfo", r"(net cash (generated )?(from|provided by|flows? from|\(used in\)).{0,20}operating|cash (generated )?from operating activities|"
            r"صافي (النقد|التدفقات? النقديه|النقدييه) (من|الناتج من|المتوفر من|الناتجه من|المتولد من|المستخدم في)? ?(الانشطه |انشطه )?التشغيل|"
            r"صافي النقد (من|الناتج من|المتوفر من).{0,12}التشغيل)"),
    ("cfi", r"(net cash (used in|from|\(used in\)|used for|flows? used in).{0,25}investing|"
            r"صافي (النقد|التدفقات? النقديه) (المستخدم|المستخدمه|من|الناتج من|المتوفر من)? ?(في|من)? ?(الانشطه |انشطه )?الاستثمار)"),
    ("cff", r"(net cash (used in|from|\(used in\)|used for|flows? from).{0,25}financing|"
            r"صافي (النقد|التدفقات? النقديه) (المستخدم|المستخدمه|من|الناتج من|المتوفر من)? ?(في|من)? ?(الانشطه |انشطه )?التمويل)"),
    ("net_change_cash", r"(net (increase|decrease|change|\(decrease\) ?/? ?increase|increase ?/? ?\(decrease\)).{0,30}cash|"
                        r"صافي (الزياده|النقص|التغير|الزياده ?/ ?\(النقص\)|\(النقص\) ?/ ?الزياده).{0,30}النقد)"),
    ("cash_begin", r"(cash.{0,40}(at )?(the )?beginning|opening cash|النقد.{0,40}(في )?(بدايه|اول) ?(العام|السنه|الفتره)?)"),
    ("cash_end", r"(cash.{0,40}(at )?(the )?end of|closing cash|النقد.{0,40}(في )?(نهايه|اخر) ?(العام|السنه|الفتره)?)"),
    ("capex", r"((purchase|acquisition|additions?)( of| to)? (property|plant|fixed assets|equipment|pp&e|tangible)|capital expenditure|"
             r"(شراء|اقتناء|اضافات|اضافه|المدفوع لشراء|المدفوع لاقتناء)( الى| علي| الي)? ?(ممتلكات|عقارات|اصول ثابته|الاصول الثابته|موجودات ثابته|معدات|الممتلكات)|"
             r"مصروفات رأسماليه|نفقات رأسماليه|مصروفات راسماليه|نفقات راسماليه)"),
    ("rou_da", r"(depreciation (of|on) right.of.use|right.of.use (assets? )?depreciation|اهلاك (حق|اصول حق) (الانتفاع|استخدام))"),
    ("da", r"(depreciation|amorti[sz]ation|الاستهلاك|استهلاك|الاطفاء|اطفاء|اهلاك|الاهلاك)"),
    ("revenue", r"(^revenues?$|^net revenues?|^sales$|^net sales|^turnover|revenue from contracts|^total revenues?|^الايرادات$|^ايرادات|"
                r"^المبيعات$|^مبيعات|^صافي المبيعات|^صافي الايرادات|^اجمالي الايرادات|^ايرادات التشغيل|^الايرادات من العقود)"),
    ("cogs", r"(cost of (sales|revenues?|goods sold)|تكلفه (المبيعات|الايرادات|البضاعه المباعه|المبيعات والخدمات)|تكاليف (المبيعات|الايرادات)|"
             r"^تكلفه الايرادات|^كلفه (المبيعات|الايرادات))"),
    ("gross_profit", r"(^gross (profit|margin)|^اجمالي الربح|^مجمل الربح|^الربح الاجمالي|^مجموع الربح|^اجمالي الدخل)"),
    ("sga", r"(selling|general and administrative|administrative expenses|(مصاريف|مصروفات|نفقات) (بيع|اداريه|عموميه|تسويق)|"
            r"مصاريف (البيع|الاداره)|مصروفات (البيع|الاداره))"),
    ("operating_income", r"(^operating (profit|income)|^profit from operations|^income from operations|الربح التشغيلي|ربح التشغيل|الدخل التشغيلي|"
                         r"الدخل من العمليات|الربح من العمليات|ربح العمليات|الربح من الانشطه التشغيليه|نتيجه التشغيل)"),
    ("interest_paid", r"(interest paid|finance (costs?|charges?) paid|فوائد مدفوعه|اعباء تمويليه مدفوعه|تكاليف (التمويل|تمويل) المدفوعه|تكاليف تمويل مدفوعه)"),
    ("fx_differences", r"(^(net )?foreign (exchange|currency) (differences?|gains?|loss(es)?|translation)|^exchange "
                       r"(differences?|gains?|loss(es)?)|^فروق (تقييم )?(العمله|عمله|العملات|صرف)|^فروق ترجمه)"),
    ("associates_income", r"(share of (profits?|results?|losses?) (of|from) (associates?|joint ventures?|investees)|"
                          r"^نصيب (الشركه|المجموعه)? ?في (ارباح|نتائج) شركات (شقيقه|زميله)|"
                          r"^(ال)?حصه (الشركه |المجموعه )?في (ارباح|نتائج|خسائر) (ال)?شركات (ال)?(شقيقه|زميله))"),
    ("finance_income", r"(^finance income|^interest income|^investment income|^income from (investments|deposits)|"
                       r"^(ايرادات|إيرادات) (تمويل|التمويل|الفوائد|فوائد|استثمار)|^فوائد دائنه|^عوائد (استثمار|الودائع|ودائع))"),
    ("interest_expense", r"(finance (costs?|expenses?|charges?)|interest expense|تكاليف التمويل|تكلفه التمويل|مصروفات? (الفوائد|التمويل)|"
                         r"اعباء تمويليه|اعباء ماليه|اعباء التمويل|مصاريف تمويل|مصاريف الفوائد|تكاليف تمويل)"),
    ("pretax_income", r"((profit|income|loss|earnings) before (income )?(zakat|tax)|الربح قبل (الزكاه|الضريبه)|ربح السنه قبل|الدخل قبل|"
                      r"(الربح|الدخل|الخساره) قبل (الزكاه|الضريبه|احتساب)|الربح قبل|"
                      r"(profit|income|loss|earnings).{0,40} before (income )?(zakat|tax)|(ربح|ارباح|الربح|الدخل|دخل).{0,30} قبل (ال)?(ضر|زك))"),
    ("net_income", r"^(?!.*(comprehensive|شامل|other|اخر)).*((profit|income|earnings|loss).{0,40} after (income )?(zakat|tax)|(ربح|ارباح|الربح|دخل).{0,30} بعد (ال)?(ضر|زك))"),
    ("income_tax", r"(income tax|zakat|tax expense|مصروف (ضريبه|الزكاه)|ضريبه الدخل|الزكاه|الضريبه)"),
    ("net_income", r"(^(net )?(profit|income|earnings|loss)( \(loss\))? (for|of) the (year|period)|^net (profit|income)|^profit for|ربح السنه|"
                   r"^صافي (الربح|الدخل|ربح|دخل|خساره)|خساره السنه|صافي (ربح|خساره|دخل) (السنه|الفتره)|الدخل للسنه|^الربح للسنه|^ربح الفتره)"),
    ("eps", r"(earnings per share|\beps\b|ربحيه السهم|ربح السهم|(ربح|خساره) السهم|نصيب السهم|ربحيه السهم الاساسيه)"),
    ("shares", r"(weighted average (number of )?(ordinary )?shares|number of shares|عدد الاسهم|المتوسط المرجح لعدد الاسهم|المتوسط المرجح)"),
    ("nci", r"(non.?controlling interests?|minority interests?|حقوق الاقليه|الحقوق غير المسيطره|حقوق غير المسيطره|"
            r"الحصص غير المسيطره|حصص غير مسيطره)"),
    ("associates", r"(investments? in (associates?|joint ventures?)|equity.?accounted investees|associates and joint ventures|"
                   r"استثمارات في شركات (شقيقه|زميله)|استثمارات في مشروعات مشتركه)"),
    ("fin_investments", r"(^(financial )?investments at fair value|financial assets (measured |carried |held |stated )?at "
                        r"(fair value|amortized cost|amortised cost)|^financial assets .{0,12}fair value through|"
                        r"^treasury bills|استثمارات (ماليه )?بالقيمه العادله|اصول ماليه بالقيمه العادله|اصول ماليه بالتكلفه المستهلكه|"
                        r"^اذون الخزانه|^اذون خزانه)"),
    ("cash", r"(^cash( and (cash )?(equivalents?|bank balances|balances with banks))|^cash and bank|^cash (at|in|with) banks?|"
             r"^cash on hand|^cash and balances|^النقد|^نقد وما|^النقدييه|^نقد و|^الصندوق)"),
    ("receivables", r"(trade (and other )?receivables|accounts receivable|^receivables|trades? and notes receivable|"
                    r"^notes receivable|trade debtors|ذمم مدينه|الذمم المدينه|مدينون تجاريون|مدينون|عملاء|حسابات مدينه|"
                    r"ذمم العملاء|اوراق قبض)"),
    ("inventory", r"(^inventor(y|ies)|^المخزون|^مخزون|^بضاعه|^بضاعه ومخزون)"),
    ("intangibles", r"(intangible|goodwill|موجودات غير ملموسه|الاصول غير الملموسه|اصول غير ملموسه|شهره|الشهره)"),
    ("ppe", r"(property,? plant (and|&) equipment|^fixed assets|^ppe|الممتلكات والاله والمعدات|ممتلكات وآلات|ممتلكات والات|الممتلكات والالات والمعدات|ممتلكات واله|ممتلكات ومصانع|"
            r"الممتلكات والمصانع والمعدات|ممتلكات ومعدات|الممتلكات والمعدات|الاصول الثابته|الموجودات الثابته|عقارات والات)"),
    ("payables", r"(trade (and other )?payables|accounts payable|^payables|trades? and notes payable|^notes payable|"
                 r"trade creditors|ذمم دائنه|الذمم الدائنه|دائنون تجاريون|دائنون|حسابات دائنه|"
                 r"ذمم الموردين|الموردون|اوراق دفع)"),
    ("short_debt", r"(short.?term (borrowings?|loans?|debt)|current portion of (long.?term )?(borrowings?|loans?|debt)|bank overdraft|"
                   r"^banks?\W*(credit|overdraft)|^credit facilities|^bank facilities|"
                   r"long.?term (liabilities|loans?|borrowings?|debt)\W+current portion|"
                   r"قروض قصيره الاجل|الجزء المتداول من (القروض|التمويل|قروض)|تمويل قصير الاجل|قروض متداوله|السحب على المكشوف|تسهيلات بنكيه قصيره)"),
    ("long_debt", r"(long.?term (borrowings?|loans?|debt)|non.?current (borrowings?|loans?)|^borrowings?\b|"
                  r"^(interest.bearing )?loans and borrowings|قروض طويله الاجل|تمويل طويل الاجل|قروض غير متداوله|"
                  r"الجزء غير المتداول من (القروض|التمويل))"),
    ("lease_liab", r"(lease liabilit|التزامات (عقود )?الايجار|التزامات ايجار|التزامات عقود التاجير|التزامات التاجير)"),
    ("employee_benefits", r"(end of service|employee benefits?|post.?employment|منافع (الموظفين|نهايه الخدمه)|مكافاه نهايه الخدمه|التزامات منافع الموظفين)"),
    ("dividends", r"(dividends? paid|توزيعات (ارباح )?مدفوعه|ارباح موزعه مدفوعه|ارباح موزعه|توزيعات ارباح)"),
    ("share_capital", r"(share capital|رأس المال|راس المال|رأس مال)"),
    ("retained_earnings", r"(retained earnings|accumulated (profits|losses)|الارباح المبقاه|ارباح مبقاه|ارباح مدوره|الارباح المدوره|الخسائر المتراكمه)"),
    ("reserves", r"(statutory reserve|reserves?$|احتياطي|الاحتياطي النظامي|احتياطيات)"),
]
_ROLES_C = [(k, re.compile(p)) for k, p in ROLES]


def role_of(label: str) -> str:
    f = fold(label)
    for k, rx in _ROLES_C:
        if rx.search(f):
            if k == "revenue" and re.search(r"(\bother\b|non.?operating|finance income|interest income|اخري|اخر |غير التشغيل|غير تشغيل|عوائد|فوائد)", f):
                return "other_income"            # "other revenue", "non-operating revenue": not the line the DCF grows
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
    # a printed total differs from its lines by the rounding of the lines: units, a few tens on the largest statements.
    # Capped so that on a 2.5 billion total a 6,000 slip (7,500 allowed before) is not taken for rounding
    return max(3.0, min(0.000003 * abs(x), 50.0))


_DEDUCT = re.compile(r"(cost|expense|expenditure|\btax|depreciation|amorti[sz]ation|impairment|provision|\bloss|finance charge|\bless\b|"
                     r"deduct|\bcharges?\b|تكلف|مصروف|مصاريف|ضريب|مخصص|اهلاك|استهلاك|اضمحلال|خسار|يخصم|اعباء)")


def _tight(x: float) -> float:
    return max(3.0, min(0.000002 * abs(x), 33.0))


def _signed_hit(rows: list, i: int, col: int, flipped: set):
    """The cost lines (printed positive, named like a cost, or a subtotal without a label) whose being deducted makes the
    total in row i add up exactly: a set of row indices, or None. Looks at the same blocks of rows foots does."""
    tot = rows[i].vals[col]
    kinds = [row_kind(r) for r in rows]
    above = [(j, rows[j].vals[col]) for j in range(i) if col < len(rows[j].vals) and rows[j].vals[col] is not None and kinds[j] != "head"]
    seq = above[-30:]
    for start in range(len(seq)):
        win = seq[start:]
        for variant in ("all", "lines", "totals"):
            js = [j for j, v in win if variant == "all" or (variant == "lines") == (kinds[j] != "total")]
            if len(js) < 2:
                continue
            cands = [j for j in js if j not in flipped and rows[j].vals[col] > 0
                     and (_DEDUCT.search(fold(rows[j].label)) or (rows[j].members and not rows[j].label.strip(" :-.")))]
            if not cands or len(cands) > 8:
                continue
            base = sum(rows[j].vals[col] for j in js)
            for mask in range(1, 1 << len(cands)):
                pick = {cands[k] for k in range(len(cands)) if mask >> k & 1}
                if abs(base - 2 * sum(rows[j].vals[col] for j in pick) - tot) <= _tight(tot):
                    full = set(pick)
                    for j in pick:                                              # the lines under a flipped unlabeled subtotal go with it
                        full |= {m for m in rows[j].members if rows[m].vals and any(v is not None and v > 0 for v in rows[m].vals)}
                    return full
    return None


def _nested(rows: list, js: list, col: int) -> list:
    """The rows of `js` with the lines left out that a later line among them already adds up (a tax line printed as its
    parts and then as their sum): counting both would count the parts twice."""
    out, p = [], len(js) - 1
    while p >= 0:
        j = js[p]
        hit = None
        for k in range(min(p, 6), 1, -1):
            part = js[p - k:p]
            if abs(sum(rows[x].vals[col] for x in part) - rows[j].vals[col]) <= _tol(rows[j].vals[col]) and rows[j].vals[col] != 0:
                hit = k
                break
        out.append(j)
        p -= (hit + 1) if hit else 1
    return out[::-1]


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
        for variant in ("all", "lines", "totals", "nested"):
            if variant == "nested":
                vs = [rows[j].vals[col] for j in _nested(rows, [j for j, _ in win], col)]
            else:
                vs = [v for j, v in win if variant == "all" or (variant == "lines") == (kinds[j] != "total")]
            if len(vs) >= 1 and abs(sum(vs) - tot) <= _tol(tot):
                return True, block
    return ok, block


def foot_members(rows: list, i: int, col: int, tight: bool = False, also: tuple = ()):
    """The rows whose values in `col` add up to the total in row i (the same search as foots), as a list of row indices in
    order, or None when no block of rows above adds up to it. `tight` allows only a rounding difference (a couple of
    units, or two millionths), so a slipped digit in a long list cannot hide inside the tolerance."""
    tot = rows[i].vals[col] if col < len(rows[i].vals) else None
    if tot is None:
        return None
    kinds = [row_kind(r) for r in rows]
    above = [(j, rows[j].vals[col]) for j in range(i) if col < len(rows[j].vals) and rows[j].vals[col] is not None and kinds[j] != "head"]
    seq = above[-30:]
    for start in range(len(seq)):
        win = seq[start:]
        for variant in ("all", "lines", "totals", "nested"):
            js = _nested(rows, [j for j, v in win], col) if variant == "nested" else [j for j, v in win if variant == "all" or (variant == "lines") == (kinds[j] != "total")]
            if not js:
                continue
            ok = True
            for cc in (col,) + tuple(also):                  # the same lines must add up in every column asked for
                t = rows[i].vals[cc] if cc < len(rows[i].vals) else None
                if t is None:
                    continue
                if any(cc >= len(rows[j].vals) for j in js) or abs(sum((rows[j].vals[cc] or 0) for j in js) - t) > (max(3.0, min(0.000002 * abs(t), 33.0)) if tight else _tol(t)):
                    ok = False
                    break
            if ok:
                return js
    return None


def edit1(a: float, b: float) -> bool:
    """Whether two whole numbers differ by a single digit slip: one digit more, one fewer, or one changed (same sign)."""
    if a is None or b is None or (a < 0) != (b < 0) or a == b:
        return False
    x, y = str(int(round(abs(a)))), str(int(round(abs(b))))
    if abs(len(x) - len(y)) > 1:
        return False
    if len(x) == len(y):
        return sum(1 for p, q in zip(x, y) if p != q) == 1
    if len(x) < len(y):
        x, y = y, x
    return any(x[:k] + x[k + 1:] == y for k in range(len(x)))


_LOOKALIKE = {"0": "689", "1": "74", "2": "7", "3": "85", "4": "91", "5": "63", "6": "580", "7": "12", "8": "0369", "9": "480"}


def slips(v: float, east: bool = False) -> set:
    """Whole numbers one digit slip away from v (same sign): a digit dropped, or one changed to a look-alike digit. In
    Arabic-Indic digits 5 and 0 (a loop and a dot) are look-alikes too: `east` adds that pair."""
    sign = -1 if v < 0 else 1
    t = str(int(round(abs(v))))
    out = set()
    for k in range(len(t)):
        if len(t) > 1:
            out.add(int(t[:k] + t[k + 1:]))
        for d in _LOOKALIKE.get(t[k], "") + ({"0": "5", "5": "0"}.get(t[k], "") if east else ""):
            u = t[:k] + d + t[k + 1:]
            if not (k == 0 and d == "0" and len(t) > 1):
                out.add(int(u))
    out.discard(int(t))
    return {sign * x for x in out}


def implied_fixes(rows: list, i: int, col: int, east: bool = False) -> list:
    """For a total that does not add up: the smallest sets of cells (one, else two) that, each changed by one digit slip,
    would make it add up. Returns a list of solutions, each a list of (row index, value). Several solutions of the same
    size mean the arithmetic cannot say which cells are wrong."""
    tot = rows[i].vals[col]
    if tot is None:
        return []
    ok, block = foots(rows, i, col)
    if ok:
        return []
    kinds = [row_kind(r) for r in rows]
    members = [j for j in block if rows[j].vals[col] is not None]
    sols: dict = {1: set(), 2: set()}
    for variant in ("all", "lines", "totals"):
        ms = [j for j in members if variant == "all" or (variant == "lines") == (kinds[j] != "total")]
        if not ms:
            continue
        need = tot - sum(rows[j].vals[col] for j in ms)        # what the lines must gain for the total to hold
        cells = [(j, rows[j].vals[col], 1) for j in ms] + [(i, tot, -1)]
        eff: list = []                                          # (row, new value, effect on the gap)
        for j, v, sg in cells:
            eff.append([(j, nv, sg * (nv - v)) for nv in slips(v, east)])
        for k, es in enumerate(eff):
            for j, nv, e in es:
                if abs(e - need) <= _tol(tot):
                    sols[1].add(((j, nv),))
        if not sols[1]:
            for k in range(len(eff)):
                index: dict = {}
                for j, nv, e in eff[k]:
                    index.setdefault(e, []).append((j, nv))
                for m in range(k + 1, len(eff)):
                    for j2, nv2, e2 in eff[m]:
                        for j1, nv1 in index.get(need - e2, []):
                            sols[2].add(tuple(sorted(((j1, nv1), (j2, nv2)))))
    for n in (1, 2):
        if sols[n]:
            return [list(x) for x in sorted(sols[n])]
    return []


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


def check_ties(stmts: dict, stats: dict | None = None) -> list[Finding]:
    """stats, when given, counts the cross-statement comparisons that held (\"hit\") and that did not (\"miss\")."""
    out = []
    stats = stats if stats is not None else {}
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
            between = sum((v(j) or 0) for j in range(n + 1, e) if row_kind(cf.rows[j]) != "head") if None not in (n, e) and e > n else 0
            if None not in (n, e, b) and None not in (v(n), v(e), v(b)) and abs(v(b) + v(n) - v(e)) > _tol(v(e)) \
                    and abs(v(b) + v(n) + between - v(e)) > _tol(v(e)):          # the effect of exchange rates is often a line between the two
                out.append(Finding("cash_roll", "fail", f"opening cash plus the change does not give closing cash ({cf.columns[c]})",
                                   [(cf.key, b, c), (cf.key, n, c), (cf.key, e, c)]))
        # same company: net income and closing cash tie across statements, matched by the year in the header
        for pl in _stmt_of(stmts, "pl"):
            ni_p, ni_c = _find(pl, "net_income"), _find(cf, "net_income")
            if ni_c is None and _find(cf, "pretax_income") is not None and _find(pl, "pretax_income") is not None:
                ni_p, ni_c = _find(pl, "pretax_income"), _find(cf, "pretax_income")   # a cash flow that starts pre-tax
            if ni_p is None or ni_c is None:
                # the cash flow's own profit line, unlabelled: a line that starts with profit, income or loss, never a
                # cost such as "expected credit loss" (Oriental Weavers 2023: it was taken as the profit and failed)
                ni_c = next((i for i, r in enumerate(cf.rows) if row_kind(r) != "head" and role_of(r.label) == ""
                             and re.search(r"^(net )?(profit|income|loss|earnings)\b|ربح|خساره|دخل", fold(r.label).strip())
                             and not re.search(r"credit|impair|provision|expected|interest|tax\b|خسائر ائتمان",
                                               fold(r.label))), None) if ni_c is None else ni_c
            if ni_p is None or ni_c is None:
                continue
            for cp, hp in enumerate(pl.columns):
                for cc, hc in enumerate(cf.columns):
                    yp, yc = N.year_of(hp), N.year_of(hc)
                    if yp and yp == yc and cp < len(pl.rows[ni_p].vals) and cc < len(cf.rows[ni_c].vals):
                        x, y = pl.rows[ni_p].vals[cp], cf.rows[ni_c].vals[cc]
                        if x is not None and y is not None:
                            stats["hit" if abs(x - y) <= _tol(x) else "miss"] = stats.get("hit" if abs(x - y) <= _tol(x) else "miss", 0) + 1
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
                        if x is not None and y is not None:
                            stats["hit" if abs(x - y) <= _tol(x) else "miss"] = stats.get("hit" if abs(x - y) <= _tol(x) else "miss", 0) + 1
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
