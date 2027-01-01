"""The office finish gate: at the end of a turn, every Word, Excel and PowerPoint file written or changed in that turn
is checked with meshpool's own validators, whatever harness did the work (meshpool's agent in agent/core.py, the ACP
harnesses and Pi in harnesses/).

- .pptx: the deck rules (forge validate_pptx, as check_deck runs them, with the engine-signed brief and sources)
- .xlsx/.xlsm: the workbook rules (forge validate_xlsx, as check_workbook runs them) and, for a financial model, the
  sheets engine's own checks (engines/sheets/qa.check)
- .docx: opens without a repair prompt (forge ooxml_check, as check_document runs it), then the MD's document gate
  (engines/review/doc_md.py: answer first, sourced figures, totals, no placeholders; MH_DOC_MD=0 off)

- a new file of any kind: names, dates, amounts, parts and language against the request (engines/review/asked_for.py)

What is proved wrong (proved() below) goes back to the agent once, all of it in one message in review order: substance,
integrity, hygiene, presentation (agent/review_loop.stage_of); a page or a cell that is still broken, once more. When the
repair does not make a file better, the version before it is put back (one_review.Kept). Opinions, such as how a model is
best laid out or that an input has no Source, are sent to nobody: they stand in the session's qa.json. No second model reads
the file. What still fails after that is in qa.json too and stands under "Checked" in the footer; only a real problem for
the person (a wrong total, a file that may not open, figures that could not be recalculated) is added to the answer, in
their words and language (filereply.problems).

MH_OFFICE_FINISH_GATE=0 turns it off (the test suite does, as for the grader; tests/test_office_finish_gate.py covers
it). MH_OFFICE_GATE_RENDER=0 leaves out the deck render (it goes through the shared LibreOffice and the convert cache)."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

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
    """The office files under root written or changed since `since` (project-relative, newest first)."""
    from meshpool_harness.agent.goal import office_files
    return [r for r in office_files(root, since, limit) if r.lower().endswith(OFFICE)]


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


def _light(p: Path, ext: str, out: dict) -> None:
    """Breakage only: the file opens without a repair prompt; a workbook recalculates without error values."""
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
    if light and p.suffix.lower() == ".docx":
        out["fails"] += [_fail(x["rule"], x["message"], n=x["n"]) for x in asked_for.table_totals(str(p))]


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
        import hashlib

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


def check_file(root, rel: str, render: bool | None = None, light: bool = False, request: str = "",
               new: bool = False, sent=(), was=None, there: bool = False, read=None) -> dict:
    """{"file", "tool", "fails": [{"rule", "message", "scope"}], "unchecked": [str], "error": str, "light": bool} for one
    file. light: an edit or derivation, checked for breakage only (full_check). new: made in this turn on this request."""
    _engines()
    p = Path(root) / rel
    ext = p.suffix.lower()
    out = {"file": rel, "tool": TOOL.get(ext, ""), "fails": [], "unchecked": [], "error": "", "light": light}
    if render is None:
        render = os.environ.get("MH_OFFICE_GATE_RENDER", "1") != "0"
    try:
        if light:
            _light(p, ext, out)
            if ext == ".pptx" and not out["fails"]:
                _broken_pages(p, out, bool(render), sent, was, there)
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
            from engines.forge.plain_budget import wants_sources
            from engines.forge.validate_xlsx import is_model, validate
            from engines.forge.own_layout import base_of, leave_out
            res = validate(str(p), recompute=_sidecar(p, "recompute"))
            leave_out(p, res, sent, validate)
            _forge(res, out)
            from openpyxl import load_workbook
            wb = load_workbook(str(p), read_only=True)
            try:
                model, sourced = is_model(wb.sheetnames), wants_sources(wb)
            finally:
                wb.close()
            # (by any harness; a list of guests or hours needs none)
            if sourced and os.environ.get("MH_DOC_MD", "1") != "0":
                from engines.sheets import qa as _qa
                gaps = _qa.missing_sources(str(p))
                own = base_of(p, sent) if gaps else None
                gaps = [g for g in gaps if g not in _qa.missing_sources(str(own))] if own else gaps      # their layout has no Source column
                if gaps:
                    out["fails"].append(_fail("md:source_missing", f"{len(gaps)} typed input(s) have no Source, for example "
                                              f"{'; '.join(gaps[:3])}. Add a Source column (name, date) or mark each as an assumption.", n=len(gaps)))
            if model:
                from engines.sheets import qa
                r = qa.check(str(p), allow_hardcoded=True, truth=False)      # validate() above has said both already
                said = [x["message"] for x in out["fails"] if x["rule"] == "X5"]      # "Model!B5:C5: 2 cell(s) evaluate to #DIV/0!"
                for i in r.get("issues") or []:
                    if i.get("check") == "recalc_failed":
                        out["unchecked"].append(str(i.get("detail")))
                        continue
                    if i.get("check") == "formula_error" and any(
                            m.startswith(str(i.get("cell")).rpartition("!")[0] + "!") and str(i.get("detail")).split(" ")[0] in m for m in said):
                        continue                               # the rule above names this error on this sheet, with its cells
                    where = f" ({i['cell']})" if i.get("cell") else ""
                    out["fails"].append(_fail(f"sheets:{i.get('check')}", f"{i.get('detail')}{where}"))
                _dcf_substance(p, out)
            _logic(p, out, sent)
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
        if new and request:
            _asked_for(p, request, light, out)
    except Exception as e:  # noqa: BLE001 - a gate never breaks the turn; a check that could not run is said
        from meshpool_harness.agent.core import Interrupted
        if isinstance(e, Interrupted):
            raise
        out["error"] = f"the check could not run ({type(e).__name__}: {str(e)[:120]})"
    if ext in (".xlsx", ".xlsm"):                     # an edit too: a key assumption moved with no basis
        try:
            from engines.forge.own_layout import slips, theirs
            kept = theirs(p, sent)[1] if sent else set()
            out["tell"] = {**{x["where"]: x["message"] for x in (slips(p, kept) if kept else [])}, **out.get("tell", {})}
            from engines.sheets import assumption_log as _AL
            for b in _AL.unexplained(str(p)):
                out["fails"].append(_fail(ASSUMPTION_RULE, b["message"]))
        except Exception as e:  # noqa: BLE001 - the other checks stand
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "office_finish.assumptions")
    if not out["unchecked"] and ext in (".xlsx", ".xlsm") and not out["error"]:
        from meshpool_harness import office_runtime
        why = office_runtime.unavailable_reason()
        if why:
            out["unchecked"].append(f"formula values: {why}, so they were not recalculated")
    out["unchecked"] = list(dict.fromkeys(out["unchecked"]))
    return out


def _logic(p: Path, out: dict, sent=()) -> None:
    """What the model means, whoever built it and whatever its tabs are called: its structure (engines/sheets/logic.py) and what happens when an
    input moves (shake.py). The same said about several cells of one row is one finding. At most three findings of a kind; the fourth and later are
    counted in the third."""
    from engines.sheets import shake
    found, note = shake.check(str(p))
    if note:                                          # our test stopped, the figures did not: "I could not recalculate the figures" was untrue
        out["fails"].append(_fail("logic:not_moved", note, "opinion"))
    from engines.forge.own_layout import theirs
    kept = theirs(p, sent)[1]
    if kept:                                               # in their own cells: told, not mended behind their back
        own = [f for f in found if (f["where"].rpartition("!")[0].strip("'"), f["where"].rpartition("!")[2]) in kept]
        found = [f for f in found if f not in own]
        out["tell"] = {f["where"]: f["message"] for f in own}
    def row(f):                                            # (sheet, row) of a cell
        sheet, _, at = f["where"].rpartition("!")
        return sheet, re.sub(r"\D", "", at) if at.isalnum() else at
    kinds, rows = {}, {}
    for f in found:
        rows.setdefault((f["rule"], *row(f), f["said"], f["why"]), []).append(f)
    for (rule, *_), fs in rows.items():
        also = ", ".join(x["where"].rpartition("!")[2] for x in fs[1:9]) + (" and more" if len(fs) > 9 else "")
        kinds.setdefault(rule, []).append({**fs[0], "message": f"{fs[0]['message']} The same in {also}."} if also else fs[0])
    new = []
    for rule, fs in kinds.items():
        for k, f in enumerate(fs[:3]):
            more = f" The same in {len(fs) - 3} more: {', '.join(x['where'] for x in fs[3:8])}." if k == 2 and len(fs) > 3 else ""
            new.append({**_fail(f"logic:{rule}", f["message"], n=len(fs) - 2 if more else 1), **{q: f[q] for q in ("where", "said", "should", "why")},
                        "message": " ".join((f["message"] + more).split())[:600]})
    # the pattern check of the workbook rules (X8) names a whole row; the finding above says which cell and what is wrong with it
    rows = {row(f) for f in found if f["rule"] in ("odd_one", "typed")}
    out["fails"] = [x for x in out["fails"] if not (x["rule"] == "X8" and any(x["message"].startswith(f"{s} row {r} ") for s, r in rows))] + new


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
            if it.get("status") == "fail" and it.get("severity") == "blocking" \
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
_GUESSED = ("sheets:hardcoded_number", "sheets:limit_missed", "sheets:check_refs_own_sheet", "sheets:missing_sheets", "sheets:no_formulas", "asked:section", "md:source_missing", "logic:not_moved",
            ASSUMPTION_RULE)
_PROVED_DCF = ("dcf:units", "dcf:sanity", "dcf:errors")


# a page with words over each other or a cell with an error value: never sent out on one try
_BROKEN = ("P1", "X5", "sheets:error_literal", "sheets:formula_error", "sheets:formula_no_value")


def proved(x: dict) -> bool:
    """The finding is wrong in the file whoever reads it: it does not open, a formula gives an error, a total or a balance
    is off, words lie over each other, a limit the person set is broken. The rest is an opinion (agent/app_notes.py)."""
    rule, check = x["rule"], x.get("check")
    if rule[0] == "P" and rule[1:].isdigit():
        from engines.forge import own_layout as OWN
        return rule not in ONLY_TOLD and OWN.wrong(x)
    if rule[0] == "X" and rule[1:].isdigit():
        return rule in _PROVED_X and (_PROVED_X[rule] is None or check in _PROVED_X[rule])
    return rule not in _GUESSED and (not rule.startswith("dcf:") or rule in _PROVED_DCF)


def review(root, since: float, render: bool | None = None, request: str = "", before: set | None = None,
           scope: str = "", words: str = "", sent=(), was=None, read=None) -> dict:
    """{"at", "files": [check_file...]} for the office files changed since `since`. A deck the slides engine built in
    this turn is checked and reported, never sent back (engine_built: its own review rounds just ran on it)."""
    from engines.forge.own_layout import named_in
    from meshpool_harness.one_review import is_change
    rels = changed(root, since)
    words = words or _words(scope, request)
    files = [check_file(root, rel, render, light=not full_check(request, rel, before), request=request,
                        new=not is_change(request, before is not None and rel in before), sent=sent or named_in(words), was=was,
                        there=before is not None and rel in before, read=read) for rel in rels]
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
    for f in files:                                    # kept in qa.json and the turn's log, told to nobody (but ONLY_TOLD)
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
            bad = [x for x in bad if x["rule"] == ASSUMPTION_RULE or x["rule"].startswith(_MEANING)]
        if bad:
            out.append({"file": f["file"], "tool": f["tool"], "fails": bad})
    return out


def stage_of(fail: dict) -> str:
    from meshpool_harness.agent.review_loop import stage_of as _stage
    if str(fail.get("rule", "")).startswith("logic:"):
        return "integrity"
    return _stage(fail.get("rule", ""), fail.get("message", ""),
                  "substance" if str(fail.get("rule", "")).startswith(("asked:", "figure:")) else "hygiene")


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
    how = ("For a deck the slides engine built in this chat, use revise_slides; "
           "for a workbook or deck it built, call the engine again with the fix in the request.")
    lines = []
    if any("differs" not in x for f in todo for x in f["fails"]):
        lines.append("[meshpool] Before you finish: these points in the office files you wrote or changed in this turn are not "
                     "right yet. Fix each one in the file and save it under the same name. The most important come first. Change "
                     f"nothing else. {how}")
    for f in todo:
        fails = sorted((x for x in f["fails"] if "differs" not in x), key=lambda x: STAGES.index(stage_of(x)))
        if not fails:
            continue
        lines.append(f"{f['file']}:")
        lines += [f"- {plain(x['message'], x['rule'])}" for x in fails[:PER_FILE]]
        if len(fails) > PER_FILE:
            lines.append(f"- and {len(fails) - PER_FILE} more")
    if other := [(f["file"], x) for f in todo for x in f["fails"] if "differs" in x]:          # two values, and nobody here knows whether they are meant to be one figure: that is asked first
        from meshpool_harness import deck_trace
        alone = not lines
        lines += [f"{'[meshpool] Before you finish. ' if alone else ''}{'This figure has' if len(other) == 1 else 'These figures have'} another value elsewhere:",
                  *(f"- {name}, {x['message'][:1].lower()}{x['message'][1:]}." for name, x in other[:PER_FILE])]
        if len(other) > PER_FILE:
            lines.append(f"- and {len(other) - PER_FILE} more")
        lines.append(deck_trace.lib()._same_figure(len(other), {bool(x["differs"].get("file")) for _, x in other}) + f" Save a changed file under the same name.{' ' + how if alone else ''}")
    return "\n".join(lines + [REPLY_AGAIN])


def tell_message(report: dict, reply: str | None) -> str:
    """What stands wrong in the person's own cells and the reply doesn't name yet. A bank compares its copy cell by cell, so nothing there is
    changed unasked, but they must hear of it (26 Dec 2026). reply None: not known, nothing is asked."""
    left = [] if reply is None else [said for f in report.get("files") or [] for at, said in (f.get("tell") or {}).items()
                                     if not re.search(rf"\b{re.escape(at.rpartition('!')[2])}\b", reply)]
    if not left:
        return ""
    return ("\nThis stands in the file they sent, and your answer doesn't name it. Leave it as it is in the file. If it is a mistake, say so in your "
            "answer: the cell, what it should be, and what that changes in the result.\n" + "\n".join(f"- {x}" for x in left[:5]))


def score(f: dict) -> tuple:
    """How much of a checked file fails: the serious findings, all findings, and in how many places. Lower is better."""
    if f.get("error"):
        return (99, 99, 99)
    bad = [x for x in f["fails"] if ours(f, x)]        # what a repair is asked for is what it is measured by
    return (sum(stage_of(x) in ("substance", "integrity") for x in bad), len(bad), sum(x.get("n", 1) for x in bad))


def _not_found(f: dict) -> int:
    """Less than nought by the figures of a deck that were traced, so that a repair that loses some is a worse one. Lowest when nobody looked."""
    return -f["figures"].get("traced", 0) if f.get("figures") else -10 ** 9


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


def answer_note(report: dict, lang: str = "en", said: str = "") -> str:
    """What the person is told at the end of the answer: a real problem left in a file, or figures that could not be
    recalculated, in one plain sentence each and in their language ("" for none). Small points, and every detail, are under
    "Checked" in the turn's footer (to_footer). said: the reply, so nothing is said twice."""
    from meshpool_harness.filereply import problems
    return problems({"files": [dict(f, fails=[dict(x, scope="content") for x in [x for x in f["fails"] if ours(f, x)] + [o for o in f.get("opinions") or [] if o["rule"] in ONLY_TOLD]]) for f in report.get("files") or []]},
                    lang, said)


