"""Looking at one file again and again ends, whatever the file is and however it is named; reading a long file part by
part never does. The guard of test_same_file_looks_0053.py saw no PDF, took the words before an unquoted name for a part of
it (`head -c 5 deck.pptx` and `head -c 6 deck.pptx` were two files, 120 looks), and stopped a model that read the slides or
sheets of a file one at a time, once each."""
import inspect
import json
import shutil

import pytest

from meshpool_harness.agent import core
from meshpool_harness.agent.core import Agent

FILES = ("Board update.pptx", "deck.pptx", "annual.pdf", "annual v2.pdf", "Model FY26.xlsx", "تقرير_الربع.pptx", "تقرير الربع.pdf", "memo.docx")


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    root = tmp_path / "مجلد العمل 2026"
    root.mkdir()
    for f in FILES:
        (root / f).write_bytes(b"x")
    return Agent(str(root), mode="auto", emit=lambda e: None)


def _look(a, g, cmd, out):
    calls = [{"function": {"name": "exec_command", "arguments": json.dumps({"cmd": cmd}, ensure_ascii=False)}}]
    more = [[out]] if len(inspect.signature(a._same_file_looks).parameters) > 2 else []      # what the step showed, once it is passed on
    return a._same_file_looks(calls, g, *more)


def _part(what, n):
    """The text of page, slide or sheet n: no two are alike."""
    return "\n".join(f"{what} {n}, line {k}: revenue of unit {n * 37 + k} was {n * 1009 + k * 7} thousand" for k in range(12))


def _words(n):
    """The first n lines of page 1: what a look a little longer than the last one shows."""
    return "\n".join(_part("page", k) for k in range(1, 20)).splitlines()[:n]


AGAIN = {
    "a few more bytes": lambda i: (f"head -c {i + 5} deck.pptx", "PK\x03\x04" + "x" * i),
    "a few more lines of a PDF": lambda i: (f"pdftotext annual.pdf - | head -{i + 5}", "\n".join(_words(i + 5))),
    "one page of a PDF": lambda i: (f"pdftotext -f 3 -l 3 annual.pdf - | head -{i % 9 + 12}", _part("page", 3)),
    "a name with a space, no quotes": lambda i: (f"head -c {i + 5} Board update.pptx", "PK\x03\x04" + "x" * i),
    "a name with a space, escaped": lambda i: (f"head -c {i + 5} annual\\ v2.pdf", "%PDF-1.7" + "x" * i),
    "an Arabic name": lambda i: (f"head -c {i + 5} تقرير_الربع.pptx", "PK\x03\x04" + "x" * i),
    "an Arabic name in quotes": lambda i: (f"pdftotext 'تقرير الربع.pdf' - | head -{i + 5}", "\n".join(_words(i + 5))),
    "a Windows path": lambda i: (f"more +{i} \"C:\\Users\\Mona Ali\\Docs\\annual.pdf\"", _part("page", 1)),
    "a Mac path": lambda i: (f"head -c {i + 5} /Users/mona/Docs/annual.pdf", "%PDF-1.7" + "x" * i),
    "capitals": lambda i: (f"head -c {i + 5} {'ANNUAL.PDF' if i % 2 else 'annual.pdf'}", "%PDF-1.7" + "x" * i),
    "two looks in turn": lambda i: (f"pdftotext -f {3 + i % 2} -l {3 + i % 2} annual.pdf - | head -{40 + i}", _part("page", 3 + i % 2)),
    "one slide": lambda i: (f"python3 -c \"p=Presentation('Board update.pptx'); print(p.slides[2].shapes[0].text, {i})\"", f"Q3 {i}"),
}


@pytest.mark.parametrize("name", AGAIN)
def test_the_same_part_of_a_file_again_and_again_ends(agent, name):
    g, said = {}, []
    for i in range(40):
        said.append(_look(agent, g, *AGAIN[name](i)))
        if g.get("hard_wrap"):
            break
    assert g.get("hard_wrap"), f"nothing stopped it in {len(said)} looks"
    assert len(said) <= 20 and "Tools are off" in said[-1]
    assert any("changed nothing" in s for s in said[:-1]), "it was not told before its tools went off"


