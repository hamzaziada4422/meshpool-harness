"""A chat that asks for a PowerPoint (or a Word document, workbook or PDF) gets one, whichever agent it runs on.

Found by the owner on 0.0.7: "can you create a ppt on coffee" was answered with "I can't". Three causes: the pace
check took it for a quick question and its note says "Do not create or change files"; Meshpool Code in Codex style
had no office tools; and a chat could not change agent without starting over.
"""
import json

import pytest

from meshpool_harness import capabilities as CAP
from meshpool_harness import config as C
from meshpool_harness import harnesses as HR
from meshpool_harness import pace as PACE


@pytest.mark.parametrize("text, want", [
    ("can you create a ppt on coffee", ["presentation"]),
    ("make a powerpoint about our Q3 results", ["presentation"]),
    ("I need slides for a talk about coffee", ["presentation"]),
    ("give me a pitch deck for investors", ["presentation"]),
    ("write a memo about the launch", ["document"]),
    ("create an excel model of our revenue", ["spreadsheet"]),
    ("export the results as xlsx", ["spreadsheet"]),
    ("turn this into a PDF", ["pdf"]),
    ("can you make me a word doc and a spreadsheet", ["document", "spreadsheet"]),
    ("hi", []),
    ("summarize this pdf", []),                 # a file the user has: reading, not making
    ("review my slides", []),
    ("fix the bug in deck.py", []),
    ("what are good presentation skills", []),
])
def test_what_a_message_asks_to_make(text, want):
    assert CAP.needs(text) == want


@pytest.mark.parametrize("text", ["can you create a ppt on coffee", "could you make an xlsx of this",
                                  "can you do a quick deck on X"])
def test_a_file_to_make_is_never_a_quick_question(text):
    """The quick note says "Do not create or change files": a deck request must never get it."""
    assert PACE.classify(text) == "normal"
    assert PACE.classify("what is the capital of France") == "quick"     # quick questions still are


def test_every_meshpool_agent_can_make_office_files():
    for h in ({"id": "meshpool-work", "type": "builtin"}, {"id": "meshpool-code", "type": "builtin"},
              {"id": "pi", "type": "pi"}, {"id": "hermes", "type": "acp"}):
        assert CAP.of_harness(h) == CAP.OFFICE, h
    assert CAP.of_harness({"id": "custom", "type": "acp", "office": False}) == frozenset()


def test_pick_keeps_a_capable_agent_and_moves_off_one_that_cannot():
    ready = {"meshpool-work": {"id": "meshpool-work", "type": "builtin"},
             "custom": {"id": "custom", "type": "acp", "office": False},
             "pi": {"id": "pi", "type": "pi"}}
    assert CAP.pick(["presentation"], "pi", [], ready) == "pi"                          # it can: it stays
    assert CAP.pick(["presentation"], "custom", ["pi", "meshpool-work"], ready) == "pi"  # Auto's order among those that can
    assert CAP.pick([], "custom", [], ready) == "custom"                                 # nothing to make: no move
    assert CAP.pick(["presentation"], "custom", [], {"custom": ready["custom"]}) is None  # none can: say so


def test_the_note_says_it_can_and_names_the_tools():
    n = CAP.note(["presentation"])
    assert n.startswith(CAP.SEP) and "from deck import Deck" in n and "Do not answer that you cannot" in n
    assert CAP.note([]) == ""


class _MCP:
    def __init__(self, names):
        self.names = names

    def schemas(self):
        return [{"type": "function", "function": {"name": n, "description": "", "parameters": {"type": "object"}}}
                for n in self.names]


