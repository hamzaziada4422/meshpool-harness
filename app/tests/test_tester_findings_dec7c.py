"""Regression tests for the 7 Dec 2026 QA report, third part: providers (protocol and model kept after a provider
change), quiet connections, and the remaining usability findings. No network, no model."""
from __future__ import annotations

import sys
import time as _time
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


def _ui(*names: str) -> str:
    """A page script by its current name (settings2.js became settings.js, chat010.js chat.js)."""
    for n in names:
        if (UI / n).is_file():
            return (UI / n).read_text(encoding="utf-8")
    raise FileNotFoundError(names[0])


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    yield tmp_path


def _agent(tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setattr(core.Agent, "_sleep", lambda self, s: None)
    monkeypatch.setattr(core.Agent, "_probe", lambda self, b, k, m: "ok")   # the endpoint is up; this request is stuck
    monkeypatch.setenv("MESHPOOL_BASE_URL", f"https://quiet-{tmp_path.name}.example.com/v1")   # its own health record
    work = tmp_path / "w"
    work.mkdir(exist_ok=True)
    return core, core.Agent(str(work), mode="auto")


class _Clock:
    """core's clock, moved forward by the fake provider instead of by waiting."""
    def __init__(self):
        self.now = _time.time()

    def __getattr__(self, k):
        return getattr(_time, k)

    def time(self):
        return self.now


# ---- Quiet connections: silence has one budget per call ---------------------------------------------------------------

def test_a_provider_that_never_answers_ends_the_step_within_the_budget(tmp_path, monkeypatch):
    core, a = _agent(tmp_path, monkeypatch)
    clock = _Clock()
    monkeypatch.setattr(core, "time", clock)
    monkeypatch.setenv("MH_AGENT_SILENT_S", "300")
    tries = []

    def post(base, key, body, stream):
        tries.append(1)
        clock.now += 120                                  # each try waits out the first-byte timeout
        raise RuntimeError("HTTP 0: The read operation timed out")
    a._post = post
    with pytest.raises(RuntimeError) as e:
        a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})
    assert "sent nothing back" in str(e.value) and "Send the message again" in str(e.value)
    assert len(tries) == 3                                # 360 s of silence, not 600 s and a dozen retries


def test_one_slow_start_is_still_waited_for(tmp_path, monkeypatch):
    core, a = _agent(tmp_path, monkeypatch)
    clock = _Clock()
    monkeypatch.setattr(core, "time", clock)
    n = []

    def post(base, key, body, stream):
        n.append(1)
        clock.now += 120
        if len(n) == 1:
            raise RuntimeError("HTTP 0: The read operation timed out")
        return {"choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1}}, False
    a._post = post
    a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})
    assert len(n) == 2


def test_a_local_server_loading_a_model_has_no_silence_limit(monkeypatch):
    from meshpool_harness.agent import core
    monkeypatch.setenv("MH_AGENT_SILENT_S", "300")
    assert core._silence_budget("http://127.0.0.1:11434/v1", "llama") == 0.0
    assert core._silence_budget("https://api.example.com/v1", "m") >= 300
    monkeypatch.setenv("MH_AGENT_SILENT_S", "0")
    assert core._silence_budget("https://api.example.com/v1", "m") == 0.0


# ---- Provider switching ---------------------------------------------------------------------------------------------

def test_a_new_address_in_settings_never_keeps_the_old_protocol():
    js = _ui("settings.js", "settings2.js")
    base_input = js[js.index('$("#pvBase", b).oninput'):][:200]
    kind_change = js[js.index('$("#pvKind", b).onchange'):][:200]
    assert 'st.wire = "auto"' in base_input and 'st.wire = "auto"' in kind_change


def _session(model, model_base, monkeypatch):
    from meshpool_harness.ui import agent_api as A
    meta = {"model": model, "model_base": model_base}
    monkeypatch.setattr(A, "read_meta", lambda sid: dict(meta))
    monkeypatch.setattr(A, "write_meta", lambda sid, **kw: meta.update(kw) or meta)
    said = []
    s = types.SimpleNamespace(id="c1", agent=types.SimpleNamespace(model=model), emit=said.append)
    return A, s, meta, said


