"""The files of a chat go only to a service the chat itself uses: no second reading, and no other check, takes them to another one
(core/models.py kept_here). Every way of signing in, against a server on this computer. Invented companies."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import checks as CK  # noqa: E402
from meshpool_harness import harnesses as HS  # noqa: E402
from meshpool_harness import memstore as MS  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.core import context as CTX  # noqa: E402

ASK = "Write a credit memo and a one-slide deck on the $80m loan to Kestrel Ports for the credit committee. Should we lend?"
WORDS = "We recommend to lend the $80m on two conditions, and cover is 1.31x."


@pytest.fixture
def key(monkeypatch, tmp_path):
    """A key endpoint that lists a second model, and everything that is sent to it."""
    sent: list = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, o):
            b = json.dumps(o).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self._json({"object": "list", "data": [{"id": m, "object": "model"} for m in ("m-main", "claude-sonnet-5.5")]})

        def do_POST(self):
            sent.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
            self._json({"choices": [{"message": {"role": "assistant", "content": '{"problems": []}'}, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 10}})
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    for k, v in {"MESHPOOL_BASE_URL": f"http://127.0.0.1:{s.server_port}/v1", "MESHPOOL_API_KEY": "test-key-1234", "MESHPOOL_HOME": str(tmp_path / "home"),
                 "MESHPOOL_MODEL": "m-main", "MH_OFFICE_FINISH_GATE": "1", "MH_OFFICE_GATE_RENDER": "0", "MH_LOOK_REVIEWER": "1"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    monkeypatch.delenv("MH_PROVIDER", raising=False)
    CTX.forget()
    yield sent
    s.shutdown()
    CTX.forget()


@pytest.fixture
def told(monkeypatch):
    out: list = []
    monkeypatch.setattr(CK, "not_checked", lambda *a, **k: out.append(a))
    return out


def _files(d: Path, n: int):
    from docx import Document
    from pptx import Presentation
    m = Document()
    for x in ("Kestrel Ports: term loan of $80m", WORDS, "Revenue rose from $96m in 2024 to $120m in 2026."):
        m.add_paragraph(x)
    m.save(str(d / "Memo.docx"))
    if n > 1:
        p = Presentation()
        p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = "Lend $80m: cover holds in the base case"
        p.save(str(d / "Slides.pptx"))


def _turn(d: Path, **kw):
    g = OF.Gate(d, 0, d / "s", render=False, request=ASK, words=ASK, **kw)
    g.allow = lambda *a: False
    g.step()
    return g


@pytest.mark.parametrize("files", [1, 2])
@pytest.mark.parametrize("writer, goes", [("m-main", True), ("key:m-main", True), ("chatgpt:gpt-6.1", False), ("", False)])
def test_meshpools_own_agent_sends_files_only_where_the_chat_runs(key, told, tmp_path, writer, goes, files):
    d = tmp_path / "p"
    d.mkdir()
    _files(d, files)
    for read in (False, True):                                                    # the look has the single file, or the gate has it
        key.clear()
        g = _turn(d, writer=writer, read=read)
        assert any("two conditions" in x for x in key) is goes
        assert g.reader["read"] is goes
    assert bool([a for a in told if a[0] == "job_reader"]) is not goes
    assert goes or "sign-in" in told[0][2] or "does not know" in told[0][2]


@pytest.mark.parametrize("agent, model, goes", [
    ("codex", "m-main", True), ("codex", "chatgpt:gpt-6.1", False),
    ("pi", "m-main", True), ("pi", "chatgpt:gpt-6.1", False),
    ("claude-agent", "", False),                                                  # an account of its own
])
def test_an_outside_agents_files_stay_with_its_own_account(key, told, tmp_path, monkeypatch, agent, model, goes):
    from meshpool_harness import providers as PV
    monkeypatch.setattr(PV, "ready", lambda p: True)
    d = tmp_path / "p"
    d.mkdir()
    _files(d, 2)
    man = next(h for h in vars(HS).values() if isinstance(h, dict) and h.get("id") == agent)
    monkeypatch.setattr(OF, "changed", lambda *a, **k: ["Memo.docx", "Slides.pptx"])
    OF.run(d, 0, lambda m: None, d / "s", render=False, request=ASK, service=PV.price_base(man, model), writer=model)
    assert any("two conditions" in x for x in key) is goes


@pytest.mark.parametrize("who", ["own agent", "outside agent"])
@pytest.mark.parametrize("why", ["sign-in", "incognito", "no internet"])
def test_a_chat_that_shares_nothing_says_so_once_and_the_footer_every_time(key, told, tmp_path, monkeypatch, why, who):
    """Under every reply it was noise (lead, 26 December 2026). A line that is down is news each time."""
    from meshpool_harness import memstore as MS
    monkeypatch.setattr(MS, "incognito_chat", lambda c: why == "incognito" and c == "c1")
    if why == "no internet":
        monkeypatch.setenv("MH_NO_INTERNET", "1")
    writer, notes = "chatgpt:gpt-6.1" if why == "sign-in" else "m-main", []
    d = tmp_path / "p"
    d.mkdir()
    for turn in range(3):                                  # each turn is a gate of its own, as after a restart of the app
        _files(d, 2)
        if who == "own agent":
            g = _turn(d, writer=writer, scope="c1", read=False)
            assert g.closing_note() == g.note              # the reply is put together from this one
            notes.append(g.note)
        else:
            notes.append(OF.run(d, 0, lambda m: None, d / "s", render=False, request=ASK, writer=writer, service="" if why == "sign-in" else "https://k.example/v1", scope="c1"))
    said = ["No second model has read" in n for n in notes]
    assert said == ([True] * 3 if why == "no internet" else [True, False, False])
    assert len([a for a in told if a[0] == "job_reader"]) == 3
    if who == "own agent" and why == "sign-in":            # another chat is told too
        g = OF.Gate(d, 0, d / "t", render=False, request=ASK, words=ASK, writer=writer, read=False)
        g.allow = lambda *a: False
        g.step()
        assert "No second model has read" in g.note


def test_both_kinds_of_outside_agent_say_where_they_run():
    acp, pi = ((Path(OF.__file__).parent / "harnesses" / f"{f}.py").read_text(encoding="utf-8") for f in ("acp", "pi_rpc"))
    assert "service=PV.price_base(agent.manifest, agent.model)" in acp[acp.index("OF.run("):][:700]
    assert "office_end(self, " in pi and "OF.run(" not in pi             # one end for both


@pytest.mark.parametrize("read", [True, False])
def test_an_incognito_chat_gets_no_second_reading(key, told, tmp_path, read):
    d = tmp_path / "p"
    d.mkdir()
    _files(d, 2)
    MS.incognito_begin("chat7")
    try:
        g = _turn(d, writer="m-main", read=read, scope="chat7")
        assert not key and g.reader["read"] is False and "incognito" in told[0][2]
        MS.incognito_begin("other")
    finally:
        MS.incognito_end("chat7")
    assert _turn(d, writer="m-main", read=read, scope="chat7").reader["read"] is True      # another chat's setting is not this one's
    MS.incognito_end("other")


@pytest.mark.parametrize("model, incognito, second", [("m-main", False, "claude-sonnet-5.5"), ("chatgpt:gpt-6.1", False, ""), ("m-main", True, "")])
def test_the_look_at_one_file_keeps_to_the_same_rule(key, tmp_path, model, incognito, second):
    from meshpool_harness.agent import lookreview as LR
    a = SimpleNamespace(current_model=lambda: model, dir=tmp_path / "chat8")
    if incognito:
        MS.incognito_begin("chat8")
    try:
        assert LR._second_reader(a, False) == second
    finally:
        MS.incognito_end("chat8")


def test_a_side_call_never_leaves_the_chats_service(key, tmp_path, monkeypatch):
    """Whoever names a model for a side call: a chat on a sign-in sends nothing to the key endpoint."""
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    (tmp_path / "proj").mkdir()
    a = core.Agent(str(tmp_path / "proj"), mode="auto")
    monkeypatch.setattr(a, "current_model", lambda: "chatgpt:gpt-6.1")
    with pytest.raises(RuntimeError):
        a._aux_complete("s", WORDS, {}, model="claude-sonnet-5.5")
    assert not key


def test_the_figures_check_of_a_sign_in_chat_sends_nothing_either(key, tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    from meshpool_harness.agent import honesty as H
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    d = tmp_path / "proj"
    d.mkdir()
    a = core.Agent(str(d), mode="auto")
    for model, goes in (("chatgpt:gpt-6.1", False), ("m-main", True)):
        monkeypatch.setattr(a, "current_model", lambda model=model: model)
        got = H.blind_verify([{"id": 1, "file": "Memo.docx", "where": "", "line": WORDS, "nums": H._stated("1.31x")}], [("notes.txt", "Nothing here.")],
                             a._figures_chat())
        assert bool(key) is goes and (got["status"] == "not_verified") is not goes or goes
