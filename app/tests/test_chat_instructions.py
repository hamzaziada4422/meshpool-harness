"""The Chat tab's instructions (meshpool_harness/chat_text.py, defaults/chat/instructions.md): one short text for people
who are not developers, no hidden note that says it again or against it, and Code chats exactly as they were."""
import base64
import hashlib
import json
import re
from pathlib import Path

import pytest

from meshpool_harness import assistant as AS
from meshpool_harness import capabilities as CAP
from meshpool_harness import chat_text as CHAT
from meshpool_harness.agent import core
from test_rescore2_behaviour import _idle, _model, chat, home  # noqa: F401

TEXT = CHAT.instructions()
MEMO = "Write a one page memo about moving the office"
LETTER = "Write a letter to our landlord to say we are leaving when the lease ends"


@pytest.fixture()
def talk(chat, monkeypatch):  # noqa: F811
    """start(kind, folder or not) -> a chat of the real app whose model only answers; say(chat, text) -> the first request."""
    monkeypatch.setenv("MH_FILE_CLAIM_CHECK", "0")
    A, proj, made = chat
    seen = _model(monkeypatch, [])

    class Talk:
        def start(self, kind="cowork", folder=True, task="x"):
            v = A.create({"kind": kind, "harness": "meshpool-work" if kind == "cowork" else "meshpool-code",
                          "task": task, **({"workdir": str(proj)} if folder else {})})
            made.append(v["id"])
            return A.LIVE[v["id"]]

        def say(self, s, text, images=None):
            n = len(seen)
            s.send(text, images=images) if images else s.send(text)
            _idle(s)
            return next(b for b in seen[n:] if b.get("tools"))
    return Talk()


def _hidden(body) -> str:
    """What the app put on the last message, with the environment block Codex's tools get as a message of its own."""
    users = [m["content"] if isinstance(m["content"], str) else "".join(p.get("text", "") for p in m["content"])
             for m in body["messages"] if m["role"] == "user"]
    return users[-1].split("\n\n\u200b", 1)[-1] if "\n\n\u200b" in users[-1] else ""


# ---------------------------------------------------------------- the text
def test_the_instructions_are_short_and_written_for_people():
    assert len(TEXT) < 4000                                          # under 1,000 tokens, on every call
    assert TEXT.startswith("You are meshpool") and "not a developer" in TEXT and "coding agent" not in TEXT
    assert "<!--" not in TEXT and "\u2014" not in TEXT


@pytest.mark.parametrize("rule", [
    core.DATA_RULE,                                                  # prompt injection
    "Ask one short question only when",                              # not "never" and "at most one" side by side
    "in the language the person writes in",
    "every part, name, number, row and limit",                       # SpreadsheetBench: the rule on every row
    "code over all its rows", "duplicates",                          # data answers
    "fix the file, not the check",                                   # sb-374-31: the agent explained its check away
    "never drawn with text characters",                              # Maya, round 4: a chart in text characters
    "with read_document",                                            # Maya, round 4: "cat; cp; unzip"
    "No folder paths",
    "Never tell them to edit code or files",                         # round 3: "put your address near the bottom of index.html"
    "$TMPDIR", "never for tools", "do not read meshpool's own files",                   # 15 Dec: a search of the disk for the engine
    "never repeat the same failing step",
    "Never invent a fact",
])
def test_rules_that_a_failure_put_there_are_kept(rule):
    assert rule in TEXT


@pytest.mark.parametrize("gone", ["say so in one line and stop", "ASCII", "full path", "git", "view_output", "ui_audit",
                                  "delegate_task", "run_subtasks", "build-ui", "excel-model", "apply_patch"])
def test_what_contradicted_the_chat_is_gone_from_it(gone):
    notes = "".join(CHAT.file_note([c], "x") for c in [*CAP.CAPS, "edit"])
    if gone == "view_output":            # a deck's note names it since 26 Dec 2026: the author looks at the pages it drew, and
        notes = "".join(CHAT.file_note([c], "x") for c in [*CAP.CAPS, "edit"] if c != "presentation")      # has the tool
    assert gone not in TEXT + notes


