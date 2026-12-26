"""Rules for developers stay out of chats about documents.

A credit analyst wrote "how much EBITDA can fall before they break the covenant". The word "break" made it a bug report:
the model was told to write a failing test, and was sent back after the work for not having shown the bug first. No word
of a message decides that any more. What is left: one standing sentence for code chats, and a check that failed or is out
of date, which is a fact from the log. The model is a script: no network."""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import docx  # noqa: E402
import openpyxl  # noqa: E402
import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import critic as CR  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.hrouter.route import addon, dropped, route  # noqa: E402

ABOUT_DOCUMENTS = [
    "Marcus will ask how much EBITDA can fall before they break the covenant. Put it in, in %, near the top.",
    "Show when the borrower would default and how much headroom is left before a breach.",
    "The model breaks when I set growth to zero. Fix Model.xlsx.",
    "There is a wrong total in the budget, correct it.",
    "Put the failed audit of 2023 into the memo.",
    "There is an error in the accrual for March. Correct it in Model.xlsx.",
    "The numbers don't work: the total shows 90 instead of 120. Please fix the memo.",
    "Add the hiring pipeline and the failing checks at the plant to the memo.",
    "Change the growth rate and keep the tax rate unchanged.",
    "The memo must fit on one page. The covenant test must come first. Only use the figures in Model.xlsx.",
    "Test the liquidity covenant for each class of notes and commit to one view.",
]
DEVELOPER = re.compile(r"(?i)\b(bugs?|tests?|reproduce|debug\w*|regression|repo(sitory)?|commits?|github|lint|source files?|"
                       r"stdout|the current code|change code)\b")


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_CI_WAIT", "MH_NUDGE_BUDGET", "MH_OBSERVE", "MH_FINISH_CRITIC"):
        monkeypatch.delenv(v, raising=False)


def _repo(tmp_path):
    r = tmp_path / "proj"
    (r / "tests").mkdir(parents=True)
    (r / "a.py").write_text("def f():\n    return 1\n")
    (r / "tests" / "test_ok.py").write_text("from a import f\n\ndef test_ok():\n    assert f() in (1, 2)\n")
    subprocess.run(["git", "-C", str(r), "init", "-q"], check=True, capture_output=True)
    return r


def _papers(tmp_path):
    r = tmp_path / "deal"
    r.mkdir()
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["B1"] = "EBITDA", 90
    wb.save(r / "Model.xlsx")
    d = docx.Document()
    d.add_paragraph("Memo on Harbor Foods")
    d.save(r / "Memo.docx")
    return r


