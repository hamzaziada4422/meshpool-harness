"""What the audit of a workbook finds, counted: faults planted in sound workbooks go in, and out comes how many were found, how many were missed and how
often a sound workbook was called wrong, by kind of fault.

    . testkit/swarm_env.sh
    python testkit/audit_exam.py                  Appendix B of the brief: six slips in a small model and in one of 4,698 formulas (about a minute)
    python testkit/audit_exam.py DIR              the cases in DIR
    python testkit/audit_exam.py DIR --only "wrong period" --json out.json      one kind, or one file; the whole result as JSON
    python testkit/audit_exam.py --kinds          the kinds the audit knows, in its own words

Exit code: 0 when all is found and no sound workbook is called wrong, 1 when not, 2 when the list of cases can't be used.

THE FORMAT OF THE CASES. DIR is a folder outside the repository: who builds the audit must not read the cases. It holds the workbooks (.xlsx or .xlsm,
in folders of their own if you like) and one file cases.json, a list with one entry for each sound workbook and one for each planted fault:

    [{"file": "hotel.xlsx", "sound": true},
     {"file": "hotel_03.xlsx", "kind": "wrong period", "where": ["Model!D2"], "fault": "2027 grows from 2025 and not from 2026"},
     {"file": "hotel_04.xlsx", "kind": "hidden row in a sum", "where": ["Costs!B9", "Costs!7:7"], "fault": "row 7 is hidden and in the total"}]

    file    the workbook, by its path inside DIR.
    sound   true: nothing is wrong in it. Leave out kind and where. Give each sound workbook an entry, or its false alarms are not counted.
    kind    the kind of fault. Any words will do, and the table has one line for each. Those of --kinds compare best.
    where   the cells a reader would call the right place: the planted cell first, then any other that is as right, such as the total that takes a hidden
            row in. A cell (Model!D2), a range (Model!B5:D5), a row (Costs!7:7) or a column (Costs!F:F). Naming one of them is enough, so keep the
            list short: a wide range makes a wrong cell count as right. A sheet name with spaces may have its quotes or not.
    fault   one line on what is wrong, for the person who reads what was missed.

Other keys are kept in the result and not used. Two faults in one workbook are two entries with the same file. Save each workbook from Excel or
LibreOffice, or run it through LibreOffice once, so that it holds figures; without them it is worked out here first, and a stale value can't be planted.

HOW IT COUNTS. Each workbook is read twice, from a copy: by the check at the end of a turn (office_finish.check_file, "gate") and by the tool behind
"what's wrong with this?" (sheets/audit.py, "excel_audit").
    found          a fault or a question at one of the cells of `where`. What ends in the log only was told to nobody and is missed.
    missed         nothing said, or said of another cell only. A workbook that is not there or can't be checked is missed too, with the reason.
    false alarm    any fault on a sound workbook. A question on one is counted apart: it may be right to ask, but somebody should read it.
    other words    found at the right cell, but called another kind than the case does. It counts as found; read those lines, as a finding on something
                   else in the same cell is luck.
What is said of other cells in a workbook with a fault is listed in the JSON ("elsewhere") and not counted: it can follow from the fault.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "app") not in sys.path:
    sys.path.insert(0, str(ROOT / "app"))

READERS = ("gate", "excel_audit")
_AT = r"\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?"
_REF = re.compile(rf"((?:'(?:[^']|'')+'|[^\s'!():,;]+)!)?({_AT})(?![\w(])")


class BadList(ValueError):
    """cases.json can't be used as it is; the message says which entry and why."""


# ------------------------------------------------------------------------------------------------ cells
def _sheet(name: str) -> str:
    name = name.strip()
    return (name[1:-1].replace("''", "'") if len(name) > 1 and name[0] == name[-1] == "'" else name).casefold()


def area(ref: str) -> tuple:
    """(sheet, first row, first column, last row, last column) of a cell, a range, a row or a column. ValueError when it is none."""
    from openpyxl.utils import range_boundaries
    sheet, bang, at = str(ref).strip().rpartition("!")
    if not bang or not sheet.strip():
        raise ValueError(f"'{ref}' names no sheet: write Model!D2")
    try:
        c1, r1, c2, r2 = range_boundaries(at.replace("$", "").strip().upper())
    except (ValueError, TypeError):
        raise ValueError(f"'{ref}' is no cell, range, row or column") from None
    return _sheet(sheet), r1 or 1, c1 or 1, r2 or 1 << 20, c2 or 1 << 14


