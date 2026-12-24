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
