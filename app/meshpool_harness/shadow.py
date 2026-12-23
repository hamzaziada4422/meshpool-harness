"""`meshpool shadow [PATH]`: price work that was already done, offline.

No model call, no network, no API key. The input is token counts, never invented:

- a JSONL file of call rows (``model``, ``in``, ``out``, ``cached``, ``cache_write``, optional ``cache_write_1h``;
  ``in`` includes the cached and cache-write tokens, like the usage ledger; a row may carry a provider ``usage``
  object instead);
- a directory holding ``calls-*.jsonl`` (a meshpool usage ledger);
- no path: the ledger in the data folder.

With no usage at all the report says so plainly and offers ``--sample``, a small clearly labelled example that is
not anyone's usage. Free-text fields are scrubbed before they are printed or written. Money is USD.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from meshpool_harness.core.swallowed import swallowed  # noqa: E402

GATEWAY = "https://llm.meshpool.ai/v1"
HOST_NAME = "the meshpool gateway"

# Only for --sample. Not usage from any person or company.
SAMPLE_ROWS = [
    {"model": "deepseek-v4.1-flash", "in": 1_000_000, "out": 200_000, "cached": 0, "cache_write": 0},
    {"model": "deepseek-v4.1-flash", "in": 1_000_000, "out": 100_000, "cached": 800_000, "cache_write": 50_000},
    {"model": "claude-sonnet-5.5", "in": 400_000, "out": 60_000, "cached": 0, "cache_write": 0},
]

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_PHONE = re.compile(r"(?<!\w)\+?\d[\d ()-]{7,}\d(?!\w)")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b")
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


def scrub(text: Any) -> str:
    """Secrets and personal data out of a free-text field: keys, emails, card, phone, IBAN and SSN shapes."""
    s = str(text if text is not None else "")
    from meshpool_harness.redact import redact
    s = redact(s)
    for pat, tag in ((_EMAIL, "[email]"), (_IBAN, "[account]"), (_SSN, "[id]"), (_CARD, "[number]"),
                     (_PHONE, "[phone]")):
        s = pat.sub(tag, s)
    return s


def _n(v: Any) -> int:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return 0
    return int(x) if x == x and x > 0 else 0


def _row(d: dict) -> dict | None:
    from meshpool_harness.core import usage as U
    if not isinstance(d, dict) or not d.get("model"):
        return None
    model = scrub(d["model"])[:120]
    if isinstance(d.get("usage"), dict) and not any(k in d for k in ("in", "out")):
        norm = U.normalize(d["usage"])
        reported = bool(norm["reported"])
    else:
        i, o = _n(d.get("in")), _n(d.get("out"))
        c, w = min(_n(d.get("cached")), i), _n(d.get("cache_write"))
        w1 = _n(d.get("cache_write_1h"))
        norm = {"in": i, "out": o, "cached": c, "cache_write": min(w + w1, max(0, i - c)), "cache_write_1h": w1}
        reported = not d.get("est")
    if norm["in"] == 0 and norm["out"] == 0:
        return None
    norm["reported"] = reported
    norm["model"] = model
    return norm


def read_rows(path: str | None) -> tuple[list[dict], str]:
    """(rows, where they came from). Damaged lines are skipped and counted in the source text."""
    files: list[Path] = []
    if path:
        p = Path(os.path.expanduser(path))
        if p.is_dir():
            files = sorted(p.glob("calls-*.jsonl")) or sorted((p / "usage").glob("calls-*.jsonl"))
        elif p.is_file():
            files = [p]
        else:
            raise FileNotFoundError(f"{path} was not found")
        src = str(p)
    else:
        from meshpool_harness.core import usage as U
        files = sorted(U._usage_dir().glob("calls-*.jsonl"))
        src = "the usage ledger in your meshpool data folder"
    rows, bad = [], 0
    for f in files:
        try:
            lines = f.read_text("utf-8", "replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if not line.strip():
                continue
            try:
                r = _row(json.loads(line))
            except ValueError:
                r = None
            if r:
                rows.append(r)
            else:
                bad += 1
    return rows, src + (f" ({bad} lines skipped: not a usage row)" if bad else "")


def _card(model: str, base: str, listing: bool) -> dict | None:
    """The published price card for a model: the gateway's own rows, or the lab's list row. Only the numbers the
    card actually has; a cache rate nobody published stays None (it is never invented from the input rate)."""
    from meshpool_harness.core import usage as U
    if listing:
        v = U._match(U._table(), model)
        if not v or v.get("list") is False:
            return None
    else:
        from urllib.parse import urlparse
        host = urlparse(base).hostname or ""
        v = (U._match(U._host_table(host), model) if host else None) or U._match(U._table(), model)
        if not v:
            return None
    try:
        card = {"in": float(v["in"]), "out": float(v["out"])}
    except (KeyError, TypeError, ValueError):
        return None
    for k in ("cached", "cache_write"):
        if isinstance(v.get(k), (int, float)):
            card[k] = float(v[k])
    return card


def _rate(p: dict | None, key: str) -> tuple[float | None, bool]:
    """(USD per 1M, was it a published price). A cache rate nobody published is billed at the input rate."""
    if not p or p.get("in") is None or p.get("out") is None:
        return None, False
    if key in ("in", "out"):
        return float(p[key]), True
    v = p.get(key)
    return (float(v), True) if v is not None else (float(p["in"]), False)


def _bill(norm: dict, p: dict | None) -> tuple[float | None, list[str]]:
    """USD for one row at price card p, and what was assumed. None when the model has no price."""
    pin, _ = _rate(p, "in")
    if pin is None:
        return None, []
    pout, _ = _rate(p, "out")
    pc, c_pub = _rate(p, "cached")
    pw, w_pub = _rate(p, "cache_write")
    notes = []
    fresh = max(0, norm["in"] - norm["cached"] - norm["cache_write"])
    if norm["cached"] and not c_pub:
        notes.append("cache-hit rate not published")
    if norm["cache_write"] and not w_pub:
        notes.append("cache-write rate not published")
    if norm.get("cache_write_1h"):
        notes.append("1-hour cache writes billed at the standard write rate")
    cost = (fresh * pin + norm["cached"] * pc + norm["cache_write"] * pw + norm["out"] * pout) / 1e6
    return cost, notes


def evaluate(rows: list[dict], base: str = GATEWAY) -> dict:
    """Price the rows. Everything is derived from the supplied counts and published rates."""
    by: dict[str, dict] = {}
    for r in rows:
        b = by.setdefault(r["model"], {"calls": 0, "in": 0, "out": 0, "cached": 0, "cache_write": 0, "billed": 0.0,
                                       "list": 0.0, "billed_unknown": 0, "list_unknown": 0, "estimated": 0,
                                       "notes": set()})
        b["calls"] += 1
        for k in ("in", "out", "cached", "cache_write"):
            b[k] += r[k]
        if not r["reported"]:
            b["estimated"] += 1
        host, hn = _bill(r, _card(r["model"], base, False))
        lst, ln = _bill(r, _card(r["model"], base, True))
        b["notes"].update(hn)
        if host is None:
            b["billed_unknown"] += 1
        else:
            b["billed"] += host
        if lst is None:
            b["list_unknown"] += 1
        else:
            b["list"] += lst
    tot = {"calls": sum(b["calls"] for b in by.values()), "billed": sum(b["billed"] for b in by.values()),
           "estimated_calls": sum(b["estimated"] for b in by.values()),
           "unpriced_calls": sum(b["billed_unknown"] for b in by.values()),
           "no_list_calls": sum(b["list_unknown"] for b in by.values())}
    comparable = all(b["list_unknown"] == 0 and b["billed_unknown"] == 0 for b in by.values()) and bool(by)
    tot["list"] = sum(b["list"] for b in by.values()) if comparable else None
    tot["saved"] = (tot["list"] - tot["billed"]) if comparable else None
    return {"models": by, "total": tot}


def money(v: float | None) -> str:
    if v is None:
        return "unknown"
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a == 0:
        return "$0.00"
    if a < 0.01:
        return f"{sign}${a:.9f}".rstrip("0").rstrip(".")      # sub-cent amounts keep their digits, never "$0.00"
    return f"{sign}${a:,.2f}"


def _cap() -> str:
    try:
        from meshpool_harness import config as C
        from meshpool_harness.core.usage import MAX_BUDGET_USD
        raw = (C.read().get("MH_BUDGET_USD") or os.environ.get("MH_BUDGET_USD") or "").strip()
        v = min(float(raw or "nan"), float(MAX_BUDGET_USD))
        if v == v and v > 0:
            return f"a per-task spending cap of {money(v)} is set"
        if v == 0:
            return "the per-task spending cap is set to 0 (no limit)"
    except Exception as e:  # noqa: BLE001
        swallowed(e, "shadow._cap")
    return "the default per-task spending cap applies"


def _office() -> str:
    try:
        from meshpool_harness import office_runtime as OR
        found = OR.resolve()
        if found and found[0]:
            return "LibreOffice is present, so workbook formulas can be recalculated and decks rendered."
    except Exception as e:  # noqa: BLE001
        swallowed(e, "shadow._office")
    return ("workbook formulas are not recalculated and decks are not rendered on this install "
            "(the desktop app includes LibreOffice for that).")


def render(res: dict, source: str, sample: bool) -> str:
    t, out = res["total"], []
    out.append("meshpool shadow report")
    out.append("Prices work you already did. This run made no model call, used no network and needed no API key.")
    out.append("")
    if sample:
        out.append("SAMPLE DATA. These rows are an example, not your usage. Run `meshpool shadow FILE` with your own counts.")
    else:
        out.append(f"Source: {source}")
    out.append("Currency: USD, per 1M tokens, as published. Token counts are the ones you supplied.")
    out.append(f"Measured: {t['calls'] - t['estimated_calls']} of {t['calls']} calls (provider-reported counts). "
               f"Estimated: {t['estimated_calls']} (counted from characters).")
    out.append(f"Spending cap: {_cap()}; this run spent nothing.")
    out.append(f"Excel and decks: {_office()}")
    out.append("")
    out.append(f"{'model':28} {'calls':>6} {'in':>11} {'out':>10} {'on gateway':>12} {'at list':>10}")
    for m, b in sorted(res["models"].items()):
        out.append(f"{m[:28]:28} {b['calls']:>6} {b['in']:>11,} {b['out']:>10,} "
                   f"{(money(b['billed']) if not b['billed_unknown'] else 'unpriced'):>12} "
                   f"{(money(b['list']) if not b['list_unknown'] else 'no list'):>10}")
    out.append("")
    out.append(f"Total on {HOST_NAME}: {money(t['billed'])}"
               + (f" ({t['unpriced_calls']} calls with no price are left out)" if t["unpriced_calls"] else ""))
    if t["saved"] is not None:
        sign = "saves" if t["saved"] >= 0 else "costs more by"
        out.append(f"Baseline: each lab's own list price at its published rates (DeepSeek: off-peak list). "
                   f"List total {money(t['list'])}.")
        out.append(f"Versus that baseline the gateway {sign} {money(abs(t['saved']))} "
                   f"(signed difference {money(t['saved'])}).")
    else:
        out.append("No signed saving is shown: at least one model has no list price or no gateway price to compare.")
    notes = sorted({n for b in res["models"].values() for n in b["notes"]})
    if notes:
        out.append("Assumptions: " + "; ".join(notes) + ". Unpublished cache rates are billed at the input rate.")
    out.append("")
    return "\n".join(out)


def no_usage_text() -> str:
    return ("meshpool shadow report\n"
            "No usage yet. There are no token counts to price, and meshpool does not invent any.\n\n"
            "Give it your own: `meshpool shadow FILE.jsonl` (one call per line: model, in, out, cached, cache_write),\n"
            "or a usage ledger folder. To see what a report looks like first: `meshpool shadow --sample`\n"
            "(clearly labelled example data, not your usage). Nothing was sent anywhere and nothing was spent.\n")


def main(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="meshpool shadow", description="Price token usage offline. No model call.")
    ap.add_argument("path", nargs="?", help="a JSONL file of calls, or a usage ledger folder (default: your ledger)")
    ap.add_argument("--sample", action="store_true", help="show the report on labelled example data")
    ap.add_argument("--json", action="store_true", help="print the numbers as JSON")
    a = ap.parse_args(argv)
    sample = bool(a.sample)
    if sample:
        rows = [_row(r) for r in SAMPLE_ROWS]
        src = "sample"
    else:
        try:
            rows, src = read_rows(a.path)
        except FileNotFoundError as e:
            print(f"meshpool shadow: {e}.", file=sys.stderr)
            return 2
    if not rows:
        print(no_usage_text(), end="")
        return 0
    res = evaluate(rows)
    if a.json:
        t = dict(res["total"])
        print(json.dumps({"sample": sample, "currency": "USD", "total": t,
                          "models": {m: {k: (sorted(v) if isinstance(v, set) else v) for k, v in b.items()}
                                     for m, b in res["models"].items()}}, indent=2))
    else:
        print(render(res, src, sample))
    return 0
