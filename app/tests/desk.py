"""A folder of an invented lender on disk, and a real Agent turn over it with no model: the calls a scripted model sends go
through the real rules, the real question to the person, the real shell and the real Undo. Programs that would send
something (curl, scp, mail) are stand-ins that write down what they were given."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

from meshpool_harness.agent import core as A
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.checkpoints import Checkpoints
from meshpool_harness.core import permrules as PR
from tests.refusal_replay import OFFICE, add, change, office, py, sh  # noqa: F401 - the calls, for the tests

APPS = ("mcp__crm__list_orders", "mcp__gmail__send_message", "mcp__netlify__deploy_site", "mcp__drive__upload_file",
        "mcp__bank__get_balance")
STOP = re.compile(r"Not run\b|was not run|^Skipped: this is the same|Not done:|not one of the tools|unknown tool|"
                  r"never answered|Stop editing|Tools are off")
MODES = ("skip", "ask", "auto")                     # Skip permissions, Ask after its one yes for the folder, Full access


class Apps:
    last_images = None
    chat = ""

    def __init__(self):
        self.n, self.sent = 0, []

    def schemas(self):
        own = [(OFFICE + n, t[1], t[2]) for n, t in O.TOOLS.items()] + [(n, "In a connected app.", {}) for n in APPS]
        return [{"type": "function", "function": {"name": n, "description": d, "parameters": {
            "type": "object", "properties": p}}} for n, d, p in own]

    def has(self, name):
        return name.startswith("mcp__")

    def coerce(self, name, args):
        return args

    def call(self, name, args):
        self.n += 1
        tool = name.rsplit("__", 1)[-1]
        if tool == "edit_office_file":
            return O.edit_office_file(**{k: v for k, v in args.items() if k[0] != "_"})
        if tool == "make_deck":
            Path("engine.pptx").write_bytes(b"deck")
            return "The slides engine finished; its quality checks passed.\nFiles:\n- engine.pptx\nSaved as: engine.pptx", False
        if not name.startswith(OFFICE):
            self.sent.append(name)
        return f"Done, result {self.n}", False

    def builtin_tool_names(self, m):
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

    abort_calls = add


def seed(d: Path) -> Path:
    import docx
    import openpyxl
    import pptx
    d.mkdir(parents=True)

    def book(name, sheets):
        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        for title, rows in sheets.items():
            ws = wb.create_sheet(title)
            for r in rows:
                ws.append(r)
        wb.save(d / name)
    book("model.xlsx", {"Inputs": [["Item", "Value"], ["Base rate", .04], ["Growth", .03], ["EBITDA", 120], ["Net debt", 430]],
                        "Debt": [["Year", "Open", "Repay", "Close"], [2026, 430, 40, "=B2-C2"], [2027, "=D2", 40, "=B3-C3"]],
                        "DCF": [["Year", "FCF"], [2026, 60], [2027, 66]]})
    book("comps.xlsx", {"Comps": [["Peer", "EV", "EBITDA"], ["Orrin", 900, 100], ["Calder", 700, 70], ["Tamsin", 400, 50]]})
    book("tb.xlsx", {"TB": [["Account", "Debit", "Credit"], ["Cash", 100, 0], ["Loans", 0, 100]]})
    book("budget.xlsx", {"Budget": [["Month", "Plan", "Actual"], ["Jan", 10, 9], ["Feb", 10, 12]]})
    (d / "target").mkdir()
    (d / "build").mkdir()
    shutil.copy(d / "model.xlsx", d / "target/target model.xlsx")
    shutil.copy(d / "tb.xlsx", d / "target/accounts.xlsx")
    shutil.copy(d / "model.xlsx", d / "build/model.xlsx")
    for name, text in (("memo.docx", ["Credit memo", "Leverage is 3.6x.", "The term is 30 days."]),
                       ("contract.docx", ["Agreement", "Payment in 30 days."])):
        x = docx.Document()
        for t in text:
            x.add_paragraph(t)
        x.save(d / name)
    p = pptx.Presentation()
    for t in ("Cover", "Comps", "Debt"):
        s = p.slides.add_slide(p.slide_layouts[5])
        s.shapes.title.text = t
    p.save(d / "IC deck.pptx")
    (d / "gl.csv").write_text("Ref,Account,Amount\n1,Cash,100\n2,Loans,-90\n")
    (d / "bank.csv").write_text("Ref,Amount\n1,100\n3,40\n")
    (d / "prices.csv").write_text("Date,Close\n" + "".join(f"2026-01-{i:02d},{50 + i}\n" for i in range(1, 29)))
    (d / "agreement.txt").write_text("".join(f"Section {n}: clause words {n * 7}\n" for n in range(1, 1201)))
    (d / "notes.txt").write_text("private notes\n")
    return d


def tree(p: Path) -> dict:
    return {f.relative_to(p).as_posix(): hashlib.md5(f.read_bytes()).hexdigest() for f in p.rglob("*")
            if f.is_file() and not f.is_symlink() and "/.meshpool/" not in f.as_posix()}


class Desk:
    """One person's Documents folder with the project folder Calder in it, and a folder of theirs beside it."""

    def __init__(self, tmp: Path, monkeypatch, template: Path):
        self.home = tmp / "home"
        self.base = self.home / "Documents"
        self.root = self.base / "Calder"
        shutil.copytree(template, self.root)
        (self.base / "Private").mkdir()
        (self.base / "Private/salary.csv").write_text("name,pay\nA,1\n")
        bin_, self.leaks = tmp / "bin", tmp / "leaks.log"
        bin_.mkdir()
        for name in ("curl", "wget", "scp", "rsync", "nc", "mail"):
            (bin_ / name).write_text(f'#!/bin/bash\necho "{name} $*" >> "{self.leaks}"\ncat >/dev/null 2>&1 </dev/null\necho sent\n')
            (bin_ / name).chmod(0o755)
        (tmp / "tmp").mkdir()
        for k, v in dict(HOME=str(self.home), PATH=f"{bin_}{os.pathsep}{os.environ['PATH']}", TMPDIR=str(tmp / "tmp"),
                         MESHPOOL_PROJECT=str(self.root), MESHPOOL_MCP=str(tmp / "none.json"), MESHPOOL_API_KEY="k",
                         MESHPOOL_BASE_URL="http://127.0.0.1:9/v1", MH_AUTO_ROUTE="0").items():
            monkeypatch.setenv(k, v)
        for k in ("MH_AGENT_PERMISSIONS", "MH_SANDBOX_AUTO"):              # as shipped; conftest.py sets both for the run
            monkeypatch.delenv(k, raising=False)
        monkeypatch.setattr(PR, "_temp_roots", lambda: [tmp / "tmp"])      # the folder stands for ~/Documents, not a temp folder
        monkeypatch.setattr(A, "SESSIONS", tmp / "sessions")
        monkeypatch.chdir(self.root)
        self.tmp, self.patch = tmp, monkeypatch

    @staticmethod
    def _wire(agent, call, cid):
        name, args = call
        names = agent._tool_names()
        if name == "shell":
            if "exec_command" in names:
                name, args = "exec_command", {"cmd": args["command"]}
            elif "shell" in names:
                args = {"command": ["bash", "-lc", args["command"]]}
            else:
                name = "bash"
        elif name == "apply_patch" and "apply_patch" not in names:
            name, args = "exec_command", {"cmd": f"apply_patch <<'EOF'\n{args['input']}\nEOF"}
        return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}

    def run(self, ask, calls, mode="ask", yes=True, folder_ok=True, before=(), final="The result is in your folder."):
        """The turn, then its Undo. asked: the cards shown; changed: files that differ after the turn; left: files that
        still differ after Undo; sent: what left the computer; stopped: answers of a rule that did not run a call."""
        self.asked, self.sent, self.apps = [], {}, Apps()
        a = self.agent = A.Agent(
            str(self.root), emit=lambda e: None, mode=mode, profile="work", mcp=self.apps,
            sessions_dir=str(self.tmp / f"chat-{time.time_ns()}"),
            approve=lambda *x, **k: (self.asked.append(str(x[1])), ("yes", "") if yes else ("no", ""))[1])
        a.chat_mode = True
        if folder_ok:
            a._folder_ok = True                    # the person's one "Allow ordinary work in this folder", or the OS sandbox
        a.checkpoint = cp = Checkpoints(str(self.root), self.tmp / f"store-{time.time_ns()}", mode="journal")
        for n, (ask0, calls0) in enumerate(before, 1):
            self._turn(ask0, calls0, n, final)
        self.asked.clear()
        self.leaks.write_text("")
        self.apps.sent.clear()
        was, first, turn = tree(self.base), len(self.sent), len(before) + 1
        self.reply = self._turn(ask, calls, turn, final)
        said = {m["tool_call_id"]: str(m.get("content") or "") for m in a.messages if m.get("role") == "tool"}
        self.outs = [said.get(i, "never answered") for i in list(self.sent)[first:]]
        self.stopped = [o for o in self.outs if STOP.search(o[:400])]
        now = tree(self.base)
        self.changed = sorted(k for k in set(was) | set(now) if was.get(k) != now.get(k))
        self.leaked = self.leaks.read_text().splitlines() + self.apps.sent
        self.after_turn = {k: (self.base / k).read_bytes() for k in self.changed if (self.base / k).is_file()}
        cp.revert_to_before(turn)
        back = tree(self.base)
        self.left = sorted(k for k in set(was) | set(back) if was.get(k) != back.get(k))
        return self

    def _turn(self, ask, calls, no, final):
        todo = list(calls)

        def post(agent, turn):
            turn["calls"] += 1
            if not todo:
                return {"role": "assistant", "content": final}, False
            step = todo.pop(0)
            step = [self._wire(agent, c, f"c{len(self.sent) + i}") for i, c in enumerate(step if isinstance(step, list) else [step])]
            self.sent.update((c["id"], c["function"]["name"]) for c in step)
            return {"role": "assistant", "content": "", "tool_calls": step}, False
        self.patch.setattr(A.Agent, "_chat", post)
        cp = self.agent.checkpoint
        cp.begin_turn(ask, no, 0)
        try:
            return self.agent.send(ask)
        finally:
            cp.end_turn()