def test_a_chats_model_from_the_previous_provider_gives_way(monkeypatch):
    from meshpool_harness import providers as PV
    monkeypatch.setattr(PV, "key_base", lambda: "https://new.example.com/v1")
    monkeypatch.setenv("MH_MODEL", "new-default")
    A, s, meta, said = _session("old-model", "https://old.example.com/v1", monkeypatch)
    A.Session._model_follows_endpoint(s)
    assert s.agent.model is None and meta["model"] == ""
    assert said and "old-model" in said[0]["text"] and "new-default" in said[0]["text"]


def test_a_chats_model_on_the_same_provider_stays(monkeypatch):
    from meshpool_harness import providers as PV
    monkeypatch.setattr(PV, "key_base", lambda: "https://same.example.com/v1")
    A, s, meta, said = _session("picked", "https://same.example.com/v1/", monkeypatch)
    A.Session._model_follows_endpoint(s)
    assert s.agent.model == "picked" and not said


# ---- OpenAI Responses: a reply cut off mid-JSON is retried ----------------------------------------------------------

def test_a_cut_off_json_reply_is_a_dropped_connection():
    from meshpool_harness.core import wire as W
    assert W._cut_json(b'{"output": [{"type": "mess') and not W._cut_json(b'{"a": 1}') and not W._cut_json(b"oops")


def test_a_cut_off_responses_reply_is_sent_again(monkeypatch):
    from meshpool_harness.core import endpoint as EP
    from meshpool_harness.core import gateway as GW
    from meshpool_harness.core import wire as W
    monkeypatch.setenv("MH_WIRE", "responses")
    monkeypatch.setenv("MH_STREAM", "0")
    monkeypatch.setattr(W.time, "sleep", lambda s: None)
    good = (b'{"id":"r1","object":"response","status":"completed","output":[{"type":"message","role":"assistant",'
            b'"content":[{"type":"output_text","text":"done"}]}],"usage":{"input_tokens":3,"output_tokens":1}}')
    bodies = [good[:40], good]

    class R:
        status = 200
        headers = {}

        def __init__(self, b):
            self.b = b

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(EP, "urlopen", lambda req, t: R(bodies.pop(0)))
    monkeypatch.setattr(W.ST, "read_body", lambda r, t: r.b)
    monkeypatch.setattr(GW, "call", lambda base, key, model, fn, **k: fn())
    led = W.SimpleLedger("agent")
    led.base_url, led.api_key = "https://api.example.com/v1", "k"
    out = led._chat(model="gpt-x", messages=[{"role": "user", "content": "hi"}], retries=2)
    assert not bodies and "done" in str(out)


def test_with_no_retries_left_the_cut_reply_reads_as_a_dropped_connection(monkeypatch):
    from meshpool_harness.agent.core import classify_error
    msg = ("meshpool HTTP 0: the reply was cut off before it ended (40 bytes of JSON that does not parse); "
           "the connection dropped mid-reply")
    assert classify_error(msg) not in ("auth", "quota", "context", "tls")


# ---- Settings: never "works" before a chat with the model went through -------------------------------------------------

@pytest.mark.parametrize("reply,want", [
    ((200, {"choices": [{"message": {"role": "assistant", "content": "pong"}}]}, ""), {"verified": True}),
    ((429, {"error": {"message": "slow down"}}, ""), {"verified": True}),
    ((0, None, "timeout"), {"verified": False}),
    ((200, {"ok": True}, ""), {"verified": False}),                     # a 200 that is no model reply
])
def test_save_says_whether_the_model_answered(monkeypatch, reply, want):
    from meshpool_harness import provider_setup as PS
    from meshpool_harness import providers as PV
    monkeypatch.setattr(PV, "key_base", lambda: "https://api.example.com/v1")
    monkeypatch.setattr(PV, "key", lambda: "sk-test-123456")
    monkeypatch.setattr(PS, "probe_chat", lambda *a, **k: reply)
    assert PS._check_model("m") == want


