"""A new deck in a chat is written with deck.py alone. Nothing of the slide library, the house template or the icon sets may
reach it: no file of theirs is opened while it is made, and no word, picture or mark of theirs is in the file."""
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
OURS = ("engines/forge/data", "engines/office_kits/deck/house", "engines/icons", "slide-library")
MARKS = re.compile(r"think-?cell|noun ?project|lorem ipsum|x{4,}|ing_shapes_diagrams|house_neutral", re.I)

# The words the parts write by themselves: headings, periods of a plan, the reference to a page.
KIT = {"Situation", "Approach", "Result", "When", "Date", "What", "Action", "Task", "Who", "Owner", "Score", "Weight", "Workstream", "Stream", "Criterion", "Option", "Total",
       "Jan", "Feb", "Mar", "Apr", "May", "Jun", "January", "February", "March", "April", "June"}
KIT_TEXT = re.compile(r"(page|صفحة) \d+|[-+=x/\u2212\u2013\u00d7\u00f7]|\d+( ?%)?|\d+\.\d+|Weight \d+ ?%")

SCRIPT = '''
import json, sys
seen = []
sys.addaudithook(lambda what, args: seen.append(str(args[0])) if what in ("open", "sqlite3.connect") and args else None)
sys.path.insert(0, sys.argv[1])
from deck import Deck, Page
d = Deck(colors={"main": "1F6F68", "dark": "183A37"}, font="Calibri", rtl=%(rtl)s)
p = d.page("Leeds loses money", source="June accounts")
a, b = p.body.cols(2, 1)
p.bars(a, ["2023", "2024"], {"Result": [4.0, 9.0]}, title="Loss, EUR million")
p.bullets(b, "Rent rose twice", "Orders moved to Hull", head="Why")
p = d.page("Hull takes the work in three steps", source="Operations")
p.steps(p.body, ("May", "Move the stock"), ("June", "Move the people"), ("July", "Hand back the keys"))
p = d.page("Closing costs less than staying", source="June accounts")
p.table(p.body, [["", "Close", "Stay"], ["Cost", "4", "9"], ["Jobs moved", "12", "0"]])
p = d.page("The offer leaves enough for the owners", source="Letter of 4 November")
top, low = p.body.rows(1, 2)
p.numbers(top, ("EUR 176m", "Offer", "letter"), "-", ("EUR 41m", "Net debt", "October"), "=", ("EUR 135m", "Left", "for the owners"))
a, b = low.cols(2, 1)
p.bars(a, ["2023", "2024", "2025"], {"Debt": [58, 49, 41]}, title="Net debt, EUR million")
p.panel(b, "Debt falls each year", "The bank agrees", head="What it rests on")
p = d.page("Three reasons speak for the sale", source="June accounts")
p.reasons(p.body, ("Leeds is a burden", "Six years in a row.", "Leeds loses money"), ("Hull has room", "The hall stands half empty."), ("June is cheap", "The lease ends."))
p = d.page("A dairy did the same in ten weeks", source="Project files")
p.case(p.body, "Two sites did the work of one.", ["Told the customers", "Moved at night"], ("98%%", "of customers stayed", "a year later"))
p = d.page("Three people have a task each", source="Operations")
p.steps(p.body, ("12 May", "Call the bank", "CFO"), ("20 May", "Sign the lease", "COO"), ("1 June", "Move the stock", "Head of stores"))
if hasattr(Page, "scatter"):                                                     # until both halves of the parts are joined
    p = d.page("Two sites save much and are easy to move", source="Site visits")
    p.scatter(p.body, {"Leeds": (3, 0.6), "Hull": (7, 4.1), "York": (8, 3.2), "Genk": (2, 3.0)}, title="Saving by ease", x="Ease, 0 to 10", y="Saving, EUR million", mark=["Hull"], corners=["Later", "Now", "Leave", "Refit"])
if hasattr(Page, "plan"):
    p = d.page("The lease is signed in March", source="Operations")
    p.plan(p.body, {"Site": [("Sign the lease", "Jan", "Mar", "COO"), ("Fit out the hall", "Mar", "May", "COO")], "People": [("Offer places", "Feb", "Apr", "Staff")]}, gates=[("Mar", "Decision")])
d.save(sys.argv[2])
json.dump(seen, open(sys.argv[3], "w"))
'''


def words_in(pptx) -> str:
    with zipfile.ZipFile(pptx) as z:
        return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith((".xml", ".rels")))


def strangers(pptx, script) -> list:
    """Every sign that something in the file came from elsewhere: a text the script never wrote, a picture, a mark."""
    from pptx import Presentation
    out = [f"mark: {m}" for m in MARKS.findall(words_in(pptx))]
    with zipfile.ZipFile(pptx) as z:
        out += [f"file: {n}" for n in z.namelist() if n.startswith(("ppt/media/", "ppt/tags/", "ppt/embeddings/ole"))]

    def texts(shapes):
        for s in shapes:
            if s.shape_type == 6:
                yield from texts(s.shapes)
            elif getattr(s, "has_table", False) and s.has_table:
                yield from (c.text for r in s.table.rows for c in r.cells)
            elif s.has_text_frame:
                yield from (q.text for q in s.text_frame.paragraphs)
    for n, slide in enumerate(Presentation(pptx).slides, 1):
        for t in texts(slide.shapes):
            t = t.replace("\u00a0", " ").strip()
            if t and t not in script and t not in KIT and not KIT_TEXT.fullmatch(t) and t != "‹#›":        # the last is the field of the page number
                out.append(f"slide {n}: {t}")
    return out


@pytest.mark.parametrize("rtl", [False, True])
def test_a_new_deck_opens_and_holds_nothing_of_the_library(tmp_path, rtl):
    from meshpool_harness import chat_text
    chat_text.lay_out(tmp_path)                                   # what a chat gets, and nothing else
    script, out, log = SCRIPT % {"rtl": rtl}, tmp_path / "out.pptx", tmp_path / "opened.json"
    (tmp_path / "make.py").write_text(script, encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", "make.py", str(tmp_path), str(out), str(log)], cwd=tmp_path, capture_output=True, text=True, timeout=80)
    assert r.returncode == 0, r.stderr
    opened = [p.replace("\\", "/") for p in json.loads(log.read_text())]
    assert any(p.endswith("out.pptx") for p in opened)            # the log does see files
    assert [p for p in opened if any(o in p for o in OURS)] == []
    assert strangers(out, script) == []


def test_the_check_sees_a_library_slide(tmp_path):
    """The other way round: a page of the library must be caught, or the test above proves nothing."""
    lib = APP / "engines/forge/data/slide-library/library/ingested"
    some = sorted(lib.rglob("*.pptx"))[::100]
    if not some:
        pytest.skip("the library is not in this copy of the app")
    assert [p.name for p in some if not strangers(p, SCRIPT)] == []
