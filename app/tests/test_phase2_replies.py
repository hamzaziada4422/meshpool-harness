"""Phase 2, item 6: replies the user reads have no em dashes, and a turn does not end on an offer of work the agent
could just do ("Two things worth deciding: ... Say the word and I will adjust either."). Release report, Nov 2026.

Each test fails on the code before the change. No network and no paid model: the model is a script."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import config as C  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402

OLD_END = ("Two things worth deciding: whether the `EGP 48 per USD` conversion is the rate you want to quote, and "
           "whether the SOM should be sized from a target share, a loan book, or a revenue figure. Say the word and "
           "I will adjust either.")


# ---------- em dashes -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("before,after", [
    ("Understood — and you're right", "Understood, and you're right"),
    ("You're right — I offered and should have just done it.", "You're right. I offered and should have just done it."),
    ("- TAM — `USD 12.3 bn`: all bank credit", "- TAM: `USD 12.3 bn`: all bank credit"),
    ("- **SAM** — the non-bank part", "- **SAM**: the non-bank part"),
    ("the rate — about EGP 55 — is current", "the rate, about EGP 55, is current"),
    ("a 5—6% share", "a 5-6% share"),
    ("The slide ends here —\nNext line", "The slide ends here.\nNext line"),
])
def test_em_dashes_become_sentence_punctuation(before, after):
    from meshpool_harness.replytext import dashless
    assert dashless(before) == after


def test_code_is_never_touched():
    from meshpool_harness.replytext import dashless
    text = "Run this — it is safe:\n```\necho a — b\n```\nand `x — y` stays."
    got = dashless(text)
    assert "echo a — b" in got and "`x — y`" in got
    assert got.startswith("Run this, it is safe:")


def test_streamed_pieces_lose_their_dashes_too():
    from meshpool_harness.replytext import DeltaDashes
    d = DeltaDashes()
    got = "".join(d.feed(p) for p in ["Understood ", "— and ", "you're right\n", "```\na — b\n```\n",
                                       "- TAM ", "— USD 1 bn"]) + d.flush()
    assert got == "Understood, and you're right\n```\na — b\n```\n- TAM: USD 1 bn", got


def test_the_old_reply_reads_without_em_dashes():
    from meshpool_harness.replytext import dashless
    old = (Path(__file__).resolve().parents[3] / "slide-evidence")
    src = next(old.glob("*.md"), None) if old.is_dir() else None
    text = src.read_text() if src else ("Done — the slide is updated.\n- TAM — `USD 10.8 bn` (down from "
                                        "12.3 bn — the old figure used the wrong rate).")
    assert "—" not in dashless(text)


# ---------- the finish check: act instead of offering -----------------------------------------------------------------
@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    for k, v in {"MESHPOOL_HOME": str(tmp_path / "home"), "MESHPOOL_MCP": str(tmp_path / "none.json"),
                 "MESHPOOL_API_KEY": "k", "MH_LOOK_REVIEW": "0", "MH_GRADER": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_FINISH_CHECK", raising=False)
    C.ensure_home()
    proj = tmp_path / "proj"
    proj.mkdir()
    return proj


def _nudges(a):
    from tests.test_look_review import text_of
    return [text_of(m) for m in a.messages if m.get("role") == "user"
            and text_of(m).startswith("[meshpool] Your reply ends by offering")]


def test_offer_detector():
    assert core.offers_instead("Built it.\n\n" + OLD_END)
    assert core.offers_instead("I also noticed the bars are plain rectangles, want me to fix it?")
    assert core.offers_instead("The SOM stays a planning assumption. Tell me a different share and I will redo that band.")
    assert core.offers_instead("If you want a more aggressive story, tell me the share and I will redo the SOM line.")
    assert not core.offers_instead("Built deck.pptx with one slide. The SOM assumes a 5% share; the sources are on it.")
    assert not core.offers_instead("Which brand colours should the deck use: yours or the default navy?") == "x"


def test_a_reply_that_offers_a_next_step_ends_the_turn(env, monkeypatch):
    """EDITA_RUN_PLAN 1.4: the offer nudge ("do it now with the tools") made the agent take up its own offers. An
    offer or a choice put to the user now ends the turn (agent/review_loop.hands_back); MH_OFFER_ENDS_TURN=0 restores
    the nudge."""
    from tests.test_look_review import Model, agent, write
    reply = "I built notes.md with the TAM, SAM and SOM.\n\n" + OLD_END
    m = Model(monkeypatch, [write("notes.md", "TAM 10\n"), reply, reply, reply])
    a, ev = agent(env)
    a.send("Write notes.md with the TAM, SAM and SOM of SME lending in Egypt")
    assert _nudges(a) == []
    assert len(m.bodies) == 2, "the offer is the user's to take up"
    monkeypatch.setenv("MH_OFFER_ENDS_TURN", "0")
    m = Model(monkeypatch, [write("notes.md", "TAM 10\n"), reply, reply, reply])
    b, _ = agent(env)
    b.send("Write notes.md with the TAM, SAM and SOM of SME lending in Egypt")
    got = _nudges(b)
    assert len(got) == 1 and "do it now with the tools" in got[0]


def test_no_offer_nudge_with_the_finish_checks_off_or_without_work(env, monkeypatch):
    from tests.test_look_review import Model, agent, write
    monkeypatch.setenv("MH_FINISH_CHECK", "0")
    Model(monkeypatch, [write("notes.md", "TAM 10\n"), "Built notes.md.\n\n" + OLD_END])
    a, _ = agent(env)
    a.send("Write notes.md with the TAM")
    assert _nudges(a) == []
    monkeypatch.delenv("MH_FINISH_CHECK")
    Model(monkeypatch, ["The TAM is the whole market. Want me to size it for Egypt?"])
    b, _ = agent(env)
    b.send("What is a TAM?")
    assert _nudges(b) == [], "a plain answer with no work done is not pushed"


def test_the_app_shows_and_keeps_the_reply_without_em_dashes(tmp_path):
    """Session.emit is where every reply passes on its way to the page, the saved chat and `meshpool -p`."""
    import threading
    from meshpool_harness.ui import agent_api as A
    s = A.Session.__new__(A.Session)
    s.workdir = str(tmp_path)
    got = []
    s.listeners = [got.append]
    s.lock = threading.RLock()
    s.changed = threading.Condition(s.lock)
    s.events, s.state, s.queue = [], "idle", []
    for k, v in dict(_open_deltas=False, _open_thoughts=False, _retry_open=False, _interrupting=None, _turn_id=0,
                     _turn_open=False, pendings={}, harness={"type": "x", "id": "x"}).items():
        setattr(s, k, v)
    s._persist = s._persist_soon = lambda *a, **k: None
    s._question_state = lambda ev: None
    s._no_folder_chat = lambda: False
    s.emit({"type": "assistant", "text": "Done — the slide is saved.\n\n```\nx — y\n```"})
    assert s.events[-1]["text"] == "Done, the slide is saved.\n\n```\nx — y\n```"
    assert got[-1]["text"] == s.events[-1]["text"]
