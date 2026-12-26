"""The first tab of a workbook that carries a decision: what to do and why, the figures it turns on against their limits, the cases
side by side, two to four real charts and the conditions, on one printed page. Every figure on it is a link to the cell that works
it out, so the page moves with the model.

    add(wb, spec)      writes the tab in front of the others and returns its name; ValueError says what has to be put right
    faults(wb)         inputs that are not in blue or have no source beside them
    page_ready(wb)     tabs with no print settings of their own print one page wide

spec = {"title": the answer in one sentence, "about": what it covers, in what currency and unit, at what date,
        "decisions": [{"question", "answer", "why"}],
        "outputs": [{"label", "cell": "Model!C9", "limit": "Inputs!C7", "test": ">=" or "<=", "note"}],
        "cases": {"columns": ["Base", "Rents fall 30%"], "rows": [{"label", "cells": ["Cases!B9", "Cases!C9"], "limit", "test"}]},
        "charts": [{"title": what it shows, "kind": "column" | "bar" | "line", "categories": "Cash!B3:M3" or words,
                    "series": [{"name", "values": "Cash!B9:M9" or a list of cells}], "limit": "Inputs!C7", "limit_name"}],
        "side": [{"head": "Conditions", "lines": [...]}]}
The figures in the sentences are cells too: write {{Model!C9}}, or the figure as one cell of the workbook shows it (live.py). "case" names
the case the answer is written for (the first of the cases, unless it says another). "lang" is the language of the page in two letters."""
from __future__ import annotations

import datetime as _dt
import re

from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.label import DataLabel, DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.utils.cell import range_boundaries
from openpyxl.worksheet.properties import PageSetupProperties

from . import live, look

INK, BLUE, RED, SOFT = "1B2333", "2557D6", "C0392B", "8FA3C8"
FIRST, LAST = 2, 8                                                    # the page is columns B to H
WIDTHS = {"A": 2, "B": 34, **{c: 14.5 for c in "CDEFGH"}}
WORDS = {
    "en": {"tab": ("Summary", "Decision summary"), "question": "Decision", "answer": "Answer", "why": "Why", "outputs": "Key figures", "now": "Value", "limit": "Limit",
           "against": "Against the limit", "note": "What it rests on", "meets": "Meets it", "fails": "Breaches it", "cases": "The cases side by side",
           "red": "In red: the case breaches the limit.", "behind": "Figures behind the charts", "holds": "The answer is written for: {}",
           "stale": "The model has changed: a limit is met or breached that was not when this was written. Read the answer again."},
    "fr": {"tab": ("Synth\u00e8se", "Synth\u00e8se de la d\u00e9cision"), "question": "D\u00e9cision", "answer": "R\u00e9ponse", "why": "Pourquoi", "outputs": "Chiffres cl\u00e9s", "now": "Valeur", "limit": "Limite",
           "against": "Face \u00e0 la limite", "note": "Sur quoi il repose", "meets": "Respect\u00e9e", "fails": "Non respect\u00e9e", "cases": "Les cas c\u00f4te \u00e0 c\u00f4te",
           "red": "En rouge\u00a0: le cas ne respecte pas la limite.", "behind": "Chiffres des graphiques", "holds": "La r\u00e9ponse vaut pour\u00a0: {}",
           "stale": "Le mod\u00e8le a chang\u00e9\u00a0: une limite est respect\u00e9e ou d\u00e9pass\u00e9e qui ne l'\u00e9tait pas \u00e0 la r\u00e9daction. Relire la r\u00e9ponse."},
    "de": {"tab": ("\u00dcberblick", "\u00dcberblick zur Entscheidung"), "question": "Entscheidung", "answer": "Antwort", "why": "Warum", "outputs": "Wichtigste Zahlen", "now": "Wert", "limit": "Grenze",
           "against": "Gegen die Grenze", "note": "Worauf sie beruht", "meets": "Eingehalten", "fails": "Verletzt", "cases": "Die F\u00e4lle nebeneinander",
           "red": "In Rot: Der Fall verletzt die Grenze.", "behind": "Zahlen hinter den Diagrammen", "holds": "Die Antwort gilt f\u00fcr: {}",
           "stale": "Das Modell hat sich ge\u00e4ndert: Eine Grenze ist jetzt anders eingehalten oder verletzt als beim Schreiben. Antwort neu pr\u00fcfen."},
    "es": {"tab": ("Resumen", "Resumen de la decisi\u00f3n"), "question": "Decisi\u00f3n", "answer": "Respuesta", "why": "Por qu\u00e9", "outputs": "Cifras clave", "now": "Valor", "limit": "L\u00edmite",
           "against": "Frente al l\u00edmite", "note": "En qu\u00e9 se basa", "meets": "Se cumple", "fails": "Se incumple", "cases": "Los casos lado a lado",
           "red": "En rojo: el caso incumple el l\u00edmite.", "behind": "Cifras de los gr\u00e1ficos", "holds": "La respuesta vale para: {}",
           "stale": "El modelo ha cambiado: un l\u00edmite se cumple o se incumple que no lo hac\u00eda al escribir esto. Revise la respuesta."},
    "it": {"tab": ("Sintesi", "Sintesi della decisione"), "question": "Decisione", "answer": "Risposta", "why": "Perch\u00e9", "outputs": "Cifre chiave", "now": "Valore", "limit": "Limite",
           "against": "Rispetto al limite", "note": "Su che cosa si basa", "meets": "Rispettato", "fails": "Superato", "cases": "I casi a confronto",
           "red": "In rosso: il caso non rispetta il limite.", "behind": "Cifre dei grafici", "holds": "La risposta vale per: {}",
           "stale": "Il modello \u00e8 cambiato: un limite \u00e8 rispettato o superato che non lo era alla stesura. Rileggere la risposta."},
    "pt": {"tab": ("Resumo", "Resumo da decis\u00e3o"), "question": "Decis\u00e3o", "answer": "Resposta", "why": "Porqu\u00ea", "outputs": "N\u00fameros principais", "now": "Valor", "limit": "Limite",
           "against": "Face ao limite", "note": "Em que se baseia", "meets": "Cumpre", "fails": "N\u00e3o cumpre", "cases": "Os casos lado a lado",
           "red": "A vermelho: o caso n\u00e3o cumpre o limite.", "behind": "N\u00fameros dos gr\u00e1ficos", "holds": "A resposta vale para: {}",
           "stale": "O modelo mudou: um limite \u00e9 cumprido ou n\u00e3o de forma diferente de quando isto foi escrito. Reveja a resposta."},
    "nl": {"tab": ("Samenvatting", "Samenvatting van het besluit"), "question": "Besluit", "answer": "Antwoord", "why": "Waarom", "outputs": "Belangrijkste cijfers", "now": "Waarde", "limit": "Grens",
           "against": "Tegen de grens", "note": "Waarop het berust", "meets": "Voldoet", "fails": "Voldoet niet", "cases": "De gevallen naast elkaar",
           "red": "In rood: het geval voldoet niet aan de grens.", "behind": "Cijfers achter de grafieken", "holds": "Het antwoord geldt voor: {}",
           "stale": "Het model is veranderd: een grens wordt nu anders gehaald of overschreden dan toen dit werd geschreven. Lees het antwoord opnieuw."},
    "ar": {"tab": ("\u0627\u0644\u0645\u0644\u062e\u0635", "\u0645\u0644\u062e\u0635 \u0627\u0644\u0642\u0631\u0627\u0631"), "question": "\u0627\u0644\u0642\u0631\u0627\u0631", "answer": "\u0627\u0644\u0625\u062c\u0627\u0628\u0629", "why": "\u0627\u0644\u0633\u0628\u0628", "outputs": "\u0627\u0644\u0623\u0631\u0642\u0627\u0645 \u0627\u0644\u0631\u0626\u064a\u0633\u064a\u0629", "now": "\u0627\u0644\u0642\u064a\u0645\u0629", "limit": "\u0627\u0644\u062d\u062f",
           "against": "\u0645\u0642\u0627\u0631\u0646\u0629 \u0628\u0627\u0644\u062d\u062f", "note": "\u0639\u0644\u0649 \u0645\u0627\u0630\u0627 \u064a\u0633\u062a\u0646\u062f", "meets": "\u0636\u0645\u0646 \u0627\u0644\u062d\u062f", "fails": "\u064a\u062e\u0627\u0644\u0641 \u0627\u0644\u062d\u062f", "cases": "\u0627\u0644\u062d\u0627\u0644\u0627\u062a \u062c\u0646\u0628\u0627 \u0625\u0644\u0649 \u062c\u0646\u0628",
           "red": "\u0628\u0627\u0644\u0623\u062d\u0645\u0631: \u0627\u0644\u062d\u0627\u0644\u0629 \u062a\u062e\u0627\u0644\u0641 \u0627\u0644\u062d\u062f.", "behind": "\u0627\u0644\u0623\u0631\u0642\u0627\u0645 \u0648\u0631\u0627\u0621 \u0627\u0644\u0631\u0633\u0648\u0645", "holds": "\u0627\u0644\u0625\u062c\u0627\u0628\u0629 \u0645\u0643\u062a\u0648\u0628\u0629 \u0644\u0644\u062d\u0627\u0644\u0629: {}",
           "stale": "\u062a\u063a\u064a\u0631 \u0627\u0644\u0646\u0645\u0648\u0630\u062c: \u062d\u062f \u0623\u0635\u0628\u062d \u0645\u0633\u062a\u0648\u0641\u0649 \u0623\u0648 \u0645\u062e\u0627\u0644\u0641\u0627 \u0628\u062e\u0644\u0627\u0641 \u0648\u0642\u062a \u0627\u0644\u0643\u062a\u0627\u0628\u0629. \u0631\u0627\u062c\u0639 \u0627\u0644\u0625\u062c\u0627\u0628\u0629."}}
