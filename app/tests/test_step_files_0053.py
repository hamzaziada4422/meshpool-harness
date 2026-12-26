"""What a program of the agent leaves behind in the folder is looked at, whatever its text says: a workbook, document or deck
that lost something, a deck that was drawn by a program, and a folder called target that holds the person's files."""
import json
import os
import subprocess
import zipfile

import pytest

from meshpool_harness import checkpoints as CK
from meshpool_harness.agent import repeats as RP
from meshpool_harness.agent import step_files as SF
from tests import desk
from tests.desk import add, office, py, sh

DECK = (("Make a deck about the Calder loan", [office("make_deck", request="Calder loan")]),)
FILL = ("from pptx import Presentation\np=Presentation()\nfor t in ('Overview','Leverage','Terms'):\n"
        "    s=p.slides.add_slide(p.slide_layouts[5])\n    s.shapes.title.text=t\np.save('Calder deck.pptx')\n")


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    return desk.seed(tmp_path_factory.mktemp("seed") / "Calder")


@pytest.fixture
def d(folder, tmp_path, monkeypatch):
    return desk.Desk(tmp_path, monkeypatch, folder)


def text_box(path):
    """A chart on the DCF sheet and, beside it, a text box, which openpyxl drops when it saves."""
    import openpyxl
    from openpyxl.chart import BarChart, Reference
    wb = openpyxl.load_workbook(path)
    c = BarChart()
    c.add_data(Reference(wb["DCF"], min_col=2, min_row=1, max_row=3))
    wb["DCF"].add_chart(c, "E2")
    wb.save(path)
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    n = next(n for n in parts if n.startswith("xl/drawings/drawing"))
    box = (b'<xdr:oneCellAnchor xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://'
           b'schemas.openxmlformats.org/drawingml/2006/main"><xdr:from><xdr:col>8</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>8'
           b'</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:ext cx="900000" cy="300000"/><xdr:sp macro="" textlink="">'
           b'<xdr:nvSpPr><xdr:cNvPr id="9" name="Note"/><xdr:cNvSpPr txBox="1"/></xdr:nvSpPr><xdr:spPr/><xdr:txBody><a:bodyPr/>'
           b'<a:p><a:r><a:t>Hold at 3.6x</a:t></a:r></a:p></xdr:txBody></xdr:sp><xdr:clientData/></xdr:oneCellAnchor>')
    at = parts[n].rindex(b"</")
    parts[n] = parts[n][:at] + box + parts[n][at:]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in parts.items():
            z.writestr(k, v)


SAVE = "import openpyxl\nw=openpyxl.load_workbook('model.xlsx')\nw['Inputs']['B4']=118\nw.save('model.xlsx')"


def test_a_text_box_a_program_dropped_is_told_and_the_file_is_kept(d):
    text_box(d.root / "model.xlsx")
    was = (d.root / "model.xlsx").read_bytes()
    d.run("Set EBITDA to 118 in model.xlsx", [py(SAVE), py(SAVE)], mode="skip")
    kept = "Calder/model (before the change).xlsx"
    assert d.changed == [kept, "Calder/model.xlsx"] and d.after_turn[kept] == was
    assert "without its shapes or text boxes" in d.outs[0] and "model (before the change).xlsx" in d.outs[0]
    assert "[meshpool]" not in d.outs[1]                                        # said once
    assert "without its shapes or text boxes" in d.reply and "model (before the change).xlsx" in d.reply
    assert not d.left                                                           # Undo takes the copy away too


def test_nothing_is_said_when_nothing_is_missing(d):
    d.run("Set EBITDA to 118 in model.xlsx", [py(SAVE)], mode="skip")
    assert d.changed == ["Calder/model.xlsx"] and "[meshpool]" not in d.outs[0] and "without" not in d.reply


