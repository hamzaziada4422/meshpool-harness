"""0.0.52, the owner's water-cycle deck: a build that was stopped or failed after its slides were written said that nothing
was saved, the next request began again from zero, and "show me the deck as is" got pictures of another chat's old deck."""
import json
import sys
import time
from pathlib import Path

import pytest

from meshpool_harness import checkpoint as CP
from meshpool_harness.agent import office_jobs as OJ
from meshpool_harness.agent import office_mcp_server as O

ASK = "Make a PowerPoint that is in a McKinsey style about the water cycle please"
SLIDES = [
    {"archetype": "cover", "title": "The water cycle", "subtitle": "How water moves"},
    {"archetype": "argument_only", "title": "The sun drives the cycle by lifting water from the oceans",
     "blocks": [{"heading": "Evaporation", "text": "Heat turns surface water into vapour."},
                {"heading": "Condensation", "text": "Rising vapour cools and forms clouds."},
                {"heading": "Rain", "text": "Drops grow until they fall back to the ground."}]},
]


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "home" / "c"))
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr(O, "JOBS", OJ.JOBS)
    monkeypatch.setattr(O, "_scope", lambda: "chat-w")
    monkeypatch.setattr(OJ, "_STOP_AT", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    monkeypatch.setenv("MH_DECK_PREVIEW", "0")
    (tmp_path / "home").mkdir()
    (tmp_path / "P").mkdir()

    def make(slides=SLIDES):
        jid = OJ.new_job("slides", ASK, [], tmp_path / "P", scope="chat-w")
        cp = CP.Checkpoint(OJ.JOBS[jid]["out"])
        cp.put("research", {})
        for i, s in enumerate(slides):
            cp.put(f"slide:{i + 1:02d}", {"slide": s})
        return jid
    return make


def _stop(jid):
    OJ.JOBS[jid].update(result={}, stopped=True, stderr="Stopped.", exit_why="stopped")
    OJ._finish(jid)


def _deck(tmp_path):
    from pptx import Presentation
    got = list((tmp_path / "P").rglob("*.pptx"))
    assert len(got) == 1, got
    return Presentation(str(got[0]))


def test_a_stopped_build_asked_for_gives_a_draft_file(job, tmp_path):
    jid = job()
    _stop(jid)
    assert not list((tmp_path / "P").rglob("*.pptx"))          # Stop alone puts nothing in the folder
    text, failed = O.office_job_status(jid)
    assert not failed and "DRAFT" in text.upper() and ".pptx" in text
    assert len(_deck(tmp_path).slides) == 2
    O.office_job_status(jid)                                    # asked twice: still one file
    _deck(tmp_path)


def test_a_draft_is_given_after_the_office_server_was_started_anew(job, tmp_path):
    jid = job()
    _stop(jid)
    OJ.JOBS.clear()
    text, failed = O.office_job_status(jid)
    assert not failed and ".pptx" in text
    assert len(_deck(tmp_path).slides) == 2


def test_a_stopped_build_with_no_slide_says_it_was_stopped_and_not_memory(job, tmp_path):
    jid = job(slides=[])
    _stop(jid)
    text, failed = O.office_job_status(jid)
    assert failed and "stopped" in text and "memory" not in text and "another chat" in text


@pytest.mark.parametrize("anew", [False, True])
def test_the_same_request_goes_on_from_the_stopped_build(job, tmp_path, anew):
    old = job()
    _stop(old)
    if anew:
        OJ.JOBS.clear()
    new, how = OJ.start("slides", ASK, [], tmp_path / "P", scope="chat-w")
    assert new != old and how == ""
    out = Path(OJ.JOBS[new]["out"])
    assert "slide:02" in CP.Checkpoint(out, read=True).steps()
    seen = tmp_path / "seen.txt"
    OJ.JOBS[new]["cmd"] = [sys.executable, "-c", "import os, json; open(%r, 'w').write(os.environ.get('MH_RESUME', ''));"
                           "print(json.dumps({'ok': True, 'steps': []}))" % str(seen)]
    OJ.run(new)
    assert seen.read_text() == "1"


def test_another_request_starts_from_nothing(job, tmp_path):
    _stop(job())
    new, _ = OJ.start("slides", "Make a deck on the sales of 2025 by region", [], tmp_path / "P", scope="chat-w")
    assert not CP.has_journal(OJ.JOBS[new]["out"])


def test_an_engine_error_after_the_slides_were_written_still_gives_the_file(job, tmp_path):
    jid = job()
    OJ.JOBS[jid]["cmd"] = [sys.executable, "-c", "raise RuntimeError('the last check broke')"]
    OJ.run(jid)
    assert len(_deck(tmp_path).slides) == 2
    text, failed = OJ.report(jid)
    assert not failed and "draft" in text.lower()


def test_the_record_of_a_draft_is_kept(job, tmp_path):
    jid = job()
    _stop(jid)
    O.office_job_status(jid)
    rec = json.loads((Path(OJ.JOBS[jid]["out"]) / "job.json").read_text())
    assert rec["delivered"] and not rec["stopped"] and rec["done"] <= time.time()


FINISHED = ("import json, os, pathlib; from pptx import Presentation; p = Presentation(); "
            "[p.slides.add_slide(p.slide_layouts[6]) for _ in range(5)]; f = str(pathlib.Path(%r) / 'deck.pptx'); p.save(f); "
            "assert os.environ.get('MH_RESUME') == '1'; "
            "print(json.dumps({'ok': True, 'steps': [{'ok': True, 'artifacts': [f], 'answer': 'Built'}]}))")


@pytest.fixture
def draft(job, tmp_path, monkeypatch):
    """A draft in the user's folder, left by a build that ended on an error of its own; its engine then works again."""
    monkeypatch.setattr(O, "SAVE_AS", {})
    monkeypatch.setattr(O, "_project", lambda: tmp_path / "P")
    monkeypatch.setattr(O._CALL, "asked", ASK, raising=False)
    jid = job()
    said = json.dumps({"ok": False, "steps": [{"ok": False, "reason": "The slides engine stopped on an error: x"}]})
    OJ.JOBS[jid].update(asked=ASK, save_as="Water.pptx", cmd=[sys.executable, "-c", f"import sys; print({said!r}); sys.exit(1)"])
    O.SAVE_AS[jid] = "Water.pptx"
    O._run_job(jid, None)
    O._report(jid)                                              # as the call that built it ends: the file gets its name
    real = OJ.new_job

    def new_job(*a, **kw):
        n = real(*a, **kw)
        OJ.JOBS[n]["cmd"] = [sys.executable, "-c", FINISHED % str(OJ.JOBS[n]["out"])]
        return n
    monkeypatch.setattr(OJ, "new_job", new_job)
    return jid


def test_an_error_is_not_called_a_stop_by_the_computer(draft):
    text, _ = OJ.report(draft)
    assert "ran into an error" in text and "by the computer" not in text


@pytest.mark.parametrize("anew", [False, True])
def test_finish_the_deck_goes_on_from_the_draft(draft, tmp_path, monkeypatch, anew):
    (f,) = (tmp_path / "P").rglob("*.pptx")
    assert f.name == "Water.pptx" and len(_deck(tmp_path).slides) == 2
    if anew:
        OJ.JOBS.clear()
        O.SAVE_AS.clear()
    monkeypatch.setattr(O._CALL, "asked", "Yes, finish the deck off.", raising=False)
    text, failed = O.revise_slides(str(f), "finish the deck")
    assert not failed and "finished the draft" in text
    assert len(_deck(tmp_path).slides) == 5                     # one file still: the finished deck took the draft's place
    assert OJ.draft_build("chat-w", "Another message") is None  # it is finished now: a change is a change


def test_the_same_through_make_deck(draft, tmp_path, monkeypatch):
    monkeypatch.setattr(O._CALL, "asked", "please continue", raising=False)
    text, failed = O.make_deck("McKinsey style deck on the water cycle, 10 slides", brief_ok=True)
    assert not failed and len(_deck(tmp_path).slides) == 5


def test_the_agent_does_not_finish_a_draft_unasked(draft, tmp_path):
    (f,) = (tmp_path / "P").rglob("*.pptx")
    assert O._finish_draft(str(f)) is None                      # the same message that made it


def test_a_file_name_never_says_latest_message(tmp_path):
    j = {"scope": "chat-n", "asked": "Latest message:\nMake a deck about the water cycle please", "request": "x"}
    assert "Latest message" not in OJ._described(j, tmp_path / "deck.pptx", tmp_path).name
