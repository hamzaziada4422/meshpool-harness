"""Ordinary work the looks after a step broke (second review, 26 December 2026): a deck made from the person's own deck was
taken away, a picture that was there was called lost, and a program run again after a yes booked its first row twice."""
import csv
import json
import zipfile

import pytest

from meshpool_harness.agent import step_files as SF
from tests import desk
from tests.desk import add, change, py, sh

P = "from pptx import Presentation\n"


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    return desk.seed(tmp_path_factory.mktemp("seed") / "Calder")


@pytest.fixture
def d(folder, tmp_path, monkeypatch):
    return desk.Desk(tmp_path, monkeypatch, folder)


def november(path, theme=""):
    """The person's deck: six slides with a text on each."""
    from pptx import Presentation
    p = Presentation()
    for t in ("Cover", "Net sales", "Margin", "Working capital", "Net debt", "Outlook"):
        s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text, s.placeholders[1].text = t + ", November 2026", "Tamsin Foods in November 2026"
    p.save(path)
    if theme:
        with zipfile.ZipFile(path) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        parts["ppt/theme/theme1.xml"] = parts["ppt/theme/theme1.xml"].replace(b'name="Office Theme"', f'name="{theme}"'.encode())
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for k, v in parts.items():
                z.writestr(k, v)


EDIT = P + "p=Presentation({src!r})\nfor s in p.slides:\n  for h in s.shapes:\n    h.text_frame.text=h.text_frame.text{how}\np.save({to!r})"
KEEP = P + ("p=Presentation('Board Nov.pptx')\nl=p.slides._sldIdLst\nfor n,x in enumerate(list(l)):\n"
            "    if n not in {n}:\n        p.part.drop_rel(x.rId)\n        l.remove(x)\np.save({to!r})")
ROLL = EDIT.format(src="Board Nov.pptx", how=".replace('November','December')", to="Board Dec.pptx")
FROM_THEIRS = {
    "next month": [py(ROLL)],
    "every word another": [py(EDIT.format(src="Board Nov.pptx", how="[::-1]", to="Board Dec.pptx"))],
    "one slide": [py(KEEP.format(n=(3,), to="Board Dec.pptx"))],
    "two slides, new words": [py(KEEP.format(n=(0, 5), to="Board Dec.pptx").replace(
        "p.save", "for s in p.slides: s.shapes.title.text='Kurzfassung'\np.save"))],
    "a program in a file": [add("roll.py", ROLL), sh("python3 roll.py")],
    "a copy first": [sh("cp 'Board Nov.pptx' 'Board Dec.pptx'"), py(EDIT.format(src="Board Dec.pptx", how=".upper()", to="Board Dec.pptx"))],
    "by way of the temp folder": [py("import os\n" + ROLL.replace("'Board Dec.pptx'", "os.environ['TMPDIR']+'/x.pptx'")),
                                  sh("cp \"$TMPDIR/x.pptx\" 'Board Dec.pptx'")],
    "its xml, packed again": [py("import zipfile\na=zipfile.ZipFile('Board Nov.pptx')\nb=zipfile.ZipFile('Board Dec.pptx','w')\n"
                                 "for n in a.namelist(): b.writestr(n,a.read(n).replace(b'2026',b'2027') if 'ppt/slides' in n else a.read(n))\nb.close()")],
    "in their own colours, without the hold": [sh("python3 -I - <<'EOF'\n" + EDIT.format(
        src="Board Nov.pptx", how="[::-1]", to="Board Dec.pptx") + "\nEOF")],
}


@pytest.mark.parametrize("mode", ["skip", "auto"])
@pytest.mark.parametrize("how", FROM_THEIRS)
def test_a_deck_that_comes_out_of_theirs_is_an_edit(how, mode, d):
    november(d.root / "Board Nov.pptx", "Tamsin" if "colours" in how else "")
    d.run("Mach aus dem November-Deck das Deck für Dezember", FROM_THEIRS[how], mode=mode)
    assert "Calder/Board Dec.pptx" in d.changed and "slides engine" not in d.reply, d.outs


def test_a_deck_of_theirs_outside_the_folder_is_theirs_too(d):
    november(d.base / "Private/Board Nov.pptx")
    d.run("Mach aus dem November-Deck das Deck für Dezember", [py(ROLL.replace("Board Nov", "../Private/Board Nov"))], mode="skip")
    assert "Calder/Board Dec.pptx" in d.changed


FRESH = P + ("{first}p=Presentation()\nfor t in ('Overview','Leverage','Terms'):\n    s=p.slides.add_slide(p.slide_layouts[5])\n"
             "    s.shapes.title.text=t\np.save('Loan deck.pptx')\n")


