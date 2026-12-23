"""REVIEWEDITS: what the agent changed, in the words of the file, and putting back one change, one file or all of them.

Today the app knows which files a reply changed and can undo the whole reply with the conversation, nothing smaller, and
an Office file is "Binary file modified". These tests describe the part behind the review view.

    meshpool_harness/review_edits.py
      review(cp, turn=None) -> {"files": [...]}        turn None: everything this chat changed, first state to last
        file:   {"path", "kind": document|workbook|deck|text|other, "status": added|modified|deleted,
                 "changes": [...], "more": changes not listed}
        change: {"id": stays the same while other changes are put back, "where": {...}, "before", "after",
                 "state": "kept" | "put_back"}
        where:  {"type": "paragraph", "n"} | {"type": "table", ...} | {"type": "cell", "sheet", "ref"} | {"type": "sheet",
                 "sheet"} | {"type": "slide", "n"} | {"type": "lines", "from", "to"} | {"type": "look"}
                 (facts, not sentences: the page writes the words in the person's language)
      put_back(cp, turn, path=None, change=None) -> {"put_back": [paths], "kept": [paths], "notes": [sentences]}
        change given: that change only; path given: that file; neither: every file of the reply. The conversation stays.
        It works on the file as it is NOW: a person's own later edits stay, and a spot they edited themselves is kept
        and named, never overwritten. A copy is kept first, as Undo does.

`cp` is the chat's Checkpoints (checkpoints.py): the before and after of every file is already there."""
from __future__ import annotations

import importlib
import time
from pathlib import Path

import pytest
import review_support as R

from meshpool_harness.checkpoints import Checkpoints

FILES = {"docx": "Proposal.docx", "xlsx": "Budget.xlsx", "pptx": "Pitch.pptx", "py": "shop.py"}
KIND = {"docx": "document", "xlsx": "workbook", "pptx": "deck", "py": "text"}
READ = {"docx": R.doc_text, "xlsx": R.cells, "pptx": R.slides, "py": lambda p: p.read_text()}


def RE():
    try:
        return importlib.import_module("meshpool_harness.review_edits")
    except ModuleNotFoundError:
        pytest.fail("meshpool cannot show or put back a single change: there is no meshpool_harness/review_edits.py")


class Chat:
    """A project folder with its checkpoints, as a chat of meshpool's own agent keeps them."""

    def __init__(self, tmp: Path):
        self.d = tmp / "Shop"
        self.d.mkdir()
        self.cp = Checkpoints(str(self.d), tmp / "store", mode="journal", shared=tmp / "shared")

    def turn(self, edit) -> int:
        self.cp.begin_turn("a reply")
        with self.cp.tool("shell", {"command": ["edit"]}):
            edit()
        self.cp.end_turn()
        return self.cp.turns()[-1]["n"]

    def file(self, n, name) -> dict:
        fs = {f["path"]: f for f in RE().review(self.cp, n)["files"]}
        assert name in fs, sorted(fs)
        return fs[name]


@pytest.fixture()
def chat(tmp_path):
    c = Chat(tmp_path)
    R.make_files(c.d)
    return c


def _pairs(f) -> list:
    return [(str(c["before"] or ""), str(c["after"] or "")) for c in f["changes"]]


# ---- seeing it ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ext,where,before,after", [
    ("docx", [("paragraph", "n", 2), ("paragraph", "n", 4)], ["The price is 100 pounds a month.", "Payment is due in 30 days."],
     ["The price is 120 pounds a month.", "Payment is due in 14 days."]),
    ("xlsx", [("cell", "ref", "B2"), ("cell", "ref", "B3")], ["10", "20"], ["11", "22"]),
    ("pptx", [("slide", "n", 2), ("slide", "n", 3)], ["Rent is 4,000 a month", "Next steps"], ["Rent is 5,000 a month", "What happens next"]),
    ("py", [("lines", "from", 2), ("lines", "from", 25)], ["    return n * 10", "    return price(n) + tax(n)"],
     ["    return n * 12", "    return price(n) + tax(price(n))"]),
])
def test_each_change_is_shown_in_the_words_of_the_file(chat, ext, where, before, after):
    n = chat.turn(lambda: R.edit_files(chat.d))
    f = chat.file(n, FILES[ext])
    assert (f["kind"], f["status"]) == (KIND[ext], "modified")
    assert [(c["where"]["type"], k, c["where"][k]) for c, (_, k, _v) in zip(f["changes"], where)] == where, f["changes"]
    assert _pairs(f) == list(zip(before, after))
    assert all(c["state"] == "kept" for c in f["changes"]) and len({c["id"] for c in f["changes"]}) == 2
    if ext == "xlsx":
        assert {c["where"]["sheet"] for c in f["changes"]} == {"Prices"}


