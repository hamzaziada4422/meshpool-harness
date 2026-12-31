"""A file that carries on one the person already has: next month's slides made from last month's, a model with two cells
put right. Its look is the person's. What the checks find in it and in the file it comes from alike is no fault of this
work: it is told in one line and never sent back.

December 2026, monthly slides: the October deck was copied and its figures changed, right, in two steps. check_deck then
asked for the empty half of the person's own slide to be filled, a new title and a source line, and the finished deck went
to the slides engine for forty more calls.

Compared by where things stand, not by words: any language, any file name."""
from __future__ import annotations

import re
from pathlib import Path

_SENT = re.compile(r"(?:saved at: |[:,] )(/[^\n\]]+?\.(?:pptx|xlsx|xlsm)|[A-Za-z]:\\[^\n\]]+?\.(?:pptx|xlsx|xlsm))", re.I)
_SAME = 0.6                                           # this share of the old file's parts stands where it stood
_SIZES: dict = {}                                     # the same -> the size of its text, by slide and shape
_FOUND: dict = {}                                     # (path, size, time) -> what the check says of the person's own file


def named_in(words: str) -> list[Path]:
    """The Office files the notes on the person's messages name."""
    return list(dict.fromkeys(Path(m) for m in _SENT.findall(str(words or ""))))


def _parts(p: Path) -> set:
    if p.suffix.lower() == ".pptx":
        from pptx import Presentation
        return {(i, s.shape_type, s.left, s.top, s.width) for i, sl in enumerate(Presentation(str(p)).slides) for s in sl.shapes}
    from openpyxl import load_workbook
    wb = load_workbook(str(p), read_only=True)
    try:
        return {(ws.title, c.coordinate, c.value) for ws in wb.worksheets for row in ws.iter_rows(max_row=80, max_col=20)
                for c in row if isinstance(c.value, str) and not c.value.startswith("=")}
    finally:
        wb.close()


def base_of(path, sent=()) -> Path | None:
    """The person's file this one was made from: one they sent, or an older one beside it."""
    p = Path(path)
    ext = p.suffix.lower()
    try:
        born = p.stat().st_mtime
        near = [q for q in p.parent.glob(f"*{ext}") if q.stat().st_mtime < born and not q.name.startswith(("~$", "."))][:12]
    except OSError:
        return None
    mine, best = None, (0.0, None)
    for q in [q for q in map(Path, sent or ()) if q.suffix.lower() == ext] + near:
        try:
            if q.resolve() == p.resolve() or not q.is_file() or q.stat().st_size > 30_000_000:
                continue
            mine = _parts(p) if mine is None else mine
            old = _parts(q)
            share = len(old & mine) / len(old) if len(old) >= 3 else 0.0
        except Exception:  # noqa: BLE001, S112 - a file that can't be read is no base
            continue
        if share >= _SAME and share > best[0]:
            best = (share, q)
    return best[1]


def _key(f: dict) -> tuple:
    """A finding without its figures and quoted words: the same place, the same thing. A size of text keeps its figure:
    smaller than the person's own is new. So do two values of one figure: another pair is another fault."""
    said = str(f.get("message") or "") if f.get("check") in ("font_below_minimum", "two_values") else re.sub(r"\"[^\"]*\"|'[^']*'|[-+(]?\d[\d.,:x%)]*", "", str(f.get("message") or ""))
    return f.get("rule"), f.get("check"), f.get("slide"), f.get("shape"), f.get("sheet"), f.get("cell"), " ".join(said.split())


# Only how it looks. What is wrong with a figure, what is cut off or overlaps, and a file that does not open are told
# whoever made it.
_LOOK = {"P4", "P6", "P7", "P9", "P10", "P11", "P12", "P15", "P17", "P18", "P19", "P20", "P21", "P26", "P30", "P32", "P39", "P41",
         "X1", "X2", "X4", "X9", "X10"}
_LOOK_CHECKS = {"font_below_minimum", "no_source_line", "source_position", "no_provenance", "left_edges", "outside_margin", "no_checks_sheet", "no_master_flag",
                "off_slide"}


