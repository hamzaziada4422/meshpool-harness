"""Faults the standing hunt found, round 3: each test does what the person did."""
from __future__ import annotations

import datetime
import io
import json
import re
import sys
import types
import unicodedata
from pathlib import Path

import openpyxl
import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.oxml.ns import qn
from pptx.util import Inches

from meshpool_harness import mdblocks as MB
from meshpool_harness.agent import honesty as HO
from meshpool_harness.agent import office_mcp_server as S
from meshpool_harness.agent import slide_ops as SO
from meshpool_harness.agent import work_rule as WR
from meshpool_harness.ui import workbench as WB

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_delivered_deck_0052 as CARDS  # noqa: E402
from test_wf_ui018 import app, page  # noqa: E402,F401


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    d = tmp_path / "work"
    d.mkdir()
    monkeypatch.chdir(d)
    monkeypatch.setattr(S, "_project", lambda: d)
    return d


# ----------------------------------------------------------------------------------- a number Word draws, and a date

LIST = "# Terms\n\n1. Rent\n2. Notice\n3. Deposit\n\nSigned today."


def written(markdown: str, *steps: tuple[str, str], op: str = "replace_text") -> tuple[str, str]:
    msg, err = S.make_document(markdown, "d.docx", _clarity=False, brand="")
    assert not err, msg
    msg, _ = S.edit_office_file("d.docx", [{"op": op, "find": a, "replace": b} for a, b in steps], in_place=True)
    return msg, S.read_document("d.docx")[0]


@pytest.mark.parametrize("old, new", [("31. Dezember 2026", "7. Jänner 2027"), ("14. mars 2026", "2. avril 2026"),
                                      ("1. Dezember 2026", "15. Dezember 2026"), ("31. Dezember 2026", "Ende 2026")])
def test_a_date_on_a_line_of_its_own_is_changed_to_the_new_date(folder, old, new):
    msg, text = written(f"Käse & Wein Köhler\n\n{old}\n\nSehr geehrte Frau Gruber,\n\nich kündige den Lagerraum.", (old, new))
    assert new in text.splitlines() and old not in text, (msg, text)


def test_the_date_in_a_letter_made_before_is_changed_too(folder, monkeypatch):
    monkeypatch.setattr(MB, "_alone", lambda lines, i: False, raising=False)     # the date is point 31 of a list there
    msg, text = written("Ort\n\n31. Dezember 2026\n\nBis Dezember 2026 gilt der Vertrag.", ("31. Dezember 2026", "7. Jänner 2027"))
    assert "7. Jänner 2027" in text and "Bis Dezember 2026 gilt" in text, (msg, text)


@pytest.mark.parametrize("op", ["replace_text", "tracked_replace"])
def test_a_number_word_counts_is_not_changed_without_a_word(folder, op):
    msg, text = written(LIST, ("2. Notice", "4. Notice period"), op=op)
    assert "nothing was changed" in msg and "without the number" in msg
    assert "1. Rent\n2. Notice\n3. Deposit" in re.sub(r"\n+", "\n", text), text
    msg, text = written(LIST, ("2. Notice", "2. Notice period"), op=op)
    assert "2. Notice period" in text and "3. Deposit" in text, (msg, text)


def test_a_bullet_is_no_number(folder):
    _, text = written("- Smith\n- Jones", ("- Smith", "J. Smith"))
    assert "- J. Smith" in text


@pytest.mark.parametrize("text", ["31. Dezember 2026", "Ort\n\n31. Dezember 2026\n\nSehr geehrte", "2026. What a year",
                                  "Die Übergabe ist am\n14. Jänner 2027 um 10 Uhr.",
                                  "31. Dezember 2026\n\nText\n\n1. Miete\n2. Kaution"])
def test_a_single_numbered_line_is_text(text):
    blocks = MB.read(text)[0]
    dates = [ln for b in blocks if b.kind == "para" for ln in b.lines]
    assert any(re.match(r"31\.|2026\.|14\.", ln) or " 14. " in ln for ln in dates), blocks


@pytest.mark.parametrize("text, numbers", [
    ("5. Rent\n6. Notice", [5, 6]), ("5. Rent\n7. Notice", [5, 7]), ("5. Rent\n\n7. Notice", [5, 7]),
    ("1. Rent\n\nWhat it means.\n\n2. Notice\n\nWhat it means.\n\n3. Deposit", [1, 2, 3]),
    ("3. Rent\n\nWhat it means.\n\n2. Notice\n\nWhat it means.\n\n1. Deposit", [3, 2, 1]),
    ("10. Ten\n9. Nine\n8. Eight", [10, 9, 8]), ("1. Only one", [1]), ("4. Rent, wrapped at\nthe margin\n5. Notice", [4, 5])])
def test_lists_clauses_and_countdowns_stay_lists(text, numbers):
    assert [it.number for b in MB.read(text)[0] if b.kind == "list" for it in b.items] == numbers
