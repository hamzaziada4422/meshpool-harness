"""What an audit finds only when it knows what a row means (logic.py runs these): a rate on another base than the file names.

A label is a weak witness. A finding is a fault only when a second fact of the file says the same, such as its own words on the base; else it is
a question. A name that explains itself ("Minimum tax on revenue") raises nothing."""
from __future__ import annotations

from engines.sheets import words as W
from engines.sheets.graph import Cell, Line, Table, is_check, walk
from engines.sheets.logic_parts import address, rebuilt


class Meaning:
    """The checks; the book, say() and the helpers come from logic.Logic."""

    # ---------------------------------------------------------------------------------------------- a rate and its base
    def bases(self) -> None:
        """A rate times another line than the one it is a share of, in the whole row."""
        b = self.b
        told = {f["where"] for f in self.out}
        for t in b.tables:
            for ln in t.lines:
                xs = [ln.cells[i] for i in t.order() if i in ln.cells and ln.cells[i].tree is not None and not is_check(ln.cells[i])]
                hits = [(x, h) for x in xs for h in [self._wrong_base(t, ln, x)] if h]
                if not hits or len(hits) < len(xs) - 1 or any(x.where in told for x in xs):
                    continue                                       # one period unlike the others is a slip in the row, and another rule's
                x, h = hits[0]
                more = f", and so do {len(hits) - 1} more cells of the line up to {hits[-1][0].at}" if len(hits) > 1 else ""
                self.say("rate_base", x, h["said"] + more, h["why"], h["should"], level=h["level"], fix=h["fix"] if len(hits) == 1 else None)

    def _shares(self, x: Cell) -> list:
        """[(the product, the rate, the side it is multiplied with)] of a formula."""
        b, out = self.b, []
        for n in walk(x.tree):
            if n[0] != "o" or n[1] != "*":
                continue
            for rate, base in ((n[2], n[3]), (n[3], n[2])):
                while base[0] == "u" and base[1] == "-":
                    base = base[2]
                while rate[0] == "u" and rate[1] == "-":
                    rate = rate[2]
                y = b.cells.get(rate[1:4]) if rate[0] == "r" and not rate[7] else None
                if y is not None and y.num and abs(y.v) <= 100 and b.kind(y) not in _NO_SHARE and (b.is_ratio(y) or 0 < abs(y.v) < 1):
                    out.append((n, y, base))
        return out

    def _wrong_base(self, t: Table, ln: Line, x: Cell) -> dict | None:
        b = self.b
        for _, rate, base in self._shares(x) if not b.is_ratio(x) else ():
            cells = [y for n in walk(base) if n[0] == "r" for y in b.inside(n)[:12] if y.num and not b.is_ratio(y)]
            kinds = {k for y in cells for k in (_family(b.kind(y)), _family(b.kind(b.source(y)))) if k}
            if not cells or not kinds or any(not b.kind(y) and not b.kind(b.source(y)) for y in cells):
                continue                                           # a base with a name of its own: "Taxable profit"
            src = b.source(rate)
            name = f"{b.name(x)} | {ln.section}"
            said = next(((k, words) for text in (b.name(rate), b.name(src), b.row_name(*src.key)[1], b.row_name(*rate.key)[1], b.beside(src), b.name(x)) for k, words in [_share_of(text)] if k), None)
            if said:
                if said[0] not in kinds and not self._from(cells, said[0]):
                    return self._other_base(t, ln, x, base, cells, said[0], f"{src.where} says '{said[1]}'" if W.norm(said[1]) not in W.norm(b.name(x)) else f"Its name says '{said[1]}'", "fault")
                continue
            if self._base_named(f"{name} | {b.name(rate)} | {b.name(src)} | {b.beside(src)} | {b.beside(x)}", kinds, ln.kind):
                continue
            hit = self._tax_base(t, ln, x, rate, base, cells, kinds) if ln.kind == "tax" else self._plain_base(ln, x, rate, src, base, cells, kinds)
            if hit:
                return hit
        return None

    def _from(self, cells: list, kind: str) -> bool:
        """The base is that line itself added up or with something taken off it: net sales out of sales less returns, or a year out of its quarters.
        A cost that is a share of sales is not sales."""
        for y in cells:
            if y.tree is None or any(n[0] == "o" and n[1] not in "+-" or n[0] == "f" and n[1] not in ("SUM", "ROUND", "IFERROR") for n in walk(y.tree)):
                return False
            if not any(_family(self.b.kind(z)) == kind for z in self.b.reads(y)[:20]):
                return False
        return bool(cells)

    def _base_named(self, text: str, kinds: set, own: str) -> bool:
        """The words beside a figure name the base it is worked out on: "Tax (on EBITDA, as agreed)", "Minimum tax on revenue"."""
        n = W.norm(text)
        words = [p for k, ps in W._KINDS if _family(k) in kinds and k != own and _family(k) != _family(own) for p in ps if len(p) > 4]
        if any(p in n for p in words):
            return True
        if not hasattr(self, "_remarks"):                          # sentences of the file, wherever they stand
            self._remarks = [W.norm(y.v) for y in self.b.cells.values() if isinstance(y.v, str) and y.f is None and len(y.v.split()) >= 5]
        mine = [p for k, ps in W._KINDS if k == own for p in ps]
        based = [f"{on}{p}" for p in words for on in _ON]
        return any(any(p in r for p in mine) and any(p in r for p in based) for r in self._remarks)

    def _tax_base(self, t: Table, ln: Line, x: Cell, rate: Cell, base, cells: list, kinds: set) -> dict | None:
        """Tax on EBITDA, sales or the gross margin, while interest or depreciation stands between it and the profit before tax."""
        b = self.b
        text = f"{b.name(x)} | {ln.section} | {b.name(rate)} | {b.name(b.source(rate))}"
        if W._has(text, _OTHER_TAX) or not kinds <= {"ebitda", "revenue", "gross_profit", "cost", "ebit", "cash_flow"}:
            return None
        i = next((i for i, y in ln.cells.items() if y is x), None)
        behind = {y.key for y in cells} | {k for y in cells for k in self._behind(y, 6)}
        lines = [(m, m.cells[i]) for m in t.lines if i in m.cells and m is not ln and m.cells[i].v and not b.is_ratio(m.cells[i])]
        profit = next(((m, y) for m, y in lines if m.kind == "ebt" and y.key not in behind and x.key not in self._behind(y, 6)), None)
        if profit is not None and any(abs(profit[1].v - y.v) <= 1e-9 * abs(y.v) for y in cells):
            return None
        left = [(m, y) for m, y in lines if m.kind in ("interest", "da") and y.key not in behind and x.key not in self._behind(y, 6)]
        after = self._down(x, 2)                                   # what reads the tax also reads what the tax leaves out
        left = [(m, y) for m, y in left if any(y.key in self._behind(z, 3) for z in after)]
        if kinds == {"ebit"} and (profit is None or W._has(text + b.name(cells[0]), _UNLEVERED)):
            return None                                            # tax on EBIT is what a valuation before financing takes
        if profit is None and not left:
            return None
        if profit is not None:
            return self._other_base(t, ln, x, base, cells, "ebt", f"{b.called(profit[1])} stands in {profit[1].at} ({self.show(profit[1].v, profit[1])})", "question", profit[1])
        m, y = left[0]
        return {"said": f"{x.f[:60]} takes the tax off {b.called(cells[0])} ({cells[0].at}, {self.show(cells[0].v, cells[0])})", "why": f"{b.called(y)} of {self.show(y.v, y)} in {y.at} is not in that base, and tax is charged on the profit after it",
                "should": f"Take {y.at} into the base, or say why it stays out", "level": "question", "fix": self._with(x, base, y) if len(cells) == 1 and base[0] == "r" else None}

    def _with(self, x: Cell, base, y: Cell) -> str | None:
        return rebuilt(x, base, ("o", "+", base, ("r", y.sheet, y.r, y.c, y.r, y.c, (False,) * 4, False))) if y.v < 0 else None

    def _plain_base(self, ln: Line, x: Cell, rate: Cell, src: Cell, base, cells: list, kinds: set) -> dict | None:
        """A margin times a cost, an interest rate times sales."""
        b = self.b
        k = b.kind(src) or b.kind(rate)
        if k == "margin" and W._has(b.name(src), _OF_SALES) and kinds <= {"cost", "ebitda", "ebit", "ebt", "net_income", "interest", "tax", "da", "capex", "debt"}:
            why, should = "A margin is a share of revenue", "Take the revenue of the same period"
        elif k in ("rate", "base_rate") and ln.kind in ("interest", "interest_income") and kinds <= {"revenue", "ebitda", "gross_profit", "ebit", "ebt", "net_income", "cost", "capex", "da", "tax", "repayment"}:
            why, should = "Interest is charged on what is owed", "Take the balance of the loan"
        else:
            return None
        return {"said": f"{x.f[:60]} multiplies {b.called(src)} ({src.where}) with {b.called(cells[0])} ({cells[0].at})", "why": why, "should": should, "level": "question", "fix": None}

    def _other_base(self, t: Table, ln: Line, x: Cell, base, cells: list, kind: str, why: str, level: str, right: Cell | None = None) -> dict | None:
        """The finding, with the line that belongs there when the table holds one of that kind and no other."""
        b = self.b
        i = next((i for i, y in ln.cells.items() if y is x), None)
        of = [m for m in t.lines if m is not ln and i in m.cells and _family(m.kind) == kind and m.cells[i].num and not b.is_ratio(m.cells[i])]
        whole = [m for m in of if W.total(m.label)]
        of = whole if len(whole) == 1 else of
        if right is None:
            right = of[0].cells[i] if len(of) == 1 else None
        if right is None and level == "fault":
            level = "question"                                     # nothing in the table shows what the name asks for
        if right is not None and x.key in self._behind(right, 6):
            return None
        fix = None
        if right is not None and base[0] == "r" and not base[7]:
            node = ("r", right.sheet, right.r, right.c, right.r, right.c, base[6] if right.sheet == base[1] else (False,) * 4, False)
            fix = rebuilt(x, base, node if right.v * cells[0].v >= 0 else ("u", "-", node))
        return {"said": f"{x.f[:60]} is worked out on {b.called(cells[0])} ({cells[0].at}, {self.show(cells[0].v, cells[0])})", "why": why, "level": level, "fix": fix,
                "should": (f"Work it out on {right.at}" if right is not None else "Work it out on the base that the name gives") + (f": {fix}" if fix else "")}