def meets(a: tuple, b: tuple) -> bool:
    return a[0] == b[0] and a[1] <= b[3] and b[1] <= a[3] and a[2] <= b[4] and b[2] <= a[4]


def named(x: dict) -> list:
    """The cells a finding names as its own: `where`, the others it says the same of, and for a rule that has none the cell its sentence begins or
    ends with. A cell that is only mentioned on the way ("C2 is =B2*2") is not one of them."""
    where, text = str(x.get("where") or ""), str(x.get("message") or "")
    sheet = where.rpartition("!")[0]
    if where:
        got = [where, *(x.get("cells") or []), *(x.get("also") or []), *(m[0] for m in _REF.finditer(text.partition(" The same in ")[2]))]
    else:                                               # "Model!B5:C5: 2 cell(s) evaluate to #DIV/0!" or "... does not tie (Checks!B4)"
        first, last = _REF.match(text), re.search(rf"\(([^()]*![^()]*?{_AT})\)\s*$", text)
        got = [m for m in (first and first[0], last and last[1]) if m]
    out = []
    for ref in got:
        try:
            out.append(area(ref if "!" in ref else f"{sheet}!{ref}"))
        except ValueError:
            continue
    return out


# ------------------------------------------------------------------------------------------------ the list
def read_list(folder: Path) -> list:
    """The entries of cases.json, each looked at before the first workbook is opened: an exam that stops halfway, or drops an entry, counts nothing."""
    p = folder / "cases.json"
    try:
        cases = json.loads(p.read_text(encoding="utf-8-sig"))
    except OSError:
        raise BadList(f"there is no cases.json in {folder}") from None
    except ValueError as e:
        raise BadList(f"cases.json is no valid JSON: {e}") from None
    if not isinstance(cases, list) or not cases:
        raise BadList("cases.json must be a list with at least one entry")
    wrong = []
    for n, c in enumerate(cases, 1):
        name = c.get("file") if isinstance(c, dict) else None
        if not isinstance(name, str) or not name.strip():
            wrong.append(f"entry {n} has no file")
        elif not (folder / name).resolve().is_relative_to(folder.resolve()):
            wrong.append(f"entry {n}, {name}: the file is outside the folder")
        elif c.get("sound") is True:
            wrong += [f"entry {n}, {name}: it is sound and has a fault"] if c.get("kind") or c.get("where") else []
        elif not str(c.get("kind") or "").strip() or not isinstance(c.get("where"), list) or not c["where"]:
            wrong.append(f"entry {n}, {name}: a fault needs a kind and a list of cells in where")
        else:
            for ref in c["where"]:
                try:
                    area(ref)
                except ValueError as e:
                    wrong.append(f"entry {n}, {name}: {e}")
    sound = {c["file"] for c in cases if isinstance(c, dict) and c.get("sound") is True and isinstance(c.get("file"), str)}
    wrong += [f"{c['file']} is listed as sound and with a fault" for c in cases if isinstance(c, dict) and c.get("file") in sound and c.get("sound") is not True]
    if wrong:
        raise BadList("; ".join(wrong[:12]) + (f"; and {len(wrong) - 12} more" if len(wrong) > 12 else ""))
    return cases


# ------------------------------------------------------------------------------------------------ the two readers
def _short(x: dict, level: str) -> dict:
    return {"where": x.get("where") or "", "kind": x.get("kind") or x.get("check") or x.get("rule") or "", "level": level, "message": str(x.get("message") or "")[:400],
            "rule": x.get("rule") or "", "effect": x.get("effect"), "cells": named(x)}


def _gate(root: Path, rel: str) -> tuple:
    """(findings, why it could not be checked). Level "log": the gate found it and tells nobody."""
    from meshpool_harness import office_finish as OF
    out = OF.check_file(root, rel, render=False)
    return [_short(x, "log" if x.get("level") == "style" else x["level"]) for x in out["fails"] + out["tell"]], out["error"]


def _audit(root: Path, rel: str) -> tuple:
    from engines.sheets import audit
    got = audit.report(root / rel)
    return [_short(x, x["level"]) for x in got["findings"]], "" if got["opened"] else got["not_checked"][0]["why"]