def test_a_new_file_and_a_deleted_file_are_listed_as_such(chat):
    def edit():
        R.edit_files(chat.d, ("new",))
        (chat.d / "letter.txt").unlink()
    n = chat.turn(edit)
    assert chat.file(n, "Summary.md")["status"] == "added"
    assert chat.file(n, "letter.txt")["status"] == "deleted"
    r = RE().put_back(chat.cp, n)
    assert sorted(r["put_back"]) == ["Summary.md", "letter.txt"] and not r["kept"]
    assert not (chat.d / "Summary.md").exists() and (chat.d / "letter.txt").read_text().startswith("Dear Sara")


def test_the_whole_chat_shows_first_state_to_last(chat):
    chat.turn(lambda: (chat.d / "letter.txt").write_text("Dear Sara,\nSee you on Tuesday.\nBest,\nOmar\n"))
    chat.turn(lambda: (chat.d / "letter.txt").write_text("Dear Sara,\nSee you on Friday.\nBest,\nOmar\n"))
    assert _pairs(chat.file(None, "letter.txt")) == [("See you on Monday.", "See you on Friday.")]


def test_looking_changes_nothing_on_disk(chat):
    n = chat.turn(lambda: R.edit_files(chat.d))
    was = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in chat.d.iterdir()}
    RE().review(chat.cp, n)
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in chat.d.iterdir()} == was


# ---- putting it back -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("ext", list(FILES))
def test_one_change_goes_back_and_the_other_stays(chat, ext, which):
    p, read = chat.d / FILES[ext], READ[ext]
    old = read(p)
    n = chat.turn(lambda: R.edit_files(chat.d))
    new, others = read(p), {q.name: q.read_bytes() for q in chat.d.iterdir() if q != p}
    whole = R.parts(p) if ext != "py" else {}
    ch = chat.file(n, FILES[ext])["changes"][which]
    r = RE().put_back(chat.cp, n, FILES[ext], ch["id"])
    assert r["put_back"] == [FILES[ext]] and not r["kept"], r
    got = read(p)
    if ext == "xlsx":
        assert got == {**new, "B2 B3".split()[which]: old["B2 B3".split()[which]]}
    elif ext == "py":
        a, b, c = old.splitlines(), new.splitlines(), got.splitlines()
        at = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        assert [c[i] for i in at] == [a[i] if k == which else b[i] for k, i in enumerate(at)] and len(c) == len(b)
    else:
        at = [i for i, (x, y) in enumerate(zip(old, new)) if x != y]
        assert got == [old[i] if i == at[which] else x for i, x in enumerate(new)]
    assert {q.name: q.read_bytes() for q in chat.d.iterdir() if q != p} == others       # the other files are not touched
    # nothing else in the file is rewritten: the parts of an Office file the change is not in stay byte for byte
    if whole:
        now = R.parts(p)
        assert set(now) == set(whole)
        moved = {k for k in now if now[k] != whole[k] and not k.startswith("docProps/")}
        allowed = {"docx": 1, "xlsx": 3, "pptx": 1}[ext]             # a cell: its sheet, shared strings, calculation chain
        assert 1 <= len(moved) <= allowed, moved
    states = [c["state"] for c in chat.file(n, FILES[ext])["changes"]]
    assert states == ["put_back" if i == which else "kept" for i in range(2)]             # still listed, with the same two rows


@pytest.mark.parametrize("ext", list(FILES))
def test_changes_put_back_one_after_the_other_give_the_old_content(chat, ext):
    old = READ[ext](chat.d / FILES[ext])
    n = chat.turn(lambda: R.edit_files(chat.d))
    ids = [c["id"] for c in chat.file(n, FILES[ext])["changes"]]
    for i in reversed(ids):                                         # ids taken once, used in any order
        assert not RE().put_back(chat.cp, n, FILES[ext], i)["kept"]
    assert READ[ext](chat.d / FILES[ext]) == old


