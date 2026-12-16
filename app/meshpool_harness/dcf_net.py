"""A DCF request never ends without a workbook. 0.0.35, a live run: two hours and forty-five minutes on a DCF ended
with "I couldn't get the model file written ... So no file exists yet." Owner: "We need to make sure that it can
actually write ... that it can actually 100% give you an Excel."

When a turn that asked for a DCF ends and no DCF workbook was written, meshpool builds one itself with the DCF kit
(defaults/skills/dcf-model/kit/dcf_kit.py): the history from the statements workbook fetch_financials saved in the
chat folder, drivers from that history, and every market input it has no source for marked as an open point on the
Cover and failing a check, so the file is never passed off as finished. The kit's inputs file is saved beside it under
.meshpool/build/, so the next turn fills the open points and builds again in seconds.

It runs only when the turn did real work towards the model (a statements workbook is in the folder, or the turn ran
ten minutes or more), never after Stop, and never when the folder already holds a DCF workbook.
MH_DCF_NET=0 turns it off."""
from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import re
import time
from pathlib import Path

from meshpool_harness import config as C

KIT = C.APP / "defaults" / "skills" / "dcf-model" / "kit" / "dcf_kit.py"
LONG_TURN = 600          # seconds: a DCF turn this long that wrote nothing has failed, not asked a question
_MOD = None


def kit():
    """The kit, loaded from its file (it is a script the agent runs too, not a package module)."""
    global _MOD
    if _MOD is None:
        spec = importlib.util.spec_from_file_location("meshpool_dcf_kit", KIT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _MOD = mod
    return _MOD


def on() -> bool:
    return os.environ.get("MH_DCF_NET", "1").strip().lower() not in ("0", "off", "false", "no")


def _workbooks(folder: Path) -> list[Path]:
    out = []
    for pat in ("*.xlsx", "*/*.xlsx"):
        for p in folder.glob(pat):
            if p.is_file() and not p.name.startswith(("~$", ".")) and ".meshpool" not in p.parts:
                out.append(p)
    return sorted(set(out), key=lambda p: p.stat().st_mtime, reverse=True)


def _names(p: Path) -> set:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(p, read_only=False, data_only=False)
        return {str(n).lower() for n in wb.defined_names.keys()}
    except Exception:  # noqa: BLE001 - an unreadable file is neither the statements nor a model
        return set()


def is_model(p: Path) -> bool:
    try:
        from engines.valuation import dcf_md
        if dcf_md.is_dcf(str(p)):
            return True
    except Exception as e:  # noqa: BLE001 - the names below still tell
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "dcf_net.is_model")
    return bool({"dcf_per_share", "dcf_wacc"} & _names(p))


def statements_in(folder: Path) -> Path | None:
    """The newest statements workbook in the chat folder: one whose names carry the history (h_revenue_2024)."""
    for p in _workbooks(folder):
        if any(re.fullmatch(r"h_revenue_(?:19|20)\d\d", n) for n in _names(p)):
            return p
    return None


def needed(folder: Path, asked: bool, took: float) -> Path | bool:
    """False when no net is needed; else the statements workbook to build from, or True to build with no history."""
    if not (on() and asked and folder.is_dir()):
        return False
    books = _workbooks(folder)
    if any(is_model(p) for p in books):
        return False
    fin = statements_in(folder)
    if fin is not None:
        return fin
    return took >= LONG_TURN


def _company(text: str) -> str:
    m = re.search(r"(?i)\b(?:dcf|valuation|value)\b[^.\n]{0,20}?\b(?:on|of|for)\s+([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,3})",
                  text or "")
    return m.group(1).strip() if m else ""


def _free(path: Path) -> Path:
    if not path.exists():
        return path
    for i in range(2, 100):
        q = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not q.exists():
            return q
    return path.with_name(f"{path.stem} {int(time.time())}{path.suffix}")


def build(folder: Path, statements: Path | None, text: str = "", own=None) -> dict:
    """Build the workbook. `own` books the writes to the open turn (checkpoints.own_write). Returns {"path", "inputs",
    "open_points", "statements"}."""
    K = kit()
    fin = None
    if statements is not None:
        fin = K.read_financials(str(statements))
        if not fin.get("years"):
            fin = None
    if fin is None:
        fin = K.blank_financials(_company(text))
    cfg = K.defaults_from(fin)
    company = re.sub(r'[\\/:*?"<>|]+', " ", str(cfg.get("company") or "Company")).strip() or "Company"
    out = _free(folder / f"{company} DCF.xlsx")
    work = folder / ".meshpool" / "build"
    work.mkdir(parents=True, exist_ok=True)
    inputs = _free(work / f"{company} DCF inputs.json")
    with (own([out, inputs]) if own is not None else contextlib.nullcontext()):
        inputs.write_text(json.dumps(cfg, indent=1, default=str), encoding="utf-8")
        res = K.build(cfg, str(out))
    return {"path": str(out), "inputs": str(inputs), "open_points": list(res.get("open_points") or []),
            "statements": str(statements) if statements else "", "errors": list(res.get("errors") or []),
            "warnings": list(res.get("warnings") or [])}


def message(res: dict) -> str:
    """What the user is told: the file, that meshpool built it, and what is still open."""
    n = len(res["open_points"])
    name = Path(res["path"]).name
    src = (f"from the statements in {Path(res['statements']).name}" if res.get("statements")
           else "with an empty history, since no statements were read")
    tail = (f" {n} inputs are still open points, listed in red on the Cover and failing the master check: send "
            "\"fill the open points\" to research them and rebuild." if n else " Every input is sourced.")
    judge = "".join(f" Error: {e}." for e in res.get("errors") or []) + \
        "".join(f" To explain: {w}." for w in res.get("warnings") or [])
    return (f"The agent ended without writing the model, so meshpool built {name} itself {src}, with live formulas "
            f"and its checks.{tail}{judge}")


FILL_TAG = "[meshpool: fill the DCF open points]"


def fill_next(res: dict) -> str:
    """The one follow-up turn after meshpool built the model itself: a short, concrete job (research the open inputs,
    one command to rebuild) instead of the whole build the turn failed at. Empty when nothing is open."""
    if not res.get("open_points"):
        return ""
    import sys
    py = sys.executable or "python3"
    pts = "; ".join(str(p) for p in res["open_points"][:20])
    return (f"{FILL_TAG} meshpool built {Path(res['path']).name} with the DCF kit, with live formulas and checks, but "
            f"{len(res['open_points'])} inputs are still open points: {pts}. Research each one now (the statements "
            f"workbook and research_pack first, the web only for what is still missing) and write its value, source "
            f"and date into \"{res['inputs']}\". Then rebuild the workbook in place with one command:\n"
            f"  {py} \"{KIT}\" build \"{res['inputs']}\" \"{res['path']}\"\n"
            "Never write the workbook by hand. When the master check on the Checks tab is TRUE, reply with the value "
            "per share, the WACC, the terminal growth and its reasoning, in a few lines.")
