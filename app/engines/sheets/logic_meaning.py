"""What an audit finds only when it knows what a row means (logic.py runs these): interest on the average balance where the file says the opening one, a
date with day and month swapped, a result whose name says "minimum" over a formula that takes the average.

A label is a weak witness: what rests on one is a question. A date out of the rhythm of the dates beside it is proved by those dates."""
from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict

from engines.sheets import words as W
from engines.sheets.graph import Cell, Table, _neat, walk
from engines.sheets.logic_parts import address


class Meaning:
    """The checks; the book, say() and the helpers come from logic.Logic."""

    # ---------------------------------------------------------------------------------------------- the balance that interest is charged on
    def balance_basis(self) -> None:
        """Interest on the average balance while the file says opening, or while the other loans of the file are charged on another one."""
        b, found = self.b, []
        for t in self._tables("period"):
            for ln in t.lines:
                if ln.kind not in ("interest", "interest_income") or b.is_ratio(ln.list()[0]):
                    continue
                at = [(i, ln.cells[i]) for i in t.order() if i in ln.cells and t.heads[i].period and ln.cells[i].tree is not None and ln.cells[i].link is None]
                how = [w for i, x in at for w in [self._basis(t, x)] if w]
                if len(how) >= 2 and len(set(how[1:])) == 1:       # the first period can start in its own way
                    found.append((t, ln, at[-len(how)][1] if len(how) < len(at) else at[0][1], how[-1], len(how)))
        if not found:
            return
        notes = [(y, basis) for y in b.cells.values() if len(found) == 1 and isinstance(y.v, str) and y.f is None and y.v != found[0][1].label for basis in [_basis_said(y.v)] if basis]
        told = set()
        for t, ln, x, how, n in found:
            own, where = _basis_said(ln.label, True), "Its name says"
            if not own and len({basis for _, basis in notes}) == 1:
                own, where = notes[0][1], f"{notes[0][0].where} says '{' '.join(notes[0][0].v.split())[:80]}':"
            if own:
                told.add(id(ln))
                if own != how:
                    self._basis_hit(x, n, how, f"{where} {_BASES[own]}", own)
        if len(found) - len(told) < 1 or len(found) < 2:
            return
        alike = [(ln, x, how, n) for _, ln, x, how, n in found if ln.kind == "interest" and not W._has(f"{ln.label} {ln.section} {x.sheet}", _DRAWN_DAILY)]
        ways = defaultdict(list)
        for ln, x, how, n in alike:
            ways[how].append((ln, x, n))
        if len(ways) != 2:
            return
        few, many = sorted(ways, key=lambda w: (len(ways[w]), w != "average"))
        if len(ways[few]) == len(ways[many]) and "average" not in ways or len(ways[few]) > 1 and len(ways[few]) == len(ways[many]):
            return
        for ln, x, n in ways[few]:
            if id(ln) not in told:
                like = ways[many][0]
                self._basis_hit(x, n, few, f"{b.called(like[1])} ({like[1].where}) is charged on {_BASES[many]}" + (f", like {len(ways[many]) - 1} more" if len(ways[many]) > 1 else ""), many)

    def _basis_hit(self, x: Cell, n: int, how: str, why: str, want: str) -> None:
        more = f", in all {n} periods" if n > 1 else ""
        self.say("average_basis", x, f"{_neat(x.f)} charges interest on {_BASES[how]}{more}", why, f"Charge it on {_BASES[want]}, or correct the words")

    def _basis(self, t: Table, x: Cell) -> str:
        """"average", "opening" or "closing": the balance that a formula charges its rate on; "" when that can't be told."""
        b, own = self.b, self.b_period(x)
        ys = [y for y in dict.fromkeys(b.reads(x)) if y.num and not b.is_ratio(y) and b.kind(y) not in ("days", "rate", "fx", "time")]
        if not own or not ys or len(ys) > 3:
            return ""
        at = set()
        for y in ys:
            p = self.b_period(y)
            name = b.name(y)
            side = "opening" if W.opening(name) else "closing" if W.closing(name) else ""
            if W._has(name, _MEAN):
                at.add("average")
            elif not p or p[0] != own[0]:
                return ""
            elif side == "opening" and p == own or side == "closing" and p[1] == own[1] - 1:
                at.add("opening")
            elif side == "closing" and p == own:
                at.add("closing")
            else:
                return ""
        halves = any(n[0] == "f" and n[1] == "AVERAGE" or n[0] == "n" and n[1] in (2.0, 0.5) for n in walk(x.tree))
        if at == {"opening", "closing"}:
            return "average" if halves else ""
        return next(iter(at)) if len(at) == 1 and len(ys) == 1 else ""

    # ---------------------------------------------------------------------------------------------- dates
    def dates(self) -> None:
        """5 January, 5 February, 3 May, 5 April: a date read with its day and month the wrong way round."""
        for sh in self.b.sheets:
            lines: dict = defaultdict(list)
            for r, row in self.b.by_sheet[sh].items():
                for c, x in row.items():
                    d = _day(x.v) if x.c == c else None
                    if d is not None:
                        lines["c", c].append((r, x, d))
                        lines["r", r].append((c, x, d))
            for xs in lines.values():
                xs.sort(key=lambda p: p[0])
                done: set = set()
                for alike, gap in ((True, 1), (False, 1), (False, 3)):     # the payments alone, then with the start date above them
                    for run in self._date_runs(xs, alike, gap):
                        if not done & {x.key for x, _ in run} and self._dates_in(run):
                            done |= {x.key for x, _ in run}

    def _date_runs(self, xs: list, alike: bool, gap: int) -> list:
        """The dates that stand next to each other, up to `gap` cells apart; `alike`: under one name, "Payment 1", "Payment 2"."""
        runs: list = []
        last = None
        for at, x, d in xs:
            name = W.norm(re.sub(r"\d+", " ", self.b.row_name(*x.key)[0])) if alike else ""
            if last is None or at - last[0] > gap or name != last[1]:
                runs.append([])
            runs[-1].append((x, d))
            last = at, name
        return runs

    def _dates_in(self, run: list) -> bool:
        """Tells the turned dates of a run. True: something was found, or the run keeps a rhythm as it stands, so nobody need look again."""
        if len(run) < 3 or not any(_swap(d) and x.f is None for x, d in run):
            return False
        days = [d for _, d in run]
        off, beat = _off_beat(days) or ((), "")
        level, hits = "fault" if len(days) - len(off) >= 3 else "question", [k for k in off if run[k][0].f is None]
        for k in hits[:3]:
            x, d = run[k]
            s = _swap(d)
            more = f", like {len(hits) - 3} more dates here" if len(hits) > 3 and k == hits[2] else ""
            self.say("date_swapped", x, f"it holds {_said(d)}, and day and month look swapped{more}", f"The dates beside it come {beat}", f"Type {_said(s)}", level=level, fix=f"=DATE({s.year},{s.month},{s.day})")
        return bool(hits) or len(run) >= 4 and _keeps_beat(days)

    # ---------------------------------------------------------------------------------------------- a name and its function
    def _full_name(self, x: Cell) -> str:
        head = self.b.named(x)[2] or self.b.header(*x.key)
        return f"{self.b.name(x)} | {head.text if head is not None and not head.period else ''}"

    def named_functions(self) -> None:
        """"Minimum DSCR" over the average of the row, "Peak debt" over its lowest figure."""
        b = self.b
        for x in b.formulas:
            f = x.tree
            if f is None or f[0] != "f" or f[1] not in _TAKES or len(f[2]) != 1 or f[2][0][0] != "r" or not f[2][0][7]:
                continue
            head = b.named(x)[2]
            text = f"{b.name(x)} | {head.text if head is not None and not head.period else ''}"
            says = {fn for fn, words in _TAKES.items() if W._has(text, words)}
            vs = [y.v for y in b.inside(f[2][0]) if y.num]
            if len(says) != 1 or f[1] in says or len(vs) < 3 or min(vs) < 0 or min(vs) == max(vs) or f[1] == "MEDIAN" and says == {"AVERAGE"}:
                continue
            want = says.pop()
            if {f[1], want} == {"MIN", "MAX"} and W._has(text, _LIMITS):
                continue
            if {f[1], want} == {"MIN", "MAX"} and W._has(text, _COVERS):      # the smallest team that covers every shift is the highest need of them
                continue
            self.say("label_says", x, f"{_neat(x.f)} takes the {_TOOK[f[1]]} of the {'column' if f[2][0][2] != f[2][0][4] else 'row'}", f"Its name says the {_TOOK[want]}", "Say which of the two is meant", level="question")
        for x in b.formulas:                                       # "Median" that links the cell named "Mean"
            y = b.cells.get(x.link[1:4]) if x.link else None
            says, has = ({fn for fn, words in _TAKES.items() if W._has(self._full_name(z), words)} if z is not None else set() for z in (x, y))
            if len(says) != 1 or len(has) != 1 or says == has or not {*says, *has} <= {"AVERAGE", "MEDIAN"} and not W.tokens(b.name(x)) & W.tokens(b.name(y)) - {w for fn in _TAKES for p in _TAKES[fn] for w in p.split()}:
                continue
            if says == {"AVERAGE"} and has == {"MEDIAN"}:
                continue
            near = [z for d in (1, -1, 2, -2, 3, -3) for z in (b.cells.get((y.sheet, y.r + d, y.c)), b.cells.get((y.sheet, y.r, y.c + d))) if z is not None and z.num and W._has(self._full_name(z), _TAKES[min(says)])]
            self.say("label_says", x, f"{_neat(x.f)} is {b.called(y)}", f"Its name says the {_TOOK[min(says)]}", f"Take it from {near[0].at}" if near else "Take the figure that the name says, or correct the name", level="question",
                     fix=f"={address(near[0], x.sheet)}" if near else None)