def look(root: Path, rel: str) -> dict:
    """What both readers say of one workbook: {reader: {"found": [...], "error": str, "s": seconds}}."""
    out = {}
    for name, read in zip(READERS, (_gate, _audit), strict=True):
        t, found, error = time.time(), [], ""
        if not (root / rel).is_file():
            error = "the file is not in the folder"
        else:
            try:
                found, error = read(root, rel)
            except Exception as e:  # noqa: BLE001 - one workbook that breaks a reader is a missed fault, never the end of the exam
                error = f"{type(e).__name__}: {str(e)[:200]}"
        out[name] = {"found": found, "error": error, "s": round(time.time() - t, 1)}
    return out


# ------------------------------------------------------------------------------------------------ counting
def _words(kind: str) -> set:
    small = {"wrong", "a", "an", "the", "of", "in", "or", "and", "that", "is", "it", "its", "to", "too", "from", "for", "as", "one", "another", "on"}
    return {w[:5] for w in re.findall(r"[^\W\d_]+", kind.lower()) if w not in small}


def _same_kind(a: str, b: str) -> bool:
    """Two names of one kind of fault. Two of the audit's own kinds are the same only when they are the same words."""
    from engines.sheets import logic
    if {a, b} <= set(logic.KINDS.values()):
        return a == b
    x, y = _words(a), _words(b)
    return bool(x and y) and 2 * len(x & y) >= min(len(x), len(y))


def _plain(x: dict) -> dict:
    return {k: v for k, v in x.items() if k != "cells"}


def count(cases: list, seen: dict, reader: str) -> dict:
    """One reader's result over all cases, in the form run() gives for the gate."""
    out: dict = {"kinds": {}, "missed": [], "found": [], "other_words": [], "false_alarms": [], "questions_on_sound": [], "elsewhere": [], "not_checked": [], "sound": 0}
    for c in cases:
        got = seen[c["file"]][reader]
        told = [x for x in got["found"] if x["level"] != "log"]
        if c.get("sound") is True:
            if got["error"]:                            # nothing said of a workbook that was not read is no sound workbook left alone
                out["not_checked"].append({"file": c["file"], "why": got["error"]})
                continue
            out["sound"] += 1
            for x in told:
                out["false_alarms" if x["level"] == "fault" else "questions_on_sound"].append({"file": c["file"], **_plain(x)})
            continue
        right = [area(w) for w in c["where"]]
        at = lambda xs: [x for x in xs if any(meets(a, b) for a in x["cells"] for b in right)]  # noqa: B023 - used in this round only
        k = out["kinds"].setdefault(c["kind"], {"found": 0, "missed": 0})
        case = {q: v for q, v in c.items() if q != "sound"}
        hits = sorted(at(told), key=lambda x: (not _same_kind(x["kind"], c["kind"]), x["level"] != "fault"))
        away = [x for x in told if x not in hits]
        if hits:
            k["found"] += 1
            out["found"].append({**case, "level": hits[0]["level"], "said": _plain(hits[0])})
            if not _same_kind(hits[0]["kind"], c["kind"]):
                out["other_words"].append({**case, "said": _plain(hits[0])})
            out["elsewhere"] += [{"file": c["file"], **_plain(x)} for x in away]
        else:
            quiet = at([x for x in got["found"] if x["level"] == "log"])
            k["missed"] += 1
            why = f"not checked: {got['error']}" if got["error"] else "found, but it stays in the log" if quiet else "another cell was named" if away else "nothing was said"
            out["missed"].append({**case, "why": why, "said": [_plain(x) for x in away or quiet]})
    return out


def _one(job: tuple) -> tuple:
    return job[1], look(Path(job[0]), job[1])


