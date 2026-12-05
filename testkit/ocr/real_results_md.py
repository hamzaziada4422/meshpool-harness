"""Writes testkit/ocr/real/RESULTS.md from the workbooks real_workbook.py produced. Guarded: set MH_LIVE_OCR=1 (only because
real_workbook refuses to import without it; nothing here calls a model).

    MH_LIVE_OCR=1 python3 testkit/ocr/real_results_md.py OUT.md beltone=/path/spread.xlsx orwe25=/path/spread.xlsx orwe11=/path/spread.xlsx
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import real_workbook as RW  # noqa: E402

REAL = HERE / "real"
JOBS = {
    "beltone": ("Beltone FY2025, Arabic scan (pages 4, 5 and 8)", REAL / "beltone" / "truth_FY2025.json", "thousand EGP"),
    "orwe25": ("ORWE FY2025, English scan", REAL / "oriental_weavers" / "truth_FY2025.json", "whole EGP"),
    "orwe11": ("ORWE FY2011, Arabic scan with a poor text layer", REAL / "oriental_weavers" / "truth_FY2011.json", "whole EGP"),
}
NAMES = {"bs": "Balance sheet", "pl": "Income statement", "cf": "Cash flow statement"}
VERDICTS = ("correct", "yellow, right", "yellow, differs", "WRONG", "missing")


def main():
    out_path, pairs = Path(sys.argv[1]), dict(a.split("=", 1) for a in sys.argv[2:])
    body, summ = [], []
    for key, xlsx in pairs.items():
        title, tp, unit = JOBS[key]
        truth = json.loads(tp.read_text(encoding="utf-8"))
        cells: list = []
        RW.compare(xlsx, truth, cells)
        tot = {v: sum(1 for c in cells if c[5] == v) for v in VERDICTS}
        summ.append((title, len(cells), tot))
        body.append(f"## {title}\n\nAmounts in {unit}. Years across: {', '.join(truth['columns'])}. One row per printed number.\n")
        for kind in ("bs", "pl", "cf"):
            rows = [c for c in cells if c[0] == kind]
            if not rows:
                continue
            k = {v: sum(1 for c in rows if c[5] == v) for v in VERDICTS}
            body.append(f"### {NAMES[kind]}: {k['correct']} correct, {k['yellow, right']} yellow and right, "
                        f"{k['yellow, differs']} yellow and different, {k['WRONG']} wrong, {k['missing']} missing\n")
            body.append("| Line (truth label) | Year | Printed | Workbook | Result |\n|---|---|---:|---:|---|")
            for _, lab, y, w, have, verdict in rows:
                body.append(f"| {lab} | {y} | {w:,} | {'' if have is None else format(have, ',')} | {verdict} |")
            body.append("")
    head = ["# Real statements, cell by cell", "",
            "Made by `testkit/ocr/real_workbook.py` (the office tool `spread_from_scanned` run on each file, then every blue input of the Spread",
            "sheet read back from the saved workbook and compared with the typed-in truth in `truth_*.json`) and `testkit/ocr/real_results_md.py`.",
            "", "- **correct**: confident and equal to the printed number.",
            "- **yellow, right**: marked unsure and the number is right (the reader was not sure, the number was fine).",
            "- **yellow, differs**: marked unsure and the number differs from the printed one (the flag did its job).",
            "- **WRONG**: confident and different. The worst outcome.",
            "- **missing**: a printed number with no input in the workbook.",
            "", "A cost printed without brackets is kept as printed and subtracted by the workbook's formula; it counts as correct when it equals",
            "the printed number. The English line names are the truth file's labels; the workbook carries the label as printed.", "",
            "| File | Printed numbers | Correct | Yellow, right | Yellow, differs | Wrong | Missing |", "|---|---:|---:|---:|---:|---:|---:|"]
    for title, n, t in summ:
        head.append(f"| {title} | {n} | {t['correct']} | {t['yellow, right']} | {t['yellow, differs']} | {t['WRONG']} | {t['missing']} |")
    head.append("")
    out_path.write_text("\n".join(head + body) + "\n", encoding="utf-8")
    print("\n".join(head))


if __name__ == "__main__":
    main()