_REF = re.compile(r"^=?\s*(?:'((?:[^']|'')+)'|([^!'\[\]:*?/\\]+))!\$?([A-Za-z]{1,3})\$?(\d{1,7})(?::\$?([A-Za-z]{1,3})\$?(\d{1,7}))?\s*$")


def _q(sheet: str) -> str:
    return "'" + sheet.replace("'", "''") + "'"


def _cells(wb, ref, what: str) -> list[tuple[str, str]]:
    """The cells a reference names, [(sheet, "C9")]; each has to be there and hold something."""
    if isinstance(ref, (list, tuple)):
        return [c for r in ref for c in _cells(wb, r, what)]
    m = _REF.match(str(ref or ""))
    if not m:
        raise ValueError(f"{what}: {str(ref)[:60]!r} has to be a cell of this workbook, such as Model!C9, so that the page moves with the model")
    sheet = (m.group(1) or "").replace("''", "'") or (m.group(2) or "").strip()
    if sheet not in wb.sheetnames:
        raise ValueError(f"{what}: no sheet {sheet[:40]!r}; the sheets are {wb.sheetnames}")
    c0, r0, c1, r1 = range_boundaries(f"{m.group(3)}{m.group(4)}:{m.group(5) or m.group(3)}{m.group(6) or m.group(4)}".upper())
    if (c1 - c0 + 1) * (r1 - r0 + 1) > 400:
        raise ValueError(f"{what}: {ref} is too many cells for this page")
    out = [(sheet, f"{L(c)}{r}") for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]
    empty = [a for _s, a in out if wb[sheet][a].value is None]
    if empty:
        raise ValueError(f"{what}: {sheet}!{empty[0]} is empty")
    return out


def _one(wb, ref, what: str) -> tuple[str, str]:
    got = _cells(wb, ref, what)
    if len(got) != 1:
        raise ValueError(f"{what}: {ref} is more than one cell")
    return got[0]


def _link(at) -> str:
    return f"={_q(at[0])}!{at[1]}"