@pytest.mark.parametrize("first", ["", "old=Presentation('Board Nov.pptx')\nprint(old.slides[0].shapes.title.text)\n"])
def test_a_deck_begun_from_nothing_is_held_and_the_person_is_told(first, d):
    november(d.root / "Board Nov.pptx")
    d.run("Mach eine Präsentation über das Darlehen an Calder", [py(FRESH.format(first=first))], mode="skip",
          final="I rolled the deck forward and it is in your folder.")
    assert "Calder/Loan deck.pptx" not in d.changed
    said = d.reply.split("I rolled the deck forward")[0]                         # before the claim, not after it
    aside = d.agent.dir / "set-aside/Loan deck.pptx"
    assert "Loan deck.pptx is not in your folder" in said and "slides engine" in said and str(aside) in said and aside.exists()
    assert d.agent.messages[-1]["content"].startswith(said.strip()[:40])         # the kept answer reads the same


def test_a_deck_read_before_does_not_make_the_next_one_an_edit(d):
    november(d.root / "Board Nov.pptx")
    d.run("Mach eine Präsentation über das Darlehen an Calder",
          [py(P + "print(len(Presentation('Board Nov.pptx').slides))"), py(FRESH.format(first=""))], mode="skip")
    assert "Calder/Loan deck.pptx" not in d.changed and "Loan deck.pptx is not in your folder" in d.reply


# ---- what a file lost


def picture_book(path, extra=False):
    import openpyxl
    from openpyxl.chart import BarChart, Reference
    from openpyxl.comments import Comment
    from openpyxl.drawing.image import Image as Pic
    from PIL import Image
    Image.new("RGB", (30, 10), "navy").save(path.parent.parent / "mark.png")
    wb = openpyxl.Workbook()
    a, b = wb.active, wb.create_sheet("Old")
    a.title = "Claims"
    for r in (("Line", "Paid"), ("Marine", 5), ("Motor", 9)):
        a.append(r)
        b.append(r)
    a.add_image(Pic(str(path.parent.parent / "mark.png")), "E1")
    a["A2"].comment = Comment("checked", "R. Adler")
    c = BarChart()
    c.add_data(Reference(b, min_col=2, min_row=1, max_row=3))
    b.add_chart(c, "E1")
    wb.save(path)


def xl(body):
    return py("import openpyxl\nw=openpyxl.load_workbook('claims.xlsx')\n" + body + "\nw.save('claims.xlsx')")


@pytest.mark.parametrize("spelled", ["as openpyxl writes it", "with a prefix"])
def test_a_picture_is_known_by_its_namespace(spelled, d):
    picture_book(d.root / "claims.xlsx")
    if spelled == "with a prefix":
        with zipfile.ZipFile(d.root / "claims.xlsx") as z:
            parts = {n: z.read(n) for n in z.namelist()}
        n = next(n for n in parts if n.startswith("xl/drawings/drawing") and b"<pic>" in parts[n])
        ns = b"http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
        parts[n] = parts[n].replace(b'xmlns="' + ns, b'xmlns:q="' + ns).replace(b"xmlns:q=", b"xmlns:q=")
        for t in (b"wsDr", b"oneCellAnchor", b"from", b"colOff", b"col", b"rowOff", b"row", b"ext", b"pic", b"nvPicPr", b"cNvPr",
                  b"cNvPicPr", b"blipFill", b"spPr", b"clientData"):
            for a in (b"<", b"</"):
                for z in (b">", b" ", b"/"):
                    parts[n] = parts[n].replace(a + t + z, a + b"q:" + t + z)
        with zipfile.ZipFile(d.root / "claims.xlsx", "w", zipfile.ZIP_DEFLATED) as z:
            for k, v in parts.items():
                z.writestr(k, v)
    d.run("Set Marine to 6 in claims.xlsx", [xl("w['Claims']['B2']=6")], mode="skip")
    assert "without" not in d.reply and d.changed == ["Calder/claims.xlsx"]


ASKED = {"the sheet": "del w['Old']", "the sheet, by remove": "w.remove(w['Old'])", "the chart": "w['Old']._charts=[]",
         "the picture": "w['Claims']._images.clear()", "the comment": "w['Claims']['A2'].comment=None"}


@pytest.mark.parametrize("what", ASKED)
def test_nothing_is_said_of_what_the_program_was_to_take_out(what, d):
    picture_book(d.root / "claims.xlsx")
    d.run("Nimm das heraus", [xl(ASKED[what])], mode="skip")
    assert "without" not in d.reply and d.changed == ["Calder/claims.xlsx"], d.reply


