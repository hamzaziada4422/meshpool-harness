"""The Chat tab's instructions (meshpool_harness/chat_text.py, defaults/chat/instructions.md): one short text for people
who are not developers, no hidden note that says it again or against it, and Code chats exactly as they were."""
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

        def say(self, s, text):
            n = len(seen)
            s.send(text)
            _idle(s)
            return next(b for b in seen[n:] if b.get("tools"))
    return Talk()


def _hidden(body) -> str:
    """What the app put on the last message, with the environment block Codex's tools get as a message of its own."""
    users = [m["content"] if isinstance(m["content"], str) else json.dumps(m["content"])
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
    "$TMPDIR", "do not read meshpool's own files",                   # 15 Dec: a search of the disk for the engine
    "never repeat the same failing step",
    "Never invent a fact",
])
def test_rules_that_a_failure_put_there_are_kept(rule):
    assert rule in TEXT


@pytest.mark.parametrize("gone", ["say so in one line and stop", "ASCII", "full path", "git", "view_output", "ui_audit",
                                  "delegate_task", "run_subtasks", "build-ui", "excel-model", "apply_patch"])
def test_what_contradicted_the_chat_is_gone_from_it(gone):
    notes = "".join(CHAT.file_note([c], "x") for c in [*CAP.CAPS, "edit"])
    assert gone not in TEXT + notes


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
    assert len(note) < 2000, note                                    # under 500 tokens
    for line in TEXT.splitlines():                                   # nothing of the instructions is said again
        assert len(line) < 40 or line not in note
    root = next(re.finditer(r"<cwd>(.+?)</cwd>", json.dumps(body["messages"]))).group(1)
    assert json.dumps(body["messages"]).count(root) <= 2             # the folder: in the environment block, once


@pytest.mark.parametrize("ask", [MEMO, LETTER, "Make a deck about our office move"])
def test_a_tool_is_named_only_when_it_is_there_or_with_a_way_without_it(talk, ask):
    body = talk.say(talk.start(folder=False), ask)
    names = set(re.findall(r"\b(?:[a-z]+_)+[a-z]+\b", _hidden(body))) - {"brief_ok", "save_as", "environment_context",
                                                                          "approval_policy"}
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
    assert "make_deck" in CHAT.file_note(["presentation"]) and "never a picture" in CHAT.file_note(["presentation"])
    assert "slides 1" in CHAT.file_note(["presentation"], "Make a timeline slide of a 12-month product launch")
    assert "live formula" in CHAT.file_note(["spreadsheet"]) and "DCF" not in CHAT.file_note(["spreadsheet"], "a budget")
    assert "fetch the financials" in CHAT.file_note(["spreadsheet"], "Build a DCF of Acme Foods in Excel")
    assert "TODAY()" in CHAT.file_note(["edit"]) and "edit_office_file" in CHAT.file_note(["edit"])
    assert "ignore this note" in CHAT.file_note(["pdf"]) and CHAT.file_note([]) == ""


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
    """The texts of 23 Dec 2026 (6e7d52ae). A change here is a change to Code, with its own benchmark."""
    assert {"codex171": _sha(core._c171_prompt()), "lean": _sha(core._codex_prompt(lean=True)),
            "full": _sha(core._codex_prompt()), "system": _sha(core.SYSTEM), "rules": _sha(CAP.WORK_RULES),
            "notes": _sha(AS._notes("all", True, True, False)), "edit": _sha(CAP.note(["edit"])),
            "files": _sha("".join(CAP.note([c]) for c in ("document", "presentation", "spreadsheet", "pdf")))} == {
        "codex171": "fb28f72633f86d72", "lean": "32eaf53cdb502add", "full": "948ad2c487f4548b",
        "system": "17138b54b17feacd", "rules": "bcec31ce5c13e4e7", "notes": "c3e126f6c1ccb229",
        "edit": "4e6b4069c45adbd2", "files": "0ba78f41bbf3ce73"}


def test_a_code_chat_sends_them(talk, monkeypatch):
    monkeypatch.delenv("MH_PROFILES_DEFAULTS", raising=False)         # the shipped profiles: Codex 0.171's request
    body = talk.say(talk.start("code", task="Fix the bug in app.py"), "Write a Word report on the tests")
    sent = json.dumps(body["messages"], ensure_ascii=False)
    assert body["messages"][0]["content"] == core._c171_prompt()
    assert json.dumps(CAP.WORK_RULES.split("[meshpool] ")[1], ensure_ascii=False)[1:-1] in sent and "not a developer" not in sent
    assert core.DATA_RULE in sent and TEXT[:60] not in sent


def test_the_instructions_ship_with_the_app():
    assert (Path(core.C.APP) / "defaults" / "chat" / "instructions.md").is_file()