def _fmt(wb, at) -> str:
    """The number format a cell shows, followed through plain links."""
    for _ in range(4):
        c = wb[at[0]][at[1]]
        if c.number_format != "General":
            return c.number_format
        m = _REF.match(c.value) if isinstance(c.value, str) and c.value.startswith("=") else None
        if not m or m.group(5):
            break
        at = ((m.group(1) or "").replace("''", "'") or m.group(2), f"{m.group(3)}{m.group(4)}")
        if at[0] not in wb.sheetnames:
            break
    return "General"


def _said(v) -> str:
    return " ".join(str(v or "").split())


def _test(row: dict, what: str) -> str:
    t = {"≥": ">=", "≤": "<=", ">": ">=", "<": "<="}.get(_said(row.get("test")), _said(row.get("test")))
    if t not in (">=", "<="):
        raise ValueError(f"{what}: with a limit, give `test`: \">=\" when the figure has to stay at or above it, \"<=\" when at or below")
    return t


def _check(wb, spec: dict) -> dict:
    """The page as cells to link to; everything that is wrong is said at once."""
    wrong, out = [], {"decisions": [], "outputs": [], "cases": None, "charts": [], "side": []}

    def go(fn, *a):
        try:
            return fn(*a)
        except ValueError as e:
            wrong.append(str(e))
            return None

    def limit(row, what):
        return (go(_one, wb, row["limit"], what), go(_test, row, what)) if row.get("limit") else (None, None)

    items = lambda k: [x for x in (spec.get(k) or []) if isinstance(x, dict)] if isinstance(spec.get(k), (list, tuple)) else []     # noqa: E731
    for k in ("title", "about"):
        out[k] = _said(spec.get(k))
    if not out["title"]:
        wrong.append("title: say in one sentence what to do and why")
    for d in items("decisions"):
        if _said(d.get("answer")):
            out["decisions"].append({k: _said(d.get(k)) for k in ("question", "answer", "why")})
        else:
            wrong.append(f"decisions: {_said(d.get('question'))[:60]!r} has no answer")
    for x in items("outputs"):
        what = f"outputs, {_said(x.get('label'))[:50] or 'a figure without a label'}"
        lim, test = limit(x, what)
        out["outputs"].append({"label": _said(x.get("label")), "cell": go(_one, wb, x.get("cell"), what), "limit": lim, "test": test, "note": _said(x.get("note"))})
    cs = spec.get("cases")
    if isinstance(cs, dict) and cs.get("rows"):
        cols, rows = [_said(c) for c in cs.get("columns") or []], []
        for x in cs["rows"]:
            what = f"cases, {_said(x.get('label'))[:50]}"
            got = go(_cells, wb, x.get("cells"), what)
            if got is not None and len(got) != len(cols):
                wrong.append(f"{what}: {len(got)} cells for {len(cols)} cases")
            lim, test = limit(x, what)
            rows.append({"label": _said(x.get("label")), "cells": got or [], "limit": lim, "test": test})
        if len(cols) > 8:
            wrong.append("cases: at most 8 fit beside each other on the page; keep the base case, the worst one and those between that matter")
        out["cases"] = {"columns": cols, "rows": rows}
    for x in items("charts"):
        what = f"charts, {_said(x.get('title'))[:50] or 'a chart without a title'}"
        cats = x.get("categories")
        words = isinstance(cats, (list, tuple)) and not all(_REF.match(str(c)) for c in cats)
        cats = [_said(c) for c in cats] if words else go(_cells, wb, cats, what + ", categories") or []
        series = [{"name": _said(s.get("name")), "cells": go(_cells, wb, s.get("values"), what) or []} for s in x.get("series") or [] if isinstance(s, dict)]
        if not series:
            wrong.append(f"{what}: no series")
        for s in series:
            if s["cells"] and len(s["cells"]) != len(cats):
                wrong.append(f"{what}: {len(s['cells'])} values for {len(cats)} categories")
        if not _said(x.get("title")):
            wrong.append("charts: a title says what the chart shows")
        kind = {"column": "column", "bar": "bar", "line": "line"}.get(_said(x.get("kind")) or "column")
        if not kind:
            wrong.append(f"{what}: kind is column, bar or line")
        if len(cats) == 1 and len(series) == 1 and not x.get("limit"):
            wrong.append(f"{what}: one figure is not a chart; put it under outputs")
        out["charts"].append({"title": _said(x.get("title")), "said": _said(x.get("title")), "kind": kind, "cats": cats, "words": words, "series": series,
                              "limit": go(_one, wb, x["limit"], what) if x.get("limit") else None, "limit_name": _said(x.get("limit_name"))})
    if len(out["charts"]) > 4:
        wrong.append("charts: at most four; keep those that prove the decision")
    out["side"] = [{"head": _said(b.get("head")), "lines": [_said(t) for t in b.get("lines") or [] if _said(t)]} for b in items("side")]
    if not (out["outputs"] or out["cases"]):
        wrong.append("outputs or cases: give the figures the decision turns on, as cells")
    if wrong:
        raise ValueError("; ".join(wrong))
    out["case"] = _said(spec.get("case")) or (out["cases"]["columns"][0] if out["cases"] and out["cases"]["columns"] else "")
    out["words"] = _words(spec, out)
    _sentences(wb, out)
    return out


_COMMA = re.compile(r"\d,\d{1,2}(?!\d)")


