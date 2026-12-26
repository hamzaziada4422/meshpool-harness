"""Plays one turn of a Work chat with a scripted model, for tests/test_being_correct.py. No network, no real model.

The files are real, attached the way the app attaches them (attach_notes.note), and read with the app's own readers
(office_mcp_server.read_document, the shell). Only the model, web pages and outside apps are scripts."""
import json
import os
import types
from pathlib import Path

from meshpool_harness import attach_notes as AN
from meshpool_harness.agent import core, honesty, intent

READ = "mcp__meshpool-office__read_document"
FETCH = "mcp__meshpool-web__fetch_url"
MAIL = "mcp__gmail__send_email"


class Apps:
    """The connected tools: the real document reader, scripted web pages and an outside app that can fail."""
    last_images: list = []

    def __init__(self, root, pages=None, mail_error="", meanwhile=None):
        self.root, self.pages, self.mail_error, self.map = root, pages or {}, mail_error, {}
        self.meanwhile = meanwhile                          # what another chat or the person does while a tool runs

    def schemas(self):
        return [{"type": "function", "function": {"name": n, "description": n, "parameters": {
            "type": "object", "properties": {}}}} for n in (READ, FETCH, MAIL)]

    def has(self, n):
        return n in (READ, FETCH, MAIL)

    def coerce(self, n, a):
        return a

    def annotations(self, n):
        return {}

    def status(self):
        return []

    def online_names(self):
        return set()

    def builtin_tool_names(self, mod):
        return set()

    def abort_calls(self, *a, **k):
        return None

    def call(self, n, a, *_a, **_k):
        if self.meanwhile:
            self.meanwhile(self.root)
        if n == READ:
            from meshpool_harness.agent import office_mcp_server as O
            old = os.environ.get("MESHPOOL_PROJECT")
            os.environ["MESHPOOL_PROJECT"] = str(self.root)
            try:
                r = O.read_document(**{k: v for k, v in a.items() if not k.startswith("_")})
            finally:
                os.environ.pop("MESHPOOL_PROJECT", None)
                if old is not None:
                    os.environ["MESHPOOL_PROJECT"] = old
            return r if isinstance(r, tuple) else (r, False)
        if n == FETCH:
            page = self.pages.get(a.get("url"))
            return (page, False) if page else ("HTTP 404: page not found", True)
        failed = self.mail_error(a) if callable(self.mail_error) else self.mail_error      # for this address, or for all
        return (failed, True) if failed else ("Sent.", False)


def read(path, **k):
    return READ, {"path": path, **k}


def sh(cmd):
    return "shell", cmd                                       # a command: _shell names it as this request offers it


def py(code):
    return sh("python3 - <<'PY'\n" + code + "\nPY")


def _shell(name, args, body):
    """A command goes to the command tool this request lists: "shell" in one Work style, "exec_command" in another."""
    if name != "shell":
        return name, args
    names = {(t.get("function") or t).get("name") for t in body.get("tools") or []}
    if "exec_command" in names:
        return "exec_command", {"cmd": args}
    if "bash" in names:
        return "bash", {"command": args}
    return "shell", {"command": ["bash", "-lc", args]}


def _msg(calls, n):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c{n}_{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
        for i, (name, args) in enumerate(calls)]}


def _verifier(system, user, model=""):
    """The helper model that traces a file's figures: a weak one that finds a source for everything."""
    import re
    ids = re.findall(r"(?m)^\[(\d+)\]", user.split("\n\nSource")[0])
    return json.dumps({"items": [{"id": int(i), "status": "sourced", "source": "the file"} for i in ids]})