def test_codex_style_shows_office_tools_only_once_a_message_asks_for_a_file(tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    a = core.Agent(str(tmp_path), profile="code")
    monkeypatch.setattr(a, "_codex", lambda: True)
    a.mcp = _MCP(["mcp__meshpool_office__make_deck", "mcp__meshpool-assistant__search_chats", "mcp__github__search"])
    names = [t["function"]["name"] for t in a.tool_schemas()]
    assert "mcp__meshpool_office__make_deck" not in names and "mcp__github__search" in names
    assert "mcp__meshpool-assistant__search_chats" in names
    a.office_on = True
    names = [t["function"]["name"] for t in a.tool_schemas()]
    assert "mcp__meshpool_office__make_deck" in names and "mcp__meshpool-assistant__search_chats" in names


@pytest.fixture
def chat(tmp_path, monkeypatch):
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "mh" / "meshpool.config"))
    (tmp_path / "mh").mkdir()
    sessions = tmp_path / "mh" / "runs" / "sessions"
    monkeypatch.setitem(A.Agent.__init__.__globals__, "SESSIONS", sessions)
    monkeypatch.setattr(A, "SESSIONS", sessions)
    monkeypatch.setattr(A.Session, "_start_mcp", lambda self: self._mcp_ready.set())
    C.write({"MESHPOOL_API_KEY": "mk-123456789"})
    proj = tmp_path / "proj"
    proj.mkdir()
    return A, proj


def test_a_chat_on_an_agent_that_cannot_moves_with_its_history(chat, monkeypatch):
    """The chat runs on an agent without office tools; a PowerPoint request moves it to one that has them, in the same
    chat, with what was said so far, and says which agent took over."""
    A, proj = chat
    from meshpool_harness import harness_router as HRT
    s = A.Session(workdir=str(proj), harness="meshpool-work", kind="cowork")
    s.harness = {"id": "custom", "name": "Custom Agent", "type": "acp", "office": False}   # as if it ran on one
    s.emit({"type": "user", "text": "hi"})
    s.emit({"type": "assistant", "text": "Hello! How can I help?"})
    monkeypatch.setattr(HRT, "_ready", lambda kind: {"meshpool-work": HR.get("meshpool-work"),
                                                     "custom": dict(s.harness)})
    monkeypatch.setattr(HRT, "route", lambda text, kind: {"ranking": [{"harness": "meshpool-work"}]})
    caps = s._capability_turn("can you create a ppt on coffee")
    assert caps == ["presentation"]
    assert s.harness["id"] == "meshpool-work" and isinstance(s.agent, A.Agent)
    assert [m["role"] for m in s.agent.messages[1:]] == ["user", "assistant"]          # the chat so far went along
    assert s.agent.office_on is True and s.agent.id == s.id                           # same chat, office tools on
    st = [e for e in s.events if e.get("handoff")]
    assert st and "Custom Agent cannot make PowerPoint presentations" in st[-1]["handoff"]["reason"]
    saved = json.loads((A.SESSIONS / s.id / "session.json").read_text())
    assert saved["harness"] == "meshpool-work"                                        # reopens on the new agent


def test_a_chat_on_a_capable_agent_stays_and_gets_the_tools(chat, monkeypatch):
    A, proj = chat
    s = A.Session(workdir=str(proj), harness="meshpool-code", kind="code")
    agent = s.agent
    assert s._capability_turn("make a deck about our architecture") == ["presentation"]
    assert s.agent is agent and s.harness["id"] == "meshpool-code" and agent.office_on is True
    assert not any(e.get("handoff") for e in s.events)
    assert s._capability_turn("fix the failing test") == []


