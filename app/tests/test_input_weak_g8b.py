"""G8 with a weak model: whatever wrong call it makes on a file that is not plain text, the tool's own answer names the
right next call, says when only a part was shown, and says that nothing was read when nothing was. Every model here is
a script: it takes its next step from the last answer alone."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pytest

from meshpool_harness import docread
from meshpool_harness.agent import core
from meshpool_harness.agent import office_mcp_server as OS_
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import tools as T
from tests.test_agent import _call, _script
from tests.test_input_kinds_g8 import SEVENZ, _iwork, _tar
from tests.test_input_kinds_more_g8 import cell, f, iwa, pack, ref, table
from tests.test_text_encodings_g8 import ws  # noqa: F401 - the fixture


def _parquet(p, n=1000):
    duckdb = pytest.importorskip("duckdb")
    duckdb.sql(f"copy (select 'City ' || i as city, i as total from range(1, {n + 1}) t(i)) to '{p.as_posix()}' (format parquet)")


def _sqlite(p, n=1000):
    c = sqlite3.connect(p)
    c.execute("create table orders (city text, total integer)")
    c.executemany("insert into orders values (?, ?)", [(f"City {i}", i) for i in range(1, n + 1)])
    c.commit()
    c.close()


def _numbers(p, n=700):
    words = ["City", "Total"] + [f"City {i}" for i in range(1, n)]
    rows = [[cell(3, sid=1), cell(3, sid=2)]] + [[cell(3, sid=i + 2), cell(2, dec=str(i))] for i in range(1, n)]
    p.write_bytes(pack({"Index/Document.iwa": iwa((1, 1, f(1, ref(10))), (10, 2, f(1, "Sales") + f(2, ref(20))), *table("Orders", 20, rows, words))}))


READABLE = {"sales.parquet": _parquet, "shop.sqlite": _sqlite, "budget.numbers": lambda p: p.write_bytes(_iwork("Budget 4711")),
            "pack.tar.gz": lambda p: p.write_bytes(_tar({"notes/readme.txt": b"hi"}, "w:gz"))}
SEALED = {"pack.7z": SEVENZ, "plan.dwg": b"AC1032" + b"\0\xf0\x01" * 900}
WORD = {"sales.parquet": "City 1", "shop.sqlite": "City 1", "budget.numbers": "Budget 4711", "pack.tar.gz": "notes/readme.txt"}


def _put(d, name):
    p = d / name
    p.unlink(missing_ok=True)
    READABLE[name](p) if name in READABLE else p.write_bytes(SEALED[name])
    return p


# ---------- opened the wrong way ---------------------------------------------------------------------------------------
WRONG = {"cat": "cat '{n}'", "strings": "strings '{n}' | head -5", "python": "python3 -c \"print(open('{n}').read())\"",
         "library": "python3 -c \"import nosuchlib; nosuchlib.read('{n}')\"", "folder": "cd . && head -c 300 {n}"}


@pytest.mark.parametrize("how", WRONG)
@pytest.mark.parametrize("name", [*READABLE, *SEALED])
def test_a_command_on_such_a_file_is_answered_with_the_right_call(ws, name, how):  # noqa: F811
    _put(ws.dir, name)
    for run in (ws.bash, ws.exec_command, lambda c: ws.bash_many([c])):
        out = run(WRONG[how].format(n=name))
        said = out[out.rfind("[meshpool: "):]
        assert said.startswith("[meshpool: "), out[-300:]
        if name in SEALED:
            assert "Nothing in this file was read" in said and "do not guess" in said and "meshpool cannot read" in said
        else:                                                       # it does as told, and has the words
            assert "read_document" in said and "read_file" in said
            path = re.search(r'path "([^"]+)"', said).group(1)
            assert WORD[name] in ws.read_file(path) and WORD[name] in OS_.read_document(path)[0]


def test_an_ordinary_command_gets_no_such_line(ws):  # noqa: F811
    _put(ws.dir, "sales.parquet")
    (ws.dir / "a.txt").write_text("hello\n")
    for c in ("ls -l sales.parquet", "cat a.txt", "cp sales.parquet b.parquet", "wc -c sales.parquet", "cat missing.parquet", "false"):
        assert "[meshpool: " not in ws.bash(c), c


@pytest.mark.parametrize("name", [*READABLE, *SEALED])
def test_a_search_in_such_a_file_never_says_no_matches(ws, name):  # noqa: F811
    _put(ws.dir, name)
    out = ws.grep("City 900", name)
    assert "no matches" not in out and ("read_document" in out if name in READABLE else "do not guess" in out)


@pytest.mark.parametrize("name", [*READABLE, *SEALED])
def test_an_edit_of_such_a_file_does_not_send_the_model_in_a_circle(ws, name):  # noqa: F811
    raw = _put(ws.dir, name).read_bytes()
    for _ in range(2):
        with pytest.raises(T.ToolError) as e:
            ws.edit(name, "no such words", "x")
        assert "not a text file" in str(e.value) and "new file" in str(e.value) and "before editing" not in str(e.value)
        ws.read_file(name)
    assert (ws.dir / name).read_bytes() == raw


@pytest.mark.parametrize("name", [*READABLE, *SEALED])
def test_text_written_over_such_a_file_is_said_and_the_original_is_kept(ws, name):  # noqa: F811
    for change in (lambda: ws.write_file(name, "city,total\nGiza,1\n"),
                   lambda: ws.apply_patch(f"*** Begin Patch\n*** Add File: {name}\n+city,total\n*** End Patch")):
        p = _put(ws.dir, name)
        raw = p.read_bytes()
        said = change()
        kept = Path(re.search(r"The original is kept at (.+?)\. ", said).group(1))
        assert kept.read_bytes() == raw and "cannot be opened" in said
        assert "The original" not in ws.write_file(name, "city\n")           # text over text is an ordinary write
    if name == "sales.parquet":                                              # words stored plainly: the edit matches
        p = _put(ws.dir, name)
        raw = p.read_bytes()
        p.write_bytes(raw.replace(b"City 1000", b"Lone Word", 1))
        hit = "Lone Word" if p.read_bytes().count(b"Lone Word") == 1 else None
        if hit:
            ws.seen.clear()
            assert "The original is kept at" in ws.edit(name, hit, "Lone Words")


# ---------- a part taken for the whole -----------------------------------------------------------------------------------
@pytest.mark.parametrize("name,make", [("sales.parquet", _parquet), ("shop.sqlite", _sqlite)])
def test_a_long_table_says_at_the_top_that_it_is_a_part_and_gives_the_totals_of_all(ws, name, make):  # noqa: F811
    make(ws.dir / name)
    for out in (ws.read_file(name), OS_.read_document(str(ws.dir / name))[0]):
        top = out.split("| City 1 ")[0]
        assert re.search(r"Rows 1 to \d+ of 1,000 are shown", top), top
        assert "sum 500500" in top and "highest 1000" in top and "average 500.5" in top      # so "the total is" is right anyway
        a, b = re.search(r'pages "(\d+)-(\d+)"', top).groups()
        assert f"start {a} and end {b}" in top
        for more in (ws.read_file(name, int(a), int(b)), OS_.read_document(str(ws.dir / name), pages=f"{a}-{b}")[0]):
            assert f"| City {a} |" in more and "| City 1 |" not in more
    assert "1,000 rows" in ws.read_file(name, 5000, 6000) and "| City 1 |" not in ws.read_file(name, 5000, 6000)
    assert "Rows 1 to" not in _short(ws, name, make)


def _short(ws, name, make):  # noqa: F811
    (ws.dir / name).unlink()
    make(ws.dir / name, 3)
    return ws.read_file(name)


def test_the_rest_of_a_long_numbers_table_can_be_read(ws):  # noqa: F811
    _numbers(ws.dir / "budget.numbers")
    out = ws.read_file("budget.numbers")
    a, b = re.search(r"start (\d+) and end (\d+)", out[:1500]).groups()
    assert "Rows 1 to 300 of 700 are shown" in out[:1500]
    more = OS_.read_document(str(ws.dir / "budget.numbers"), pages=f"{a}-{b}")[0]
    assert f"| City {int(a) - 1} |" in more and "| City 1 |" not in more and "| City | Total |" in more


# ---------- nothing was read, and the model goes on ----------------------------------------------------------------------
@pytest.mark.parametrize("name", SEALED)
def test_what_cannot_be_read_says_so_to_the_model_and_plainly_to_the_person(ws, name):  # noqa: F811
    p = _put(ws.dir, name)
    for out in (ws.read_file(name), OS_.read_document(str(p))[0]):
        assert "Nothing in this file was read" in out and "do not guess" in out
    assert "guess" not in str(docread.extract(p))                   # the words the app shows a person


def test_a_binary_file_of_no_known_kind_says_the_same(ws):  # noqa: F811
    (ws.dir / "thing.xyz").write_bytes(b"\0\x01\x02Secret\xff\xfe\x80" * 200)
    with pytest.raises(T.ToolError, match="do not guess"):
        ws.read_file("thing.xyz")


def test_a_scripted_model_that_starts_wrong_ends_with_the_right_figure(tmp_path, monkeypatch):
    """The whole agent: a command on the raw file, then the call the answer names, then the figure from the top line."""
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    d = tmp_path / "p"
    d.mkdir()
    _parquet(d / "sales.parquet")
    a = Agent(str(d), approve=lambda *x: ("yes", ""), mode="auto")
    _script(a, [_call("bash", {"command": "cat sales.parquet"}), None, None])
    post = a._post

    def model(base, key, body, stream):
        tools = [m["content"] for m in body["messages"] if m["role"] == "tool"]
        if len(tools) == 1:
            path = re.search(r'path "([^"]+)"', tools[-1]).group(1)
            msg = _call("read_file", {"path": path}, "c2")
        elif len(tools) == 2:
            msg = {"role": "assistant", "content": "The total is " + re.search(r"total: sum (\d+)", tools[-1]).group(1) + "."}
        else:
            return post(base, key, body, stream)
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}, False
    a._post = model
    assert "The total is 500500." in a.send("What is the total of sales.parquet?")


# ---------- an old file written back half -----------------------------------------------------------------------------------
OLD_TEXT = "Prénom;Ville\n" + "".join(f"Hélène {i};Orléans\n" for i in range(40))


@pytest.mark.parametrize("name", ["w.csv", "w.txt", "w.json"])
def test_half_of_an_old_file_or_lost_letters_are_said(ws, name):  # noqa: F811
    p = ws.dir / name

    def write(new):
        p.write_bytes(OLD_TEXT.encode("cp1252"))
        ws.read_file(name)
        return ws.write_file(name, new)
    half = "".join(OLD_TEXT.splitlines(True)[:20])
    said = write(half)
    assert "had 41 lines and has 20 now" in said and "write all of it" in said
    for lost in ("?", "\ufffd"):
        said = write(OLD_TEXT.replace("é", lost).replace("è", lost))
        assert "Hélène" in said and "lost" in said and "write it again" in said
    assert "lines and has" not in write(OLD_TEXT + "x;y\n") and "lost" not in write(OLD_TEXT + "Où?;y\n")


@pytest.mark.parametrize("enc", ["cp1252", "utf-16"])
def test_a_search_finds_the_words_of_an_old_file(ws, enc):  # noqa: F811
    (ws.dir / "n.txt").write_bytes("Nom: x\nPrénom: Hélène\n".encode(enc))
    assert "Hélène" in ws.grep("Hélène", "n.txt") and "n.txt" in ws.grep("Prénom", ".", output_mode="files_with_matches")
    assert ws.grep("Zoë", "n.txt") == "no matches"


def test_the_last_line_of_a_result_that_is_cut_keeps_the_hint(ws):  # noqa: F811
    _parquet(ws.dir / "big.parquet", 60_000)
    assert "[meshpool: " in ws.bash("cat big.parquet") and "[meshpool: " in ws.exec_command("cat big.parquet", max_output_tokens=500)
