"""After a turn on a finance file: each change in the words of the file, what else moved because of it, and one of them put
back while later replies and the person's own edits stay. An operating model and a covenant table, in English, French and
Arabic. Invented companies; files are compared by their parts, not by what a reply says."""
from __future__ import annotations

import openpyxl
import pytest
from docx import Document

from meshpool_harness import review_edits as RE
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.checkpoints import Checkpoints
from tests import exact_book, test_exact_word_covenants as cov
from tests.exact_parts import differs, parts

_BUILT: dict = {}


class Chat:
    def __init__(self, tmp, monkeypatch):
        self.d = tmp / "Deal"
        self.d.mkdir()
        monkeypatch.setenv("MESHPOOL_PROJECT", str(self.d))
        monkeypatch.setattr(O._CALL, "asked", None, raising=False)
        self.cp = Checkpoints(str(self.d), tmp / "store", mode="journal", shared=tmp / "shared")

    def turn(self, name, *ops) -> int:
        self.cp.begin_turn("a reply")
        with self.cp.tool("edit_office_file", {"path": name}):
            msg, err = O.edit_office_file(name, [dict(o) for o in ops])
            assert not err, msg
        self.cp.end_turn()
        return self.cp.turns()[-1]["n"]

    def file(self, n) -> dict:
        (f,) = RE.review(self.cp, n)["files"]
        return f


@pytest.fixture()
def chat(tmp_path, monkeypatch):
    return Chat(tmp_path, monkeypatch)


@pytest.fixture(params=["en", "fr", "ar"])
def model(request, chat):
    if request.param not in _BUILT:
        w = exact_book.build(chat.d / "Model.xlsx", request.param)
        _BUILT[request.param] = w, (chat.d / "Model.xlsx").read_bytes()
    w, data = _BUILT[request.param]
    (chat.d / "Model.xlsx").write_bytes(data)
    return chat, w, chat.d / "Model.xlsx"


def test_an_input_reads_as_its_row_and_what_moved_is_named(model):
    chat, w, _p = model
    n = chat.turn("Model.xlsx", {"op": "set_cell", "sheet": w["inputs"], "cell": "B3", "value": 0.025})
    f = chat.file(n)
    (c,) = f["changes"]
    assert c["name"] == w["rent"] and c["shown"] == ["3.0%", "2.5%"] and c["where"]["ref"] == "B3", c
    moved = {m["name"]: m for m in f["moved"]}
    comma = "\u060c " if w is exact_book.WORDS["ar"] else ", "
    ebitda = moved[f"{w['ebitda']}{comma}M40"]
    assert ebitda["before"] != ebitda["after"] and ebitda["more"] == 38 and ebitda["because"] == [c["id"]] and ebitda["sheet"] == w["model"], ebitda
    assert f["moved"][0]["name"].startswith("Net debt / EBITDA") and f["moved"][0]["before"].endswith("x"), f["moved"]    # the end of the model first
    assert f"Tax memo{comma}{w['total']}" not in moved and "Tax memo" not in moved


def test_two_inputs_one_put_back_and_the_results_follow(model):
    chat, w, p = model
    was = exact_book.shown(p)
    n = chat.turn("Model.xlsx", {"op": "set_cell", "sheet": w["inputs"], "cell": "B3", "value": 0.025},
                  {"op": "set_cell", "sheet": w["inputs"], "cell": "B6", "value": 13000000})
    f = chat.file(n)
    rent, debt, look = f["changes"]                                          # the column was made wide enough for the new figure
    assert look["where"]["type"] == "look" and debt["shown"] == ["12,500,000", "13,000,000"] and debt["name"] == w["debt"]
    only = {m["name"].partition("\u060c")[0].partition(",")[0]: m["because"] for m in f["moved"]}
    assert only[w["ebitda"]] == [rent["id"]] and only["Net debt / EBITDA"] == [rent["id"], debt["id"]]
    r = RE.put_back(chat.cp, n, "Model.xlsx", rent["id"])
    assert r["put_back"] == ["Model.xlsx"] and not r["kept"], r
    assert {m["after"] for m in chat.file(n)["moved"]} == {""}                 # its results are being worked out: none is made up
    RE.fill_values(chat.cp, n, ["Model.xlsx"])
    now = exact_book.shown(p)
    key = (w["model"], "E9")
    assert now[key] == pytest.approx(was[key]) and now[(w["model"], "E10")] == pytest.approx(13000000 / (was[key] * 12))
    assert len(now) == len(was)                                              # every result is there again
    f = chat.file(n)
    assert [c["state"] for c in f["changes"]] == ["put_back", "kept", "kept"]
    assert all(m["name"].startswith("Net debt / EBITDA") for m in f["moved"]) and len(f["moved"]) == 1     # only what the debt moves
    assert f["moved"][0]["after"] == f"{now[(w['model'], f['moved'][0]['ref'])]:.2f}x"