def test_one_file_or_all_files_go_back_exactly(chat):
    was = {p.name: p.read_bytes() for p in chat.d.iterdir()}
    n = chat.turn(lambda: R.edit_files(chat.d))
    r = RE().put_back(chat.cp, n, "Budget.xlsx")
    assert r["put_back"] == ["Budget.xlsx"] and (chat.d / "Budget.xlsx").read_bytes() == was["Budget.xlsx"]
    assert R.doc_text(chat.d / "Proposal.docx")[1] == "The price is 120 pounds a month."
    r = RE().put_back(chat.cp, n)
    assert not r["kept"] and {p.name: p.read_bytes() for p in chat.d.iterdir()} == was


def _docx(p, fn):
    import docx
    d = docx.Document(p)
    fn(d)
    d.save(p)


def _xlsx(p, fn):
    import openpyxl
    w = openpyxl.load_workbook(p)
    fn(w)
    w.save(p)


def _pptx(p, fn):
    from pptx import Presentation
    d = Presentation(p)
    fn(d)
    d.save(p)


def _add_slide(d):
    s = d.slides.add_slide(d.slide_layouts[1])
    s.shapes.title.text, s.placeholders[1].text = "Risks", "The rent may rise"


def _drop_slide(d):
    ids = d.slides._sldIdLst
    d.part.drop_rel(ids[1].rId)
    ids.remove(ids[1])


SHAPES = {   # one change of each sort a person can recognise: what is done, what must be readable in the change
    "a paragraph added": ("docx", lambda d: d.paragraphs[2].insert_paragraph_before("We pay the delivery."), "We pay the delivery."),
    "a paragraph removed": ("docx", lambda d: d.paragraphs[2]._p.getparent().remove(d.paragraphs[2]._p), "Delivery takes six weeks."),
    "a table added": ("docx", lambda d: setattr(d.add_table(1, 2).cell(0, 0), "text", "Setup fee"), "Setup fee"),
    "a cell filled": ("xlsx", lambda w: w["Prices"].__setitem__("C2", "per stem"), "per stem"),
    "a cell emptied": ("xlsx", lambda w: w["Prices"].__setitem__("A4", None), "Lilies"),
    "a formula changed": ("xlsx", lambda w: w["Prices"].__setitem__("B5", "=SUM(B2:B3)"), "=SUM(B2:B4)"),
    "a sheet added": ("xlsx", lambda w: w.create_sheet("Costs").__setitem__("A1", "Rent"), "Costs"),
    "a slide added": ("pptx", _add_slide, "Risks"),
    "a slide removed": ("pptx", _drop_slide, "Rent is 4,000 a month"),
}


@pytest.mark.parametrize("name", list(SHAPES))
def test_additions_and_removals_are_shown_and_go_back(chat, name):
    ext, fn, words = SHAPES[name]
    p = chat.d / FILES[ext]
    old = READ[ext](p)
    import openpyxl
    sheets = openpyxl.load_workbook(p).sheetnames if ext == "xlsx" else None
    n = chat.turn(lambda: {"docx": _docx, "xlsx": _xlsx, "pptx": _pptx}[ext](p, fn))
    f = chat.file(n, FILES[ext])
    assert words in repr(f["changes"]), f["changes"]
    assert len(f["changes"]) == 1, "one edit is one change: " + repr(f["changes"])
    r = RE().put_back(chat.cp, n, FILES[ext], f["changes"][0]["id"])
    assert not r["kept"], r
    assert READ[ext](p) == old
    if sheets:
        assert openpyxl.load_workbook(p).sheetnames == sheets


def test_a_paragraph_goes_back_with_its_bold_words(chat):
    import docx
    p = chat.d / "Proposal.docx"
    d = docx.Document(p)
    para = d.add_paragraph("We answer within ")
    para.add_run("two days").bold = True
    d.save(p)

    def runs():
        return [(r.text, bool(r.bold)) for r in docx.Document(p).paragraphs[4].runs]
    old = runs()

    def edit(x):
        for r in x.paragraphs[4].runs[1:]:
            r._r.getparent().remove(r._r)
        x.paragraphs[4].runs[0].text = "We answer the same day"
    n = chat.turn(lambda: _docx(p, edit))
    ch = chat.file(n, "Proposal.docx")["changes"]
    assert [(c["before"], c["after"]) for c in ch] == [("We answer within two days", "We answer the same day")]
    RE().put_back(chat.cp, n, "Proposal.docx", ch[0]["id"])
    assert runs() == old