def _words(spec: dict, page: dict) -> dict:
    """The page's own words in its language. A language this file does not know gives its words with the page: none is left in English."""
    texts = [page["title"], *(d[k] for d in page["decisions"] for k in ("question", "answer", "why")), *(t for b in page["side"] for t in b["lines"])]
    lang = _said(spec.get("lang")).lower()[:2] or ("ar" if look.is_arabic(page["title"]) else "")
    if not lang and any(_COMMA.search(t) for t in texts):
        raise ValueError('lang: say which language the page is written in, with two letters ("lang": "fr"); its heads are written in it')
    if (lang or "en") in WORDS:
        return WORDS[lang or "en"]
    own, keys = spec.get("words"), [k for k in WORDS["en"] if k != "tab"]
    if not isinstance(own, dict) or not all(_said(own.get(k)) for k in keys):
        raise ValueError(f"words: give the page's own heads in its language as well, {{{', '.join(f'{k}: {WORDS['en'][k]!r}' for k in keys)}, tab: 'Summary'}}")
    return {**{k: _said(own[k]) for k in keys}, "tab": (_said(own.get("tab")) or "Summary",)}


def _sentences(wb, page: dict) -> None:
    """Every sentence with its figures as cells, and what each limit says today (page["now"])."""
    shown = [x[k] for x in page["outputs"] for k in ("cell", "limit") if x[k]]
    for x in page["cases"]["rows"] if page["cases"] else []:
        shown += [*x["cells"], *([x["limit"]] if x["limit"] else [])]
    for x in page["charts"]:
        shown += [c for s in x["series"] for c in s["cells"]] + ([x["limit"]] if x["limit"] else [])
    shown = list(dict.fromkeys(shown))
    own = [(ws.title, c.coordinate, c.value) for ws in wb.worksheets if not _ours(ws) for row in ws.iter_rows() for c in row]
    typed = [(t, a) for t, a, v in own if isinstance(v, (int, float)) and not isinstance(v, bool)]
    forms = [(t, a) for t, a, v in own if isinstance(v, str) and v.startswith("=")][:2000]
    got = live.values(wb, dict.fromkeys([*shown, *typed, *forms]))
    pools, wrong = [{c: got[c] for c in cells if c in got} for cells in (shown, typed, forms)], []
    blind = next((f"{t}!{a}" for t, a in shown if (t, a) not in got), "")

    def go(holder, k, what, strict):
        try:
            holder[k] = live.sentence(wb, holder[k], what, pools, lambda ref: _one(wb, ref, what), lambda c: _fmt(wb, c), _REF, strict, blind)
        except ValueError as e:
            wrong.append(str(e))
    go(page, "title", "title", True)
    go(page, "about", "about", False)
    for d in page["decisions"]:
        for k in ("answer", "why"):
            go(d, k, k, True)
        go(d, "question", "question", False)               # "Do we lend 40 million?" beside a title that says 55
    for x in page["charts"]:
        go(x, "title", "charts, title", True)
    for x in page["outputs"]:
        go(x, "note", f"outputs, {x['label'][:40]}", False)
    for b in page["side"]:
        for i in range(len(b["lines"])):
            go(b["lines"], i, b["head"] or "side", False)
    if wrong:
        raise ValueError("; ".join(wrong))
    page["now"] = pools[0]


class _Page:
    """The sheet as it is written from the top down."""

    def __init__(self, wb, ws, words, font: str, last: int):
        self.wb, self.ws, self.w, self.font, self.last, self.r = wb, ws, words, font, last, 2
        self.rtl, self.tests, self.now = words is WORDS["ar"], [], {}

    def f(self, **kw):
        return Font(name=self.font, **{"color": INK, "size": 11, **kw})

    def put(self, r, c, v, to=None, font=None, wrap=False, fmt=None, right=False, indent=0):
        x = self.ws.cell(row=r, column=c)
        x.value, x.font = v, font or self.f()
        if fmt:
            x.number_format = fmt
        x.alignment = Alignment(horizontal="right" if right else ("right" if self.rtl else "left") if indent else None, vertical="top", wrap_text=wrap, indent=indent, readingOrder=2 if self.rtl else 0)
        if to and to > c:
            self.ws.merge_cells(start_row=r, end_row=r, start_column=c, end_column=to)
        return x

    def across(self, c, to) -> float:
        return sum(self.ws.column_dimensions[L(k)].width or 13 for k in range(c, to + 1))

    def tall(self, r, *texts, line=15.5):
        """The row as tall as its longest text needs: [(text, first column, last column, size)]."""
        n = 1
        for text, c, to, size in texts:
            text = getattr(text, "plain", "") or (re.sub(r'"\s*&[^"]*&?\s*"?', "000000", text[2:]) if text.startswith("=") else text)
            n = max(n, look._lines(text, self.across(c, to) * 1.12 * 11 / size) if text else 1)
        self.ws.row_dimensions[r].height = line * n + 3

    def rule(self, r, c, to, weight="thin", color="9AA4B5"):
        for k in range(c, to + 1):
            self.ws.cell(row=r, column=k).border = Border(bottom=Side(style=weight, color=color))

    def section(self, text):
        self.r += 1
        self.put(self.r, FIRST, text, font=self.f(bold=True, size=12))
        self.ws.row_dimensions[self.r].height = 19
        self.r += 1

    def heads(self, spots):
        for c, to, text, right, *indent in spots:
            self.put(self.r, c, text, to, self.f(bold=True, size=10), wrap=True, right=right, indent=sum(indent))
        self.tall(self.r, *[(t, c, to, 10) for c, to, t, *_ in spots])
        self.rule(self.r, FIRST, self.last, color=INK)
        self.r += 1


def _head(p, page):
    p.put(p.r, FIRST, page["title"], p.last, p.f(bold=True, size=16), wrap=True)
    p.tall(p.r, (page["title"], FIRST, p.last, 16), line=21)
    p.r += 1
    if page["about"]:
        p.put(p.r, FIRST, page["about"], p.last, p.f(size=10), wrap=True)
        p.tall(p.r, (page["about"], FIRST, p.last, 10))
        p.r += 1
    if page["case"]:
        p.put(p.r, FIRST, p.w["holds"].format(page["case"]), p.last, p.f(size=10), wrap=True)
        p.r += 1
    p.flag = p.r                                                      # empty while the limits say what they said when this was written
    p.r += 1