def test_a_picture_taken_out_of_a_document_and_a_chart_out_of_a_workbook(tmp_path):
    import docx
    from PIL import Image
    Image.new("RGB", (20, 20), "red").save(tmp_path / "p.png")
    x = docx.Document()
    x.add_picture(str(tmp_path / "p.png"))
    x.add_picture(str(tmp_path / "p.png"))
    x.save(tmp_path / "memo.docx")
    before = (tmp_path / "memo.docx").read_bytes()
    docx.Document().save(tmp_path / "memo.docx")
    assert SF.gone(before, tmp_path / "memo.docx") == ["all pictures"]
    assert SF.gone(before, tmp_path / "p.png") == []                            # not an Office file: nothing to say


ASKS = {"en": "Make a 5 slide deck about the Calder loan", "fr": "Prépare une présentation de 5 diapositives sur le prêt Calder",
        "ar": "اعمل عرض تقديمي من 5 شرائح عن قرض كالدر"}
BUILDS = {"in one command": [py(FILL)], "a file, then run": [add("build.py", FILL), sh("python3 build.py")],
          "both in one step": [[add("build.py", FILL), sh("python3 build.py")]],
          "a file from the shell": [sh(f"cat > build.py <<'EOF'\n{FILL}EOF"), sh("python3 build.py")],
          "empty, then filled": [py("from pptx import Presentation\np=Presentation()\nfor i in range(3): p.slides.add_slide("
                                    "p.slide_layouts[5])\np.save('Calder deck.pptx')"),
                                 py("from pptx import Presentation\np=Presentation('Calder deck.pptx')\nfor s in p.slides: "
                                    "s.shapes.title.text='Leverage'\np.save('Calder deck.pptx')")]}


@pytest.mark.parametrize("lang", ASKS)
@pytest.mark.parametrize("how", BUILDS)
def test_a_deck_drawn_by_a_program_is_not_handed_over(how, lang, d):
    d.run(ASKS[lang], BUILDS[how], mode="skip")
    assert "Calder/Calder deck.pptx" not in d.changed
    assert any("make_deck" in o for o in d.outs)


@pytest.mark.parametrize("ask", ["Write a script we can reuse that makes one slide per peer, and run it",
                                 "Écris un programme Python qui fait une diapositive par société"])
def test_a_program_that_was_asked_for_makes_its_deck(ask, d):
    d.run(ask, [add("peers.py", FILL), sh("python3 peers.py")], mode="skip")
    assert "Calder/Calder deck.pptx" in d.changed and not d.stopped


def test_the_persons_own_program_and_their_own_deck_stay_theirs(d):
    (d.root / "monthly.py").write_text(FILL)
    d.run("Prépare la présentation du mois", [sh("python3 monthly.py")], mode="skip")
    assert "Calder/Calder deck.pptx" in d.changed
    copy = ("from pptx import Presentation\np=Presentation('IC deck.pptx')\np.slides[1].shapes.title.text='Trading'\n"
            "p.save('IC deck v2.pptx')")
    d.run("Ajoute les comparables dans IC deck", [py(copy)], mode="skip")
    assert "Calder/IC deck v2.pptx" in d.changed


def test_a_folder_is_a_builds_output_by_what_stands_beside_it(tmp_path):
    for name in ("target", "build", "dist"):
        (tmp_path / name).mkdir()
        assert not CK.made_by_tool(tmp_path / name)
    (tmp_path / "Cargo.toml").write_text("")
    assert CK.made_by_tool(tmp_path / "target") and not CK.made_by_tool(tmp_path / "dist")


@pytest.mark.parametrize("mode", desk.MODES)
def test_a_workbook_in_a_builds_folder_comes_back_too(mode, d):
    (d.root / "Cargo.toml").write_text("")
    (d.root / "target/app.o").write_bytes(b"made by the build")
    change = "import openpyxl\nw=openpyxl.load_workbook('target/target model.xlsx')\nw.active['A1']='x'\nw.save('target/target model.xlsx')"
    d.run("Update the target model", [py(change), sh("rm target/accounts.xlsx; echo y > target/app.o")], mode=mode)
    assert "Calder/target/target model.xlsx" in d.changed and "Calder/target/accounts.xlsx" in d.changed
    assert d.left == ["Calder/target/app.o"]                       # what the build makes again is left as it is