# ------------------------------------------------------------------------------------------------ words
_MEAN = W._phrases("average|avg|mean|moyen|moyenne|متوسط")
_DRAWN_DAILY = W._phrases("revolver|revolving|rcf|overdraft|credit line|working capital facility|commitment|construction|decouvert|ligne de credit|سحب على المكشوف|تسهيل متجدد")
_LIMITS = W._phrases("drawdown|need|requirement|shortfall|gap|deficit|besoin|floor|cap|العجز")
_BASES = {"average": "the average balance", "opening": "the opening balance", "closing": "the closing balance"}
_SAYS = {"average": W._phrases("average balance|average debt|average loan|average cash|average outstanding|average principal|on average|on the average|mean balance|solde moyen|encours moyen|dette moyenne|sur la moyenne|متوسط"),
         "opening": W._phrases("opening balance|opening debt|opening loan|opening cash|opening principal|beginning balance|beginning of the|start of the|balance brought forward|solde d'ouverture|solde initial|encours d'ouverture|"
                               "debut de|رصيد اول|الرصيد الافتتاحي|رصيد افتتاحي|اول المدة|بداية"),
         "closing": W._phrases("closing balance|closing debt|closing loan|closing cash|closing principal|ending balance|end of the|year end balance|solde de cloture|solde final|encours de cloture|fin de|الرصيد الختامي|رصيد اخر|اخر المدة|نهاية")}
