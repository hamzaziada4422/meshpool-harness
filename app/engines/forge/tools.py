"""Forge tools for Meshpool Work (Cowork): exposed through the meshpool-office MCP server.

check_deck(path, slide_count?, data_files?, request?) -> what is wrong and on which slide (rules P0-P19, + P22 against the data)
check_workbook(path)             -> what is wrong and where (rules X0-X13) after a headless recalculation
check_document(path)             -> does a .docx/.pptx/.xlsx open in Office without a repair prompt
measure_office_file(path)        -> anatomy of a .pptx, .xlsx or .pdf (how it is built), with evidence IDs
slide_layouts(message)           -> which archetypes prove a slide's message, with the reference decks' numbers
Each returns (text, is_error). The text is short enough for a model to act on. The tools only read: they never
write next to the user's files, so the agent can run them without asking.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import warnings
import zipfile
from pathlib import Path

warnings.filterwarnings("ignore", category=FutureWarning)


def _sidecar(path: Path, name: str):
    """A check file next to the deliverable, only when an engine signed it for this exact file (integrity.py). A file
    the agent or the user wrote, or one signed for an older version of the deliverable, reads as missing."""
    from . import integrity
    p = integrity.sidecar_path(path, name)
    if p is None or not integrity.trusted(p, path):
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _untrusted(path: Path, name: str) -> bool:
    """A check file sits next to the deliverable but no engine signed it for this version."""
    from . import integrity
    p = integrity.sidecar_path(path, name)
    return p is not None and not integrity.trusted(p, path)


def _untrusted_note(res: dict, rule: str, name: str, path: Path) -> None:
    """Say why a rule did not run: the file beside the deliverable was not made by meshpool, so it was not used."""
    if not _untrusted(path, name):
        return
    for f in res.get("failures", []):
        if f.get("rule") == rule and f.get("status") in ("not_run", "fail"):
            f["message"] = ("A file next to this one that holds the checks' inputs was not made by meshpool, or the "
                            "file changed after it was made, so it was not used. " + f["message"])
            f["unchecked"] = True
            break


def _p22(path: str, data_files, request) -> list[dict]:
    """P22: the charts of the deck against the data files the request asks a pivot of ([] when none are asked)."""
    if not data_files or not (request or "").strip():
        return []
    from . import data_pages
    _, _, expect = data_pages.pages(request, [data_files] if isinstance(data_files, str) else data_files)
    return data_pages.check_data(path, expect)


def rules_for(deck: Path, jobs) -> dict | None:
    """The deck rules, with the figures of the facts this deck was built from when one of the chat's own builds (jobs: their
    folder) made it. The build had them and passed; the same check asked for a second time without them failed the deck."""
    if not jobs:
        return None
    try:
        from .engine import source_run
        from .validate_pptx import know, load_rules
        run = source_run(deck, jobs)
        return know(load_rules(), json.loads((run / "facts.json").read_text(encoding="utf-8"))) if run else None
    except Exception as e:  # noqa: BLE001 - the check runs as it does for any other deck
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "forge.tools.rules_for")
        return None


def check_deck(path: str, slide_count: int | None = None, render: bool = True, data_files=None,
               request: str | None = None, jobs: str | None = None, sent=()) -> tuple[str, bool]:
    from .own_layout import leave_out, not_engine_made
    from .validate_pptx import report_text, validate
    p = Path(path)
    if not p.exists():
        return f"File not found: {path}", True
    brief = {"slide_count": int(slide_count)} if slide_count else _sidecar(p, "brief")
    res = validate(str(p), rules_for(p, jobs), brief=brief, provenance=_sidecar(p, "provenance"), storyline=_sidecar(p, "storyline"),
                   render=render, any_maker=not_engine_made(p, jobs))
    p22 = _p22(str(p), data_files, request)
    _untrusted_note(res, "P13", "provenance", p)
    res["failures"] += p22
    if p22:
        res["rules"]["P22"] = "fail"
    theirs = leave_out(p, res, sent, lambda q: validate(q, render=render), render)
    return _reply(report_text(res, 30), theirs, _scope_note(res), _unchecked_note(res, "check_deck")), False


def _reply(report: str, *notes: str) -> str:
    """What a check answers. A file with nothing wrong gets that one sentence: no advice on how to repair it."""
    said = report + "".join(notes)
    return said if said == "Nothing to put right." else said + _for_you()


def _for_you() -> str:
    from .findings import FOR_YOU
    return "\n" + FOR_YOU


def _scope_note(res: dict) -> str:
    """Tell the agent which failures a rebuild can fix. Without it, renderer-scope failures (layout, type sizes,
    typefaces) sent agents into rebuild loops they could never win."""
    from meshpool_harness.office_finish import proved
    fs = [f for f in res.get("failures", []) if f.get("status") == "fail" and proved(f)]
    if not fs:
        return ""
    if any(f.get("fix_scope") != "content" for f in fs):
        return ("\nDo not rebuild for what comes from the layout. Rebuild at most twice for the rest, then deliver the best "
                "version.")
    return "\nRebuild at most twice for these, then deliver the best version."


def _unchecked_note(res: dict, tool: str) -> str:
    """What to do about a check that could not run (LibreOffice did not draw the slides or recalculate the workbook):
    try once more, and if it still cannot run, say so in the answer. It is not a pass, and the user is never told to
    ignore it (0.0.23: LibreOffice failed on a Mac, and the answers told the user to ignore that it failed)."""
    if not any(f.get("status") == "not_run" and f.get("unchecked") for f in res.get("failures", [])):
        return ""
    return (f"\nWhat could not be looked at is not known to be right. Run {tool} once more. If it still cannot be looked "
            "at, say so in your answer in one plain sentence, as the person would (\"I could not recalculate the figures, so "
            "look at the totals before you use it\"). Do not tell the user to ignore it.")


_CHECKS: dict[str, list[float]] = {}


def _count_check(p: Path, tool: str = "") -> int:
    """How many times this file was checked in the last 30 minutes, this call included. `tool` counts one checker on
    its own (recalc_and_read, excel_audit); check_workbook keeps the plain count."""
    import time as _t
    key, now = (f"{tool}:" if tool else "") + str(p.resolve()), _t.time()
    seen = [t for t in _CHECKS.get(key, []) if now - t < 1800] + [now]
    _CHECKS[key] = seen
    return len(seen)


def rounds_note(p, tool: str = "") -> str:
    """The note on the third check of one file in 30 minutes, or "": stop checking, deliver and list what is open. The
    call itself still runs. check_workbook, recalc_and_read and excel_audit each keep their own count (0.0.36 DCF run:
    recalc_and_read 31 times and excel_audit again and again on one workbook). MH_CHECK_ROUNDS=0 turns it off."""
    if tool == "recalc_and_read":                    # reading a file after a change is the work, not a round of checks
        with contextlib.suppress(OSError):
            tool += ":" + hashlib.sha256(Path(p).read_bytes()).hexdigest()
    n = _count_check(Path(p), tool)
    if n >= 3 and os.environ.get("MH_CHECK_ROUNDS", "1") != "0":
        return ("\nYou have looked at this file often enough. Stop now and deliver it. Do not change figures or add lines "
                "to shorten this list.")
    return ""


def check_workbook(path: str, sent=()) -> tuple[str, bool]:
    from engines.sheets.graph import too_many_cells

    from .own_layout import leave_out
    from .validate_xlsx import report_text, validate
    p = Path(path)
    if not p.exists():
        return f"File not found: {path}", True
    if too_many_cells(p):
        from engines.sheets import audit
        return audit.words(audit.report(p)), False
    res = validate(str(p), recompute=_sidecar(p, "recompute"))
    broken = list(res.get("failures") or [])
    _untrusted_note(res, "X7", "recompute", p)
    theirs = leave_out(p, res, sent, validate)
    from meshpool_harness.office_finish import proved
    errs = any(f.get("status") == "fail" and f.get("severity") == "error" and f.get("fix_scope", "content") == "content" and proved(f)
               for f in res.get("failures", []))
    # Deere in the app (Dec 2026): the model called the remaining errors "style preferences" and delivered
    must = ("\nEverything under \"Put right\" is a defect, not a style preference: fix each, then look again before you "
            "deliver." if errs else "")
    # 0.0.36 DCF: check_workbook four times and three rebuilds of a tab, solving for a score (14 minutes)
    note = rounds_note(p)
    must = note if note and errs else must
    text, more = _with_logic(p, report_text(res, 30), broken, sent)
    return _reply(text, theirs, _scope_note(res), _unchecked_note(res, "check_workbook"), must or more, _dcf_note(str(p)), _bare_note(res)), False


def _with_logic(p: Path, text: str, broken: list | None = None, sent=()) -> tuple:
    """(the report with what the audit proved about the logic, what to do about it): the answer, the audit and this check read one list of findings
    (engines/sheets/audit.points). Judge of round 2, 31 Dec 2026: "Nothing to put right" stood here over two proved faults. broken: what the workbook
    rules found in this very file. sent: the files the person sent; what stands wrong in theirs already is theirs, told apart and never sent to be mended."""
    try:
        from engines.sheets import audit, shake
        found, untested, _ = audit.points(str(p), broken)
        faults = [dict(f) for f in found if f.get("level", "fault") == "fault" and f["where"] not in text]
        theirs, known = _of_the_person(p, faults, sent) if faults else ([], True)
    except Exception as e:  # noqa: BLE001 - the audit never stops the workbook check
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "forge.tools.with_logic")
        return text + "\nThe logic of the formulas was not looked at here; excel_audit does that.", ""
    if not faults:
        if "too many cells" in untested or shake.SHORT in untested:
            rest = "No fault found in the rest." if text.strip() == "Nothing to put right." else text
            return f"Checked in part: {untested}. {rest}", ""
        return text + (f"\nNot tested: {untested}." if untested else ""), ""
    from meshpool_harness.office_finish import _line
    out, more = [], ""
    if ours := [f for f in faults if f not in theirs]:
        out += [f"{len(ours)} thing{'s' if len(ours) != 1 else ''} to put right in the formulas:", *_few([f"- {f['message']}" for f in ours])]
        more = ("\nRepair these in the formulas, then look again before you deliver." if known else
                "\nRepair those that you wrote or changed yourself. A cell that stood that way before is the person's: leave it as it is, and tell them the cell, the repair and "
                "what it changes.")
    if theirs:
        out += ["These stand the same way in the person's own file. Leave the cells as they are, and tell the person in your answer: the cell, the repair and what it changes.",
                *_few([f"- {_line(f)}" for f in theirs])]
    if text.strip() != "Nothing to put right.":
        out.append(text)
    else:
        out.append("Nothing else to put right." if ours else "Nothing of yours to put right.")
    return "\n".join(out), more


def _few(lines: list) -> list:
    return lines[:12] + ([f"- and {len(lines) - 12} more; excel_audit lists them all"] if len(lines) > 12 else [])


def _of_the_person(p: Path, faults: list, sent) -> tuple:
    """(the faults that stand the same way in the workbook they sent, whether that file is known at all). The end of the turn parts them the same way."""
    from meshpool_harness.office_finish import _not_ours

    from .own_layout import base_of
    old = base_of(p, sent) if sent else None
    if old is None or old not in [Path(q) for q in sent]:
        return [], False
    _not_ours(p, faults, old.read_bytes(), "", {})
    return [f for f in faults if f.get("keep")], True


def _bare_note(res: dict) -> str:
    """Figures without a number format, said while the workbook is being made. Never a fault: the figures are right."""
    said = [f["message"] for f in res.get("failures", []) if f.get("check") == "bare_figures" and f.get("status") == "fail"]
    return "\nHow it reads, which is no fault in the figures: " + " ".join(said) if said else ""


def _dcf_note(path: str) -> str:
    """For a workbook carrying a DCF, what is wrong in it by the MD rubric (docs/dcf/MD_RUBRIC.md). The rest of the rubric is an opinion."""
    try:
        from engines.valuation import dcf_md
        if not dcf_md.is_dcf(path):
            return ""
        from meshpool_harness.office_finish import proved
        res = dcf_md.grade(path)
        note = dcf_md.tool_note(dict(res, items=[it for it in res["items"] if proved({"rule": f"dcf:{it['key']}"})])) \
            if any(it["status"] == "fail" and proved({"rule": f"dcf:{it['key']}"}) for it in res["items"]) else ""
    except Exception as e:  # noqa: BLE001 - the rubric never stops the workbook check
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "forge.tools.dcf_note")
        return ""
    return "\n" + note if note else ""


def _far_side_note(path: str) -> str:
    """Arabic or Hebrew lines that a script put on the far side. In a right-to-left paragraph Word swaps the sides: "right" is
    the left edge, and a right indent does not hold a bullet. Live test, 27 Dec 2026: an Arabic page with its title and every
    heading on the left passed as "Nothing to put right". A date or a signature can stand there on purpose, so it is said, never
    changed and never a fault."""
    from docx import Document
    from docx.oxml.ns import qn
    from meshpool_harness import rtl as RTL

    def own(p, tag):                                     # the paragraph's own setting, else its style's
        at = [p._p.pPr]
        st = p.style
        while st is not None:
            at.append(st.element.pPr)
            st = st.base_style
        return next((x for a in at if a is not None and (x := a.find(qn(tag))) is not None), None)

    def num(ind, *names):
        return next((int(float(v)) for n in names if (v := ind.get(qn(n)))), 0)
    far, out = [], []
    try:
        for p in Document(path).paragraphs:
            text = p.text.strip()
            bidi = own(p, "w:bidi") if RTL.has_rtl(text) else None
            if bidi is None or bidi.get(qn("w:val")) in ("0", "false", "off"):
                continue
            jc, ind = own(p, "w:jc"), own(p, "w:ind")
            if jc is not None and jc.get(qn("w:val")) in ("right", "end"):
                far.append(text)
            if ind is not None and num(ind, "w:hanging") > num(ind, "w:left", "w:start"):
                out.append(text)
    except Exception as e:  # noqa: BLE001 - a look at the layout never stops the check
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "forge.tools.far_side_note")
        return ""
    said = []
    if far:
        said.append(f"{len(far)} right-to-left line{'' if len(far) == 1 else 's'} (first: \"{far[0][:50]}\") stand on the left edge of the "
                    "page: in such a paragraph Word reads the alignment \"right\" as the far side. Take the alignment out and they start on "
                    "the right. Leave only what belongs on the left, such as a date.")
    if out:
        said.append(f"{len(out)} right-to-left line{'' if len(out) == 1 else 's'} (first: \"{out[0][:50]}\") start outside the margin: there "
                    "the indent on the starting side is \"left\", so give left the size of the hanging indent.")
    return " ".join(said)


def check_document(path: str) -> tuple[str, bool]:
    from .ooxml_check import check
    p = Path(path)
    if not p.exists():
        return f"File not found: {path}", True
    r = check(str(p))
    if r["ok"] and (side := _far_side_note(str(p))):
        return f"{p.name} opens and reads correctly. How it looks: {side}", False
    if r["ok"]:                                    # one plain sentence; nothing about repair, nothing about schemas
        return f"{p.name} opens and reads correctly. Nothing to put right, and nothing the reply has to say about it.", False
    n = len(r["problems"])
    lines = [f"{n} thing{'' if n == 1 else 's'} to put right.", f"{p.name} may not open cleanly:"]
    lines += [f"- {_problem_words(x)}" for x in r["problems"][:20]]
    return "\n".join(lines) + _for_you(), False


_PROBLEM_WORDS = {
    "zip": "the file is not a readable Office file",
    "content_type": "a part of the file has no type listed",
    "broken_relationship": "a part of the file points to something that is missing",
    "xml_syntax": "a part of the file cannot be read",
    "duplicate_shape_id": "two shapes share the same number",
    "slide_ids": "the slide numbers are not valid",
    "table_grid": "a table does not line up with its columns",
    "schema": "a part of the file does not follow the Office format",
}


def _problem_words(x: dict) -> str:
    """A real problem in plain words, with the part and the detail after it for the one who fixes it."""
    return f"{_PROBLEM_WORDS.get(x['check'], 'a part of the file has a problem')} ({x['part']}: {x['detail']})"


def measure_office_file(path: str, pages: str | None = None) -> tuple[str, bool]:
    p = Path(path)
    if not p.exists():
        return f"File not found: {path}", True
    ext = p.suffix.lower()
    if ext in (".pptx", ".potx"):
        from .measure_pptx import measure, public
        try:
            summary = public(measure(str(p)))["summary"]
        except zipfile.BadZipFile:
            return f"{p.name} is not a valid PowerPoint file (the zip container is unreadable).", True
    elif ext in (".xlsx", ".xlsm"):
        from .validate_xlsx import validate
        summary = validate(str(p))["stats"]
    elif ext == ".pdf":
        from .measure_pdf import measure
        summary = measure(str(p), pages)["summary"]
    elif ext in (".docx", ".docm"):                        # a Word file as its pages: refused, a finished memo was sent
        import tempfile                                   # back as "one step did fail" (24 Dec 2026)
        from .common import soffice_convert
        from .measure_pdf import measure
        try:
            with tempfile.TemporaryDirectory(prefix="measure_") as d:
                summary = measure(str(soffice_convert(str(p), "pdf", d)), pages)["summary"]
        except Exception as e:  # noqa: BLE001 - no LibreOffice, or it could not open the file: said, never raised
            return f"{p.name} could not be measured: {e}", True
    else:
        return "measure_office_file reads .pptx, .potx, .xlsx, .xlsm, .docx or .pdf.", True
    return json.dumps(summary, indent=1, default=str)[:8000], False


def qa_summary(files: list[str], data_files=None, request: str | None = None) -> str:
    """One line per produced deck/workbook, for appending to an engine job's report."""
    lines = []
    for f in files:
        try:
            extra: list = []
            if f.endswith(".pptx"):
                from .validate_pptx import validate
                r = validate(f, render=False)
                extra = _p22(f, data_files, request)
                if extra:
                    r["rules"]["P22"] = "fail"
            elif f.endswith(".xlsx"):
                from .validate_xlsx import validate
                r = validate(f)
            elif f.endswith(".docx"):
                from .ooxml_check import check
                d = check(f)
                lines.append(f"- {Path(f).name}: " + ("opens and reads correctly" if d["ok"] else
                             "may not open cleanly (check_document says where)"))
                continue
            else:
                continue
            bad = [k for k, v in r["rules"].items() if v == "fail"]
            unverified = ""
            if f.endswith(".xlsx"):
                from meshpool_harness.office_runtime import unavailable_reason
                why = unavailable_reason()
                if why:
                    unverified = (f"; values not recalculated ({why}), so formula results (errors, checks that do "
                                  "not tie) are unverified. Open the file in Excel to check")
            from .findings import plain
            what = list(dict.fromkeys(plain(x["message"], x["rule"])[:160].rstrip(". ") for x in r["failures"]
                                      if x.get("status") == "fail" and x.get("severity", "error") == "error" and x["rule"] in bad))
            what += [x["message"][:160].rstrip(". ") for x in extra]
            lines.append(f"- {Path(f).name}: " + ("still to put right: " + "; ".join(what[:4])
                         + (f"; and {len(what) - 4} more" if len(what) > 4 else "") if what else "nothing to put right") + unverified)
        except Exception as e:  # QA must never break a finished job
            lines.append(f"- {Path(f).name}: could not be looked at ({type(e).__name__})")
    return "\n".join(lines)


