"""The figure book and the comparison with the workbook take seconds, not minutes: processor time, so a loaded machine does not fail them. Each limit is
several times what it takes now, and a small part of what it took before. Invented company; no model; no network."""
import base64
import random
import sys
import time
from pathlib import Path

import pytest
from docx import Document
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.sheets import book as B  # noqa: E402
from meshpool_harness import figures_match as FM  # noqa: E402


def took(fn):
    t = time.process_time()
    out = fn()
    return time.process_time() - t, out


@pytest.fixture(scope="module")
def plants(tmp_path_factory):
    d = tmp_path_factory.mktemp("plants")
    wb = Workbook(write_only=True)
    for s in range(20):
        ws = wb.create_sheet(f"Plant {s + 1}")
        ws.append(["$k", *(f"FY{2020 + i}" for i in range(10))])
        for r in range(50):
            ws.append([f"Line {r} cost", *(round(1000 + s * 37.3 + r * 11.7 + c * 5.9, 1) for c in range(10))])
    wb.save(d / "Plants.xlsx")
    return d / "Plants.xlsx"


def test_a_memo_of_thirty_pages(tmp_path, plants):
    d = Document()
    for i in range(330):
        d.add_paragraph(f"In step {i} the team visited 14 sites and spoke to {20 + i % 60} people about the {1000 + i} open orders, then compared 12 of them with the plan and "
                        "agreed 3 actions for the plant manager to finish. ")
    d.save(tmp_path / "Memo.docx")
    s, _ = took(lambda: FM.compare([plants], [tmp_path / "Memo.docx"]))
    assert s < 6


def test_a_report_with_a_picture_in_it(tmp_path, plants):
    random.seed(1)
    (tmp_path / "Page.html").write_text(f'<h1>Loan</h1><p>The loan is $1,000.55.</p><img src="data:image/png;base64,{base64.b64encode(random.randbytes(90_000)).decode()}">', encoding="utf-8")
    s, got = took(lambda: FM.compare([plants], [tmp_path / "Page.html"]))
    assert s < 5 and got[0]["checked"] == 1                                                  # what looks like a number in the picture is none


def test_two_hundred_references(plants):
    figs = B.build(plants)
    text = "\n".join(f"{{{{Plant {i % 20 + 1}!C{i % 50 + 2}}}}} {{{{Line 3 cost | Plant {i % 20 + 1} | FY2021}}}}" for i in range(100))
    s, (out, used, unknown) = took(lambda: B.fill(text, figs))
    assert s < 5 and len(used) == 200 and not unknown and "{{" not in out


def test_a_list_of_a_hundred_thousand_cells(tmp_path):
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Ledger")
    ws.append(["Invoice", "Customer", "Date", "Region", "Amount", "Tax", "Net", "Units", "Rate", "Status"])
    for i in range(10_000):
        ws.append([f"INV-{i}", f"Customer {i % 700}", f"2026-0{i % 9 + 1}-11", "North", i * 1.37, i * .2, i * 1.17, i % 40, .2, "Paid"])
    wb.save(tmp_path / "Ledger.xlsx")
    s, figs = took(lambda: B.build(tmp_path / "Ledger.xlsx"))
    assert s < 10 and len(figs) > 9_000


@pytest.mark.parametrize("which", ["match", "told"])
def test_what_is_left_over_when_time_runs_out_is_said(tmp_path, plants, monkeypatch, which):
    from engines.sheets import said as S
    from meshpool_harness import checks as CK
    d = Document()
    for _ in range(300):
        d.add_paragraph("Line 3 cost at Plant 1 was $1,041.0k in FY2021, a figure the plant manager confirmed when we met in the spring. ")
    d.save(tmp_path / "Memo.docx")
    said = []
    monkeypatch.setattr(CK, "not_checked", lambda kind, what, why="", subject="": said.append((what, subject)))
    monkeypatch.setattr(S, "LIMIT", 0.0)
    if which == "match":
        monkeypatch.setattr(FM, "compare", lambda w, d, given=None, f=FM.compare: f(w, d, given, limit=0.0))
        FM.record([plants], [tmp_path / "Memo.docx"])
    else:
        B.check([tmp_path / "Memo.docx"], B.build(plants))
    assert len(said) == 1 and said[0][0].startswith("the figures") and said[0][1] == "Memo.docx"
