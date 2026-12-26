"""P13: which figures of a drawn page have a source.

The plan says what each block cites, and the page's source line says it for the page. The renderer used to record only the
figures of the blocks that carry their own "prov", so a figure in a panel or a stat whose source stands in the
page's source line came back as "without a source" (0 of 12 finished decks passed first time, Dec 2026). It now records, for
each page, what the plan says and what the page cites (cites_of), and the checker asks:

  - was the figure written in the plan, in a block that cites a fact or on a page whose source line does (a title or a
    subtitle needs its own facts, or the page's chart gives its figure: a source line speaks for the exhibit); or
  - is it recorded as drawn from a cited chart; or
  - was it written in the plan and does another page of the deck source the same figure (a cover, a summary)? "$455m" is
    not the 455 stores of another page.

A figure nobody wrote in the plan, or on a page that cites nothing, has no source. Whether it agrees with the cited fact is
compared before the draw (build.number_checks)."""
from __future__ import annotations

import re

from .common import SCALE, numbers

_NOT_SAID = {"prov", "title_prov", "subtitle_prov", "calcs", "options", "notes", "source", "footnotes", "chart", "charts",
             "id", "node", "archetype", "layout", "look", "kind", "type", "icon", "decimals", "highlight", "fallback"}
_MARKS = re.compile(r"\*\*|\^\w+")


def _ids(p) -> list:
    return [str(i) for i in dict.fromkeys(p) if i] if isinstance(p, list) else []


def _chart_ids(node) -> list:
    """The facts the charts under this node cite (the chart's own, and each series')."""
    out: list = []
    if isinstance(node, dict):
        for k in ("chart", "charts", "benchmark"):
            for c in node[k] if isinstance(node.get(k), list) else [node.get(k)]:
                if isinstance(c, dict):
                    out += _ids(c.get("prov")) + [i for se in (c.get("series") or []) + (c.get("panels") or []) if isinstance(se, dict)
                                                  for i in _ids(se.get("prov"))]
        for p in node.get("parts") or []:
            out += _chart_ids(p) + (_ids(p.get("prov")) if isinstance(p, dict) and (p.get("chart") or p.get("type") == "chart") else [])
    return list(dict.fromkeys(out))


def cites_of(slide: dict) -> dict:
    """{"source": ids of the source line, "chart": ids of its charts, "said": [[figure as written, its block's ids (None: nothing
    bears it out), whether a heading beside it says its unit]], "plots": [[value, unit]] of its charts, "units": the units of its
    charts, "about": what the page says its chart shows}."""
    if not isinstance(slide, dict):
        return {}
    from .chart_text import Plot
    from .quantity import read
    from .writer_rules import _about, exhibit_charts
    said: list = []
    charts, about = exhibit_charts(slide), _about(slide)
    plots = [Plot(c, about) for c in charts]
    of_chart = _chart_ids(slide) or (_ids(slide["source"].get("prov")) if isinstance(slide.get("source"), dict) else [])

    def walk(node, ids, key="", grid=False):
        if isinstance(node, dict):
            ids, grid = _ids(node.get("prov")) or ids, grid or key == "table" or bool(node.get("unit"))
            for k, v in node.items():
                if k not in _NOT_SAID:
                    walk(v, (_ids(slide.get("title_prov")) if k in ("title", "title_right") else
                             _ids(slide.get("subtitle_prov")) or _ids(slide.get("title_prov")) if k == "subtitle" else ids)
                         if node is slide else ids, k, grid)
        elif isinstance(node, list):
            cited = any(isinstance(v, dict) and _ids(v.get("prov")) for v in node)
            for v in node:                                 # a list that cites line by line: a line without a fact has none
                walk(v, None if cited and isinstance(v, dict) and not _ids(v.get("prov")) else ids, key, grid)
        elif isinstance(node, (str, int, float)) and not isinstance(node, bool):
            text, own = _MARKS.sub("", str(node)), ids
            for raw, _v, _u in numbers(text):
                if not own and key in ("title", "title_right", "subtitle"):
                    f = next((f for f in read(text) if f.raw.startswith(raw) or raw.startswith(f.raw)), None)
                    ids = of_chart if f and any(p.gives(f) for p in plots) else None
                if [raw, ids, grid] not in said:
                    said.append([raw, ids, grid])
    walk(slide, [])
    src = slide.get("source")
    out = {"source": _ids(src.get("prov")) if isinstance(src, dict) else [], "chart": _chart_ids(slide), "said": said}
    if charts:                                             # a drawn chart keeps neither: P14 reads "$590K" by them
        out.update(units=list(dict.fromkeys(str(c.get("unit") or "") for c in charts)), about=about,
                   plots=[[v, str(c.get("unit") or "")] for c in charts for se in c["series"] for v in se["values"] if v is not None])
    b = slide.get("benchmark")
    if isinstance(b, dict) and b.get("companies"):        # drawn as text beside bars that carry no names of their own
        out["bars"] = [str(x) for x in b["companies"]]
    return out if any(out.values()) else {}


