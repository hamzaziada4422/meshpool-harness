"""What a senior reviewer asks before signing a model, with what hangs on it. Nothing here is a fault: the figures may be right, and only the person
knows where they come from.

    questions(path, words) -> [finding]
        "source"    typed figures that say nowhere where they come from: one question for all of them, with the one that moves the answer most
        "peers"     a valuation multiple typed in with no company behind it: what one turn of it is worth
        "reason"    key assumptions changed after the build with no reason given (assumption_log.py)

A list, a tracker, a plain budget, a layout without a Source column and a figure the person gave in the chat get no question. Each finding has the
form of the others (logic.py, effect.py) with "asks", its name above, and "about", the names of the figures it is about."""
from __future__ import annotations

import re
from statistics import median

from engines.sheets import words as W
from engines.sheets.effect import _key, _label, _others, outputs
from engines.sheets.graph import Book, Cell

SECONDS = 8.0                                     # for moving the inputs of one workbook
MOST = 80                                         # inputs that are moved; the others are only counted
_INPUTS = re.compile(r"(?i)input|assumption|driver|param|hypoth[eèé]s|donn[ée]es d.entr|entr[ée]es|افتراض|فرضي|مدخلات|المعطيات")
_PEER_TABS = re.compile(r"(?i)comps\b|comparable|precedent|\bpeers?\b|multiples|transactions|سابقة|مقارن|المضاعفات")
# a choice of the person, not a figure somebody measured: which case runs, how long it is held, the days of a year
_CHOSEN = re.compile(r"(?i)scenario|scénario|\bcase\b|switch|toggle|select|choice|\bstep\b|\bspread of the grid|number of (?:years|months|periods)|"
                     r"days (?:in|per) (?:a |the )?year|"
                     r"^(?:half[- ]?years?|years?|quarters?|months?) of (?:the )?(?:construction|building|operation|hold|holding|forecast|projection|plan|grace|ramp|concession)|holding period|"
                     r"^(?:semestres?|ann[ée]es?|mois) (?:de|d[’']) ?(?:construction|exploitation|d[ée]tention|pr[ée]vision|projection)|^(?:سنوات|أشهر|عدد) .*(?:البناء|الإنشاء|التشغيل|التوقع)|"
                     r"months (?:in|per) (?:a |the )?year|convention|rounding|tolerance|سيناريو|الحالة المختارة")
_CONSTANTS = frozenset((1, 12, 52, 100, 360, 365, 366, 1000, 1_000_000))
_NOT_VALUE = re.compile(r"(?i)grid|step|width|range|weight|sensitiv|source|spread|premium|debt|leverage|borrow|dette|الدين|covenant|money|invested|moic|"
                        r"implied|implicite|ضمني|market multiple today|current")
_PEERS = re.compile(r"(?i)\bpeers?\b|comparable|\bcomps\b|compan(?:y|ies)|\bdeals?\b|transaction|precedent|median|average|\bmean\b|sector|"
                    r"soci[ée]t[ée]s|m[ée]diane|moyenne|op[ée]rations|الوسيط|وسيط|متوسط|شركات|مقارن|نظير|صفقات")
_CLAIMS = re.compile(r"(?i)\bpeers?\b|comparable|\bcomps\b|مماثل|مقارن|نظير")
_AS_ENTRY = re.compile(r"(?i)\bentry\b|\bpurchase multiple|\bpaid\b|offer|agreed|contract|term sheet|damodaran|entr[ée]e|acquisition|offre|الدخول|الشراء|العرض")
_MIDDLE = re.compile(r"(?i)median|average|\bmean\b|\blow\b|\bhigh\b|lowest|highest|quartile|m[ée]diane|moyenne|وسيط|متوسط")
_X = r"\d{1,3}(?:[.,٫]\d+)?\s*(?:[x×](?![a-z])|fois\b|مرة|مرات|ضعف)"
_NOT_NAMES = frozenset("""a an and the our own of in on at to for from by with as per than its this that peer peers comparable comparables comps company companies listed quoted sector industry
    market median mean average range set group view source multiple multiples exit entry terminal ev ebitda ebit ltm ntm fy cy sales revenue x december january february march april may
    june july august september october november dec jan feb mar apr jun jul aug sep sept oct nov q1 q2 q3 q4 h1 h2 trading precedent precedents transaction transactions deal deals
    management analyst estimate assumption assumed based plan team board banker conservative prudent la le les des du de et société sociétés comparables médiane moyenne secteur
    multiple décembre janvier février mars avril mai juin juillet août septembre octobre novembre usd eur gbp egp sar aed food retail software european global us uk egyptian""".split())