def _scripted(root, script, profile="code"):
    a = Agent(str(root), mode="auto", profile=profile, emit=lambda e: None)
    bodies = []

    def fake(base, key, body, stream):
        bodies.append(body)
        return {"choices": [{"message": script(len(bodies) - 1, body), "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.bodies = bodies
    return a


def _bash(i, cmd):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function",
                                           "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}]}


def _write(i, path, content):
    return {"content": "", "tool_calls": [{"id": f"w{i}", "type": "function", "function": {
        "name": "write_file", "arguments": json.dumps({"path": path, "content": content})}}]}


FIXED = "def f():\n    return 2\n"
RUN_ALL = "python3 -m pytest -q -p no:cacheprovider tests"
BOOK = ("python3 -c \"import openpyxl as o; w = o.load_workbook('Model.xlsx'); w.active['B1'] = 120; w.save('Model.xlsx')\"")
ASK = "fix the bug where f returns 1 instead of 2"


def _users(a):
    return [m["content"] if isinstance(m.get("content"), str) else json.dumps(m.get("content"))
            for m in a.messages if m["role"] == "user"]


# ---------- work on documents ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("profile", ["code", "work"])
@pytest.mark.parametrize("ask", ABOUT_DOCUMENTS)
def test_no_developer_rule_reaches_work_on_documents(tmp_path, ask, profile):
    a = _scripted(_papers(tmp_path), lambda n, body: _bash(0, BOOK) if n == 0 else {"content": "Done, it is in."}, profile)
    out = a.send(ask)
    said = "\n".join(_users(a)).replace(ask, "")
    assert not DEVELOPER.findall(said), [ln for ln in said.splitlines() if DEVELOPER.search(ln)]
    assert not DEVELOPER.search(out.replace(ask, ""))
    assert len(a.bodies) == 2                                # the work and the answer: nothing asked twice
    assert a.route is None or not a.route.family == "code"


@pytest.mark.parametrize("kind", ["code", "cowork"])
@pytest.mark.parametrize("ask", ABOUT_DOCUMENTS)
def test_no_word_brings_a_coding_method_to_documents(tmp_path, ask, kind):
    for files, folder in (([], _papers(tmp_path)), (["Budget 2027.xlsx", "Notes.docx"], None)):
        r = route(ask, files=files, workdir=str(folder) if folder else None, kind=kind)
        assert r.family != "code" and "[Harness: Debug" not in addon(r) and not r.language, (r.spec, files)
        assert "ask_user" not in dropped(r) or r.spec == "chat"


def test_an_office_file_or_a_picture_is_no_source_code():
    assert not any(CR._source(f) for f in ("Model.xlsx", "Memo.docx", "deck.PPTX", "paper.pdf", "logo.jpeg", "data.tsv"))
    assert CR._source("a.py") and CR._source("Makefile")


# ---------- work on code: what is still right ----------------------------------------------------------------------------
def test_a_code_chat_has_the_standing_sentence_and_no_note_of_its_own(tmp_path):
    a = _scripted(_repo(tmp_path), lambda n, body: {"content": "ok"})
    a.route = None
    assert "Before your first edit to fix a bug in code, reproduce it" in a.system_prompt()
    a.send(ASK)
    assert "bug" not in _users(a)[0].replace(ASK, "").split("<workspace>")[0]
    w = Agent(str(tmp_path), mode="auto", profile="work", emit=lambda e: None)
    assert "to fix a bug" not in w.system_prompt()


def test_code_in_the_folder_or_the_message_is_still_code(tmp_path):
    papers, repo = _papers(tmp_path), _repo(tmp_path)
    assert route(ASK, workdir=str(repo), kind="code").spec == "code.debug"
    (repo / "Model.xlsx").write_bytes(b"")
    assert route(ASK, workdir=str(repo), kind="code").spec == "code.debug"
    assert route("load.py breaks on an empty sheet", workdir=str(papers), kind="code").family == "code"
    assert route("The error at Verdi S.r.l. is in the accrual", workdir=str(papers), kind="code").family != "code"
    assert route("fix this:\nTraceback (most recent call last):\n  File \"a.py\", line 3, in f\nValueError: bad",
                 workdir=str(papers), kind="code").spec == "code.debug"


def test_a_check_that_failed_after_the_last_edit_sends_the_work_back_once(tmp_path):
    r = _repo(tmp_path)
    bad = "def f():\n    return 3\n"
    replies = {0: _write(0, "a.py", bad), 1: _bash(1, RUN_ALL)}
    a = _scripted(r, lambda n, body: replies.get(n, {"content": "Finished."}))
    a.send("tidy a.py")                                      # no word about a bug: the fact is enough
    assert len([u for u in _users(a) if "The last check after your change failed" in u]) == 1
    assert len(a.bodies) == 4


def test_a_check_not_run_again_after_the_last_edit_counts_without_any_word():
    is_test = lambda c: "pytest" in c  # noqa: E731
    failed = [{"cmd": "pytest -q", "code": 1, "after_edit": 1}]
    assert "after the last test run" in CR.verdict(["a.py"], failed, 2, is_test)
    assert CR.verdict(["Model.xlsx"], failed, 2, is_test) == ""
    assert CR.verdict([], [], 0, is_test) == ""              # "you were asked to change code" was decided by words


def test_a_check_of_the_turn_counts_in_a_folder_without_a_test_setup(tmp_path):
    is_test = lambda c: "pytest" in c  # noqa: E731
    failed = [{"cmd": "pytest -q", "code": 1, "after_edit": 1}]
    assert CR.unchecked_verdict(["a.py"], failed, 2, is_test, tmp_path)
    assert CR.unchecked_verdict(["Model.xlsx"], failed, 2, is_test, tmp_path) == ""
    assert CR.unchecked_verdict(["a.py"], [], 2, is_test, tmp_path) == ""      # nothing here can check it
