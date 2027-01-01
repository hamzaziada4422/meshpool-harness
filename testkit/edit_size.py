"""How long one change of a large workbook takes, how much memory, and whether its stored results are still there.

    python testkit/edit_size.py                      60 tabs, 1 million cells, 100,000 formulas: one set_cell, one add_row, one insert_columns
    python testkit/edit_size.py --book ledger        one tab of 120,000 lines
    python testkit/edit_size.py --only set_cell,driver --cells 200000 --check

Each step runs in a process of its own on a fresh copy, with no more address space than --limit GB (what a laptop with 8 GB has left), and the memory of that
process and of the LibreOffice it starts is measured together. --check calculates the whole result anew with LibreOffice and compares every stored result."""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
STEPS = {"bank": {
    "set_cell": {"op": "set_cell", "sheet": "Unit 5", "cell": "B7", "value": 25},                                 # four formulas rest on it
    "add_row": {"op": "add_row", "sheet": "Unit 5", "values": ["Late item", 1, 2, 3, 4, 5, 6, 7, 8]},
    "insert_columns": {"op": "insert_columns", "sheet": "Unit 5", "column": "D"},
    "driver": {"op": "set_cell", "sheet": "Inputs", "cell": "B2", "value": 1.1},                                  # every formula rests on it
    "far": {"op": "insert_rows", "sheet": "Inputs", "row": 2},                                                    # every formula names the sheet
}, "ledger": {
    "set_cell": {"op": "set_cell", "sheet": "Ledger", "cell": "C60000", "value": 25},
    "insert_columns": {"op": "insert_columns", "sheet": "Ledger", "column": "D"},
    "add_row": {"op": "add_row", "sheet": "Ledger", "values": ["Late item", 1, 2, 3, 4, 5, 6]},
}}


def _file(out: Path, sheets: list, texts: list) -> None:
    """[(title, rows)], a row is a list of its cells' (reference, attributes, inside)."""
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        kinds = "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(sheets) + 1))
        z.writestr("[Content_Types].xml", HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   f'<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>{kinds}</Types>')
        rel = "http://schemas.openxmlformats.org/package/2006/relationships"
        z.writestr("_rels/.rels", f'{HEAD}<Relationships xmlns="{rel}"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/_rels/workbook.xml.rels", f'{HEAD}<Relationships xmlns="{rel}">' + "".join(f'<Relationship Id="rId{i}" Type="{REL}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
                   + f'<Relationship Id="rIdS" Type="{REL}/styles" Target="styles.xml"/><Relationship Id="rIdT" Type="{REL}/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'{HEAD}<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>' + "".join(f'<sheet name="{t}" sheetId="{i}" r:id="rId{i}"/>' for i, (t, _) in enumerate(sheets, 1))
                   + '</sheets><definedNames><definedName name="Rate">Inputs!$B$2</definedName></definedNames><calcPr calcId="191029"/></workbook>')
        z.writestr("xl/styles.xml", f'{HEAD}<styleSheet xmlns="{MAIN}"><fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill>'
                   '<fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" '
                   'fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="4" fontId="0" fillId="0" borderId="0" xfId="0" '
                   'applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
        z.writestr("xl/sharedStrings.xml", f'{HEAD}<sst xmlns="{MAIN}" count="{len(texts)}" uniqueCount="{len(texts)}">' + "".join(f"<si><t>{t}</t></si>" for t in texts) + "</sst>")
        for i, (_, rows) in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", f'{HEAD}<worksheet xmlns="{MAIN}" xmlns:r="{REL}"><sheetData>' + "".join(
                f'<row r="{r}">' + "".join(f'<c r="{c}{r}"{a}>{x}</c>' for c, a, x in cells) + "</row>" for r, cells in enumerate(rows, 1)) + "</sheetData></worksheet>")


def _text(texts: dict, t: str) -> tuple:
    return ' t="s"', f"<v>{texts.setdefault(t, len(texts))}</v>"