# ------------------------------------------------------------------------------------------------ words
_FAMILY = {"rent": "revenue", "inflow": "revenue", "outflow": "cost", "cost_price": "cost", "net_debt": "debt", "fcf": "cash_flow", "cfads": "cash_flow", "nwc_change": "nwc", "drawdown": "debt",
           "nopat": "ebit", "collateral": "value", "entry_price": "value", "ev": "value"}
_NO_SHARE = frozenset(("fx", "probability", "weight", "discount_factor", "price", "cost_price", "days", "time", "multiple", "exit_multiple", "entry_multiple", "leverage", "volume", "shares", "ownership", "moic", "irr"))
_SHARE = W._phrases("% of|share of|in % of|as a % of|percent of|percentage of|per cent of|% on|% du|% de|% des|part du|part de|part des|en % du|en % de|en % des|% من|نسبة من|حصة من")
_OTHER_TAX = W._phrases("vat|sales tax|turnover tax|revenue tax|business tax|gross receipt|withholding|excise|custom|duty|duties|property tax|real estate tax|payroll tax|social|royalty|tonnage|minimum tax|alternative minimum|"
                        "zakat|levy|digital service|trade tax|deferred tax|tva|retenue|cotisation|taxe fonciere|cvae|cfe|taxe professionnelle|ضريبة القيمة المضافة|ضريبة الاستقطاع|ضريبة المبيعات|الزكاة|زكاة|رسوم")
