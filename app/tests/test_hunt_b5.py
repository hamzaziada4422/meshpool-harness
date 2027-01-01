"""Faults the standing hunt found, round 5: each test does what the person did."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from meshpool_harness import pdfpages as PP
from meshpool_harness import scanread as SR
from meshpool_harness import visionread as VR

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def _own_home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")


# ---- a scan that was read once ---------------------------------------------------------------------------------------------
def _page(rows, second=None, kind="") -> SR.PageData:
    def d(rr):
        return {"title": "", "columns": ["Reading"], "rows": [{"label": n, "values": [v]} for n, v in rr]}
    p = SR.build_page(0, d(rows), d(second) if second else None)
    p.method, p.kind = "ocr+vision" if second else "vision", kind or p.kind
    SR.resolve([p])
    return p


METERS = [("Block A", "8,750"), ("Block B", "9,020"), ("Block C", "1,310")]


@pytest.mark.parametrize("rows", [
    METERS,
    [("المبنى أ", "٨٬٧٥٠"), ("المبنى ب", "٩٬٠٢٠"), ("المبنى ج", "١٬٣١٠")],
    [("Lundi", "1"), ("Mardi", "2"), ("Mercredi", "3")],                         # 3 = 1 + 2 is no total
    [*METERS, ("Total", "19,800")],                                             # a total that doesn't add up proves nothing
])
def test_one_reading_without_a_proof_is_not_said_to_check(rows):
    said = SR.summarize(_page(rows))
    assert "check" not in said and "read once, nothing on the page proves the numbers" in said


@pytest.mark.parametrize("page", [
    _page([*METERS, ("Total", "19,080")]),
    _page([("المبنى أ", "٨٬٧٥٠"), ("المبنى ب", "٩٬٠٢٠"), ("الاجمالي", "١٧٬٧٧٠")]),
    _page([*METERS, ("Zusammen", "19,080")]),                                   # a sum is a sum, whatever it is called
    _page([("Sales", "1,284,560"), ("Cost of sales", "(742,310)"), ("Gross profit", "542,251")], kind="pl"),     # rounded
    _page(METERS, second=METERS),
])
def test_numbers_a_total_or_a_second_reading_proves_keep_the_mark(page):
    assert SR.summarize(page).endswith("all numbers check")


def test_numbers_beside_a_total_that_it_does_not_prove_are_counted():
    p = _page([*METERS, ("Total", "19,080"), ("Keys handed out", "412"), ("Visits", "97")])
    assert SR.summarize(p).endswith("2 of 6 numbers read once, nothing on the page proves them")


@pytest.mark.parametrize("rows,line", [
    (METERS, "meshpool read 1 scanned page; read once, nothing on the page proves the numbers."),
    ([*METERS, ("Total", "19,080")], "meshpool read 1 scanned page and checked the numbers."),
])
def test_the_line_above_a_scan_says_what_was_proved(tmp_path, monkeypatch, rows, line):
    from PIL import Image
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MH_SCAN_LOCAL", "0")
    asked = []

    def transport(body):                        # the page is read; a closer look gives nothing
        asked.append(body)
        reply = {"title": "Meter readings", "columns": ["Reading"], "rows": [{"label": n, "values": [v]} for n, v in rows]} if len(asked) == 1 else {"rows": []}
        return {"choices": [{"message": {"content": json.dumps(reply)}}]}
    VR.set_transport(transport)
    try:
        Image.new("RGB", (1240, 1754), "white").save(tmp_path / "Meters scan.pdf")
        infos = PP.classify(str(tmp_path / "Meters scan.pdf"), None)
        for i in infos:
            monkeypatch.setattr(type(i), "needs_reading", True, raising=False)
        doc = SR.read_pdf(tmp_path / "Meters scan.pdf", infos=infos)
    finally:
        VR.set_transport(None)
    assert line in doc.notes, (doc.notes, doc.markdown_for(0))