def bank(out: Path, cells: int, tabs: int = 60) -> None:
    """Inputs, a tab for each unit whose last column works each line out, and a summary of their totals. Every line rests on one rate."""
    n, texts, rate = cells // (tabs - 2) // 10, {}, 1.05
    sheets, totals = [("Inputs", [[("A", *_text(texts, "Input")), ("B", *_text(texts, "Value"))], [("A", *_text(texts, "Rate")), ("B", "", f"<v>{rate}</v>")]])], []
    for k in range(tabs - 2):
        rows, whole = [[(c, *_text(texts, t)) for c, t in zip("ABCDEFGHIJ", ("Item", "Units", "Price", "Cost", "Q1", "Q2", "Q3", "Q4", "Extra", "Result"), strict=True)]], 0.0
        for r in range(2, n):
            v = [r % 97, 1.5 + k % 7, r % 13, *((r * i + k) % 31 / 4 for i in range(1, 6))]
            got = (v[0] * v[1] - v[2]) * rate
            whole += got
            rows.append([("A", *_text(texts, f"Item {r}"))] + [(c, ' s="1"', f"<v>{x!r}</v>") for c, x in zip("BCDEFGHI", v, strict=True)] + [("J", ' s="1"', f"<f>(B{r}*C{r}-D{r})*Inputs!$B$2</f><v>{got!r}</v>")])
        rows.append([("A", *_text(texts, "Total")), ("J", ' s="1"', f"<f>SUM(J2:J{n - 1})</f><v>{whole!r}</v>")])
        totals.append(whole)
        sheets.append((f"Unit {k + 1}", rows))
    rows = [[("A", *_text(texts, "Unit")), ("B", *_text(texts, "Result"))]]
    rows += [[("A", *_text(texts, f"Unit {k}")), ("B", ' s="1"', f"<f>'Unit {k}'!J{n}</f><v>{t!r}</v>")] for k, t in enumerate(totals, 1)]
    rows.append([("A", *_text(texts, "All")), ("B", ' s="1"', f"<f>SUM(B2:B{len(totals) + 1})</f><v>{sum(totals)!r}</v>")])
    _file(out, [*sheets, ("Summary", rows)], list(texts))


def ledger(out: Path, lines: int = 120_000) -> None:
    """One long list with an amount worked out in each line and a few sums over it."""
    texts, whole = {}, 0.0
    rows = [[(c, *_text(texts, t)) for c, t in zip("ABCDEFGH", ("Entry", "Units", "Price", "Fee", "Tax", "Paid", "Ref", "Amount"), strict=True)]]
    for r in range(2, lines + 2):
        v = [r % 97, 1.5 + r % 7, r % 13, r % 5, r % 3, r]
        got = v[0] * v[1] - v[2]
        whole += got
        rows.append([("A", *_text(texts, f"Entry {r % 5000}"))] + [(c, ' s="1"', f"<v>{x!r}</v>") for c, x in zip("BCDEFG", v, strict=True)] + [("H", ' s="1"', f"<f>B{r}*C{r}-D{r}</f><v>{got!r}</v>")])
    top = [[("A", *_text(texts, "Rate")), ("B", "", "<v>1</v>")], [("A", *_text(texts, "Rate")), ("B", "", "<v>1</v>")]]
    _file(out, [("Inputs", top), ("Ledger", rows), ("Summary", [[("A", *_text(texts, "All")), ("B", ' s="1"', f"<f>SUM(Ledger!H2:H{lines + 1})</f><v>{whole!r}</v>")]])], list(texts))


_CELL = re.compile(rb'<c r="([A-Z]+\d+)"[^>]*>(?:(?!</c>).)*?<f(?:(?!</c>).)*</c>', re.DOTALL)


def results(p: Path) -> dict:
    """{(part, cell): the text of its stored result, "" for none} of every formula, read from the file's own text."""
    out = {}
    with zipfile.ZipFile(p) as z:
        for n in z.namelist():
            if n.startswith("xl/worksheets/sheet"):
                for m in _CELL.finditer(z.read(n)):
                    v = re.search(rb"<v>([^<]*)</v>", m[0])
                    out[n, m[1].decode()] = v[1].decode() if v else ""
    return out


def _compare(p: Path, work: Path) -> str:
    """Every stored result against LibreOffice's own calculation of the whole workbook."""
    bare = work / "bare.xlsx"
    with zipfile.ZipFile(p) as z, zipfile.ZipFile(bare, "w", zipfile.ZIP_DEFLATED) as o:
        for n in z.namelist():
            data = z.read(n)
            o.writestr(n, re.sub(rb"(</f>)<v>[^<]*</v>", rb"\1", data) if n.startswith("xl/worksheets/sheet") else data)
    sys.path.insert(0, str(APP))
    from meshpool_harness import lo_run, office_runtime
    from meshpool_harness import xl_values as XV
    prof = work / "profile"
    XV._recalc_profile(prof)
    lo_run.run_soffice([office_runtime.find_soffice(), f"-env:UserInstallation={prof.as_uri()}", "--headless", "--calc", "--norestore", "--convert-to", "xlsx", "--outdir", str(work / "full"), str(bare)], 900)
    got, want = results(p), results(work / "full" / "bare.xlsx")
    same = lambda a, b: abs(float(a) - float(b)) <= 1e-9 * max(1, abs(float(a)))
    other = [k for k, v in want.items() if got.get(k) and not same(got[k], v)]
    return f"{len(want) - len(other)} of {len(want)} stored results equal LibreOffice's own calculation of the whole" + (f"; other: {other[:5]}" if other else "")


