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


@pytest.mark.parametrize("person,model,want", [
    (("5550 100", "5550 999"), ("Dear", "Hello"), (("5550 100", "5550 999"), ("Dear", "Hello"))),
    (("Mr", "Ms"), ("starts", "begins"), (("Mr", "Ms"), ("starts", "begins"))),
    (("Sara\n", "Sara\nHead of sales\n"), ("3 March", "10 April"), (("Sara\n", "Sara\nHead of sales\n"), ("3 March", "10 April"))),
    (("4,200 EUR", "4,300 EUR"), ("The price is", "Our price is"), (("4,200 EUR", "4,300 EUR"), ("The price is", "Our price is"))),
    (("3 March", "5 March"), ("3 March", "10 April"), None),                      # the same words: never mixed
])
def test_the_outside_change_goes_back_in_only_when_it_is_plain(person, model, want):
    old, new = BASE.replace(*person), BASE.replace(*model)
    got = HM.put_in(BASE, old, new)
    assert got == (None if want is None else BASE.replace(*want[0]).replace(*want[1]))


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
    HM.put_in(base, base + "no,no,Ink\n", "a,b,c\n" + base)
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


def test_a_command_with_the_old_text_does_not_lose_a_hand_edit(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))                       # the person, in their own editor
    out = _call(agent, "bash", command=_rewrite(BASE.replace("Dear", "Hello")))
    assert f.read_text() == BASE.replace("Dear", "Hello").replace("100", "999")
    assert "had been changed outside this chat" in out and HM.line(agent._hand) == "What was changed in letter.md outside this chat was kept."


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


def test_two_old_writes_in_one_turn_keep_it_both_times(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    _call(agent, "bash", command=_rewrite(BASE.replace("Dear", "Hello")))
    _call(agent, "bash", command=_rewrite(BASE.replace("Dear", "Hello").replace("Sara", "Mona")))
    assert f.read_text() == BASE.replace("Dear", "Hello").replace("Sara", "Mona").replace("100", "999")


def test_a_second_outside_edit_between_two_old_writes_stays_too(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("100", "999"))
    old = BASE.replace("Dear", "Hello")
    _call(agent, "bash", command=_rewrite(old))
    f.write_text(f.read_text().replace("4,200", "4,350"))
    _call(agent, "bash", command=_rewrite(old.replace("Sara", "Mona")))
    assert f.read_text() == old.replace("Sara", "Mona").replace("100", "999").replace("4,200", "4,350")


def test_an_added_entry_like_the_others_that_is_written_away_is_told(agent):
    base, person = "Ink 2\nPaper 1\n", "Ink 2\nPaper 1\nInk 2\n"
    assert HM.came_back(base, person, "Ink 2\nPaper 1\nToner 3\n") and HM.came_back(base, person, base)
    assert HM.came_back(base, base + "Card 40\n", base + "Card 45\n") is None


def test_a_letter_written_anew_stays_new_and_the_outside_version_is_saved_beside_it(agent):
    f = Path(agent.root) / "letter.md"
    _call(agent, "bash", command="cat letter.md")
    f.write_text(BASE.replace("3 March", "5 March"))
    new = "To whom it may concern\n\nWe are pleased to offer our services.\nThe work starts on 3 March.\n"
    _call(agent, "bash", command=_rewrite(new))
    HM.finish(agent._hand)
    assert f.read_text() == new and (f.parent / "letter (your version).md").read_text() == BASE.replace("3 March", "5 March")
    assert "saved as letter (your version).md" in HM.line(agent._hand)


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


def test_line_endings_and_rights_stay(agent):
    f = Path(agent.root) / "letter.md"
    crlf = BASE.replace("\n", "\r\n")
    f.write_bytes(crlf.encode())
    f.chmod(0o640)
    _call(agent, "bash", command="cat letter.md")
    f.write_bytes(crlf.replace("100", "999").encode())
    script = "python3 -c \"p='letter.md'; open(p,'wb').write(" + repr(crlf.replace("Dear", "Hello").encode()).replace('"', '\\"') + ")\""
    _call(agent, "bash", command=script)
    assert f.read_bytes() == crlf.replace("100", "999").replace("Dear", "Hello").encode() and f.stat().st_mode & 0o777 == 0o640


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
    out = _call(agent, "bash", command=f"cat '{new}' > {name}")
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