def test_a_refused_model_is_said_after_save(monkeypatch):
    from meshpool_harness import provider_setup as PS
    from meshpool_harness import providers as PV
    monkeypatch.setattr(PV, "key_base", lambda: "https://api.example.com/v1")
    monkeypatch.setattr(PV, "key", lambda: "sk-test-123456")
    monkeypatch.setattr(PS, "probe_chat", lambda *a, **k: (404, {"error": {"message": "The model `m` does not exist"}}, ""))
    got = PS._check_model("m")
    assert got["verified"] is False and got["refused"]
    monkeypatch.setattr(PS, "probe_chat", lambda *a, **k: (401, {"error": {"message": "bad key"}}, ""))
    assert PS._check_model("m")["refused"]


def test_the_settings_page_shows_the_check(monkeypatch):
    js = _ui("settings.js", "settings2.js")
    assert "sv.refused" in js and "sv.verified" in js
    src = (UI / "server.py").read_text(encoding="utf-8")
    assert 'auth_scheme=j.get("auth_scheme"), check=True)' in src


# ---- The model picker: no two entries with the same name -------------------------------------------------------------

def test_model_names_in_the_picker_are_unique():
    from meshpool_harness.ui import workbench as W
    rows = [{"id": "gpt-4o", "name": "GPT 4o"}, {"id": "gpt-4o-2024-08-06", "name": "GPT 4o"},
            {"id": "gpt-4o", "name": "GPT 4o"}]
    assert [r["id"] for r in W._unique_names(rows)] == ["gpt-4o", "gpt-4o-2024-08-06"]
    js = _ui("settings.js", "settings2.js")
    assert "pvTwin(m, st.models)" in js                 # a shared name in Settings shows each model's id
    app = (UI / "app.js").read_text(encoding="utf-8")
    assert "function modelLabel(id, list)" in app       # the picker tells shared names apart by where they come from


# ---- Chat titles: no collisions, numbers that stay put ----------------------------------------------------------------

def test_chat_titles_never_collide_and_keep_their_number():
    from meshpool_harness.ui import agent_api as A

    def rows():
        return [{"id": "c", "title": "Ok", "created": 3}, {"id": "a", "title": "Ok", "created": 1},
                {"id": "b", "title": "Ok", "created": 2}, {"id": "d", "title": "Ok (2)", "created": 4, "renamed": True}]
    one = {r["id"]: r["title"] for r in A.dedupe_titles(rows())}
    two = {r["id"]: r["title"] for r in A.dedupe_titles(list(reversed(rows())))}
    assert one == two                                   # the same chat gets the same number whatever the order
    assert one["d"] == "Ok (2)" and len({t.lower() for t in one.values()}) == 4
    assert one["a"] == "Ok" and one["b"] == "Ok (3)" and one["c"] == "Ok (4)"


# ---- Narrow window and screen readers ----------------------------------------------------------------------------------

def test_a_narrow_window_keeps_export_progress_and_undo_on_screen():
    css = (UI / "app.css").read_text(encoding="utf-8")
    rule = css[css.index("QA report (390 px)"):]
    assert "@media (max-width:560px)" in rule and "#shareBtn>span{display:none}" in rule
    assert ".turnfoot{flex-wrap:wrap" in rule


def test_a_screen_reader_hears_the_end_a_warning_and_undo_not_the_timer():
    app = (UI / "app.js").read_text(encoding="utf-8")
    chat = _ui("chat.js", "chat010.js")
    assert "function announce(msg, urgent)" in app and 'aria-live", urgent ? "assertive" : "polite"' in app
    assert 'announce(undoWords(r.undone))' in app and 'announce("Undo did not work. "' in app
    assert '<span class="el" aria-hidden="true">' in app          # the ticking timer is not read out
    assert 'announce("The reply is finished.")' in chat and 'announce("Stopped.")' in chat
    assert "if (ev.warn && S.cur && S.cur.ready" in chat


# ---- Undo: the dialog says what Undo will really do ------------------------------------------------------------------