ONCE = {
    "200 pages of a PDF": (200, lambda i: (f"pdftotext -f {i + 1} -l {i + 1} -layout annual.pdf -", _part("page", i + 1))),
    "five pages at a time": (40, lambda i: (f"pdftotext -f {i * 5 + 1} -l {i * 5 + 5} 'تقرير الربع.pdf' -", _part("page", i + 1))),
    "slides": (40, lambda i: (f"python3 -c \"p=Presentation('Board update.pptx'); print([s.text for s in p.slides[{i}].shapes])\"", _part("slide", i))),
    "sheets": (40, lambda i: (f"python3 -c \"b=load_workbook('Model FY26.xlsx'); print(b['Unit {i}']['A1:H60'])\"", _part("sheet", i))),
    "ranges of one sheet": (60, lambda i: (f"python3 -c \"b=load_workbook('Model FY26.xlsx'); print(b['Ledger']['A{i * 50 + 1}:H{i * 50 + 50}'])\"", _part("rows", i))),
    "pages of a scan as pictures": (30, lambda i: (f"pdftoppm -r 150 -f {i + 1} -l {i + 1} -png annual.pdf /tmp/p && tesseract /tmp/p-{i + 1}.png -", _part("scan", i))),
    "paragraphs of a memo": (30, lambda i: (f"python3 -c \"d=Document('memo.docx'); print([p.text for p in d.paragraphs[{i * 20}:{i * 20 + 20}]])\"", _part("memo", i))),
    "a different word each time": (30, lambda i: (f"pdftotext annual.pdf - | grep -n -i 'unit {i}'", _part("found", i))),
    "two versions, page by page": (60, lambda i: (f"pdftotext -f {i // 2 + 1} -l {i // 2 + 1} '{'annual' if i % 2 else 'annual v2'}.pdf' -", _part("v" + str(i % 2), i // 2))),
}


@pytest.mark.parametrize("name", ONCE)
def test_reading_a_long_file_part_by_part_is_never_stopped(agent, name):
    n, step = ONCE[name]
    g = {}
    said = [(i + 1, s) for i in range(n) if (s := _look(agent, g, *step(i)))]
    assert said == [] and not g.get("hard_wrap")


def test_reading_it_once_is_work_and_reading_it_over_and_over_is_not(agent):
    g = {}
    page = lambda n: (f"pdftotext -f {n} -l {n} annual.pdf -", _part("page", n))  # noqa: E731
    assert not any(_look(agent, g, *page(n)) for n in range(1, 31))
    for i in range(40):
        _look(agent, g, *page(i % 30 + 1))
        if g.get("hard_wrap"):
            return
    raise AssertionError("30 pages read a second time, one by one, and nobody said a word")


# ---- the same in the real loop, with a real PDF, real commands and a model on this computer ------------------------------------
def _run(tmp_path, monkeypatch, cmds):
    """One turn of a model that asks for these commands one after another and answers when its tools are off."""
    fitz = pytest.importorskip("fitz")
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    root = tmp_path / "P"
    root.mkdir()
    d = fitz.open()
    for n in range(1, 61):
        d.new_page().insert_textbox((40, 40, 560, 800), _part("page", n), fontsize=9)
    d.save(root / "annual report.pdf")
    a = Agent(str(root), mode="full", emit=lambda e: None)
    asked = []

    def model(base, key, body, stream):
        if body.get("tool_choice") == "none" or not body.get("tools") or len(asked) >= len(cmds):
            return {"choices": [{"message": {"role": "assistant", "content": "Revenue is on page 3."}, "finish_reason": "stop"}], "usage": {}}, False
        asked.append(cmds[len(asked)])
        call = {"id": f"c{len(asked)}", "type": "function", "function": {"name": "bash", "arguments": json.dumps({"command": asked[-1]})}}
        return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [call]}, "finish_reason": "tool_calls"}], "usage": {}}, False
    a._post = model
    final = a.send("What does annual report.pdf say about revenue?")
    text = "\n".join(str(m.get("content") or "") for m in a.messages if m.get("role") in ("tool", "user"))
    return asked, final, text


needs_pdftotext = pytest.mark.skipif(not shutil.which("pdftotext"), reason="pdftotext is not installed")


@needs_pdftotext
def test_a_model_that_reads_one_page_for_ever_gets_to_its_answer(tmp_path, monkeypatch):
    asked, final, _ = _run(tmp_path, monkeypatch, [f"pdftotext -f 3 -l 3 'annual report.pdf' - | head -c {900 + i}" for i in range(120)])
    assert len(asked) <= 20, f"{len(asked)} looks at one page"
    assert "Revenue is on page 3." in final


@needs_pdftotext
def test_a_model_that_reads_the_whole_report_is_left_alone(tmp_path, monkeypatch):
    asked, final, text = _run(tmp_path, monkeypatch, [f"pdftotext -f {n} -l {n} 'annual report.pdf' -" for n in range(1, 61)])
    assert len(asked) == 60 and "page 60, line 3" in text
    assert not [w for w in ("Tools are off", "Not run", "changed nothing", "not run once more", "the same") if w in text], text[-1500:]