SILENT = {"the table written new over the book": "import pandas as pd\npd.read_excel('claims.xlsx').to_excel('claims.xlsx',index=False,sheet_name='Claims')",
          "a new book of the same name": "import openpyxl\nw=openpyxl.Workbook()\nw.active.title='Claims'\nw.save('claims.xlsx')"}


@pytest.mark.parametrize("how", SILENT)
def test_a_loss_nobody_named_is_still_told(how, d):
    picture_book(d.root / "claims.xlsx")
    d.run("Sort claims.xlsx by paid", [py(SILENT[how])], mode="skip")
    assert "claims.xlsx was saved without" in d.reply and "chart" in d.reply and "picture" in d.reply


def test_a_text_box_lost_beside_an_asked_removal_is_told_alone(d):
    from tests.test_step_files_0053 import text_box
    text_box(d.root / "model.xlsx")
    d.run("Remove the sheet Debt", [py("import openpyxl\nw=openpyxl.load_workbook('model.xlsx')\ndel w['Debt']\nw.save('model.xlsx')")], mode="skip")
    assert "without its shapes or text boxes." in d.reply


SLIDES = {"the slide": "l=p.slides._sldIdLst\nx=list(l)[2]\np.part.drop_rel(x.rId)\nl.remove(x)",
          "the slide, its part left": "l=p.slides._sldIdLst\nl.remove(list(l)[2])",
          "the picture": "for s in p.slides:\n  for h in list(s.shapes):\n    if h.shape_type==13: h._element.getparent().remove(h._element)"}


@pytest.mark.parametrize("what", SLIDES)
def test_a_slide_or_a_logo_taken_out_of_a_deck(what, d):
    from PIL import Image
    from pptx import Presentation
    Image.new("RGB", (30, 10), "navy").save(d.tmp / "mark.png")
    p = Presentation()
    for _ in range(3):
        p.slides.add_slide(p.slide_layouts[5]).shapes.add_picture(str(d.tmp / "mark.png"), 0, 0)
    p.save(d.root / "Pack.pptx")
    d.run("Nimm das heraus", [py(P + "p=Presentation('Pack.pptx')\n" + SLIDES[what] + "\np.save('Pack.pptx')")], mode="skip")
    assert "without" not in d.reply and d.changed == ["Calder/Pack.pptx"], d.reply


def test_a_picture_lost_with_a_paragraphs_new_text_is_told(tmp_path):
    import docx
    from PIL import Image
    Image.new("RGB", (30, 10), "navy").save(tmp_path / "p.png")
    x = docx.Document()
    x.add_paragraph("Terms ").add_run().add_picture(str(tmp_path / "p.png"))
    x.save(tmp_path / "memo.docx")
    was = (tmp_path / "memo.docx").read_bytes()
    x.paragraphs[0].text = "Terms, revised"
    x.save(tmp_path / "memo.docx")
    assert SF.gone(was, tmp_path / "memo.docx", "d.paragraphs[0].text='Terms, revised'") == ["its picture"]
    assert SF.gone(was, tmp_path / "memo.docx", "r._element.getparent().remove(r._element)") == []


# ---- a program that was stopped half way


ROW = "open('gl.csv','a').write('3,Fees,-5\\n')\n"
LEDGER = "open('../Private/{f}','a').write('Fees,-5\\n')\n"


def rows(d, name="Calder/gl.csv"):
    text = d.after_turn[name].decode() if name in d.after_turn else (d.base / name).read_text()
    return sum("-5" in "".join(r) for r in csv.reader(text.splitlines()))


@pytest.mark.parametrize("mode", ["skip", "auto"])            # Ask puts its question before the program starts
def test_a_row_is_booked_once_when_the_program_runs_again(mode, d):
    c = py(ROW + "open('new.csv','a').write('1\\n')\n" + LEDGER.format(f="salary.csv"))
    d.run("Book the fee in gl.csv and in ../Private/salary.csv", [c, c], mode=mode)
    assert len(d.asked) == 1 and "Run it again" in d.outs[0] and "gl.csv" in d.outs[0].partition("[meshpool]")[2]
    assert rows(d) == 1 and rows(d, "Private/salary.csv") == 1 and d.after_turn["Calder/new.csv"] == b"1\n"


@pytest.mark.parametrize("mode", ["skip", "auto"])
def test_the_first_of_two_files_outside_is_booked_once_too(mode, d):
    (d.base / "Private/tax.csv").write_text("name,due\n")
    c = py(LEDGER.format(f="salary.csv") + LEDGER.format(f="tax.csv"))
    d.run("Book the fee in both", [c, c, c], mode=mode)
    assert len(d.asked) == 2 and rows(d, "Private/salary.csv") == 1 and rows(d, "Private/tax.csv") == 1


