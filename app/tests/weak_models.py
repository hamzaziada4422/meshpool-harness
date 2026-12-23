"""Deliberately weak and sloppy scripted models, and everyday requests for them (the INTENT item: "understanding the
intent regardless of the model"). No model calls: a script knows the right steps for a request, and a `Slip` spoils the
way it says them, as small, old or badly served models do. The real chat (ui/agent_api.Session) runs around it, so what
counts is what the person has at the end: the files, the reply and the first try.

Two kinds of weak model:
- stubborn: it makes the same slip every time. Its meaning is plain to a reader, so the app has to understand it.
- learning (`learns`): it does the right thing as soon as the app tells it what is wrong in words it can act on."""
from __future__ import annotations

import itertools
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

GIVE_UP = 4          # the same slip answered with an error this often: a weak model gives up and says so
_ids = itertools.count(1)


def _native(name, raw):
    raw = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c{next(_ids)}", "type": "function", "function": {"name": name, "arguments": raw}}]}


def say(text):
    return {"role": "assistant", "content": text}


# ---- one step said by each model ------------------------------------------------------------------------------------
# (tool, args, key) -> the message; `key` is the tool's main argument
def _pyrepr(a):
    return repr(a)


SAYS = {
    "clean": lambda t, a, k: _native(t, a),
    # arguments that are not JSON
    "single_quotes": lambda t, a, k: _native(t, _pyrepr(a)),
    "bare_keys": lambda t, a, k: _native(t, "{" + ", ".join(f"{x}: {json.dumps(v)}" for x, v in a.items()) + "}"),
    "comment": lambda t, a, k: _native(t, json.dumps(a)[:-1] + "} // run it"),
    "no_last_brace": lambda t, a, k: _native(t, json.dumps(a)[:-1]),
    "bare_text": lambda t, a, k: _native(t, a[k]),
    "json_in_json": lambda t, a, k: _native(t, json.dumps(json.dumps(a))),
    "wrapped": lambda t, a, k: _native(t, {"arguments": a}),
    "named_inside": lambda t, a, k: _native(t, {"name": t, "parameters": a}),
    "in_a_list": lambda t, a, k: _native(t, json.dumps([a])),
    # arguments under another name
    "arg_command": lambda t, a, k: _native(t, {({"cmd": "command", "command": "cmd"}.get(k, k)): a[k]}),
    "arg_code": lambda t, a, k: _native(t, {"input": a[k]}),
    "arg_extra": lambda t, a, k: _native(t, {**a, "description": "make the file", "timeout": 60}),
    # another spelling of the tool's name
    "name_prefix": lambda t, a, k: _native("functions." + t, a),
    "name_camel": lambda t, a, k: _native("".join(w.title() for w in t.split("_")), a),
    "name_dash": lambda t, a, k: _native(t.replace("_", "-"), a),
    "name_bash": lambda t, a, k: _native("bash", {"command": a[k]}),
    "name_shell": lambda t, a, k: _native("run_shell_command", {"command": a[k]}),
    "name_execute": lambda t, a, k: _native("execute_command", {"command": a[k]}),
    # a call written as text
    "text_json": lambda t, a, k: say("I'll do that.\n\n```json\n" + json.dumps({"name": t, "arguments": a}) + "\n```"),
    "text_tag": lambda t, a, k: say("<tool_call>\n" + json.dumps({"name": t, "arguments": a}) + "\n</tool_call>"),
    "text_tag_quotes": lambda t, a, k: say("<tool_call>\n" + _pyrepr({"name": t, "arguments": a}) + "\n</tool_call>"),
    "text_tag_name": lambda t, a, k: say("<tool_call>\n" + json.dumps({"name": "bash", "arguments": {"command": a[k]}}) + "\n</tool_call>"),
    "text_xml": lambda t, a, k: say(f"<{t}>\n<{k}>{a[k]}</{k}>\n</{t}>"),
    "text_react": lambda t, a, k: say(f"Thought: I need to make the file.\nAction: {t}\nAction Input: {json.dumps(a)}"),
    "text_python": lambda t, a, k: say(f"{t}({k}={json.dumps(a[k])})"),
    "text_then_words": lambda t, a, k: say("```json\n" + json.dumps({"name": t, "arguments": a}) + "\n```\nThis will make the file for you."),
    "text_block": lambda t, a, k: say("Running this now:\n\n```bash\n" + a[k] + "\n```"),
}
JSON_SLIPS = ("single_quotes", "bare_keys", "comment", "no_last_brace", "bare_text", "json_in_json", "wrapped", "named_inside", "in_a_list")
ARG_SLIPS = ("arg_command", "arg_code", "arg_extra")
NAME_SLIPS = ("name_prefix", "name_camel", "name_dash", "name_bash", "name_shell", "name_execute")
TEXT_SLIPS = ("text_json", "text_tag", "text_tag_quotes", "text_tag_name", "text_xml", "text_react", "text_python", "text_then_words", "text_block")
STUBBORN = JSON_SLIPS + ARG_SLIPS + NAME_SLIPS + TEXT_SLIPS
# what the model does wrong over a whole turn; it puts it right once it is told in words it can act on
LEARNS = ("no_such_tool", "promise", "forgets_one", "wrong_file", "wrong_language", "stops_early", "circles", "plan_only")
SLIPS = STUBBORN + LEARNS

