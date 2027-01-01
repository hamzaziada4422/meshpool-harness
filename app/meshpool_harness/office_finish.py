"""The office finish gate: at the end of a turn, every Word, Excel and PowerPoint file written or changed in that turn
is checked with meshpool's own validators, whatever harness did the work (meshpool's agent in agent/core.py, the ACP
harnesses and Pi in harnesses/).

- .pptx: the deck rules (forge validate_pptx, as check_deck runs them, with the engine-signed brief and sources)
- .xlsx/.xlsm: the workbook rules (forge validate_xlsx, as check_workbook runs them) and, for a financial model, the
  sheets engine's own checks (engines/sheets/qa.check)
- .docx: opens without a repair prompt (forge ooxml_check, as check_document runs it), then the MD's document gate
  (engines/review/doc_md.py: answer first, sourced figures, totals, no placeholders; MH_DOC_MD=0 off)

- a new file of any kind: names, dates, amounts, parts and language against the request (engines/review/asked_for.py)

Every finding has a level (level() below). A fault, what is proved wrong, goes back to the agent once, all of it in one
message in review order: substance, integrity, hygiene, presentation (agent/review_loop.stage_of); a page or a cell that is
still broken, once more. When the repair does not make a file better, the version before it is put back (one_review.Kept). A
question, a cell of a workbook that is unusual and not proved wrong, is given to the agent, which settles it from the material
or puts it to the person in its own words. What was wrong in the person's own cells before the turn is given to it too; nobody
mends that unasked. A fault that is left and that the answer doesn't say, the app adds to it in the person's language
(filereply.points). A question that is left stands in the line of checks under the answer, as a short count that opens to the
sentence (filereply.questions), and no word of the app's own is in the answer for it. Neither is ever in the log only. Style, such as how a model is best laid out, is sent to nobody: it stands in the session's
qa.json. No second model reads the file. What is left is in qa.json too and stands under "Checked" in the footer.

MH_OFFICE_FINISH_GATE=0 turns it off (the test suite does, as for the grader; tests/test_office_finish_gate.py covers
it). MH_OFFICE_GATE_RENDER=0 leaves out the deck render (it goes through the shared LibreOffice and the convert cache)."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

from meshpool_harness import end_time

PER_FILE = 8                       # failures listed per file in one fix message (the rest are counted)
OFFICE = (".pptx", ".xlsx", ".xlsm", ".docx")
TOOL = {".pptx": "check_deck", ".xlsx": "check_workbook", ".xlsm": "check_workbook", ".docx": "check_document"}


TOLD = "Do not save the document again"          # the document tool's last word on a text it sent back once


def enabled() -> bool:
    return os.environ.get("MH_OFFICE_FINISH_GATE", "1") != "0"


def _engines() -> None:
    app = Path(__file__).resolve().parents[1]
    if str(app) not in sys.path:
        sys.path.insert(0, str(app))


def changed(root, since: float, limit: int = 12) -> list[str]:
    """The office files under root that the turn wrote or changed since `since` (project-relative, newest first)."""
    from meshpool_harness.agent.goal import office_files
    from meshpool_harness.turn_steps import mine
    return mine(root, [r for r in office_files(root, since, 10_000) if r.lower().endswith(OFFICE)][:200])[:limit]


ONLY_TOLD = ("P42", "P43")        # two slides that do not agree may speak of two shops, or show what their words do not say: the person is told, the deck does not go back
ASSUMPTION_RULE = "dcf:assumption_unexplained"


# "3 paragraph(s) state figures with no source", "Budget: 7 typed-in numbers ...": the checks count inside one finding.
_COUNT = re.compile(r"(?:.{1,160}?: )?(\d{1,5}) [a-z]")


def _fail(rule: str, message: str, scope: str = "content", n: int = 0, check: str = "") -> dict:
    """n: in how many places it is wrong; without it, the number the finding itself begins with, or 1."""
    text = " ".join(str(message or "").split())
    m = None if n else _COUNT.match(text)
    return {"rule": str(rule), "message": text[:300], "scope": scope, "n": n or (int(m.group(1)) if m else 1),
            **({"check": check} if check else {})}


def _forge(res: dict, out: dict) -> None:
    from engines.forge.validate_xlsx import unchecked_list
    for f in res.get("failures") or []:
        if f.get("status") == "fail" and (f.get("severity", "error") == "error" or f.get("rule") in ONLY_TOLD):
            # a file that does not open is the author's to put right whoever drew it, never a matter of layout
            scope = "content" if f.get("rule") in ("P0", "X0") and f.get("check") != "custom_rules" else f.get("fix_scope", "content")
            out["fails"].append(_fail(f.get("rule"), f.get("message") or f.get("check"), scope, check=f.get("check") or ""))
            if f.get("rule") in _CELL_RULES:
                out["fails"][-1]["cells"] = [c if "!" in str(c) else f"{f.get('sheet')}!{c}" for c in f.get("cells") or [f.get("cell")] if c]
    for what, why in unchecked_list(res.get("failures") or []):
        out["unchecked"].append(f"{what}: {why}" if why else str(what))


# What a light check reports on a workbook: breakage only (a formula that errors or has no value).
_LIGHT_XLSX = ("error_literal", "formula_no_value")


def full_check(request: str, rel: str, before: set | None = None) -> bool:
    """The deliverable standards (deck rules, model rules, sourced inputs, the MD's read) are for a new styled
    deliverable the user asked for: a deck, a report or memo, a model. An edit or derivation of a file (sort, filter,
    add a column, fix typos, change a title, convert) is checked for breakage only. Stress run, Dec 2026: "Sort
    scores.xlsx by Score" came back with a title row, a Source column, an Assumptions tab and a Checks tab, because the
    model rules and the MD's read sent the agent back twice, and the copy it kept was corrupt.
    An unknown request ("") keeps the full check for files new in the turn."""
    if before is not None and rel in before:
        return False                                  # the user's own file, changed in this turn: an edit
    if not request:
        return True
    from meshpool_harness.office_intent import styled_deliverable
    return styled_deliverable(request)


def _broken_pages(p: Path, out: dict, render: bool, sent=(), was=None, there: bool = False) -> None:
    """Words over words, cut off, off the slide, a chart without its data: broken whatever the message was called. "board
    pack for the 19th, october numbers. same as last time" was read as a small edit, only whether the file opens was
    looked at, and a page with a line printed over the last row of its table went out (26 Dec 2026). What the file held
    before this chat wrote it, or the person's own file it was made from, has too is no fault of this work."""
    import tempfile
    from engines.forge import own_layout as OWN
    from meshpool_harness.checks import off_record
    from engines.forge.validate_pptx import validate

    def look(q, told=None) -> list:
        from engines.forge.validate_xlsx import unchecked_list
        fs = validate(str(q), render=render, any_maker=True)["failures"]
        if told is not None:                                # a comparison that broke is said, on an edit too
            told += [f"{what}: {why}" for what, why in unchecked_list([f for f in fs if f.get("rule") == "P42"])]
        return [f for f in fs if f.get("status") == "fail" and OWN.wrong(f)]
    old, had = was(p) if was else None, OWN.base_of(p, sent)
    if there and old is None and not had:
        return                                          # the person's own file, and nothing to tell its faults from ours
    found = look(p, out["unchecked"])
    if found and (old or had):
        with tempfile.TemporaryDirectory(prefix="meshpool-was-") as d:
            q = Path(d) / p.name
            if old:
                q.write_bytes(old)
            with off_record():
                same = {OWN._key(f) for f in look(q if old else had)}
        found = [f for f in found if OWN._key(f) not in same]
    for f in found:
        out["fails"].append(_fail(f["rule"], " ".join(str(f.get("message") or "").split()), scope=f.get("fix_scope") or "content", check=f.get("check") or ""))


def _before(p: Path, sent=(), was=None, there: bool | None = None) -> bytes | None:
    """What the workbook of an edit held before this chat wrote it; b"" for one the chat made itself, None when nobody can say."""
    from engines.forge.own_layout import base_of
    old = was(p) if was else None
    if old:
        return old
    base = base_of(p, sent)                             # saved under a new name: the file it was made from
    if base is not None and (base in [Path(q) for q in sent or ()] or not was or was(base) != b""):
        return base.read_bytes()
    return b"" if old == b"" or there is False else None


# An edit of a workbook with more formulas than this is not looked at for its logic: the check took 33 s instead of 2 after one changed input in a workbook of
# 24,000 formulas, and 5 minutes in one of 142,000, while the person waited for a file that was finished (31 Dec 2026). It is said in the answer.
EDIT_FORMULAS = 5_000
LARGE = "the logic of every formula: the workbook is large"
# What the check of the workbooks may take in a turn, reading them and LibreOffice included: then the answer goes out and says what was not looked at. One of 2.4
# million cells took 5 minutes, and as long again after a question to the person (31 Dec 2026). AGAIN_SECONDS: what a file changed by a repair gets at least.
CHECK_SECONDS, AGAIN_SECONDS = 60.0, 15.0
LOOK_SECONDS = 45.0                               # of it for the logic and what comes before, so that the rest has its turn as well
LATE = "the logic of every formula: the time for it ran out"
OVER = "the results and the logic of every formula: the time for them ran out"
HUGE = "the results and the logic of every formula: too many cells"
STOPPED = {x: x.partition(":")[0] + ": it was stopped" for x in (LATE, OVER)}         # after Stop no time ran out
_CUT = {*STOPPED, *STOPPED.values()}
_IN_PART = (LARGE, HUGE, *sorted(_CUT))


def _light(p: Path, ext: str, out: dict) -> int:
    """Breakage only: the file opens without a repair prompt; a workbook recalculates without error values. Returns its number of formulas."""
    from engines.forge.ooxml_check import check
    from engines.forge.tools import _problem_words
    r = check(str(p))
    for x in r.get("problems") or []:
        out["fails"].append(_fail(x.get("check") or "opens", _problem_words(x)))
    if ext in (".xlsx", ".xlsm") and not out["fails"]:
        from engines.sheets import qa
        res = qa.check(str(p), allow_hardcoded=True, truth=False)
        for i in res.get("issues") or []:
            if i.get("check") == "recalc_failed":
                out["unchecked"].append(str(i.get("detail")))
            elif i.get("check") in _LIGHT_XLSX:
                where = f" ({i['cell']})" if i.get("cell") else ""
                out["fails"].append(_fail(f"sheets:{i.get('check')}", f"{i.get('detail')}{where}"))
        return int((res.get("stats") or {}).get("formulas") or 0)
    return 0


def _asked_for(p: Path, request: str, light: bool, out: dict) -> None:
    """A new file against the request that led to it (engines/review/asked_for.py). A new letter or list is not held to
    the standards of a report (light), but its totals still add up."""
    from engines.review import asked_for
    try:
        found = asked_for.check(str(p), request)
    except Exception:  # noqa: BLE001 - a file that does not open: said by the check before this one
        if out["fails"]:
            return
        raise
    for x in found:
        out["fails"].append(_fail(x["rule"], x["message"], n=x["n"]))
    out["fails"] = asked_for.once(out["fails"])
    out["tell"] += [_question("asked:other_date", "another date than the request gives", [x["at"]], x["said"]) for x in asked_for.other_dates(str(p), request)]
    if light and p.suffix.lower() == ".docx":
        out["fails"] += [_fail(x["rule"], x["message"], n=x["n"]) for x in asked_for.table_totals(str(p))]
        from engines.sheets.typed_totals import figure
        twice = " ".join(x["message"] for x in out["fails"] if x["rule"] == "asked:total")
        for name, head, total, run in asked_for.unlike_totals(str(p)):
            if f" is {total:,g}, " not in twice:
                out["tell"].append(_question("totals:sum_typed", "typed total unlike its lines", [f"{name} ({head})" if head else name],
                                             f"it says {figure(total)}, and the lines above it add up to {figure(run)}, a difference of {figure(abs(total - run))}", sums=[("", total, run)]))


_AGREE = "that the slides agree with each other"


def _run_read(p: Path, ask, found: list | None = None) -> tuple[list[tuple[int, str]], str]:
    """Run read_through.contradictions(p, ask), turning NotRead and other call errors into an unchecked line."""
    from engines.forge import read_through
    from meshpool_harness.agent.core import Interrupted
    from meshpool_harness.core import usage

    try:
        return read_through.contradictions(p, ask, found), ""
    except (Interrupted, KeyboardInterrupt):
        raise
    except usage.BudgetExceeded:                            # the work is done: it goes out, and the reading is said to be missing
        return [], f"{_AGREE}: the spending limit leaves no room for the reading"
    except read_through.NotRead as e:
        return [], f"{_AGREE}: {e}"
    except Exception as e:  # noqa: BLE001 - a failed read goes to unchecked, never dropped and never ends the turn
        detail = f"{type(e).__name__}: {e}" if str(e).strip() else type(e).__name__
        return [], f"{_AGREE}: {detail[:200]}"


class _GateReader:
    """One paid reading per file and turn. After a change of the words its findings are held against the new slides
    (read_through.after_a_change)."""

    def __init__(self, ask):
        self.ask = ask
        self.seen: dict[tuple[str, str], tuple[list[tuple[int, str]], str]] = {}      # (file, wording) -> result
        self.found: dict[str, list] = {}                                              # file -> the pairs of its one reading
        self.unchecked: dict[str, str] = {}                                           # file -> why it could not be read

    def read(self, p: Path, rel: str) -> tuple[list[tuple[int, str]], str]:
        from engines.forge import read_through
        try:
            words = repr(read_through.pages(p)).encode("utf-8", "replace")
        except Exception:  # noqa: BLE001 - _run_read meets the same fault and says it
            words = p.read_bytes()
        key = (rel, hashlib.sha256(words).hexdigest())
        if key in self.seen:
            return self.seen[key]
        if rel in self.unchecked:
            res = [], self.unchecked[rel]
        elif rel in self.found:
            try:
                pairs, unsure = read_through.after_a_change(p, self.found[rel])
                res = pairs, f"{_AGREE} on {', '.join(unsure)}: a slide was changed after the reading" if unsure else ""
            except Exception as e:  # noqa: BLE001 - a file that does not open: said by its own check too
                res = [], f"{_AGREE}: {type(e).__name__}"
        else:
            found: list = []
            asked: list = []
            res = _run_read(p, lambda *a: asked.append(1) or self.ask(*a), found)
            if res[1]:
                self.unchecked[rel] = res[1]
            elif asked:                                         # a deck without a word was not read: its reading is still to come
                self.found[rel] = found
        self.seen[key] = res
        return res


def _read_slides(p: Path, rel: str, out: dict, read) -> None:
    pairs, unchecked = read.read(p, rel) if isinstance(read, _GateReader) else _run_read(p, read)
    if unchecked:
        out["unchecked"].append(unchecked)
    for _slide, msg in pairs:
        out["fails"].append(_fail("P43", msg, scope="content", n=1, check="contradiction"))


def _state(p: Path) -> list | None:
    """The workbook and what our own engines keep beside it, as they are now; None when they can't be read."""
    from engines.forge.integrity import sidecar_path
    try:
        return [q and q.is_file() and hashlib.sha256(q.read_bytes()).hexdigest() for q in (p, Path(f"{p}.provenance.json"), sidecar_path(p, "recompute"))]
    except OSError:
        return None


def check_file(root, rel: str, render: bool | None = None, light: bool = False, request: str = "",
               new: bool = False, sent=(), was=None, there: bool | None = False, read=None, words: str = "", looked: dict | None = None) -> dict:
    """{"file", "tool", "fails": [{"rule", "message", "scope"}], "tell": [the cells to ask or tell the person about], "unchecked": [str],
    "error": str, "light": bool} for one file. light: an edit or derivation, checked for breakage and, in a workbook, for its logic
    (full_check). new: made in this turn on this request. there: it was in the folder before the turn (None: not known). looked: what this turn's
    earlier looks found; a workbook nobody touched since is not worked through again (31 Dec 2026: a question to the person took a second look of minutes)."""
    _engines()
    p, looked = Path(root) / rel, {} if looked is None else looked
    if p.suffix.lower() not in (".xlsx", ".xlsm"):
        return _bare(_check_file(p, rel, render, light, request, new, sent, was, there, read, words, looked))
    state = _state(p)
    if rel not in looked or looked[rel][0] != state:
        from meshpool_harness.checks import stage
        stage(f"Checking {p.name}")                         # the chat's working line: the file is there to open meanwhile
        began, spent = time.monotonic(), looked.get("seconds", 0.0)
        out = _in_time(lambda out: _check_file(p, rel, render, light, request, new, sent, was, there, read, words, looked, out), _blank(p, rel, light), max(CHECK_SECONDS - spent, AGAIN_SECONDS))
        _proved_before(p, rel, out, looked)
        if set(_IN_PART) & set(out["unchecked"]):
            out["large"] = end_time.large(p)            # else the time ran out for another reason: a slow computer, a slow LibreOffice
        out, took = _bare(out), time.monotonic() - began
        looked["seconds"] = spent + took
        if (clock := end_time.NOW.get()) is not None:
            clock.spent(took)
        if state is None or (out["error"] or set(out["unchecked"]) - set(_IN_PART)) and took < AGAIN_SECONDS:   # what could not be checked is tried again
            return out
        looked[rel] = state, out
    return copy.deepcopy(looked[rel][1])


def _blank(p: Path, rel: str, light: bool) -> dict:
    return {"file": rel, "tool": TOOL.get(p.suffix.lower(), ""), "fails": [], "tell": [], "unchecked": [], "error": "", "light": light}


def _in_time(check, out: dict, seconds: float) -> dict:
    """What check(out) wrote into `out` within `seconds`, and within what the turn has left (end_time). It runs in a thread of its own: no part of it, a file
    read by openpyxl or LibreOffice, can then keep the answer waiting. When the time is up, or on Stop, what was found so far counts."""
    from engines.sheets import qa
    from engines.sheets.graph import once
    clock = end_time.NOW.get()
    if clock is not None:
        seconds = min(seconds, max(clock.left(), 1.0))

    def run() -> None:
        qa.UNTIL.set(time.monotonic() + seconds)
        with once():
            check(out)
    if end_time.apart(run, seconds, clock.over if clock is not None else lambda: False)[0]:
        return out
    got = {k: list(v) if isinstance(v, list) else v for k, v in out.items() if k != "results"}
    cut = LATE if out.get("results") else OVER
    got["unchecked"] = [u for u in got["unchecked"] if u not in _IN_PART] + [STOPPED[cut] if clock is not None and clock.over() else cut]
    return _levels(got)


def _levels(out: dict) -> dict:
    out.pop("results", None)
    out["unchecked"] = list(dict.fromkeys(out["unchecked"]))
    out["fails"], out["tell"] = ([{**x, "level": level(x)} for x in out[q]] for q in ("fails", "tell"))
    return out


def _bare(out: dict) -> dict:
    """What a look found, without what only the looks of the same turn need."""
    for q in ("fails", "tell"):
        out[q] = [{k: v for k, v in x.items() if k != "cells"} for x in out[q]]
    return out


def _proved_before(p: Path, rel: str, out: dict, looked: dict) -> None:
    """The faults an earlier look of this turn proved stay told when this look was cut and nothing they rest on has changed since: a slip the first
    look had sent back was followed by "No fault was found in the rest", because the second look was cut (1 Jan 2027)."""
    from engines.sheets.still import standing
    proved = looked.setdefault("proved", {})
    was, had = proved.get(rel) or (b"", [])
    if had and _CUT & set(out["unchecked"]):
        clock = end_time.NOW.get()
        known = {(x["rule"], x.get("where") or x["message"]) for q in ("fails", "tell") for x in out[q]}
        had = [(q, x) for q, x in had if (x["rule"], x.get("where") or x["message"]) not in known]
        try:
            kept, moved = end_time.apart(lambda: standing(was, p, [(_cells_of(x), bool((x.get("fix") or {}).get("formula"))) for _, x in had]), min(AGAIN_SECONDS, max(clock.left(), 1.0) if clock else AGAIN_SECONDS),
                                         clock.over if clock else lambda: False)[1] or ([], True)
        except Exception as e:  # noqa: BLE001 - what can't be compared is not claimed; the answer says what was not tested
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "office_finish.proved_before")
            kept, moved = [], True
        for q, x in (had[i] for i in kept):             # another figure may have changed: what the repair does to the results is then not known
            out[q].append({k: v for k, v in x.items() if not moved or k not in ("effect", "effect_why", "pct", "weight", "amount")})
    faults = [(q, dict(x)) for q in ("fails", "tell") for x in out[q] if x["level"] == "fault" and _cells_of(x)]
    proved[rel] = (p.read_bytes() if faults else b"", faults)


