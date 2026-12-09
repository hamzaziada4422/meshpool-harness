"""Run a real chat (the app's agent loop, its transport, its real tools including the office MCP server) against a replay
model, and read back what a person would see: the chat's final state, what the model was sent, the files in the project."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from tests.golden.replay import Replay


class Outcome:
    def __init__(self, session, replay: Replay, proj: Path):
        self.s, self.replay, self.proj = session, replay, proj

    @property
    def state(self):
        return self.s.state

    @property
    def requests(self):
        return self.replay.requests

    def files(self, *suffix) -> list[Path]:
        return sorted(p for p in self.proj.rglob("*") if p.is_file() and not any(
            part.startswith(".") for part in p.relative_to(self.proj).parts) and (not suffix or p.suffix in suffix))

    def trace(self) -> list[dict]:
        """The run's trace rows (core/runtrace.py), from the chat's session folder."""
        from meshpool_harness.core import runtrace as RT
        return RT.rows(self.s.agent.dir)

    def sent_to_model(self) -> str:
        """Everything the model was shown after its first request: the tool results and the agent's own notes."""
        out = []
        for body in self.requests[1:]:
            for m in body.get("messages") or []:
                c = m.get("content")
                if isinstance(c, list):
                    c = " ".join(str(x.get("text", "")) if isinstance(x, dict) else str(x) for x in c)
                if m.get("role") in ("tool", "user") and c:
                    out.append(str(c))
        return "\n".join(out)

    def tool_results(self) -> list[str]:
        res = []
        for m in (self.requests[-1].get("messages") or []) if self.requests else []:
            if m.get("role") == "tool":
                c = m.get("content")
                res.append(c if isinstance(c, str) else json.dumps(c))
        return res

    def last_reply(self) -> str:
        for m in reversed(getattr(self.s.agent, "messages", []) or []):
            if m.get("role") == "assistant" and m.get("content") and not m.get("tool_calls"):
                return str(m["content"])
        return ""


def wait_idle(s, timeout: float = 120) -> None:
    end = time.time() + timeout
    time.sleep(0.2)
    with s.changed:
        while s.state in ("working", "waiting") and time.time() < end:
            s.changed.wait(0.3)


def send_again(out: "Outcome", text: str = "continue", timeout: float = 120) -> "Outcome":
    """The user's next message in the same chat (after an error told them to send "continue")."""
    out.s.send(text)
    wait_idle(out.s, timeout)
    return out


def errors(out: "Outcome") -> list[dict]:
    return [e for e in out.s.events if e.get("type") == "error"]


def run_flow(proj: Path, replay: Replay, prompt: str, timeout: float = 60, **chat_kw) -> Outcome:
    from meshpool_harness import chats
    v = chats.create({"workdir": str(proj), "mode": "auto", **chat_kw})
    s = chats.get(v["id"])
    s.send(prompt)
    end = time.time() + timeout
    time.sleep(0.2)
    with s.changed:
        while s.state in ("working", "waiting") and time.time() < end:
            s.changed.wait(0.3)
    return Outcome(s, replay, proj)


def transcript(out: Outcome, width: int = 400) -> str:
    """The last request's conversation, short: what the model was told after each of its calls (for a failing assert)."""
    lines = []
    for m in (out.requests[-1].get("messages") or []) if out.requests else []:
        c = m.get("content")
        if isinstance(c, list):
            c = " ".join(str(x.get("text", "")) if isinstance(x, dict) else str(x) for x in c)
        calls = ",".join((t.get("function") or {}).get("name", "") for t in (m.get("tool_calls") or []))
        if m.get("role") == "system":
            continue
        lines.append(f"[{m.get('role')}{':' + calls if calls else ''}] {str(c or '')[:width]!r}")
    return "\n".join(lines)
