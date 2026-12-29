"""0.0.36 real runs were slow and hung: the first approval card waited 30 minutes while the user was away, one PDF was
read about ten times, long replies stopped at 8,192 tokens, an HTTP 402 or a silent endpoint (HTTP 0) held the turn,
and an old chat's resume preamble was 41,000 characters of earlier working. All offline, with fakes."""
import os
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import office_mcp_server as O  # noqa: E402
from meshpool_harness.core import client as CL  # noqa: E402
from meshpool_harness.core import modelcaps as MC  # noqa: E402
from meshpool_harness.core import wire as W  # noqa: E402
from meshpool_harness.harnesses.acp import earlier_context  # noqa: E402
from meshpool_harness.ui import agent_api as API  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.delenv("MESHPOOL_HEADLESS", raising=False)
    monkeypatch.delenv("MH_APPROVAL_TIMEOUT_S", raising=False)
    monkeypatch.delenv("MH_DOC_CACHE", raising=False)
    monkeypatch.delenv("MH_DANGEROUSLY_SKIP_PERMISSIONS", raising=False)


# ---- 1. approval cards while the user is away -------------------------------------------------------------------

class _Ag:
    _stop = False
    title = "t"
    mode = "ask"


def _session(mode="ask", scheduled=None):
    s = API.Session.__new__(API.Session)
    s.events, s.pendings, s._n = [], {}, 0
    s.lock = threading.RLock()
    s.changed = threading.Condition(s.lock)
    s.state, s.scheduled, s.agent = "working", scheduled, _Ag()
    s.agent.mode = mode
    s.mode = mode
    s.emit = lambda ev: s.events.append(ev)
    return s


def test_the_first_card_waits_five_minutes_not_thirty():
    s = _session()
    assert s._approval_limit(s._turn_id) == 300


def test_once_away_later_cards_in_later_turns_wait_seconds_until_the_user_is_back(monkeypatch):
    s = _session()
    monkeypatch.setenv("MH_APPROVAL_TIMEOUT_S", "0.3")
    d, note = s.approve("bash", "Run it?", "ls")
    assert d == "no" and "Ask again when you are back." in note
    monkeypatch.delenv("MH_APPROVAL_TIMEOUT_S")
    s._turn_id += 1                                         # a new turn, the user still away
    assert s._approval_limit(s._turn_id) == s._AWAY_WAIT_S < 60
    threading.Timer(0.2, lambda: s.answer(next(iter(s.pendings)), "yes")).start()
    assert s.approve("bash", "Run it?", "ls")[0] == "yes"   # answering a card: the user is back
    assert s._approval_limit(s._turn_id) == 300


def test_an_away_card_says_seconds_not_minutes(monkeypatch):
    s = _session()
    s._away = True
    monkeypatch.setattr(API.Session, "_AWAY_WAIT_S", 0.2)
    d, note = s.approve("bash", "Run it?", "ls")
    assert d == "no" and "seconds, as the user is away" in note and "minute" not in note


def test_a_reply_to_a_question_means_the_user_is_back():
    s = _session()
    s._away = True
    s.touched = 0
    s.agent.reply = lambda qid, answers: None
    s.reply("q1", [])
    assert s._away is False


def test_bypass_brings_no_card_even_in_an_unattended_run():
    for scheduled in (None, {"id": "x"}):
        s = _session(mode="bypass", scheduled=scheduled)
        d, note = s.approve("bash", "Run it?", "ls", options=[{"id": "ok1", "kind": "allow_once"},
                                                             {"id": "no1", "kind": "reject_once"}])
        assert (d, note) == ("ok1", "") and not s.events and not s.pendings


# ---- 2. the same document read again -----------------------------------------------------------------------------