def _cells_of(x: dict) -> list:
    """The cells a finding is about, with their sheet; of one that only says them, those its words name."""
    from meshpool_harness.filereply import _cells_in
    at = [x["where"]] if x.get("where") else []
    return list(dict.fromkeys([*at, *(x.get("cells") or ([] if at else [f"{s}!{c}" for s, c, _ in _cells_in(x["message"]) if s]))]))


def _huge(p: Path, out: dict) -> None:
    """A workbook with too many cells to open here: whether Excel opens it, and the error values it was saved with."""
    from engines.forge.ooxml_check import check
    from engines.forge.tools import _problem_words
    from engines.sheets.graph import formatted_in
    from meshpool_harness.xl_values import saved_errors
    out["unchecked"].append(HUGE)
    if only := formatted_in(p):
        out["formatted"] = only                             # too many with the empty ones, not with what is filled in
    for x in check(str(p)).get("problems") or []:
        out["fails"].append(_fail(x.get("check") or "opens", _problem_words(x)))
    if out["fails"]:
        return
    for sheet, at, value, n in saved_errors(p):
        out["fails"].append(_fail("sheets:formula_error", f"{sheet}!{at} shows {value}" + (f", and {n - 1} more cells of this sheet show an error" if n > 1 else ""), n=n))