# What is wrong with a deck whoever drew it: it does not open, text is cut off or cannot be read, a chart does not hold its
# data, a total does not add up, it is not what was asked for. Everything else in the deck rules is the slides engine's own
# house style (its grid, archetypes, outline nodes, "fill the empty block"). A finished deck the model had drawn itself was
# sent back with 70 of those, none of them a fault (26 Dec 2026). None: every check of the rule.
WRONG = {"P0": None, "P1": None, "P2": None, "P3": {"table_as_picture"}, "P5": {"text_overflow", "autogrow_off_slide", "smaller_than_own"},
         "P13": {"gap_marker"}, "P14": {"football_field_empty"}, "P16": {"slide_count"}, "P22": None, "P24": {"empty_box"},
         "P25": {"cut_sentence"}, "P28": None, "P33": None, "P34": None, "P35": None, "P36": None, "P38": None, "P42": None, "P43": None}


def not_engine_made(path, jobs=None) -> bool:
    """No plan of the slides engine lies with this deck, and none of the chat's runs (jobs: their folder) made it."""
    from .integrity import sidecar_path
    if sidecar_path(path, "storyline") or sidecar_path(path, "provenance"):
        return False
    try:
        from .engine import source_run
        return not (jobs and source_run(path, jobs))
    except Exception:  # noqa: BLE001 - unknown: held to the whole list, as before
        return False


def wrong(f: dict) -> bool:
    return f.get("rule") in WRONG and (WRONG[f["rule"]] is None or f.get("check") in WRONG[f["rule"]])


def without_their_pages(path, failures: list) -> list:
    """Without what is said of slides that are pages of the person's PDF, unchanged (deck_add.stamp): a label on a line of their own
    chart is no fault of this work, and they were told to move words apart that they had put there. Whether the file opens and whether
    two slides agree is still said."""
    if not any(f.get("status") == "fail" and f.get("slide") for f in failures):
        return failures
    try:
        from meshpool_harness.deck_add import as_in_the_pdf
        theirs = as_in_the_pdf(path)
    except Exception:  # noqa: BLE001 - then every slide is looked at
        return failures
    return [f for f in failures if f.get("status") != "fail" or f.get("slide") not in theirs or f.get("rule") in ("P0", "P42", "P43")]


def _sizes(m: dict) -> dict:
    """(slide, shape) -> its smallest text, in points."""
    return {(s["n"], sh["name"]): min(z) for s in m.get("slides") or [] for sh in s["shapes"]
            if (z := [p["size"] for p in sh.get("paras") or [] if p.get("size")])}


def past_edge(m: dict) -> list[tuple]:
    """(slide, shape, sentence) for words, tables and charts that reach past the edge of the slide. A picture may."""
    W, H = m["slide_size_in"]
    out = []
    for s in m["slides"]:
        for sh in s["shapes"]:
            if sh.get("depth") or sh.get("x") is None or not (sh.get("paras") or sh.get("kind") == "graphicFrame"):
                continue
            by = max(-sh["x"], -sh["y"], sh["x"] + sh["w"] - W, sh["y"] + sh["h"] - H)
            if by > 0.1:
                out.append((s["n"], sh["name"], f"Slide {s['n']}, {sh['name']}: it reaches {by:.1f}in past the edge of the slide."))
    return out


def raw_cells(path) -> dict:
    """{(sheet, "B7"): what is typed in it, formula or value}"""
    from openpyxl import load_workbook
    return {(ws.title, c.coordinate): c.value for ws in load_workbook(str(path)).worksheets for row in ws.iter_rows() for c in row if c.value is not None}


def theirs(path, sent) -> tuple:
    """(the workbook they sent that this one was made from, the cells that stand in it as they do here), (None, set()) when there is none. A file
    beside it may be an earlier try of the same work, so it doesn't count."""
    old = base_of(path, sent) if sent else None
    if old is None or old not in [Path(q) for q in sent]:
        return None, set()
    was, now = raw_cells(old), raw_cells(path)
    return old, {k for k, v in now.items() if k in was and was[k] == v}