@pytest.mark.parametrize("mode", desk.MODES)
def test_after_a_no_nothing_half_done_stays(mode, d):
    was = (d.root / "gl.csv").read_bytes()
    d.run("Book the fee", [py(ROW + LEDGER.format(f="salary.csv"))], mode=mode, yes=False)
    assert not d.changed and (d.root / "gl.csv").read_bytes() == was
    assert mode == "ask" or "gl.csv" in d.outs[0].partition("[meshpool]")[2]


def test_a_background_program_is_not_simply_run_again(d):
    """What another step wrote stays, and nobody is told to start the whole program again."""
    late = "import time\n" + ROW + "time.sleep(1.5)\n" + LEDGER.format(f="salary.csv")
    d.run("Book the fee", [add("late.py", late), sh("nohup python3 late.py >/dev/null 2>&1 &"),
                           py("import time\ntime.sleep(3)\nopen('other.csv','w').write('1')")], mode="skip")
    said = next(o for o in d.outs if "was stopped before" in o)
    assert "Run it again" not in said and "already" in said and "Calder/other.csv" in d.changed


# ---- the small ones


def test_a_yes_to_a_change_is_no_yes_to_a_deletion(d):
    w, rm = py(LEDGER.format(f="salary.csv")), py("import os\nos.remove('../Private/salary.csv')")
    d.run("Book the fee in ../Private/salary.csv", [w, w, rm], mode="skip")
    assert len(d.asked) == 2 and d.asked[0].startswith("Change salary.csv") and d.asked[1].startswith("Delete salary.csv")
    assert "Private/salary.csv" in d.after_turn


@pytest.mark.parametrize("make", [py("open('../Private/report.csv','w').write('a')"), sh("cp gl.csv ../Private/report.csv")])
def test_a_file_the_agent_just_saved_outside_is_its_own(make, d):
    d.run("Put the report beside my files", [make, py("open('../Private/report.csv','a').write('b')"),
                                             sh("rm ../Private/report.csv")], mode="skip")
    assert not d.asked and "Private/report.csv" not in d.changed


def test_in_ask_mode_too_after_the_one_yes(d):
    make = py("open('../Private/report.csv','w').write('a')")
    d.run("Put the report beside my files", [make, make, py("open('../Private/salary.csv').read()")], mode="ask")
    assert len(d.asked) == 2 and "report.csv" in d.asked[0] and "salary.csv" in d.asked[1]


def test_but_not_once_the_person_changed_it(d):
    make = py("open('../Private/report.csv','w').write('a')")
    d.run("Change the report", [py("open('../Private/report.csv','a').write('b')")], mode="skip",
          before=[("Put the report beside my files", [make])])
    assert not d.asked
    (d.base / "Private/report.csv").write_text("mine now")
    calls = [py("open('../Private/report.csv','a').write('b')")]
    d._turn("Change the report", calls, 3, "Done.")
    assert len(d.asked) == 1


NODE = {"reads it": ("const fs=require('fs');console.log(fs.readFileSync('{p}','utf8').length);fs.writeFileSync('out.txt','x')", 0),
        "reads it by a name": ("const fs=require('fs');const p='{p}';const t=fs.readFileSync(p,'utf8');fs.writeFileSync('out.txt',t)", 0),
        "writes it": ("const fs=require('fs');fs.writeFileSync('{p}','x')", 1),
        "writes it by a name": ("const fs=require('fs');const p='{p}';fs.readFileSync(p);fs.appendFileSync(p,'x')", 1),
        "removes it": ("require('fs').unlinkSync('{p}')", 1),
        "copies over it": ("require('fs').copyFileSync('gl.csv','{p}')", 1),
        "hands it on": ("const go=(f,p)=>f(p,'x');go(require('fs').writeFileSync,'{p}')", 1)}


@pytest.mark.parametrize("how", NODE)
def test_a_node_program_is_asked_about_only_when_it_writes_there(how, d):
    from meshpool_harness.core import write_hold as WH
    text, asks = NODE[how]
    (d.root / "x.js").write_text(text.replace("{p}", "../Private/salary.csv"))
    assert bool(WH.question("node x.js", d.root)) == bool(asks)