def test_a_person_may_ask_to_find_a_file_or_a_program():
    """The rule is about the agent's own detours (15 Dec: the disk searched for an engine). It read as an order not to
    do "Find my tenancy agreement on this computer"."""
    assert "Do not search the computer" not in TEXT and "Search the computer only for what the person asks you to find" in TEXT


# The memo, the letter and the Arabic memo of the writing rules, as a model that keeps to them writes them.
PIECES = {
    MEMO: """# Office move to Aldgate

We are moving from Farringdon to Aldgate on Friday 19 March 2027. Work starts there on Monday 22 March.

Please clear your desk by the end of Thursday 18 March and mark each box with its owner. Anything you no longer need should go before then.

The full address and how to get there will follow before the move.
""",
    LETTER: """Dear Sir or Madam,

We will leave 18 Farringdon Lane when our lease ends on 31 March 2027, and we will not be renewing it. Please take this letter as our notice.

Could you confirm in writing that you have received it, and suggest a date in March to inspect the office?

Yours faithfully,

Harlow & Reed
""",
    "اكتب مذكرة من صفحة واحدة عن نقل المكتب": """# نقل المكتب

ينتقل مكتبنا من فارينغدون إلى ألدغيت يوم الجمعة 19 مارس 2027، ونبدأ العمل هناك صباح الاثنين 22 مارس.

نرجو إخلاء المكاتب قبل نهاية يوم الخميس 18 مارس، وكتابة الاسم على كل صندوق.

يصلكم العنوان الكامل وطريقة الوصول قبل موعد الانتقال.
"""}


@pytest.mark.parametrize("ask", PIECES)
def test_a_text_that_keeps_to_the_writing_rules_passes_the_apps_own_check(tmp_path, ask):
    """The rule once asked for one [bracket], and doc_md's W3 sent every such document back twice (7 calls became 8,
    28,786 fixed tokens 46,546). The gap is written around and named in the reply."""
    from docx import Document

    from engines.review import doc_md
    assert "leave one [" not in TEXT and "Leave no [name] or other gap" in TEXT and "Only a letter or contract may hold a field" in TEXT

    def fails(md):
        d = Document()
        for b in md.strip().split("\n\n"):
            d.add_heading(b[2:], 1) if b.startswith("# ") else d.add_paragraph(b)
        d.save(tmp_path / "x.docx")
        return doc_md.fix_text(doc_md.grade(str(tmp_path / "x.docx"), request=ask))
    assert not fails(PIECES[ask])
    assert "Placeholder or error left" in fails(PIECES[ask] + "\n\nQuestions go to [insert name].")       # what the old rule led to


# ---------------------------------------------------------------- what a chat sends
def test_every_kind_of_message_in_a_chat_has_the_same_instructions(talk):
    s = talk.start()
    for text in ("What is the difference between a lease and a licence?", LETTER, MEMO, "What is 12 times 9?"):
        assert talk.say(s, text)["messages"][0]["content"] == TEXT, text


@pytest.mark.parametrize("ask", [MEMO, LETTER, "Make an Excel budget for the office move", "Make a deck about our office move",
                                 "Which plants grow in shade?"])
def test_the_hidden_notes_are_about_this_message_only(talk, ask):
    body = talk.say(talk.start(folder=False), ask)
    note = _hidden(body)
    # under 500 tokens; a deck's holds the page parts of its script (26 Dec 2026), in place of the engine's 40 calls, and since
    # 28 Dec 2026 what makes a deck good: its plan, where a figure comes from, one colour for one option, pages that differ (4,934)
    assert len(note) < (5000 if "deck" in ask else 2000), len(note)
    for line in TEXT.splitlines():                                   # nothing of the instructions is said again
        assert len(line) < 40 or line not in note
    root = next(re.finditer(r"<cwd>(.+?)</cwd>", json.dumps(body["messages"]))).group(1)
    assert json.dumps(body["messages"]).count(root) <= 2             # the folder: in the environment block, once


