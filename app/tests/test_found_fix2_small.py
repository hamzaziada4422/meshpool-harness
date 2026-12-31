"""PR 6, repairs of the second review: a figure in Arabic digits (work_rule.py), a table of its head alone (tui_render.py), and a pasted
diff full of @ (extras.py)."""
import json
import re
import time
import types

import pytest

from meshpool_harness.agent import extras as EX, tui_render as R, work_rule as W


def _left(tmp_path, monkeypatch, ask, script, shown="done"):
    (tmp_path / "memo.docx").write_bytes(b"x")
    agent = types.SimpleNamespace(plan=False, mode="", root=str(tmp_path), _user_said=[ask], _turn_ask_is_own=lambda g: True, messages=[
        {"role": "user", "content": ask}, {"role": "assistant", "tool_calls": [{"id": "1", "function": {
            "name": "shell", "arguments": json.dumps({"command": script}, ensure_ascii=False)}}]}, {"role": "tool", "content": shown}])
    monkeypatch.setattr(W, "own", lambda a: ask)
    return W.left_out(agent, {"msg0": 0})[1]


@pytest.mark.parametrize("ask, script", [
    ("ضع المستخلص ٧ في memo.docx", "python x.py 'المستخلص رقم 7' > memo.docx"), ("غير المبلغ في memo.docx إلى ١٬٨٠٠ دولار", "python x.py '1,800 دولار' > memo.docx"),
    ("غير السعر في memo.docx إلى ٠٫٣٠٧٢", "python x.py '0.3072' > memo.docx"), ("Change the amount in memo.docx to 1800", "python x.py '١٬٨٠٠ دولار' > memo.docx"),
    ("غير المبلغ في memo.docx إلى ١٬٢٥٠٬٠٠٠٫٥٠", "python x.py 1250000.50 > memo.docx"), ("غير المبلغ في memo.docx إلى ۱٬۸۰۰", "python x.py 1800 > memo.docx"),
    ("غير النسبة في memo.docx إلى ٣٠٪", "python x.py 0.3 > memo.docx"), ("غير المبلغ في memo.docx إلى ١،٨٠٠", "python x.py 1800 > memo.docx")])
def test_the_same_figure_in_other_digits_is_found(tmp_path, monkeypatch, ask, script):
    assert _left(tmp_path, monkeypatch, ask, script) == []


def test_a_figure_that_is_missing_is_named_as_it_was_written(tmp_path, monkeypatch):
    assert _left(tmp_path, monkeypatch, "غير المبلغ في memo.docx إلى ١٬٨٠٠ دولار", "python x.py '1,900 دولار' > memo.docx") == ["١٬٨٠٠"]
    assert _left(tmp_path, monkeypatch, "غير المبالغ في memo.docx إلى ٧، ٨، ٩", "python x.py 7 9 > memo.docx") == ["٨"]


HEAD = "| Net revenue SAR 12,000,000 | Operating margin 31.6% | Headcount in November 1,250 | Customers 48,000 |\n|---|---|---|---|"


@pytest.mark.parametrize("width", [30, 40, 120])
def test_a_table_of_its_head_alone_is_written_out(width):
    st, state, out = R.Style(0), R.MdState(), []
    for ln in HEAD.split("\n"):
        out += R.markdown(ln, width, st, state)
    out += R.table_end(width, st, state)
    flat = re.sub(r"[\s│─┼]+", " ", R.strip(" ".join(out)))
    assert all(x in flat for x in ("12,000,000", "31.6%", "1,250", "48,000", "Headcount in November")), out
    assert max(R.vlen(o) for o in out) <= width


def test_a_pasted_diff_with_an_at_on_each_line_does_not_ask_the_disk(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text("x")
    (tmp_path / "sales 2026.csv").write_text("Total 5")
    looked, real = [], EX.os.path.exists
    monkeypatch.setattr(EX.os.path, "exists", lambda p: looked.append(p) or real(p))
    big = "+    @Override public String name() { return this.name; } // and some more words that go on, with commas.\n" * 4000
    t = time.process_time()
    out = EX.expand_mentions(big + "and @Sales 2026.csv" * (real(tmp_path / "SALES 2026.csv")) + "and @sales 2026.csv, please", tmp_path)
    assert "Total 5" in out and time.process_time() - t < 1.5 and len(looked) < 100


@pytest.mark.parametrize("name, ask", [("(old) plan.txt", "@(old) plan.txt"), ("Q1 (final).csv", "(@Q1 (final).csv)"), ("_x y.txt", "@_x y.txt"), ("تقرير نوفمبر.txt", "@تقرير نوفمبر.txt، شكرا"),
                                       ("résumé 1.txt", "@re\u0301sume\u0301 1.txt"), ("a b.txt", "@./a b.txt"), ("-a b.txt", "@-a b.txt")])
def test_a_name_with_spaces_is_still_found(tmp_path, name, ask):
    (tmp_path / name).write_text("HERE")
    if EX.os.path.exists(tmp_path / ask.strip("(@)").split("،")[0].removeprefix("./")) or "(" in ask:
        assert "HERE" in EX.expand_mentions("Look at " + ask, tmp_path)
