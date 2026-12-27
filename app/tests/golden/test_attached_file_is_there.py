"""0.0.55, the owner: one message with one Word file attached was answered under "I could not find a usable file for: ...
(it does not exist). Treat it as not made, and ask me to make it again." The file was there: meshpool keeps attachments
in a folder of its own, and the check of the files a reply names did not look in it. Names here are invented."""
import base64
import os
import threading
import time
import zipfile
from pathlib import Path

import pytest
from docx import Document

from meshpool_harness import file_net as FN
from meshpool_harness.core import deliver as DL
from meshpool_harness.ui import agent_api as A
from tests.golden.harness import Outcome, wait_idle
from tests.golden.replay import Say
from tests.test_file_net import Stub

CASE = "Orion_Case_Study_v2.1.docx"
ABOUT = [f"I read {CASE} and built the summary below.", f"Here is my review of {CASE}.", f"Here's what `{CASE}` says about pricing.",
         f"**Source:** {CASE} (attached)", f"Based on {CASE}, the case is ready.", f"The figures were made from **{CASE}**.",
         "Here is my review of Orion Case Study v2.1.docx."]


def _office(p: Path) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
    return p


def _chat(tmp_path, asked, reply, steps=(), name=CASE, before=(), keep=True):
    root, box = tmp_path / "work", tmp_path / "runs" / "_uploads" / "chat-t"
    root.mkdir(exist_ok=True)
    if keep:
        _office(box / name)
    s, sent = A.Session.__new__(A.Session), []
    line = f"\n\nAttached files (in meshpool's attachments for this chat): {box / name}"
    said = [{"type": "user", "text": asked + ("" if before else line)}]
    s.__dict__.update(lock=threading.RLock(), workdir=str(root), _turn_t0=time.time(), _fs_mark=DL.snapshot(root), id="t",
                      events=[*([{"type": "user", "text": "Read this" + line}, *before] if before else []), *said, *steps,
                              {"type": "assistant", "text": reply}])
    s.emit, s.attachments_dir = sent.append, lambda: box
    s._deliver_files()
    return [m for e in sent for m in [*(e.get("missing") or []), *(b["path"] for b in e.get("broken") or [])]]


@pytest.mark.parametrize("reply", ABOUT)
def test_the_file_the_person_attached_is_never_called_missing(tmp_path, reply):
    assert _chat(tmp_path, "Solve this case", reply) == []
    assert _chat(tmp_path, "And the second question?", reply, before=[{"type": "assistant", "text": "Done."}]) == []


def test_nor_when_it_is_the_second_of_its_name_or_comes_from_the_chat_this_one_was_copied_from(tmp_path):
    assert _chat(tmp_path, "Solve this", ABOUT[0], name="Orion_Case_Study_v2.1 (2).docx") == []
    (tmp_path / "copy").mkdir()
    assert _chat(tmp_path / "copy", "Solve this", ABOUT[0], keep=False) == []


def test_nor_when_a_step_only_named_it(tmp_path):
    step = {"type": "tool_end", "id": "1", "ok": True, "output": f"File: {CASE}\nParagraphs: 41"}
    assert _chat(tmp_path, "Solve this case", "The case has three parts.", [step]) == []


def test_a_file_a_step_opened_by_its_path_is_there_too(tmp_path):
    mine = _office(tmp_path / "Documents" / "Vela brief.docx")
    os.utime(mine, (time.time() - 9000,) * 2)
    since = time.time() + 5                                                     # well before the turn, also by its entry's time
    calls = f"python3 read.py '{mine}'"
    assert DL.claims_missing("I built this from Vela brief.docx.", tmp_path / "w", [], "", since, calls=calls) == []
    assert DL.claims_missing("I built this from Vela brief.docx.", tmp_path / "w", [], "", since) == ["Vela brief.docx"]


def test_a_file_that_really_was_not_saved_is_still_said(tmp_path):
    assert _chat(tmp_path, "Write the answer in Word", f"I created Orion_Answer.docx from {CASE}.") == ["Orion_Answer.docx"]
    step = {"type": "tool_end", "id": "1", "ok": True, "output": f"Saved {CASE}"}        # a step wrote that name, and it is gone
    assert _chat(tmp_path, "Update it", "Done.", [step]) == [CASE]


def _agent_flow(proj, replay, ask):
    """One message with one Word file, as the app sends it."""
    from meshpool_harness import chats
    d = Document()
    d.add_paragraph("Orion sells pumps. Sales were 41 million in 2025.")
    d.save(proj.parent / CASE)
    s = chats.get(chats.create({"workdir": str(proj), "mode": "auto"})["id"])
    s.send(ask, files=[{"name": CASE, "data": base64.b64encode((proj.parent / CASE).read_bytes()).decode()}])
    wait_idle(s, 60)
    assert (s.attachments_dir() / CASE).is_file()                               # kept outside the chat's folder
    return Outcome(s, replay, proj)


def _said(out):
    return " ".join(e.get("text", "") for e in out.s.events if e.get("type") == "assistant")


@pytest.mark.parametrize("reply", ABOUT[:3])
def test_meshpools_own_agent_is_not_sent_back_for_it(proj, model, reply):
    out = _agent_flow(proj, model(Say(reply)), "Solve this case study")
    assert "no such file exists" not in out.sent_to_model() and "was not saved" not in _said(out)
    assert not [e for e in out.s.events if e.get("type") == "files" and (e.get("missing") or e.get("broken"))]


def test_an_answer_that_says_it_saved_their_file_and_saved_nothing_goes_back_with_the_truth(proj, model):
    out = _agent_flow(proj, model(Say(f"Done. I saved your changes in {CASE}.")), "Update the attached Word file with the new numbers")
    sent = out.sent_to_model()
    assert "this turn has saved none" in sent and "no such file exists" not in sent


def test_an_outside_agent_is_sent_back_once_for_a_file_it_only_named(tmp_path):
    s = Stub(tmp_path, "write a word memo and a one page word summary", "I saved memo.docx and summary.docx.", wrote=["memo.docx"])
    s.events.append({"type": "files", "files": [{"name": "memo.docx"}], "missing": ["summary.docx"], "broken": []})
    text, _ = s._file_net(0)
    assert text.startswith(FN.WRITE_NEXT) and "summary.docx" in text
    s.events = [{"type": "user", "text": text}, {"type": "assistant", "text": "I saved summary.docx."},
                {"type": "files", "files": [], "missing": ["summary.docx"], "broken": []}]
    assert s._file_net(0) is None                                               # once, not a loop


def test_the_page_never_asks_the_person_to_ask_again():
    js = (Path(A.__file__).parent / "app.js").read_text(encoding="utf-8")
    assert "ask me to make" not in js and "Make it now" in js