# What the title says -> the archetypes that prove it (the Zelazny comparison and the diagram triggers in build.py).
LAYOUT_RULES = [
    (r"\brisk|likelihood|probability|exposure|threat", "risk_matrix", "risks ranked by likelihood and impact"),
    (r"priorit|value (?:vs|versus|and) effort|ease|quick win|impact (?:vs|and) effort", "matrix_3x3",
     "items placed on two criteria, three levels each"),
    (r"roadmap|workstream|gantt|\bplan\b|phase|by quarter|\bmonths?\b|milestone", "gantt",
     "a plan over time by workstream"),
    (r"driver|decompos|break(?:s)? (?:down|into)|tree|sub-?question|why ", "issue_tree",
     "a metric broken into drivers, or a question into sub-questions"),
    (r"reports? to|\borg\b|organi[sz]ation|span of control|layers? of management|roles?\b", "org_chart",
     "who reports to whom"),
    (r"cycle|loop|flywheel|reinforc|virtuous|vicious", "cycle", "a loop that feeds itself"),
    (r"\bhub\b|platform|ecosystem|at the cent(?:re|er)|around (?:the|a|one)", "hub_spoke",
     "one centre with the parts that depend on it"),
    (r"\btam\b|\bsam\b|\bsom\b|addressable|serviceable|market siz", "market_sizing",
     "a market sized from total to reachable (TAM, SAM, SOM)"),
    (r"\bvenn\b|overlap(?:s|ping)?\b|in common", "venn", "what two or three groups share"),
    (r"funnel|conversion|drop[- ]?off|pipeline|leads? to", "funnel", "drop-off between stages"),
    (r"pyramid|foundation|hierarchy of|build(?:s)? on", "pyramid", "layers that build on each other"),
    (r"grew|fell|rose|declin|trend|over time|since \d{4}|cagr|a year\b|per year", "column_trend",
     "change over time"),
    (r"largest|smallest|rank|leads?\b|lags?\b|vs\.? peers|peer|benchmark|than", "bar_takeaway",
     "a ranking or comparison"),
    (r"bridge|walk|from \$?[\d.]+.* to \$?[\d.]+|because of", "waterfall_bridge", "how one total became another"),
    (r"\bmix\b|share of|composition|split|made up of", "stacked_composition", "parts of a whole"),
    (r"option|choose|recommend|criteria|alternative", "grid", "options against criteria (a grid with a harvey part)"),
    (r"step|process|how (?:it|we|the)|sequence|stages?\b", "grid", "a sequence (a grid with a process part)"),
    (r"issue|challenge|problem|barrier|pain point", "challenge_matrix", "several issues, each with its evidence"),
]