def test_the_apps_own_scratch_folder_is_no_question_and_one_of_its_name_is(d):
    d.run("Look at the pages", [sh("echo page > \"$TMPDIR/page-1.png\"")], mode="ask")
    own = d.agent.ws.__dict__["_scratch_dir"]
    other = d.tmp / "tmp/meshpool-scratch-other"
    other.mkdir()
    (other / "page-1.png").write_text("x")
    look = "mcp__meshpool_office__view_output"
    assert not d.agent._outside(look, {"path": f"{own}/page-1.png"}) and not d.agent._outside("read_file", {"path": f"{own}/page-1.png"})
    assert "outside the project" in d.agent._outside(look, {"path": f"{other}/page-1.png"})
    assert json.dumps(d.asked).count("page-1.png") == 0


@pytest.fixture
def scratch(d, monkeypatch):
    """The chat has run a command, so it has its folder for work of its own, in the temp folder as in the app. Inside it: a
    link to the person's folder."""
    monkeypatch.setattr("tempfile.tempdir", str(d.tmp / "tmp"))
    d.run("Look at the pages", [sh("cp model.xlsx \"$TMPDIR/a.xlsx\"")], mode="ask")
    own = d.agent.ws.__dict__["_scratch_dir"]
    (d.base / "Private/ledger.xlsx").write_bytes((d.root / "model.xlsx").read_bytes())
    import os
    os.symlink(d.base / "Private", f"{own}/mine")
    os.symlink(d.base / "Private/ledger.xlsx", f"{own}/ledger.xlsx")
    other = d.tmp / "tmp/meshpool-scratch-second"
    other.mkdir()
    (other / "a.xlsx").write_bytes((d.root / "model.xlsx").read_bytes())
    d.asked.clear()
    return own


def writes(path):
    ops = [{"op": "set_cell", "sheet": "Inputs", "cell": "B4", "value": 118}]
    return {"a copy saved there": ("mcp__meshpool-office__edit_office_file", {"path": "model.xlsx", "output": path, "operations": ops}),
            "changed there": ("mcp__meshpool-office__edit_office_file", {"path": path, "in_place": True, "operations": ops}),
            "written": ("write_file", {"path": path, "content": "x"}), "patched": change(path, "x", "y"),
            "by a program": py(f"open({path!r},'ab').write(b'')"), "deleted": sh(f"rm '{path}'"),
            "deleted by a program": py(f"import os\nos.remove({path!r})")}


@pytest.mark.parametrize("mode", ["ask", "edits", "skip"])
@pytest.mark.parametrize("name", ["a.xlsx", "new.xlsx"])
def test_work_in_the_chats_own_scratch_folder_is_never_asked_about(name, mode, scratch, d):
    d.agent.mode = mode
    for how, (tool, args) in writes(f"{scratch}/{name}").items():
        got = d.agent._permit(tool, args)
        assert got[0] and not d.asked, (how, got, d.asked)


def test_a_test_copy_of_the_workbook_goes_there_and_can_be_looked_at(scratch, d):
    tool, args = writes(f"{scratch}/b.xlsx")["a copy saved there"]
    d._turn("Put the comment on five lines", [(tool, args), writes(f"{scratch}/b.xlsx")["changed there"], py(
        f"import openpyxl\nprint(openpyxl.load_workbook({scratch + '/b.xlsx'!r})['Inputs']['B4'].value)")], 3, "Done.")
    outs = [str(m.get("content")) for m in d.agent.messages if m.get("role") == "tool"][-3:]
    assert not d.asked and "118" in outs[2] and "Not run" not in "".join(outs), outs
    assert not d.agent._outside("mcp__browser__view_output", {"path": f"{scratch}/b.xlsx"})


@pytest.mark.parametrize("where", ["{own}/mine/salary.xlsx", "{own}/ledger.xlsx", "{own}/../../home/Documents/Private/ledger.xlsx",
                                   "{own}/../meshpool-scratch-second/a.xlsx"])
def test_a_way_out_of_it_is_asked_about(where, scratch, d):
    path = where.format(own=scratch)
    if "salary" in path:
        (d.base / "Private/salary.xlsx").write_bytes((d.root / "model.xlsx").read_bytes())
    d.agent.mode = "ask"
    calls = writes(path)
    for how in ("a copy saved there", "changed there", "written"):
        d.asked.clear()
        d.agent._permit(*calls[how])
        assert len(d.asked) == 1, (how, d.asked)
    assert d.agent._outside("read_file", {"path": path})
    if "second" not in path:                # the temp folder is open to programs, as before; at the person's file one is stopped
        was = (d.base / "Private/ledger.xlsx").read_bytes()
        d.agent.mode = "skip"               # the same chat: its folder goes with it
        d.asked.clear()
        d._turn("Tidy up", [py(f"open({path!r},'wb').write(b'x')")], 2, "Done.")
        assert len(d.asked) == 1 and (d.base / "Private/ledger.xlsx").read_bytes() == was