def test_the_undo_dialog_knows_which_files_stay(tmp_path):
    from meshpool_harness.checkpoints import Checkpoints
    root = tmp_path / "proj"
    root.mkdir()
    (root / "calc.py").write_text("v1\n")
    (root / "notes.txt").write_text("n1\n")
    cp = Checkpoints(str(root), tmp_path / "store")
    cp.begin_turn("agent edits")
    (root / "calc.py").write_text("v2\n")
    (root / "notes.txt").write_text("n2\n")
    (root / "new.py").write_text("agent\n")
    cp.end_turn()
    (root / "notes.txt").write_text("human edit\n")     # edited after the agent: Undo leaves it
    plan = cp.revert_to_before(1, dry=True)
    assert plan["restore"] == ["calc.py"] and plan["delete"] == ["new.py"] and plan["kept"] == ["notes.txt"]
    assert (root / "calc.py").read_text() == "v2\n" and (root / "new.py").exists()     # nothing touched
    r = cp.revert_to_before(1)                                                            # and Undo does just that
    assert r["restored"] == ["calc.py"] and r["deleted"] == ["new.py"] and r["kept"] == ["notes.txt"]
    assert (root / "notes.txt").read_text() == "human edit\n"


def test_the_undo_dialog_asks_for_the_plan_first():
    app = (UI / "app.js").read_text(encoding="utf-8")
    body = app[app.index("async function undoTurn(n)"):][:3000]
    assert "/undo_plan`" in body and "stays as it is, it changed after this reply" in body
    assert body.index("/undo_plan`") < body.index('title: "Undo this reply?"')


# ---- A source that could not be read is flagged -----------------------------------------------------------------------