@pytest.fixture()
def proj(tmp_path, monkeypatch):
    p = tmp_path / "proj"
    p.mkdir()
    monkeypatch.setattr(O._CALL, "project", str(p), raising=False)
    monkeypatch.setattr(O, "_MEMO", {})
    monkeypatch.setattr(O, "_SLOW", {})
    monkeypatch.setattr(O, "_read_ahead_beside", lambda p, **kw: None)
    yield p


def _count_reads(monkeypatch, text="# report.pdf\n## Page 4\nRevenue 100"):
    from meshpool_harness import docread
    calls = []

    def extract(p, **kw):
        calls.append(kw.get("pages"))
        return text
    monkeypatch.setattr(docread, "extract", extract)
    return calls


def test_a_repeat_pdf_read_is_the_cached_text_with_a_note_and_no_second_read(proj, monkeypatch):
    calls = _count_reads(monkeypatch)
    pdf = proj / "report.pdf"
    pdf.write_bytes(b"%PDF-1.4 x")
    first = O.read_document("report.pdf", pages="4")
    assert first == ("# report.pdf\n## Page 4\nRevenue 100", False)
    again = O.read_document(str(pdf), pages="4")
    assert again[1] is False and again[0].startswith(O.SAME_READ) and "Revenue 100" in again[0]
    assert calls == ["4"]
    O.read_document("report.pdf", pages="5")                # another page range is another read
    assert calls == ["4", "5"]
    time.sleep(0.01)
    pdf.write_bytes(b"%PDF-1.4 changed")                    # the file changed: read again
    os.utime(pdf, (time.time() + 5, time.time() + 5))
    assert not O.read_document("report.pdf", pages="4")[0].startswith(O.SAME_READ)
    assert calls == ["4", "5", "4"]


def test_the_read_cache_on_disk_outlives_the_server(proj, monkeypatch):
    (proj / ".meshpool" / "reads").mkdir(parents=True)
    calls = _count_reads(monkeypatch)
    (proj / "memo.docx").write_bytes(b"PK x")
    O.read_document("memo.docx")
    assert list((proj / ".meshpool" / "reads" / "_same").glob("*.txt"))
    monkeypatch.setattr(O, "_MEMO", {})                     # a restarted server: memory is empty
    again = O.read_document("memo.docx")
    assert again[0].startswith(O.SAME_READ) and calls == [None]


def test_no_new_folder_in_a_project_meshpool_never_read_into(proj, monkeypatch):
    _count_reads(monkeypatch)
    (proj / "memo.docx").write_bytes(b"PK x")
    O.read_document("memo.docx")
    assert not (proj / ".meshpool").exists()


def test_a_failed_read_and_a_workbook_are_never_kept(proj, monkeypatch):
    calls = _count_reads(monkeypatch, text="Could not read memo.docx: damaged")
    (proj / "memo.docx").write_bytes(b"PK x")
    O.read_document("memo.docx")
    O.read_document("memo.docx")
    assert calls == [None, None]
    assert O._memo_key("read_document", proj / "memo.docx") is not None
    (proj / "book.xlsx").write_bytes(b"PK x")
    assert O._memo_key("read_document", proj / "book.xlsx") is None


def test_a_repeat_read_financials_costs_no_second_reading(proj, monkeypatch):
    from engines.sheets import scanned

    class Fin:
        notes = []

        def markdown(self):
            return "| Revenue | 100 |"
    calls = []
    monkeypatch.setattr(scanned, "read_financials", lambda p, pages=None: calls.append(pages) or Fin())
    (proj / "fy2025.pdf").write_bytes(b"%PDF-1.4 x")
    first = O.read_financials("fy2025.pdf")
    again = O.read_financials("fy2025.pdf")
    assert "Revenue" in first[0] and again[0].startswith(O.SAME_READ) and calls == [None]


# ---- 3. replies cut at the output limit --------------------------------------------------------------------------

def _reply(text, finish="stop", out=10):
    return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 5, "completion_tokens": out}}


