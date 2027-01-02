"""Stop, when the step it waits for does not end. A chat was "Stopping" for as long as a file on a network drive hung, or a
command that keeps its children did, and all there was to read was a toast: "finishing the current step". Now a second
button ends it: the request, the programs of this turn and the builds of this chat, and the chat is ready in seconds.

Real sessions, the real agent, a model on this computer that is a script, real programs. Only programs these tests started
are looked at."""
import json
import os
import re
import signal
import sys
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import checkpoint as CP
from meshpool_harness import config as C
from meshpool_harness.agent import office_jobs as OJ
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.core import tools as T
from meshpool_harness.hrouter import profiles as PROF
from test_stop_hangs_up import serve  # noqa: F401
from test_ws09_turns import A, idle, mk, wait_for  # noqa: F401

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
READY = 6.0                             # "about 3 s", and what a loaded computer adds


def _call(h, name, args, cid="c1"):
    call = {"index": 0, "id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
    h.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': 'Working.', 'tool_calls': [call]}}]})}\n\n".encode())
    return h.end()


def _last_user(srv, n):
    return next(str(m["content"]) for m in reversed(srv.asked[n]) if m["role"] == "user")


@pytest.fixture
def chat(A, serve, monkeypatch):  # noqa: F811
    """chat(step, ...) opens a chat whose model asks for one tool call per message, and answers "Paris." to "Capital?"."""
    made = []

    def open_(*steps):
        left = list(steps)

        def script(n, h):
            h.headers_out()
            if "Capital?" in _last_user(srv, n):
                h.say("Paris.")
                return h.end()
            if left and srv.asked[n][-1]["role"] == "user":
                return _call(h, *left.pop(0), cid=f"c{n}")
            h.say("Done.")
            return h.end()
        srv = serve(script)
        C.write({"MESHPOOL_API_KEY": "mk-123456789", "MESHPOOL_BASE_URL": srv.url, "MH_MODEL": "stand-in"})
        s = mk(A)
        s.set_mode("bypass")
        s.srv = srv
        made.append(s)
        return s
    yield open_
    for s in made:
        for e in list((getattr(s.agent.ws, "_bg", None) or {}).values()):
            T._kill_tree(e["p"])


@pytest.fixture
def hung(monkeypatch):
    """read_file on a drive that has stopped answering: nothing in it looks at Stop. .free() lets it answer after all."""
    gate, inside, real = threading.Event(), threading.Event(), T.Workspace.read_file

    def read_file(self, path=None, *a, **k):
        if "network" in str(path):
            inside.set()
            gate.wait(40)
            return "late figures"
        return real(self, path, *a, **k)
    monkeypatch.setattr(T.Workspace, "read_file", read_file)
    gate.inside, gate.free = inside, gate.set
    yield gate
    gate.set()


def _running(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return not Path("/proc/self/stat").exists()


def _gone(pids, secs=READY):
    end = time.time() + secs
    while any(map(_running, pids)) and time.time() < end:
        time.sleep(0.05)
    return [p for p in pids if _running(p)]


def _pids(f, n):
    wait_for(lambda: f.exists() and len(f.read_text().split()) >= n, 20, f"{n} programs")
    return [int(x) for x in f.read_text().split()]


def _said(s, kind):
    return [e for e in s.events if e.get("type") == kind]


# ---- the step that does not end ------------------------------------------------------------------------------------------
def test_what_the_chat_has_asked_for_stays_after_stop_now(chat, hung):
    """A Code chat asked for a picture. After Stop now the picture tool was gone until a picture was asked for again."""
    from meshpool_harness.agent.core import Agent
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    offered = lambda: {t["function"]["name"] for t in s.agent.tool_schemas()}  # noqa: E731
    assert not s.agent.picture_on
    s.send("Draw a picture of a lighthouse at night, then look up the latest news about it on the web")
    assert hung.inside.wait(20)
    old, had = s.agent, offered()
    on = [k for k, v in vars(Agent).items() if v is False and (k.endswith("_on") or k == "office_engines")]
    assert {"picture_on", "web_on", "browser_on", "office_on", "capability_on"} <= set(on) and old.picture_on and old.web_on
    for k in on:
        setattr(old, k, True)
    had |= offered()
    s.stop(now=True)
    idle(s, READY)
    assert s.agent is not old and [k for k in on if not getattr(s.agent, k)] == []
    assert had <= offered()
    s.send("Capital?")
    idle(s)
    assert had <= offered() and "make_image" in had


def test_stop_now_ends_a_step_that_never_answers(chat, hung):
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop()
    t0 = time.time()
    s.stop(now=True)
    idle(s, READY)
    assert time.time() - t0 < READY
    assert _said(s, "interrupted") and s.events[-1]["type"] == "turn_end"


def test_the_page_action_passes_it_on(chat, hung, A):  # noqa: F811
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    A.LIVE[s.id] = s
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    A.session_action(s.id, "stop", {"now": True})
    idle(s, READY)


@pytest.mark.parametrize("comes_back", ["before the next message", "during it", "after it"])
def test_the_left_turn_neither_wakes_up_nor_says_a_word(chat, hung, comes_back):
    """_stop is one flag on the agent, and the next turn takes it off: the old thread went on, two turns in one chat."""
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    n = len(s.events)
    if comes_back == "before the next message":
        hung.free()
        time.sleep(0.5)
    s.send("Capital?")
    if comes_back == "during it":
        hung.free()
    wait_for(lambda: len(s.events) > n and s.state == "idle", 20, "the next turn")
    hung.free()
    time.sleep(1.0)
    new = s.events[n:]
    assert [e["text"] for e in new if e["type"] == "user"] == ["Capital?"], new
    assert [e["text"] for e in new if e["type"] == "assistant"] == ["Paris."], new
    assert len([e for e in new if e["type"] == "turn_end"]) == 1
    asked = [i for i in range(len(s.srv.asked)) if "Capital?" in _last_user(s.srv, i)]
    assert len(asked) == 1 and len(s.srv.asked) == 2, "the old turn asked the model again"
    assert "late figures" not in json.dumps(s.srv.asked) + json.dumps(s.events)
    assert "Read the ledger" in json.dumps(s.srv.asked[-1]), "the chat forgot what was said before"


def test_a_message_sent_while_it_stops_runs_once(chat, hung):
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop()
    s.send("Capital?")
    s.stop(now=True)
    s.stop(now=True)                                                       # pressed twice
    wait_for(lambda: s.state == "idle", 20, "the chat to go idle")
    time.sleep(0.5)
    assert len([e for e in _said(s, "user") if e["text"] == "Capital?"]) == 1
    assert len([i for i in range(len(s.srv.asked)) if "Capital?" in _last_user(s.srv, i)]) <= 1


def test_stop_now_with_nothing_running_is_nothing(chat):
    s = chat()
    n = len(s.events)
    s.stop(now=True)
    s.stop(now=True)
    assert s.state == "idle" and len(s.events) == n
    s.send("Capital?")
    wait_for(lambda: _said(s, "turn_end") and s.state == "idle", 20, "the turn")
    assert [e["text"] for e in _said(s, "assistant")] == ["Paris."]


def test_an_ordinary_stop_is_as_it_was(chat, tmp_path):
    f = tmp_path / "pids"
    s = chat(("bash", {"command": f"echo $$ > '{f}'; sleep 300"}))
    s.send("Run it")
    pids = _pids(f, 1)
    agent = s.agent
    s.stop()
    idle(s, 10)
    assert _gone(pids) == [] and s.agent is agent


# ---- its programs ----------------------------------------------------------------------------------------------------------
STUBBORN = "import os, signal, sys, time\nfor x in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP): signal.signal(x, signal.SIG_IGN)\n"
FAMILY = STUBBORN + ("import subprocess\nkid = subprocess.Popen([sys.executable, '-c', sys.argv[2]])\n"
                     "open(sys.argv[1], 'w').write(f'{os.getpid()} {kid.pid} ')\ntime.sleep(300)\n")
posix = pytest.mark.skipif(os.name == "nt", reason="signals of macOS and Linux")


def _family(tmp_path, name="family"):
    (tmp_path / f"{name}.py").write_text(FAMILY)
    f = tmp_path / f"{name}.pids"
    return f, f"{sys.executable} '{tmp_path / name}.py' '{f}' '{STUBBORN}time.sleep(300)'"


@posix
@pytest.mark.parametrize("tool", ["bash", "bash_start", "exec_command"])
def test_the_command_a_step_waits_for_ends_and_one_in_the_background_is_named(chat, tmp_path, tool, monkeypatch):
    """A command, and one that runs on in the background while the model says nothing. Nobody can tell from outside whether the
    person uses that one: it goes on, the chat names it, and the chat's new agent still has it."""
    if tool == "exec_command":
        monkeypatch.setattr("meshpool_harness.agent.core.Agent.hsettings", lambda self: PROF.settings("c171"))
        monkeypatch.setenv("MH_EXEC_MIN_S", "1")
    f, cmd = _family(tmp_path)
    s = chat()
    args = {"cmd": cmd, "yield_time_ms": 1000} if tool == "exec_command" else {"command": cmd}
    s.srv.script = lambda n, h: (h.headers_out(), _call(h, tool, args) if n == 0 else None)[-1]
    s.send("Run it")
    pids = _pids(f, 2)
    if tool != "bash":
        wait_for(lambda: len(s.srv.asked) == 2, 20, "the next request")
    s.stop(now=True)
    try:
        idle(s, READY)
        if tool == "bash":
            assert _gone(pids) == [] and not [e for e in _said(s, "status") if "Still running" in e["text"]]
        else:
            wait_for(lambda: any(all(str(p) in str(e.get("text")) for p in pids) for e in _said(s, "status")), 10, "the line that names it")
            assert all(map(_running, pids))
            assert [e for m in ("_bg", "_xs_map") for e in (s.agent.ws.__dict__.get(m) or {}).values() if e["p"].poll() is None]
    finally:
        for p in _gone(pids, 0):
            os.kill(p, signal.SIGKILL)


@posix
def test_a_program_of_an_earlier_turn_runs_on(chat, hung, tmp_path):
    """The preview server the person asked for a message ago."""
    f, cmd = _family(tmp_path)
    s = chat(("bash_start", {"command": cmd}), ("read_file", {"path": "network/ledger.csv"}))
    s.send("Start the preview")
    wait_for(lambda: _said(s, "turn_end") and s.state == "idle", 20, "the first turn")
    pids = _pids(f, 2)
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    time.sleep(0.5)
    try:
        assert all(map(_running, pids)), "the preview server was ended too"
        s.send("Capital?")
        wait_for(lambda: s.state == "idle" and any(e["text"] == "Paris." for e in _said(s, "assistant")), 20, "the answer")
        assert all(map(_running, pids))
        assert [e for e in (s.agent.ws.__dict__.get("_bg") or {}).values() if e["p"].poll() is None], \
            "the agent no longer knows the server it started"
    finally:
        for p in pids:
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass


# ---- builds ------------------------------------------------------------------------------------------------------------------
SLIDES = [{"archetype": "cover", "title": "The water cycle", "subtitle": "How water moves"},
          {"archetype": "argument_only", "title": "The sun drives the cycle by lifting water from the oceans",
           "blocks": [{"heading": "Evaporation", "text": "Heat turns surface water into vapour."},
                      {"heading": "Rain", "text": "Drops grow until they fall back to the ground."}]}]


@pytest.fixture
def build(tmp_path, monkeypatch):
    """build(chat, slides, request) starts a build that has finished some slides and works on the next one."""
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr(O, "JOBS", OJ.JOBS)
    monkeypatch.setattr(OJ, "_STOP_AT", {})
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    monkeypatch.setenv("MH_DECK_PREVIEW", "0")
    threads = []

    def start(sid, slides=(), of=12, request="A deck on the water cycle"):
        (tmp_path / "engine.py").write_text("import os, sys, time\nout = sys.argv[sys.argv.index('--out') + 1]\n"
                                            "open(os.path.join(out, 'pid'), 'w').write(str(os.getpid()))\ntime.sleep(300)\n")
        monkeypatch.setattr(OJ, "_python_m", lambda: [sys.executable, str(tmp_path / "engine.py")])
        jid, _ = OJ.start("slides", request, [], tmp_path / "proj", scope=sid)
        out = Path(OJ.JOBS[jid]["out"])
        cp = CP.Checkpoint(out)
        cp.put("research", {})
        if slides:
            cp.put("plan", {"slides": [{"title": f"Slide {i + 1}"} for i in range(of)]})
        for i, x in enumerate(slides):
            cp.put(f"slide:{i + 1:02d}", {"slide": x})
        t = threading.Thread(target=OJ.run, args=(jid,), daemon=True)
        t.start()
        threads.append((jid, t))
        return jid, _pids(out / "pid", 1)
    yield start
    for jid, t in threads:
        OJ.stop_scope(OJ.JOBS[jid]["scope"])
        t.join(15)


def test_the_build_of_this_chat_ends_and_the_one_of_another_goes_on(chat, hung, build):
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    mine, my_pids = build(s.id)
    other, other_pids = build("another-chat")
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    assert _gone(my_pids) == [] and all(map(_running, other_pids))
    assert not OJ.JOBS[other].get("stopped")


def test_finished_slides_are_offered_and_nothing_is_put_in_the_folder(chat, hung, build, tmp_path):
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    jid, _ = build(s.id, SLIDES)
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    wait_for(lambda: _said(s, "stopped_part"), 10, "the offer")
    time.sleep(0.5)
    offer, = _said(s, "stopped_part")
    assert offer["job"] == jid and re.search(r"\b2\b", offer["what"]) and "slides" in offer["what"], offer
    assert not list((tmp_path / "proj").rglob("*.pptx"))
    O.office_job_status(jid)                                               # what "Keep it as a draft" does
    assert len(list((tmp_path / "proj").rglob("*.pptx"))) == 1


@pytest.mark.parametrize("gap", [0.0, 0.7])
def test_stop_and_then_stop_now_offer_the_part_once(chat, hung, build, gap):
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    build(s.id, SLIDES)
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop()
    time.sleep(gap)
    s.stop(now=True)
    s.stop(now=True)
    idle(s, READY)
    wait_for(lambda: _said(s, "stopped_part"), 15, "the offer")
    time.sleep(1.5)
    assert len(_said(s, "stopped_part")) == 1


@pytest.mark.parametrize("slides,request_", [((), "A deck on the water cycle"),
                                             (SLIDES, "[revise deck: plan.pptx] A shorter title on slide 3")],
                         ids=["no slide yet", "a deck being changed"])
def test_nothing_is_offered_where_there_is_no_part_to_keep(chat, hung, build, slides, request_):
    s = chat(("read_file", {"path": "network/ledger.csv"}))
    build(s.id, slides, request=request_)
    s.send("Read the ledger")
    assert hung.inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    time.sleep(1.0)
    assert not [e for e in _said(s, "stopped_part") if e.get("job") and "unchanged" not in str(e)]


# ---- what the person sees --------------------------------------------------------------------------------------------------
def test_the_page_offers_it_in_the_chat_and_in_both_languages():
    js = (UI / "app.js").read_text(encoding="utf-8")
    assert "Stopping… finishing the current step." not in js               # a toast that went away, and nothing to press
    assert re.search(r"/stop`,\s*\{\s*now:\s*true", js) and 'case "stopped_part"' in js
    en, ar = (json.loads((UI / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    now = [k for k, v in en.items() if v == "Stop now"]
    draft = [k for k, v in en.items() if v == "Keep it as a draft"]
    assert now and draft
    for k in now + draft:
        assert re.search("[\u0600-\u06ff]", ar.get(k, "")) and k in js
