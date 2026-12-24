"""The office finish gate: at the end of a turn, every Word, Excel and PowerPoint file written or changed in that turn
is checked with meshpool's own validators, whatever harness did the work (meshpool's agent in agent/core.py, the ACP
harnesses and Pi in harnesses/).

- .pptx: the deck rules (forge validate_pptx, as check_deck runs them, with the engine-signed brief and sources)
- .xlsx/.xlsm: the workbook rules (forge validate_xlsx, as check_workbook runs them) and, for a financial model, the
  sheets engine's own checks (engines/sheets/qa.check)
- .docx: opens without a repair prompt (forge ooxml_check, as check_document runs it), then the MD's document gate
  (engines/review/doc_md.py: answer first, sourced figures, totals, no placeholders; MH_DOC_MD=0 off)

A failure the author can fix (fix_scope "content", severity "error": the same failures check_deck and check_workbook
put first, and that goal.chat_gates checks) goes back to the agent as a fix instruction, for up to ROUNDS rounds, one
review stage at a time: substance, integrity, hygiene, presentation (agent/review_loop.stage_of). A later stage waits
while an earlier one fails: hardcode cleanup on a wrong valuation is wasted work (docs/dev/EDITA_RUN_PLAN.md). A
hand-built DCF also gets the MD rubric's blocking substance items (engines/valuation/dcf_md). What
still fails after that is recorded in the session's qa.json and stands under "Checked" in the footer; only a real problem
for the person (a wrong total, a file that may not open, figures that could not be recalculated) is added to the answer, in
their words and language (filereply.problems).
No threshold here: the validators decide, unchanged.

MH_OFFICE_FINISH_GATE=0 turns it off (the test suite does, as for the grader; tests/test_office_finish_gate.py covers
it). MH_OFFICE_GATE_RENDER=0 leaves out the deck render (it goes through the shared LibreOffice and the convert cache)."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

ROUNDS = 2
MD_WAIT_S = 120.0                 # the MD's read of the finished files may take this long; later the turn ends without it
PER_FILE = 8                       # failures listed per file in one fix message (the rest are counted)
OFFICE = (".pptx", ".xlsx", ".xlsm", ".docx")
TOOL = {".pptx": "check_deck", ".xlsx": "check_workbook", ".xlsm": "check_workbook", ".docx": "check_document"}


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


ASSUMPTION_RULE = "dcf:assumption_unexplained"


def _fail(rule: str, message: str, scope: str = "content") -> dict:
    return {"rule": str(rule), "message": " ".join(str(message or "").split())[:300], "scope": scope}


def _forge(res: dict, out: dict) -> None:
    from engines.forge.validate_xlsx import unchecked_list
    for f in res.get("failures") or []:
        if f.get("status") == "fail" and f.get("severity", "error") == "error":
            # a file that does not open is the author's to put right whoever drew it, never a matter of layout
            scope = "content" if f.get("rule") in ("P0", "X0") and f.get("check") != "custom_rules" else f.get("fix_scope", "content")
            out["fails"].append(_fail(f.get("rule"), f.get("message") or f.get("check"), scope))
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


def check_file(root, rel: str, render: bool | None = None, light: bool = False, request: str = "") -> dict:
    """{"file", "tool", "fails": [{"rule", "message", "scope"}], "unchecked": [str], "error": str, "light": bool} for one
    file. light: an edit or derivation, checked for breakage only (full_check)."""
    _engines()
    p = Path(root) / rel
    ext = p.suffix.lower()
    out = {"file": rel, "tool": TOOL.get(ext, ""), "fails": [], "unchecked": [], "error": "", "light": light}
    if render is None:
        render = os.environ.get("MH_OFFICE_GATE_RENDER", "1") != "0"
    try:
        if light:
            _light(p, ext, out)
        elif ext == ".pptx":
            from engines.forge.tools import _sidecar
            from engines.forge.validate_pptx import validate
            _forge(validate(str(p), brief=_sidecar(p, "brief"), provenance=_sidecar(p, "provenance"),
                            storyline=_sidecar(p, "storyline"), render=render), out)
        elif ext in (".xlsx", ".xlsm"):
            from engines.forge.tools import _sidecar
            from engines.forge.validate_xlsx import is_model, validate
            _forge(validate(str(p), recompute=_sidecar(p, "recompute")), out)
            from openpyxl import load_workbook
            wb = load_workbook(str(p), read_only=True)
            try:
                model = is_model(wb.sheetnames)
            finally:
                wb.close()
            # (any workbook, by any harness: typed inputs carry a Source)
            if os.environ.get("MH_DOC_MD", "1") != "0":
                from engines.sheets import qa as _qa
                gaps = _qa.missing_sources(str(p))
                if gaps:
                    out["fails"].append(_fail("md:source_missing", f"{len(gaps)} typed input(s) have no Source, for example "
                                              f"{'; '.join(gaps[:3])}. Add a Source column (name, date) or mark each as an assumption."))
            if model:
                from engines.sheets import qa
                r = qa.check(str(p))
                for i in r.get("issues") or []:
                    if i.get("check") == "recalc_failed":
                        out["unchecked"].append(str(i.get("detail")))
                        continue
                    where = f" ({i['cell']})" if i.get("cell") else ""
                    out["fails"].append(_fail(f"sheets:{i.get('check')}", f"{i.get('detail')}{where}"))
                _dcf_substance(p, out)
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
                for x in g["fails"]:
                    out["fails"].append(_fail(f"md:{x['rule']}", f"{x['message']} {x['fix']}"))
                if g.get("unchecked"):
                    out["unchecked"].append("the MD's document checks could not read the file")
    except Exception as e:  # noqa: BLE001 - a gate never breaks the turn; a check that could not run is said
        out["error"] = f"the check could not run ({type(e).__name__}: {str(e)[:120]})"
    if ext in (".xlsx", ".xlsm"):                     # an edit too: a key assumption moved with no basis
        try:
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


def review(root, since: float, render: bool | None = None, request: str = "", before: set | None = None,
           scope: str = "") -> dict:
    """{"at", "files": [check_file...]} for the office files changed since `since`. A deck the slides engine built in
    this turn is checked and reported, never sent back (engine_built: its own review rounds just ran on it)."""
    files = [check_file(root, rel, render, light=not full_check(request, rel, before), request=request)
             for rel in changed(root, since)]
    for f in files:
        if str(f["file"]).lower().endswith(".pptx") and _engine_built(root, f["file"], scope, since):
            f["engine_built"] = True
        elif str(f["file"]).lower().endswith((".xlsx", ".xlsm")) and _dcf_built(root, f["file"], since):
            f["engine_built"] = True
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


def fixable(report: dict, all_files: bool = False) -> list[dict]:
    """[(file, failures the author can fix)] that still fail. A deck the engine built this turn is left out unless
    all_files (the answer's note still reports it)."""
    out = []
    for f in report.get("files") or []:
        bad = [x for x in f["fails"] if x["scope"] == "content"]
        if f.get("engine_built") and not all_files:      # a hand edit after the engine's build is still the author's
            bad = [x for x in bad if x["rule"] == ASSUMPTION_RULE]
        if bad:
            out.append({"file": f["file"], "tool": f["tool"], "fails": bad})
    return out


def stage_of(fail: dict) -> str:
    from meshpool_harness.agent.review_loop import stage_of as _stage
    return _stage(fail.get("rule", ""), fail.get("message", ""),
                  "substance" if str(fail.get("rule", "")) == "md:review" else "hygiene")


def by_stage(report: dict) -> dict:
    """{stage: ["file: [rule] message", ...]} of the fixable fails, in review order (agent/review_loop.STAGES)."""
    from meshpool_harness.agent.review_loop import STAGES
    out: dict = {s: [] for s in STAGES}
    for f in fixable(report):
        for x in f["fails"]:
            out[stage_of(x)].append(f"{f['file']}: [{x['rule']}] {x['message']}")
    return {s: v for s, v in out.items() if v}


def fix_message(report: dict, round_no: int, stage: str = "") -> str:
    """What to put right, for the agent ("" when nothing it can fix is left): what is wrong and where, in plain words, with
    no rule codes and no request to report a check. stage: only that review stage's points, with a word on how many wait."""
    todo = fixable(report)
    if stage:
        later = sum(len(v) for s, v in by_stage(report).items() if s != stage)
        todo = [dict(f, fails=[x for x in f["fails"] if stage_of(x) == stage]) for f in todo]
        todo = [f for f in todo if f["fails"]]
    if not todo:
        return ""
    lines = [f"[meshpool] Before you finish: the files you wrote or changed in this turn still have something to put right (round "
             f"{round_no} of {ROUNDS}). Put each point right in the file, save it, then look at it again with the tool named for "
             "it. For a deck the slides engine built in this chat, use revise_slides; for a workbook or deck it built, call the "
             "engine again with the fix in the request."]
    if stage and later:
        lines.append(f"These come first. {later} smaller point{'s' if later != 1 else ''} can wait until they are done.")
    for f in todo:
        lines.append(f"{f['file']} (look again with {f['tool']}):")
        lines += [f"- {plain(x['message'], x['rule'])}" for x in f["fails"][:PER_FILE]]
        if len(f["fails"]) > PER_FILE:
            lines.append(f"- and {len(f['fails']) - PER_FILE} more ({f['tool']} lists them all)")
    return "\n".join(lines + [REPLY_AGAIN])


# What the person reads after a repair is the whole answer again, not an account of the repair (real runs, 23 Dec 2026: "Fixed
# the internal paragraph-border ordering" took the place of "replace the bracketed placeholders before sending").
REPLY_AGAIN = ("Then write your whole answer again, as the first one the person reads, in their language: what the file is, what in "
               "it they should know, and what they must fill in or decide. They do not know about this note or the repair: leave "
               "both out, and the checking too. A point you could not put right is said only when they need it before they use "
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
    return problems({"files": [dict(f, fails=[x for x in f["fails"] if x["scope"] == "content"]) for f in report.get("files") or []]},
                    lang, said)


def to_footer(report: dict) -> None:
    """What is left, by its words, under "Checked" in the footer. The deck and workbook rules book their own results when they
    run (checks.rules_ran); this adds the points only this gate finds: the document's, the sources, the valuation's, a file
    that does not open (the light look at an edit books nothing: "all good" stood under a broken deck)."""
    from meshpool_harness import checks as CK
    for f in report.get("files") or []:
        left = [plain(x["message"], x["rule"]) for x in f["fails"] if not re.fullmatch(r"[XP]\d+", x["rule"])]
        if left:
            name = Path(f["file"]).name
            CK.failed("file_points", "points in the file", len(left), name)
            CK._detail("file_points", name, [re.split(r"(?<=[.!?])\s", x)[0][:200] for x in left[:8]])
        if f.get("error"):
            CK.not_checked("file_points", "the file", f["error"], Path(f["file"]).name)


def record(session_dir, report: dict, rounds: int) -> dict:
    """Put the gate's result under "office_gate" in <session_dir>/qa.json. Returns what was written for the gate."""
    gate = {"at": report.get("at"), "rounds": rounds,
            "files": [{"file": f["file"], "tool": f["tool"], "fails": f["fails"], "unchecked": f["unchecked"],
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
    replies again), or "" when the turn may end; note is then what to add to the answer."""

    def __init__(self, root, since: float, session_dir=None, render: bool | None = None, request: str = "",
                 before: set | None = None, scope: str = "", allow=None, staged: bool = True):
        self.root, self.since, self.session_dir, self.render = Path(root), float(since or 0), session_dir, render
        # staged: one review stage per round (meshpool's own agent, which carries on in the same turn). An outside agent
        # gets every finding in one message: each round is a new prompt for it (0.0.36 stress: a one-page memo took
        # two rounds and 35 s more for two findings that one round fixes)
        self.staged = staged
        self.request, self.before, self.scope = str(request or ""), before, str(scope or "")
        self.allow = allow       # allow(stage, lines, by_stage) -> bool: the agent's review order and polish budget
        from meshpool_harness.filereply import language
        self.lang = language(self.request)
        self.rounds = 0
        self.report: dict | None = None
        self.done = False
        self.note = ""

    def _md(self) -> None:
        """The MD reads each file that passed the checks against a client-ready standard; its blocking objections join the
        fails the author fixes (engines/review/maker_md.py; MH_MD_SUPERVISE=0 or no model: nothing)."""
        # 0 stops the MD writing the maker's build brief and reviewing the finished file
        if os.environ.get("MH_MD_SUPERVISE", "1") == "0" or os.environ.get("MH_NO_INTERNET") == "1":
            return
        try:
            _engines()
            from engines.review import maker_md
            from engines.sheets import scanned as _SN
            from meshpool_harness.core.models import reviewer_models
            client = _SN._review_client()
            if client is None:
                return
            import threading

            def work():
                for f in self.report["files"]:
                    if f["fails"] or f["error"] or not f["tool"] or f.get("light") or f.get("engine_built"):
                        continue          # an edit is the user's file; an engine's deck had its own review this turn
                    rv = maker_md.review(client, reviewer_models()[0], str(self.root / f["file"]), project=self.root)
                    for o in rv["objections"]:
                        if o["blocking"]:
                            f["fails"].append(_fail("md:review", f"{o['where']}: {o['issue']} Fix: {o['fix']}"))
            t = threading.Thread(target=work, daemon=True)
            t.start()
            t.join(MD_WAIT_S)                          # an unreachable model never holds the end of a turn longer
        except Exception:  # noqa: BLE001, S110 - the MD is advice; a gate never breaks the turn
            pass

    def step(self) -> str:
        if self.done:
            return ""
        self.report = review(self.root, self.since, self.render, self.request, self.before, self.scope)
        self._md()
        if not self.report["files"]:
            self.done = True
            return ""
        if self.rounds < ROUNDS:
            stages = by_stage(self.report)
            first = next(iter(stages), "")              # by_stage keeps review order: the earliest failing stage
            if first and (self.allow is None or self.allow(first, stages[first], stages)):
                from meshpool_harness.agent.review_loop import order_on
                msg = fix_message(self.report, self.rounds + 1, stage=first if order_on() and self.staged else "")
                if msg:
                    self.rounds += 1
                    return msg
            elif self.allow is not None:
                self.allow("substance", [], stages)     # nothing to send: what fails is still known to the agent
        self.done = True
        self.note = answer_note(self.report, self.lang)
        to_footer(self.report)
        if self.session_dir:
            record(self.session_dir, self.report, self.rounds)
        return ""


def run(root, since: float, ask, session_dir=None, render: bool | None = None, stopped=lambda: False,
        request: str = "", before: set | None = None, scope: str = "") -> str:
    """The whole gate for a harness that sends a message and waits for the agent's reply: ask(message) sends the fix
    instructions and returns when the agent's turn on them is over. Returns the note for the answer. scope: the chat id
    the harness gave its office server (MH_CHAT_ID is set only in that child's env, so without it a deck the engine
    built this turn was sent back and the model fought the revise guard; 0.0.36 gate: a minute of refused fixes)."""
    if not enabled():
        return ""
    g = Gate(root, since, session_dir, render, request, before, scope=scope, staged=False)
    while True:
        msg = g.step()
        if not msg or stopped():
            break
        ask(msg)
        if stopped():
            break
    if not g.done:                      # stopped mid-way: what is known is still recorded
        g.done = True
        if g.report and g.session_dir:
            record(g.session_dir, g.report, g.rounds)
        g.note = answer_note(g.report or {}, g.lang)
    return g.note


def draft(text: str, root, since: float) -> tuple:
    """A finished answer that is sent back, with what the files say at that moment (filereply.settle)."""
    from meshpool_harness.filereply import file_facts
    return text, file_facts(root, changed(root, since))


def closing(final: str, drafts: list, root, since: float, request: str, note: str = "") -> str:
    """The answer of an outside harness's turn as the person gets it: the same step meshpool's own agent takes in
    review_loop._review_closing. drafts: the earlier replies, from draft(). note: run()'s."""
    from meshpool_harness.filereply import file_facts, settle
    try:
        files = changed(root, since) if enabled() else []
        out = settle(final, drafts, files, str(root), request, now=file_facts(root, files) if drafts else None)
        return (out.rstrip() + "\n\n" + note).strip() if note and note not in out else out
    except Exception as e:  # noqa: BLE001 - the answer stands as written
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "office_finish.closing")
        return final