def to_footer(report: dict) -> None:
    """What is left, by its words, under "Checked" in the footer. The deck and workbook rules book their own results when they
    run (checks.rules_ran); this adds the points only this gate finds: the document's, the sources, the valuation's, a file
    that does not open (the light look at an edit books nothing: "all good" stood under a broken deck)."""
    from meshpool_harness import checks as CK
    for f in report.get("files") or []:
        left = [plain(x["message"], x["rule"]) for x in f["fails"] if not (x["rule"][0] in "XP" and x["rule"][1:].isdigit()) and "differs" not in x]          # the count of the figures says those
        if left:
            name = Path(f["file"]).name
            CK.failed("file_points", "points in the file", len(left), name)
            CK._detail("file_points", name, [f"{name}: {x}" for x in left[:8]])
        if f.get("error") or any(str(u).startswith(_AGREE) for u in f.get("unchecked") or []):
            CK.not_checked("file_points", "some points", "", Path(f["file"]).name)     # what went wrong in the check is in qa.json


def record(session_dir, report: dict, rounds: int) -> dict:
    """Put the gate's result under "office_gate" in <session_dir>/qa.json. Returns what was written for the gate."""
    gate = {"at": report.get("at"), "rounds": rounds,
            "files": [{"file": f["file"], "tool": f["tool"], "fails": f["fails"], "opinions": f.get("opinions") or [], "unchecked": f["unchecked"],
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
                 told=lambda name: False, own=None, words: str = "", sent=(), was=None, printed=None, read=None,
                 said: str = "", heard=(), turn=None, stopped=None, temp: str = ""):
        self.said, self.heard, self.turn, self.stopped, self.temp = said, heard, turn, stopped, temp     # for the trace of a deck's figures (deck_trace.look)
        self.printed = printed or {}       # the figures the app read from the pictures of this chat (photo_figures.seen)
        self.was = was                     # was(path) -> what the file held before this turn (checkpoints.was)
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
        self.rounds = 0
        self.report: dict | None = None
        self.checked = False     # the free checks had their round
        self.again = True        # a page that is still broken after it goes back once more
        self.only: set = set()   # the files of it that were asked about for figures that differ from their source, and for nothing else
        self.keep = None         # the files before the repair that is being made (one_review.Kept)
        self.back: list = []     # the files that the last settle() put back
        self.done = False
        self.note = ""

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
                        mend(p)
                except Exception as e:  # noqa: BLE001 - a file that cannot be mended is reported by the check
                    from meshpool_harness.core.swallowed import swallowed
                    swallowed(e, "office_finish.mend")

    def _look(self) -> dict:
        self._mend()
        return self._trace(review(self.root, self.since, self.render, self.request, self.before, self.scope, self.words, self.sent, self.was,
                                  read=self._reader))

    def _trace(self, report: dict) -> dict:
        """Every figure of the decks, looked up in the files of the chat."""
        from meshpool_harness import deck_trace
        deck_trace.look(report, self.root, self.since, sent=self.sent, words=self.said or self.words or _words(self.scope, self.request),
                        heard=self.heard, scope=self.scope, was=self.was, there=self.before or (), kept=self.session_dir, turn=self.turn, stopped=self.stopped,
                        temp=self.temp)
        return report

    def hold(self, must: list, asked: str) -> None:
        """Keep the files as they are now: a repair starts, asked for in the message `asked`, by the checks for the files
        of `must`."""
        from meshpool_harness.one_review import Kept
        now = {str(self.root / f["file"]): f for f in self.report["files"]}
        self.only = only = {str(self.root / f["file"]) for f in self.report["files"] if all("differs" in x for x in f["fails"] if ours(f, x))}
        self.keep = Kept(now, lambda p: self._score(now[str(p)], p),          # the writer may keep such a figure and say why on the slide
                         [self.root / m for m in must if str(self.root / m) not in only], self.own,
                         said=lambda p: said(now[str(p)]), asked=asked, request=self.request)

    def _score(self, f: dict, path) -> tuple:
        return (*score(f), _not_found(f) if str(path) in self.only else 0)

    def settle(self) -> list:
        """After a repair: check again, and put back each file it did not make better. Returns the files put back."""
        keep = self.keep
        old = {f["file"] for f in (self.report or {}).get("files") or []}
        same = {str(p) for p, was in (keep.was if keep else {}).items() if p.is_file() and p.read_bytes() == was[0]}
        kept = list((self.report or {}).get("kept") or [])
        self.back = []
        self.report = self._look()
        self.keep = None         # only now: Stop can end the look, and the files from before the repair are still wanted then
        if keep is None:
            return self._booked([])
        by = {str(self.root / f["file"]): f for f in self.report["files"]}
        none = {"fails": []}
        back = keep.settle(lambda p: self._score(by.get(str(p), none), p), any(f["file"] not in old for f in self.report["files"]),
                           said=lambda p: said(by.get(str(p), none)))
        self.back = back
        if back:
            self.report = self._look()
        # put back now, or earlier and still so: a later repair that was kept makes the earlier note untrue
        self.report["kept"] = [k for k in kept if k not in {str(p) for p in back} and k in same] + [str(p) for p in back]
        return self._booked(back)

    def _booked(self, back: list) -> list:
        """After the end another check can have a file changed or put back (agent/look.py): the line counts the deck that is there."""
        if self.done:
            from meshpool_harness import deck_trace
            deck_trace.close(self.report, self.session_dir)
        return back

    def step(self, reply: str | None = None) -> str:
        from meshpool_harness import deck_trace
        if self.done:
            if deck_trace.recheck(self.report, self.root, self._trace, self.session_dir):     # another check had the deck changed
                self.note = answer_note(self.report, self.lang)
            return ""
        self.settle()
        if not self.report["files"]:
            self.done = True
            return ""
        if not self.checked:
            self.checked = True
            ask = {"files": [dict(f, fails=[x for x in f["fails"] if not x["rule"].startswith(("md:W", "asked:"))])
                             if self.told(Path(f["file"]).name) else f for f in self.report["files"]]}
            from meshpool_harness.photo_figures import look_again
            tell = tell_message(self.report, reply) + look_again(self.report, self.root, self.printed)
            untraced = deck_trace.tell(self.report)
            tell += "\n" + untraced if untraced else ""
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
        self.note = answer_note(self.report, self.lang)
        to_footer(self.report)
        deck_trace.close(self.report, self.session_dir)
        if self.session_dir:
            record(self.session_dir, self.report, self.rounds)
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
    from meshpool_harness import deck_trace
    from meshpool_harness.agent.core import Interrupted
    g = Gate(root, since, session_dir, render, request, before, scope=scope, read=read, stopped=stopped)
    while True:
        try:
            msg = g.step()
        except Interrupted:             # Stop while the figures were looked up
            break
        if not msg or stopped():
            break
        ask(msg)
        if stopped():
            break
    if not g.done:                      # stopped mid-way: a half-made repair is not kept, what is known is recorded
        g.done, g.stopped = True, deck_trace.a_moment()
        try:
            if g.keep is not None:
                g.settle()
        except Interrupted:             # more to read than somebody who pressed Stop waits for: nobody knows if the repair is better
            g.stopped = False
            back = g.back if g.keep is None else g.keep.settle(lambda p: (99, 99, 99))          # None: put back already, and the look after that was ended
            g.keep = None
            g.report = g._look()
            g.report["kept"] = [str(p) for p in back]
        deck_trace.close(g.report or {}, g.session_dir)
        if g.report and g.session_dir:
            record(g.session_dir, g.report, g.rounds)
        g.note = answer_note(g.report or {}, g.lang)
    if undone is not None:
        undone += (g.report or {}).get("kept") or []
    return g.note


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
        return (out.rstrip() + "\n\n" + note).strip() if note and note not in out else out
    except Exception as e:  # noqa: BLE001 - the answer stands as written
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "office_finish.closing")
        return final