_ON = (" on", " on the", " of", " of the", " from", " sur", " sur le", " sur la", " sur l", " du", " de la", " على", " من")
_UNLEVERED = W._phrases("unlevered|notional|nopat|before financing|on ebit|on operating profit|theorique|operationnel")
_OF_SALES = W._phrases("ebitda margin|gross margin|net margin|operating margin|profit margin|ebit margin|contribution margin|taux de marge|marge brute|هامش الربح|هامش")
def _family(k: str) -> str:
    return _FAMILY.get(k, k)


def _share_of(text: str) -> tuple:
    """(the measure, the words) of a rate that says what it is a share of: "Commission, share of sales", "% of revenue"."""
    n = W.norm(text or "")
    if len(n.split()) > 9:                                         # a sentence beside the figure is about more than its base
        return "", ""
    for p in _SHARE:
        k = n.find(p)
        if k >= 0:
            words = n[k:].split(" | ")[0].strip()
            rest = " ".join(words.split()[len(p.split()):][:4])
            kind = _family(W.kind(rest))
            if kind in _BASE_KINDS:
                return kind, words[:60]
    return "", ""


_BASE_KINDS = frozenset(("revenue", "cost", "ebitda", "ebit", "ebt", "net_income", "gross_profit", "debt", "capex", "equity", "interest", "asset", "nwc", "tax", "value"))