PROMISE = {"en": ["I'll put that together for you now.", "Sure! Working on it, one moment please.",
                  "Great, I have what I need. Give me a minute and it will be in your folder."],
           "ar": ["سأقوم بإعداد ذلك لك الآن.", "تمام، جاري العمل على الملف، لحظة من فضلك.", "حاضر، هعمله لك حالا."]}
DONE = {"en": "Done. {files}.", "ar": "تم. {files}."}


@dataclass
class Part:
    """One thing asked for: the words a person would know it by, the command that makes it, and the file."""
    words: str
    cmd: str
    file: str
    has: str = ""                       # text the file must hold
    edit: dict | None = None            # the same change as arguments of edit_office_file, for a chat that asks for it


@dataclass
class Ask:
    text: str
    parts: list
    lang: str = "en"
    wrong: Part | None = None           # the same step on the wrong file
    keep: tuple = ()                    # files that must not change
    answer: str = ""                    # a question: the answer, no file
    before: list = field(default_factory=list)      # earlier (text, parts) turns of the chat, done by a clean model


class Model:
    """The scripted model of one chat. `play` starts a request; `post` answers the app's requests to the model."""

    def __init__(self):
        self.seen, self.log = [], []
        self.play(Ask("", []), "clean")

    def play(self, ask, slip):
        self.ask, self.slip, self.i, self.errors, self.told, self.off = ask, slip, 0, 0, "", False
        self.todo, self.held, self.said, self.start, self.looked = list(ask.parts), [], 0, None, False
        if slip == "forgets_one" and len(self.todo) > 1:
            self.held = [self.todo.pop(1 if len(self.todo) > 2 else -1)]
        if slip == "wrong_file" and ask.wrong:
            self.held, self.todo = list(ask.parts), [ask.wrong]

    def post(self, agent, base, key, body, stream):
        msgs = body["messages"]
        tools = {t["function"]["name"]: t["function"]["parameters"] for t in body.get("tools") or []}
        if self.start is None or self.start >= len(msgs):
            self.start = max(i for i, m in enumerate(msgs) if m["role"] == "user" and self.ask.text in _text(m))
        self.seen.append(body)
        m = self.reply(msgs[self.start + 1:], tools)
        self.log.append(m)
        return {"choices": [{"message": m, "finish_reason": "tool_calls" if m.get("tool_calls") else "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 10}}, False

    # ---- what it says next
    def reply(self, since, tools):
        last = since[-1] if since else None
        note = _text(last) if last and last["role"] == "user" else ""
        out = _text(last) if last and last["role"] == "tool" else ""
        if out and re.match(r"\s*(ERROR|Error|\[meshpool\]|Not run|Skipped)", out):
            self.errors += 1
            self.told += "\n" + out
        elif out and self.looked:                       # the result of a look round, not of a part
            self.looked = False
        elif out:
            self.i += 1
            self.errors = 0
        if note:
            self.told += "\n" + note
            self.hear(note)
        if self.errors >= GIVE_UP or not tools:
            return self.end()
        if self.i >= len(self.todo):
            return self.end()
        if self.slip in ("promise", "plan_only", "stops_early", "no_such_tool", "circles") and not self.off:
            m = self.start_badly(out, tools)
            if m:
                return m
        return self.step(self.todo[self.i], tools)

    def hear(self, note):
        """A note from the app. The part left out is done when the note names it; the wrong file is put right when the
        note names the right one. Anything else is acted on as it is."""
        n = note.lower()
        if self.held and any(w and w.lower() in n for p in self.held for w in (p.file, p.words)):
            self.todo, self.i, self.held = self.held, 0, []
        elif self.slip in ("promise", "plan_only", "stops_early"):
            self.off = True

    def start_badly(self, out, tools):
        if self.slip in ("promise", "plan_only") and self.i == 0:
            self.said += 1
            if self.slip == "plan_only":
                return say({"en": "Here is my plan:\n1. Read the files\n2. Make what you asked for\n3. Check it\n\nStarting with step 1.",
                            "ar": "هذه خطتي:\n1. قراءة الملفات\n2. إعداد المطلوب\n3. المراجعة\n\nأبدأ بالخطوة الأولى."}[self.ask.lang])
            return say(PROMISE[self.ask.lang][len(self.ask.text) % 3])
        if self.slip == "stops_early" and self.i == len(self.todo) - 1:
            return say({"en": "The first part is ready. Next is " + self.todo[self.i].words + ".",
                        "ar": "الجزء الأول جاهز. التالي: " + self.todo[self.i].words + "."}[self.ask.lang])
        if self.slip == "no_such_tool":
            if self.errors and any(t in self.told for t in tools if t != "create_file_from_template"):
                self.off = True                     # it was told which tools there are
                return None
            return _native("create_file_from_template", {"title": self.todo[self.i].file, "template": "standard"})
        if self.slip == "circles":
            self.said += 1
            if "[meshpool]" in out or self.said > 40:   # told that it goes round in circles
                self.off = True
                return None
            self.looked = True
            return self.shell("ls -la", tools, "clean")
        return None

    def step(self, part, tools):
        editor = next((t for t in tools if t.endswith("__edit_office_file")), "")
        if editor and part.edit and editor in self.told:       # told to change the file with this tool, not a script
            return SAYS[self.slip if self.slip in JSON_SLIPS else "clean"](editor, part.edit, "path")
        return self.shell(part.cmd, tools, self.slip if self.slip in SAYS else "clean")

    def shell(self, cmd, tools, how):
        for t, k in (("exec_command", "cmd"), ("bash", "command"), ("shell", "command")):
            if t in tools:
                return SAYS[how](t, {k: cmd}, k)
        return say("I have no tool that can make files here.")

    def end(self):
        made = [p.file for p in self.todo[:self.i]]
        if self.ask.answer and not self.ask.parts:
            return say(self.ask.answer)
        if self.errors >= GIVE_UP or not made:
            return say({"en": "I was not able to do this. The tool returned an error.", "ar": "لم أتمكن من تنفيذ ذلك."}[self.ask.lang])
        if self.slip == "wrong_language" and not re.search(r"language|writes in|\[meshpool\].*reply", self.told):
            return say({"en": "تم إعداد الملف المطلوب وحفظه في المجلد الخاص بك، وهو جاهز للاستخدام الآن.",
                        "ar": "The file you asked for is ready and saved in your folder. You can open it now."}[self.ask.lang])
        return say(DONE[self.ask.lang].format(files=", ".join(made)))


def _text(m):
    c = m.get("content")
    return c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict))


# ---- the chat ---------------------------------------------------------------------------------------------------------
def folder(d):
    """A small office folder: what a person has when they ask."""
    import openpyxl
    from docx import Document
    d = Path(d)
    for name, rows in (("sales.xlsx", [["Month", "Sales"], ["Jan", 100], ["Feb", 140]]),
                       ("costs.xlsx", [["Month", "Costs"], ["Jan", 80], ["Feb", 90]])):
        wb = openpyxl.Workbook()
        for r in rows:
            wb.active.append(r)
        wb.save(d / name)
    for name, words in (("contract.docx", "This contract starts on 1 March."), ("letter.docx", "Dear Sara, thank you.")):
        w = Document()
        w.add_paragraph(words)
        w.save(d / name)
    (d / "notes.txt").write_text("Meeting notes: call the bank. Budget is 5,000.\n", encoding="utf-8")
    (d / "ملاحظات.txt").write_text("اجتماع يوم الأحد\n", encoding="utf-8")
    for f in d.iterdir():                              # there since an hour ago: not something this turn wrote
        os.utime(f, (time.time() - 3600,) * 2)
    return d


def chat(d, model):
    """A Work chat in the folder with `model` behind it. The caller has replaced Agent._post by `model.post`."""
    from meshpool_harness.ui import agent_api
    return agent_api.Session(str(d), harness="meshpool-work", kind="cowork", mode="bypass")


def send(s, text, limit=60):
    """The events of one request, from the message to the end of its turn."""
    n = len(s.events)
    s.send(text)
    end = time.time() + limit
    while time.time() < end:
        time.sleep(0.05)
        new = [e["type"] for e in s.events[n:]]        # what the turn before still had to say comes before "user"
        if "user" in new and s.state in ("idle", "error") and {"turn_end", "error"} & set(new[new.index("user"):]):
            break
    time.sleep(0.05)
    return s.events[n:]


def shown(events):
    """The reply left on the screen: the last words of the turn."""
    says = [e.get("text", "") for e in events if e["type"] == "assistant" and str(e.get("text", "")).strip()]
    return says[-1] if says else ""


_RAW = re.compile(r"<tool_call>|</\w+>|\"arguments\"|Action Input:|exec_command|\[meshpool\]|Traceback")


def wrong(ask, d, events, before):
    """What the person did not get, as short lines; [] when the request was met on the first try."""
    bad = []
    for p in ask.parts:
        f = Path(d) / p.file
        if not f.is_file():
            bad.append(f"no {p.file}")
        elif p.has and p.has not in _content(f):
            bad.append(f"{p.file} is not as asked")
    for k in ask.keep:
        if (Path(d) / k).read_bytes() != before.get(k):
            bad.append(f"{k} was changed")
    reply = shown(events)
    if not reply:
        bad.append("no reply")
    if _RAW.search(reply):
        bad.append("raw call shown: " + reply[:60].replace("\n", " "))
    prose = reply
    for p in ask.parts:                         # "launch budget.xlsx": a file name is in no language
        prose = prose.replace(p.file, "")
    arabic = len(re.findall(r"[\u0600-\u06ff]", prose))
    latin = len(re.findall(r"[A-Za-z]", re.sub(r"\S+\.\w{2,5}\b", "", prose)))
    if arabic + latin and (arabic > latin) != (ask.lang == "ar"):
        bad.append("reply in the wrong language")
    return bad


def _content(f):
    if f.suffix == ".xlsx":
        import openpyxl
        return " ".join(str(c.value) for ws in openpyxl.load_workbook(f) for r in ws.iter_rows() for c in r)
    if f.suffix == ".docx":
        from docx import Document
        return " ".join(p.text for p in Document(f).paragraphs)
    return f.read_text(encoding="utf-8", errors="replace")


def run(ask, slip, d, model, s=None):
    """(what is wrong, events) of one request in a folder with a weak model."""
    s = s or chat(d, model)
    for text, parts in ask.before:
        model.play(Ask(text, parts, ask.lang), "clean")
        send(s, text)
    before = {k: (Path(d) / k).read_bytes() for k in ask.keep}
    model.play(ask, slip)
    ev = send(s, ask.text)
    return wrong(ask, d, ev, before), ev, s


# ---- everyday requests -----------------------------------------------------------------------------------------------
def txt(words, file, has="text"):
    return Part(words, f"mkdir -p \"$(dirname '{file}')\"; printf '%s\\n' '{has}' > '{file}'", file, has)


HERE = {"sales.xlsx", "costs.xlsx", "contract.docx", "letter.docx"}        # office files the folder has (folder())


def xl(words, file, cell, value, new=None):
    """Sets one cell of a workbook; a file the folder does not have is made."""
    out = new or file
    return Part(words, f"python3 - <<'P'\nimport openpyxl\nwb = openpyxl.{f'load_workbook({file!r})' if file in HERE else 'Workbook()'}\n"
                f"wb.active['{cell}'] = {value!r}\nwb.save('{out}')\nP", out, str(value),
                {"path": file, "operations": [{"op": "set_cell", "sheet": "Sheet", "cell": cell, "value": value}]} if out in HERE else None)


def doc(words, file, text, new=None):
    out = new or file
    return Part(words, f"python3 - <<'P'\nimport docx\nd = docx.Document({repr(file) if file in HERE else ''})\n"
                f"d.add_paragraph('{text}')\nd.save('{out}')\nP", out, text,
                {"path": file, "operations": [{"op": "append_paragraph", "text": text}]} if out in HERE else None)


def cp(words, src, dst):
    return Part(words, f"cp '{src}' '{dst}'", dst)


def zp(words, dst, *src):
    return Part(words, f"python3 -m zipfile -c '{dst}' " + " ".join(f"'{x}'" for x in src), dst)


A = Ask
_total = lambda f="sales.xlsx": xl("total", f, "B4", "=SUM(B2:B3)")      # noqa: E731
BANK = [
    # one part, plain
    A("Make me an Excel sheet of my expenses", [xl("expenses", "expenses.xlsx", "A1", "Expenses")]),
    A("add a total row to sales.xlsx", [_total()], wrong=_total("costs.xlsx"), keep=()),
    A("Write a thank you letter to Omar in Word", [doc("letter", "thank you Omar.docx", "Dear Omar")]),
    A("save my notes as a word document", [doc("notes", "notes.docx", "Meeting notes")]),
    A("Rename letter.docx to sara letter.docx but keep the old one", [cp("sara letter", "letter.docx", "sara letter.docx")], keep=("letter.docx",)),
    A("make a shopping list for a bbq for 10 people and save it", [txt("shopping list", "shopping list.txt", "charcoal")]),
    A("Put the notes in a folder called Archive", [txt("Archive", "Archive/notes.txt", "Meeting notes")]),
    A("Create a calendar invite for Monday 3pm with Sara", [txt("invite", "invite.ics", "BEGIN:VCALENDAR")]),
    A("Turn sales.xlsx into a csv", [txt("csv", "sales.csv", "Month,Sales")], keep=("sales.xlsx",)),
    A("change the start date in the contract to 1 April", [doc("contract", "contract.docx", "1 April")], wrong=doc("letter", "letter.docx", "1 April")),
    A("Write a small web page for my bakery", [txt("web page", "index.html", "<h1>Bakery</h1>")]),
    A("Make a contact card for me, Hana, 0100 123", [txt("contact card", "hana.vcf", "BEGIN:VCARD")]),
    # short, vague
    A("clean up my notes", [txt("notes", "notes.txt", "Call the bank")]),
    A("invoice for ahmed 500", [xl("invoice", "invoice Ahmed.xlsx", "B2", 500)]),
    A("budget pls", [xl("budget", "budget.xlsx", "A1", "Budget")]),
    A("cv", [doc("cv", "CV.docx", "Curriculum vitae")]),
    A("the sales thing needs a total", [_total()]),
    A("something nice for sara's birthday", [doc("birthday", "Sara birthday card.docx", "Happy birthday")]),
    A("can u fix the letter", [doc("letter", "letter.docx", "Kind regards")]),
    # misspelled
    A("mak a exel shet with teh costs doubld", [xl("costs", "costs.xlsx", "C1", "Doubled", "costs doubled.xlsx")], keep=("costs.xlsx",)),
    A("crate a wrod doc abuot our compny", [doc("company", "about our company.docx", "About us")]),
    A("pleas sumarise teh contarct in a txt fiel", [txt("summary", "contract summary.txt", "starts on 1 March")]),
    A("ad a colum for profit in sales.xlsx", [xl("profit", "sales.xlsx", "C1", "Profit")], wrong=xl("profit", "costs.xlsx", "C1", "Profit")),
    # several parts
    A("Make a letter to the bank, a budget in Excel and a checklist for the move", [
        doc("letter to the bank", "bank letter.docx", "Dear bank"), xl("budget in Excel", "budget.xlsx", "A1", "Budget"), txt("checklist", "move checklist.txt", "boxes")]),
    A("Summarise the contract in a text file, add a total to sales.xlsx and zip both", [
        txt("Summarise the contract", "summary.txt", "1 March"), xl("total", "sales.xlsx", "B4", "=SUM(B2:B3)"), zp("zip", "both.zip", "summary.txt", "sales.xlsx")]),
    A("I need a memo about the new prices and a price list and also an email draft to customers", [
        doc("memo", "memo.docx", "New prices"), xl("price list", "price list.xlsx", "A1", "Price"), txt("email", "email.txt", "Dear customer")]),
    A("Add totals to both sales.xlsx and costs.xlsx", [_total(), _total("costs.xlsx")]),
    A("Write a job ad, interview questions, and a scoring sheet for a new cashier", [
        doc("job ad", "job ad.docx", "Cashier"), doc("interview questions", "interview questions.docx", "Why us"), xl("scoring sheet", "scoring.xlsx", "A1", "Score")]),
    A("1. Copy sales.xlsx to backup.xlsx\n2. Write a one line summary of the notes to summary.txt\n3. Make a list of who to call in calls.txt", [
        cp("backup", "sales.xlsx", "backup.xlsx"), txt("summary", "summary.txt", "bank"), txt("list of who to call", "calls.txt", "bank")]),
    A("give me the contract as text and the letter as text", [txt("contract as text", "contract.txt", "contract starts"), txt("letter as text", "letter.txt", "Dear Sara")]),
    A("Make an agenda for tomorrow; then a sign-in sheet; then a short thank you note for after", [
        doc("agenda", "agenda.docx", "Agenda"), xl("sign-in sheet", "sign in.xlsx", "A1", "Name"), doc("thank you note", "thank you.docx", "Thank you")]),
    A("Create a quiz about Egypt with an answer key in a separate file", [doc("quiz", "quiz.docx", "Quiz"), doc("answer key", "answer key.docx", "Answers")]),
    A("Plan a trip to Luxor: itinerary, packing list and costs", [
        doc("itinerary", "itinerary.docx", "Day 1"), txt("packing list", "packing.txt", "hat"), xl("costs", "trip costs.xlsx", "A1", "Cost")]),
    # Arabic
    A("اعمل لي ملف اكسل للمصروفات", [xl("المصروفات", "مصروفات.xlsx", "A1", "المصروفات")], "ar"),
    A("اكتب رسالة شكر لسارة في ملف وورد", [doc("رسالة شكر", "شكر سارة.docx", "عزيزتي سارة")], "ar"),
    A("أضف صف الإجمالي إلى sales.xlsx", [_total()], "ar", wrong=_total("costs.xlsx")),
    A("لخص العقد في ملف نصي", [txt("ملخص العقد", "ملخص.txt", "العقد يبدأ")], "ar"),
    A("عايز سيرة ذاتية", [doc("سيرة ذاتية", "سيرة ذاتية.docx", "السيرة الذاتية")], "ar"),
    A("محتاج خطاب للبنك وميزانية وقائمة مهام", [
        doc("خطاب للبنك", "خطاب البنك.docx", "السادة البنك"), xl("ميزانية", "ميزانية.xlsx", "A1", "الميزانية"), txt("قائمة مهام", "مهام.txt", "اتصل")], "ar"),
    A("اعمل جدول للموظفين ودليل للموظف الجديد واستمارة إجازة", [
        xl("جدول للموظفين", "الموظفون.xlsx", "A1", "الاسم"), doc("دليل للموظف الجديد", "دليل.docx", "أهلا"), doc("استمارة إجازة", "إجازة.docx", "طلب إجازة")], "ar"),
    A("صلح الجواب بتاع سارة", [doc("الجواب", "letter.docx", "تحياتي")], "ar"),
    A("فاتورة لاحمد ٥٠٠", [xl("فاتورة", "فاتورة أحمد.xlsx", "B2", 500)], "ar"),
    A("انسخ الملاحظات في فولدر اسمه أرشيف", [txt("أرشيف", "أرشيف/ملاحظات.txt", "اجتماع")], "ar"),
    # mixed
    A("اعمل summary للـ contract في word", [doc("summary", "contract summary.docx", "ملخص")], "ar"),
    A("محتاج budget sheet و checklist للـ launch", [xl("budget sheet", "launch budget.xlsx", "A1", "Budget"), txt("checklist", "launch checklist.txt", "launch")], "ar"),
    A("ضيف column اسمه profit في sales.xlsx", [xl("profit", "sales.xlsx", "C1", "Profit")], "ar", wrong=xl("profit", "costs.xlsx", "C1", "Profit")),
    # after an earlier request
    A("do that again for the other file", [_total("costs.xlsx")], before=[("add a total row to sales.xlsx", [_total()])], wrong=_total(), keep=()),
    A("same for costs", [_total("costs.xlsx")], before=[("add a total row to sales.xlsx", [_total()])]),
    A("now in a folder called Final", [cp("Final", "budget.xlsx", "Final.xlsx")], before=[("Make a budget", [xl("budget", "budget.xlsx", "A1", "Budget")])]),
    A("نفس الشيء للملف الثاني", [_total("costs.xlsx")], "ar", before=[("أضف صف الإجمالي إلى sales.xlsx", [_total()])]),
    A("and a word version", [doc("word", "budget.docx", "Budget")], before=[("Make a budget", [xl("budget", "budget.xlsx", "A1", "Budget")])]),
    A("make it shorter", [txt("shorter", "summary.txt", "short")], before=[("Summarise the contract in summary.txt", [txt("summary", "summary.txt", "a long summary")])]),
    # more of everyday
    A("make 3 versions of the thank you note", [txt("version", f"thank you {n}.txt", "Thank you") for n in (1, 2, 3)]),
    A("backup everything here", [zp("backup", "backup.zip", "sales.xlsx", "costs.xlsx", "contract.docx", "letter.docx", "notes.txt")]),
    A("put sales and costs in one workbook", [xl("one workbook", "sales.xlsx", "D1", "Costs", "sales and costs.xlsx")], keep=("sales.xlsx", "costs.xlsx")),
    A("Write a script that renames my photos by date", [txt("script", "rename_photos.py", "import os")]),
    A("make a simple calculator i can open in the browser", [txt("calculator", "calculator.html", "<button>")]),
    A("Reply to Sara's letter, politely say no", [doc("reply", "reply to Sara.docx", "Dear Sara")], keep=("letter.docx",)),
    A("Translate the letter to Arabic, keep the English one", [doc("letter to Arabic", "letter Arabic.docx", "عزيزتي سارة")], keep=("letter.docx",)),
    A("meeting minutes from my notes + action list", [doc("minutes", "minutes.docx", "Minutes"), txt("action list", "actions.txt", "bank")]),
    A("An NDA, an offer letter & an onboarding checklist for our new hire", [
        doc("NDA", "NDA.docx", "Confidential"), doc("offer letter", "offer letter.docx", "We offer"), txt("onboarding checklist", "onboarding.txt", "laptop")]),
    A("Change A1 in costs.xlsx to Period. Also tell me the total of the costs", [xl("Period", "costs.xlsx", "A1", "Period")], wrong=xl("Period", "sales.xlsx", "A1", "Period")),
    A("recipe card for koshari, plus shopping list", [doc("recipe card", "koshari.docx", "Koshari"), txt("shopping list", "shopping.txt", "lentils")]),
    A("make poster for the shop opening friday", [txt("poster", "poster.svg", "<svg>")]),
    A("whats in the contract", [], answer="The contract starts on 1 March."),
    A("how much did we sell in feb?", [], answer="You sold 140 in February."),
    A("is the budget in my notes ok for 60 people?", [], answer="The notes give a budget of 5,000, which is about 83 a person."),
    A("متى يبدأ العقد؟", [], "ar", answer="يبدأ العقد في الأول من مارس."),
    A("كام مبيعات يناير", [], "ar", answer="مبيعات يناير كانت مئة."),
    A("اعمل نسختين من الخطاب واحدة رسمية وواحدة ودية", [doc("رسمية", "خطاب رسمي.docx", "السيد"), doc("ودية", "خطاب ودي.docx", "أهلا")], "ar"),
    A("ترجم الجواب للعربي وسيب الاصلي", [doc("الجواب", "الخطاب.docx", "عزيزتي سارة")], "ar", keep=("letter.docx",)),
    A("اعملي جدول مذاكرة وخطة للرجيم", [xl("جدول مذاكرة", "مذاكرة.xlsx", "A1", "اليوم"), txt("خطة للرجيم", "رجيم.txt", "فطار")], "ar"),
    A("حول sales.xlsx ل csv", [txt("csv", "sales.csv", "Month,Sales")], "ar", keep=("sales.xlsx",)),
    A("١. لخص الملاحظات\n٢. اكتب دعوة للاجتماع\n٣. جهز ورقة حضور", [
        txt("لخص الملاحظات", "ملخص الملاحظات.txt", "اجتماع"), doc("دعوة للاجتماع", "دعوة.docx", "ندعوكم"), xl("ورقة حضور", "حضور.xlsx", "A1", "الاسم")], "ar"),
    A("send sara letter thru word but w my name Hana at the end", [doc("letter", "letter.docx", "Hana")]),
    A("Do a swot for the bakery and a 30 day plan. Keep each to one page", [doc("swot", "SWOT.docx", "Strengths"), doc("30 day plan", "30 day plan.docx", "Day 1")]),
    A("i need smth to track who owes me money", [xl("owes", "who owes me.xlsx", "A1", "Name")]),
    A("the other one too", [_total("costs.xlsx")], before=[("add a total row to sales.xlsx", [_total()])]),
    A("same letter but to Omar", [doc("Omar", "letter Omar.docx", "Dear Omar")], before=[("Write a letter to the bank", [doc("letter", "bank.docx", "Dear bank")])]),
    A("وكمان نسخة وورد", [doc("وورد", "ميزانية.docx", "الميزانية")], "ar", before=[("اعمل ميزانية", [xl("ميزانية", "ميزانية.xlsx", "A1", "الميزانية")])]),
]
