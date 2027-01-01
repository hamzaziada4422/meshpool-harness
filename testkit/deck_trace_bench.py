"""How well the figures of a deck are traced (app/defaults/skills/slides/deck.py), on decks with known answers.

    python testkit/deck_trace_bench.py            all of it, about two minutes
    python testkit/deck_trace_bench.py right      right decks: a figure told as differing although the source agrees is the worst fault there is, it must be 0
    python testkit/deck_trace_bench.py planted    other numbers put into 12 decks: told with the source's value, only "not traced", or traced
    python testkit/deck_trace_bench.py large      40 slides beside a workbook of 100,000 rows, a list whose figures are worked out, and a long report: seconds and memory
    -v: every fault as the person reads it. -k NAME: only the cases with NAME in their name.

The decks and their files are app/tests/deck_trace_cases.py, all invented. No model and no network is used, so nothing here is
a live result: it measures the check, not how often a model gets a number wrong."""
from __future__ import annotations

import argparse
import collections
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "tests"))
import deck_trace_cases as K

BAR_S, AIM = 10.0, 95.0
BAR = 65          # of 100 planted figures with a readable label, how many are told with the value of the source: what is reached, rounded down. The aim stays 95


def in_a_folder(c, pages=None, finished=False):
    old = os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        try:
            return K.trace_of(c, folder, pages, finished)
        finally:
            os.chdir(old)


def right(cases, loud):
    told = total = traced = 0
    print(f"RIGHT DECKS: {len(cases)}")
    for c in cases:
        for finished in (False, True)[: 1 + (c.made == "deck.py")]:
            t = in_a_folder(c, finished=finished)
            missing = {n for n in c.unread if n not in {f for f, _ in t.unread}}
            if not finished:
                total, traced = total + t.total, traced + len(t.traced)
            told += len(t.differs)
            for x in t.differs:
                print(f"  TOLD AS DIFFERING  {c.name}{' (finished file)' if finished else ''}, slide {x.item.slide}: {said(x)}")
            for n in sorted(missing):
                print(f"  NOT NAMED AS UNREAD  {c.name}: {n}")
            if loud and not finished:
                print(f"  {c.name} ({c.trade}, {c.lang}, {c.made}): {len(t.traced)} of {t.total} traced")
                for x in t.untraced if not c.unread else ():
                    print(f"      not traced: slide {x.item.slide}, {x.item.where}, {x.item.label[:70]!r}: {x.item.shown}")
    print(f"  right figures told as differing although the source agrees: {told} of {total} (must be 0)")
    print(f"  figures traced: {traced} of {total} ({100 * traced / max(1, total):.1f}%); the rest is only counted")
    return told


def said(x):
    import deck as D
    return D._wrong_said(x)


def names_it(should, said):
    """Whether the message holds the source's figure: 53.7 in millions is 53,684 in thousands."""
    told = [float(n) for n in K.digits(said)]
    return any(abs(t / by - float(n)) <= 0.5 * 10 ** -len(n.partition(".")[2]) + 1e-9 for n in K.digits(should) for t in told for by in (1, 1e3, 1e6))


def planted(cases, loud):
    cases = [c for c in cases if c.plants]
    got, others = [], 0
    for c in cases:
        judged, more = K.judge(c, in_a_folder(c, K.planted(c)))
        got += [(c, j) for j in judged]
        others += len(more)
        for m in more:
            print(f"  A RIGHT FIGURE TOLD AS DIFFERING beside the planted ones  {c.name}: {m}")
    print(f"PLANTED: {len(got)} other numbers in {len(cases)} decks")
    names = {"differs": "told as differing", "untraced": "only not traced", "traced": "traced", "unread": "not read as a figure"}
    for title, key in (("by kind", lambda c, j: j.plant.kind), ("by place", lambda c, j: "title" if j.plant.part < 0 else c.pages[j.plant.page - 1][1][j.plant.part][0])):
        table = collections.defaultdict(collections.Counter)
        for c, j in got:
            table[key(c, j)][names[j.state]] += 1
        print(f"  {title}: " + "; ".join(f"{k} {n['told as differing']} of {sum(n.values())}" for k, n in sorted(table.items())))
    unnamed = 0
    for c, j in got:
        p = j.plant
        if j.state != "differs":
            print(f"  {names[j.state].upper()}  {c.name}, slide {p.page} ({p.kind}{'' if p.clear else ', no readable label in the source'}): {' / '.join(map(str, p.where))} {p.right} -> {p.wrong}. {j.said}")
        elif loud:
            print(f"  told  {c.name}, slide {p.page} ({p.kind}): {j.said}")
        if j.state == "differs" and not names_it(p.should, j.said):
            unnamed += 1
            print(f"  TOLD, BUT THE SOURCE'S {p.should} IS NOT NAMED  {c.name}, slide {p.page}: {j.said}")
    clear = [j for _, j in got if j.plant.clear]
    share = 100 * sum(j.state == "differs" for j in clear) / max(1, len(clear))
    count = collections.Counter(j.state for _, j in got)
    print(f"  told as differing with the source's value: {count['differs'] - unnamed} of {len(got)}" + (f", and {unnamed} without it (must be 0)" if unnamed else ""))
    print(f'  only "not traced": {count["untraced"]} of {len(got)}' + (f", not read as a figure: {count['unread']}" if count["unread"] else ""))
    print(f"  traced: {count['traced']} of {len(got)} (must be 0)")
    print(f"  told where the item has a readable label in the source: {share:.1f}% of {len(clear)} (bar {BAR}%, aim {AIM:.0f}%){'' if share >= AIM else '  AIM NOT MET'}")
    print(f"  right figures told as differing beside them: {others} (must be 0)")
    return others + unnamed + count["traced"], share