def one(book: Path, step: dict, parts: bool) -> dict:
    """The step in this process."""
    os.chdir(book.parent)
    sys.path.insert(0, str(APP))
    from meshpool_harness.agent import office_mcp_server as O
    O._project = lambda: book.parent
    if parts:
        import cProfile
        import pstats
        prof = cProfile.Profile()
        prof.enable()
    t = time.time()
    msg, err = O.edit_office_file(book.name, [step])
    took = time.time() - t
    if parts:
        prof.disable()
        pstats.Stats(prof, stream=sys.stderr).sort_stats("cumulative").print_stats(70)
    return {"seconds": round(took, 1), "error": err, "reply": msg}


def _watched(cmd: list, env: dict) -> tuple:
    """(return code, out, err, peak MB of the process, peak MB with everything it started) of a run."""
    import psutil
    with tempfile.TemporaryFile("w+") as out, tempfile.TemporaryFile("w+") as err:
        run = subprocess.Popen(cmd, stdout=out, stderr=err, text=True, env=env)
        me, mine, whole = psutil.Process(run.pid), 0, 0
        while run.poll() is None:
            try:
                a = me.memory_info().rss
                rest = 0
                for p in me.children(recursive=True):
                    with contextlib.suppress(psutil.Error):
                        rest += p.memory_info().rss
                mine, whole = max(mine, a), max(whole, a + rest)
            except psutil.Error:
                break
            time.sleep(.25)
        code = run.wait()
        out.seek(0)
        err.seek(0)
        return code, out.read(), err.read(), mine >> 20, whole >> 20


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--book", choices=STEPS, default="bank")
    a.add_argument("--cells", type=int, default=1_000_000)
    a.add_argument("--only", default="set_cell,add_row,insert_columns")
    a.add_argument("--limit", type=float, default=5, help="GB of address space for each process")
    a.add_argument("--check", action="store_true", help="calculate the whole result anew and compare all")
    a.add_argument("--profile", action="store_true")
    a.add_argument("--work", help="a folder to keep the books in")
    a.add_argument("--run", nargs=2, help=argparse.SUPPRESS)
    o = a.parse_args()
    if o.run:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (int(o.limit * 2 ** 30),) * 2)
        print(json.dumps(one(Path(o.run[0]), json.loads(o.run[1]), o.profile)))
        return 0
    work = Path(o.work or tempfile.mkdtemp(prefix="edit-size-"))
    work.mkdir(parents=True, exist_ok=True)
    try:
        first = work / f"{o.book}-{o.cells}.xlsx"
        if not first.exists():
            bank(first, o.cells) if o.book == "bank" else ledger(first, o.cells // 8)
        had = results(first)
        print(f"{o.book}: {first.stat().st_size >> 20} MB, {len(had):,} formulas, {sum(not v for v in had.values()):,} without a result", flush=True)
        for name in o.only.split(","):
            (work / name).mkdir(exist_ok=True)
            p = work / name / "book.xlsx"
            shutil.copy(first, p)
            env = {**os.environ, "MH_LO_SHARED": "0"}                                                               # its own LibreOffice, so that its memory is counted
            code, out, err, mine, whole = _watched([sys.executable, __file__, "--limit", str(o.limit), *(["--profile"] if o.profile else []), "--run", str(p), json.dumps(STEPS[o.book][name])], env)
            if o.profile:
                print(err[-11000:])
            if code or not out.strip():
                print(f"{name}: failed\n{err[-2000:]}", flush=True)
                continue
            got, now = json.loads(out.strip().splitlines()[-1]), results(p)
            print(f"{name}: {got['seconds']} s, {mine} MB, {whole} MB with LibreOffice; {sum(not v for v in now.values()):,} of {len(now):,} results blank after\n    {got['reply'][:900]}", flush=True)
            if o.check:
                print("    " + _compare(p, work / name), flush=True)
            if not o.work:
                shutil.rmtree(work / name)
    finally:
        if not o.work:
            shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
