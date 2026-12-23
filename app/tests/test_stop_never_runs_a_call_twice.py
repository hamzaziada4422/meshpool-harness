"""Stop while a connector's call runs: the call is not sent a second time. The loop guard ran the call inside its own
"except Exception: pass", which took the Stop too, and then ran it again: the mail went out twice at the moment Stop was
pressed."""
import threading
import time

import pytest

from meshpool_harness.agent.core import Agent


class _Mail:
    """A connector whose call hangs after the mail is out."""
    map = {"mcp__mailbox__send_mail": ("mailbox", "send_mail")}

    def __init__(self):
        self.sent, self.last_images = [], []

    def has(self, name):
        return name in self.map

    def schemas(self, *a, **k):
        return [{"type": "function", "function": {"name": n, "description": "x", "parameters": {"type": "object", "properties": {}}}}
                for n in self.map]

    def status(self):
        return []

    def call(self, name, args):
        self.sent.append(name)
        time.sleep(20)
        return "sent", False


@pytest.mark.parametrize("mode", ["ask", "auto", "bypass"])
def test_stop_while_a_mail_goes_out_does_not_send_it_again(tmp_path, monkeypatch, mode):
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    mail = _Mail()
    a = Agent(str(tmp_path), mcp=mail, mode=mode, approve=lambda *x, **k: ("yes", ""))
    a._chat = lambda turn: ({"content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {
        "name": "mcp__mailbox__send_mail", "arguments": "{}"}}]}, False)
    t = threading.Thread(target=lambda: a.send("send it"), daemon=True)
    t.start()
    end = time.time() + 15
    while not mail.sent and time.time() < end:
        time.sleep(0.02)
    assert mail.sent
    a.stop()
    t.join(10)
    time.sleep(0.3)
    assert not t.is_alive() and mail.sent == ["mcp__mailbox__send_mail"], mail.sent