def names_peers(text) -> bool:
    """Two companies or deals or more stand behind a multiple: each with its own ("Alpha 10.5x, Beta 9,8x", "10.5x for Alpha"), or as a list
    ("median of Alpha, Beta and Gamma")."""
    t = " ".join(str(text or "").split())
    names = {w.casefold() for w in re.findall(r"(?<![\w&])[^\W\d_a-z][\w&'’.-]*[\w&](?=[\s,;:()]|\.|$)", t) if w.strip(".'’").casefold() not in _NOT_NAMES}
    figures = len(re.findall(_X, t))
    if figures >= 2 and (len(names) >= 2 or re.search(r"[\u0600-\u06ff]", t)):
        return True
    return len(names) >= 2 and bool(_PEERS.search(t))


def _own_words(value, words: str) -> bool:
    """The person gave this figure in the chat: they know where it comes from."""
    text = str(words or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789."))
    for n, pct in re.findall(r"(?<![\w.,])(\d[\d,]*(?:\.\d+)?|\d+,\d{1,2})\s*(%|٪|percent|per cent|pour cent)?", text):
        for plain in {n.replace(",", ""), n.replace(",", ".") if n.count(",") == 1 and "." not in n else n.replace(",", "")}:
            for k in ((0.01, 1) if pct else (1,)):
                if abs(float(plain) * k - abs(value)) <= 1e-9 * max(1.0, abs(value)):
                    return True
    return False


_ANSWERS = ("dcf_per_share", "dcf_equity", "dcf_ev")


class _Asker:
    def __init__(self, path: str, wb, words: str):
        from openpyxl import load_workbook

        from engines.sheets import qa
        from engines.sheets.shake import Machine
        vals, self.why = qa.values_or_why(path)
        self.path, self.wb, self.words = path, wb, words
        self.b = Book(wb, vals if vals is not None else load_workbook(path, data_only=True))
        self.m, self.out, self.lines = None, [], []
        if self.b.too_big:
            self.why = "the workbook holds too many cells to work it out here"
        elif not self.why:
            self.m = Machine(self.b, SECONDS)
            self.why = f"the model could not be worked out here: {self.m.why}" if self.m.why else ""
        if not self.why:
            # a workbook our own engine built says itself which cell is the answer
            own = [x for n in _ANSWERS if n in wb.defined_names and (x := self.b.cells.get(_key(self.b, wb.defined_names[n].attr_text) or ())) is not None and x.num]
            self.out = own[:1] + [x for x in outputs(self.b, self.m) if x not in own[:1]]
            self.lines = [(x, [x, *_others(self.b, x)]) for x in self.out]

    def moves(self, new: dict) -> tuple:
        """(the results that change with these inputs, best first, or None when that isn't known; how much the answer moves)."""
        if self.why:
            return None, 0.0
        if not any(set(self.m.reach(k)) & {y.key for _, ys in self.lines for y in ys} for k in new):
            return [], 0.0
        try:
            got = self.m.move(new, {y.key for _, ys in self.lines for y in ys})
        except TimeoutError:
            return None, 0.0
        effect, weight, dark = [], 0.0, False
        for n, (_, ys) in enumerate(self.lines):
            for y in ys:                                          # the result itself, else the year or case of it that moves
                now, then = self.m.v.get(y.key), got.get(y.key)
                if y.key in {k for key in new for k in self.m.reach(key)} and y.key not in got:
                    dark = True
                if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (now, then)) or abs(then - now) <= 1e-9 * max(1.0, abs(now)):
                    continue
                share = abs(then - now) / (abs(now) or 1.0)
                effect.append({"cell": y.where, "label": _label(self.b, y), "now": float(now), "fixed": float(then)})
                weight = max(weight, share / (1 if not n else 1e3))      # the first result is the answer; the others count when it stands still
                break
        return (effect or (None if dark else []), weight)


def _next(v, fmt: str):
    """The figure a tenth higher; a small count one higher."""
    if isinstance(v, int) and abs(v) <= 20 and "%" not in fmt:
        return v + (1 if v > 0 else -1)
    return float(f"{v * 1.1:.12g}")


def _finding(rule: str, asks: str, x: Cell, label: str, message: str, effect, about: list, **more) -> dict:
    return {"rule": rule, "level": "question", "asks": asks, "where": x.where, "kind": asks, "said": message, "message": message, "label": label, "now": x.v, "pct_in": "%" in str(x.fmt or ""),
            "effect": effect[:1] if effect else effect, "about": about, "weight": 0.0, **more}