def test_a_picture_with_figures_is_read_twice_and_a_message_without_one_says_nothing(talk):
    """27 Dec 2026: two digits of a photographed balance sheet were read wrong the same way in three runs, and went into the
    stock and the profit. The app's own reader had both right."""
    from io import BytesIO
    from PIL import Image
    out = BytesIO()
    Image.new("RGB", (40, 30), "white").save(out, "PNG")
    s = talk.start(folder=False)
    note = _hidden(talk.say(s, "Can you add these up?", [{"name": "sheet.png", "data": base64.b64encode(out.getvalue()).decode()}]))
    assert "digits in a photo are easily misread" in note and "Add up every total" in note
    assert "marked OCR" not in note                                  # no text was read here: nothing is said about one
    assert "marked OCR above" in CHAT.picture_note(True)
    assert "in a photo" not in _hidden(talk.say(s, "Thank you, and what is a balance sheet?"))


@pytest.mark.parametrize("ask", [MEMO, LETTER, "Make a deck about our office move"])
def test_a_tool_is_named_only_when_it_is_there_or_with_a_way_without_it(talk, ask):
    body = talk.say(talk.start(folder=False), ask)
    names = set(re.findall(r"\b(?:[a-z]+_)+[a-z]+\b", _hidden(body))) - {"brief_ok", "save_as", "environment_context",
                                                                          "approval_policy"}
    names -= set(re.findall(r"\((\w+); without it, ", _hidden(body)))     # view_output in a deck's note says what to do without it
    assert not names & {"view_output", "ui_audit", "delegate_task", "run_subtasks"}, names


def test_a_folder_of_documents_is_not_a_codebase(talk, home):  # noqa: F811
    for n in ("Interview notes.docx", "Savings plan.docx"):
        (home / "proj" / n).write_bytes(b"PK" + b"0" * 40000)
    (home / "proj" / "Kit list.csv").write_text("item,count\nchair,40\n")
    note = _hidden(talk.say(talk.start(), "Which file is the newest?"))
    assert "Savings plan.docx" in note and "chair,40" in note
    assert "codebase" not in note and "git" not in note and "Python" not in note


def test_an_incognito_chat_is_told_so_and_no_other_chat_is():
    say = lambda x: AS.build_context("hi", incognito=x, tools="chat", chat=True, lookup=False)["text"]  # noqa: E731
    assert CHAT.INCOGNITO in say(True) and "memory_save" not in say(False)


def test_the_note_for_a_file_says_what_is_special_about_it():
    # a deck is written by the model in one script (owner, 26 Dec 2026); make_deck only draws in a company look
    assert "from deck import Deck" in CHAT.file_note(["presentation"]) and "never a picture" in CHAT.file_note(["presentation"])
    assert "one slide is the whole file" in CHAT.file_note(["presentation"], "Make a timeline slide of a 12-month product launch")
    assert "live formula" in CHAT.file_note(["spreadsheet"]) and "DCF" not in CHAT.file_note(["spreadsheet"], "a budget")
    assert "fetch the financials" in CHAT.file_note(["spreadsheet"], "Build a DCF of Acme Foods in Excel")
    assert "TODAY()" in CHAT.file_note(["edit"]) and "edit_office_file" in CHAT.file_note(["edit"])
    assert "ignore this note" in CHAT.file_note(["pdf"]) and CHAT.file_note([]) == ""


def test_the_note_for_a_workbook_points_to_the_page_that_says_how_it_ends():
    """One short pointer, for a result that rests on assumptions; every message that may ask for a workbook pays for it."""
    note = CHAT.file_note(["spreadsheet"])
    head = re.search(r'finance-work\.md[^.]*"([^"]+)"', note)[1]
    assert f"\n## {head}\n" in CHAT.guides()["finance-work"].read_text(encoding="utf-8")
    assert "rests on assumptions" in note and "excel_cases" not in note                      # a list is not sent there; the steps stand once
    assert "read every column of their table" in note and "which rows were priced" in note
    assert len(note) < 640, len(note)


