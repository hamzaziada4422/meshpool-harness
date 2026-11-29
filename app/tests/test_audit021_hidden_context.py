"""Audit 0.0.21 U-C4: the injected "Today is ..." context never shows in a visible answer, even when a model echoes
the message it was sent (the test kit's mock did)."""
import threading

import pytest

from meshpool_harness import assistant as AS
from meshpool_harness.agent.core import DATA_RULE

DATE = "Today is Sunday 29 November 2026, 19:09 local time (UTC+02:00)."


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))      # no real memory or instructions in the block
    (tmp_path / "mh").mkdir()


def _block():
    return AS.context_block("make hello.py", rules=True)


def test_context_block_starts_with_the_date_line():
    assert AS._DATE_LINE.match(_block().split("\n")[0]), _block()[:120]


def test_an_echo_with_the_marker_loses_the_hidden_block():
    echo = "You said: make hello.py\n\n​" + _block()
    assert AS.strip_hidden(echo) == "You said: make hello.py"


def test_an_echo_without_the_marker_loses_the_date_line_and_the_rules():
    echo = "Here is your message back:\n\nmake hello.py\n\n" + DATE + "\n" + AS.HONESTY + "\n" + DATA_RULE
    assert AS.strip_hidden(echo) == "Here is your message back:\n\nmake hello.py"


def test_a_reply_that_states_the_date_is_kept():
    for reply in (DATE, "Today is Sunday 29 November 2026.", "Sure.\n\n" + DATE + "\n\nAnything else?"):
        assert AS.strip_hidden(reply) == reply


def test_the_chat_never_shows_or_saves_the_echo(monkeypatch):
    from meshpool_harness.ui import agent_api as A
    got = []

    class S(A.Session):
        def __init__(self):                           # no agent, no files: only emit() and its filters
            self.listeners, self.events, self.lock = [got.append], [], threading.RLock()
    s = S()
    monkeypatch.setattr(A.Session, "_question_state", lambda self, ev: None, raising=False)
    try:
        s.emit({"type": "assistant", "text": "Done.\n\n​" + _block()})
    except Exception:  # noqa: BLE001 - later bookkeeping a bare session lacks: what reached the page is what counts
        pass
    shown = [e for e in got + s.events if e.get("type") == "assistant"]
    assert shown and all(e["text"] == "Done." for e in shown), shown