def same(v: float, u: str, w: float, t: str) -> bool:
    """One figure written twice: 2.4M and 2,400K, 46% and 46%. A percent is never an amount, a sign is only how it is
    written (a minus, a dash or "down"), and a bare number may be either."""
    v, w = abs(v), abs(w)
    eq = lambda a, b: abs(a - b) <= 1e-9 * max(a, b)                                       # noqa: E731
    pct = {"%", "pp"}
    if u in pct or t in pct:
        return eq(v, w) if u in pct and t in pct else (u == "" or t == "") and (eq(v, w) or eq(v / 100, w) or eq(v, w / 100))
    if "x" in (u, t):
        return eq(v, w) and {u, t} <= {"x", ""}
    a, b = v * SCALE.get(u, 1), w * SCALE.get(t, 1)
    return eq(a, b) or (u == "" or t == "") and any(eq(a, b * k) or eq(a * k, b) for k in (1e3, 1e6, 1e9))


def _read(raw: str) -> list:
    return [(v, u) for _r, v, u in numbers(str(raw))]


def _restates(raw: str, plain: str, unit: str = "") -> bool:
    """Is this the figure another page writes, in the same unit?"""
    from .quantity import read
    from .quantity import unit as unit_of
    for f in read(raw):
        for g in read(plain):
            kind, scale = (g.kind, g.scale) if g.kind and g.kind != "scale" else unit_of(unit)
            if (f.kind or "scale") == (kind or "scale") and any(same_value(v * (f.scale or 1), w * (g.scale or scale or 1)) for v in f.values for w in g.values):
                return True
    return False


def page_ids(cites: dict) -> list[str]:
    """Every fact a page cites, from what cites_of() noted."""
    return list(dict.fromkeys([*(cites.get("source") or []), *(cites.get("chart") or []), *(i for x in cites.get("said") or [] for i in x[1] or [])]))


def same_value(a: float, b: float) -> bool:
    return abs(a - b) <= 0.006 * max(abs(a), abs(b))


def _held(raw: str, v: float, u: str, texts: set, vals: list) -> bool:
    return raw in texts or any(same(v, u, w, t) for w, t in vals)


class Sources:
    """The provenance map of a deck as P13 asks it."""

    def __init__(self, provenance: dict | None):
        P = provenance or {}
        self.drawn = {str(n): self._set([str(e.get("text")).strip() for e in v or [] if e.get("prov")])
                      for n, v in (P.get("slides") or {}).items()}
        self.untraced: dict = {}                           # what the trace looked for in the cited facts and did not find
        for x in (P.get("trace") or {}).get("untraced") or []:
            if isinstance(x, dict):
                self.untraced.setdefault(str(x.get("slide")), set()).add(str(x.get("figure")).strip())
        self.said, self.cited, self.bars, self.told = {}, {}, {}, {}
        self.ids = {str(n): page_ids(c) for n, c in (P.get("cites") or {}).items()}
        self.units = {str(n): c.get("units") or [] for n, c in (P.get("cites") or {}).items()}
        self.about = {str(n): c.get("about") or "" for n, c in (P.get("cites") or {}).items()}
        for n, c in (P.get("cites") or {}).items():
            self.bars[str(n)] = c.get("bars") or []
            here = [str(x[0]).strip() for x in c.get("said") or []]
            borne = [x for x in c.get("said") or [] if x[1] or x[1] is not None and c.get("source")]
            by = [str(x[0]).strip() for x in borne]
            self.told[str(n)] = [(str(x[0]).strip(), bool(x[2:] and x[2])) for x in borne] if c.get("source") or c.get("chart") else []
            self.told[str(n)] += [(f"{v:.10g}", u) for v, u in c.get("plots") or [] if c.get("source") or c.get("chart")]
            self.said[str(n)], self.cited[str(n)] = self._set(here), self._set(by)

    @staticmethod
    def _set(raws: list) -> tuple:
        return set(raws), [x for r in dict.fromkeys(raws) for x in _read(r)]

    def elsewhere(self, n, raw: str) -> bool:
        """Does a page with a source of its own, another one than this, state the figure in the same unit?"""
        for m, told in self.told.items():
            for plain, unit in told if m != str(n) else ():
                if plain == raw or (_restates(raw, plain, unit) if isinstance(unit, str) else _restates(raw, plain) or unit and any(
                        same(v, u, w, t) for _r, v, u in numbers(raw) for w, t in _read(plain))):
                    return True
        return False

    def named(self, n, charts: list) -> list:
        """The charts of a page as P14 reads them: what they cite, their unit, and the names of bars the page writes beside
        them."""
        bars, units = self.bars.get(str(n)) or [], self.units.get(str(n)) or []
        unit = {"unit": units[0]} if len(units) == 1 else {}
        return [dict(c, **unit, **({"categories": bars} if bars and not any(x.isalpha() for x in "".join(map(str, c.get("categories") or [])))
                                              and all(len(se.get("values") or []) == len(bars) for se in c.get("series") or []) else {}))
                for c in charts]

    def has(self, n, raw: str, v: float, u: str) -> bool:
        n, none = str(n), (set(), [])
        if raw in self.untraced.get(n, ()):
            return False
        if any(_held(raw, v, u, *d.get(n, none)) for d in (self.drawn, self.cited)):
            return True
        return _held(raw, v, u, *self.said.get(n, none)) and self.elsewhere(n, raw)