_INTEREST = tuple(p for k, ps in W._KINDS if k in ("interest", "interest_income") for p in ps if p != " charge ")
_NOT = W._phrases("not|no longer|instead of|rather than|unlike|changed from|ne pas|pas|non|au lieu|et non|ليس|بدلا|لا")
_TAKES = {"MIN": W._phrases("minimum|min|lowest|smallest|trough|minimal|minimale|plus bas|plus faible|الادنى|ادنى|الحد الادنى|اقل"),
          "MAX": W._phrases("maximum|max|highest|largest|maximal|maximale|plus haut|plus eleve|الاقصى|اقصى|الحد الاقصى|اعلى|ذروة"),
          "AVERAGE": W._phrases("average|avg|mean|moyen|moyenne|متوسط|المتوسط"), "MEDIAN": W._phrases("median|mediane|الوسيط")}
_COVERS = W._phrases("cover|covers|covering|enough|size|facility|team|crew|staff|staffing|headcount|stock|inventory|capacity|fleet|to hold|to order|to charge|needed|required|break even|breakeven|effectif|equipe|taille|couvre|couvrir|capacite|"
                     "حجم|فريق|يغطي|تغطي|مخزون|طاقة")
_TOOK = {"MIN": "lowest figure", "MAX": "highest figure", "AVERAGE": "average", "MEDIAN": "median"}