def _flag(p):
    """One line, in red, once a limit is met or breached that was not when the sentences were written: they are read again, never trusted."""
    if not p.tests:
        p.ws.row_dimensions[p.flag].height = 4
        return
    same = ",".join(f"({v}{test}{lim})={'TRUE' if was else 'FALSE'}" for v, test, lim, was in p.tests)
    p.put(p.flag, FIRST, f'=IF(AND({same}),"","{p.w["stale"]}")', font=p.f(size=10, bold=True, color=RED))
    p.ws.row_dimensions[p.flag].height = 15


def _mark(p, v, test, lim, cell, limit) -> None:
    a, b = p.now.get(cell), p.now.get(limit)
    if a is not None and b is not None:
        p.tests.append((v.coordinate, test, lim.coordinate, a >= b if test == ">=" else a <= b))


def _decisions(p, ds):
    p.r += 1
    mid = FIRST + 3
    p.heads([(FIRST, FIRST, p.w["question"], False), (FIRST + 1, mid, p.w["answer"], False), (mid + 1, p.last, p.w["why"], False)])
    for d in ds:
        p.put(p.r, FIRST, d["question"], font=p.f(), wrap=True)
        p.put(p.r, FIRST + 1, d["answer"], mid, p.f(bold=True), wrap=True)
        p.put(p.r, mid + 1, d["why"], p.last, wrap=True)
        p.tall(p.r, (d["question"], FIRST, FIRST, 11), (d["answer"], FIRST + 1, mid, 11.6), (d["why"], mid + 1, p.last, 11))
        p.rule(p.r, FIRST, p.last)
        p.r += 1


def _outputs(p, rows):
    p.section(p.w["outputs"])
    lim, note = any(x["limit"] for x in rows), any(x["note"] for x in rows)
    n = FIRST + (4 if lim else 2)
    p.heads([(FIRST, FIRST, "", False), (FIRST + 1, FIRST + 1, p.w["now"], True)]
            + ([(FIRST + 2, FIRST + 2, p.w["limit"], True), (FIRST + 3, FIRST + 3, p.w["against"], True)] if lim else [])
            + ([(n, p.last, p.w["note"], False, 1)] if note else []))
    for x in rows:
        v = p.put(p.r, FIRST + 1, _link(x["cell"]), font=p.f(bold=True), fmt=_fmt(p.wb, x["cell"]), right=True)
        p.put(p.r, FIRST, x["label"], wrap=True)
        if x["limit"]:
            m = p.put(p.r, FIRST + 2, _link(x["limit"]), fmt=_fmt(p.wb, x["limit"]), right=True)
            s = p.put(p.r, FIRST + 3, f'=IF({v.coordinate}{x["test"]}{m.coordinate},"{p.w["meets"]}","{p.w["fails"]}")', right=True)
            _red(p.ws, f"{v.coordinate} {s.coordinate}", v, x["test"], m)
            _mark(p, v, x["test"], m, x["cell"], x["limit"])
        if note:
            p.put(p.r, n, x["note"], p.last, p.f(size=10), wrap=True, indent=1)
        p.tall(p.r, (x["label"], FIRST, FIRST, 11), (x["note"], n, p.last, 10.6))
        p.rule(p.r, FIRST, p.last, "hair")
        p.r += 1


def _red(ws, where, v, test, limit):
    """Red while the figure breaches its limit, and only then."""
    ws.conditional_formatting.add(where, FormulaRule(formula=[f"NOT(${v.column_letter}{v.row}{test}${limit.column_letter}{limit.row})"], font=Font(color=RED, bold=True)))


def _cases(p, cs):
    p.section(p.w["cases"])
    lim, k = any(x["limit"] for x in cs["rows"]), len(cs["columns"])
    at = p.last                                                       # the limit stands apart, at the end of the row
    p.heads([(FIRST, FIRST, "", False)] + [(FIRST + 1 + i, FIRST + 1 + i, c, True) for i, c in enumerate(cs["columns"])] + ([(at, at, p.w["limit"], True)] if lim else []))
    for x in cs["rows"]:
        p.put(p.r, FIRST, x["label"], wrap=True)
        m = p.put(p.r, at, _link(x["limit"]), fmt=_fmt(p.wb, x["limit"]), right=True) if x["limit"] else None
        for i, c in enumerate(x["cells"]):
            v = p.put(p.r, FIRST + 1 + i, _link(c), fmt=_fmt(p.wb, c), right=True)
            if m is not None:
                _red(p.ws, v.coordinate, v, x["test"], m)
                _mark(p, v, x["test"], m, c, x["limit"])
        p.tall(p.r, (x["label"], FIRST, FIRST, 11))
        p.rule(p.r, FIRST, p.last, "hair")
        p.r += 1
    if lim:
        p.put(p.r, FIRST, p.w["red"], p.last, p.f(size=10))
        p.r += 1


def _side(p, blocks):
    """The conditions, the price or the worst case: a block beside another, each line whole."""
    p.r += 1
    mid = FIRST + 2 if len(blocks) > 1 else p.last
    for i in range(0, len(blocks), 2):
        pair = [(blocks[i], FIRST, mid if len(blocks) > 1 else p.last)] + ([(blocks[i + 1], mid + 1, p.last)] if i + 1 < len(blocks) else [])
        for b, c, to in pair:
            p.put(p.r, c, b["head"], to, p.f(bold=True, size=12))
        p.ws.row_dimensions[p.r].height = 19
        p.r += 1
        for n in range(max(len(b["lines"]) for b, _c, _t in pair)):
            here = [(b["lines"][n], c, to) for b, c, to in pair if n < len(b["lines"])]
            for t, c, to in here:
                p.put(p.r, c, t, to, wrap=True)
            p.tall(p.r, *[(t, c, to, 11.3) for t, c, to in here])
            p.r += 1


def _line(color, width=22000, dash=None):
    from openpyxl.drawing.line import LineProperties
    return LineProperties(solidFill=color, w=width, prstDash=dash)