def run(folder, only: str = "", jobs: int = 1, say=lambda line: None) -> dict:
    """The exam in `folder`. The keys of count() for the gate, and the same for the audit tool under "audit"; "s": seconds."""
    folder, t = Path(folder), time.time()
    if folder.resolve().is_relative_to(ROOT):
        raise BadList(f"{folder} is inside the repository. Keep the cases outside it, where nobody who builds the audit comes across them")
    cases = read_list(folder)
    if only:
        cases = [c for c in cases if only.casefold() in (c["file"].casefold(), str(c.get("kind") or "").casefold())]
        if not cases:
            raise BadList(f"no entry has the kind or the file '{only}'")
    files, seen = list(dict.fromkeys(c["file"] for c in cases)), {}
    with tempfile.TemporaryDirectory(prefix="audit-exam-") as tmp:
        root = Path(tmp) / "work"                       # copies, all together: a workbook may link to the one beside it. The list stays behind
        shutil.copytree(folder, root, ignore=shutil.ignore_patterns("cases.json", "~$*"))
        if jobs > 1 and len(files) > 1:
            from concurrent.futures import ProcessPoolExecutor
            with ProcessPoolExecutor(jobs) as pool:
                for rel, got in pool.map(_one, [(str(root), f) for f in files]):
                    seen[rel] = got
                    say(f"{len(seen)}/{len(files)} {rel}")
        else:
            for rel in files:
                seen[rel] = look(root, rel)
                say(f"{len(seen)}/{len(files)} {rel}")
    return {**count(cases, seen, "gate"), "audit": count(cases, seen, "excel_audit"), "files": len(files), "s": round(time.time() - t, 1),
            "seconds": {f: {r: seen[f][r]["s"] for r in READERS} for f in files}}


# ------------------------------------------------------------------------------------------------ the result, readable
def _sum(got: dict) -> tuple:
    return sum(k["found"] for k in got["kinds"].values()), sum(k["missed"] for k in got["kinds"].values())


def _line(x: dict) -> str:
    text = " ".join(x["message"].split())
    return f"[{x['level']}, {x['kind']}] {'' if x['where'] and x['where'] in text else x['where'] + ' '}{text[:200]}".replace("]  ", "] ")


def table(got: dict) -> str:
    """The counts by kind, then every miss, false alarm and question on a sound workbook in a line of its own."""
    both = (("gate", got), ("excel_audit", got.get("audit") or {"kinds": {}, "missed": [], "found": [], "other_words": [], "false_alarms": [], "questions_on_sound": [], "not_checked": [], "sound": 0}))
    level = {r: Counter((x["kind"], x["level"]) for x in g["found"]) for r, g in both}
    other = {r: Counter(x["kind"] for x in g["missed"] if x["why"] == "another cell was named") for r, g in both}
    wide = max([len(k) for k in got["kinds"]] + [len("kind of fault")]) + 2
    head = "".join(f"{h:>9}" for h in ("found", "missed", "fault", "question", "cell off"))
    out = [f"{'':<{wide}}{'gate':<47}excel_audit", f"{'kind of fault':<{wide}}{head}  {head}"]

    def row(name, n) -> str:
        return f"{name:<{wide}}" + "  ".join("".join(f"{v:>9}" for v in n[r]) for r in READERS)
    rows = {}
    for kind in got["kinds"]:
        rows[kind] = {r: (*(g["kinds"].get(kind, {}).get(w, 0) for w in ("found", "missed")), level[r][kind, "fault"], level[r][kind, "question"], other[r][kind]) for r, g in both}
        out.append(row(kind, rows[kind]))
    if len(rows) > 1:
        out.append(row("all", {r: [sum(v[r][i] for v in rows.values()) for i in range(5)] for r in READERS}))
    out += ["", "found: at the right cell, as a fault that goes back or a question to the person. cell off: missed, and another cell was named instead."]
    if rows:
        out.append("Found: " + "; ".join(f"{r} {a} of {a + b} ({100 * a / (a + b):.0f}%)" for r, g in both for a, b in [_sum(g)] if a + b))
    out.append("False alarms (a fault on a sound workbook): " + "; ".join(f"{r} {len(g['false_alarms'])} on {len({x['file'] for x in g['false_alarms']})} of {g['sound']}" for r, g in both))
    out.append("Questions on a sound workbook: " + "; ".join(f"{r} {len(g['questions_on_sound'])}" for r, g in both))
    for r, g in both:
        for title, key in (("false alarms", "false_alarms"), ("questions on sound workbooks", "questions_on_sound")):
            if g[key]:
                out += ["", f"{r}, {title}", *[f"  {x['file']}: {_line(x)}" for x in g[key]]]
        if g["missed"]:
            out += ["", f"{r}, missed"]
            for x in g["missed"]:
                out.append(f"  {x['file']}: {x['kind']} at {', '.join(x['where'])}{'. ' + str(x['fault']) if x.get('fault') else ''}. {x['why'][:1].upper()}{x['why'][1:]}.")
                out += [f"      {_line(y)}" for y in x["said"][:4]] + ([f"      and {len(x['said']) - 4} more"] if len(x["said"]) > 4 else [])
        if g["other_words"]:
            out += ["", f"{r}, found at the right cell in other words (read them: is it the same fault?)", *[f"  {x['file']}: {x['kind']} at {', '.join(x['where'])}: {_line(x['said'])}" for x in g["other_words"]]]
        if g["not_checked"]:
            out += ["", f"{r}, sound workbooks that could not be checked, so they are not counted as left alone", *[f"  {x['file']}: {x['why']}" for x in g["not_checked"]]]
    return "\n".join(out)