def _check_file(p: Path, rel: str, render, light: bool, request: str, new: bool, sent, was, there, read, words: str, looked: dict, out: dict | None = None) -> dict:
    """`out`: where the result goes as it is found, for a caller who doesn't wait for the end (_in_time)."""
    from engines.sheets.graph import too_many_cells
    ext, end = p.suffix.lower(), time.monotonic() + LOOK_SECONDS
    out = _blank(p, rel, light) if out is None else out
    huge = ext in (".xlsx", ".xlsm") and too_many_cells(p)
    if render is None:
        render = os.environ.get("MH_OFFICE_GATE_RENDER", "1") != "0"
    try:
        if huge:
            _huge(p, out)
        elif light:
            formulas = _light(p, ext, out)
            if ext == ".pptx" and not out["fails"]:
                _broken_pages(p, out, bool(render), sent, was, bool(there))
            if formulas > EDIT_FORMULAS and _before(p, sent, was, there) != b"":
                out["unchecked"].append(LARGE)
            elif ext in (".xlsx", ".xlsm") and not any(x["rule"] in ("opens", "zip", "xml_syntax") for x in out["fails"]):
                from engines.forge.validate_xlsx import validate
                old, broken = _before(p, sent, was, there), validate(str(p)).get("failures") or []
                out["results"] = True                       # its error values are looked at here, not in _light
                _logic(p, out, broken, sent, light=True, old=old, request=request, looked=looked, end=end)
                _cells_of_an_edit(p, out, broken, old, request, looked)
        elif ext == ".pptx":
            from engines.forge.own_layout import leave_out, not_engine_made
            from engines.forge.tools import _sidecar
            from engines.forge.validate_pptx import validate
            handmade = not_engine_made(p)
            res = validate(str(p), brief=_sidecar(p, "brief"), provenance=_sidecar(p, "provenance"),
                           storyline=_sidecar(p, "storyline"), render=render, any_maker=handmade)
            leave_out(p, res, sent, lambda q: validate(q, render=render), bool(render))   # the look of the person's own deck
            _forge(res, out)
            if read is not None and (handmade or _sidecar(p, "storyline") is None and _sidecar(p, "provenance") is None) and not any(x["rule"] == "P0" for x in out["fails"]):
                _read_slides(p, rel, out, read)
        elif ext in (".xlsx", ".xlsm"):
            from engines.forge.tools import _sidecar
            from engines.forge.validate_xlsx import is_model, validate
            from engines.forge.own_layout import base_of, leave_out
            res = validate(str(p), recompute=_sidecar(p, "recompute"))
            broken = list(res.get("failures") or [])
            leave_out(p, res, sent, validate)
            _forge(res, out)
            out["results"] = True
            from openpyxl import load_workbook
            wb = load_workbook(str(p), read_only=True)
            try:
                model = is_model(wb.sheetnames)
            finally:
                wb.close()
            if model:
                from engines.sheets import qa
                r = qa.check(str(p), allow_hardcoded=True, truth=False)      # validate() above has said both already
                said = [x["message"] for x in out["fails"] if x["rule"] == "X5"]      # "Model!B5:C5: 2 cell(s) evaluate to #DIV/0!"
                for i in r.get("issues") or []:
                    if i.get("check") == "recalc_failed":
                        out["unchecked"].append(str(i.get("detail")))
                        continue
                    if i.get("check") == "formula_error" and any(
                            m.replace("'", "").startswith(str(i.get("cell")).rpartition("!")[0].replace("'", "") + "!") and str(i.get("detail")).split(" ")[0] in m for m in said):
                        continue                               # the rule above names this error on this sheet, with its cells
                    if i.get("check") == "limit_missed" and i.get("cell"):      # a covenant or a target the figures don't reach: a result the person must know of
                        out["tell"].append(_question("sheets:limit_missed", "limit_missed", [i["cell"]], str(i.get("detail")).partition(" (=")[0]))
                        continue
                    where = f" ({i['cell']})" if i.get("cell") else ""
                    out["fails"].append(_fail(f"sheets:{i.get('check')}", f"{i.get('detail')}{where}"))
                _dcf_substance(p, out)
            _logic(p, out, broken, sent, end=end)
            _cell_rules(p, out)
            if LATE not in out["unchecked"]:
                _expert(p, out, base_of(p, sent), words or request)
        elif ext == ".docx":
            from engines.forge.ooxml_check import check
            from engines.forge.tools import _problem_words
            r = check(str(p))
            for x in r.get("problems") or []:
                out["fails"].append(_fail(x.get("check") or "opens", _problem_words(x)))
            # 0 turns off the MD's checks on Word documents and workbook sources at the end of a turn
            if not out["fails"] and os.environ.get("MH_DOC_MD", "1") != "0":
                from engines.review import doc_md
                # the user's words decide the kind: from the text alone a staff memo on a policy was graded as an
                # agreement and sent back for parties and a signature (0.0.36 stress)
                g = doc_md.grade(str(p), request=str(request or "").split("\n\n\u200b")[0])
                for x in doc_md.wrong(g):
                    out["fails"].append(_fail(f"md:{x['rule']}", f"{x['message']} {x['fix']}"))
                if g.get("unchecked"):
                    out["unchecked"].append("the MD's document checks could not read the file")
        if new and request and not huge:
            _asked_for(p, request, light, out)
    except Exception as e:  # noqa: BLE001 - a gate never breaks the turn; a check that could not run is said
        from meshpool_harness.agent.core import Interrupted
        if isinstance(e, Interrupted):
            raise
        out["error"] = f"the check could not run ({type(e).__name__}: {str(e)[:120]})"
    if ext in (".xlsx", ".xlsm") and not huge:        # an edit too: a key assumption moved with no basis
        try:
            from engines.forge.own_layout import slips, theirs
            kept = theirs(p, sent)[1] if sent else set()
            known = {x.get("where") for x in out["fails"] + out["tell"]}
            out["tell"] += [_typed_over(x, keep=True) for x in (slips(p, kept) if kept else []) if x["where"] not in known]
            if light and LATE not in out["unchecked"]:      # (a file made on a message that isn't read as an order for a model, in French for one, is new all the same)
                before = _before(p, sent, was, there)
                _expert(p, out, None, words or request, edit=before != b"", old=before)
        except Exception as e:  # noqa: BLE001 - the other checks stand
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "office_finish.assumptions")
    if not out["unchecked"] and ext in (".xlsx", ".xlsm") and not out["error"]:
        from meshpool_harness import office_runtime
        why = office_runtime.unavailable_reason()
        if why:
            out["unchecked"].append(f"formula values: {why}, so they were not recalculated")
    return _levels(out)


def _cell(where: str) -> tuple[str, str]:
    sheet, _, at = str(where).rpartition("!")
    return sheet.strip("'"), at


def _called(f: dict) -> str:
    """'EBIT' (2027): what a finding calls its cell, wherever it stands."""
    from meshpool_harness.filereply import _named
    return _named(f)