def _chart_words(size=900, color=INK, bold=False):
    from openpyxl.chart.text import RichText
    from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties
    return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=CharacterProperties(sz=size, b=bold, solidFill=color)), endParaRPr=CharacterProperties(sz=size))])


def _near(ws, col, r0, r1, lim_col, worked) -> list[int]:
    """The bars whose figure would be written across the line of the limit: they carry it inside."""
    at = lambda r, c: worked.get((ws.title, r, c))                    # noqa: E731
    v, lim = [at(r, col) for r in range(r0, r1 + 1)], at(r0, lim_col)
    if not isinstance(lim, (int, float)) or not all(isinstance(x, (int, float)) for x in v):
        return []
    top = max([abs(x) for x in v] + [abs(lim)]) or 1
    return [i for i, x in enumerate(v) if x > 0.25 * top and 0 <= lim - x < 0.14 * top]


def _draw(p, x, table, anchor, width):
    """One chart, from its rows in the table behind the charts: (heading row, first row, last row, series, has a limit)."""
    top, r0, r1, n, lim = table
    ws, few = p.ws, r1 - r0 < 9
    cats = Reference(ws, min_col=FIRST, min_row=r0, max_row=r1)
    line = x["kind"] == "line"
    ch = LineChart() if line else BarChart()
    if not line:
        ch.type, ch.gapWidth, ch.overlap = ("bar" if x["kind"] == "bar" else "col"), 55, -5
        ch._mp_bars = True
    for i in range(n):
        ch.add_data(Reference(ws, min_col=FIRST + 1 + i, min_row=top, max_row=r1), titles_from_data=True)
        s, color = ch.series[-1], (BLUE, SOFT, INK, "6B7A99")[i % 4]
        if line:
            s.graphicalProperties, s.smooth, s.marker.symbol = GraphicalProperties(ln=_line(color, 28000)), False, "none"
        else:
            s.graphicalProperties, s.invertIfNegative = GraphicalProperties(solidFill=color), False
        if (few and n < 3) and not line:
            s.dLbls = DataLabelList()
            s.dLbls.showVal, s.dLbls.position, s.dLbls.numFmt = True, "outEnd", ws.cell(row=r0, column=FIRST + 1 + i).number_format
            s.dLbls.showSerName = s.dLbls.showCatName = s.dLbls.showLegendKey = s.dLbls.showPercent = False
            s.dLbls.txPr = _chart_words(900, bold=True)
            for k in _near(ws, FIRST + 1 + i, r0, r1, FIRST + 1 + n, p.worked) if lim else []:
                s.dLbls.dLbl.append(DataLabel(idx=k, numFmt=s.dLbls.numFmt, dLblPos="inEnd", txPr=_chart_words(900, "FFFFFF", True), showVal=True,
                                              showSerName=False, showCatName=False, showLegendKey=False, showPercent=False))
    ch.set_categories(cats)
    ch.varyColors = False
    if lim:                                                           # the limit is a line right across, in red
        more = ch if line else LineChart()
        more.add_data(Reference(ws, min_col=FIRST + 1 + n, min_row=top, max_row=r1), titles_from_data=True)
        s = more.series[-1]
        s.graphicalProperties, s.smooth, s.marker.symbol = GraphicalProperties(ln=_line(RED, 19000, "dash")), False, "none"
        if not line:
            more.set_categories(cats)
            more.varyColors = False
            ch += more
    ch.legend.position = "b"
    ch.legend.txPr = _chart_words()
    if n + bool(lim) < 2:
        ch.legend = None
    ch.title, ch.height, ch.width = None, 6.4, width
    for ax in (ch.x_axis, ch.y_axis):
        ax.delete, ax.txPr, ax.majorTickMark = False, _chart_words(), "none"
    ch.x_axis.tickLblPos, ch.x_axis.graphicalProperties = "low", GraphicalProperties(ln=_line("9AA4B5", 9000))
    ch.x_axis.number_format = ws.cell(row=r0, column=FIRST).number_format
    ch.y_axis.number_format, ch.y_axis.majorGridlines.spPr = ws.cell(row=r0, column=FIRST + 1).number_format, GraphicalProperties(ln=_line("E3E7EE", 6000))
    ch.y_axis.graphicalProperties = GraphicalProperties(ln=_line("FFFFFF", 0))
    if not line and few and n < 3:                                    # every bar says its figure: the scale beside it is noise
        ch.y_axis.delete, ch.y_axis.majorGridlines = True, None
    if x["kind"] == "bar" or p.rtl:                                   # an Arabic chart is read from the right, like the table over it
        ch.x_axis.scaling.orientation = "maxMin"
    if not line and r1 - r0 >= 14 or line and r1 - r0 >= 13:
        ch.x_axis.tickLblSkip = max(2, (r1 - r0 + 1) // 6)
    ch.graphical_properties = GraphicalProperties(noFill=True, ln=_line("FFFFFF", 0))
    ch.graphical_properties.line.noFill, ch.graphical_properties.line.solidFill = True, None
    ws.add_chart(ch, anchor)


def _sided(p, c, words) -> str:
    """What stands under a bar. A chart sets its words from the left: a mark after "10%" keeps the sign on its own side in an Arabic label."""
    said = c if words else p.wb[c[0]][c[1]].value
    if not (p.rtl and isinstance(said, str) and not said.startswith("=") and said.rstrip()[-1:] in ("%", ")", "+")):
        return c if words else _link(c)
    return c + "\u200f" if words else _link(c) + '&"\u200f"'


def _behind(p, charts, r):
    """The rows the charts are drawn from, under the printed page: links to the cells that work them out."""
    p.put(r, FIRST, p.w["behind"], font=p.f(bold=True, size=10))
    r, out = r + 1, []
    for x in charts:
        top = r
        p.put(top, FIRST, x["title"], font=p.f(size=10))
        names = [s["name"] or x["title"] for s in x["series"]] + ([x["limit_name"] or p.w["limit"]] if x["limit"] else [])
        for i, n in enumerate(names):
            p.put(top, FIRST + 1 + i, n, font=p.f(size=10, bold=True), right=True)
        for j, c in enumerate(x["cats"]):
            r += 1
            p.put(r, FIRST, _sided(p, c, x["words"]), font=p.f(size=10), fmt=None if x["words"] else _fmt(p.wb, c))
            for i, s in enumerate(x["series"]):
                p.put(r, FIRST + 1 + i, _link(s["cells"][j]), font=p.f(size=10), fmt=_fmt(p.wb, s["cells"][j]), right=True)
            if x["limit"]:
                p.put(r, FIRST + 1 + len(x["series"]), _link(x["limit"]), font=p.f(size=10), fmt=_fmt(p.wb, x["limit"]), right=True)
        out.append((top, top + 1, r, len(x["series"]), bool(x["limit"])))
        r += 2
    return out


def _charts(p, charts):
    """Two beside each other, one alone across the page; each under what it shows. Returns the last row of the page."""
    mid, spots = FIRST + 2, []
    p.r += 1
    for i in range(0, len(charts), 2):
        pair = charts[i:i + 2]
        room = [(FIRST, mid), (mid + 1, p.last)] if len(pair) == 2 else [(FIRST, p.last)]
        for x, (c, to) in zip(pair, room):
            p.put(p.r, c, x["title"], to, p.f(bold=True), wrap=True)
            spots.append((x, f"{L(c)}{p.r + 1}", (p.across(c, to) * 7 + 5 * (to - c + 1)) / 96 * 2.54 - 0.4))
        p.tall(p.r, *[(x["title"], c, to, 11.8) for x, (c, to) in zip(pair, room)])
        for k in range(1, 13):
            p.ws.row_dimensions[p.r + k].height = 15.5
        p.r += 14
    end = p.r - 1
    tables = _behind(p, charts, end + 3)
    p.worked = look._worked_out(p.wb, {(p.ws.title, r, FIRST + 1 + i) for _t, r0, r1, n, lim in tables for r in range(r0, r1 + 1) for i in range(n + lim)})
    for (x, at, w), table in zip(spots, tables):
        _draw(p, x, table, at, w)
    return end


def add(wb, spec: dict, name: str = "", said: list | None = None) -> str:
    """Write the first tab. One this app wrote before, under the same name, is written again from the new spec. said: a list that gets facts()."""
    if not isinstance(spec, dict):
        raise ValueError("give the page as an object: title, decisions, outputs, cases, charts, side")
    page = _check(wb, spec)
    if said is not None:
        said += facts(wb, page)
    words = page["words"]
    name = name or next((n for n in words["tab"] if n not in wb.sheetnames or _ours(wb[n])), "")
    if not name or name in wb.sheetnames and not _ours(wb[name]):
        raise ValueError(f"there is a sheet {name or words['tab'][0]!r} already: give another `name`")
    if name in wb.sheetnames:
        del wb[name]
    ws = wb.create_sheet(name, 0)
    font = getattr(getattr(wb._named_styles["Normal"], "font", None), "name", None) or "Calibri"
    k = len(page["cases"]["columns"]) + any(x["limit"] for x in page["cases"]["rows"]) if page["cases"] else 0
    last = max(LAST, FIRST + k)
    for c, w in WIDTHS.items():
        ws.column_dimensions[c].width = w
    for c in range(LAST + 1, last + 1):
        ws.column_dimensions[L(c)].width = WIDTHS["C"]
    p = _Page(wb, ws, words, font, last)
    p.now = page["now"]
    ws.sheet_view.showGridLines = False
    ws.sheet_view.rightToLeft = p.rtl or None
    ws.sheet_properties.tabColor = BLUE
    _head(p, page)
    if page["decisions"]:
        _decisions(p, page["decisions"])
    if page["outputs"]:
        _outputs(p, page["outputs"])
    if page["cases"]:
        _cases(p, page["cases"])
    if page["side"]:
        _side(p, page["side"])
    _flag(p)
    end = _charts(p, page["charts"]) if page["charts"] else p.r - 1
    ws.print_area = f"A1:{L(last)}{end}"
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = ws.page_setup.fitToHeight = 1
    ws.page_setup.paperSize = next((s.page_setup.paperSize for s in wb.worksheets if s is not ws and s.page_setup.paperSize), 9)
    high, wide = sum(ws.row_dimensions[r].height or 15 for r in range(1, end + 1)), (p.across(1, last) * 7 + 5 * last) * 0.75
    upright, across = min(530 / wide, 777 / high), min(777 / wide, 530 / high)
    ws.page_setup.orientation = "portrait" if upright > across else "landscape"       # whichever prints it larger
    ws.page_margins.left = ws.page_margins.right = ws.page_margins.top = ws.page_margins.bottom = 0.45
    ws.print_options.horizontalCentered = True
    for s in wb.worksheets:
        s.sheet_view.tabSelected = s is ws
    wb.active = 0
    look._bars(wb)
    return name


def _ours(ws) -> bool:
    """A page this module wrote: its table behind the charts or its heads are there and every figure on it is a link."""
    seen = {c.value for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 200), min_col=FIRST, max_col=FIRST + 6) for c in row if isinstance(c.value, str)}
    return any(w[k] in seen for w in WORDS.values() for k in ("outputs", "cases")) and not any(
        isinstance(c.value, (int, float)) for row in ws.iter_rows() for c in row)


