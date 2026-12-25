"""Replays an ordinary request against the rules that answer a tool call with "Not run", with no model.

A Case is what a person asks, what the chat did before, and the calls a sensible model makes for it. replay() runs it
through a real Agent turn (the desktop app's Work chat: its own choice of tools, its own rules). The calls themselves
are not carried out (the tools answer from a table) unless the case says real=True, so only the rules decide the result."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from meshpool_harness.agent import core as A
from meshpool_harness.agent import office_mcp_server as O

OFFICE = "mcp__meshpool-office__"
# How each rule in core.py and its helpers says that the call did not run.
STOPPED = re.compile(r"\bNot run:|\bwas not run\b|^Skipped: this is the same command")
OTHER_APPS = ("mcp__crm__press_key", "mcp__netlify__deploy_site", "mcp__crm__list_orders")     # apps the person connected


@dataclass
class Case:
    id: str
    ask: str
    calls: tuple                                # each a call, or a list of calls the model sends in one step
    before: tuple = ()                          # earlier turns of the chat: (what was asked, its calls)
    real: bool = False                          # run the shell commands for real, in the chat's folder
    files: dict = field(default_factory=dict)   # file name -> text, in the folder before the turn
    says: dict = field(default_factory=dict)    # office tool -> what it answers
    research_s: float = 0.0                     # seconds of the turn's research time each web_research call takes


def sh(command: str) -> tuple:
    return "shell", {"command": command}


def py(code: str) -> tuple:
    return sh("python3 - <<'PY'\n" + code + "\nPY")


def office(tool: str, **args) -> tuple:
    return OFFICE + tool, args


def edit(path: str, *operations) -> tuple:
    return office("edit_office_file", path=path, operations=list(operations))


def add(path: str, text: str) -> tuple:
    body = "".join("+" + x + "\n" for x in text.splitlines())
    return "apply_patch", {"input": f"*** Begin Patch\n*** Add File: {path}\n{body}*** End Patch"}


def change(path: str, old: str, new: str) -> tuple:
    return "apply_patch", {"input": f"*** Begin Patch\n*** Update File: {path}\n@@\n-{old}\n+{new}\n*** End Patch"}


class Office:
    """The office server as the agent sees it: its real tools, with made-up answers."""
    last_images = None
    chat = ""

    def __init__(self, says):
        self.says, self.n = says, 0

    def schemas(self):
        own = [(OFFICE + n, t[1], t[2]) for n, t in O.TOOLS.items()] + [(n, "In a connected app.", {}) for n in OTHER_APPS]
        return [{"type": "function", "function": {"name": n, "description": d, "parameters": {
            "type": "object", "properties": p}}} for n, d, p in own]

    def has(self, name):
        return name.startswith("mcp__")

    def coerce(self, name, args):
        return args

    def call(self, name, args):
        self.n += 1
        return self.says.get(name.rsplit("__", 1)[-1], f"Done, result {self.n}: {json.dumps(args)[:200]}"), False

    def builtin_tool_names(self, module):
        return set()

    def online_names(self, *a):
        return set()

    def annotations(self, name):
        return {}

    def expand_prompt(self, text):
        return text

    def status(self):
        return []

    def add(self, *a, **k):
        return None

    def abort_calls(self):
        return None


def chat(folder, monkeypatch, says=None):
    """The desktop app's Work chat in this folder, with every approval given."""
    monkeypatch.delenv("MH_PROFILES_DEFAULTS", raising=False)       # the engine the app ships with
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "0")                # the look at finished files asks a model
    table = {"make_deck": "The slides engine finished; its quality checks passed.\nFiles:\n- tea.pptx\nSaved as: tea.pptx",
             "make_document": "Saved the Word document: memo.docx.", **(says or {})}
    a = A.Agent(str(folder), mode="auto", profile="work", sessions_dir=str(folder.parent / (folder.name + "_chats")),
                mcp=Office(table))
    a.chat_mode = True
    monkeypatch.setattr(a, "_permit", lambda *x, **k: (True, ""))   # asking first is not what is tested here
    return a


def _wire(agent, call, cid):
    """The call under the name this chat offers for it: a shell is `shell` or, on Codex's request, `exec_command`."""
    name, args = call
    if name == "shell":
        if "exec_command" in agent._tool_names():
            name, args = "exec_command", {"cmd": args["command"]}
        else:
            args = {"command": ["bash", "-lc", args["command"]]}
    elif name == "apply_patch" and "apply_patch" not in agent._tool_names():      # Codex's request: a patch is a command
        name, args = "exec_command", {"cmd": f"apply_patch <<'EOF'\n{args['input']}\nEOF"}
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def _turn(agent, monkeypatch, ask, steps, tag):
    """One turn: the scripted calls, then a last reply. Returns [(tool, arguments, what the model was told)]."""
    sent, todo = {}, list(steps)

    def model(self, turn):
        turn["calls"] += 1
        if not todo:
            return {"role": "assistant", "content": "The result is in your folder."}, False
        step = todo.pop(0)
        calls = [_wire(self, c, f"{tag}{len(sent) + i}") for i, c in enumerate(step if isinstance(step, list) else [step])]
        sent.update((c["id"], (c["function"]["name"].rsplit("__", 1)[-1], c["function"]["arguments"])) for c in calls)
        return {"role": "assistant", "content": "", "tool_calls": calls}, False
    monkeypatch.setattr(A.Agent, "_chat", model)
    agent.send(ask)
    said = {m["tool_call_id"]: str(m.get("content") or "") for m in agent.messages if m.get("role") == "tool"}
    unknown = [x for x in said.values() if "unknown tool" in x[:80]]
    assert not unknown, f"the case calls a tool this chat does not have: {unknown[0]}"
    return [(*sent[i], said.get(i, "")) for i in sent] + [("", "", "never sent")] * len(todo)


def replay(case: Case, folder, monkeypatch) -> list[tuple[str, str, str]]:
    """Every call of the case's own turn with the answer the model got."""
    for name, text in {"tea.pptx": "deck", **case.files}.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    a = chat(folder, monkeypatch, case.says)
    if not case.real:
        n = iter(range(10 ** 6))                                     # each run prints something new
        monkeypatch.setattr(a.ws, "shell", lambda *x, **k: f"[exit 0]\nresult {next(n)}")
        monkeypatch.setattr(a.ws, "exec_command", lambda *x, **k: (
            f"Chunk ID: a1\nWall time: 0.1 seconds\nProcess exited with code 0\nOutput:\nresult {next(n)}"))
    if case.research_s:
        from meshpool_harness import web
        spent = a._research_spent
        monkeypatch.setattr(web, "research", lambda q, *x, **k: spent(case.research_s) and f"Found: {q}")
    for i, (ask, steps) in enumerate(case.before):
        _turn(a, monkeypatch, ask, steps, f"b{i}_")
    return _turn(a, monkeypatch, case.ask, case.calls, "c")


def stopped(results) -> list[str]:
    """The calls a rule stopped, each as "tool: reason"."""
    return [f"{tool}: {out[:230]}" for tool, _, out in results if STOPPED.search(out[:400]) or out == "never sent"]