def test_a_put_back_leaves_a_later_reply_and_the_persons_own_edit(model):
    chat, w, p = model
    before = parts(p)
    one = chat.turn("Model.xlsx", {"op": "set_cell", "sheet": w["inputs"], "cell": "B3", "value": 0.025})
    two = chat.turn("Model.xlsx", {"op": "set_cell", "sheet": w["inputs"], "cell": "B5", "value": 0.4})
    wb = openpyxl.load_workbook(p)                                          # by hand: another program writes the whole file anew
    wb[w["inputs"]]["B4"], wb[w["inputs"]]["D9"] = 0.91, "Checked with the bank"
    wb.save(p)
    (c,) = chat.file(one)["changes"]
    r = RE.put_back(chat.cp, one, "Model.xlsx", c["id"])
    assert r["put_back"] == ["Model.xlsx"], r
    a = openpyxl.load_workbook(p)[w["inputs"]]
    assert [a[x].value for x in ("B3", "B4", "B5", "D9")] == [0.03, 0.91, 0.4, "Checked with the bank"]
    (d,) = chat.file(two)["changes"]
    assert d["name"] == w["cost"] and d["shown"] == ["42.0%", "40.0%"] and d["state"] == "kept"
    assert before.keys() - parts(p).keys() <= {n for n in before if "calcChain" in n or "threaded" in n or "sharedStrings" in n or "comment" in n
                                               or "vml" in n or "printer" in n}


def test_putting_everything_back_is_the_file_byte_for_byte(model):
    chat, w, p = model
    was = p.read_bytes()
    n = chat.turn("Model.xlsx", {"op": "set_cell", "sheet": w["inputs"], "cell": "B3", "value": 0.025},
                  {"op": "insert_rows", "sheet": w["model"], "row": 7, "values": [["Unit C", None, None, None, 5000]]})
    assert p.read_bytes() != was
    RE.put_back(chat.cp, n)
    assert p.read_bytes() == was


def test_a_spot_the_person_wrote_in_since_is_kept_and_named(model):
    chat, w, p = model
    n = chat.turn("Model.xlsx", {"op": "set_cell", "sheet": w["inputs"], "cell": "B3", "value": 0.025})
    wb = openpyxl.load_workbook(p)
    wb[w["inputs"]]["B3"] = 0.02
    wb.save(p)
    was = p.read_bytes()
    r = RE.put_back(chat.cp, n, "Model.xlsx", chat.file(n)["changes"][0]["id"])
    assert r["kept"] == ["Model.xlsx"] and r["why"] == {"Model.xlsx": "edited"} and p.read_bytes() == was


@pytest.mark.parametrize("lang", ["en", "fr", "ar"])
def test_a_limit_in_a_covenant_table_and_only_it_goes_back(chat, lang):
    name, lev, rule, old, new, head, limit, *_ = cov.WORDS[lang]
    p = chat.d / "Facility.docx"
    cov.agreement(p, lang)
    was = p.read_bytes()
    n = chat.turn("Facility.docx", {"op": "set_table_cell", "table": 1, "row": 2, "column": 2, "text": new},
                  {"op": "set_table_cell", "table": 1, "row": 3, "column": 2, "text": "2.10x"})
    a, b = chat.file(n)["changes"]
    assert a["name"] == lev + ("\u060c " if lang == "ar" else ", ") + limit and (a["before"], a["after"]) == (old, new), a
    d = Document(p)
    d.add_paragraph("My own note.")
    d.save(p)
    RE.put_back(chat.cp, n, "Facility.docx", a["id"])
    d = Document(p)
    assert d.tables[0].cell(1, 1).text == old and d.tables[0].cell(2, 1).text == "2.10x" and d.paragraphs[-1].text == "My own note."
    RE.put_back(chat.cp, n, "Facility.docx", b["id"])
    assert differs(was, p) - {"docProps/core.xml", "docProps/app.xml"} <= {"word/document.xml"}, name + rule + head