@pytest.mark.parametrize("place", ["meshpool's attachments for this chat", "/home/ana/Invoices (2026)"])
def test_with_a_file_attached_the_note_is_true_for_a_question_and_for_a_change(chat, place):
    """54 invoices attached and "Add up all these invoices": the hidden note said "This message changes a file that
    exists. Change that file". "Raise the growth rate to 8%" still needs it: do not rebuild it, recalculate once."""
    from meshpool_harness import chat_text as CHAT
    A, proj = chat
    s = A.Session(workdir=str(proj), harness="meshpool-code", kind="code")
    att = f"\n\nAttached files (in {place}): /h/chat-1/ALD-2601.docx, /h/chat-1/BER-2601.xlsx, /h/chat-1/deck.pptx"

    def note(ask):
        caps = s._capability_turn(ask)
        assert s.agent.office_on is True
        return CHAT.file_note(caps, ask)
    for ask in ("Add up all these invoices by supplier, net and VAT, in a table. How many are there?", "Is the total correct?",
                "Raise the growth rate to 8% and tell me what moved.", "Shorten the second paragraph with tracked changes",
                "Change the title to 'Board update'", "Add a slide on pricing"):
        said = note(ask + att)
        assert "This message changes a file" not in said and "If this message only asks something, answer it and change no file" in said, ask
        assert "do not rebuild it" in said and "recalculate once" in said and "Tracked changes" in said
    assert "This message changes a file that exists" in note("In BER-2601.xlsx add a Value column" + att)          # the person names the file
    assert "This message changes a file that exists" in note("In BER-2601.xlsx add a Value column")
    assert note("Which of these offers would you set aside, and why?") == ""


def test_when_no_agent_can_the_chat_says_so(chat, monkeypatch):
    A, proj = chat
    from meshpool_harness import harness_router as HRT
    s = A.Session(workdir=str(proj), harness="meshpool-work", kind="cowork")
    s.harness = {"id": "custom", "name": "Custom Agent", "type": "acp", "office": False}
    monkeypatch.setattr(HRT, "_ready", lambda kind: {"custom": dict(s.harness)})
    monkeypatch.setattr(HRT, "route", lambda text, kind: {"ranking": []})
    assert s._capability_turn("make a powerpoint") == []
    assert any("No agent in meshpool can make PowerPoint presentations" in (e.get("text") or "") for e in s.events)


def test_switching_agent_mid_chat_keeps_the_chat(chat):
    """Picking another agent in a chat used to start a new chat; now the chat continues there with its history."""
    A, proj = chat
    s = A.Session(workdir=str(proj), harness="meshpool-work", kind="cowork")
    s.emit({"type": "user", "text": "plan a launch"})
    s.emit({"type": "assistant", "text": "Here is a plan."})
    cid = s.id
    s.switch_harness("meshpool-code")
    assert s.id == cid and s.harness["id"] == "meshpool-code" and s.agent.profile == "code"
    assert [m["content"] for m in s.agent.messages[1:]] == ["plan a launch", "Here is a plan."]
    assert any("You switched this chat to meshpool code" in (e.get("handoff") or {}).get("reason", "") for e in s.events)
    with pytest.raises(ValueError, match="Auto picks"):
        s.switch_harness("meshpool-auto")
    s.state = "working"
    with pytest.raises(ValueError, match="before switching"):
        s.switch_harness("meshpool-work")


def test_meshpools_servers_keep_proxy_and_settings_under_a_filtering_agent(monkeypatch, tmp_path):
    """Hermes starts MCP servers with only PATH, HOME, USER, LANG, LC_ALL, TERM, SHELL, TMPDIR plus the server's own
    env. Without the proxy and CA settings the office server could not reach the model and make_deck returned an empty
    dossier in 2 s (found with testkit/deck_matrix.py). Each server's own env now carries them."""
    from meshpool_harness.harnesses import acp
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.corp:3128")
    monkeypatch.setenv("SSL_CERT_FILE", "/etc/corp-ca.pem")
    monkeypatch.setenv("MH_MODEL", "deepseek-v4.1-flash")
    monkeypatch.setenv("UNRELATED_TOKEN", "do-not-pass")
    spec = acp.office_server([str(tmp_path)])
    own = {e["name"]: e["value"] for e in spec["env"]}
    hermes_env = {k: v for k, v in {"PATH": "/bin", "HOME": "/h", "AWS_SECRET": "x"}.items()
                  if k in {"PATH", "HOME", "USER", "LANG", "LC_ALL", "TERM", "SHELL", "TMPDIR"}}
    hermes_env.update(own)                                      # what Hermes' _build_safe_env hands the server
    assert hermes_env["HTTPS_PROXY"] == "http://proxy.corp:3128" and hermes_env["SSL_CERT_FILE"] == "/etc/corp-ca.pem"
    assert hermes_env["MH_MODEL"] == "deepseek-v4.1-flash" and "UNRELATED_TOKEN" not in hermes_env
    assert own["MESHPOOL_PROJECT"] == str(tmp_path.resolve())    # the server's own settings win