def suggest_layouts(message: str, limit: int = 3) -> list[dict]:
    """Archetypes for a slide's message, best first: [{"archetype", "why"}]. Falls back to the exhibit argument."""
    out = []
    for pat, arch, why in LAYOUT_RULES:
        if re.search(pat, message or "", re.I) and all(o["archetype"] != arch or o["why"] != why for o in out):
            out.append({"archetype": arch, "why": why})
    if not out:
        out.append({"archetype": "exhibit_argument", "why": "one exhibit and the argument beside it"})
    return out[:limit]


def slide_layouts(message: str, kind: str = "all", show_references: bool | None = None) -> tuple[str, bool]:
    """Read-only: which layouts prove this message, and what strong slides of that kind measure (title words, body
    words, empty space, type sizes) in the reference decks. Pictures of library slides are listed only when the
    knowledge base is on this machine and the user turned on "show references" (MH_SHOW_REFERENCES=1)."""
    import os
    from . import kb
    if not (message or "").strip():
        return "Give the slide's message (its action title or what it must prove).", True
    kind = kind if kind in ("all", "consulting", "financial_services") else "all"
    show = os.environ.get("MH_SHOW_REFERENCES") == "1" if show_references is None else bool(show_references)
    lines = [f"Layouts for: {message.strip()[:160]}"]
    try:                                                   # the user's slide library: its index, compact
        from .library import agent_note
        note = agent_note()
    except Exception:                                      # noqa: BLE001
        note = ""
    if note:
        lines.append(note)
    try:                                                   # 0.0.33: the shape index, by structure and part count
        from . import library_index as LX
        import re as _re
        n = len(_re.findall(r"(?:^|\n)\s*(?:\d+[.)]|[-*])\s", message)) or 0
        m = _re.search(r"\b(two|three|four|five|six|2|3|4|5|6)\b", message.lower())
        n = n or {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}.get(m.group(1), int(m.group(1)) if m and m.group(1).isdigit() else 0) if m else n
        kinds = [k for k, pat in (("cycle", r"cycle|loop|flywheel|circular"), ("process", r"step|process|stage|phase"),
                                  ("timeline", r"timeline|roadmap|milestone|by 20\d\d"), ("matrix", r"2x2|matrix|quadrant"),
                                  ("funnel", r"funnel|narrow|conversion"), ("pyramid", r"pyramid|layer|foundation"),
                                  ("kpi", r"kpi|metric|headline number"), ("cards", r"pillar|option|driver|risk|card"))
                 if _re.search(pat, message, _re.I)]
        for k in kinds[:2]:
            for nn in ([n] if n else [3, 4, 5]):
                hits = LX.search(k, nn, 3)
                if hits:
                    lines.append(f"Templates for a {k} of {nn} parts (shape index {hits[0]['key']}): "
                                 + ", ".join(h["id"] for h in hits) + ". Plan the slide with exactly that many parts.")
                    break
    except Exception:                                      # noqa: BLE001, S110 - no index: the layouts below still answer
        pass
    lines.append("Icons only when the user asks for them; then give every step, stage, card, KPI and option one "
                 "concrete noun as its icon (find_icon searches the sets). Use a chart only when numbers prove the title with three or more "
                 "data points; otherwise big numbers, a table or a diagram.")
    for i, sug in enumerate(suggest_layouts(message), 1):
        pr = kb.priors(sug["archetype"], kind)
        ref = pr["reference"]
        def m(k, d=0):
            v = (ref.get(k) or {}).get("median")
            return f"{v:.{d}f}" if isinstance(v, (int, float)) else "?"
        lines.append(f"{i}. {sug['archetype']}: {sug['why']}.")
        lines.append(f"   Reference pages ({kind}): title {m('title_words')} words, body {m('body_words')} words, "
                     f"largest empty block {m('empty_share', 2)} of the body, {m('n_font_sizes')} type sizes.")
        lib = pr.get("library")
        if lib:
            lines.append(f"   Library: {lib['items']} items of this kind, {lib['golden']} in the golden set"
                         + (f"; common forms: {', '.join(lib['subcategories'][:5])}" if lib.get("subcategories") else ""))
        if show and kb.available():
            hits = kb.search(category=(pr["categories"] or [None])[0], golden=True, limit=3)
            for h in hits:
                t = kb.thumbnail(h["id"])
                if t:
                    lines.append(f"   Reference picture (private, do not put in a deliverable): {t}")
    try:                                                   # the layout vault (engines/forge/vault.py)
        from . import vault
        hits = vault.search(message, limit=4)
    except Exception:                                      # noqa: BLE001 - a broken vault never breaks the tool
        hits = []
    if hits:
        lines.append("Layout notes:")
        lines += [f"   [{h['vault']}] {h['name']}: {h['use_when'][:110]}" for h in hits]
    try:                                                   # built-in layouts (shipped specs, every user has them)
        from . import layouts as LY
        built = LY.search(message, limit=3)
    except Exception:                                      # noqa: BLE001
        built = []
    if built:
        lines.append('Built-in layouts (archetype "layout", "layout": id, "slots": {number: text}):')
        for b in built:
            spec = LY.get(b["id"]) or {}
            sl_ = spec.get("slots") or []
            slots = "; ".join(f"{k}: {role} ({holds[:40]}, <= {mw} words)" for k, (role, holds, mw) in
                              enumerate(sl_[:8], 1)) + (f"; ... {len(sl_)} slots in all" if len(sl_) > 8 else "")
            lines.append(f"   {b['id']}: {b['name']}. Use when: {b['use_when'][:90]}. Slots: {slots}")
    lines.append("Pick the one whose structure IS the message; write the slide in that archetype's fields.")
    return "\n".join(lines), False


