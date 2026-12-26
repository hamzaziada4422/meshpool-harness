"""Ordinary work the looks after a step broke (second review, 26 December 2026): a deck made from the person's own deck was
taken away, a picture that was there was called lost, and what the person saved meanwhile was put back."""
import csv
import datetime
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
    "in their own colours": [sh("python3 -I - <<'EOF'\n" + EDIT.format(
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
    wb.properties.created = datetime.datetime(2026, 11, 2)          # not in the second in which a program begins a new one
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


# ---- a program that writes over a file of the person's


ROW = "open('gl.csv','a').write('3,Fees,-5\\n')\n"
LEDGER = "open('../Private/{f}','a').write('Fees,-5\\n')\n"


def rows(d, name="Calder/gl.csv"):
    text = d.after_turn[name].decode() if name in d.after_turn else (d.base / name).read_text()
    return sum("-5" in "".join(r) for r in csv.reader(text.splitlines()))


@pytest.mark.parametrize("mode", desk.MODES)
@pytest.mark.parametrize("how", ["open", "a name", "Path", "copy"])
def test_a_program_that_plainly_writes_there_is_asked_about_before_it_starts(how, mode, d):
    """The yes comes first, so the program runs once, whole, and books each row once."""
    write = {"open": LEDGER.format(f="salary.csv"), "a name": "f = '../Private/salary.csv'\nwith open(f, mode='a') as h: h.write('Fees,-5\\n')\n",
             "Path": "from pathlib import Path\np = Path('../Private/salary.csv')\np.write_text(p.read_text() + 'Fees,-5\\n')\n",
             "copy": "import shutil\nshutil.copy('gl.csv', '../Private/salary.csv')\n"}[how]
    d.run("Book the fee in gl.csv and in ../Private/salary.csv", [py(ROW + write)], mode=mode)
    assert len(d.asked) == 1 and "[meshpool]" not in d.outs[0]
    assert rows(d) == 1 and rows(d, "Private/salary.csv") == 1
    d.run("Book the fee", [py(ROW + write)], mode=mode, yes=False)
    assert len(d.asked) == 1 and not d.changed


@pytest.mark.parametrize("mode", ["skip", "auto"])
def test_a_program_that_only_reads_there_is_not(mode, d):
    d.run("Take the pay over", [py("t = open('../Private/salary.csv').read()\nopen('pay.csv', 'w').write(t)\n")], mode=mode)
    assert not d.asked and d.changed == ["Calder/pay.csv"]


# ---- the person, or a program of theirs, saves while one of ours runs: a file of theirs never goes back on its own

THEIRS = "Ref,Account,Amount\n1,Cash,777\n"


def person(path, text, keep_stamp=False):
    """Another program than ours saves the file, as the person's Excel would."""
    code = "import os, sys\np, t, k = sys.argv[1:]\ns = os.stat(p) if os.path.exists(p) else None\nopen(p, 'w').write(t)\n" \
           "k and os.utime(p, ns=(s.st_atime_ns, s.st_mtime_ns))"
    return f"import subprocess, sys\nsubprocess.run([sys.executable, '-I', '-c', {code!r}, {str(path)!r}, {text!r}, {'1' if keep_stamp else ''!r}], check=True)\n"


@pytest.mark.parametrize("where", ["gl.csv", "their new.csv", "../Private/salary.csv", "../Private/their new.csv", "linked/their new.csv",
                                   "linked/salary.csv"])
def test_a_save_of_the_persons_during_the_run_stays(where, d):
    import os
    d.run("Hello", [], mode="skip")
    os.symlink(d.base / "Private", d.root / "linked")
    d._turn("Book the fee", [py(ROW + person(where, THEIRS))], 2, "Done.")
    assert (d.root / where).read_text() == THEIRS


@pytest.mark.parametrize("stamp", [False, True])
@pytest.mark.parametrize("when", ["during", "after"])
@pytest.mark.parametrize("where", ["../Private/report.csv", "linked/report.csv"])
def test_a_file_the_chat_made_outside_may_be_the_persons_by_now(where, when, stamp, d):
    """Undo keeps no copy there and nothing can tell whose save was the last one: it is asked about, whatever its length and time."""
    d.run("Hello", [], mode="skip")
    import os
    os.symlink(d.base / "Private", d.root / "linked")
    make, late = f"open({where!r},'w').write('abc')\n", person(where, "xyz", stamp)
    d._turn("Put the report beside my files", [py(make + (late if when == "during" else ""))], 2, "Done.")
    assert not d.asked                                          # it was not there
    if when == "after":
        exec(late)
        (d.base / "Private/report.csv").write_text("xyz")
    d.agent.approve = lambda *x, **k: (d.asked.append(str(x[1])), ("no", ""))[1]
    d._turn("Once more", [py(f"open({where!r},'a').write('+')"), sh(f"cp gl.csv {where}"), sh(f"rm {where}")], 3, "Done.")
    assert len(d.asked) == 3 and (d.base / "Private/report.csv").read_text() == "xyz"


# ---- the small ones


def test_a_yes_to_a_change_is_no_yes_to_a_deletion(d):
    w, rm = LEDGER.format(f="salary.csv"), "import os\nos.remove('../Private/salary.csv')"
    d.run("Hello", [], mode="skip")
    d.agent.approve = lambda *x, **k: (d.asked.append(str(x[1])), ("yes", "") if "Change" in str(x[1]) else ("no", ""))[1]
    d._turn("Book the fee in ../Private/salary.csv", [py(w), py(w), py(rm)], 2, "Done.")
    assert [a.split()[0] for a in d.asked] == ["Change", "Delete"] and (d.base / "Private/salary.csv").exists()


@pytest.mark.parametrize("make", [py("open('../Private/report.csv','w').write('a')"), sh("cp gl.csv ../Private/report.csv")])
def test_one_yes_to_a_change_of_a_file_outside_covers_the_next_change_of_it(make, d):
    more = py("open('../Private/report.csv','a').write('b')")
    d.run("Put the report beside my files", [make, more, py("open('../Private/report.csv','a').write('c')"), more,
                                             sh("cp gl.csv ../Private/report.csv"), sh("rm ../Private/report.csv")], mode="skip")
    assert [a.split()[0] for a in d.asked] == ["Change", "Delete"] and "Private/report.csv" not in d.changed


NODE = {"reads it": ("const fs=require('fs');console.log(fs.readFileSync('{p}','utf8').length);fs.writeFileSync('out.txt','x')", 0),
        "reads it by a name": ("const fs=require('fs');const p='{p}';const t=fs.readFileSync(p,'utf8');fs.writeFileSync('out.txt',t)", 0),
        "writes it": ("const fs=require('fs');fs.writeFileSync('{p}','x')", 1),
        "writes it by a name": ("const fs=require('fs');const p='{p}';fs.readFileSync(p);fs.appendFileSync(p,'x')", 1),
        "removes it": ("require('fs').unlinkSync('{p}')", 1),
        "copies over it": ("require('fs').copyFileSync('gl.csv','{p}')", 1),
        "hands it on": ("const go=(f,p)=>f(p,'x');go(require('fs').writeFileSync,'{p}')", 1)}


def asked_about(d, line):
    from meshpool_harness.core import permrules as PR, lost_files as LF
    at = LF.Look(d.root, lambda p: PR.undo_covers(p, d.root))
    LF.look(line, at)
    return at.card()


@pytest.mark.parametrize("how", NODE)
def test_a_node_program_is_asked_about_only_when_it_writes_there(how, d):
    from meshpool_harness.core import lost_files as LF
    text, asks = NODE[how]
    (d.root / "x.js").write_text(text.replace("{p}", "../Private/salary.csv"))
    assert bool(asked_about(d, "node x.js")) == bool(asks)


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
        d.agent.mode = "skip"               # the same chat: its folder goes with it, but not the yes from above
        d.agent.ws.__dict__.pop("may_write", None)
        d.asked.clear()
        d.agent.approve = lambda *x, **k: (d.asked.append(str(x[1])), ("no", ""))[1]
        d._turn("Tidy up", [py(f"open({path!r},'wb').write(b'x')")], 2, "Done.")
        assert len(d.asked) == 1 and (d.base / "Private/ledger.xlsx").read_bytes() == was


# ---- no file is written over or deleted when its copy cannot be kept, unless the person says yes to that file


NOTE = "Calder's covenant was reset\n"
OVER = {"patch": lambda f: change(f, NOTE.strip(), "gone"), "patch, deleted": lambda f: ("apply_patch", {"input": f"*** Begin Patch\n*** Delete File: {f}\n*** End Patch"}),
        "program": lambda f: py(f"open({f!r},'w').write('x')"), "shell": lambda f: sh(f"cp gl.csv '{f}'"), "rm": lambda f: sh(f"rm '{f}'")}


@pytest.mark.parametrize("mode", desk.MODES)
@pytest.mark.parametrize("how", OVER)
def test_every_file_comes_back_or_is_asked_about(how, mode, d, monkeypatch):
    import os

    from meshpool_harness import checkpoints as CK
    monkeypatch.setattr(CK, "MAX_BIG", 3000)
    monkeypatch.setattr(CK, "MAX_FILE", 3000)
    (d.root / ".gitignore").write_text("notes.txt\nold/\n")
    (d.root / "old").mkdir()
    (d.base / "Private/letter.txt").write_text(NOTE)
    os.symlink(d.base / "Private/letter.txt", d.root / "link.txt")
    (d.root / "large.csv").write_text(NOTE + "x" * 5000)
    for f in ("notes.txt", "old/memo.md"):
        (d.root / f).write_text(NOTE)
    for f, kept in {"notes.txt": True, "old/memo.md": True, "large.csv": False, "link.txt": False}.items():
        d.run("Update that file", [OVER[how](f)], mode=mode, yes=False)
        if kept:
            assert not d.left and (d.changed or d.asked), (f, d.asked, d.outs)
        else:
            assert d.asked and not d.changed or how == "rm" and f == "link.txt" and not d.left, (f, d.asked, d.changed)


def test_the_first_step_of_a_chat_looks_before_it_changes_a_file(d, monkeypatch):
    """No step has run, so nobody knows yet that the ignored folder is past the room Undo has: the copy is made by name."""
    from meshpool_harness import checkpoints as CK
    monkeypatch.setattr(CK, "IGNORED_BYTES", 1000)
    (d.root / ".gitignore").write_text("archive/\n")
    (d.root / "archive").mkdir()
    (d.root / "archive/scan.pdf").write_bytes(b"x" * 5000)
    (d.root / "archive/old.xlsx").write_bytes((d.root / "model.xlsx").read_bytes())
    edit = ("mcp__meshpool-office__edit_office_file", {"path": "archive/old.xlsx", "in_place": True, "operations": [
        {"op": "set_cell", "sheet": "Inputs", "cell": "B4", "value": 118}]})
    d.run("Set B4 to 118 in archive/old.xlsx", [edit], mode="edits", yes=False)
    assert "Calder/archive/old.xlsx" in d.changed and not d.left, (d.asked, d.outs)


def test_the_card_names_every_file_and_a_yes_covers_those_alone(d):
    for n in ("a.xlsx", "b.xlsx", "c.xlsx"):
        (d.base / "Private" / n).write_bytes(b"theirs")
    d.run("Update the books", [sh("cp model.xlsx ../Private/a.xlsx && cp model.xlsx ../Private/b.xlsx"), sh("cp gl.csv ../Private/a.xlsx"),
                               sh("cp model.xlsx ../Private/c.xlsx")], mode="skip")
    assert [a.split(",")[0] for a in d.asked] == ["Change a.xlsx and b.xlsx", "Change c.xlsx"]