def no_source(b: Book, wb, before=None, skip=frozenset(), words: str = "", black: bool = False) -> list:
    """The typed inputs of a model that say nowhere where they come from: [(name, its cells)]. [] for a list, a budget of plain amounts, a layout that
    keeps its sources elsewhere. black: inputs in black with no Source column count too. Nobody is asked about those at the end of a turn, for a
    workbook laid out so would get the same question every time; an audit names them."""
    from engines.forge.plain_budget import bank_tabs, is_plain_budget
    from engines.forge.validate_xlsx import is_model
    from engines.sheets.qa import unsourced
    if b.too_big or is_plain_budget(wb):
        return []
    rows = unsourced(wb, any_colour=True, inputs=_INPUTS, black=black)
    alone = {k for k, xs in b.one.items() if any((x.sheet, x.r) != k[:2] for x in xs)}      # a formula elsewhere reads this figure by itself
    model = is_model(wb.sheetnames) or bank_tabs(wb.sheetnames) or any((g["sheet"], g["row"], c) in alone and any(x.sheet != g["sheet"] for x in b.one[(g["sheet"], g["row"], c)])
                                                                       for g in rows for c in g["cols"])
    if not model:
        return []
    old = {(g["sheet"], g["label"]) for g in before or ()}
    left = []
    for g in rows:
        keys = [k for c in g["cols"] if (k := (g["sheet"], g["row"], c)) in b.cells and k not in skip]
        cells = [b.cells[k] for k in keys if b.cells[k].typed]
        if not cells or (g["sheet"], g["label"]) in old or not (g["column"] or _INPUTS.search(g["sheet"])):
            continue                                              # a layout without a Source column is left alone, but for a sheet of inputs
        if not (_INPUTS.search(g["sheet"]) or _PEER_TABS.search(g["sheet"]) or any(x.key in alone for x in cells)):
            continue                                              # a row of a list: only a total or its own row reads it
        name = b.name(cells[0]) or g["label"]
        if W.period(name):                                        # the years of a case table stand over it
            name = b.said(cells[0])[0] or name
        if _CHOSEN.search(name) or W.kind(name) == "time" or all(x.v in _CONSTANTS and "%" not in str(x.fmt) and abs(x.v) != 1 or _own_words(x.v, words) for x in cells):
            continue
        left.append((name, cells))
    return left


def _sources(a: _Asker, before, skip: set) -> list:
    left = no_source(a.b, a.wb, before, skip, a.words)
    moved = []
    for n, (name, cells) in enumerate(left):
        new = {x.key: _next(x.v, str(x.fmt or "")) for x in cells}
        effect, weight = a.moves(new) if n < MOST else (None, 0.0)
        if effect != []:                                          # nothing rests on it: no one has to ask
            by = abs(new[cells[0].key] / cells[0].v - 1)          # 5 to 6 is no tenth: the inputs are compared as if each had moved by the same share
            moved.append((weight / by, -n, name, cells, new, effect))
    if not moved:
        return []
    _, _, name, cells, new, effect = max(moved, key=lambda t: t[:2])
    x, n = cells[0], len(moved)
    names = [f"{t[2][:60]} ({t[3][0].where})" for t in sorted(moved, key=lambda t: (-t[0], -t[1]))]
    listed = ", ".join(names[:12]) + (f" and {n - 12} more" if n > 12 else "")
    said = (f"{n} typed figures have" if n > 1 else "a typed figure has") + f" no source: {listed}. Write beside each where it comes from (name, date), or that it is an assumption and why. Do not make a source up"
    return [_finding("md:source_missing", "source", x, name, said, effect, [t[2] for t in moved], count=n, then=new[x.key], effect_why=a.why if effect is None else "")]


def _said_of(b: Book, x: Cell, kind: str) -> str:
    """Every word written about a multiple: beside it, in the other rows that carry its name, in a note on the cell."""
    out = []
    for y in b.cells.values():
        if isinstance(y.v, str) and y.f is None and y.c > x.c and y.sheet == x.sheet and y.r == x.r:
            out.append(y.v)
        elif isinstance(y.v, str) and y.f is None and kind == "exit_multiple" and (y.sheet, y.r) != (x.sheet, x.r) and W.kind(b.row_name(y.sheet, y.r, y.c)[0]) == kind:
            out.append(y.v)
    note = b.wb[x.sheet].cell(row=x.r, column=x.c).comment
    return " | ".join([*out, note.text if note is not None else ""])


def _from_table(b: Book, v: float) -> bool:
    """The multiple is the middle of the peers or deals listed in the workbook, or a figure worked out under them. One that says so and is another
    figure ("peer median", 9x, over peers with a median of 10.5x) is not."""
    for sh in (s for s in b.sheets if _PEER_TABS.search(s)):
        cols: dict = {}
        for x in b.cells.values():
            if x.sheet == sh and x.num and b.kind(x) in ("multiple", "exit_multiple"):
                cols.setdefault(x.c, []).append(x)
        for xs in cols.values():
            peers = [x.v for x in xs if not _MIDDLE.search(b.name(x) or b.label(x))]
            found = [x.v for x in xs if x.f and _MIDDLE.search(b.name(x) or b.label(x))] + ([median(peers), sum(peers) / len(peers)] if len(peers) >= 2 else [])
            if any(abs(v - y) <= 0.051 for y in found):
                return True
    return False