def _asked(value, f: dict, request: str) -> bool:
    """The person asked for this very figure or formula in this cell. 10 typed for "10%" is not what they asked."""
    text = str(request or "").split("\u200b")[0].translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    if "percent" in f"{f['rule']} {f.get('kind')}" or isinstance(value, bool):
        return False
    if isinstance(value, str):
        return value.startswith("=") and re.sub(r"[\s$]", "", value).upper() in re.sub(r"[\s$]", "", text).upper()
    return isinstance(value, (int, float)) and any(
        abs(float(n.replace(",", "")) / (100 if pct else 1) - abs(value)) <= 1e-9 * max(1, abs(value)) for n, pct in re.findall(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s*(%)?", text))


def _earlier(p: Path, old: bytes, looked: dict, read):
    """read(path) of the workbook as it was before this chat wrote it. It stays the same all turn, so it is read once."""
    import tempfile
    key = read, hashlib.sha256(old).hexdigest()
    if key not in looked:
        with tempfile.TemporaryDirectory(prefix="meshpool-was-") as d:
            q = Path(d) / p.name
            q.write_bytes(old)
            looked[key] = read(q)
    return looked[key]


def _points_earlier(p: Path) -> tuple:
    from engines.sheets import audit
    from meshpool_harness.checks import off_record
    with off_record():
        return audit.points(str(p))[:2]


def _not_ours(p: Path, found: list, old: bytes | None, request: str, looked: dict) -> None:
    """In an edit of the person's workbook: what stood there before, what follows from a figure they gave and what they asked for is told, never
    mended ("keep"). The rest came in with this work and goes back."""
    from engines.forge.own_layout import raw_cells
    if old == b"" or not found:
        return
    if old is None:                                         # nothing to tell their slips from ours
        for f in found:
            f["keep"] = f["unsure"] = True
        return
    had, gap = _earlier(p, old, looked, _points_earlier)
    a, b = _earlier(p, old, looked, raw_cells), raw_cells(p)
    built = any(str(a.get(k, "")).startswith("=") or str(b.get(k, "")).startswith("=") or (k in a) != (k in b) and not isinstance(a.get(k, b.get(k)), str)
                for k in a.keys() | b.keys() if a.get(k) != b.get(k))           # a formula or a line of figures came, went or changed
    for f in [f for f in found if f["rule"] == "text_reference"]:                  # a column of them may be partly theirs and partly new: two findings
        from engines.sheets.audit import as_text
        parts = [[c for c in f["cells"] if (a.get(_cell(c)) == b.get(_cell(c))) is same] for same in (True, False)]
        if all(parts):
            found.remove(f)
            for cells in parts:
                said = as_text(len(cells), b.get(_cell(cells[0])))
                found.append({**f, "where": cells[0], "cells": cells, "said": said, "message": f"{f['message'].partition(': ')[0] if cells[0] == f['where'] else cells[0]}: {said}. {f['why']}. {f['should']}."})
    for f in found:
        k = _cell(f["where"])
        same = a.get(k) == b.get(k)
        if any(o["rule"] == f["rule"] and (same if o["where"] == f["where"] else _called(f) and _called(o) == _called(f)) for o in had):
            f["keep"] = f["before"] = True
        elif _asked(b.get(k), f, request):
            f["keep"] = f["asked"] = True
        elif same and (gap or not built):
            f["keep"] = True


_POINT = ("where", "said", "should", "why", "kind", "level", "fix", "effect", "effect_why", "weight", "keep", "unsure", "before", "asked", "also", "cells", "amount", "sums")


def _logic(p: Path, out: dict, broken: list, sent=(), light: bool = False, old: bytes | None = None, request: str = "", looked: dict | None = None, end: float | None = None) -> None:
    """What the model means, whoever built it and whatever its tabs are called: its structure (engines/sheets/logic.py) and what happens when an
    input moves (shake.py). The same said about several cells of one row is one finding. At most three faults of a kind; the fourth and later are
    counted in the third. Questions, and what is wrong in the person's own cells, go to out["tell"]. The list is the one excel_audit gives
    (engines/sheets/audit.py), so the answer and the audit never say two things of one file. broken: what the workbook rules found in it.
    end: when the person has waited long enough."""
    from engines.sheets import audit, shake
    errors: dict = {}
    found, note, follows = audit.points(str(p), broken, seconds=None if end is None else end - time.monotonic(), errors=errors)
    if shake.SHORT in note:
        out["unchecked"].append(LATE)
    found = [{**f, "level": f.get("level", "fault")} for f in found]
    found += _one_cause(found, follows, out, broken, errors)
    if note:                                          # our test stopped, the figures did not: "I could not recalculate the figures" was untrue
        out["fails"].append(_fail("logic:not_moved", note, "opinion"))
    if light:
        _not_ours(p, found, old, request, looked)
    else:
        from engines.forge.own_layout import theirs
        kept = theirs(p, sent)[1]
        for f in found:
            if _cell(f["where"]) in kept:              # in their own cells: told, not mended behind their back
                f["keep"] = f["before"] = True

    new = []
    for rule, fs in grouped([f for f in found if f["level"] == "fault" and not f.get("keep")]).items():
        fs.sort(key=lambda f: -(f.get("weight") or 0))
        for k, f in enumerate(fs[:3]):
            more = f" The same in {len(fs) - 3} more: {', '.join(x['where'] for x in fs[3:8])}." if k == 2 and len(fs) > 3 else ""
            new.append(entry(rule, {**f, "cells": f["cells"] + [c for x in fs[3:] for c in x["cells"]]} if more else f, f["message"] + more, len(fs) - 2 if more else 1))
    out["fails"] += new
    out["tell"] += [entry(rule, f, f["message"]) for rule, fs in grouped([f for f in found if f["level"] != "fault" or f.get("keep")]).items() for f in fs]
    _percents(p, new + out["tell"])


def grouped(fs: list) -> dict:
    """{rule: its findings}, the same thing said about several cells of one row as one."""
    kinds, rows = {}, {}
    for f in fs:
        sheet, _, at = f["where"].rpartition("!")
        rows.setdefault((f["rule"], sheet, re.sub(r"\D", "", at) if at.isalnum() else at, f["said"], f["why"], f["level"], bool(f.get("before"))), []).append(f)
    for (rule, *_), same in rows.items():
        same.sort(key=lambda f: -(f.get("weight") or 0))
        also = [x["where"].rpartition("!")[2] for x in same[1:9]]
        words = ", ".join(also) + (" and more" if len(same) > 9 else "")
        kinds.setdefault(rule, []).append({**same[0], "cells": [x["where"] for x in same], **({"also": also, "message": f"{same[0]['message']} The same in {words}."} if also else {})})
    return kinds


def entry(rule: str, f: dict, message: str, n: int = 1) -> dict:
    return {**_fail(f"logic:{rule}", f["message"], n=n), **{q: f[q] for q in _POINT if q in f}, "message": " ".join(message.split())[:600 + len(str((f.get("fix") or {}).get("formula") or ""))]}


def audited(root, changed_files) -> list[dict]:
    """The workbooks excel_audit read in this turn that nobody changed, with what it found: a reply to "what is wrong with this?" that names two faults of
    three left the third untold, because only files that were changed were looked at when the turn ended."""
    from meshpool_harness import checks as CK
    last = {}
    for r in CK._rows(CK.current()):
        if r.get("kind") == "fact" and r.get("label") == "audited":
            got = json.loads(r.get("subject") or "{}")
            last[got.get("path")] = got.get("findings") or []
    out = []
    for path, found in last.items():
        p, name = Path(path), Path(path).name
        if not p.is_file():
            continue                                       # a working file that is gone
        try:
            name = str(p.resolve().relative_to(Path(root).resolve()))
        except ValueError:
            pass                                           # a file outside the working folder
        if name in changed_files:
            continue
        tell = [entry(rule, f, f["message"]) for rule, fs in grouped(found).items() for f in fs]
        if tell:
            _percents(p, tell)
            out.append({"file": name, "at": str(p), "tool": "excel_audit", "fails": [], "tell": tell, "unchecked": [], "error": "", "light": False})
    return out


def _one_cause(found: list, follows: list, out: dict, broken: list = (), errors: dict | None = None) -> list:
    """A slip is one point: an error value or a balance that is off because of it, by the rules of the workbook, is not a second one. follows: what is
    gone once the known repairs are made (audit.follow). The rules tell every cell that shows an error. Where a circle, a repair or a function that is
    missing here accounts for some of them, the audit's own list takes their place (errors, returned), and it holds all the others."""
    rules, gone, errors, told = {f["rule"] for f in found if f["level"] == "fault"}, " ".join(follows), errors or {}, []
    if "balance that" in gone or "totals that have to be equal" in gone or "not_equal" in rules:
        out["fails"] = [x for x in out["fails"] if x["rule"] != "X3"]
    if "told" in errors and ("error value" in gone or rules & {"circular", "circle"} or errors["unknown"] or errors["bare"]) and any(x["rule"] == "X5" for x in out["fails"]):
        at = [(f.get("check"), {(f.get("sheet"), c) for c in f.get("cells") or [f.get("cell")]}, " ".join(str(f.get("message")).split())[:300]) for f in broken if f.get("rule") == "X5"]
        shows = {c for check, cells, _ in at if check == "error_value" for c in cells}
        said = {text for _, cells, text in at if cells <= shows}
        out["fails"] = [x for x in out["fails"] if not (x["rule"] == "X5" and x["message"] in said) and x["rule"] != "sheets:formula_error"]
        told = [{**f, "level": "fault"} for f in errors["told"]]
        out["unchecked"] += [f"formula values: the LibreOffice on this computer doesn't know {fs}" for fs in errors["unknown"]]
    if any(f["rule"] == "check_fails" for f in found) or "check that fails" in gone:
        out["fails"] = [x for x in out["fails"] if not (x["rule"] == "X12" and x.get("check") == "checks_failing") and x["rule"] != "sheets:check_not_tying"]
    hollow = {c for f in found if f["rule"].startswith("check_") for c in f.get("cells") or [f["where"]]}
    out["fails"] = [x for x in out["fails"] if not (x["rule"].startswith("sheets:") and (m := re.search(r"\(([^()]*![A-Z]+\d+)\)$", x["message"])) and m[1] in hollow)]
    return told


def _percents(p: Path, points: list) -> None:
    """Which of the results a finding moves are shown as a percentage in the workbook: 0.183 is 18.3% to the person ("pct")."""
    cells = {e["cell"] for x in points for e in x.get("effect") or [] if e.get("cell")}
    if not cells:
        return
    from openpyxl import load_workbook
    wb, pct = load_workbook(str(p), read_only=True), set()
    try:
        for c in cells:
            sheet, at = _cell(c)
            if sheet in wb.sheetnames and "%" in str(getattr(wb[sheet][at], "number_format", "") or ""):
                pct.add(c)
    finally:
        wb.close()
    for x in points:
        if mine := [e["cell"] for e in x.get("effect") or [] if e.get("cell") in pct]:
            x["pct"] = mine


# The workbook rules that speak of single cells: a typed number, a circle, a formula unlike its row, a typed result, a link to another workbook.
_CELL_RULES = ("X1", "X6", "X8", "X9", "X13")


def _and(also: list, word: str = " and ") -> str:
    """The other cells of a finding after the first one: ", C4 and D4"."""
    return "".join(f", {c}" for c in also[:-1]) + word + also[-1] if also else ""


def _question(rule: str, kind: str, cells: list, said: str = "", message: str = "", **more) -> dict:
    from meshpool_harness.filereply import odd
    said = said or odd({"rule": rule, "kind": kind})
    also = [_cell(c)[1] for c in cells[1:9] if _cell(c)[0] == _cell(cells[0])[0]]
    return {**_fail(rule, message or f"{cells[0]}{_and(also)}: {said}.", n=1), "level": "question", "kind": kind, "where": cells[0], "said": said, "cells": cells,
            **({"also": also} if also else {}), **more}


def _typed_over(x: dict, **more) -> dict:
    """A number typed between two formulas (own_layout.slips), as a question."""
    return _question("logic:typed", "typed over a formula", [x["where"]], x["message"].rpartition("': ")[2].rstrip(".") if "': " in x["message"] else "", x["message"], effect=None, **more)


def _circle_meant(p: Path) -> bool | None:
    """Iterative calculation is on, so a circle works out: True when the workbook also says so in words. None: it is off."""
    from openpyxl import load_workbook
    wb = load_workbook(str(p), read_only=True)
    try:
        if not getattr(wb.calculation, "iterate", False):
            return None
        return any(isinstance(v, str) and not v.startswith("=") and re.search(r"(?i)iterat|itérat|circular|circulaire|تكرار|دائري", v)
                   for ws in wb.worksheets for r in ws.iter_rows(values_only=True) for v in r)
    finally:
        wb.close()


def _cell_rules(p: Path, out: dict) -> None:
    """The workbook rules and the logic of the model (_logic) look at the same cells. What the logic says already is not said again; what only the
    rules see is a question of its own: a typed result, a link to another workbook, a formula unlike its row, a number typed between two formulas."""
    from engines.forge.own_layout import slips
    points = [x for x in out["fails"] + out["tell"] if x["rule"].startswith("logic:") and x.get("where")]
    named = {_cell(c) for x in points for c in x.get("cells") or [x["where"]]}
    of = lambda *words: any(w in f"{x['rule']} {x.get('kind')}".lower() for x in points for w in words)  # noqa: E731
    left, asks, typed, linked, circle = [], [], set(), False, []
    for x in out["fails"]:
        rule, check, cells = x["rule"], x.get("check"), [c for c in x.get("cells") or []]
        if rule == "X2" and any(y["rule"] == "logic:dead_input" and str(y.get("why")).startswith(x["message"].partition(":")[0] + " has ") for y in points):
            continue                                        # "the input is used by nothing, because Model!C2 has its figure typed in" says the same, with the input
        new = [c for c in cells if _cell(c) not in named]
        if rule not in _CELL_RULES:
            left.append(x)
        elif rule == "X1":                                  # typed inputs on a sheet of the model are how many work; between two formulas one is a slip
            typed |= {_cell(c) for c in new}
            left += [x] if new or not cells else []
        elif rule == "X8":
            if not cells:
                left.append(x)                              # a formula unlike its row is said by the reader (logic.odd_one), with the other formula, its effect and its repair
        elif rule == "X9" and check != "chart_literal":
            asks += [_question(rule, "output typed", new)] if new else [] if cells else [x]
        elif rule == "X13" and str(check).startswith("external"):
            if new and not of("another file", "other file", "link to", "external"):
                linked = True
                asks.append(_question(rule, "link to another file", new))
            elif not cells:
                left.append(x)
        elif rule == "X6" and check == "circular_reference" and (of("circular") or (meant := _circle_meant(p)) is not None):
            if not of("circular") and not meant:
                circle += [c for c in cells if c not in circle]
        else:
            left.append(x)
    asks += [_question("X6", "circular reference", circle)] if circle else []
    asks += [_typed_over(x) for x in (slips(p, typed) if typed else [])]
    out["fails"] = [x for x in left if not (x["rule"] == "X13" and (linked or of("another file", "other file", "link to")) and str(x.get("check")).startswith("external"))]
    out["tell"] += [x for x in asks if x.get("where")]
    out["fails"] += [x for x in asks if not x.get("where")]


def _cells_of_an_edit(p: Path, out: dict, broken: list, old: bytes | None, request: str, looked: dict) -> None:
    """The workbook rules that speak of single cells, on an edit too. How the person lays out a workbook is theirs: only a slip in a cell counts here."""
    from engines.forge.own_layout import raw_cells
    seen = {**out, "fails": [], "tell": list(out["tell"])}
    _forge({"failures": [f for f in broken if f.get("rule") in _CELL_RULES]}, seen)
    seen["fails"] += [x for x in out["fails"] if x["rule"].startswith("logic:")]
    _cell_rules(p, seen)
    new = [x for x in seen["tell"] if x not in out["tell"]] + [
        _question("X6", "circular reference", x["cells"], message=x["message"], level="fault") for x in seen["fails"] if x["rule"] == "X6" and x.get("cells") and x.get("check") == "circular_reference"]
    if not new:
        return
    had, now = _earlier(p, old, looked, raw_cells) if old else {}, raw_cells(p)
    for x in new:
        k = _cell(x["where"])
        if old is None:
            x["keep"] = x["unsure"] = True
        elif all(had.get(c) == now.get(c) for c in map(_cell, x["cells"])):
            x["keep"] = x["before"] = True
        elif _asked(now.get(k), x, request):
            x["keep"] = x["asked"] = True
        (out["fails"] if x["level"] == "fault" and not x.get("keep") else out["tell"]).append(x)


def _expert(p: Path, out: dict, own: Path | None, words: str, edit: bool = False, old: bytes | None = None) -> None:
    """What a senior reviewer would ask before signing: where the typed figures come from, the peers behind a multiple, the reason for an assumption
    changed after the build (engines/sheets/expert.py). The valuation engine asks the first two of its own workbooks itself, at the build."""
    import io

    from openpyxl import load_workbook

    from engines.sheets import expert, qa
    try:
        built = Path(str(p) + ".provenance.json").is_file()
        before = qa.unsourced(load_workbook(str(own)), any_colour=True, inputs=expert._INPUTS) if own and not (edit or built) else None
        found = expert.questions(str(p), str(words or "").split("\u200b")[0], before, edit=edit or built, was=load_workbook(io.BytesIO(old)) if old else None)
    except Exception as e:  # noqa: BLE001 - a question that can't be worked out is not asked; the other checks stand
        from meshpool_harness.core.swallowed import swallowed
        return swallowed(e, "office_finish.expert")
    new = [{**_fail(f["rule"], f["message"], n=1), **f, "said": f["about"][0]} for f in found if os.environ.get("MH_DOC_MD", "1") != "0" or f["asks"] != "source"]
    _percents(p, new)
    out["tell"] += new


# The items of the DCF rubric that set two figures of the file against each other. The others look for a word, a tab or a table and miss one that is
# called something else, or say how a DCF is best laid out: they stay in the log.
_DCF_ASKS = ("wacc_build", "terminal_reconcile", "terminal_growth", "one_date", "rf_consistent", "bridge_ties", "history_tie", "gap_explained", "stale_data")


def _dcf_asks(it: dict, out: dict) -> dict | None:
    """An item of the rubric as a question about its cell, or None. What the file lacks or could not be read has no cell of its own."""
    key, detail, where = it.get("key"), str(it.get("detail") or ""), str(it.get("where") or "")
    if it.get("status") != "fail" or key not in _DCF_ASKS or not re.search(r"![A-Z]{1,3}\d+$", where) or key == "wacc_build" and " lacks: " in detail:
        return None
    if key == "terminal_growth" and "is not below the" not in detail or key == "terminal_reconcile" and any(x["rule"] == "dcf:sanity" for x in out["fails"]):
        return None                                                      # no reason beside it: the question on sources; the two terminal values: sanity says so
    said = re.split(r":\s+(?=(?:tie|keep|reconcile|one dated|show|answer)\b)|\. (?=research )| (?=research the latest)", re.sub(r" \([^()]*![A-Z]+\d+\)", "", detail))[0]
    return _question(f"dcf:{key}", str(key), [where], said.rstrip(". "))


def _dcf_substance(p: Path, out: dict) -> None:
    """A DCF built by hand (no valuation-engine sidecar): the MD rubric's blocking items that say whether the valuation
    makes sense (sanity, the market gap, the WACC build, terminal values, the bridge, ...), as substance-stage fails.
    The Edita run's six review rounds asked for hardcodes, print layout and a cover; none for these. MH_GATE_DCF=0 off."""
    if os.environ.get("MH_GATE_DCF", "1") == "0" or Path(str(p) + ".provenance.json").is_file():
        return
    try:
        from engines.valuation import dcf_md
        from meshpool_harness.agent.review_loop import stage_of
        if not dcf_md.is_dcf(str(p)):
            return
        for it in dcf_md.grade(str(p)).get("items") or []:
            rule = f"dcf:{it.get('key')}"
            if ask := _dcf_asks(it, out):
                out["tell"].append(ask)
            elif it.get("status") == "fail" and it.get("severity") == "blocking" \
                    and stage_of(rule) in ("substance", "integrity"):
                where = f" ({it['where']})" if it.get("where") else ""
                out["fails"].append(_fail(rule, f"{str(it.get('key')).replace('_', ' ')}: {it.get('detail')}{where}"))
    except Exception as e:  # noqa: BLE001 - the rubric is extra; the other checks stand
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "office_finish.dcf_substance")


def _words(scope: str, request: str) -> str:
    """The person's recent messages with the files they attached, as the chat wrote them for the office tools (harnesses/acp.py asked_file)."""
    try:
        from meshpool_harness.harnesses.acp import asked_file
        got = asked_file(scope).read_text(encoding="utf-8") if scope else ""
    except Exception:  # noqa: BLE001 - no such chat: this turn's words
        got = ""
    return got or str(request or "")


# What the workbook rules prove. The others say how a model is best laid out (a colour for inputs, a Source column, frozen
# panes, a checks tab), and a sound one-page budget was sent back for each of them. None: every check of the rule.
_PROVED_X = {"X0": None, "X3": ("bs_imbalance",), "X4": ("tieout_nonzero",), "X5": None, "X6": ("circular_reference",),
             "X7": ("recompute_mismatch",), "X12": ("master_flag_wrong", "checks_failing", "check_refs_empty")}
_GUESSED = ("sheets:hardcoded_number", "sheets:check_refs_own_sheet", "sheets:missing_sheets", "sheets:no_formulas", "asked:section", "logic:not_moved")
_PROVED_DCF = ("dcf:units", "dcf:sanity", "dcf:errors")


# a page with words over each other or a cell with an error value: never sent out on one try
_BROKEN = ("P1", "X5", "sheets:error_literal", "sheets:formula_error", "sheets:formula_no_value")


def level(x: dict) -> str:
    """"fault": wrong in the file whoever reads it: it does not open, a formula gives an error, a total or a balance is off, words lie
    over each other, a limit the person set is broken. "question": unusual, or right only if the person means it so: they are told. "style": how a
    file is best laid out (agent/app_notes.py). A finding of the workbook's logic brings its own."""
    if x.get("level"):
        return x["level"]
    rule, check = x["rule"], x.get("check")
    if rule in ONLY_TOLD:
        return "question"
    if rule[0] == "P" and rule[1:].isdigit():
        from engines.forge import own_layout as OWN
        return "fault" if OWN.wrong(x) else "style"
    if rule == "X13" and str(check).startswith("external"):
        return "question"
    if rule[0] == "X" and rule[1:].isdigit():
        return "fault" if rule in _PROVED_X and (_PROVED_X[rule] is None or check in _PROVED_X[rule]) else "style"
    return "fault" if rule not in _GUESSED and (not rule.startswith("dcf:") or rule in _PROVED_DCF) else "style"


def proved(x: dict) -> bool:
    return level(x) == "fault"


def review(root, since: float, render: bool | None = None, request: str = "", before: set | None = None,
           scope: str = "", words: str = "", sent=(), was=None, read=None, looked: dict | None = None) -> dict:
    """{"at", "files": [check_file...]} for the office files changed since `since`. A deck the slides engine built in
    this turn is checked and reported, never sent back (engine_built: its own review rounds just ran on it)."""
    from engines.forge.own_layout import named_in
    from meshpool_harness.one_review import is_change
    rels = changed(root, since)
    words = words or _words(scope, request)
    files = [check_file(root, rel, render, light=not full_check(request, rel, before), request=request,
                        new=not is_change(request, before is not None and rel in before), sent=sent or named_in(words), was=was,
                        there=None if before is None else rel in before, read=read, words=words, looked=looked) for rel in rels]
    for f in files:                                    # its length against the message and the brief attached to it
        try:
            from engines.review.asks import too_long
            long_ = too_long(Path(root) / f["file"], words, root)
        except Exception:  # noqa: BLE001 - the other checks stand
            long_ = None
        if long_:
            f["fails"].append(_fail(long_["rule"], long_["message"], n=long_["n"]))
    if len(rels) > 1:                                  # a part the request lists may be in the other file
        for f in files:
            f["fails"] = [x for x in f["fails"] if x["rule"] != "asked:section"]
    for f in files:
        if str(f["file"]).lower().endswith(".pptx") and _engine_built(root, f["file"], scope, since):
            f["engine_built"] = True
        elif str(f["file"]).lower().endswith((".xlsx", ".xlsm")) and _dcf_built(root, f["file"], since):
            f["engine_built"] = True
    for f in files:                                    # style is kept in qa.json and the turn's log only; what the person is told is in f["tell"] (and ONLY_TOLD)
        for x in f["fails"]:
            x["level"] = level(x)
        f["opinions"] = [x for x in f["fails"] if not proved(x)]
        f["fails"] = [x for x in f["fails"] if proved(x)]
    return {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "files": files}


def _dcf_built(root, rel: str, since: float) -> bool:
    """A DCF workbook the valuation engine (dcf_from_scanned) built this turn: its release gate and MD rubric already
    ran on it and its not-ready points are on its Cover and in the reply. Sent back again, the agent rebuilt it round
    after round chasing points the inputs could not clear (live Apple run: 7 builds, 11 minutes)."""
    try:
        side = Path(root) / (str(rel) + ".provenance.json")
        return side.is_file() and side.stat().st_mtime >= float(since or 0) - 1.0
    except OSError:
        return False


def _engine_built(root, rel: str, scope: str, since: float) -> bool:
    try:
        from meshpool_harness.agent.office_jobs import engine_built_since
        return engine_built_since(Path(root) / rel, scope or os.environ.get("MH_CHAT_ID", ""), since)
    except Exception:  # noqa: BLE001 - unknown: the file is the author's to fix, as before
        return False


_MEANING = ("logic:", "asked:")


def ours(f: dict, x: dict) -> bool:
    """A finding the author of the file can put right. "renderer" is words over words, cut off or too pale: in a deck the
    slides engine drew that is the engine's own to mend; one the model wrote itself has nobody else, and these were
    dropped without a word (26 Dec 2026)."""
    return x["scope"] == "content" or x["scope"] == "renderer" and str(f["file"]).lower().endswith(".pptx") and not f.get("engine_built")


def fixable(report: dict, all_files: bool = False) -> list[dict]:
    """[(file, failures the author can fix)] that still fail. For a file an engine built this turn: what it says (the logic of the model,
    what the person asked for), not how it is laid out, unless all_files (the answer's note still reports that)."""
    out = []
    for f in report.get("files") or []:
        bad = [x for x in f["fails"] if ours(f, x)]
        if f.get("engine_built") and not all_files:      # its look is the engine's; what it says is the author's, whoever built it
            bad = [x for x in bad if x["rule"].startswith(_MEANING)]
        if bad:
            out.append({"file": f["file"], "tool": f["tool"], "fails": bad})
    return out


def stage_of(fail: dict) -> str:
    from meshpool_harness.agent.review_loop import stage_of as _stage
    if str(fail.get("rule", "")).startswith("logic:"):
        return "integrity"
    return _stage(fail.get("rule", ""), fail.get("message", ""),
                  "substance" if str(fail.get("rule", "")).startswith("asked:") else "hygiene")


def by_stage(report: dict) -> dict:
    """{stage: ["file: [rule] message", ...]} of the fixable fails, in review order (agent/review_loop.STAGES)."""
    from meshpool_harness.agent.review_loop import STAGES
    out: dict = {s: [] for s in STAGES}
    for f in fixable(report):
        for x in f["fails"]:
            out[stage_of(x)].append(f"{f['file']}: [{x['rule']}] {x['message']}")
    return {s: v for s, v in out.items() if v}


def fix_message(report: dict) -> str:
    """The fix instructions for the agent ("" when nothing it can fix fails): every finding, in review order. No rule codes
    and no word on a check to run or report: meshpool checks again by itself, and a model told of a check tells the
    person of it (11 of 12 finished live runs, Dec 2026)."""
    from meshpool_harness.agent.review_loop import STAGES
    todo = fixable(report)
    if not todo:
        return ""
    lines = ["[meshpool] Before you finish: these points in the office files you wrote or changed in this turn are not "
             "right yet. Fix each one in the file and save it under the same name. The most important come first. Change "
             "nothing else. For a deck "
             "the slides engine built in this chat, use revise_slides; "
             "for a workbook or deck it built, call the engine again with the fix in the request."]
    for f in todo:
        lines.append(f"{f['file']}:")
        fails = sorted(f["fails"], key=lambda x: (STAGES.index(stage_of(x)), -(x.get("weight") or 0)))
        lines += [f"- {_line(x)}" for x in fails[:PER_FILE]]
        if len(fails) > PER_FILE:
            lines.append(f"- and {len(fails) - PER_FILE} more")
    return "\n".join(lines + [REPLY_AGAIN])


def _line(x: dict) -> str:
    """A finding for the agent: what is wrong, the repair, and what that does to the results."""
    from meshpool_harness.filereply import effect
    out, fix = plain(x["message"], x["rule"]), x.get("fix") or {}
    if x.get("asks"):
        moves = effect(x)
        one = f"With {x['then']:g} instead of {x['now']:g} in {x['where']}, {moves}" if moves and x.get("then") is not None else ""
        return f"{out.rstrip('.')}." + (f" {one}." if one else "")
    if x.get("level") == "question":                # the cell and what is unusual: no repair and no other figure, nothing proves one
        return out
    put, moves = fix.get("formula") or fix.get("value"), effect(x)
    if put is not None:
        put = int(put) if isinstance(put, float) and put.is_integer() and abs(put) < 1e15 else put
        out += f" Repair: {put} in {fix.get('cell') or x['where']}."
    if moves:
        out += f" With that, {moves}." if put is not None else f" Put right, {moves}."
        out += f" {str(x['effect_why']).rstrip('.')}." if x.get("effect_why") else ""
    elif x.get("effect") is not None:
        out += " It changes none of the main results today."
    elif "effect" in x and x.get("amount") is None:
        out += f" What it changes in the results could not be worked out{': ' + str(x['effect_why']).rstrip('.') if x.get('effect_why') else ''}."
    return out


def tell_message(report: dict, reply: str | None) -> str:
    """The cells the person has to hear of and the reply doesn't speak of yet, the costliest three: questions, and what stands wrong in their own
    cells. A bank compares its copy cell by cell, so nothing there is changed unasked (26 Dec 2026). reply None: not known, nothing is asked;
    answer_note (a fault) and the line of checks (a question) say it in every case, and alone what follows from something they asked for."""
    from meshpool_harness.filereply import IN_FULL, first, told
    tell = sorted((x for f in report.get("files") or [] for x in f.get("tell") or [] if not x.get("heard") and not x.get("asked")), key=first)[:IN_FULL]
    left = [] if reply is None else [x for x in tell if not told(x, reply)]
    theirs = [x for x in left if x.get("level") != "question" and x.get("keep") and not x.get("unsure")]      # unsure: whether it stood there before this turn isn't known
    odd = [x for x in left if x.get("level") == "question"]
    ask = [x for x in left if x not in theirs and x not in odd]              # a proven fault of an unknown age
    out = ""
    if theirs:
        out += ("\nThis stands in the person's own file, and your answer doesn't name it. Leave it as it is in the file. If it is a mistake, say so in your "
                "answer: the cell, what it should be, and what that changes in the result.\n" + "\n".join(f"- {_line(x)}" for x in theirs))
    if ask:
        out += ("\nYour answer doesn't name this. If it is a slip of yours, put it right. If not, leave it and ask the person in your answer: the cell, what is odd, "
                "and what it changes in the result.\n" + "\n".join(f"- {_line(x)}" for x in ask))
    if odd:
        out += ("\nThis is only unusual in the file, and it may well be right. Settle each point yourself from the material: what the person wrote, the files they sent, the "
                "notes in the workbook. Leave it as it is in the file, unless you wrote it yourself and see that it is a slip; never change it to make this note go away. "
                "What the material doesn't settle and matters to the person, put to them in your answer: one short sentence in your own words, with the cell or its "
                "row. Leave out what doesn't matter to them."
                + (" Where a figure has no source and the material gives one, write it in.\n" if any(x.get("asks") == "source" for x in odd) else "\n") + "\n".join(f"- {_line(x)}" for x in odd))
    return out


def score(f: dict) -> tuple:
    """How much of a checked file fails: the serious findings, all findings, and in how many places. Lower is better."""
    if f.get("error"):
        return (99, 99, 99)
    bad = [x for x in f["fails"] if ours(f, x)]        # what a repair is asked for is what it is measured by
    return (sum(stage_of(x) in ("substance", "integrity") for x in bad), len(bad), sum(x.get("n", 1) for x in bad))


def said(f: dict) -> list[str]:
    """What the checks say of a file, for one_review.Kept: is a finding after a repair a new one, or one that stood
    behind the one that is gone?"""
    return [x["message"] for x in f["fails"] if ours(f, x)]


# What the person reads after a repair is the whole answer again, not an account of the repair (real runs, 23 Dec 2026: "Fixed
# the internal paragraph-border ordering" took the place of "replace the bracketed placeholders before sending").
REPLY_AGAIN = ("Then write your whole answer again, as the first one the person reads, in their language: what the file is, what in "
               "it they should know, and what they must fill in or decide. They do not know about this note or the repair: leave "
               "both out. A point you could not put right is said only when they need it before they use "
               "the file, in their own words (\"the delivery address is still missing\").")


def plain(line: str, rule: str = "") -> str:
    _engines()
    from engines.forge.findings import plain as _plain
    return _plain(line, rule)


def points_of(f: dict) -> list[dict]:
    """The cells of a workbook the person hears of: the faults that are left, the questions, and what was wrong in their own cells."""
    return [x for x in f["fails"] if x["rule"].startswith("logic:") and x.get("where") and ours(f, x)] + [x for x in f.get("tell") or [] if not x.get("heard")]


def _there(report: dict) -> list[dict]:
    """The files that exist when the answer goes out: a working file that was checked and is gone by then is nobody's concern (31 Dec 2026: its
    fault stood under an answer about another file)."""
    root = report.get("root")
    return [f for f in report.get("files") or [] if not root or Path(f.get("at") or Path(root) / f["file"]).is_file()]


def to_confirm(report: dict, lang: str = "en", said: str = "") -> tuple[list, list]:
    """The questions the answer `said` leaves out go to the line of checks under it, in the person's language (checks.unusual). Returns
    filereply.questions: what stands there, and what the person has then heard. The last call counts."""
    from meshpool_harness import checks as CK
    from meshpool_harness.filereply import questions
    CK.gone({Path(f["file"]).name for f in _there(report)})
    got = questions([(f["file"], points_of(f)) for f in _there(report)], lang, said)
    CK.unusual(got[0])
    return got


def answer_note(report: dict, lang: str = "en", said: str = "") -> str:
    """What the person is told at the end of the answer: a real problem left in a file, or figures that could not be
    recalculated, the cells of a workbook that are still wrong, in one plain sentence each and in their language ("" for none).
    Small points, and every detail, are under "Checked" in the turn's footer (to_footer), and so are questions (to_confirm).
    said: the reply, so nothing is said twice."""
    from meshpool_harness.filereply import problems
    return problems({"files": [dict(f, points=points_of(f), fails=[dict(x, scope="content") for x in [x for x in f["fails"] if ours(f, x)] + [o for o in f.get("opinions") or [] if o["rule"] in ONLY_TOLD]]) for f in _there(report)]},
                    lang, said)


def to_footer(report: dict) -> None:
    """What is left, by its words, under "Checked" in the footer. The deck and workbook rules book their own results when they
    run (checks.rules_ran); this adds the points only this gate finds: the document's, the sources, the valuation's, a file
    that does not open (the light look at an edit books nothing: "all good" stood under a broken deck). A point the answer above
    has in full is counted and not said again. A fault of an earlier turn that is still there is named. A question is no point that failed: it
    stands apart (to_confirm)."""
    from meshpool_harness import checks as CK
    if (part := any(set(_IN_PART) & set(f.get("unchecked") or []) for f in _there(report))) or CK.in_part(CK.current()):
        CK.fact("in_part", part)
    for f in _there(report):
        left = [plain(x["message"], x["rule"]) for x in f["fails"] if not (x["rule"][0] in "XP" and x["rule"][1:].isdigit()) and x not in points_of(f)]
        open_ = [x for x in points_of(f) + [x for x in f.get("tell") or [] if x.get("heard")] if x.get("level") != "question"]
        left += [_line(x) for x in sorted(open_, key=lambda x: -(x.get("weight") or 0)) if not x.get("in_answer")]
        if left or open_:
            name = Path(f["file"]).name
            CK.failed("file_points", "points in the file", max(len(left), len(open_)), name)
            if left:
                CK._detail("file_points", name, [f"{name}: {x}" for x in left[:40]])
        if f.get("error") or any(str(u).startswith(_AGREE) for u in f.get("unchecked") or []):
            CK.not_checked("file_points", "some points", "", Path(f["file"]).name)     # what went wrong in the check is in qa.json


def _told_keys(name: str, x: dict) -> list[str]:
    """What the person has heard with this point. A question about several figures is open again only when a new figure joins them."""
    return [f"{name} | {x['rule']} | {v}" for v in x["about"]] if x.get("about") else [" | ".join(str(v) for v in (name, x["rule"], x.get("where"), x.get("said")))]


def _told_before(session_dir) -> set:
    """What the person was told of in earlier turns of this chat. The same question under every later answer is nagging."""
    try:
        gate = json.loads((Path(session_dir) / "qa.json").read_text(encoding="utf-8")).get("office_gate") if session_dir else {}
        return set((gate or {}).get("told") or [])
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def record(session_dir, report: dict, rounds: int) -> dict:
    """Put the gate's result under "office_gate" in <session_dir>/qa.json. Returns what was written for the gate."""
    gate = {"at": report.get("at"), "rounds": rounds, "told": sorted(_told_before(session_dir) | set(report.get("told") or [])),
            "files": [{"file": f["file"], "tool": f["tool"], "fails": f["fails"], "tell": f.get("tell") or [], "opinions": f.get("opinions") or [], "unchecked": f["unchecked"],
                       **({"error": f["error"]} if f["error"] else {})} for f in report.get("files") or []],
            "still_failing": sum(len(f["fails"]) for f in fixable(report, all_files=True)),
            "passed": not fixable(report) and not any(f["unchecked"] or f["error"] for f in report.get("files") or [])}
    try:
        d = Path(session_dir)
        d.mkdir(parents=True, exist_ok=True)
        qa = d / "qa.json"
        try:
            data = json.loads(qa.read_text(encoding="utf-8")) if qa.is_file() else {}
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        data["office_gate"] = gate
        qa.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass
    return gate


class Gate:
    """One turn's gate. step() after each finished reply: a fix message to send back (then the agent works and
    replies again), or "" when the turn may end; note is then what to add to the answer. What the free checks found goes
    back once, and a second time only for a page or a cell that is still broken."""

    def __init__(self, root, since: float, session_dir=None, render: bool | None = None, request: str = "",
                 before: set | None = None, scope: str = "", allow=None,
                 told=lambda name: False, own=None, words: str = "", sent=(), was=None, printed=None, read=None, made=None):
        self.printed = printed or {}       # the figures the app read from the pictures of this chat (photo_figures.seen)
        self.was = was                     # was(path) -> what the file held before this turn (checkpoints.was)
        self.made = made                   # made(path) -> the sheets of a workbook this turn made (xl_origin.Made); None: every sheet is its work
        self.sent = sent                   # the files the person sent in this chat
        self.words = str(words or "")      # the person's recent messages, with the files they attached
        self.root, self.since, self.session_dir, self.render = Path(root), float(since or 0), session_dir, render
        self.request, self.before, self.scope = str(request or ""), before, str(scope or "")
        self.allow = allow       # allow(stage, lines, by_stage) -> bool: the agent's review order and polish budget
        self.told = told         # told(name) -> bool: the document tool sent this file's text back already in this turn
        self.own = own           # the chat's checkpoints.own_write: a version put back is this turn's work, for Undo
        self.read = read         # ask(system, user, max_tokens) -> str: optional whole-deck contradiction reading
        self._reader = _GateReader(read) if read is not None else None
        from meshpool_harness.filereply import language
        self.lang = language(self.request)
        self._looked: dict = {}  # what the looks of this turn found (check_file)
        self.rounds = 0
        self.told_before = _told_before(session_dir)
        self.replies: list = []  # the answers that were sent back, from draft()
        self.report: dict | None = None
        self.checked = False     # the free checks had their round
        self.again = True        # a page that is still broken after it goes back once more
        self.keep = None         # the files before the repair that is being made (one_review.Kept)
        self.done = False
        self._note = ""
        self.asks: list = []     # the questions the answer leaves out, for the line of checks (to_confirm)

    @property
    def note(self) -> str:
        """What is added to the answer. A turn can end while a repair is under way (the time limit, too many messages sent back, a build that
        stands still): the files are then looked at as they are now, or what was sent back would reach nobody."""
        if not self.done and self.rounds:
            self.done = True
            try:
                self.settle()
                self.close()
                to_footer(self.report)
            except Exception as e:  # noqa: BLE001 - the answer stands without the note
                from meshpool_harness.agent.core import Interrupted
                from meshpool_harness.core.swallowed import swallowed
                if isinstance(e, Interrupted):
                    raise
                swallowed(e, "office_finish.note")
        return self._note

    @note.setter
    def note(self, text: str) -> None:
        self._note = text

    def _mend(self) -> None:
        """What needs no judgement is put right here, not sent back to the model (ooxml_check.mend)."""
        import contextlib
        _engines()
        from engines.forge.ooxml_check import mend
        from meshpool_harness.xl_values import _open_elsewhere
        for rel in changed(self.root, self.since):
            p = self.root / rel
            if p.suffix.lower() in (".pptx", ".xlsx") and not _open_elsewhere(p):
                try:
                    with (self.own or (lambda _p: contextlib.nullcontext()))([p]):
                        mend(p, *([lambda p=p: self.made(p)] if self.made is not None else []))
                except Exception as e:  # noqa: BLE001 - a file that cannot be mended is reported by the check
                    from meshpool_harness.core.swallowed import swallowed
                    swallowed(e, "office_finish.mend")

    def _look(self) -> dict:
        self._mend()
        report = review(self.root, self.since, self.render, self.request, self.before, self.scope, self.words, self.sent, self.was,
                        read=self._reader, looked=self._looked)
        for f in report["files"]:
            for x in f.get("tell") or []:
                if self.told_before.issuperset(_told_keys(f["file"], x)):
                    x["heard"] = True
        return report

    def close(self, reply: str | None = None) -> None:
        """The turn ends: what is added to the answer, and the record. reply: the last answer; the person may get the words of an earlier one with
        it (filereply.settle), so the note is held against what they get."""
        report = self.report if self.report is not None else {}
        report["root"] = str(self.root)
        try:
            report["files"] = [*(report.get("files") or []), *audited(self.root, {f["file"] for f in report.get("files") or []})]
        except Exception as e:  # noqa: BLE001 - the files that were changed are told of all the same
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "office_finish.audited")
        said = reply or ""
        if said and self.replies and any(points_of(f) for f in report["files"]):
            said = closing(said, self.replies, self.root, self.since, self.request, undone=report.get("kept") or ())
        self._note = answer_note(report, self.lang, said)
        from meshpool_harness.filereply import points
        self.asks, asked = to_confirm(report, self.lang, said)
        heard = [id(x) for x in points([(f["file"], points_of(f)) for f in _there(report)], self.lang, said)[1] + asked]
        for f in report.get("files") or []:
            for x in points_of(f):
                x["in_answer"] = id(x) in heard
        report["told"] = [k for f in report.get("files") or [] for x in f.get("tell") or [] if id(x) in heard for k in _told_keys(f["file"], x)]
        if self.session_dir and self.report:
            record(self.session_dir, self.report, self.rounds)

    def hold(self, must: list, asked: str) -> None:
        """Keep the files as they are now: a repair starts, asked for in the message `asked`, by the checks for the files
        of `must`."""
        from meshpool_harness.one_review import Kept
        now = {str(self.root / f["file"]): f for f in self.report["files"]}
        # A workbook only must not get worse: with a finding the writer rightly leaves alone, the number stays the same, and a real repair beside it was
        # thrown away with the answer that spoke of it (31 Dec 2026).
        self.keep = Kept(now, lambda p: score(now[str(p)]), [self.root / m for m in must if not m.lower().endswith((".xlsx", ".xlsm"))], self.own,
                         said=lambda p: said(now[str(p)]), asked=asked, request=self.request)

    def _working(self, was: dict, reply: str | None) -> list:
        """The files of `was` that the turn made and took away again, beside one that is there, and that no answer names: working files, not put back."""
        said = " ".join([reply or "", *(text for text, _ in self.replies)])
        if not reply or self.before is None or not any(p.is_file() for p in was):
            return []
        return [p for p in was if not p.is_file() and p.relative_to(self.root).as_posix() not in self.before and p.name not in said]

    def settle(self, reply: str | None = None) -> list:
        """After a repair: check again, and put back each file it did not make better. Returns the files put back."""
        keep, self.keep = self.keep, None
        for p in self._working(keep.was, reply) if keep else []:
            del keep.was[p]
        old = {f["file"] for f in (self.report or {}).get("files") or []}
        same = {str(p) for p, was in (keep.was if keep else {}).items() if p.is_file() and p.read_bytes() == was[0]}
        kept = list((self.report or {}).get("kept") or [])
        self.report = self._look()
        if keep is None:
            return []
        by = {str(self.root / f["file"]): f for f in self.report["files"]}
        none = {"fails": []}
        back = keep.settle(lambda p: score(by.get(str(p), none)), any(f["file"] not in old for f in self.report["files"]),
                           said=lambda p: said(by.get(str(p), none)))
        if back:
            self.report = self._look()
        # put back now, or earlier and still so: a later repair that was kept makes the earlier note untrue
        self.report["kept"] = [k for k in kept if k not in {str(p) for p in back} and k in same] + [str(p) for p in back]
        return back

    def step(self, reply: str | None = None) -> str:
        msg = self._step(reply)
        if msg and reply:
            self.replies.append(draft(reply, self.root, self.since))
        return msg

    def _step(self, reply: str | None) -> str:
        if self.done:
            return ""
        self.settle(reply)
        if not self.report["files"]:
            self.done = True
            self.close(reply)
            to_footer(self.report)
            return ""
        if not self.checked:
            self.checked = True
            ask = {"files": [dict(f, fails=[x for x in f["fails"] if not x["rule"].startswith(("md:W", "asked:"))])
                             if self.told(Path(f["file"]).name) else f for f in self.report["files"]]}
            from meshpool_harness.photo_figures import look_again
            tell = tell_message(self.report, reply) + look_again(self.report, self.root, self.printed)
            stages = by_stage(ask)
            first = next(iter(stages), "")              # by_stage keeps review order: the earliest failing stage
            if first and (self.allow is None or self.allow(first, [x for v in stages.values() for x in v], stages)):
                msg = fix_message(ask).replace("\n" + REPLY_AGAIN, tell + "\n" + REPLY_AGAIN)
                self.hold([f["file"] for f in fixable(ask)], msg)
                self.rounds += 1
                return msg
            if self.allow is not None and not first:
                self.allow("substance", [], by_stage(self.report))     # nothing to send
            if tell:
                msg = "[meshpool] Before you finish." + tell + "\n" + REPLY_AGAIN
                self.hold([], msg)
                self.rounds += 1
                return msg
        else:
            if self.allow is not None:
                self.allow("substance", [], by_stage(self.report))    # what still fails is known to the agent
            left = {"files": [dict(f, fails=[x for x in f["fails"] if x["rule"] in _BROKEN]) for f in self.report["files"]]}
            if self.again and fixable(left):
                self.again = False
                msg = fix_message(left).replace("are not right yet.", "are still not right after your last change.", 1)
                self.hold([f["file"] for f in fixable(left)], msg)
                self.rounds += 1
                return msg
        self.done = True
        self.close(reply)
        to_footer(self.report)
        return ""