LARGE = '''
import re, sys, time
sys.path.insert(0, {skills!r})
import deck as D
from pptx import Presentation
peak = lambda: int(re.search(r"VmHWM:\\s+(\\d+)", open("/proc/self/status").read())[1]) // 1024          # ru_maxrss would keep the size of the bench itself
start, cpu = time.perf_counter(), time.process_time()
base = peak()
prs = Presentation("large.pptx")
with D._books_open():
    t = D._trace(prs, [D._Source({source!r}, {source!r})], ())
print(len(t.traced), t.total, len(t.wrong), round(time.perf_counter() - start, 1), round(time.process_time() - cpu, 1), base, peak())
'''


def large(rows=100_000, slides=40, spoil=0):
    """From opening the finished deck to the last figure judged, in a process of its own, so that the memory is that of the check.
    spoil=5: every fifth figure of the tables is wrong and each slide has a sentence no file knows, which is more work than a right deck."""
    import openpyxl
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        wb = openpyxl.Workbook(write_only=True)
        ws = wb.create_sheet("Ledger")
        ws.append(["Account", "Region", "2023 (EUR k)", "2024 (EUR k)", "2025 (EUR k)", "Orders 2025"])
        amount = lambda i, y: 1000 + (i * 7919 + y * 104729) % 89_000
        for i in range(rows):
            ws.append([f"Account {i + 1:06d}", ("North", "South", "East", "West")[i % 4], amount(i, 0), amount(i, 1), amount(i, 2), 10 + i % 977])
        wb.save(str(folder / "ledger.xlsx"))
        prs = Presentation()
        for s in range(slides):
            picks = [(s * 2399 + k * 337) % rows for k in range(4)]
            sl = prs.slides.add_slide(prs.slide_layouts[5])
            sl.shapes.title.text = f"Group {s + 1} of the accounts held its place"
            t = sl.shapes.add_table(5, 3, Inches(.4), Inches(1.6), Inches(4.4), Inches(2)).table
            for r, row in enumerate([["EUR k", "2024", "2025"], *[[f"Account {i + 1:06d}", f"{amount(i, 1):,}", f"{amount(i, 2) + (1234 if spoil and i % spoil == 0 else 0):,}"] for i in picks]]):
                for k, v in enumerate(row):
                    t.cell(r, k).text = v
            if spoil:
                sl.shapes.add_textbox(Inches(.4), Inches(5.5), Inches(9), Inches(1)).text_frame.text = f"Orders of the accounts in the North grew by {s + 3}.4% and reached {4000 + s * 37:,} in 2025"
            data = CategoryChartData()
            data.categories = [f"Account {i + 1:06d}" for i in picks]
            data.add_series("2023", [amount(i, 0) for i in picks])
            ch = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(5), Inches(1.6), Inches(4.6), Inches(3), data).chart
            ch.has_title = True
            ch.chart_title.text_frame.text = "2023, EUR k"
        prs.save(str(folder / "large.pptx"))
        r = _measured(folder, "ledger.xlsx")
        size = (folder / "ledger.xlsx").stat().st_size / 1e6
    print(f"LARGE{', every fifth figure another' if spoil else ''}: {slides} slides, a workbook of {rows:,} rows ({size:.1f} MB)")
    return _told(r)