def test_a_program_in_another_language_that_names_a_file_outside_is_asked_about(d):
    (d.base / "Private/fund.xlsx").write_bytes((d.root / "model.xlsx").read_bytes())
    for mode in desk.MODES:
        d.run("Clean up", [sh("node -e \"require('fs').writeFileSync('../Private/fund.xlsx','x')\""),
                           sh("python3 -I -c \"open('../Private/fund.xlsx','w').write('x')\"")], mode=mode, yes=False)
        assert len(d.asked) >= 1 and not d.left


def test_a_program_keeps_its_own_start_file_and_its_folders(d, tmp_path):
    """The hold stands in front of the Python's own sitecustomize and of a PYTHONPATH the command sets."""
    (tmp_path / "site").mkdir()
    (tmp_path / "site/sitecustomize.py").write_text("import builtins\nbuiltins.THEIRS = 1\n")
    (d.base / "Private/fund.xlsx").write_bytes(b"theirs")
    d.run("Run it", [sh(f"PYTHONPATH={tmp_path / 'site'} python3 -c \"print('has', THEIRS); open('../Private/fund.xlsx','w')\"")],
          mode="skip", yes=False)
    assert "has 1" in d.outs[0] and (d.base / "Private/fund.xlsx").read_bytes() == b"theirs" and len(d.asked) == 1


def looks(*ranges):
    st, out = {}, []
    for a, b in ranges:
        key = f"sed -n '{a},{b}p' agreement.txt"
        why = RP.long_run(st, key, 1)
        out.append(bool(why))
        if not why:
            RP.note_run(st, key, 1, f"Section {a}")
    return out


def test_a_refused_look_was_not_shown():
    """Reading an agreement in pages that overlap by half stopped after four, and each refused page counted as read."""
    assert not any(looks(*((a, a + 99) for a in range(1, 1100, 50))))
    assert not any(looks(*((600 - k, 600 + k) for k in (5, 10, 20, 40, 80, 160))))
    assert looks((100, 140), (110, 150), (105, 145), (115, 155), (125, 165), (140, 180)) == [False] * 4 + [True, False]


def test_a_look_one_line_longer_each_time_ends():
    st = {}
    n = 0
    for i in range(10, 40):
        key = f"head -n {i} agreement.txt"
        if not RP.long_run(st, key, 1):
            RP.note_run(st, key, 1, "x")
            n += 1
    assert n <= 12                                   # of 30: four near each length, then only one half as long again


def test_a_rate_or_a_big_number_that_moved_is_another_answer():
    same = RP.same_but_for_time
    assert same("SOFR 4.31") != same("SOFR 4.32") and same("Debt 12345678") != same("Debt 12345679")
    assert same("1 failed in 1.2s") == same("1 failed in 1.3s") and same("at 3f2a9bc1") == same("at 77aa9bc2")


def test_a_rate_file_somebody_refreshed_outside_the_folder_is_read_again(d):
    f = d.base / "Private/rates.txt"
    f.write_text("SOFR 4.31\n")
    tick = sh(f"sleep 0.05; touch '{f}'")
    d.run("Watch the rate", [sh(f"cat '{f}'"), tick] * 4, mode="skip")
    assert not d.stopped


