"""agent/handmade.py: what the person changed by hand stays when a model writes the old text again, with any tool."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness.agent import core, handmade as HM  # noqa: E402

BASE = "Dear Mr Hill,\n\nThe work starts on 3 March.\nThe price is 4,200 EUR.\n\nCall 02 5550 100.\n\nSara\n"


@pytest.mark.parametrize("base,person,new", [
    # each edited from the file as it is now: nothing came back, nothing is touched
    ("a,taxi,20\nb,hotel,90\n", "a,taxi,20\na,taxi,20\nb,hotel,90\n", "a,taxi,20\na,taxi,20\nb,hotel,95\n"),
    ('{\n "a": 1,\n "b": 2\n}\n', '{\n "a": 5,\n "b": 2\n}\n', '{\n "a": 5,\n "b": 3\n}\n'),
    ("The price is 4,200 EUR.\n", "The price is 4,300 EUR.\n", "The price is 4,730 EUR.\n"),
    ("The price is 4,200 EUR.\n", "The price is 4,300 EUR.\n", "The price is 4,300 USD.\n"),
    ("x\ny\n", "x\ny\nz\n", "y\nx\nz\n"),
    (BASE, BASE.replace("100", "999"), BASE.replace("100", "999").replace("Dear", "Hello")),
])
def test_an_edit_of_the_file_as_it_is_now_is_never_taken_for_old_text(base, person, new):
    assert HM.came_back(base, person, new) is None


def test_ten_thousand_equal_rows_take_no_time():
    base = "yes,no,Paper\n" * 10_000
    t0 = time.time()
    assert HM.came_back(base, base + "no,no,Ink\n", "a,b,c\n" + base + "no,no,Ink\n") is None
    assert time.time() - t0 < 2


@pytest.fixture()
def agent(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    root = tmp_path / "p"
    root.mkdir()
    (root / "letter.md").write_text(BASE)
    return core.Agent(str(root), mode="bypass")


def _call(a, name, **args):
    return str(a._repeat_guard({"id": "x", "function": {"name": name, "arguments": json.dumps(args)}}, {}))


def _rewrite(text):
    return f"cat > letter.md <<'E'\n{text}E"


def test_a_file_written_from_memory_is_told_and_the_outside_version_is_kept_beside_it(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))                       # the person, in their own editor
    new = BASE.replace("Dear", "Hello")
    out = _call(agent, "bash", command=_rewrite(new))
    assert "changed outside this chat" in out and "999" in out and f.read_text() == new           # the app writes nothing into it
    HM.finish(agent._hand)
    assert (f.parent / "letter (your version).md").read_text() == BASE.replace("100", "999")
    assert HM.line(agent._hand) == ("Your change in letter.md is not in the new text: you wrote \u201cCall 02 5550 999\u201d, and it says "
                                    "\u201cCall 02 5550 100\u201d again. Your version is saved as letter (your version).md.")


@pytest.mark.parametrize("gone,came,lang,said", [
    (["Paper\t130"], ["Paper\t120"], "en", "you wrote \u201cPaper; 130\u201d, and it says \u201cPaper; 120\u201d again"),
    (["Parking is free."], [], "en", "you had added \u201cParking is free\u201d, and it is gone"),
    ([], ["Parking is free."], "en", "you had taken out \u201cParking is free\u201d, and it is back"),
    (["Tél. 02 5550 999"], ["Tél. 02 5550 100"], "fr", "vous aviez écrit « Tél. 02 5550 999 », et on lit de nouveau « Tél. 02 5550 100 »"),
    (["الهاتف 999"], ["الهاتف 100"], "ar", "كتبتَ «الهاتف 999» وعاد النص إلى «الهاتف 100»")])
def test_the_person_reads_whose_change_it_was_what_it_was_and_where_it_is(gone, came, lang, said):
    st = HM.State(kept={"a.md": "a (your version).md"}, what={"a.md": (gone, came)})
    out = HM.line(st, lang)
    assert said in out and "a (your version).md" in out and HM.line(st, lang) == ""


def test_a_model_that_puts_it_right_leaves_no_copy(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    _call(agent, "bash", command=_rewrite(BASE.replace("Dear", "Hello")))
    _call(agent, "bash", command="sed -i 's/5550 100/5550 999/' letter.md")
    HM.finish(agent._hand)
    assert f.read_text() == BASE.replace("Dear", "Hello").replace("100", "999") and len(list(f.parent.iterdir())) == 1


CODE = "def a(x):\n    if x:\n        return None\n    return x\n\n\ndef b(x):\n    if x:\n        return None\n    return 1\n"
JSON = '{\n  "a": {\n    "on": true\n  },\n  "b": {\n    "on": true\n  }\n}\n'


@pytest.mark.parametrize("name,base,person,command", [
    ("u.py", CODE, CODE.split("\n\n\ndef b")[0] + "\n", "printf '\\n\\ndef c(x):\\n    if x:\\n        return None\\n    return 2\\n' >> u.py"),
    ("u.js", "const a = {\n  x: 1,\n};\n\nconst b = {\n  y: 2,\n};\n", "const a = {\n  x: 1,\n};\n", "printf '\\nconst c = {\\n  z: 2,\\n};\\n' >> u.js"),
    ("l.md", BASE, BASE.replace("EUR.\n\n", "EUR.\n"), "printf '\\nPS: Parking is free.\\n' >> l.md"),
    ("c.csv", "item,cost\nPaper,120\nInk,80\nInk,80\n", "item,cost\nPaper,120\nInk,80\n", "echo Ink,80 >> c.csv"),
    ("s.json", JSON, JSON.replace('"b": {\n    "on": true', '"b": {\n    "on": false'), "python3 -c \"import json;d=json.load(open('s.json'));d['c']={'on':True};open('s.json','w').write(json.dumps(d,indent=2)+chr(10))\""),
    ("n.md", "Name: Ali\nStatus: open\n", "Name: Ali\nStatus: closed\n", "sed -i 's/closed/open/' n.md"),
    ("n1.md", "Name: Ali\nStatus: open\n", "Name: Ali\nStatus: closed\n", "sed -i 's/Status: closed/Status: open/' n1.md"),
    ("t.md", "- [ ] rent\n- [ ] milk\n", "- [x] rent\n- [ ] milk\n", "sed -i 's/\\[x\\] rent/[ ] rent/' t.md"),
])
@pytest.mark.parametrize("looked", [False, True])
def test_an_edit_in_place_is_what_was_asked_for(agent, name, base, person, command, looked):
    f = Path(agent.root) / name
    f.write_text(base)
    _call(agent, "bash", command=f"cat {name}")
    f.write_text(person)
    if looked:
        _call(agent, "bash", command=f"cat {name}")
    out = _call(agent, "bash", command=command)
    HM.finish(agent._hand)
    assert f.read_text() != person and "outside this chat" not in out and not agent._hand.kept and not list(f.parent.glob("*your version*"))


def test_a_function_deleted_outside_that_a_rewrite_brings_back_is_told(agent):
    f = Path(agent.root) / "u.py"
    f.write_text(CODE)
    _call(agent, "bash", command="cat u.py")
    f.write_text(CODE.split("\n\n\ndef b")[0] + "\n")
    out = _call(agent, "bash", command=f"cat > u.py <<'E'\n{CODE}\n\ndef c():\n    pass\nE")
    assert "brings the old text back" in out


def test_the_old_text_in_a_later_message_is_still_seen(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    _call(agent, "bash", command="date")
    HM.finish(agent._hand)                                         # an unrelated message in between
    assert "brings the old text back" in _call(agent, "bash", command=_rewrite(BASE.replace("Dear", "Hello")))


def test_a_model_that_read_the_new_text_may_write_what_it_wants(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    _call(agent, "bash", command="cat letter.md")
    _call(agent, "bash", command=_rewrite(BASE.replace("Dear", "Hello")))
    assert f.read_text() == BASE.replace("Dear", "Hello")


@pytest.mark.parametrize("asked", ["Put the old phone number 02 5550 100 back", "undo my last change", "ارجع للنسخة القديمة"])
def test_the_old_text_asked_for_is_written(agent, asked):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    agent._asked_text = asked
    _call(agent, "bash", command=_rewrite(BASE))
    assert f.read_text() == BASE


def test_the_models_own_steps_are_not_taken_for_the_persons(agent):
    f = Path(agent.root) / "letter.md"
    for new in ("Dear Ms", "Hi Ms", "Hello Ms", "Dear Mr"):
        out = _call(agent, "bash", command=_rewrite(BASE.replace("Dear Mr", new)))
        assert "outside this chat" not in out and f.read_text() == BASE.replace("Dear Mr", new)


def test_two_old_writes_and_a_second_outside_edit(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    old = BASE.replace("Dear", "Hello")
    _call(agent, "bash", command=_rewrite(old))
    f.write_text(old.replace("4,200", "4,350"))
    _call(agent, "bash", command=_rewrite(old.replace("Sara", "Mona")))
    HM.finish(agent._hand)
    assert (f.parent / "letter (your version).md").read_text() == BASE.replace("100", "999")
    assert (f.parent / "letter (your version 2).md").read_text() == old.replace("4,200", "4,350")
    assert "saved as letter (your version).md, letter (your version 2).md" in HM.line(agent._hand)


@pytest.mark.parametrize("name,old,person,model", [
    ("shop.json", '{\n "timeout": 30,\n "retries": 2\n}\n', ("30", "60"), ("2", "5")),
    ("rate.py", "RATE = 0.10\nPORT = 8000\n", ("0.10", "0.20"), ("8000", "9000")),
])
def test_code_and_data_are_never_mixed_the_model_is_told_instead(agent, name, old, person, model):
    f = Path(agent.root) / name
    f.write_text(old)
    _call(agent, "bash", command=f"cat {name}")
    f.write_text(old.replace(*person))
    out = _call(agent, "bash", command=f"cat > {name} <<'E'\n{old.replace(*model)}E")
    assert f.read_text() == old.replace(*model) and person[1] in out and "brings the old text back" in out
    _call(agent, "bash", command=f"cat > {name} <<'E'\n{old.replace(*model).replace(*person)}E")      # the model puts it right
    HM.finish(agent._hand)
    assert not list(f.parent.glob("*your version*")) and "was kept" in HM.line(agent._hand)


@pytest.mark.parametrize("command", ["git checkout -- letter.md", "git stash", "git restore letter.md"])
def test_git_puts_back_what_it_is_told_to(agent, command):
    f = Path(agent.root) / "letter.md"
    subprocess.run("git init -q && git add . && git -c user.name=a -c user.email=a@b commit -qm 1", shell=True, cwd=agent.root, check=True)
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    out = _call(agent, "bash", command=command)
    HM.finish(agent._hand)
    assert f.read_text() == BASE and "outside" not in out and not agent._hand.kept


def test_a_text_that_speaks_of_git_is_not_a_git_command(agent):
    f = Path(agent.root) / "READ.md"
    f.write_text("# App\n\nCall 100.\n")
    _call(agent, "bash", command="cat READ.md")
    f.write_text("# App\n\nCall 999.\n")
    assert "brings the old" in _call(agent, "bash", command="cat > READ.md <<'E'\n# App\n\ngit pull x\n\nCall 100.\nE")


def test_a_name_written_with_escapes_is_found(agent):
    f = Path(agent.root) / "\u062e\u0637\u0627\u0628.md"
    f.write_text(BASE)
    assert HM.named(agent.root, json.dumps({"path": f.name})) == [f.resolve()]


def test_a_file_moved_or_deleted_or_binary_is_left_alone(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    _call(agent, "bash", command="mv letter.md offer.md")
    assert not f.exists() and (Path(agent.root) / "offer.md").read_text() == BASE.replace("100", "999")
    b = Path(agent.root) / "a.txt"
    b.write_bytes(b"\0\1\2")
    _call(agent, "bash", command="ls a.txt; echo b > a.txt")
    assert b.read_text() == "b\n"



def _docx(p, *lines):
    from docx import Document
    d = Document()
    for x in lines:
        d.add_paragraph(x)
    d.save(p)


def _xlsx(p, *rows):
    from openpyxl import Workbook
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(p)


def _pptx(p, *titles):
    from pptx import Presentation
    d = Presentation()
    for x in titles:
        d.slides.add_slide(d.slide_layouts[5]).shapes.title.text = x
    d.save(p)


@pytest.mark.parametrize("name,make,old,person,model", [
    ("offer.docx", _docx, ["Dear Mr Hill", "Call 02 5550 100"], ["Dear Mr Hill", "Call 02 5550 999"], ["Hello Mr Hill", "Call 02 5550 100"]),
    ("costs.xlsx", _xlsx, [["Rent", 1200], ["Food", 500]], [["Rent", 1350], ["Food", 500]], [["Rent", 1200], ["Food", 650]]),
    ("board.pptx", _pptx, ["Costs rose 9%", "Next steps"], ["Costs rose 11%", "Next steps"], ["Costs rose 9%", "What we do next"]),
])
def test_an_office_file_written_anew_from_old_text_leaves_the_outside_version_beside_it(agent, tmp_path, name, make, old, person, model):
    f, new = Path(agent.root) / name, tmp_path / ("new-" + name)
    make(f, *old), make(new, *model)
    _call(agent, "bash", command=f"ls {name}")
    make(f, *person)
    theirs = f.read_bytes()
    script = "import shutil; t = " + repr(model) + f"; shutil.copy({str(new)!r}, {name!r})"      # a script that has the whole text in it
    out = _call(agent, "bash", command=f"python3 - <<'E'\n{script}\nE")
    assert "brings the old text back" in out and f.read_bytes() == new.read_bytes()        # never put together by the app
    HM.finish(agent._hand)
    copy = f.with_name(f"{f.stem} (your version){f.suffix}")
    assert copy.read_bytes() == theirs and copy.name in HM.line(agent._hand)


def test_an_office_file_edited_as_it_is_now_brings_no_copy_and_no_sentence(agent):
    f = Path(agent.root) / "costs.xlsx"
    _xlsx(f, ["Rent", 1200], ["Food", 500], ["Total", "=B1+B2"])
    _call(agent, "bash", command="ls costs.xlsx")
    _xlsx(f, ["Rent", 1350], ["Food", 500], ["Total", "=B1+B2"])
    out = _call(agent, "bash", command="python3 -c \"import openpyxl as o;w=o.load_workbook('costs.xlsx');w.active['B2']=650;w.save('costs.xlsx')\"")
    HM.finish(agent._hand)
    assert "outside this chat" not in out and not agent._hand.kept and len(list(f.parent.glob("*.xlsx"))) == 1


def test_a_write_of_the_app_itself_is_not_taken_for_the_persons(agent):
    from meshpool_harness.checkpoints import Checkpoints
    f = Path(agent.root) / "letter.md"
    agent.checkpoint = Checkpoints(agent.root, f.parent.parent / "cp", mode="journal")
    agent.checkpoint.begin_turn("x")
    _call(agent, "bash", command="cat letter.md")
    with agent.checkpoint.own_write(str(f)):
        f.write_text(BASE.replace("100", "999"))
    _call(agent, "bash", command=_rewrite(BASE))
    assert f.read_text() == BASE and not agent._hand.kept


def test_undo_takes_the_saved_copy_away_and_the_tidy_leaves_it(agent, monkeypatch):
    from meshpool_harness.agent import tidy
    from meshpool_harness.checkpoints import Checkpoints
    f = Path(agent.root) / "k.json"
    f.write_text(JSON)
    agent.checkpoint = Checkpoints(agent.root, f.parent.parent / "cp", mode="journal")
    n = agent.checkpoint.begin_turn("x")
    _call(agent, "bash", command="cat k.json")
    f.write_text(JSON.replace("true", "false"))
    theirs = f.read_bytes()
    replies = [{"content": "", "tool_calls": [{"id": "c", "type": "function", "function": {"name": "bash", "arguments": json.dumps(
        {"command": f"cat > k.json <<'E'\n{JSON.replace('}', '  }', 1)}E"})}}]}, {"content": "Done."}]
    agent._post = lambda *a: ({"choices": [{"message": replies.pop(0) if len(replies) > 1 else replies[0], "finish_reason": "stop"}], "usage": {}}, False)
    before = tidy.snapshot(agent.root)
    out = agent.send("Indent k.json")
    copy = f.parent / "k (your version).json"
    assert copy.read_bytes() == theirs and "saved as k (your version).json" in out
    assert not tidy.strays(agent.root, before, ["Indent k.json"])
    agent.checkpoint.end_turn()
    agent.checkpoint.revert_to_before(n if isinstance(n, int) else agent.checkpoint._load()["turns"][-1]["n"])
    assert not copy.exists() and f.read_bytes() == theirs