def _basis_said(text: str, own: bool = False) -> str:
    """"average", "opening" or "closing" when a sentence of the file says which balance interest is charged on, and names one alone. The name of a line of
    interest (own) needs no word for interest."""
    n = W.norm(text)
    if not own and (len(text) > 300 or len(text.split()) < 4 or not any(p in n for p in _INTEREST)) or any(p in n for p in _NOT):
        return ""
    says = [b for b, words in _SAYS.items() if any(p in n for p in words)]
    return says[0] if len(says) == 1 else ""


# ------------------------------------------------------------------------------------------------ dates
def _day(v) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date() if not (v.hour or v.minute) and 1950 <= v.year <= 2150 else None
    return v if isinstance(v, dt.date) and 1950 <= v.year <= 2150 else None


def _swap(d: dt.date) -> dt.date | None:
    return dt.date(d.year, d.day, d.month) if d.day <= 12 and d.day != d.month else None


def _said(d: dt.date) -> str:
    return f"{d.day} {d:%B %Y}"


def _month(d: dt.date) -> int:
    return d.year * 12 + d.month - 1


def _off_beat(days: list) -> tuple | None:
    """(the places of the swapped dates, the rhythm in words) when all dates keep one rhythm once those few are turned round, and don't as they stand."""
    n, best = len(days), None
    fixed = [(k, d) for k, d in enumerate(days)]
    for a in range(n):
        for c in range(a + 1, min(n, a + 4)):
            for beat in _beats(fixed[a], fixed[c]):
                off = []
                for k, d in fixed:
                    want = beat[0](k)
                    if want is None or d != want:
                        if want is None or _swap(d) != want:
                            break
                        off.append(k)
                else:
                    if not off:
                        return None                                # it keeps a rhythm as it stands
                    if best is None or len(off) < len(best[0]):
                        best = off, beat[1]
    return best if best and n - len(best[0]) >= max(2, len(best[0]) + 1) else None


def _keeps_beat(days: list) -> bool:
    return any(all(beat[0](k) == d for k, d in enumerate(days)) for beat in _beats((0, days[0]), (1, days[1])))


def _beats(p: tuple, q: tuple) -> list:
    """The rhythms two dates of a row can stand in: a number of months on the same day or on the last day, or a number of days."""
    (i, a), (j, c) = p, q
    gap, out = j - i, []
    months, days = _month(c) - _month(a), (c - a).days
    if months > 0 and months % gap == 0:
        step = months // gap
        last = [(x + dt.timedelta(days=1)).day == 1 for x in (a, c)]
        name = {1: "a month apart", 3: "a quarter apart", 12: "a year apart"}.get(step, f"{step} months apart")
        if a.day == c.day:
            out.append((lambda k: _at(_month(a) + (k - i) * step, a.day), name + f", on day {a.day} of the month"))
        if all(last):
            out.append((lambda k: _at(_month(a) + (k - i) * step, 31), name + ", at the end of the month"))
    if days > 0 and days % gap == 0 and days // gap <= 28:
        step = days // gap
        out.append((lambda k: a + dt.timedelta(days=(k - i) * step), {1: "a day apart", 7: "a week apart", 14: "two weeks apart"}.get(step, f"{step} days apart")))
    return out


def _at(month: int, day: int) -> dt.date | None:
    y, m = divmod(month, 12)
    if not 1900 <= y <= 2200:
        return None
    end = (dt.date(y + (m == 11), (m + 1) % 12 + 1, 1) - dt.timedelta(days=1)).day
    return dt.date(y, m + 1, min(day, end))