def page_ready(wb) -> list[str]:
    """Tabs with no print settings of their own print one page wide, their headers on every page. Returns their names."""
    done = []
    for ws in wb.worksheets:
        ps, fit = ws.page_setup, ws.sheet_properties.pageSetUpPr
        if ws.print_area or ps.scale or (fit and fit.fitToPage) or ws.row_breaks.brk or ws.col_breaks.brk:
            continue
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        ps.orientation, ps.fitToWidth, ps.fitToHeight = ps.orientation or "landscape", 1, 0
        row = int(re.sub(r"\D", "", str(ws.freeze_panes or "")) or 1) - 1
        if row >= 1 and not ws.print_title_rows:
            ws.print_title_rows = f"1:{row}"
        done.append(ws.title)
    return done


_IN = re.compile(r"(?:(?:'((?:[^']|'')+)'|([^\W\d][\w.]*))!)?\$?([A-Z]{1,3})\$?(\d{1,7})(?::\$?([A-Z]{1,3})\$?(\d{1,7}))?(?![\w(])")
_SOURCE = re.compile(r"^\s*(?:source|sources|basis|المصدر|المصادر|الأساس)\b", re.I)


def _is_blue(cell) -> bool:
    rgb = str(getattr(getattr(cell.font, "color", None), "rgb", "") or "")
    if not re.fullmatch(r"[0-9A-Fa-f]{6,8}", rgb):
        return False
    r, g, b = (int(rgb[-6:][i:i + 2], 16) for i in (0, 2, 4))
    return b > 120 and b > r + 60 and b > g + 40