def test_a_change_of_looks_only_is_not_shown_as_no_change(chat):
    from openpyxl.styles import Font
    n = chat.turn(lambda: (_xlsx(chat.d / "Budget.xlsx", lambda w: setattr(w["Prices"]["A1"], "font", Font(bold=True))),
                           _docx(chat.d / "Proposal.docx", lambda d: setattr(d.paragraphs[1].runs[0], "bold", True))))
    for name in ("Budget.xlsx", "Proposal.docx"):
        assert [c["where"]["type"] for c in chat.file(n, name)["changes"]] == ["look"], name


def test_a_picture_or_a_damaged_document_is_listed_and_goes_back_whole(chat):
    (chat.d / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\0old")
    (chat.d / "Old.docx").write_bytes(b"not really a \0 document")
    n = chat.turn(lambda: ((chat.d / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\0new"),
                           (chat.d / "Old.docx").write_bytes(b"still \0 not one")))
    for name in ("logo.png", "Old.docx"):
        assert chat.file(n, name)["changes"] == [], name
    assert not RE().put_back(chat.cp, n)["kept"]
    assert (chat.d / "logo.png").read_bytes().endswith(b"old") and (chat.d / "Old.docx").read_bytes().startswith(b"not")


# ---- the person's own work is safe -----------------------------------------------------------------------------------------
def test_own_later_edits_elsewhere_in_the_file_stay(chat):
    n = chat.turn(lambda: R.edit_files(chat.d))
    _docx(chat.d / "Proposal.docx", lambda d: d.add_paragraph("My own line."))
    _xlsx(chat.d / "Budget.xlsx", lambda w: w["Prices"].__setitem__("C5", "checked by me"))
    _pptx(chat.d / "Pitch.pptx", lambda d: setattr(d.slides[0].shapes.title, "text", "My plan"))
    (chat.d / "shop.py").write_text("# mine\n" + (chat.d / "shop.py").read_text())
    for name in FILES.values():
        r = RE().put_back(chat.cp, n, name, chat.file(n, name)["changes"][0]["id"])
        assert r["put_back"] == [name], r
    assert R.doc_text(chat.d / "Proposal.docx") == [R.PARAS[0], R.PARAS[1], R.PARAS[2], "Payment is due in 14 days.", "My own line."]
    c = R.cells(chat.d / "Budget.xlsx")
    assert (c["B2"], c["B3"], c["C5"]) == (10, 22, "checked by me")
    assert [s[0] for s in R.slides(chat.d / "Pitch.pptx")] == ["My plan", "Costs", "What happens next"]
    assert R.slides(chat.d / "Pitch.pptx")[1][1] == "Rent is 4,000 a month"
    assert (chat.d / "shop.py").read_text().startswith("# mine\ndef price(n):\n    return n * 10\n")


def test_a_spot_the_person_edited_themselves_is_never_overwritten(chat):
    n = chat.turn(lambda: R.edit_files(chat.d))
    ids = {name: chat.file(n, name)["changes"][0]["id"] for name in FILES.values()}
    _docx(chat.d / "Proposal.docx", lambda d: setattr(d.paragraphs[1].runs[0], "text", "The price is 95 pounds a month."))
    _xlsx(chat.d / "Budget.xlsx", lambda w: w["Prices"].__setitem__("B2", 9))
    _pptx(chat.d / "Pitch.pptx", lambda d: setattr(d.slides[1].placeholders[1], "text", "Rent is 4,500 a month"))
    p = chat.d / "shop.py"
    p.write_text(p.read_text().replace("n * 12", "n * 11"))
    was = {name: (chat.d / name).read_bytes() for name in FILES.values()}
    for name in FILES.values():
        r = RE().put_back(chat.cp, n, name, ids[name])
        assert r["kept"] == [name] and not r["put_back"] and r["notes"], (name, r)
        assert (chat.d / name).read_bytes() == was[name], name


def test_put_back_all_keeps_a_file_the_person_edited_since_and_says_so(chat):
    n = chat.turn(lambda: R.edit_files(chat.d))
    _docx(chat.d / "Proposal.docx", lambda d: d.add_paragraph("My own line."))
    r = RE().put_back(chat.cp, n)
    text = R.doc_text(chat.d / "Proposal.docx")
    assert "My own line." in text                                             # theirs stays either way
    assert ("Proposal.docx" in r["put_back"] and R.PARAS[1] in text) or ("Proposal.docx" in r["kept"] and r["notes"])
    assert R.cells(chat.d / "Budget.xlsx")["B2"] == 10


def test_an_earlier_reply_can_be_put_back_after_a_later_one(chat):
    a = chat.turn(lambda: _docx(chat.d / "Proposal.docx", lambda d: setattr(d.paragraphs[1].runs[0], "text", "The price is 120.")))
    chat.turn(lambda: _docx(chat.d / "Proposal.docx", lambda d: setattr(d.paragraphs[2].runs[0], "text", "Delivery takes two weeks.")))
    ch = chat.file(a, "Proposal.docx")["changes"]
    assert [c["after"] for c in ch] == ["The price is 120."]
    assert not RE().put_back(chat.cp, a, "Proposal.docx", ch[0]["id"])["kept"]
    assert R.doc_text(chat.d / "Proposal.docx") == [R.PARAS[0], R.PARAS[1], "Delivery takes two weeks.", R.PARAS[3]]


def test_undo_of_the_reply_still_works_after_a_change_was_put_back(chat):
    was = {p.name: p.read_bytes() for p in chat.d.iterdir()}
    n = chat.turn(lambda: R.edit_files(chat.d))
    RE().put_back(chat.cp, n, "Proposal.docx", chat.file(n, "Proposal.docx")["changes"][0]["id"])
    assert chat.cp.revert_to_before(n, dry=True)["kept"] == []             # meshpool's own write is not "changed after"
    chat.cp.revert_to_before(n)
    assert {p.name: p.read_bytes() for p in chat.d.iterdir()} == was


def test_what_was_put_back_is_remembered_after_a_restart(chat, tmp_path):
    n = chat.turn(lambda: R.edit_files(chat.d))
    RE().put_back(chat.cp, n, "Budget.xlsx", chat.file(n, "Budget.xlsx")["changes"][1]["id"])
    chat.cp = Checkpoints(str(chat.d), tmp_path / "store", mode="journal", shared=tmp_path / "shared")
    assert [c["state"] for c in chat.file(n, "Budget.xlsx")["changes"]] == ["kept", "put_back"]


# ---- other people's files ---------------------------------------------------------------------------------------------------
def test_arabic_words_are_shown_and_go_back(chat):
    import docx
    p = chat.d / "عرض السعر.docx"
    d = docx.Document()
    d.add_paragraph("السعر مئة جنيه في الشهر")
    d.save(p)
    n = chat.turn(lambda: _docx(p, lambda x: setattr(x.paragraphs[0].runs[0], "text", "السعر مئة وعشرون جنيها في الشهر")))
    ch = chat.file(n, p.name)["changes"]
    assert [(c["before"], c["after"]) for c in ch] == [("السعر مئة جنيه في الشهر", "السعر مئة وعشرون جنيها في الشهر")]
    RE().put_back(chat.cp, n, p.name, ch[0]["id"])
    assert R.doc_text(p) == ["السعر مئة جنيه في الشهر"]


def test_a_workbook_with_thousands_of_changed_cells_stays_readable(chat):
    import openpyxl
    p = chat.d / "Stock.xlsx"
    wb = openpyxl.Workbook()
    for i in range(3000):
        wb.active.append([f"item {i}", i])
    wb.save(p)

    def edit(w):
        for i in range(3000):
            w.active.cell(i + 1, 2).value = i * 2 + 1
    n = chat.turn(lambda: _xlsx(p, edit))
    t = time.time()
    f = chat.file(n, "Stock.xlsx")
    assert time.time() - t < 15
    assert 1 <= len(f["changes"]) <= 300 and len(f["changes"]) + f["more"] == 3000       # the rest is counted, not dropped
