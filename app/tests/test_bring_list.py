"""Files sent with a message reach the model with it, wherever meshpool keeps them, and one piece of code writes and reads
the list of them (ui/message_files.py). Session._save_files wrote "(in meshpool's attachments for this chat)" and
docfigures looked only for "(in this chat's folder)", so an ordinary upload arrived without its text."""
from __future__ import annotations

import ast
import base64
import json
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from tests import bring_files as BF
from meshpool_harness import docfigures as DF
from meshpool_harness.ui import agent_api as A
from meshpool_harness.ui import message_files as MF

APP = Path(__file__).resolve().parents[1]
KEPT = "meshpool's attachments for this chat"
WORDS = "delivers the goods to the warehouse"              # on every page of the contract


@pytest.fixture
def chat(tmp_path, monkeypatch):
    """chat(folder) is a chat that works in that folder; "" is a chat with a folder of its own."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    from meshpool_harness import project_store as PS

    def make(folder=""):
        s = A.Session.__new__(A.Session)
        s.workdir, s.id, s.lock, s.events = str(folder or PS.new_scratch()), "20261230-000000-list", threading.RLock(), []
        return s
    return make


def _file(p: Path) -> dict:
    return {"name": p.name, "data": base64.b64encode(p.read_bytes()).decode()}


def _where(chat, tmp_path, place: str):
    """A chat and its message with contract.pdf, kept in one of the three places."""
    src = tmp_path / "from"
    src.mkdir(exist_ok=True)
    BF.contract(src / "contract.pdf", 2)
    s = chat(tmp_path / "Deal" if place == "project" else "")
    Path(s.workdir).mkdir(exist_ok=True)
    if place != "kept":
        shutil.copy(src / "contract.pdf", s.workdir)
    return s, s._save_files("What are the payment terms?", [_file(src / "contract.pdf")])


@pytest.mark.parametrize("place,label", [("own", "this chat's folder"), ("project", "the project folder"), ("kept", KEPT)])
def test_the_text_of_an_uploaded_file_goes_with_the_message(chat, tmp_path, monkeypatch, place, label):
    from test_daniel018_r2 import _script, _text
    from meshpool_harness import run_task
    s, text = _where(chat, tmp_path, place)
    assert f"Attached files (in {label}): " in text
    seen = []
    _script(monkeypatch, [{"role": "assistant", "content": "ok"}], seen)
    run_task(text, workdir=s.workdir, engine="agent")
    assert WORDS in _text(seen[0][-1:]), _text(seen[0][-1:])[-600:]


def test_with_twelve_files_each_is_named_and_the_ones_not_read_are_said(chat, tmp_path):
    src = tmp_path / "from"
    src.mkdir()
    for i in range(12):
        BF.contract(src / f"contract {i + 1}.pdf", 1)
    s = chat()
    text = s._save_files("Compare these", [_file(p) for p in sorted(src.iterdir())])
    assert len(MF.names(text)) == 12
    note, _ = DF.for_attachments(s.workdir, text, False)
    assert WORDS in note
    unread = [p.name for p in src.iterdir() if f"The text of the attached file {p.name}:" not in note]
    assert unread and all(n in note for n in unread), note[-800:]


def test_a_message_without_files_gets_nothing(tmp_path):
    for t in ("What are the payment terms?", "", "Attached files are below", "The memo says: Attached files (see page 2)"):
        assert DF.for_attachments(tmp_path, t, True) == ("", []) and MF.paths(t) == [] and MF.without_note(t) == t


# ---------------------------------------------------------------- one writer, one reader
HOME = "/Users/ann/Library/Application Support/meshpool/runs/_uploads/chat-1/"
WIN = "C:\\Users\\Ann\\.meshpool\\runs\\_uploads\\chat-1\\"
LISTS = [["report v1.2, final.pdf"], ["a.csv", "report v1.2, final.pdf", "b.docx"], ["Q3 (draft) [2].xlsx", "sub/Q3.xlsx"], ["report..pdf", "x.pdf"],
         [HOME + "report v1.2, final.pdf", HOME + "notes.txt"], [WIN + "sales, q3.xlsx", WIN + "b.pdf"], ["ميزانية 2025، نهائي.xlsx", "b.pdf"],
         ["\U0001f680 launch, v2.pptx"], ["/home/ann/a, b/c.pdf", "/home/ann/d.pdf"], ["Costs, 2025, Cairo.tar.gz", "z.pdf"],
         [f"contract {i}.pdf" for i in range(12)]]


@pytest.mark.parametrize("files", LISTS, ids=lambda f: Path(f[0]).name[:20].encode("ascii", "replace").decode())
def test_a_list_is_read_back_as_it_was_written(files):
    text = f"Look at these\n\nAttached files (in {KEPT}): {', '.join(files)}"
    assert MF.paths(text) == files
    assert MF.without_note(text).strip() == "Look at these"
    assert MF.names(text) == [f.replace("\\", "/").split("/")[-1] for f in files]


def test_the_format_on_the_wire_stays():
    got = MF.note_lines(["costs.xlsx"], ["/u/lease.txt", "/u/b.pdf"], "the project folder")
    assert got == f"\n\nAttached files (in the project folder): costs.xlsx\n\nAttached files (in {KEPT}): /u/lease.txt, /u/b.pdf"
    assert MF.note_lines([], [], "the project folder") == ""


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_page_reads_the_list_the_same_way():
    app = (APP / "meshpool_harness/ui/app.js").read_text(encoding="utf-8")
    prev = (APP / "meshpool_harness/ui/preview.js").read_text(encoding="utf-8")
    split = app[app.index("const ATT_LINE"):]
    split = split[:split.index("\n}\n", split.index("function splitAtt")) + 3]
    seen = prev[prev.index("function pvAttached"):]
    seen = seen[:seen.index("\n}\n") + 3]
    texts = [f"Look\n\nAttached files (in {KEPT}): {', '.join(f)}" for f in LISTS]
    prog = (f"{split}\n{seen}\nconst t = {json.dumps(texts)};\nconsole.log(JSON.stringify(t.map(x => "
            "[splitAtt(x).files, [...pvAttached({log: [{type: 'user', text: x}]})]])));")
    out = subprocess.run(["node", "-"], input=prog, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    for want, (shown, cards) in zip(LISTS, json.loads(out.stdout)):
        assert shown == want and cards == want


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_page_reads_what_the_app_writes_and_knows_the_same_endings():
    from test_message_files_0052 import HARD
    app = (APP / "meshpool_harness/ui/app.js").read_text(encoding="utf-8")
    split = app[app.index("const ATT_LINE"):]
    split = split[:split.index("\n}\n", split.index("function splitAtt")) + 3]
    texts = ["Look" + MF.note_lines(HARD, [HOME + n.replace("/", "_") for n in HARD], "the project folder", "/w"),
             "Look" + MF.note_lines([], [WIN + n.replace("/", "_") for n in HARD[::-1]], ""), "Attached files are below", "a.pdf, b.pdf",
             "x\n\nAttached files (in the chat): , a.csv, , b.csv, "]
    out = subprocess.run(["node", "-"], input=f"{split}\nconsole.log(JSON.stringify([[...ATT_ENDS], {json.dumps(texts)}.map(t => splitAtt(t))]));",
                         capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    ends, got = json.loads(out.stdout)
    assert set(ends) == MF.ENDINGS
    assert [g["files"] for g in got] == [MF.paths(t) for t in texts] and [g["text"] for g in got][:4] == ["Look", "Look", *texts[2:4]]


def test_no_other_code_reads_or_writes_the_list_by_itself():
    """Every private copy of the pattern is one more that can drift from the writer."""
    found = []
    for f in [f for part in ("meshpool_harness", "engines") for f in (APP / part).rglob("*.py")]:
        if f.name == "message_files.py":
            continue
        tree = ast.parse(f.read_text(encoding="utf-8"))
        docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
                and n.body and isinstance(n.body[0], ast.Expr)}
        found += [f"{f.name}:{n.lineno}" for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                  and id(n) not in docs and re.match(r"[\s\^(?:ms)\\bn*]*Attached files(?!:)", n.value)]
    assert not found, found


# ---------------------------------------------------------------- the places that use it
def test_a_deck_with_a_comma_in_its_name_is_the_chats_deck(tmp_path):
    from test_second_users_0053 import _agent
    BF.deck(tmp_path / "x.pdf", 1)
    (tmp_path / "Board, final v1.2.pptx").write_bytes(b"PK")
    line = f"Make slide 3 lighter\n\nAttached files (in {KEPT}): {tmp_path / 'Board, final v1.2.pptx'}"
    assert _agent(tmp_path, line).attached_deck("and shorter") == str(tmp_path / "Board, final v1.2.pptx")


@pytest.mark.parametrize("label", ["this chat's folder", "the project folder", KEPT])
@pytest.mark.parametrize("name", ["report.pdf", "report v1.2, final.pdf"])
def test_a_follow_up_finds_the_file_of_an_earlier_message(tmp_path, label, name):
    BF.contract(tmp_path / name, 1)
    old = [{"role": "user", "content": f"Read this\n\nAttached files (in {label}): {tmp_path / name}"},
           {"role": "assistant", "content": "Done."}]
    assert [p.name for p in DF.docs_in_chat(tmp_path, old, "and the chart?")] == [name]


# ---------------------------------------------------------------- the readers that came with new slides and report pages, and the engines
@pytest.mark.parametrize("label", ["this chat's folder", "the project folder", KEPT])
@pytest.mark.parametrize("name", ["Board deck.pdf", "Board, final v1.2.pdf", "\u0639\u0631\u0636 \u0627\u0644\u0645\u062c\u0644\u0633.pdf"])
def test_a_deck_or_contract_of_an_earlier_message_is_found_whatever_the_label(tmp_path, label, name):
    from meshpool_harness import office_intent as OI
    from meshpool_harness.agent import toolset as TS
    BF.deck(tmp_path / name, 6)
    BF.contract(tmp_path / f"c {name}", 3)
    def said(*files):
        return [{"role": "user", "content": "Here it is\n\n" + f"Attached files (in {label}): " + ", ".join(str(tmp_path / f) for f in files)}]
    assert TS.deck_sent(said(name)) == TS.pdf_sent(said(name)) == str(tmp_path / name)
    assert not TS.deck_sent(said(f"c {name}")) and TS.pdf_sent(said(f"c {name}")) == str(tmp_path / f"c {name}")
    assert not TS.pdf_sent(said("costs, 2025.xlsx")) and not TS.deck_sent(said("costs, 2025.xlsx"))
    ask = "add a slide about pricing"
    assert OI.adds_slides(said(name)[0]["content"].replace("Here it is", ask)) and OI.pdf_slides(said(name)[0]["content"])
    assert not OI.adds_slides(said(f"c {name}")[0]["content"].replace("Here it is", ask)) and not OI.pdf_slides(said(f"c {name}")[0]["content"])


@pytest.mark.parametrize("name", ["plan v2.final, brief.docx", "brief.docx", "brief (3) [new].docx"])
def test_the_engines_find_a_brief_and_leave_its_name_out_of_the_words(tmp_path, name):
    from docx import Document
    from engines.forge import engine as FE, units as UN
    from engines.review import asks
    Document().save(tmp_path / name)
    text = "Complete it" + MF.note_lines([name], [], "the project folder", str(tmp_path))
    assert asks.attached(text, tmp_path) == [tmp_path / name] and asks._messages(text) == ["Complete it"]
    assert FE._own_words("Make a deck" + UN.USER_MARK + text + UN.USER_END).strip() == "Complete it"
    assert "Arabic" in UN.language_rule("\u0627\u0639\u0645\u0644 \u0639\u0631\u0636\u0627 \u0639\u0646 \u0646\u062a\u0627\u0626\u062c \u0627\u0644\u0631\u0628\u0639 \u0627\u0644\u0623\u0648\u0644" + MF.note_lines([], [f"/w/{name}"], ""))