def slips(path, kept: set) -> list[dict]:
    """Numbers typed over one formula of a row, in cells the person's own file has too: to tell them about, not to mend unasked."""
    from openpyxl.utils import coordinate_to_tuple, get_column_letter

    from engines.forge.validate_xlsx import _label, _r1c1
    now, out = raw_cells(path), []
    for sheet, at in kept:
        v = now[(sheet, at)]
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        r, c = coordinate_to_tuple(at)
        beside = [now.get((sheet, f"{get_column_letter(c + d)}{r}")) for d in (-1, 1)] if c > 1 else []
        if len(beside) == 2 and all(isinstance(x, str) and x.startswith("=") for x in beside) and _r1c1(beside[0], r, c - 1) == _r1c1(beside[1], r, c + 1):
            out.append((sheet, at, r, v, beside[0]))
    if not out or len(out) > 5:                            # a whole block typed in is how they work, not a slip
        return []
    from openpyxl import load_workbook
    wb = load_workbook(str(path))
    return [{"where": f"{s}!{at}", "message": f"{s}!{at}, '{_label(wb[s], r)}': {v:,.6g} is typed between formulas like {f[:60]}."} for s, at, r, v, f in sorted(out)]


def _workbook(path, res: dict, sent) -> None:
    """Out of res["failures"]: what is said of cells the person's own workbook has, unchanged."""
    if not any(f.get("status") == "fail" and f.get("cell") for f in res.get("failures", [])):
        return
    old, kept = theirs(path, sent)
    if old is None:
        return
    rest = []
    for f in res["failures"]:
        at = [str(c) for c in (f.get("cells") or [f.get("cell")]) if c]
        at = [(c.rpartition("!")[0].strip("'") or f.get("sheet"), c.rpartition("!")[2]) for c in at]
        if f.get("status") != "fail" or not at or f.get("rule") not in ("X1", "X2", "X8", "X9", "X10", "X14") or not all(k in kept for k in at):
            rest.append(f)
    res["failures"] = rest


def leave_out(path, res: dict, sent, look, drawn: bool = False) -> str:
    """Takes out of res["failures"] what the person's own file has too. sent: the files they sent in this chat. look(path) -> the same check's result for that
    file, drawn: with its pages drawn. Returns the line that says so, "" when the file comes from none of theirs."""
    if Path(path).suffix.lower() in (".xlsx", ".xlsm"):
        _workbook(path, res, sent)
    fails = [f for f in res.get("failures", []) if f.get("status") == "fail" and (f.get("rule") in _LOOK or f.get("check") in _LOOK_CHECKS)]
    deck = Path(path).suffix.lower() == ".pptx" and (res.get("measurement") or {}).get("slide_size_in")
    old = base_of(path, sent) if fails or deck else None
    if old is None:
        return ""
    st = old.stat()
    at = (str(old), st.st_size, st.st_mtime, bool(drawn))
    if at not in _FOUND:
        try:
            from meshpool_harness.checks import off_record
        except ImportError:                                # the engine used by itself: nothing books
            from contextlib import nullcontext as off_record
        with off_record():
            got = look(str(old))
        _FOUND[at] = {_key(f) for f in got.get("failures", []) if f.get("status") == "fail"} | {
            _key({"rule": "P1", "check": "off_slide", "slide": n, "shape": name, "message": said})
            for n, name, said in (past_edge(got["measurement"]) if (got.get("measurement") or {}).get("slide_size_in") else ())}
        _SIZES[at] = _sizes(got.get("measurement") or {})
    if deck:
        for (n, name), pt in _sizes(res["measurement"]).items():
            was = _SIZES[at].get((n, name), 0)
            if pt <= was - 2 and pt < 12:                              # squeezed to fit: the person's own text is larger there
                res["failures"].append({"rule": "P5", "check": "smaller_than_own", "status": "fail", "severity": "error", "fix_scope": "content", "slide": n, "shape": name,
                                        "message": f"Slide {n}, {name}: the text is {pt:g}pt, in {old.name} it is {was:g}pt. Fewer words at the size it had."})
                res.setdefault("rules", {})["P5"] = "fail"
    same = [f for f in fails if _key(f) in _FOUND[at]]
    if not same:
        return ""
    gone = {id(f) for f in same}
    res["failures"] = [f for f in res["failures"] if id(f) not in gone]
    left = {f.get("rule") for f in res["failures"] if f.get("status") == "fail"}
    for r in {f.get("rule") for f in same} - left:
        if (res.get("rules") or {}).get(r) == "fail":
            res["rules"][r] = "pass"
    return (f"\nThis file follows {old.name}. What is left out here stands the same way there ({len(same)}: layout, titles, typed "
            "cells). That is the person's own way of doing it: leave it, unless they asked for a new look.")