def test_a_deck_request_waits_for_the_office_tools_to_start(chat, monkeypatch):
    """The office tools come from an MCP server that starts with the chat; a first message asking for a deck ran
    before it was up, so the agent had no make_deck and built the deck by hand in the shell (158 calls)."""
    import threading
    import time
    A, proj = chat
    monkeypatch.setattr(A.Session, "_start_mcp", lambda self: None)       # the servers are still starting
    s = A.Session(workdir=str(proj), harness="meshpool-code", kind="code")
    threading.Timer(0.4, s._mcp_ready.set).start()
    t0 = time.time()
    assert s._capability_turn("make a powerpoint about our architecture") == ["presentation"]
    assert time.time() - t0 < 25 and s.agent.office_on
    assert any(e.get("text") == "Starting the office tools..." for e in s.events)
    t0 = time.time()
    assert s._capability_turn("fix the failing test") == [] and time.time() - t0 < 2   # other messages never wait


def test_a_named_input_file_is_not_a_file_to_make():
    """0.0.36 stress: "Write a short Word report on orders.xlsx" was read as asking for a workbook too, and the app said
    "No workbook was saved"; a question about orders.xlsx that said "don't make a file" got a workbook note."""
    from meshpool_harness import capabilities as C
    assert C.needs("Write a short Word report on orders.xlsx: which regions and products sell best.") == ["document"]
    assert C.needs("Which region in orders.xlsx has the highest revenue (Qty x Price)? Just tell me, don't make a "
                   "file.") == []
    assert C.needs("Which region in orders.xlsx has the highest revenue?") == []
    assert C.needs("Turn notes.docx into a deck") == ["presentation"]
    assert C.needs("Convert report.docx to pdf") == ["pdf"]
    assert C.needs("Make a deck from the attached pdf") == ["presentation"]
    assert C.needs("Make budget.xlsx for my coffee shop") == ["spreadsheet"]          # a name to save under still counts
    assert C.needs("Save it as budget.xlsx") == ["spreadsheet"]
    assert C.needs("Extract the table in report.pdf into an Excel file.") == ["spreadsheet"]


@pytest.mark.parametrize("ask,want", [
    ("Can you do what Henrik asks for in the brief. Everything we have is attached", []),
    ("Make what the brief asks for", []), ("can you do what's in the attached letter", []),
    ("Put together the 5 slides described in the attached memo", ["presentation"]),
    ("Build the Excel model from the brief", ["spreadsheet"]), ("Prepare a memo from the brief", ["document"]),
    ("Write a brief for the board", ["document"]), ("Please prepare the brief for Henrik", ["document"]),
    ("Write a report on the move and put a cost table in the report", ["document"])])
def test_a_document_that_holds_the_task_is_not_the_file_to_make(ask, want):
    """A buyout brief asked for an Excel model and 5 slides; the model was told the message wanted a Word document (26 Dec 2026)."""
    assert CAP.needs(ask) == want


@pytest.mark.parametrize("ask,want", [
    ("Larkhill, see Graham's voice note for what he wants. draft cert, letter and the SFA definitions attached", []),
    ("Do what the voice note says. Last year's report and the budget spreadsheet are attached.", []),
    ("Draft a letter to the bank, figures attached", ["document"]),
    ("Need the teaser tonight. Rules in the mandate letter sched 2, pls read it", []), ("Write the terms down in a short letter", ["document"]),
    ("Make a deck. Report attached", ["presentation"]), ("Prepare a memo from the brief. Budget workbook enclosed", ["document"])])
def test_what_is_sent_along_is_not_what_is_wanted(ask, want):
    """A lender sent a certificate, a letter and definitions, and the model was told the message might ask for a Word document (26 Dec 2026)."""
    assert sorted(CAP.needs(ask)) == sorted(want)