def test_an_unreadable_source_is_said_and_never_all_good(tmp_path, monkeypatch):
    from meshpool_harness import checks as CK
    from meshpool_harness.agent import core
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_LEAN_WORK", "0")               # the Cowork lane, whose read_file reads documents
    work = tmp_path / "w"
    work.mkdir()
    (work / "brief.docx").write_bytes(b"PK\x03\x04 this is not a real document")
    a = core.Agent(str(work), mode="auto", profile="work")
    seen = []

    def post(base, key, body, stream):
        seen.append(body["messages"])
        if len(seen) == 1:
            return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "read_file",
                                                               "arguments": '{"path": "brief.docx"}'}}]},
                                 "finish_reason": "tool_calls"}], "usage": {}}, False
        if len(seen) == 2:
            return {"choices": [{"message": {"role": "assistant", "content": "Here is the summary of the brief."},
                                 "finish_reason": "stop"}], "usage": {}}, False
        return {"choices": [{"message": {"role": "assistant", "content": "I could not read brief.docx."},
                             "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    CK.begin("unread1")
    a.send("Summarise brief.docx.")
    note = [m for m in seen[-1] if m.get("role") == "user" and "could not be read: brief.docx" in str(m.get("content"))]
    assert note
    line = CK.summary("unread1")["line"]
    assert "could not read brief.docx" in line and "all good" not in line.lower()


# ---- MP-00C: one model's 429 does not slow other models on the same key ------------------------------------------------

@pytest.mark.parametrize("text,scoped", [
    ("HTTP 429: Rate limit reached for model-a in organization org-1 on tokens per min (TPM)", True),
    ("HTTP 429: Requests to this deployment have exceeded the rate limit", True),
    ("HTTP 429: per-model limit exceeded, try again later", True),
    ("HTTP 429: Too many requests", False),
    ("HTTP 429: too many concurrent requests for this key", False),
])
def test_a_429_scoped_to_one_model_is_read_as_such(text, scoped):
    from meshpool_harness.core import gateway as GW
    assert GW.model_scoped_429(text, "model-a") is scoped


def test_one_models_429_leaves_the_keys_shared_limit(monkeypatch):
    from meshpool_harness.core import gateway as GW
    monkeypatch.setattr(GW, "_GATES", {})                # this test's own registry, gone after it
    monkeypatch.setattr(GW, "_REG", {})
    base = "https://scope429.example.com/v1"
    a, b = GW.health(base, "k-12345678", "model-a"), GW.health(base, "k-12345678", "model-b")
    assert a.gate is b.gate
    before = b.gate.limit

    def send():
        raise RuntimeError("HTTP 429: Rate limit reached for model-a in organization org-1 on requests per min")
    for _ in range(3):
        with pytest.raises(RuntimeError):
            GW.call(base, "k-12345678", "model-a", send)
    assert b.gate.limit == before                      # model-b's chats keep every slot

    def send_key():
        raise RuntimeError("HTTP 429: Too many requests")
    with pytest.raises(RuntimeError):
        GW.call(base, "k-12345678", "model-a", send_key)
    assert b.gate.limit < before or before == 1        # a key-wide 429 still lowers the shared limit


# ---- The Changed line: a PDF a script made is listed; a file saved with the same bytes is not ----------------------

def test_changed_lists_a_script_made_pdf_and_not_an_identical_rewrite(tmp_path, monkeypatch):
    from meshpool_harness.checkpoints import Checkpoints
    core, a = _agent(tmp_path, monkeypatch)
    root = a.root
    (root / "same.docx").write_bytes(b"PK same bytes")
    cp = Checkpoints(str(root), tmp_path / "store")
    a.checkpoint = cp
    cp.begin_turn("make the memo")
    a._turn_started = core.time.time() - 1
    (root / "memo.pdf").write_bytes(b"%PDF-1.4 the memo")            # a script made it (no edit tool saw it)
    (root / "same.docx").write_bytes(b"PK same bytes")               # a script saved it again, unchanged
    line = a.receipt()
    assert "memo.pdf" in line and "same.docx" not in line


# ---- ... and when a command opened the document (the default route) ------------------------------------------------

@pytest.mark.parametrize("cmd,out,want", [
    ("python3 -c \"import docx; docx.Document('brief.docx')\"",
     "Traceback (most recent call last):\n  ...\ndocx.opc.exceptions.PackageNotFoundError: Package not found at 'brief.docx'",
     [("brief.docx", True)]),
    ("python3 -c \"import openpyxl; openpyxl.load_workbook('a.xlsx'); openpyxl.load_workbook('b.xlsx')\"",
     "zipfile.BadZipFile: File is not a zip file (b.xlsx)", [("a.xlsx", False), ("b.xlsx", True)]),
    ("pdftotext report.pdf -", "Syntax Error: Couldn't find trailer dictionary\nPdfReadError: EOF marker not found",
     [("report.pdf", True)]),
    ("python3 -c \"import pandas as pd; print(pd.read_excel('sales.xlsx').head())\"", "   region  q3\n0  North  10",
     [("sales.xlsx", False)]),
    ("python3 make.py && python3 -c \"import openpyxl; wb=openpyxl.Workbook(); wb.save('out.xlsx')\"",
     "No such file or directory", []),                       # it writes a document: not a read
    ("ls", "No such file or directory", []),
])
def test_a_command_that_could_not_open_a_document_is_read_as_such(cmd, out, want):
    from meshpool_harness.agent import core
    assert core._shell_doc_reads({"cmd": cmd}, out) == want


def test_an_unreadable_source_opened_in_a_command_is_said(tmp_path, monkeypatch):
    from meshpool_harness import checks as CK
    from meshpool_harness.agent import core
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    core_, a = _agent(tmp_path, monkeypatch)
    a.ws.bash = lambda command, *x, **k: ("Traceback (most recent call last):\n  File \"<string>\", line 1\n"
                                          "docx.opc.exceptions.PackageNotFoundError: Package not found at 'brief.docx'"
                                          "\nProcess exited with code 1")
    seen = []

    def post(base, key, body, stream):
        seen.append(body["messages"])
        if len(seen) == 1:
            return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "bash", "arguments":
                 '{"command": "python3 -c \\"import docx; print(docx.Document(\'brief.docx\'))\\""}'}}]},
                                 "finish_reason": "tool_calls"}], "usage": {}}, False
        if len(seen) == 2:
            return {"choices": [{"message": {"role": "assistant", "content": "Here is the summary of the brief."},
                                 "finish_reason": "stop"}], "usage": {}}, False
        return {"choices": [{"message": {"role": "assistant", "content": "I could not open brief.docx."},
                             "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    CK.begin("unread2")
    a.send("Summarise brief.docx.")
    assert [m for m in seen[-1] if m.get("role") == "user" and "could not be read: brief.docx" in str(m.get("content"))], \
        [(m.get("role"), str(m.get("content"))[:160]) for m in seen[-1] if m.get("role") in ("tool", "user")]
    line = CK.summary("unread2")["line"]
    assert "could not read brief.docx" in line and "all good" not in line.lower()