S = {"type": "string"}
TOOLS = {
    "check_deck": (check_deck, "Check a .pptx against Meshpool's deck rules (opens without repair, native charts, text "
                   "fit, density, action titles, sourced numbers, alt text). Each failure comes as a fix. "
                   "`data_files` and `request` also check the charts against the data.",
                   {"path": S, "slide_count": {"type": "integer"}, "data_files": {"type": "array", "items": S},
                    "request": S}, ["path"]),
    "check_workbook": (check_workbook, "Check an .xlsx after recalculating it against Meshpool's financial-model rules "
                       "(opens without repair, no hardcodes or plugs, no errors or circular references, consistent "
                       "formulas, checks sheet).", {"path": S}, ["path"]),
    "check_document": (check_document, "Check that a .docx, .pptx or .xlsx opens in Office without a repair prompt; "
                       "returns each problem with its part.", {"path": S}, ["path"]),
    "measure_office_file": (measure_office_file, "Measure how a .pptx, .xlsx or .pdf is built (masters, theme, fonts, "
                            "grid, charts, density; formulas vs constants) to reverse-engineer a reference file.",
                            {"path": S, "pages": S}, ["path"]),
    "slide_layouts": (slide_layouts, "Which slide layouts prove a message, with what strong consulting slides of that "
                      "kind measure. Give the slide's action title; `kind`: all, consulting or financial_services.",
                      {"message": S, "kind": S}, ["message"]),
}
