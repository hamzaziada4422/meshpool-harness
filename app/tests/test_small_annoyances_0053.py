"""What the four test users met on 24 December 2026 around a finished answer: a scratch copy offered as a result, a line about
another agent, the file named twice, English steps in the Arabic app."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


def node(js: str):
    if not shutil.which("node"):
        pytest.skip("node is not here")
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout)


def test_a_file_named_twice_in_a_row_is_named_once():
    src = (UI / "app.js").read_text(encoding="utf-8")
    rx = re.search(r'p = p\.replace\((/\(`\|.*?/g), "\$3"\);', src)
    assert rx
    said = {"File: `Board update.pptx`.`/home/me/chats/1/Board update.pptx`": "File: `/home/me/chats/1/Board update.pptx`",
            "The file is **Notice.docx**, saved at `/home/me/Notice.docx`.": "The file is `/home/me/Notice.docx`.",
            "`a.docx` and `/home/me/b.docx`": "`a.docx` and `/home/me/b.docx`"}
    got = node(f"console.log(JSON.stringify({json.dumps(list(said))}.map(p => p.replace({rx.group(1)}, '$3'))))")
    assert got == list(said.values())


@pytest.mark.parametrize("en", ["Thinking", "Making Notice.docx", "Read Board update.pptx and ran a calculation", "Ran a command", "Checking the document",
                                "Changed Notice.docx", "Researching", "Making your deck", "Reading your file"])
def test_steps_are_in_arabic_in_the_arabic_app(en):
    js = f"""const fs = require("fs"), d = {json.dumps(str(UI))}, rd = l => JSON.parse(fs.readFileSync(d + "/strings/" + l + ".json", "utf8"));
      global.window = {{MP_STRINGS: {{lang: "ar", en: rd("en"), cur: rd("ar")}}}}; global.document = {{documentElement: {{}}}};
      eval(fs.readFileSync(d + "/i18n.js", "utf8")); console.log(JSON.stringify(window.TW("work.", {json.dumps(en)})));"""
    ar = node(js)
    assert ar and re.search(r"[\u0600-\u06ff]", ar)
    for name in re.findall(r"[\w ]+\.(?:docx|pptx)", en.split(" and ")[0].split(" ", 1)[-1]):
        assert name.strip() in ar


def test_a_copy_made_to_look_at_is_no_result(tmp_path, monkeypatch):
    import threading
    import types

    from meshpool_harness.core import deliver as DL
    from meshpool_harness.ui.agent_api import Session
    from docx import Document
    d = Document()
    d.add_paragraph("Office move")
    d.save(tmp_path / "Memo.docx")
    (tmp_path / "tmp").mkdir()
    d.save(tmp_path / "tmp" / "check.docx")
    sent = []
    s = types.SimpleNamespace(lock=threading.Lock(), workdir=str(tmp_path), _fs_mark={}, _turn_t0=0, agent=None, id="x",
                              events=[{"type": "user", "text": "write a memo"}, {"type": "assistant", "text": "The memo is Memo.docx."}],
                              attachments_dir=lambda: tmp_path / "none", emit=sent.append)
    monkeypatch.setattr(DL, "changed_since", lambda *a: ["Memo.docx", "tmp/check.docx"])
    Session._deliver_files(s)
    assert [f["name"] for e in sent if e["type"] == "files" for f in e["files"]] == ["Memo.docx"]
    s.events[1]["text"] = "Memo.docx, and the copy check.docx."
    sent.clear()
    Session._deliver_files(s)
    assert {f["name"] for e in sent if e["type"] == "files" for f in e["files"]} == {"Memo.docx", "check.docx"}


def test_no_line_about_an_agent_the_user_never_chose():
    assert "Hermes agent, which is not available" not in (UI / "agent_api.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("ask, new", [
    ("Make a 6 slide deck for the Najd Grocers board about the new store openings, use the files in this folder", True),
    ("\u0627\u0639\u0645\u0644 \u0639\u0631\u0636 \u0645\u0646 3 \u0634\u0631\u0627\u0626\u062d \u0644\u0644\u0625\u062f\u0627\u0631\u0629", True),
    ("Use our template Board update.pptx to make a deck on the stores", False), ("Make a deck like Board update.pptx for the new stores", False),
    ("Fill in Board update.pptx with the Q4 numbers", False), ("Make slide 3 lighter", False), ("", False)])
def test_last_quarters_deck_is_a_source_not_a_template(monkeypatch, ask, new):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O._CALL, "asked", ask, raising=False)
    assert O._new_deck_from("Board update.pptx") is new


def test_a_temp_variable_in_a_file_name_makes_no_folder_among_the_users_files(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    for name in ("$TMPDIR/probe.pptx", "${TMPDIR}/probe.pptx", "%TEMP%\\probe.pptx", "$TMPDIR/../../probe.pptx"):
        out = O._resolve(name, find=False)
        assert out.name.endswith("probe.pptx") and out.parent == tmp_path / ".meshpool" / "tmp", name
        assert O._resolve(name) == out
    assert [p.name for p in tmp_path.iterdir()] == [".meshpool"]
    assert O._resolve("$TMPDIRECTORY.pptx", find=False) == tmp_path / "$TMPDIRECTORY.pptx"


def test_a_narrow_margin_is_not_called_a_collision(monkeypatch):
    from meshpool_harness import checks as C
    rows = []
    monkeypatch.setattr(C, "_latest_details", lambda run: [{"kind": "detail", "subject": json.dumps({"lines": rows})}])
    rows[:] = ["Spacing is even and nothing collides: Slide 7, Shops: outside the safe margins."]
    assert C._problems("r", {}) == []
    rows[:] = ["Spacing is even and nothing collides: Slide 2: Title overlaps Chart (0.40in x 0.30in) without a declared overlay."]
    assert C._problems("r", {}) == ["some things collide on slide 2"]


def test_a_chart_python_pptx_drew_opens_without_repair(tmp_path):
    from engines.forge.ooxml_check import check
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    prs = Presentation()
    d = CategoryChartData()
    d.categories = ["Q1", "Q2"]
    d.add_series("Revenue", (4.1, 4.4))
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(6), Inches(4), d)
    prs.save(tmp_path / "x.pptx")
    assert not [p for p in check(tmp_path / "x.pptx")["problems"] if "axId" in p["detail"] or "crossAx" in p["detail"]]
