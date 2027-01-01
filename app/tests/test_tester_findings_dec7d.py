"""MP-04 (QA report, 7 Dec 2026): "Meshpool marked wrong financial output as verified". The verifier itself, not
only its wording: each kind of seeded wrong output in the report is caught, and the correct control passes. No network,
no model."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import docx
import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import checks as CK  # noqa: E402
from meshpool_harness import figures_match as FM  # noqa: E402
from turn_step import step  # noqa: E402

INVOICES = [("INV-1001", "Acme", 1200.00), ("INV-1002", "Birch", 450.50), ("INV-1003", "Cedar", 812.25)]


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    yield tmp_path


def _csv(path: Path, rows):
    path.write_text("invoice_id,client,amount\n" + "".join(f"{a},{b},{c:.2f}\n" for a, b, c in rows))
    return path


def _book(path: Path, rows, total=None):
    wb = Workbook()
    ws = wb.active
    ws.append(["Invoice ID", "Client", "Amount"])
    for r in rows:
        ws.append(list(r))
    ws.append(["Total", "", total if total is not None else round(sum(r[2] for r in rows), 2)])
    wb.save(path)
    return path


def _memo(path: Path, text: str):
    d = docx.Document()
    d.add_paragraph(text)
    d.save(path)
    return path


def _deck(path: Path, values, names=("Billed",)):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[5])
    cd = CategoryChartData()
    cd.categories = [r[0] for r in INVOICES]
    for n, vals in zip(names, values):
        cd.add_series(n, vals)
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1.5), Inches(8), Inches(5), cd)
    p.save(path)
    return path


def _line(tmp_path, books, docs, sources, run):
    CK.begin(run)
    res = FM.record(books, docs, sources)
    return res, CK.summary(run)["line"]


# ---- the correct control passes -----------------------------------------------------------------------------------------

def test_the_correct_output_passes(tmp_path):
    src = _csv(tmp_path / "invoices.csv", INVOICES)
    book = _book(tmp_path / "book.xlsx", INVOICES)
    memo = _memo(tmp_path / "memo.docx", "Total billed: $2,462.75 across three invoices; Birch owes $450.50.")
    deck = _deck(tmp_path / "deck.pptx", [[r[2] for r in INVOICES]])
    res, line = _line(tmp_path, [book], [memo, deck], [src], "ok1")
    assert not [r for r in res if r["off"]], res
    assert "to look at" not in line


# ---- each wrong output in the report is caught ------------------------------------------------------------------------

def test_a_double_counted_invoice_is_caught(tmp_path):
    src = _csv(tmp_path / "invoices.csv", INVOICES)
    rows = INVOICES + [INVOICES[1]]                      # INV-1002 twice: the total is 450.50 too high
    book = _book(tmp_path / "book.xlsx", rows)
    memo = _memo(tmp_path / "memo.docx", f"Total billed: ${sum(r[2] for r in rows):,.2f}.")
    res, line = _line(tmp_path, [book], [memo], [src], "dbl")
    assert "INV-1002 is counted 2 times" in line, line   # the memo agrees with the wrong workbook: F1 alone missed it


def test_an_amount_on_the_wrong_invoice_is_caught(tmp_path):
    src = _csv(tmp_path / "invoices.csv", INVOICES)
    swapped = [("INV-1001", "Acme", 450.50), ("INV-1002", "Birch", 1200.00), INVOICES[2]]   # same total, wrong ids
    book = _book(tmp_path / "book.xlsx", swapped)
    memo = _memo(tmp_path / "memo.docx", "Total billed: $2,462.75.")
    res, line = _line(tmp_path, [book], [memo], [src], "swap")
    assert "INV-1001 is 450.50" in line and "1,200.00 in invoices.csv" in line, line


def test_a_wrong_amount_from_an_excel_source_is_caught(tmp_path):
    srcb = _book(tmp_path / "ledger.xlsx", INVOICES)
    wrong = [INVOICES[0], ("INV-1002", "Birch", 405.50), INVOICES[2]]           # a typo: 405.50 for 450.50
    book = _book(tmp_path / "book.xlsx", wrong)
    res, line = _line(tmp_path, [book], [], [srcb], "typo")
    assert "INV-1002 is 405.50" in line, line


def test_a_mismatched_memo_total_is_caught(tmp_path):
    book = _book(tmp_path / "book.xlsx", INVOICES)
    memo = _memo(tmp_path / "memo.docx", "Total billed: $2,642.75.")             # digits swapped
    res, line = _line(tmp_path, [book], [memo], [], "memo")
    assert res[0]["off"] == ["$2,642.75"] and "match" not in line      # found and kept in the turn's log: no cell proves it wrong (0.0.55)


def test_a_stale_deck_value_is_caught(tmp_path):
    book = _book(tmp_path / "book.xlsx", INVOICES)
    deck = _deck(tmp_path / "deck.pptx", [[1200.00, 410.00, 812.25]])           # last month's Birch figure
    res, line = _line(tmp_path, [book], [deck], [], "deck")
    assert "410.00" in res[0]["off"] and "match" not in line


def test_a_chart_series_with_no_values_is_caught(tmp_path):
    book = _book(tmp_path / "book.xlsx", INVOICES)
    deck = _deck(tmp_path / "deck.pptx", [[r[2] for r in INVOICES], [None, None, None]], names=("Billed", "Paid"))
    res, line = _line(tmp_path, [book], [deck], [], "chart")
    assert "has a series with no values (Paid)" in line, line


def test_a_stale_pdf_is_caught(tmp_path):
    memo = _memo(tmp_path / "memo.docx", "Total billed: $2,462.75.")
    pdf = tmp_path / "memo.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    old = memo.stat().st_mtime - 60
    os.utime(pdf, (old, old))                            # exported before the memo's last edit
    res, line = _line(tmp_path, [], [memo, pdf], [], "pdf")
    assert "memo.pdf is older than memo.docx" in line, line


def test_a_fresh_pdf_passes(tmp_path):
    memo = _memo(tmp_path / "memo.docx", "Total billed: $2,462.75.")
    pdf = tmp_path / "memo.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    assert FM.stale_pdfs([memo, pdf]) == []


def test_a_workbook_not_built_from_the_source_is_not_compared(tmp_path):
    src = _csv(tmp_path / "staff.csv", [("EMP-01", "Ana", 10.0), ("EMP-02", "Bo", 12.0)])
    book = _book(tmp_path / "book.xlsx", INVOICES)
    assert FM.reconcile([book], [src]) == []             # no ids in common: nothing claimed either way


def test_the_agent_turn_tells_the_model_about_a_double_count(tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")
    work = tmp_path / "w"
    work.mkdir()
    _csv(work / "invoices.csv", INVOICES)
    a = core.Agent(str(work), mode="auto", profile="work")
    seen = []

    def post(base, key, body, stream):
        seen.append(body["messages"])
        if len(seen) == 1:
            rows = INVOICES + [INVOICES[1]]
            with step(a):
                _book(work / "book.xlsx", rows)
                _memo(work / "memo.docx", f"Total billed: ${sum(r[2] for r in rows):,.2f}.")
            return {"choices": [{"message": {"role": "assistant", "content": "Done: book.xlsx and memo.docx."},
                                 "finish_reason": "stop"}], "usage": {}}, False
        return {"choices": [{"message": {"role": "assistant", "content": "INV-1002 was counted twice: fixed."},
                             "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    CK.begin("turn-dbl")
    a.send("Make the invoice workbook from invoices.csv and a memo with its total.")
    note = [m for m in seen[-1] if m.get("role") == "user" and "do not check out" in str(m.get("content"))]
    assert note and "INV-1002 is counted 2 times" in note[0]["content"]
    assert "INV-1002 is counted 2 times" in CK.summary("turn-dbl")["line"]


def test_a_waterfalls_empty_part_under_zero_is_not_a_missing_series(tmp_path):
    """Every deck with a bridge got "These do not check out: the chart on slide 4 has a series with no values"."""
    from meshpool_harness import figures_match as FM
    deck = _deck(tmp_path / "deck.pptx", [[25.3, 2.9, 31.4], [None, None, None]], names=("EBITDA", "EBITDA (below zero)"))
    assert FM.empty_series([deck]) == [{"doc": "deck.pptx", "checked": 2, "off": []}]
