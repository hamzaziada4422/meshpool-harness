"""How long an Excel tool takes on a large workbook, and how much memory it and every program it starts hold together. No model is called.

    source testkit/swarm_env.sh
    python testkit/excel_size.py make big.xlsx                          60 tabs, 1,000,000 filled cells, 99,960 formulas, figures stored
    python testkit/excel_size.py run big.xlsx whatif map cases template  one after the other, each stopped at 8 GB or 600 seconds
    python testkit/excel_size.py run big.xlsx whatif --gb 4 --sets "Inputs!B2=0.04"

The limit acts like one: the programs are found by a mark in their environment, also those that a program left behind, their memory is added up
four times a second (PSS, so a shared library counts once) and they are stopped when it is more. Linux only."""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
TABS, MONTHS, FORMULAS, CELLS = 60, 24, 99_960, 1_000_000


def make(path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter as L
    sys.path.insert(0, str(APP))
    from engines.sheets import qa
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Inputs")
    inputs = [("Growth a month", 0.01), ("Price rise a month", 0.002), ("Cost share", 0.62), ("Tax rate", 0.225)]
    ws.append(["Input", "Value"])
    for r in inputs:
        ws.append(r)
    units, last = TABS - 2, L(MONTHS + 1)
    lines, left = 68, FORMULAS - 2 - units                             # 68 lines of 25 formulas on each unit; what is missing to the number goes below
    each, cells = lines * (MONTHS + 1), 10 + 2 * units + 6
    rest = left - units * each
    data = (CELLS - cells - units * (each + lines + MONTHS + 2) - 2 * rest) // units
    for u in range(units):
        ws = wb.create_sheet(f"Unit {u + 1}")
        ws.append(["EUR thousand", *[f"2027-{m:02}" if m < 13 else f"2028-{m - 12:02}" for m in range(1, MONTHS + 1)], "Total"])
        top = lines + 4                                               # the bookings of the unit stand under its plan
        for i in range(lines):
            r, k = i + 2, i % 4
            row = [f"{('Sales', 'Costs', 'Tax', 'Net')[k]} {i // 4 + 1}"]
            for c in range(2, MONTHS + 2):
                at = L(c)
                row.append((f"=SUM({at}{top + i // 4 * 10}:{at}{top + i // 4 * 10 + 9})*(1+Inputs!$B$2)*(1+Inputs!$B$3)" if k == 0 else f"=-{at}{r - 1}*Inputs!$B$4" if k == 1 else
                            f"=-MAX(0,{at}{r - 2}+{at}{r - 1})*Inputs!$B$5" if k == 2 else f"=SUM({at}{r - 3}:{at}{r - 1})"))
            ws.append(row + [f"=SUM(B{r}:{last}{r})"])
        ws.append([])
        ws.append(["Bookings"])
        n = data + (CELLS - cells - units * (each + lines + MONTHS + 2) - 2 * rest - data * units if u == units - 1 else 0) - 1
        for i in range(0, n, MONTHS + 1):
            many = min(MONTHS + 1, n - i)
            ws.append([f"Booking {i // (MONTHS + 1) + 1}", *[round(100 + (i * 7 + c * 13 + u) % 900 + 0.25, 2) for c in range(many - 1)]])
        for i in range(rest // units + (u < rest % units)):
            ws.append([f"Net {i + 1} again", f"={last[:-1] + chr(ord(last[-1]) + 1) if last[-1] != 'Z' else 'AA'}{5 + 4 * i}"])
    ws = wb.create_sheet("Summary")
    ws.append(["Result", "EUR thousand"])
    total = L(MONTHS + 2)
    for u in range(units):
        ws.append([f"Net of unit {u + 1}", "=" + "+".join(f"'Unit {u + 1}'!{total}{5 + 4 * k}" for k in range(lines // 4))])
    ws.append(["Net of all units", f"=SUM(B2:B{units + 1})"])
    ws.append(["Net a unit", f"=B{units + 2}/{units}"])
    bare = path.with_name("bare_" + path.name)
    wb.save(bare)
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(qa.recalc(str(bare), d, timeout=900), path)         # the figures are stored, as Excel stores them
    bare.unlink()
    count(path)


def count(path: Path) -> None:
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True)
    cells = formulas = 0
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            for v in row:
                cells += v is not None
                formulas += isinstance(v, str) and v[:1] == "="
    print(f"{path}: {len(wb.sheetnames)} tabs, {cells:,} filled cells, {formulas:,} formulas, {path.stat().st_size / 1e6:.0f} MB")


CALL = """import sys, time
sys.path.insert(0, sys.argv[1])
from engines.office_kits import tools as T
kind, book, out, sets = sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:]
t = time.monotonic()
text, bad = (T.excel_whatif(book, sets, output=out) if kind == "whatif" else T.excel_map(book) if kind == "map" else T.excel_trace(book, "Summary!B60") if kind == "trace" else
             T.excel_template(book, {s.split("=")[0]: float(s.split("=")[1]) for s in sets}, output=out) if kind == "template" else
             T.excel_cases(book, [{"input": s.split("=")[0], "low": 0.0, "high": 0.02, "reason": "a test of the time it takes"} for s in sets], "Summary!B60", out))
print(f"{kind}: {time.monotonic() - t:.1f} s{' FAILED' if bad else ''}\\n{text[:1500]}")"""


def held(mark: str) -> dict:
    """{pid: kB} of every program that carries the mark."""
    out = {}
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if mark.encode() in (p / "environ").read_bytes():
                out[int(p.name)] = next(int(x.split()[1]) for x in (p / "smaps_rollup").read_text().splitlines() if x.startswith("Pss:"))
        except (OSError, StopIteration):
            continue
    return out


def run(path: Path, kind: str, sets: list, gb: float, seconds: float) -> int:
    mark, most, why = f"MP_SIZE_{uuid.uuid4().hex}", 0, ""
    with tempfile.TemporaryDirectory() as d:
        t = time.monotonic()
        p = subprocess.Popen([sys.executable, "-c", CALL, str(APP), kind, str(path), str(Path(d) / "out.xlsx"), *sets], env={**os.environ, mark: "1", "MESHPOOL_HOME": os.environ.get("MESHPOOL_HOME", d)})
        while p.poll() is None and not why:
            now = held(mark)
            most = max(most, sum(now.values()))
            why = f"stopped at {gb:g} GB" if sum(now.values()) > gb * 1e6 else f"stopped after {seconds:g} s" if time.monotonic() - t > seconds else ""
            time.sleep(0.25)
        took = time.monotonic() - t
        for pid in held(mark):                                        # what it left behind, and all of it when it was stopped
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        p.wait()
    print(f"== {kind}: {took:.1f} s in all, {most / 1e6:.2f} GB at most of {gb:g} allowed{', ' + why.upper() if why else ''}\n", flush=True)
    return bool(why or p.returncode)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("do", choices=("make", "run"))
    a.add_argument("path", type=Path)
    a.add_argument("kinds", nargs="*", default=[])
    a.add_argument("--gb", type=float, default=8)
    a.add_argument("--seconds", type=float, default=600)
    a.add_argument("--sets", action="append")
    a = a.parse_args()
    if a.do == "make":
        make(a.path)
    else:
        sys.exit(max(run(a.path.resolve(), k, a.sets or ["Inputs!B2=0.02"], a.gb, a.seconds) for k in a.kinds or ["whatif"]))