def _multiples(a: _Asker) -> tuple:
    """(questions, the cells they are about)"""
    from engines.valuation.dcf_md import is_dcf
    b, out, cells, strict = a.b, [], set(), None
    heads, entry = b.headings(), [x.v for x in b.cells.values() if x.num and b.kind(x) == "entry_multiple"]
    rows: dict = {}
    for x in b.cells.values():
        if x.typed and x.v > 0 and x.key not in heads and x.key not in cells and not _PEER_TABS.search(x.sheet):
            lab, kind, _ = b.named(x)
            if kind in ("exit_multiple", "multiple") and not _NOT_VALUE.search(b.name(x) or lab) and not W.limit(lab):
                rows.setdefault((x.sheet, x.r), []).append((x, kind))
    for xs in rows.values():
        x, kind = xs[0]
        same = [y for y, _ in xs]
        text = _said_of(b, x, kind)
        column = max((y.key for y in b.cells.values() if isinstance(y.v, str) and y.r < x.r and y.sheet == x.sheet and y.c > x.c and W.names_source(y.v) and len(y.v) <= 40), default=None)
        if not text.strip(" |") and not column or names_peers(text) or _AS_ENTRY.search(text) or _PEERS.search(text) and _from_table(b, x.v):
            continue
        if entry and max(y.v for y in same) <= max(entry) + 1e-9 or all(_own_words(y.v, a.words) for y in same):
            continue                                              # sold for no more than it was bought for: nothing rests on a better market
        if text.strip(" |") and _CLAIMS.search(text) and not any(_PEER_TABS.search(s) for s in b.sheets):
            strict = bool(entry) or is_dcf(a.path) if strict is None else strict
            if not strict:                                        # "Peers" is enough in a plan or a loan; in a valuation or a buyout the multiple is most of the answer
                continue
        new = {y.key: y.v + 1 for y in same}
        effect, _ = a.moves(new)
        if effect == []:
            continue
        name, beside = b.name(x) or b.label(x), b.cells.get((x.sheet, x.r, column[2])) if column else None
        beside = str(beside.v) if beside is not None and beside.v else text.split(" | ")[0]
        cells |= {y.key for y in same}
        out.append(_finding("dcf:exit_peers", "peers", x, name, f"{name}, {x.v:g}x, names no peers"
                            f"{': ' + beside[:80] if beside else ''}. Name the companies or deals it rests on, each with its multiple and the date. Do not make them up",
                            effect, [name], then=x.v + 1, effect_why=a.why if effect is None else ""))
    return out[:2], cells


def _changed(path: str, a, was) -> list:
    """`a`: () -> the asker, made only when something changed. `was`: the workbook before this turn; what stood there already is the person's own."""
    from engines.sheets import assumption_log as AL
    found = AL.unexplained(path)
    if not found:
        return []
    a, rows = a(), []
    for f in found:
        x = a.b.cells.get(_key(a.b, f["ref"]) or ())
        if x is None or not x.typed or _own_words(x.v, a.words) or was is not None and x.sheet in was.sheetnames and was[x.sheet][x.at].value == x.v:
            continue
        old = f["old"] if isinstance(f["old"], (int, float)) and not isinstance(f["old"], bool) else None
        effect, weight = a.moves({x.key: old}) if old is not None else (None, 0.0)
        rows.append((weight, x, a.b.name(x) or f["name"], old, effect, f))
    if not rows:
        return []
    rows.sort(key=lambda t: -t[0])
    _, x, name, old, effect, f = rows[0]
    said = " ".join(t[5]["message"] for t in rows[:3])
    return [_finding("dcf:assumption_unexplained", "reason", x, name, said, effect, [f"{t[2]} {t[1].v}" for t in rows], count=len(rows), then=old, effect_why=a.why if effect is None else "")]


def questions(path: str, words: str = "", before=None, edit: bool = False, was=None) -> list:
    """`words`: what the person wrote. `before`: the rows without a source (qa.unsourced) of the person's own file this one was made from.
    edit: the person's own workbook, changed; only what the change itself leaves open is asked. `was`: the workbook before the change."""
    from openpyxl import load_workbook
    made: list = []

    def asker() -> _Asker:
        if not made:
            made.append(_Asker(path, load_workbook(path), words))
        return made[0]
    out = _changed(path, asker, was)
    if edit:
        return out
    a = asker()
    if a.b.too_big or not a.b.formulas:
        return out
    ask, cells = _multiples(a)
    return out + ask + _sources(a, before, cells)