def passed(got: dict) -> bool:
    return not any(g[k] for g in (got, got["audit"]) for k in ("missed", "false_alarms", "not_checked"))


# ------------------------------------------------------------------------------------------------ Appendix B
KIND_OF = {"typed over a formula": "typed over a formula", "total skips a line": "total that skips a line", "growth from the wrong year": "wrong period",
           "sign flipped in one year": "wrong sign"}


def appendix_b(folder, jobs: int = 1, say=lambda line: None) -> dict:
    """Appendix B of the brief, written into `folder` (new or empty) as cases and run: the small model letter for letter, and the same six slips in a large one.
    The large model has each slip in the last forecast year, where a row has the least to compare with."""
    folder = Path(folder)
    sys.path.insert(0, str(ROOT / "app" / "tests"))     # the workbooks of the audit's own tests
    try:
        import audit_books as A
    finally:
        sys.path.remove(str(ROOT / "app" / "tests"))
    folder.mkdir(parents=True, exist_ok=True)
    cases = []
    for size, make, slips in (("small", A.small, {n: s for n, s in A.SLIPS.items()}), ("large", A.big, {n: s[len(s) // 2] for n, s in A.BIG_SLIPS.items() if n != "25 typed for 25%"})):
        make().save(folder / f"{size}.xlsx")
        cases.append({"file": f"{size}.xlsx", "sound": True})
        for n, (name, slip) in enumerate(slips.items(), 1):
            A.plant(make(), slip).save(folder / f"{size}_{n}.xlsx")
            kind = KIND_OF.get(name) or ("percentage typed as a whole number" if "typed for" in name else "label says one thing and the cell holds another")
            cases.append({"file": f"{size}_{n}.xlsx", "kind": kind, "where": [f"{slip[0]}!{slip[1]}"], "fault": f"{name}, {size} model: {slip[2]}"})
    (folder / "cases.json").write_text(json.dumps(cases, indent=1), encoding="utf-8")
    return run(folder, jobs=jobs, say=say)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", help="the folder with cases.json; without it, Appendix B")
    ap.add_argument("--only", default="", help="one kind of fault, or one file")
    ap.add_argument("--jobs", type=int, default=2, help="workbooks looked at side by side (default 2)")
    ap.add_argument("--json", help="write the whole result to this file")
    ap.add_argument("--kinds", action="store_true", help="print the kinds the audit knows")
    a = ap.parse_args(argv)
    if a.kinds:
        from engines.sheets import logic
        print("\n".join(dict.fromkeys(logic.KINDS.values())))
        return 0
    os.environ.setdefault("MESHPOOL_HOME", tempfile.mkdtemp(prefix="audit-exam-home-"))       # never the data folder of the app somebody uses
    say = lambda line: print(line, file=sys.stderr, flush=True)
    try:
        if a.folder:
            got = run(a.folder, a.only, a.jobs, say)
        else:
            with tempfile.TemporaryDirectory(prefix="appendix-b-") as d:
                got = appendix_b(d, a.jobs, say)
    except BadList as e:
        print(f"The exam was not run: {e}.", file=sys.stderr)
        return 2
    if a.json:
        Path(a.json).write_text(json.dumps(got, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(table(got))
    from meshpool_harness.xl_functions import version
    print(f"\n{got['files']} workbook{'' if got['files'] == 1 else 's'} in {got['s']} s. {version() or 'No LibreOffice here: nothing was recalculated'}.")
    return 0 if passed(got) else 1


if __name__ == "__main__":
    sys.exit(main())