def _client(monkeypatch, replies, phase="phase_2_build"):
    import time as _t
    monkeypatch.setattr(_t, "sleep", lambda s: None)
    cl = CL.LiveClient(phase)
    sent = []

    def chat(**kw):
        sent.append(kw)
        r = replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    cl.ledger.chat = chat
    cl.notify = lambda t: None
    return cl, sent


def test_a_reply_cut_at_the_limit_is_continued_and_joined(monkeypatch):
    cl, sent = _client(monkeypatch, [_reply("Part one, ", "length"), _reply("part two, ", "max_tokens"),
                                      _reply("part three.")])
    r = cl.chat(model="m", messages=[{"role": "user", "content": "write a long memo"}])
    assert r["choices"][0]["message"]["content"] == "Part one, part two, part three."
    assert r["usage"]["completion_tokens"] == 30 and len(sent) == 3
    last = sent[-1]["messages"]
    assert last[-2] == {"role": "assistant", "content": "Part one, part two, "}
    assert "Continue exactly where it stopped" in last[-1]["content"]


def test_continued_at_most_twice(monkeypatch):
    cl, sent = _client(monkeypatch, [_reply("a", "length"), _reply("b", "length"), _reply("c", "length"),
                                      _reply("d")])
    r = cl.chat(model="m", messages=[{"role": "user", "content": "x"}])
    assert r["choices"][0]["message"]["content"] == "abc" and len(sent) == 3


def test_a_small_reply_asked_for_on_purpose_is_not_continued(monkeypatch):
    cl, sent = _client(monkeypatch, [_reply("cod", "length")])
    r = cl.chat(model="m", messages=[{"role": "user", "content": "x"}], max_tokens=12)
    assert r["choices"][0]["message"]["content"] == "cod" and len(sent) == 1


def test_the_output_limit_comes_from_the_model_not_8192(monkeypatch):
    assert CL.output_limit("m", {"limits": {"max_output_tokens": 32000}}) == 32000
    monkeypatch.setattr(MC, "_hints", lambda: [{"match": "acme-writer", "max_output": 64000}])
    assert MC.hint_max_output("acme-writer-2") == 64000 and CL.output_limit("acme-writer-2", {}) == 64000
    assert MC.hint_max_output("other") is None and CL.output_limit("other", {}) == 8192


def test_max_completion_tokens_reaches_the_responses_api():
    body = {"model": "m", "messages": [{"role": "user", "content": "x"}], "max_completion_tokens": 16384}
    assert W.to_responses(body)["max_output_tokens"] == 16384
    from meshpool_harness.core import anthropic_wire as AW
    assert AW.to_request(body)["max_tokens"] == 16384


def test_no_new_cap_on_spending_or_tokens():
    """The owner removed USD and token caps on runs: a continuation adds none."""
    import inspect
    src = inspect.getsource(CL.LiveClient._send_whole)
    assert "budget" not in src.lower() and "usd" not in src.lower()


# ---- 4. HTTP 402 and HTTP 0 ----------------------------------------------------------------------------------------

def test_402_stops_at_once_with_a_clear_message(monkeypatch):
    cl, sent = _client(monkeypatch, [RuntimeError("meshpool HTTP 402: payment required")] * 5)
    with pytest.raises(CL.OutOfCredit) as e:
        cl.chat(model="m", messages=[{"role": "user", "content": "x"}])
    assert str(e.value).startswith("The model provider refused the request: out of credit or budget. Top up or "
                                   "switch model in Settings.")
    assert len(sent) == 1 and CL.classify_error(str(e.value)) == "quota"


def test_a_silent_endpoint_is_tried_twice_more_then_the_step_stops(monkeypatch):
    silent = RuntimeError("meshpool HTTP 0: timed out or connection lost: The read operation timed out")
    cl, sent = _client(monkeypatch, [silent] * 10)
    t0 = time.time()
    with pytest.raises(RuntimeError) as e:
        cl.chat(model="m", messages=[{"role": "user", "content": "x"}])
    assert len(sent) == 3 and "did not answer after 3 tries" in str(e.value) and time.time() - t0 < 5
    assert CL.classify_error(str(e.value)) == "transient"


