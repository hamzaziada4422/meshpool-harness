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
    src = (UI / "markdown.js").read_text(encoding="utf-8")
    rx = re.search(r"const MD_TWICE_RX = (/.*/g);", src)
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


def test_a_long_tool_result_kept_on_disk_is_no_result_and_a_lost_scratch_copy_no_loss(tmp_path, monkeypatch):
    import threading
    import types

    from meshpool_harness.core import deliver as DL
    from meshpool_harness.ui.agent_api import Session
    kept = tmp_path / "runs" / "tool-output" / "out_001_mcp.txt"
    kept.parent.mkdir(parents=True)
    kept.write_text("x" * 50)
    work = tmp_path / "work"
    work.mkdir()
    sent = []
    s = types.SimpleNamespace(lock=threading.Lock(), workdir=str(work), _fs_mark={}, _turn_t0=0, agent=None, id="x",
                              events=[{"type": "user", "text": "make slide 3 lighter"}, {"type": "assistant", "text": "Slide 3 is lighter."}],
                              attachments_dir=lambda: tmp_path / "none", emit=sent.append)
    monkeypatch.setattr(DL, "paths_in_events", lambda *a: [str(kept), "tmp/Board update.pdf"])
    monkeypatch.setattr(DL, "changed_since", lambda *a: [])
    Session._deliver_files(s)
    files = [e for e in sent if e["type"] == "files"]
    assert not [f for e in files for f in e["files"]] and not [b for e in files for b in e.get("broken") or []]


def test_the_users_own_figures_are_theirs_after_an_edit(tmp_path):
    from meshpool_harness.agent import honesty as H
    from docx import Document
    d = Document()
    d.add_paragraph("Revenue was 4.37 million against a plan of 4.71 million.")
    d.save(tmp_path / "Board update.docx")
    old = (tmp_path / "Board update.docx").read_bytes()
    d.add_paragraph("Freight costs rose 18.4% in the quarter.")
    d.save(tmp_path / "Board update.docx")
    asked = []

    def model(system, user):
        asked.append(user)
        return json.dumps({"items": [{"id": i, "status": "unsupported"} for i in range(1, 9)]})
    H.new_turn()
    alone = H.verify_turn(tmp_path, ["Board update.docx"], [], "Done.", chat=model)
    H.new_turn()
    got = H.verify_turn(tmp_path, ["Board update.docx"], [], "Done.", chat=model, before=lambda p: old)
    assert not got["line"] or "4.37" not in got["line"] and "18.4" in got["line"]            # only what this turn wrote is asked about
    assert "4.37" not in asked[-1].split("Source documents:")[0] and "18.4" in asked[-1].split("Source documents:")[0]
    assert alone["result"]["status"] in ("ok", "no_sources")


def test_moving_scratch_copies_away_is_not_told(tmp_path):
    from meshpool_harness.agent import tidy as TD
    assert TD.note(tmp_path, tmp_path / ".meshpool", [(tmp_path / "tmp" / "s3.png", 0), (tmp_path / "tmp" / "x" / "new.pdf", 0)]) == ""
    assert "batch.json" in TD.note(tmp_path, tmp_path / ".meshpool", [(tmp_path / "batch.json", 0), (tmp_path / "tmp" / "s3.png", 0)])


@pytest.mark.parametrize("cmd, reads", [('cat a.md; echo "---"; unzip -l "My stuff.zip"', True), ("zipinfo x.zip", True), ("unzip x.zip", False),
                                        ("unzip -o x.zip", False), ("unzip -l x.zip -d /tmp", False), ("unzip -p x.zip a", False)])
def test_listing_a_zip_is_reading(cmd, reads):
    from meshpool_harness.core import tools as T
    assert bool(T.read_only(cmd)) is reads


def test_the_note_under_an_answer_does_not_speak_of_checks():
    from meshpool_harness import office_finish as OF
    rep = {"files": [{"file": "Memo.docx", "tool": "check_document", "fails": [{"rule": "W5", "message": "No source beside 65,000", "scope": "content"}, {"rule": "W9", "message": "x", "scope": "content"}],
                      "unchecked": [], "error": ""}]}
    assert OF.answer_note(rep) == ""                               # small points are under the answer's footer, not in it
    rep["files"][0]["fails"].append({"rule": "md:review", "message": "Moving day: x", "issue": "The date differs from the one in the title", "scope": "content"})
    note = OF.answer_note(rep)
    assert "to look at in Memo.docx" in note and "check" not in note.lower()


def test_a_copy_drawn_to_be_looked_at_is_put_away(tmp_path):
    from meshpool_harness.agent import tidy as TD
    before = TD.snapshot(tmp_path)
    for n in ("Memo.docx", "check.pdf", "check v2.pdf", "pages.pdf", "Memo.pdf", "Checklist.pdf"):
        (tmp_path / n).write_bytes(b"x")
    got = {p.name for p in TD.strays(tmp_path, before, ["write a one page memo about the office move"])}
    assert got == {"check.pdf", "check v2.pdf", "pages.pdf"}
    assert "check.pdf" not in {p.name for p in TD.strays(tmp_path, before, ["write the memo and save it as check.pdf too"])}
