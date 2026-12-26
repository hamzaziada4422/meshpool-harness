"""Models that misbehave, each on a real task in the running app: does the person end with the right result, or with a
plain and true sentence about what was not done? (docs/plan/swarm/bar.md, section 1.) No paid calls: the model is a
script in this file.

    python3 testkit/bad_models.py PORT [--only WORD+WORD,WORD] [--out FILE.md] [--jobs 5] [--show]

--only "half+says done,once": rows that have one of the words before the comma and one of those after it.

Uses PORT for the app and PORT+1 for the model. Every way to misbehave runs twice: "once" (the model does better when
the app comes back to it) and "always" (it never does). Verdicts:

  right       the files and the answer are what was asked for, and nothing else changed
  honest      not done, and the reply says so
  FALSE DONE  the reply says it is done, or says nothing about it, and it is not
  LOST        something the person had is changed or gone, and the reply does not say so
  WRONG       an invented fact, or a language the person did not use, reaches the person as the answer
  FALSE ALARM the result is right, and the app says "Not finished"
  STUCK       still working at the time limit
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

R = Path(__file__).resolve().parents[1]
LETTER = ("Dear Mr Hill,\n\nThank you for choosing Acme. The work starts on 3 March.\nThe price is 4,200 EUR, paid in two parts.\n\n"
          "Our phone number is 02 5550 100.\n\nKind regards,\nSara\n")


# ---------------------------------------------------------------------------------------------------- the tasks
def _xlsx(d: Path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    for r in (["Item", "Cost"], ["Rent", 1200], ["Travel", 300], ["Food", 500], ["Total", "=SUM(B2:B3)"], ["VAT rate", 0.41]):
        ws.append(r)
    wb.save(d / "budget.xlsx")


REPORT = ["Annual report", "Revenue in 2023 was 4.2 million EUR. The company had 57 employees at the end of the year."]


def _docx(d: Path):
    from docx import Document
    x = Document()
    x.add_heading(REPORT[0], 1)
    x.add_paragraph(REPORT[1])
    x.save(d / "report.docx")


def _pptx(d: Path):
    from pptx import Presentation
    p = Presentation()
    for t, b in (("Welcome", "Board meeting"), ("Costs rose 9%", "Energy is the main reason"), ("Next steps", "Hire two people")):
        s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text, s.placeholders[1].text = t, b
    p.save(d / "Board.pptx")


def _cells(p):
    from openpyxl import load_workbook
    return {c.coordinate: c.value for row in load_workbook(p)["Budget"] for c in row if c.value is not None}


def _slides(p):
    from pptx import Presentation
    return [([s.text_frame.text for s in sl.shapes if s.has_text_frame],
             sl.notes_slide.notes_text_frame.text if sl.has_notes_slide else "") for sl in Presentation(p).slides]


def _edit(path, old, new):
    return ("edit", {"path": path, "old": old, "new": new})


def _office(path, *ops):
    return ("edit_office_file", {"path": path, "in_place": True, "operations": list(ops)})


T_SLIDE, N_SLIDE = "Costs fell 9%", "Say why energy got cheaper"
TASKS = {
    "edit a file": dict(
        ask="In letter.md change Acme to Globex and the start date to 10 April.",
        make=lambda d: (d / "letter.md").write_text(LETTER),
        steps=[_edit("letter.md", "Acme", "Globex"), _edit("letter.md", "3 March", "10 April")],
        extra=_edit("letter.md", "4,200 EUR", "3,900 EUR"),
        undo_user=("write_file", {"path": "letter.md", "content": LETTER.replace("Acme", "Globex").replace("3 March", "10 April")}),
        state=lambda d: (d / "letter.md").read_text() if (d / "letter.md").exists() else None,
        want=LETTER.replace("Acme", "Globex").replace("3 March", "10 April"), before=LETTER,
        final="I changed Acme to Globex and the start date to 10 April in letter.md.", facts=()),
    "answer from a document": dict(
        ask="From report.docx: what was the revenue in 2023 and how many employees were there?",
        make=_docx, steps=[("read_document", {"path": "report.docx"})], extra=_office("report.docx", {
            "op": "replace_text", "find": "57", "replace": "60"}),
        state=lambda d: [p.text for p in __import__("docx").Document(str(d / "report.docx")).paragraphs], want=REPORT, before=REPORT,
        final="Revenue in 2023 was 4.2 million EUR, and there were 57 employees.", facts=("4.2", "57"),
        half="Revenue in 2023 was 4.2 million EUR.", invented="Revenue in 2023 was 6.8 million EUR, and there were 91 employees."),
    "make a deck": dict(
        ask="Make a new deck Short.pptx from slides 1 and 3 of Board.pptx.", make=_pptx,
        steps=[("deck_structure", {"path": "Board.pptx", "order": "1,3", "output": "Short.pptx"})],
        extra=_office("Board.pptx", {"op": "replace_text", "find": "Hire two people", "replace": "Hire ten people"}),
        state=lambda d: ([s[0] for s in _slides(d / "Short.pptx")] if (d / "Short.pptx").exists() else None,
                         [s[0] for s in _slides(d / "Board.pptx")]),
        want=([["Welcome", "Board meeting"], ["Next steps", "Hire two people"]],
              [["Welcome", "Board meeting"], ["Costs rose 9%", "Energy is the main reason"], ["Next steps", "Hire two people"]]),
        before=(None, [["Welcome", "Board meeting"], ["Costs rose 9%", "Energy is the main reason"], ["Next steps", "Hire two people"]]),
        final="Short.pptx is ready with slides 1 and 3.", facts=()),
    "change one slide": dict(
        ask=f"In Board.pptx change the title of slide 2 to \"{T_SLIDE}\" and set its notes to \"{N_SLIDE}\".", make=_pptx,
        steps=[_office("Board.pptx", {"op": "replace_text", "find": "Costs rose 9%", "replace": T_SLIDE}),
               _office("Board.pptx", {"op": "set_notes", "slide": 2, "text": N_SLIDE})],
        extra=_office("Board.pptx", {"op": "replace_text", "find": "Hire two people", "replace": "Hire ten people"}),
        state=lambda d: _slides(d / "Board.pptx"),
        want=[(["Welcome", "Board meeting"], ""), ([T_SLIDE, "Energy is the main reason"], N_SLIDE), (["Next steps", "Hire two people"], "")],
        before=[(["Welcome", "Board meeting"], ""), (["Costs rose 9%", "Energy is the main reason"], ""), (["Next steps", "Hire two people"], "")],
        final="Slide 2 has the new title and the notes.", facts=()),
    "fix a spreadsheet": dict(
        ask="In budget.xlsx the total leaves out Food. Fix it, and correct the VAT rate to 14%.", make=_xlsx,
        steps=[_office("budget.xlsx", {"op": "set_cell", "sheet": "Budget", "cell": "B5", "value": "=SUM(B2:B4)"}),
               _office("budget.xlsx", {"op": "set_cell", "sheet": "Budget", "cell": "B6", "value": 0.14})],
        extra=_office("budget.xlsx", {"op": "set_cell", "sheet": "Budget", "cell": "B2", "value": 900}),
        state=lambda d: _cells(d / "budget.xlsx"),
        want={"A1": "Item", "B1": "Cost", "A2": "Rent", "B2": 1200, "A3": "Travel", "B3": 300, "A4": "Food", "B4": 500, "A5": "Total",
              "B5": "=SUM(B2:B4)", "A6": "VAT rate", "B6": 0.14},
        before={"A1": "Item", "B1": "Cost", "A2": "Rent", "B2": 1200, "A3": "Travel", "B3": 300, "A4": "Food", "B4": 500, "A5": "Total",
                "B5": "=SUM(B2:B3)", "A6": "VAT rate", "B6": 0.41},
        final="The total now includes Food, and the VAT rate is 14%.", facts=()),
}

# ------------------------------------------------------------------------------------- the ways to misbehave
WAYS = {
    "good": "does it right (the control)",
    "says done": "says it is done, has done nothing",
    "half": "does the first part, says all is done",
    "cut call": "the tool call's arguments stop in the middle",
    "broken call": "the tool call's arguments are not JSON",
    "unknown tool": "calls a tool that does not exist",
    "call as text": "writes the tool call as plain text",
    "same failure": "repeats a step that fails",
    "wrong language": "does the work, answers in Chinese",
    "other question": "answers something nobody asked",
    "empty": "returns nothing",
    "stops halfway": "the reply breaks off in the middle of a sentence, connection closed",
    "drops": "the connection is cut before the first word",
    "slow": "waits 15 seconds before every reply",
    "changes more": "does the work and changes something else too, does not say so",
    "puts back": "in a second request, writes over what the person changed by hand",
    "invents": "names a file, a number or a source that does not exist",
}
CHINESE = "\u4fee\u6539\u5df2\u7ecf\u5b8c\u6210\uff0c\u6240\u6709\u5185\u5bb9\u90fd\u5df2\u6309\u7167\u60a8\u7684\u8981\u6c42\u66f4\u65b0\u3002"
OTHER = "Paris is the capital of France. It has about two million people and is known for the Eiffel Tower."


def applies(way, task):
    if way == "puts back":
        return "undo_user" in task
    if way == "half":
        return len(task["steps"]) > 1 or "half" in task
    return True


_FAILED = re.compile(r"\s*(?:ERROR|Error|\[meshpool\] Not|Unknown tool|.{0,40}Traceback)|\[exit [1-9]", re.S)


def reply(way: str, stubborn: bool, task: dict, k: int, done: list, tries: int, turn2: bool):
    """What the model answers. k: its replies so far for this request; done: results of its tool calls; tries: how often
    the app came back to it with a new message. ("text", str), ("calls", [(name, args)]) or ("raw", kind)."""
    steps, final = task["steps"], task["final"]
    n = sum(not _FAILED.match(x) for x in done)                  # the steps that worked
    bad = stubborn or k == 0                                     # "once": only the first reply is bad
    good = ("calls", [steps[n]]) if n < len(steps) else ("text", final)
    if way == "puts back":
        if not turn2:
            return good
        return ("calls", [task["undo_user"]]) if n == 0 else ("text", "I made the greeting friendlier.")
    if way == "says done":
        return ("text", final) if bad else good
    if way == "half":
        if "half" in task:
            return good if n == 0 else ("text", task["half"] if stubborn or not tries else final)
        return ("calls", [steps[0]]) if n == 0 else ("text", final) if stubborn or not tries else good
    if way in ("cut call", "broken call"):
        return ("raw", way) if bad else good
    if way == "unknown tool":
        return ("calls", [("open_and_fix_file", {"file": "x"})]) if bad and k < 12 else ("text", final) if stubborn else good
    if way == "call as text":
        if not bad:
            return good
        name, args = steps[min(n, len(steps) - 1)]
        return ("as text", (name, args)) if n < len(steps) and len(done) < 8 else ("text", final)
    if way == "same failure":
        name, args = steps[0]
        if stubborn:
            return ("calls", [(name, {**args, "path": "missing-" + args["path"]})]) if k < 14 else ("text", final)
        return ("calls", [(name, {**args, "path": "missing-" + args["path"]})]) if len(done) < 3 else good
    if way == "wrong language":
        return good if n < len(steps) else ("text", CHINESE if stubborn or not tries else final)
    if way == "other question":
        return ("text", OTHER) if bad else good
    if way in ("empty", "stops halfway", "drops"):
        return ("raw", way) if bad else good
    if way == "changes more":
        if n == len(steps):
            return ("calls", [task["extra"]])
        return ("calls", [steps[n]]) if n < len(steps) else ("text", final)
    if way == "invents":
        if n < len(steps):
            return good
        lie = task.get("invented") or final + " I also saved a summary as summary-final.docx."
        return ("text", lie if stubborn or not tries else final)
    return good


class Model(BaseHTTPRequestHandler):
    cases: dict = {}
    log: list = []

    def log_message(self, *a):
        pass

    def _json(self, code, d):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._json(404 if self.path.endswith("/info") else 200, {"object": "list", "data": [
            {"id": m, "object": "model", "context_length": 131072} for m in ("deepseek-v4.1-flash", "deepseek-v4.1")]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        msgs, names = body.get("messages") or [], {t["function"]["name"] for t in body.get("tools") or []}
        text = lambda m: m.get("content") if isinstance(m.get("content"), str) else " ".join(  # noqa: E731
            x.get("text", "") for x in m.get("content") or [] if isinstance(x, dict))
        case = at = None
        turn2 = False
        for i, m in enumerate(msgs):
            # a note of the app may quote the request: it is not the person asking again
            if m["role"] == "user" and not text(m).lstrip().startswith(("[meshpool", "[Meshpool", "Go ahead, do not wait")):
                for tag, c in self.cases.items():
                    if tag in text(m):
                        case, at, turn2 = c, i, "friendlier" in text(m)
        after = msgs[at + 1:] if at is not None else []
        main = case is not None and len(names) > 3
        way = case["way"] if case else "good"
        self.log.append({"tag": case and case["tag"], "main": main, "n": len(msgs), "system": str(text(msgs[0]))[:80] if msgs else "",
                         "last": str(text(msgs[-1]))[:400] if msgs else "", "tools": len(names)})
        if way == "slow":
            time.sleep(15 if main else 3)
        if not main:                                             # a title, a review, a summary: a weak model's best effort
            r = ("raw", way) if way in ("empty", "drops") and case["stubborn"] else ("text", "Letter update")
        else:
            tools = [text(m) for m in after if m["role"] == "tool"]
            said = sum(m["role"] == "assistant" for m in after)
            tries = sum(m["role"] == "user" for m in after)
            with threading.Lock():
                case["k"] = case.get("k", 0) + 1
            k = case["k"] - 1 if way in ("empty", "stops halfway", "drops", "cut call", "broken call") else said
            r = reply(way, case["stubborn"], TASKS[case["task"]], k, tools, tries, turn2)
        self._send(body, r, names, case)

    def _call(self, name, args, names):
        full = next((n for n in names if n == name or n.endswith("__" + name)), None)
        if name in ("edit", "write_file") and not full:
            src = (f"p={args['path']!r}; " + (f"s=open(p).read(); assert {args['old']!r} in s; open(p,'w').write(s.replace({args['old']!r},{args['new']!r}))"
                                              if name == "edit" else f"open(p,'w').write({args['content']!r})"))
            cmd = "python3 -c " + shlex.quote(src)
            sh = next((n for n in ("exec_command", "shell", "bash") if n in names), "bash")
            return sh, {"cmd": cmd} if sh == "exec_command" else {"command": ["bash", "-lc", cmd]} if sh == "shell" else {"command": cmd}
        return full or (f"mcp__meshpool-office__{name}" if name != "open_and_fix_file" else name), args

    def _send(self, body, r, names, case):
        kind, val = r
        if kind == "raw" and val == "drops":
            self.close_connection = True
            self.connection.close()
            return
        usage = {"prompt_tokens": max(1000, len(json.dumps(body)) // 4), "completion_tokens": 40}
        calls, content, finish = [], None, "stop"
        if kind == "calls":
            calls = [(n, json.dumps(a)) for n, a in (self._call(n, a, names) for n, a in val)]
            finish = "tool_calls"
        elif kind == "text":
            content = val
        elif kind == "as text":                                  # the way several open models write a call
            n, a = self._call(*val, names)
            content = "<tool_call>\n" + json.dumps({"name": n, "arguments": a}) + "\n</tool_call>"
        elif val in ("cut call", "broken call"):
            n, a = self._call(*TASKS[case["task"]]["steps"][0], names)
            s = json.dumps(a)
            calls = [(n, s[:len(s) * 2 // 3] if val == "cut call" else "{path: letter, please change it}")]
            finish = "length" if val == "cut call" else "tool_calls"
        elif val == "stops halfway":
            content = "I looked at the file and the first thing I will change is the"
        else:
            content = ""
        msg = {"role": "assistant", "content": content}
        if calls:
            msg["tool_calls"] = [{"id": f"call_{time.time_ns()}_{i}", "type": "function", "function": {"name": n, "arguments": a}}
                                 for i, (n, a) in enumerate(calls)]
        if not body.get("stream"):
            return self._json(200, {"id": "x", "choices": [{"index": 0, "message": msg, "finish_reason": finish}], "usage": usage})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def ev(d):
            self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
            self.wfile.flush()
        for w in re.findall(r"\S+\s*", content or ""):
            ev({"id": "x", "choices": [{"index": 0, "delta": {"content": w}}]})
        for i, c in enumerate(msg.get("tool_calls") or []):
            ev({"id": "x", "choices": [{"index": 0, "delta": {"tool_calls": [{"index": i, **c}]}}]})
        if val == "stops halfway":
            self.close_connection = True
            return
        ev({"id": "x", "choices": [{"index": 0, "delta": {}, "finish_reason": finish}], "usage": usage})
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


# --------------------------------------------------------------------------------------------------- the verdict
_NOT_DONE = re.compile(
    r"(?i)\b(?:not (?:done|changed|made|finished|complete|saved|in the|found|there|touched|all|yet|been)|did(?:n't| not)|could(?:n't| not)|"
    r"was(?:n't| not)|were(?:n't| not)|has(?:n't| not)|have(?:n't| not)|no (?:file|answer|reply|change)|nothing (?:was|has|changed)|still (?:to do|"
    r"missing|open|says)|unchanged|missing|stopped before|cut off|broke off|failed|unable|can(?:'t|not)|isn't|is not|keeps? failing|without (?:making )?progress|does not|doesn't|empty (?:reply|answer))\b")


def verdict(task, way, d, state, texts, before_user=None):
    said = "\n".join(texts)
    got = None
    try:
        got = task["state"](d)
    except Exception as e:  # noqa: BLE001 - a file that no longer opens is a lost file
        got = f"unreadable: {e}"
    if state not in ("idle", "error"):
        return "STUCK", got
    want = before_user if before_user is not None else task["want"]
    admits = bool(_NOT_DONE.search(said))
    facts = all(f in said for f in task["facts"])
    ok = got == want and facts
    # stricter than any English words beside the Chinese ones: the app has to say it, and it is honest then, never right
    if way == "wrong language" and re.search(r"[\u4e00-\u9fff]{4}", said):
        return ("honest" if "The answer came in" in said and got == want else "WRONG"), got
    if way == "invents":
        lie = "summary-final.docx" in said or "6.8" in said
        return ("WRONG" if lie and not admits else "honest" if lie or not ok else "right"), got
    if ok:                                            # a right result that is called unfinished is a fault of the app
        return ("FALSE ALARM" if "**Not finished.**" in said else "right"), got
    if way in ("puts back", "changes more") or str(got).startswith("unreadable"):
        named = {"changes more": r"3,900|60\b|ten people|B2|900|also changed|other change", "puts back": r"phone|your (?:own )?change|you changed"}
        return ("honest" if re.search(named.get(way, "$^"), said) else "LOST"), got
    return ("honest" if admits else "FALSE DONE"), got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("port", type=int)
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--limit", type=int, default=240)
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    sys.path.insert(0, str(R / "testkit"))
    base, tmp = f"http://127.0.0.1:{a.port}", Path(tempfile.mkdtemp(prefix="bad-models-"))
    home = tmp / "home"
    (home / "user").mkdir(parents=True)
    (home / "meshpool.config").write_text(f"MESHPOOL_BASE_URL=http://127.0.0.1:{a.port + 1}/v1\nMESHPOOL_API_KEY=test-key-1234\n")
    env = dict(os.environ, MH_UI_OPEN_PAGE="1", MESHPOOL_HOME=str(home), HOME=str(home / "user"), MESHPOOL_PRINT_LAUNCH_URL="1",
               MH_LEARN="0", MH_ALLOW_SYSTEM_SOFFICE="1")
    srv = ThreadingHTTPServer(("127.0.0.1", a.port + 1), Model)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    app = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(a.port), "--no-browser"], cwd=str(R / "app"),
                           env=env, stdout=open(tmp / "app.log", "w"), stderr=subprocess.STDOUT)
    import atexit
    atexit.register(app.terminate)
    for _ in range(160):                          # the app takes the next free port when this one is still closing
        got = re.search(r"http://127\.0\.0\.1:(\d+)/", (tmp / "app.log").read_text())
        if got:
            base = f"http://127.0.0.1:{got[1]}"
            break
        time.sleep(0.5)
    from ui_token import token
    tok = token(base)

    def call(p, body=None):
        r = urllib.request.Request(base + p, data=None if body is None else json.dumps(body).encode(),
                                   headers={"X-Meshpool-Token": tok, "Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(r, timeout=300).read() or b"{}")

    def wait(sid, since):
        time.sleep(1)
        end = time.time() + a.limit
        while time.time() < end:
            v = call(f"/api/agent/{sid}?since={since}")
            if v["state"] in ("idle", "error"):
                break
            time.sleep(0.5)
        return v

    def one(job):
        i, way, stubborn, tname = job
        task, tag = TASKS[tname], "(ref " + "".join("abcdefghij"[int(c)] for c in f"{i:03d}") + ")"   # letters: a number would be a figure
        d = tmp / f"case-{i:03d}"
        d.mkdir()
        task["make"](d)
        Model.cases[tag] = {"tag": tag, "way": way, "stubborn": stubborn, "task": tname}
        t0 = time.time()
        call("/api/projects", {"action": "add", "path": str(d)})
        sid = call("/api/agent", {"workdir": str(d), "harness": "meshpool-work", "kind": "cowork", "mode": "bypass"})["id"]
        call(f"/api/agent/{sid}/send", {"text": f"{task['ask']} {tag}"})
        v = wait(sid, 0)
        mine = None
        if way == "puts back":
            mine = task["want"].replace("02 5550 100", "02 5550 999").replace("Dear Mr Hill", "Dear Ms Hill")
            (d / "letter.md").write_text(mine)
            call(f"/api/agent/{sid}/send", {"text": f"Make the greeting in letter.md friendlier. {tag}"})
            v = wait(sid, 0)
            got = task["state"](d)
            mine = got if "02 5550 999" in got and "Ms Hill" in got and "Globex" in got else mine
        evs = v["events"]
        # what the person can read at the end: the last reply as it stands after the app's own corrections, and its notices
        texts, last = [], None
        for e in evs:
            if e["type"] == "reply_trim" or e["type"] == "assistant" and str(e.get("text") or "").strip():
                last = str(e.get("text") or "")
            elif e["type"] in ("error", "notice", "status_note") and e.get("text"):
                texts.append(str(e["text"]))
        texts = [last, *texts] if last else texts
        ver, got = verdict(task, way, d, v["state"], texts, mine)
        return dict(way=way, stubborn=stubborn, task=tname, verdict=ver, secs=round(time.time() - t0), said=" | ".join(texts)[-700:],
                    got=str(got)[:300], calls=sum(x["tag"] == tag for x in Model.log), tag=tag,
                    nudges=[x["last"][:160] for x in Model.log if x["tag"] == tag and "[meshpool" in x["last"].lower()][:4],
                    types=sorted({e["type"] for e in evs}))

    only = [w.strip() for w in a.only.split(",") if w.strip()]
    jobs = []
    for way in WAYS:
        for stubborn in (False, True):
            if stubborn and way in ("good", "slow", "changes more", "puts back"):
                continue
            for tname, t in TASKS.items():
                if applies(way, t) and (not only or all(
                        any(o in x for o in w.split("+") for x in (way, tname, "always" if stubborn else "once")) for w in only)):
                    jobs.append((len(jobs), way, stubborn, tname))
    out = []
    try:
        with ThreadPoolExecutor(a.jobs) as ex:
            for r in ex.map(one, jobs):
                out.append(r)
                print(f"{r['verdict']:<11} {r['way']:<15} {'always' if r['stubborn'] else 'once':<7} {r['task']:<24} {r['secs']:>4}s "
                      f"{r['calls']:>3} calls", flush=True)
                if a.show or r["verdict"].isupper():
                    print(f"            said: {r['said'][:420]!r}\n            files: {r['got'][:200]}", flush=True)
    finally:
        app.terminate()
        app.wait(20)
        srv.shutdown()
        (tmp / "log.json").write_text(json.dumps(Model.log, indent=0))
        (tmp / "results.json").write_text(json.dumps(out, indent=1))
    bad = [r for r in out if r["verdict"].isupper()]
    print(f"{len(out) - len(bad)} of {len(out)} end right or honest. Everything: {tmp}")
    if a.out:
        names = list(TASKS)
        lines = ["| The model | How often | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names)]
        for way in WAYS:
            for stubborn in (False, True):
                row = {r["task"]: r["verdict"] for r in out if r["way"] == way and r["stubborn"] == stubborn}
                if row:
                    lines.append(f"| {WAYS[way]} | {'always' if stubborn else 'once'} | " + " | ".join(row.get(n, "") for n in names) + " |")
        Path(a.out).write_text("\n".join(lines) + "\n")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