def test_a_silent_endpoint_that_answers_on_the_second_try_goes_through(monkeypatch):
    silent = RuntimeError("meshpool HTTP 0: timed out or connection lost: The read operation timed out")
    ok = _reply("done")
    cl, sent = _client(monkeypatch, [silent, ok])
    assert cl.chat(model="m", messages=[{"role": "user", "content": "x"}]) is ok and len(sent) == 2


def test_no_network_at_all_is_still_waited_out():
    assert CL.is_network_down("meshpool HTTP 0: <urlopen error [Errno -3] Temporary failure in name resolution>")
    assert not CL.is_network_down("meshpool HTTP 0: timed out or connection lost: The read operation timed out")


# ---- 5. the resume preamble of an old ACP chat -------------------------------------------------------------------

def test_the_resume_preamble_holds_the_last_messages_and_replies_only():
    evs = []
    for i in range(30):
        evs += [{"type": "user", "text": f"question {i}"},
                {"type": "thinking", "text": "SECRET-REASONING " * 200},
                {"type": "assistant", "text": f"working on step {i} " + "w" * 1500},
                {"type": "tool_start", "name": "bash", "title": "DUMP " * 300},
                {"type": "tool_end", "output": "DUMP " * 3000},
                {"type": "assistant", "text": f"final answer {i}"}]
    out = earlier_context(evs)
    assert len(out) <= 6500
    assert "question 29" in out and "final answer 29" in out and "question 26" in out
    assert "question 3 " not in out and "[earlier messages left out]" in out
    assert "SECRET-REASONING" not in out and "DUMP" not in out and "working on step" not in out
    assert out.index("question 28") < out.index("question 29")          # oldest first


def test_a_huge_message_is_shortened_and_the_total_stays_capped():
    evs = [{"type": "user", "text": "Q " + "x" * 50000}, {"type": "assistant", "text": "A " + "y" * 50000}]
    out = earlier_context(evs)
    assert 0 < len(out) <= 6500 and "User: Q" in out and "You: A" in out and "[...]" in out


def test_library_lookups_are_kept_for_a_moment_and_a_write_drops_them(tmp_path, monkeypatch):
    """0.0.36 gate (deck-autodesk, 1318 s): one deck draw looked up library items about 15,000 times, each listing the
    libraries again and opening a new connection: most of a 143 s render. The list and the items are kept for a
    moment for the same settings; a write through kb drops them at once."""
    import threading

    from engines.forge import kb
    calls = {"roots": 0}
    real, me = kb._roots, threading.get_ident()

    class Kept(threading.local):
        """What is kept, for each thread its own: a background reader an earlier test left at work (library-index) asked
        for the libraries in between, was counted, and the main run after #135 and #136 went red on it (4 == 3)."""
        def __init__(self):
            self.d = {"gen": 0, "roots": None, "items": {}}

        def __getitem__(self, k):
            return self.d[k]

        def __setitem__(self, k, v):
            self.d[k] = v

    def counted():
        calls["roots"] += threading.get_ident() == me
        return real()
    monkeypatch.setattr(kb, "_MEMO", Kept())
    monkeypatch.setattr(kb, "ROOTS_TTL_S", 60.0)                   # a slow machine is not a write
    monkeypatch.setattr(kb, "_roots", counted)
    kb.forget()
    for _ in range(50):
        kb.roots()
    assert calls["roots"] == 1
    monkeypatch.setenv("MESHPOOL_KB", str(tmp_path / "other"))   # other settings: listed again
    kb.roots()
    assert calls["roots"] == 2
    lib = kb.create(tmp_path / "other")                            # a write drops what was kept
    assert lib.exists()
    kb.roots()
    assert calls["roots"] == 3
