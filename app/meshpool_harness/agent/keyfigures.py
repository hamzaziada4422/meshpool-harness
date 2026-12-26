"""Key figures in a reply against the workbook's own cells (EDITA_RUN_PLAN.md, Phase 4).

The owner's Edita DCF chat (Dec 2026) wrote its summaries from memory: the base case was a "20% WACC" in one message
and 28.9% in another, while the workbook's WACC cell held 29.4% and its cost of equity 32.4%; the value at a 24% rate
was EGP 19.4 to 20.8 in one message and EGP 11.9 in another. Three rules, no model call:

1. export(): after a turn that made or changed a workbook, its key computed values are written to a values file
   (<session>/values/<workbook>.json) from a recalculated copy (engines/sheets/qa.recalc, the kept LibreOffice): the
   named outputs of a workbook the engine made (dcf_per_share, dcf_wacc, dcf_ke, lbo_irr ...), else the cells beside
   labels such as "Value per share", "WACC", "Cost of equity", "IRR", "MOIC", "EV/EBITDA", growth and margins.
2. check(): every number the final reply gives for one of those figures must equal a cell of that figure within the
   rounding it was written with. "WACC" and "cost of equity" are different cells: 32.4% called a WACC does not match.
   A conditional sentence (a sensitivity, "at a 24% rate", "if", "would") is not a claim about the base case.
3. drift(): one name, one value per key figure for the whole chat. A later reply that gives another value for the same
   figure while the workbook has not changed is flagged (<session>/keyfigures.json keeps what was said).

gate() runs them on the final reply, and only what the workbook contradicts at the row, column and case of the sentence counts (proven): one
send-back naming the cell and its value, within the turn's shared send-back cap (MH_SENDBACKS); once that is used, a note beside the reply, never
a line in it. MH_FIGURE_CHECK=0 turns it off.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import time
from pathlib import Path

VALUES_DIR = "values"
LEDGER = "keyfigures.json"
_WB_EXT = (".xlsx", ".xlsm")

_MARGINS = {"ebitda_margin": re.compile(r"\bebitda margin\b", re.I),
            "operating_margin": re.compile(r"\b(?:ebit|operating) margin\b", re.I),
            "gross_margin": re.compile(r"\bgross margin\b", re.I),
            "net_margin": re.compile(r"\bnet (?:profit )?margin\b", re.I)}
_VALUE, _PER_SHARE = re.compile(r"\bvalue\b", re.I), re.compile(r"%|/|\bshare\b|\bexit\b", re.I)
# key -> (kind, label in the workbook, words that rule the label out)
#   kind: pct (a rate), x (a multiple), ps (an amount per share), amt (an amount, any scale)
KEYS: dict[str, tuple[str, re.Pattern, re.Pattern | None]] = {
    "value_per_share": ("ps", re.compile(r"\b(?:value|worth) per share\b|\bper[- ]share value\b|\b(?:intrinsic|fair) "
                                         r"value\b|\btarget price\b|\bimplied (?:share )?price\b", re.I),
                        re.compile(r"\bmarket\b|\bentry\b|\bcurrent\b|\bquoted\b|\boffer\b", re.I)),
    "cost_of_equity": ("pct", re.compile(r"\bcost of equity\b|^\s*ke\b|\(ke\)|required (?:rate of )?return on equity",
                                         re.I), None),
    "wacc": ("pct", re.compile(r"\bwacc\b|weighted average cost of capital|^\s*discount rate\b", re.I),
             re.compile(r"\bwacc_t\b", re.I)),
    "irr": ("pct", re.compile(r"\birr\b|internal rate of return", re.I), None),
    "moic": ("x", re.compile(r"\bmoic\b|money multiple|multiple of (?:invested )?(?:money|capital)|cash[- ]on[- ]cash",
                             re.I), None),
    "exit_multiple": ("x", re.compile(r"\bexit (?:ev ?/ ?ebitda )?multiple\b|\bexit ev ?/ ?ebitda\b|implied exit multiple",
                                      re.I), _VALUE),
    "ev_ebitda": ("x", re.compile(r"\bev ?/ ?ebitda\b|\bev to ebitda\b|enterprise value ?/ ?ebitda", re.I),
                  re.compile(r"\bexit\b", re.I)),
    "terminal_growth": ("pct", re.compile(r"\bterminal (?:growth|g)\b|perpetu\w* growth|long[- ]term growth", re.I),
                        _VALUE),
    "revenue_growth": ("pct", re.compile(r"\b(?:revenue|sales|top[- ]line) growth\b", re.I), None),
    "ebitda_margin": ("pct", _MARGINS["ebitda_margin"], None),
    "operating_margin": ("pct", _MARGINS["operating_margin"], None),
    "gross_margin": ("pct", _MARGINS["gross_margin"], None),
    "net_margin": ("pct", _MARGINS["net_margin"], None),
    "enterprise_value": ("amt", re.compile(r"^\s*(?:implied |dcf )?enterprise value\b", re.I),
                         _PER_SHARE),
    "equity_value": ("amt", re.compile(r"^\s*(?:implied |dcf )?equity value\b", re.I),
                     _PER_SHARE),
}
LABELS = {"value_per_share": "value per share", "cost_of_equity": "cost of equity", "wacc": "WACC", "irr": "IRR",
          "moic": "money multiple (MOIC)", "exit_multiple": "exit multiple", "ev_ebitda": "EV/EBITDA",
          "terminal_growth": "terminal growth", "revenue_growth": "revenue growth", "ebitda_margin": "EBITDA margin",
          "operating_margin": "operating margin", "gross_margin": "gross margin", "net_margin": "net margin",
          "enterprise_value": "enterprise value", "equity_value": "equity value", "discount_rate": "discount rate",
          "margin": "margin"}
# a claim's key -> the workbook keys whose cells it may match ("cost of capital" or "discount rate" is either rate)
_MAY_BE = {"discount_rate": ("wacc", "cost_of_equity"),
           "margin": ("ebitda_margin", "operating_margin", "gross_margin", "net_margin")}
# figures a reply mixes up: the hint names one of these when the number is its cell ("32.4% WACC" is the cost of equity)
_RELATED = {"wacc": ("cost_of_equity", "irr"), "cost_of_equity": ("wacc", "irr"), "discount_rate": ("irr",),
            "irr": ("wacc", "cost_of_equity"), "ev_ebitda": ("exit_multiple", "moic"),
            "exit_multiple": ("ev_ebitda", "moic"), "moic": ("ev_ebitda", "exit_multiple"),
            "terminal_growth": ("revenue_growth",), "revenue_growth": ("terminal_growth",),
            "enterprise_value": ("equity_value",), "equity_value": ("enterprise_value",)}
_KIND = {**{k: v[0] for k, v in KEYS.items()}, "discount_rate": "pct", "margin": "pct"}

# named outputs of a workbook the engine made (engines/sheets/builder.py): prefix_ + name
_NAMED = (
    (re.compile(r"(?:^|_)per_share$", re.I), "value_per_share"),
    (re.compile(r"(?:^|_)(?:ke|cost_of_equity)$", re.I), "cost_of_equity"),
    (re.compile(r"(?:^|_)wacc$", re.I), "wacc"),
    (re.compile(r"(?:^|_)irr$", re.I), "irr"),
    (re.compile(r"(?:^|_)moic$", re.I), "moic"),
    (re.compile(r"(?:^|_)exit_multiple$", re.I), "exit_multiple"),
    (re.compile(r"(?:^|_)impl_mult$", re.I), "ev_ebitda"),
    (re.compile(r"^terminal_growth$|(?:^|_)tg$", re.I), "terminal_growth"),
    (re.compile(r"(?:^|_)ev$", re.I), "enterprise_value"),
    (re.compile(r"(?:^|_)equity$", re.I), "equity_value"),
)
# a label for another case than the base one (a scenario, a sensitivity grid's axis, a market or peer figure): a
# reply's figure must match a base cell; one of these is named only to say which cell the number really is
_SECONDARY = re.compile(r"sensitiv|scenario|lowest|highest|cross-?check|\bif\b|hurdle|\bbear\b|\bbull\b|\bstress|"
                        r"\bmin(?:imum)?\b|\bmax(?:imum)?\b|\brange\b|\bpeers?\b|benchmark|\bmarket\b|\blow\b|\bhigh\b",
                        re.I)
_SECONDARY_SHEET = re.compile(r"market|peer|comps|benchmark|sensitiv|scenario", re.I)
_NOT_A_FIGURE = re.compile(r"\bstep\b|elasticity|\bshift\b|\bweight\b", re.I)
_PAIR = re.compile(r"\b(?:ev|enterprise value) ?/ ?ebitda\b", re.I)


def _rank(label: str, sheet: str) -> int:
    """0 for a base figure, 1 for a scenario, a sensitivity axis ("WACC / terminal growth"), a market figure."""
    two = " / " in _PAIR.sub("", label) or "/" in _PAIR.sub("", label).replace(" ", "")
    return 1 if (_SECONDARY.search(label) or _SECONDARY_SHEET.search(sheet) or two) else 0


def _sha(path) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return ""
    return h.hexdigest()


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return None if (math.isnan(v) or math.isinf(v)) else float(v)


def label_key(label: str) -> str:
    """The key figure a workbook label names, or ""."""
    s = " ".join(str(label or "").split())
    if not s or len(s) > 120:
        return ""
    for key, (_k, rx, no) in KEYS.items():
        if rx.search(s) and not (no and no.search(s)):
            return key
    return ""


def _named_figures(wb_f, wb_v) -> list[dict]:
    out = []
    try:
        items = list(wb_f.defined_names.items())
    except Exception:  # noqa: BLE001 - older openpyxl: a list of names
        items = [(getattr(d, "name", ""), d) for d in getattr(wb_f.defined_names, "definedName", [])]
    for name, dn in items:
        key = next((k for rx, k in _NAMED if rx.search(str(name))), "")
        if not key:
            continue
        try:
            dests = list(dn.destinations)
        except Exception:  # noqa: BLE001
            continue
        for sheet, coord in dests[:1]:
            if sheet not in wb_v.sheetnames or ":" in str(coord):
                continue
            cell = str(coord).replace("$", "")
            v = _num(wb_v[sheet][cell].value)
            if v is None:
                continue
            ws = wb_v[sheet]
            row = ws[cell].row
            lab = next((str(c.value) for c in ws[row][:4] if isinstance(c.value, str) and c.value.strip()), str(name))
            out.append({"key": key, "label": lab.strip()[:90], "sheet": sheet, "cells": [[cell, v]],
                        "rank": 1 if _SECONDARY_SHEET.search(sheet) else 0, "source": f"name:{name}"})
    return out


def _label_figures(wb_v, limit_rows: int = 600, limit_cols: int = 30) -> list[dict]:
    out = []
    for ws in wb_v.worksheets[:40]:
        try:
            rows = ws.iter_rows(min_row=1, max_row=min(ws.max_row or 0, limit_rows),
                                max_col=min(ws.max_column or 0, limit_cols))
        except Exception:  # noqa: BLE001 - a chart sheet
            continue
        for row in rows:
            lab_i = next((i for i, c in enumerate(row[:4]) if isinstance(c.value, str) and c.value.strip()), None)
            if lab_i is None:
                continue
            key = label_key(row[lab_i].value)
            if not key or _NOT_A_FIGURE.search(str(row[lab_i].value)):
                continue
            nums = [[c.coordinate, _num(c.value)] for c in row[lab_i + 1:] if _num(c.value) is not None][:12]
            if not nums:
                continue
            lab = " ".join(str(row[lab_i].value).split())[:90]
            out.append({"key": key, "label": lab, "sheet": ws.title, "cells": nums,
                        "rank": _rank(lab, ws.title), "source": "label"})
    return out


def figures_of(path) -> list[dict]:
    """The key figures of a workbook as it is on disk (cached values): named outputs first, then labelled cells."""
    from openpyxl import load_workbook
    wb_v = load_workbook(str(path), data_only=True, read_only=False)
    try:
        wb_f = load_workbook(str(path), data_only=False, read_only=False)
    except Exception:  # noqa: BLE001
        wb_f = wb_v
    named = _named_figures(wb_f, wb_v)
    seen = {(f["sheet"], f["cells"][0][0]) for f in named}
    rest = [f for f in _label_figures(wb_v) if (f["sheet"], f["cells"][0][0]) not in seen]
    return named + rest


def _recalc(path: Path, tmp: str) -> tuple[Path, str]:
    """A recalculated copy (engines/sheets/qa.recalc), or the file itself and why not."""
    if os.environ.get("MH_FIGURE_RECALC", "1") == "0":
        return path, "recalculation off"
    try:
        from engines.sheets import qa as QA
        t = float(os.environ.get("MH_FIGURE_RECALC_S", "90") or 90)
        return Path(QA.recalc(str(path), tmp, timeout=t)), ""
    except Exception as e:  # noqa: BLE001 - no LibreOffice, a timeout: the cached values are used and it is said
        return path, f"not recalculated ({type(e).__name__}); cached values"


def values_path(values_dir, workbook) -> Path:
    p = Path(workbook)
    tag = hashlib.sha1(str(p.resolve()).encode("utf-8", "replace")).hexdigest()[:8]
    return Path(values_dir) / f"{p.stem[:60]}-{tag}.json"


def export(workbook, values_dir) -> dict | None:
    """Write the key computed values of a workbook (recalculated) to its values file and return them. The same bytes
    are not exported twice."""
    wb = Path(workbook)
    if not wb.is_file() or wb.suffix.lower() not in _WB_EXT or wb.name.startswith("~$"):
        return None
    sha = _sha(wb)
    vp = values_path(values_dir, wb)
    old = load(vp)
    if old and old.get("sha256") == sha:
        return old
    with tempfile.TemporaryDirectory(prefix="mh-figs-") as tmp:
        src, why = _recalc(wb, tmp)
        try:
            figs = figures_of(src)
        except Exception as e:  # noqa: BLE001 - a workbook openpyxl cannot read has no figures to check against
            figs, why = [], f"unreadable ({type(e).__name__})"
    doc = {"workbook": str(wb), "name": wb.name, "sha256": sha, "made": round(time.time(), 3),
           "recalculated": not why, "note": why, "figures": figs}
    try:
        vp.parent.mkdir(parents=True, exist_ok=True)
        tmpf = vp.with_suffix(".tmp")
        tmpf.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmpf, vp)
    except OSError:
        pass
    return doc


def load(path) -> dict | None:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- what the reply says
_NUM = re.compile(r"(?P<cur>(?:EGP|USD|EUR|GBP|SAR|AED|US\$|\$|€|£)\s?)?(?P<neg>[-−])?"
                  r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
                  r"(?:\s?(?P<pct>%)|(?P<x>x)\b|\s?(?P<unit>bn|billion|mn|million|m|k|thousand)\b)?", re.I)
_UNIT = {"bn": 1e9, "billion": 1e9, "mn": 1e6, "million": 1e6, "m": 1e6, "k": 1e3, "thousand": 1e3}
_SAID = {
    "value_per_share": re.compile(r"\b(?:value|worth) per share\b|\bper[- ]share value\b|\b(?:fair|intrinsic|dcf) "
                                  r"value\b(?: per share)?|\btarget price\b|\bvalues? (?:the |each |its )?shares? at\b|"
                                  r"\bvalue of\b(?=[^.;]{0,25}\b(?:a|per|each) share\b)", re.I),
    "cost_of_equity": re.compile(r"\bcost of equity\b|\brequired return on equity\b", re.I),
    "wacc": re.compile(r"\bwacc\b|\bweighted average cost of capital\b", re.I),
    "discount_rate": re.compile(r"\bcost of capital\b|\bdiscount rate\b", re.I),
    "irr": re.compile(r"\birr\b|\binternal rate of return\b", re.I),
    "moic": re.compile(r"\bmoic\b|\bmoney multiple\b|\bmultiple of (?:your |invested )?(?:money|capital)\b", re.I),
    "exit_multiple": re.compile(r"\bexit multiple\b|\bexit ev ?/ ?ebitda(?: multiple)?\b", re.I),
    "ev_ebitda": re.compile(r"\bev ?/ ?ebitda\b|\bev to ebitda\b", re.I),
    "terminal_growth": re.compile(r"\bterminal growth(?: rate)?\b|\bperpetu\w* growth(?: rate)?\b|"
                                  r"\blong[- ]term growth(?: rate)?\b", re.I),
    "revenue_growth": re.compile(r"\b(?:revenue|sales) growth\b", re.I),
    "ebitda_margin": _MARGINS["ebitda_margin"],
    "operating_margin": _MARGINS["operating_margin"],
    "gross_margin": _MARGINS["gross_margin"],
    "net_margin": _MARGINS["net_margin"],
    "margin": re.compile(r"(?<!ebitda )(?<!ebit )(?<!operating )(?<!gross )(?<!net )(?<!profit )\bmargin\b", re.I),
    "enterprise_value": re.compile(r"\benterprise value\b", re.I),
    "equity_value": re.compile(r"\bequity value\b", re.I),
}
_X_EBITDA = re.compile(r"(?P<num>\d+(?:\.\d+)?)x\s+(?:(?:its|forward|trailing|\d{4}e?)\s+)?ebitda\b", re.I)
# not a claim about the base case: a sensitivity, a condition, a comparison, a question
_COND = re.compile(r"\b(?:if|would|could|might|sensitivit(?:y|ies)|scenarios?|ranges?|ranging|between|suppose|"
                   r"supposing|instead|alternative|for example|e\.g|bear|bull|stress(?:ed)?)\b|"
                   r"\bat (?:an? )?\d+(?:\.\d+)?\s?(?:%|x)\s+(?:with\b|(?:[\w-]+\s+){0,3}?(?:wacc|cost|discount|rate|"
                   r"growth|multiple|exit|terminal|ebitda)\b)", re.I)
_BASE_AT = re.compile(r"\b(?:discount\w*|valu(?:e|es|ed|ing)|uses?|used|built|set|runs?|ran|exits?)\b(?:\s+[\w-]+){0,3}\s*$",
                      re.I)


def _conditional(sent: str) -> bool:
    """A sensitivity, a scenario or a condition, not the base case. "at a 24% cost of capital the value is ..." is one;
    "the model discounts Edita at a 32.4% cost of equity" is not."""
    for m in _COND.finditer(sent):
        if m.group(0).lower().startswith("at") and _BASE_AT.search(sent[max(0, m.start() - 40):m.start()]):
            continue
        return True
    return False


_GAP_WORDS = {"is", "was", "are", "were", "be", "been", "of", "at", "now", "stays", "stands", "sits", "comes", "came",
              "to", "set", "used", "uses", "using", "gives", "shows", "reads", "equals", "becomes", "about", "around",
              "roughly", "approximately", "approx", "near", "nearly", "close", "just", "only", "some", "a", "an", "the",
              "still", "base", "case", "model", "workbook", "here", "in", "on", "per", "share", "each", "i", "we", "it",
              "its", "this", "that", "s", "lands", "landed", "works", "out", "calculated", "computed", "comes",
              "egp", "usd", "us", "eur", "gbp", "sar", "aed", "my", "our", "your", "rate", "itself", "estimated"}
_BEFORE_WORDS = {"a", "an", "the", "base", "case", "nominal", "real", "implied", "annual", "model", "pre", "post", "tax",
                 "after", "local", "egp", "usd", "its", "of", "dcf", "average"}
_APPROX = re.compile(r"(?:about|around|roughly|approximately|approx\.?|nearly|near|close to|~|≈)\s*$", re.I)


def _norm(text: str) -> str:
    s = re.sub(r"[*_`]+", "", str(text or ""))
    s = s.replace(" ", " ").replace("−", "-").replace("–", "-")
    s = re.sub(r"(\d)\s*(?:per ?cent|percent)\b", r"\1%", s, flags=re.I)
    s = re.sub(r"(\d)\s*(?:times|×)(?=\W|$)", r"\1x", s, flags=re.I)
    return s


def _sentences(text: str) -> list[str]:
    out = []
    for para in re.split(r"\n\s*\n|\n(?=\s*(?:[-*+•]|\d+[.)])\s)|\n", _norm(text)):
        out += [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\d\"'(])", " ".join(para.split())) if s.strip()]
    return out


def _words_ok(gap: str, allowed: set, most: int) -> bool:
    ws = re.findall(r"[a-z]+", gap.lower())
    if re.search(r"[;!?]|\.\s", gap):
        return False
    return len(ws) <= most and all(w in allowed for w in ws)


def _fits(kind: str, m: re.Match) -> bool:
    pct, x, unit, cur = m.group("pct"), m.group("x"), m.group("unit"), m.group("cur")
    raw = m.group("num")
    if not (pct or x or unit or cur or "." in raw or "," in raw) and 1900 <= float(raw.replace(",", "")) <= 2100:
        return False                                          # a year
    if kind == "pct":
        return bool(pct)
    if kind == "x":
        return not (pct or unit or cur)
    if kind == "ps":
        return not (pct or x or unit)
    return not (pct or x)


def _claim(key: str, m: re.Match, sent: str, start: int) -> dict:
    raw = m.group("num")
    dec = len(raw.split(".", 1)[1]) if "." in raw else 0
    v = float(raw.replace(",", ""))
    if m.group("neg"):
        v = -v
    unit = (m.group("unit") or "").lower()
    approx = bool(_APPROX.search(sent[max(0, start - 16):start]))
    tol = (1.0 if approx else 0.5) * 10 ** -dec + 1e-9
    return {"key": key, "kind": _KIND[key], "value": v, "unit": _UNIT.get(unit, 1.0), "decimals": dec, "tol": tol,
            "text": m.group(0).strip(), "sentence": sent[:300]}


def claims(reply: str) -> list[dict]:
    """The key figures the reply states as facts: [{key, kind, value, unit, decimals, tol, text, sentence}]."""
    out: list[dict] = []
    taken: set = set()
    for sent in _sentences(reply):
        if sent.rstrip().endswith("?") or _conditional(sent):
            continue
        for m in _X_EBITDA.finditer(sent):
            key = "exit_multiple" if re.search(r"\bexit\b", sent[max(0, m.start() - 30):m.start()], re.I) else "ev_ebitda"
            nm = _NUM.match(sent, m.start())
            if nm and (sent, nm.start()) not in taken:
                taken.add((sent, nm.start()))
                out.append(_claim(key, nm, sent, nm.start()))
        for key, rx in _SAID.items():
            kind = _KIND[key]
            for a in rx.finditer(sent):
                got = None
                for nm in _NUM.finditer(sent, a.end(), min(len(sent), a.end() + 70)):
                    if _words_ok(sent[a.end():nm.start()], _GAP_WORDS, 7) and _fits(kind, nm):
                        got = nm
                    break
                if got is None:
                    head0 = max(0, a.start() - 40)
                    for nm in reversed(list(_NUM.finditer(sent, head0, a.start()))):
                        if _words_ok(sent[nm.end():a.start()], _BEFORE_WORDS, 3) and _fits(kind, nm):
                            got = nm
                        break
                if got is None or (sent, got.start()) in taken:
                    continue
                taken.add((sent, got.start()))
                out.append(_claim(key, got, sent, got.start()))
    return out


# ---------------------------------------------------------------- against the cells
def _pct_of(v: float) -> float:
    return v * 100 if abs(v) <= 1.5 else v


def matches(c: dict, v: float) -> bool:
    if c["kind"] == "pct":
        return abs(c["value"] - _pct_of(v)) <= c["tol"]
    if c["kind"] in ("x", "ps"):
        return abs(c["value"] - v) <= c["tol"]
    said, tol = c["value"] * c["unit"], c["tol"] * c["unit"]
    return any(abs(said - v * s) <= tol + 1e-9 * abs(said) for s in (1.0, 1e3, 1e6, 1e9))


def fmt(kind: str, v: float) -> str:
    if kind == "pct":
        return f"{_pct_of(v):,.1f}%"
    if kind == "x":
        return f"{v:,.2f}x"
    if kind == "ps":
        return f"{v:,.2f}"
    return f"{v:,.1f}"


def _where(f: dict, n: int = 1) -> str:
    cells = f["cells"]
    ref = f"'{f['sheet']}'!{cells[0][0]}" + (f":{cells[min(len(cells), n) - 1][0]}" if n > 1 and len(cells) > 1 else "")
    return ref


def _show(f: dict) -> str:
    kind = _KIND.get(f["key"], "amt")
    vals = [fmt(kind, v) for _, v in f["cells"][:5]]
    n = min(len(f["cells"]), 5)
    return f"{f['label']} ({_where(f, n)}) = {', '.join(vals)}"


def check(said: list[dict], figs: list[dict]) -> tuple[list[dict], int]:
    """(mismatches, how many claims could be checked). A claim matches when a base cell of its figure (or of the
    figures it may name: a "discount rate" is the WACC or the cost of equity) equals it within rounding; a figure with
    no base cell is matched against all of its cells. A mismatch carries the figure's base cell and, when the number is
    another cell (a scenario's WACC, or the cost of equity called WACC), that one too."""
    bad, n = [], 0
    for c in said:
        keys = _MAY_BE.get(c["key"], (c["key"],))
        mine = [f for f in figs if f["key"] in keys]
        if not mine:
            continue
        n += 1
        base = [f for f in mine if not f.get("rank")] or mine
        if any(matches(c, v) for f in base for _, v in f["cells"]):
            continue
        near = _RELATED.get(c["key"], ())
        other = next((f for f in mine if f not in base and any(matches(c, v) for _, v in f["cells"])), None) or \
            next((f for f in figs if f["key"] in near and not f.get("rank")
                  and any(matches(c, v) for _, v in f["cells"])), None)
        at = next((a for a, v in other["cells"] if matches(c, v)), "") if other else ""
        bad.append({**c, "base": base[:2], "other": other, "other_cell": f"'{other['sheet']}'!{at}" if other else ""})
    return bad, n


def _said_text(c: dict) -> str:
    return f"{LABELS.get(c['key'], c['key'])} {c['text']}"


def sendback(bad: list[dict], drift: list[dict], docs: list[dict]) -> str:
    names = ", ".join(dict.fromkeys(d.get("name", "") for d in docs if d.get("name")))
    calc = "recalculated" if all(d.get("recalculated") for d in docs) else "as saved"
    lines = []
    for b in bad:
        line = f'- You wrote "{_said_text(b)}", but the workbook has {_show(b["base"][0])}.'
        if b.get("other"):
            o = b["other"]
            line += f" {b['text']} is in {b.get('other_cell') or _where(o)} ({o['label']}), a different cell."
        lines.append(line)
    for d in drift:
        lines.append(f"- Earlier in this chat the {LABELS.get(d['key'], d['key'])} was given as {d['before']}; this reply "
                     f"says {d['now']}, and the workbook has not changed since." +
                     (f" The workbook has {_show(d['cell'])}." if d.get("cell") else ""))
    return ("[meshpool] Figures in your reply do not match the workbook (" + names + ", " + calc + "):\n" +
            "\n".join(lines) + "\nUse the workbook's values and its labels (WACC and cost of equity are different "
            "cells; a sensitivity value is not the base case). Write the reply again with the figures as the cells "
            "show them. The user has not seen this draft, so write it as if it were the first one.")


def proven(bad: list[dict], docs: list[dict], reply: str) -> list[tuple[dict, str]]:
    """Those that the workbook contradicts at the very row, column and case the sentence speaks of, with the sentence that says so: the same proof
    as for an objection of the reader (engines/review/claims.py). A name alone chose the low end of another case, and an analyst read three times
    that her value per share of 19.78 was 19.68."""
    from engines.review import claims as C
    from engines.review import together as T
    from meshpool_harness.agent import sources as SRC
    job = T.Job([], "", None, None, reply, "en")
    job.claims_given = g = C._gather(SRC.Sources([(Path(d["workbook"]).name, "", Path(d["workbook"])) for d in docs if d.get("workbook")], True))
    out = []
    for b in bad:
        for f in b["base"]:
            t = next((t for t in g.tables if t.sheet == f["sheet"] and (t.file == f.get("file", t.file))), None)
            got = t and C.holds({"kind": "claim", "label": "key figure", "quote": b["sentence"], "figure": b["text"], "at": f"{t.id}!{f['cells'][0][0]}"}, job)
            if got and not isinstance(got, C.Ask):
                out.append((b, got))
                break
    return out


# ---------------------------------------------------------------- the chat's ledger: one value per named figure
def ledger_load(session_dir) -> dict:
    d = load(Path(session_dir) / LEDGER) or {}
    return d if isinstance(d.get("said"), dict) else {"said": {}}


def ledger_save(session_dir, led: dict) -> None:
    try:
        p = Path(session_dir) / LEDGER
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(led, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def _norm_value(c: dict) -> float:
    return c["value"] * (c["unit"] if c["kind"] == "amt" else 1.0)


def drift(said: list[dict], led: dict, state: str, figs: list[dict]) -> list[dict]:
    """Figures this reply gives differently from an earlier reply of the chat, the workbook state being the same."""
    out = []
    if not state:
        return out
    for c in said:
        prev = (led.get("said") or {}).get(c["key"])
        if not prev or prev.get("state") != state:
            continue
        tol = max(c["tol"] * (c["unit"] if c["kind"] == "amt" else 1.0), float(prev.get("tol") or 0))
        if abs(_norm_value(c) - float(prev.get("v") or 0)) > tol:
            keys = _MAY_BE.get(c["key"], (c["key"],))
            cell = next((f for f in sorted(figs, key=lambda f: f.get("rank", 0)) if f["key"] in keys), None)
            out.append({"key": c["key"], "before": prev.get("text", ""), "now": c["text"], "cell": cell})
    return out


def remember(said: list[dict], led: dict, state: str, turn: int, bad: list[dict] | None = None) -> dict:
    """Keep what the reply said (a corrected figure is kept as the cell's value)."""
    fixed = {id(b): b for b in bad or []}
    for c in said:
        b = next((x for x in fixed.values() if x["key"] == c["key"] and x["text"] == c["text"]), None)
        if b and b.get("base"):
            f = b["base"][0]
            v = f["cells"][0][1]
            kind = _KIND.get(f["key"], c["kind"])
            ent = {"v": _pct_of(v) if kind == "pct" else v, "text": fmt(kind, v), "tol": c["tol"]}
        else:
            ent = {"v": _norm_value(c), "text": c["text"], "tol": c["tol"] * (c["unit"] if c["kind"] == "amt" else 1.0)}
        led.setdefault("said", {})[c["key"]] = {**ent, "state": state, "turn": turn, "at": round(time.time(), 3)}
    return led


# ---------------------------------------------------------------- the finish check
def _changed_workbooks(agent, g: dict) -> list[Path]:
    root = Path(agent.root)
    try:
        from meshpool_harness.agent import grader as GR
        files = GR.files_changed(root, g.get("t0", getattr(agent, "created", 0)),
                                 getattr(getattr(agent, "ws", None), "turn_files", ()) or ())
    except Exception:  # noqa: BLE001
        files = []
    out = []
    for f in files:
        p = Path(f) if os.path.isabs(str(f)) else root / str(f)
        try:
            parts = p.resolve().relative_to(root.resolve()).parts[:-1]
        except (ValueError, OSError):
            parts = ()
        if p.suffix.lower() in _WB_EXT and not p.name.startswith(("~$", ".")) and p.is_file() \
                and not any(part.startswith(".") or part == "tool-output" for part in parts):
            out.append(p)
    return out[:6]


def session_values(agent, g: dict) -> list[dict]:
    """The values of every workbook this chat made or changed: exported now for this turn's, refreshed for one that
    changed since its export, most recent first."""
    vdir = Path(agent.dir) / VALUES_DIR
    for p in _changed_workbooks(agent, g):
        export(p, vdir)
    docs = []
    if vdir.is_dir():
        for vp in sorted(vdir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:6]:
            d = load(vp)
            if not d or not Path(str(d.get("workbook") or "")).is_file():
                continue
            if _sha(d["workbook"]) != d.get("sha256"):
                d = export(d["workbook"], vdir) or d
            docs.append(d)
    return docs[:4]


def gate(agent, g: dict, final: str, cap_left: bool) -> tuple[str, str]:
    """(send-back note, reply). A note is returned once per turn while the shared cap has room; otherwise the reply
    comes back with correction lines under it. The result is attached to the reply's step in the run trace."""
    said = claims(final)
    changed = _changed_workbooks(agent, g)
    if not said and not changed:
        return "", final
    docs = session_values(agent, g)
    figs = [dict(f) for d in docs for f in d.get("figures") or []]
    if not figs:
        return "", final
    state = "|".join(sorted(str(d.get("sha256", "")) for d in docs))
    led = ledger_load(agent.dir)
    bad, n = check(said, figs)
    shown = proven(bad, docs, final)
    off, bad = {(b["key"], b["text"]) for b in bad}, [b for b, _ in shown]
    dr = drift([c for c in said if (c["key"], c["text"]) not in off], led, state, figs)
    from meshpool_harness.core import runtrace as RT
    if not bad and not dr:
        if n:
            RT.check(agent, "figures", True, f"{n} key figures in the reply match the workbook's cells")
        ledger_save(agent.dir, remember(said, led, state, getattr(agent, "_turn_no", 0)))
        return "", final
    summary = "; ".join([f"{_said_text(b)} vs {_show(b['base'][0])}" for b in bad] +
                        [f"{LABELS.get(d['key'], d['key'])} was {d['before']}, now {d['now']}" for d in dr])
    if bad and cap_left and not g.get("figures_sent"):
        g["figures_sent"] = True
        RT.check(agent, "figures", False, "sent back: " + summary)
        return sendback(bad, dr, docs), final
    RT.check(agent, "figures", False, "told beside the reply: " + summary)
    ledger_save(agent.dir, remember(said, led, state, getattr(agent, "_turn_no", 0), bad))
    if shown:
        from engines.review import claims as C
        from meshpool_harness.agent import voice
        agent._tell_beside(g, "Please check: " + " ".join(f"\u201c{b['text']}\u201d: {line}" for b, line in shown[:3]), final)
        for figure, have in C.put_forward([{"figure": b["text"], "told": line} for b, line in shown[:3]]):
            voice.tell(agent.dir, figure, have)
    return "", final