def test_a_chat_from_before_gets_the_new_instructions(talk):
    s = talk.start()
    s.agent.messages[0]["content"] = core._codex_prompt(lean=True)
    assert talk.say(s, "What is 12 times 9?")["messages"][0]["content"] == TEXT


def test_the_other_agents_of_the_chat_tab_are_not_told_two_things():
    """They keep the owner's working rules, without the lines that fight assistant.CHAT_MODE and stop a job."""
    t = CAP.work_rules(chat=True)
    assert "its name and full path" not in t and "and stop." not in t and "next best way" in t and "reply with its name," in t
    assert CAP.work_rules(chat=False) == CAP.WORK_RULES


# ---------------------------------------------------------------- Code chats
def _sha(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()[:16]


def test_code_chats_keep_their_instructions_byte_for_byte():
    """The texts of 23 Dec 2026 (6e7d52ae; the rules with the CSV line of 2c4d90619). A change here is a change to Code, with its own benchmark.
    26 Dec 2026: only what they say about slides changed (one script instead of the slides engine): notes, files, rules, edit."""
    assert {"codex171": _sha(core._c171_prompt()), "lean": _sha(core._codex_prompt(lean=True)),
            "full": _sha(core._codex_prompt()), "system": _sha(core.SYSTEM), "rules": _sha(CAP.WORK_RULES),
            "notes": _sha(AS._notes("all", True, True, False)), "edit": _sha(CAP.note(["edit"])),
            "files": _sha("".join(CAP.note([c]) for c in ("document", "spreadsheet", "pdf")))} == {
        "codex171": "fb28f72633f86d72", "lean": "32eaf53cdb502add", "full": "948ad2c487f4548b",
        "system": "17138b54b17feacd", "rules": "7d967b627d4aa373", "notes": "62a035efd416b46b",
        "edit": "5ab0eb9c8631fda3", "files": "3b6590e3e0b937f4"}


@pytest.mark.parametrize("how", ["imported", "from before the mark"])
def test_a_code_chat_without_the_code_mark_sends_them_too(talk, chat, monkeypatch, how):  # noqa: F811
    """A chat imported from Claude Code or Codex, and one saved before the mark existed, has no code_mode: it was read
    as a chat of the Chat tab and got the rules for people who are not developers."""
    A, proj, made = chat
    if how == "imported":
        from meshpool_harness import chat_import as CI
        r = CI.write_threads([{"id": "c-1", "source": "claude_code", "title": "Tests", "created": 1.7e9, "updated": 1.7e9,
                        "messages": [{"role": "user", "content": "Fix the test"}, {"role": "assistant", "content": "Fixed."}],
                        "workdir": str(proj), "kind": "code"}])
        s = A.get(r["ids"][0])
        made.append(s.id)
    else:
        s = talk.start("code", task="Fix the bug in app.py")
        f = A._meta_path(s.id)
        f.write_text(json.dumps({k: v for k, v in json.loads(f.read_text()).items() if k != "code_mode"}))
        A._METAS.pop(s.id, None)
    assert A.read_meta(s.id).get("code_mode") is None and s.kind == "code"
    sent = [m["content"] for m in talk.say(s, "Write a Word report on the tests")["messages"] if m["role"] == "user"][-1]
    assert CAP.WORK_RULES.split("[meshpool] ")[1] in sent


def test_a_code_chat_sends_them(talk, monkeypatch):
    monkeypatch.delenv("MH_PROFILES_DEFAULTS", raising=False)         # the shipped profiles: Codex 0.171's request
    body = talk.say(talk.start("code", task="Fix the bug in app.py"), "Write a Word report on the tests")
    sent = json.dumps(body["messages"], ensure_ascii=False)
    assert body["messages"][0]["content"] == core._c171_prompt()
    assert json.dumps(CAP.WORK_RULES.split("[meshpool] ")[1], ensure_ascii=False)[1:-1] in sent and "not a developer" not in sent
    assert core.DATA_RULE in sent and TEXT[:60] not in sent


def test_the_instructions_ship_with_the_app():
    assert (Path(core.C.APP) / "defaults" / "chat" / "instructions.md").is_file()