def worked_out(shops=1000, slides=40):
    """Right decks whose figures are mostly worked out: profit and sales per head of a shop, from a list with a row for each shop and year."""
    figure = lambda i, y, k: (1000 + (i * 7919 + y * 6151) % 8000, 800 + (i * 5501 + y * 977) % 7000, 3 + (i * 31 + y) % 57)[k]
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        (folder / "shops.csv").write_text("Shop,Region,Year,Sales EUR k,Cost EUR k,Staff\n" + "".join(
            f"Shop {i + 1},{('North', 'South', 'East', 'West')[i % 4]},{2024 + y},{figure(i, y, 0)},{figure(i, y, 1)},{figure(i, y, 2)}\n" for i in range(shops) for y in (0, 1)))
        pages = []
        for s in range(slides):
            rows = [(i + 1, *(figure(i, 1, k) for k in range(3))) for i in ((s * 239 + k * 37) % shops for k in range(8))]
            pages.append(("Sales by shop", [("table", "", [["Shop", "Sales 2025, EUR k", "Profit 2025, EUR k", "Sales per head 2025, EUR k"],
                                                         *[[f"Shop {n}", f"{a:,}", f"{a - b:,}", f"{a / c:.1f}"] for n, a, b, c in rows]])]))
        K.make(K.Case("large", "", "", {}, pages, made="plain", source="Shop list"), folder, name="large.pptx")
        r = _measured(folder, "shops.csv")
    print(f"WORKED OUT: {slides} slides beside a list of {2 * shops:,} rows")
    return _told(r)


def long_report(places=120, years=10, slides=40):
    """A right deck beside a report of 2,400 paragraphs with an amount and two counts each."""
    worth = lambda i, y, k: 100 + (i * 7919 + y * 3137 + k * 977) % 9900
    names = [f"{a} {b}" for a in ("Alder", "Birch", "Cedar", "Dorn", "Elm", "Fir", "Gale", "Holt", "Iver", "Juno", "Kite", "Lark") for b in ("Works", "Mill", "Yard", "Dock", "Farm", "Lodge", "House", "Park", "Quay", "Hall")][:places]
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        (folder / "report.md").write_text("\n\n".join(
            f"In {2025 - y} {('sales', 'costs')[k]} of {n} came to EUR {worth(i, y, k):,}k, and the team there planned for another year of steady work with {3 + (i * 7 + y) % 90} people in {2 + i % 8} rooms."
            for y in range(years) for i, n in enumerate(names) for k in (0, 1)))
        pages = [(f"{names[s]} kept its pace", [("table", "Sales and costs, EUR k", [["EUR k", "2024", "2025"], *[
            [f"{('Sales', 'Costs')[k]} of {names[s + j]}", f"{worth(s + j, 1, k):,}", f"{worth(s + j, 0, k):,}"] for j in range(3) for k in (0, 1)]])]) for s in range(slides)]
        K.make(K.Case("large", "", "", {}, pages, made="plain", source="Report"), folder, name="large.pptx")
        r = _measured(folder, "report.md")
    print(f"LONG REPORT: {slides} slides beside {places * years * 2:,} paragraphs")
    return _told(r)


def _measured(folder, source):
    """The check of large.pptx against one file, in a process of its own."""
    r = subprocess.run([sys.executable, "-c", LARGE.format(skills=str(K.SLIDES), source=source)], check=False, cwd=folder, capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr)
    return r.stdout.split()


def _told(numbers):
    traced, total, wrong, secs, cpu, base, peak = numbers
    print(f"  {traced} of {total} traced, {wrong} told as differing")
    print(f"  {secs} s by the clock, {cpu} s of work (bar: under {BAR_S:.0f} s){'' if float(secs) < BAR_S else '  NOT MET'}; machine load {os.getloadavg()[0]:.1f} on {os.cpu_count()} cores")
    print(f"  peak memory {peak} MB, of which {base} MB before the check started")
    return float(secs), int(peak), int(wrong)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("part", nargs="*", choices=["right", "planted", "large", []], help="default: all")
    ap.add_argument("-v", action="store_true", dest="loud")
    ap.add_argument("-k", default="", dest="only")
    a = ap.parse_args()
    parts, cases, bad = a.part or ["right", "planted", "large"], [c for c in K.CASES if a.only in c.name], False
    for part in parts:
        start = time.perf_counter()
        if part == "right":
            bad |= right(cases, a.loud) > 0
        elif part == "planted":
            others, share = planted(cases, a.loud)
            bad |= others > 0 or not a.only and share < BAR
        else:
            got = [large(), large(spoil=5), worked_out(), long_report()]
            bad |= max(secs for secs, *_ in got) >= BAR_S or any(wrong for i, (*_, wrong) in enumerate(got) if i != 1)
        print(f"  ({part}: {time.perf_counter() - start:.0f} s)\n")
    return int(bad)


if __name__ == "__main__":
    sys.exit(main())