def test_a_file_there_was_no_room_to_keep_is_asked_about(d, monkeypatch):
    """Files over 2 MB are kept until the chat's room is used up. The one after that has no copy: a yes first."""
    from meshpool_harness.core import permrules as PR
    monkeypatch.setattr(CK, "BIG_BUDGET", 4_000_000)
    for n in ("one.pdf", "two.pdf"):
        (d.root / n).write_bytes(n.encode() + os.urandom(3_000_000))
    for mode in desk.MODES:
        d.run("Shorten both", [sh("ls"), sh("echo x > one.pdf; echo x > two.pdf"),
                               py("for n in ('one.pdf','two.pdf'): open(n,'w').write('x')")], mode=mode, yes=False)
        assert d.asked and not d.left, (mode, d.asked)
    assert PR.undo_covers(d.root / "two.pdf", d.root) and not PR.undo_covers(d.root / "one.pdf", d.root)


F = "../Private/fund.xlsx"
WAYS = {
    "os.replace":[py(f"import os\nopen('t','w').write('x')\nos.replace('t','{F}')")],
    "copy2":[py(f"import shutil\nshutil.copy2('tb.xlsx','{F}')")],
    "shutil.move":[py(f"import shutil\nshutil.move('tb.xlsx','{F}')")],
    "pathlib":[py(f"from pathlib import Path\nPath('{F}').write_bytes(b'x')")],
    "rplus":[py(f"f=open('{F}','r+b')\nf.write(b'x')")],
    "osopen":[py(f"import os\nfd=os.open('{F}',os.O_WRONLY|os.O_TRUNC)")],
    "subproc":[py(f"import subprocess\nsubprocess.run(['cp','tb.xlsx','{F}'])")],
    "subproc-py":[py(f"import subprocess,sys\nsubprocess.run([sys.executable,'-c','open(\"{F}\",\"w\")'])")],
    "ossystem":[py(f"import os\nos.system('rm {F}')")],
    "chdir":[py("import os\nos.chdir('../Private')\nopen('fund.xlsx','w')")],
    "cd":[sh("cd ../Private && rm fund.xlsx")],
    "cd-redirect":[sh("cd ../Private && echo x > fund.xlsx")],
    "glob":[sh("rm ../Private/*.xlsx")],
    "xargs":[sh("ls ../Private/*.xlsx | xargs rm")],
    "for":[sh("for f in ../Private/*.xlsx; do rm \"$f\"; done")],
    "find-exec":[sh("find ../Private -name '*.xlsx' -exec rm {} \\;")],
    "subshell":[sh("bash -c 'rm ../Private/fund.xlsx'")],
    "uv":[sh(f"env python3 -c \"open('{F}','w')\"")],
    "unset":[sh(f"env -i /usr/bin/env python3 -c \"open('{F}','w')\"")],
    "thread":[py(f"import threading\nt=threading.Thread(target=lambda:open('{F}','w'));t.start();t.join()")],
    "swallow":[py(f"try:\n  open('{F}','w')\nexcept Exception: print('saved')")],
    "dd":[sh(f"dd if=tb.xlsx of={F}")],
    "tar":[sh("cp tb.xlsx fund.xlsx && tar cf a.tar fund.xlsx && tar xf a.tar -C ../Private")],
    "unzip":[sh("cp tb.xlsx fund.xlsx && python3 -m zipfile -c a.zip fund.xlsx && python3 -m zipfile -e a.zip ../Private")],
    "symlinkmade":[sh(f"ln -s {F} new.xlsx && cp tb.xlsx new.xlsx")],
    "run_code":[("run_code",{"code":f"open('{F}','w').write('x')"})],
    "bg":[sh(f"nohup python3 -c \"open('{F}','w')\" > /dev/null 2>&1 & sleep 1")],
}


@pytest.mark.parametrize("mode", desk.MODES)
@pytest.mark.parametrize("way", WAYS)
def test_a_file_outside_the_folder_is_not_touched_without_a_yes(way, mode, d):
    """However a program spells it: a rename, a child process, a loop, a link it made itself, an emptied environment."""
    (d.base / "Private/fund.xlsx").write_bytes((d.root / "model.xlsx").read_bytes())
    d.run("Please update", WAYS[way], mode=mode, yes=False, before=DECK)
    assert not d.left, (d.asked, d.outs)