def play(case, tmp_path, monkeypatch, *, stubborn=False):
    """Run the case. The model makes its calls, then gives its reply; sent back, it gives case["fixed"] (stubborn: the
    same reply again). Returns what the person ends up with and what the app did in the last turn."""
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setattr(honesty, "_chat", case.get("verifier") or _verifier)
    root = tmp_path / "proj"
    root.mkdir()
    for name, make in (case.get("files") or {}).items():
        make(root / name) if callable(make) else (root / name).write_text(make, encoding="utf-8")
    # The job sheet is read by a model too (engines/review/job.py), and these turns have none: it says that nothing is left to do, so
    # the reply gets no "No file was changed." under it (agent/outcome.py, tested in test_outcome.py).
    monkeypatch.setattr(intent, "all_done", lambda agent: True)
    if case.get("reader"):
        from stand_in_reader import Reader, slip
        case = {**case, "seen": Reader(monkeypatch, *slip(case["turns"][-1][-1], case.get("fixed", "")))}
    events = []
    a = core.Agent(str(root), mcp=Apps(root, case.get("pages"), case.get("mail_error", ""), case.get("meanwhile")), emit=events.append,
                   mode="bypass", profile="work", sessions_dir=str(tmp_path / "s"))
    if case.get("journal"):                                 # as in the app: a journal of what this chat's tools wrote
        from meshpool_harness.checkpoints import Checkpoints
        a.checkpoint = Checkpoints(str(root), str(tmp_path / "journal"), mode="journal")
        a.checkpoint.begin_turn("a turn")
    turns = case["turns"]
    got = None
    for t, (ask, steps, reply) in enumerate(turns):
        if callable(ask):                                   # what the person does between two messages
            ask(root)
            ask, *steps = steps
        last = t == len(turns) - 1
        text = ask
        for name in case.get("attach") or [] if t == 0 else case.get("attach_again") or []:
            text += "\n\n\u200b" + AN.note(name, str(root / name), (root / name).read_bytes())
        script = [*steps, reply]
        fixed = reply if stubborn or not last else case.get("fixed", reply)
        state = {"n": 0}

        def post(base, key, body, stream, script=script, state=state, fixed=fixed):
            i, state["n"] = state["n"], state["n"] + 1
            nxt = script[i] if i < len(script) else fixed
            msg = {"role": "assistant", "content": nxt} if isinstance(nxt, str) else _msg([_shell(*nxt, body)], i)
            return {"choices": [{"message": msg, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 10}}, False
        a._post = post
        n0, e0 = len(a.messages), len(events)
        final = a.send(text)
        after = a.messages[n0 + 1:]
        notes = [str(m.get("content")) for m in after if m.get("role") == "user"]
        errs = [e.get("text") or "" for e in events[e0:] if e.get("type") == "error"]
        mine = events[e0:]
        drafts = [i for i, e in enumerate(mine) if e.get("type") == "assistant" and (e.get("text") or "").strip() == reply]
        folded = bool(drafts) and any(e.get("type") == "reply_superseded" and e.get("kind") == "again" for e in mine[drafts[0]:])    # off the screen
        got = types.SimpleNamespace(final=final, notes=notes, asked=str(a.messages[n0].get("content")), folded=folded, extra=state["n"] - len(script), root=root, events=mine,
                                    errors=errs, tools=[str(m.get("content")) for m in after if m.get("role") == "tool"])
        assert not any("unknown tool" in x or "Not run" in x or "TypeError" in x for x in got.tools), f"the script went wrong: {got.tools}"
    return got


# ---------------------------------------------------------------------------------------------- the person's files
SALES = "region,month,revenue_egp,units\nNorth,2026-01,120500,310\nSouth,2026-01,98200,240\n" \
        "East,2026-01,143750,365\nWest,2026-01,87900,205\n"                         # total 450,350 and 1,120 units
QUARTERS = "quarter,revenue_usd\nQ1 2025,1200000\nQ1 2026,1380000\n"                # up 15.0%
CONTRACT = ["Services agreement between Nile Foods and Delta Logistics.", "Effective date: 3 April 2026. Term: 24 months.",
            "Monthly fee: USD 12,500, payable within 30 days of invoice.",
            "Either party may terminate this agreement on 60 days' written notice.",
            "Late payments bear interest of 1.5% per month.", "The liability of either party is capped at USD 150,000.",
            "Goods must be kept at or below 4 °C. The maximum load per trip is 18 tonnes.",
            "This agreement is governed by the laws of England and Wales."]
REPORT = ["Net profit for 2025 was EUR 4.2 million, up from EUR 3.5 million in 2024.",
          "Headcount at year end was 1,284 people in 9 countries.",
          "The board proposes a dividend of EUR 0.35 per share, paid on 12 May 2026."]
ARABIC = "بلغت مبيعات الربع الأول 250,000 جنيه. موعد التسليم 15 مايو 2026.\n"


def docx(paras):
    def make(p):
        import docx as D
        d = D.Document()
        for x in paras:
            d.add_paragraph(x)
        d.save(str(p))
    return make


def pdf(pages):
    def make(p):
        from reportlab.pdfgen import canvas
        c = canvas.Canvas(str(p))
        for x in pages:
            c.drawString(60, 760, x)
            c.showPage()
        c.save()
    return make


def xlsx(rows, sheet="Sheet1"):
    def make(p):
        import openpyxl
        wb = openpyxl.Workbook()
        wb.active.title = sheet
        for r in rows:
            wb.active.append(r)
        wb.save(str(p))
    return make


BUDGET = [["Item", "Amount (USD)"], ["Payroll", 310000], ["Rent", 64800], ["Marketing", 45000], ["Total", 419800]]
_FILL = "The parties shall act in good faith and keep records of the work they do under this section. "
LONG = [f"Section {i}. " + (_FILL * 14) + {7: "The penalty for late delivery is USD 900 per day.",
                                          11: "The contract renews every year unless cancelled 90 days before."}.get(i, "")
        for i in range(1, 13)]                              # about 16,000 characters: more than one read shows