def run(root, since: float, ask, session_dir=None, render: bool | None = None, stopped=lambda: False,
        request: str = "", before: set | None = None, scope: str = "", undone: list | None = None, read=None) -> str:
    """The whole gate for a harness that sends a message and waits for the agent's reply: ask(message) sends the fix
    instructions and returns when the agent's turn on them is over. Returns the note for the answer. scope: the chat id
    the harness gave its office server (MH_CHAT_ID is set only in that child's env, so without it a deck the engine
    built this turn was sent back and the model fought the revise guard; 0.0.36 gate: a minute of refused fixes).
    undone gets the files whose last repair was put back, for closing()."""
    if not enabled():
        return ""
    g = Gate(root, since, session_dir, render, request, before, scope=scope, read=read)
    clock = end_time.Clock(stopped)
    here = end_time.NOW.set(clock)
    try:
        while True:
            clock.begin([g.root / rel for rel in changed(root, since)])
            msg = g.step()
            if not msg or stopped():
                break
            ask(msg)
            if stopped():
                break
        if not g.done:                  # stopped mid-way: a half-made repair is not kept, what is known is recorded
            g.done = True
            if g.keep is not None:
                g.settle()
            g.close()
    finally:
        end_time.NOW.reset(here)        # its Stop is not the next check's
    if undone is not None:
        undone += (g.report or {}).get("kept") or []
    note = Note(g.note)
    note.report, note.lang = g.report or {}, g.lang
    return note


class Note(str):
    """The note of run(). The reply was not known there: closing() holds it against the answer, so that nothing is said twice."""
    report: dict = {}
    lang = "en"


def draft(text: str, root, since: float) -> tuple:
    """A finished answer that is sent back, with what the files say at that moment (filereply.settle)."""
    from meshpool_harness.filereply import file_facts
    return text, file_facts(root, changed(root, since))


def closing(final: str, drafts: list, root, since: float, request: str, note: str = "", undone=()) -> str:
    """The answer of an outside harness's turn as the person gets it: the same step meshpool's own agent takes in
    review_loop._review_closing. drafts: the earlier replies, from draft(). note and undone: run()'s."""
    from meshpool_harness.filereply import file_facts, settle
    try:
        files = changed(root, since) if enabled() else []
        out = settle(final, drafts, files, str(root), request, now=file_facts(root, files) if drafts else None, undone=bool(undone))
        if isinstance(note, Note):
            to_confirm(note.report, note.lang, out)
            note = answer_note(note.report, note.lang, out)
        return (out.rstrip() + "\n\n" + note).strip() if note and note not in out else out
    except Exception as e:  # noqa: BLE001 - the answer stands as written
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "office_finish.closing")
        return final