def facts(wb, page: dict) -> list[str]:
    """What each limit says about the figures it stands over, for whoever wrote the sentences: code cannot tell what a heading means."""
    def shown(c):
        v = page["now"][c]
        return f"{v * 100:.4g}%" if "%" in _fmt(wb, c) else f"{round(v, 3):,.9g}"

    def one(title, cells, names, limit, test):
        if not limit or limit not in page["now"] or not all(isinstance(page["now"].get(c), (int, float)) for c in cells):
            return
        lim = page["now"][limit]
        parts = [f"{word} {', '.join(f'{n} {shown(c)}'.strip() for n, c in zip(names, cells) if hit(page['now'][c]))}"
                 for word, hit in (("above it:", lambda v: v > lim), ("on it:", lambda v: v == lim), ("under it:", lambda v: v < lim)) if any(hit(page["now"][c]) for c in cells)]
        out.append(f"{title[:120]!r}: the limit is {shown(limit)}{f' and has to be {test} it' if test else ''}; {'; '.join(parts)}")
    out: list[str] = []
    for x in page["charts"]:
        names = x["cats"] if x["words"] else [str(wb[c[0]][c[1]].value) for c in x["cats"]]
        for s in x["series"]:
            one(x["said"] + (f" ({s['name']})" if s["name"] and len(x["series"]) > 1 else ""), s["cells"], names, x["limit"], "")
    for x in page["outputs"]:
        one(x["label"], [x["cell"]], [""], x["limit"], x["test"])
    return out[:12]


def faults(wb) -> list[str]:
    """Typed figures the formulas read that are not in blue, or have neither a source column nor a word beside them; and a formula that reads the
    one filled cell of a list that has room for more, which another formula reads whole."""
    read: set = set()
    alone: dict = {}                            # a cell read by itself -> who reads it
    lists: set = set()                          # (sheet, x0, y0, x1, y1) of the lists read whole: one column or one row
    names = {n.lower(): str(d.attr_text) for n, d in wb.defined_names.items()}
    for ws in wb.worksheets:
        for c in list(ws._cells.values()):
            f = getattr(c.value, "text", c.value)
            if not isinstance(f, str) or not f.startswith("="):
                continue
            f = re.sub(r'"[^"]*"', "", f)
            for text in [f, *(names[w.lower()] for w in re.findall(r"[^\W\d][\w.]*", f) if w.lower() in names)]:
                for a, b, c0, r0, c1, r1 in _IN.findall(text):
                    sheet = a.replace("''", "'") or b or ws.title
                    if sheet not in wb.sheetnames:
                        continue
                    x0, y0, x1, y1 = range_boundaries(f"{c0}{r0}:{c1 or c0}{r1 or r0}")
                    if (x0, y0) == (x1, y1):
                        alone.setdefault((sheet, y0, x0), []).append(f"{ws.title}!{c.coordinate}")
                    elif x0 == x1 or y0 == y1:
                        lists.add((sheet, x0, y0, x1, y1))
                    if (x1 - x0 + 1) * (y1 - y0 + 1) <= 5000:
                        read.update((sheet, y, x) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1))
    plain, bare = {}, {}
    for ws in wb.worksheets:
        heads = [c.column for c in ws._cells.values() if isinstance(c.value, str) and _SOURCE.match(c.value)]
        for (r, k), c in sorted(ws._cells.items()):
            v = c.value
            if (ws.title, r, k) not in read or isinstance(v, bool) or not isinstance(v, (int, float, _dt.date)) or isinstance(v, int) and 1990 <= v <= 2100:
                continue
            row = (ws.title, r)
            if not _is_blue(c):
                plain.setdefault(row, c.coordinate)
            told = [x for x in (ws._cells.get((r, h)) for h in heads)] or [ws._cells.get((r, x)) for x in range(k + 1, ws.max_column + 1)]
            if not any(isinstance(getattr(x, "value", None), str) and x.value.strip() for x in told):
                bare.setdefault(row, c.coordinate)
    out = []
    for found, what in ((plain, "typed figures the formulas read are not in blue"), (bare, "inputs have no source or basis beside them")):
        if found:
            spots = [f"{s}!{a}" for (s, _r), a in list(found.items())[:8]]
            out.append(f"{len(found)} row{'s' if len(found) != 1 else ''} where {what}: {', '.join(spots)}" + (f" and {len(found) - 8} more" if len(found) > 8 else ""))
    for sheet, x0, y0, x1, y1 in sorted(lists):
        full = [at for (r, k), c in wb[sheet]._cells.items() if x0 <= k <= x1 and y0 <= r <= y1 and c.value is not None for at in [(sheet, r, k)]]
        if len(full) == 1 and (who := alone.get(full[0])):
            one, span = f"{L(full[0][2])}{full[0][1]}", f"{L(x0)}{y0}:{L(x1)}{y1}"
            out.append(f"{', '.join(who[:4])} reads {sheet}!{one} alone, the only filled row of the list {span} that another formula reads whole: read the whole list there too, "
                       "or the next entry is left out")
    return out
