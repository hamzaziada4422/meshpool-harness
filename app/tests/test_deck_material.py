"""Every figure comes from the material, has a sum, or is called an assumption (defaults/skills/slides/deck.py)."""
import sys
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
SLIDES = APP / "defaults" / "skills" / "slides"
sys.path.insert(0, str(SLIDES))
from deck import Deck, _joined  # noqa: E402



def _notes(d, path):
    faults = d.save(path)
    assert not [w for _, w in faults if "sum gives" in w or "not found in" in w or "cannot be read" in w]
    return [w for _, w in d.notes]


def _page(d, title="The year held"):
    p = d.page(title, source="Accounts")
    p.text(p.body, "The shops traded through the year.")
    return p


def test_a_pair_gives_the_text_and_keeps_the_old_table(tmp_path):
    d = Deck()
    f = d.figures({"cork loss": "EUR -640k", "cork margin": ("-11.9%", "-640 / 5380"), "extra rent": ("EUR 40k", "assumed")})
    assert f["cork loss"] == "EUR -640k" and f["cork margin"] == "-11.9%" and f["extra rent"] == "EUR 40k"
    assert isinstance(f, dict)
    f2 = d.figures({"staff": "120"})
    assert f2["staff"] == "120" and f["cork margin"] == "-11.9%"
    _page(d)
    d.save(tmp_path / "pair.pptx")
    assert f["extra rent"] == "EUR 40k"


def test_a_sum_that_fits_the_text_is_silent(tmp_path):
    d = Deck()
    d.figures({"cork margin": ("-11.9%", "-640 / 5380"), "cork loss": ("EUR -640k", "=-640"), "share": ("11.9%", "640 / 5380")})
    _page(d)
    assert not [w for w in _notes(d, tmp_path / "sum_ok.pptx") if "sum gives" in w]


def test_a_sum_that_does_not_fit_is_a_note(tmp_path):
    d = Deck()
    d.figures({"cork margin": ("-11.9%", "-764 / 5380")})
    _page(d)
    notes = _notes(d, tmp_path / "sum_bad.pptx")
    assert any(w == 'the figure "cork margin" says -11.9%, its sum gives -14.2%' for w in notes), notes


def test_an_explanation_is_not_checked_as_a_sum(tmp_path):
    d = Deck()
    d.figures({"extra rent": ("EUR 40k", "assumed"), "growth": ("8.1%", "estimate by the owner")})
    _page(d)
    assert not [w for w in _notes(d, tmp_path / "assumed.pptx") if "sum gives" in w]


def test_without_given_an_unknown_figure_is_not_named(tmp_path):
    d = Deck()
    d.figures({"extra rent": "EUR 40k"})
    _page(d)
    assert not [w for w in _notes(d, tmp_path / "no_given.pptx") if "not found in" in w]


def test_a_figure_in_the_named_file_is_found(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("Cork lost 640 thousand. Extra rent was 40k.\n", encoding="utf-8")
    d = Deck()
    d.figures({"cork loss": "EUR -640k", "extra rent": "EUR 40k"})
    d.given("facts.md")
    _page(d)
    assert not [w for w in _notes(d, tmp_path / "found.pptx") if "not found in" in w]


def test_a_figure_nobody_gave_is_one_note_for_the_deck(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("Cork lost 640 thousand.\n", encoding="utf-8")
    d = Deck()
    d.figures({"cork loss": "EUR -640k", "extra rent": "EUR 40k"})
    d.given("facts.md")
    _page(d)
    notes = [w for w in _notes(d, tmp_path / "unknown.pptx") if "not found in" in w]
    assert len(notes) == 1
    assert notes[0] == ('not found in facts.md: "extra rent" (EUR 40k). Take it from there, give its sum as '
                        '("EUR 40k", "25 + 15"), or write ("EUR 40k", "assumed") and say so on the page. '
                        'A figure nobody gave is written "not given", never made up.')


def test_at_most_five_unknown_figures_are_named(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("Nothing of these amounts.\n", encoding="utf-8")
    d = Deck()
    d.figures({f"n{i}": f"EUR {i}.1m" for i in range(1, 8)})
    d.given("facts.md")
    _page(d)
    notes = [w for w in _notes(d, tmp_path / "five.pptx") if "not found in" in w]
    assert len(notes) == 1
    assert all(f'"n{i}"' in notes[0] for i in range(1, 6))
    assert '"n6"' not in notes[0] and '"n7"' not in notes[0]


def test_generous_digits_units_percent_and_arabic(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("Sales 8,912,345. Margin 0.119. Loss (11.9). Sheet in thousands: 8912. Arabic ٨٫٩.\n", encoding="utf-8")
    d = Deck()
    d.figures({"sales": "8.9m", "margin": "-11.9%", "loss": "-11.9%", "also": "8.9m", "ar": "8.9"})
    d.given("facts.md")
    _page(d)
    assert not [w for w in _notes(d, tmp_path / "generous.pptx") if "not found in" in w]


def test_words_without_an_amount_are_never_looked_up(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("The year ahead.\n", encoding="utf-8")
    d = Deck()
    d.figures({"when": "2027", "quarter": "Q3", "gap": "not given", "day": "15 December 2026"})
    d.given("facts.md")
    _page(d)
    assert not [w for w in _notes(d, tmp_path / "words.pptx") if "not found in" in w]


def test_a_missing_file_is_said_once_and_no_figure_is_called_unknown(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    d = Deck()
    d.figures({"extra rent": "EUR 40k"})
    d.given("facts.md")
    _page(d)
    notes = _notes(d, tmp_path / "missing.pptx")
    assert sum("facts.md" in w and "not found in" not in w for w in notes) == 1
    assert not [w for w in notes if "not found in" in w]


def test_what_the_person_wrote_counts_as_material(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("Cork lost 640 thousand.\n", encoding="utf-8")
    monkeypatch.setenv("MH_REQUEST", "Please put extra rent of EUR 40k on the page.")
    d = Deck()
    d.figures({"cork loss": "EUR -640k", "extra rent": "EUR 40k"})
    d.given("facts.md")
    _page(d)
    assert not [w for w in _notes(d, tmp_path / "asked.pptx") if "not found in" in w]


def test_given_text_is_the_fallback_for_the_persons_words(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("Cork lost 640 thousand.\n", encoding="utf-8")
    d = Deck()
    d.figures({"extra rent": "EUR 40k"})
    d.given("facts.md", text="extra rent EUR 40k")
    _page(d)
    assert not [w for w in _notes(d, tmp_path / "text.pptx") if "not found in" in w]


def test_a_second_save_does_not_repeat_or_keep_an_old_note(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("Cork lost 640 thousand.\n", encoding="utf-8")
    d = Deck()
    d.figures({"cork margin": ("-11.9%", "-764 / 5380"), "extra rent": "EUR 40k"})
    d.given("facts.md")
    _page(d)
    d.save(tmp_path / "twice.pptx")
    first = [w for _, w in d.notes]
    d.save(tmp_path / "twice.pptx")
    second = [w for _, w in d.notes]
    assert first == second
    assert sum("sum gives" in w for w in second) == 1
    assert sum("not found in" in w for w in second) == 1
    out = capsys.readouterr().out
    assert out.count("its sum gives") == 2 and out.count("not found in facts.md") == 2     # printed each save, stored once


def test_csv_xlsx_and_html_are_read(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.csv").write_text("item,amount\nrent,40000\n", encoding="utf-8")
    (tmp_path / "b.html").write_text("<p>margin 11.9%</p>", encoding="utf-8")
    from openpyxl import Workbook
    wb = Workbook()
    wb.active["A1"] = 8912
    wb.active["A2"] = "in thousands"
    wb.save(tmp_path / "c.xlsx")
    d = Deck()
    d.figures({"rent": "EUR 40k", "margin": "11.9%", "sales": "8.9m"})
    d.given("a.csv", "b.html", "c.xlsx")
    _page(d)
    assert not [w for w in _notes(d, tmp_path / "kinds.pptx") if "not found in" in w]


def test_rtl_and_a4_still_check_the_material(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("Sales 8.9m.\n", encoding="utf-8")
    for kw in ({"rtl": True}, {"paper": "A4"}):
        d = Deck(**kw)
        d.figures({"sales": "8.9m", "extra rent": "EUR 40k"})
        d.given("facts.md")
        p = d.page("المبيعات ثابتة" if kw.get("rtl") else "Sales held", source="Accounts")
        p.text(p.body, "النص هنا." if kw.get("rtl") else "The shops traded through the year.")
        notes = [w for w in _notes(d, tmp_path / "look.pptx") if "not found in" in w]
        assert len(notes) == 1 and "extra rent" in notes[0]


def test_a_figure_with_a_sum_or_an_assumption_is_not_looked_up(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("Nothing here.\n", encoding="utf-8")
    d = Deck()
    d.figures({"cork margin": ("-11.9%", "-640 / 5380"), "extra rent": ("EUR 40k", "assumed")})
    d.given("facts.md")
    _page(d)
    assert not [w for w in _notes(d, tmp_path / "how.pptx") if "not found in" in w]


BUILD = "import os, sys; sys.path.insert(0, os.environ['TMPDIR']); from deck import Deck"      # as the guide writes it


def _workspace(tmp_path, *said):
    from meshpool_harness.core.tools import Workspace
    (tmp_path / "proj" / "sub dir").mkdir(parents=True)
    ws = Workspace(str(tmp_path / "proj"), str(tmp_path / "run"))
    ws.person_words = lambda: list(said)
    return ws, tmp_path / "proj"


def test_a_deck_script_is_given_this_chats_words_and_no_file_holds_them(tmp_path):
    ws, proj = _workspace(tmp_path, "Cork lost EUR 640k.", "Extra rent is EUR 40k.")
    (proj / "make.py").write_text(BUILD, encoding="utf-8")
    env = ws._scratch({}, "python3 make.py")
    folder = Path(env["TMPDIR"])
    try:
        assert env["MH_REQUEST"] == "Cork lost EUR 640k.\nExtra rent is EUR 40k." and (folder / "deck.py").is_file()
        assert not [f for f in folder.rglob("*") if f.is_file() and b"Cork lost EUR 640k" in f.read_bytes()]     # a script may pack it whole
        ws.person_words = lambda: ["My name stays out.\nOnly 12 later words.\0"]
        assert ws._scratch({}, "python3 make.py")["MH_REQUEST"] == "Only 12 later words."     # the lines with a figure, and nothing else
        ws.person_words = lambda: ["No figure at all."]
        assert "MH_REQUEST" not in ws._scratch({"MH_REQUEST": "of another chat 12"}, "python3 make.py")
        ws.person_words = lambda: ["7 é"] * 100_000
        long = ws._scratch({}, "python3 make.py")["MH_REQUEST"]
        assert 29_000 < len(long.encode()) <= 30_010 and long.endswith("7 é\n[cut]")
    finally:
        import shutil
        shutil.rmtree(folder, True)


@pytest.mark.parametrize("command", [
    "python3 make.py", "python make.py && ls", "/usr/bin/python3.12 -u './make.py'", "./make.py", "cd 'sub dir' && python3 inner.py",
    'python3 "sub dir/inner.py"', 'cd "$TMPDIR" && python3 kept.py', "python3 ${TMPDIR}/kept.py", "uv run make.py", "py -3 make.py",
    f'python3 -c "{BUILD}"', f"python3 - <<'EOF'\n{BUILD}\nEOF", "cat > new.py <<'EOF'\nimport os\nfrom deck import Deck, Page\nEOF\npython3 new.py",
    "python3 -c 'import os, deck'", "cat > big.csv <<'EOF'\n" + "12,13\n" * 9000 + "EOF\npython3 make.py"])
def test_a_command_that_builds_a_deck_is_given_them(tmp_path, command):
    ws, proj = _workspace(tmp_path, "Rent is 40k.")
    for f in (proj / "make.py", proj / "sub dir" / "inner.py", Path(ws._scratch({})["TMPDIR"]) / "kept.py"):
        f.write_text(BUILD, encoding="utf-8")
    assert ws._scratch({}, command).get("MH_REQUEST") == "Rent is 40k."


@pytest.mark.parametrize("command", [
    "", "env", "npm test", "git commit -m 'import deck 12'", "python3 -m pytest -q", "python3 plain.py", "cat make.py", "cat ./make.py", "wc -l make.py",
    "grep -rn 'from deck import' .", "python3 gone.py", "python3 -c 'print(1)'", "python3 -c 'import deckhand'", "python3 plain.py # the deck", "ls sub"])
def test_a_plain_command_is_not_given_them(tmp_path, command):
    ws, proj = _workspace(tmp_path, "Rent is 40k.")
    (proj / "make.py").write_text(BUILD, encoding="utf-8")
    (proj / "plain.py").write_text("import json, decks\nprint('a deck')  # not from deck import\n", encoding="utf-8")
    assert "MH_REQUEST" not in ws._scratch({"MH_REQUEST": "of another chat 12"}, command)


def test_what_a_running_command_really_sees(tmp_path):
    ws, proj = _workspace(tmp_path, "Sales 12")
    show = "import os; print('saw', os.environ.get('MH_REQUEST'))"
    (proj / "plain.py").write_text(show, encoding="utf-8")
    (proj / "make.py").write_text(BUILD + "\n" + show, encoding="utf-8")
    assert "saw None" in ws.bash("python3 plain.py") and "Sales 12" not in ws.bash("env")
    (proj / "show.py").write_text("try:\n    from deck import Deck\nexcept ImportError:\n    pass\n" + show, encoding="utf-8")
    assert "saw Sales 12" in ws.bash("python3 show.py")
    for name, saw in (("plain.py", "saw None"), ("show.py", "saw Sales 12")):
        ws.bash_start(f"python3 {name}", name)
        entry = list(ws._bg.values())[-1]
        entry["p"].wait(60)
        end = time.monotonic() + 10
        while saw not in "".join(entry["text"]) and time.monotonic() < end:
            time.sleep(0.05)
        assert saw in "".join(entry["text"])


def test_a_huge_command_is_read_at_once(tmp_path):
    ws, _ = _workspace(tmp_path, "Rent is 40k.")
    t = time.monotonic()
    for body in ("A" * 1_000_000, "import " * 150_000, "'\"" * 400_000, "cd " * 300_000, "a.py " * 200_000, "../" * 300_000 + "x.py"):
        ws._scratch({}, "python3 - <<'E'\n" + body + "\nE")
    assert time.monotonic() - t < 10


def test_a_long_talk_that_was_cut_calls_no_figure_unknown(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("Cork lost 640 thousand.\n", encoding="utf-8")
    for said, told in (("Rent 12\n[cut]", False), ("Rent 12", True)):
        monkeypatch.setenv("MH_REQUEST", said)
        d = Deck()
        d.figures({"extra rent": "EUR 40k"})
        d.given("facts.md")
        _page(d)
        assert bool([w for w in _notes(d, tmp_path / "cut.pptx") if "not found in" in w]) is told


def test_a_new_conversation_starts_without_the_words_of_the_last(tmp_path):
    from meshpool_harness.agent.core import Agent
    a = Agent(str(tmp_path), mode="auto", profile="work")
    a._user_said = ["Sales reached EUR 8.9m."]
    run = "python3 -c 'from deck import Deck'"
    env = a.ws._scratch({}, run)
    assert env["MH_REQUEST"] == "Sales reached EUR 8.9m."
    a.reset()
    a._user_said = [*a._user_said, "Rent is EUR 40k."]
    assert a.ws._scratch({}, run)["MH_REQUEST"] == "Rent is EUR 40k."


@pytest.mark.parametrize("names", [["scan.txt"], [f"f{i}.md" for i in range(21)]])
def test_a_file_without_text_or_one_too_many_calls_no_figure_unknown(tmp_path, monkeypatch, names):
    """A scanned PDF gives no words: the figure may stand in it all the same."""
    monkeypatch.chdir(tmp_path)
    for n in names:
        (tmp_path / n).write_text(" \n" if n == "scan.txt" else "Rent 12", encoding="utf-8")
    d = Deck()
    d.given(*names)
    d.figures({"extra rent": "EUR 40k"})
    _page(d)
    for _ in range(2):
        notes = _notes(d, tmp_path / "scan.pptx")
        assert len([w for w in notes if "no figure is called unknown" in w]) == 1 and not [w for w in notes if "not found in" in w]


def test_a_large_sheet_is_read_once(tmp_path, monkeypatch):
    import random
    import time
    monkeypatch.chdir(tmp_path)
    rnd = random.Random(1)
    (tmp_path / "big.csv").write_text("\n".join(",".join(f"{rnd.random() * 100:.4f}" for _ in range(8)) for _ in range(12_000)) + "\n8912345\n", encoding="utf-8")
    d = Deck()
    d.given("big.csv")
    d.figures({"revenue": "EUR 8.9m", **{f"x{i}": f"EUR {500 + i}.123m" for i in range(40)}})
    _page(d)
    t = time.time()
    notes = [w for w in _notes(d, tmp_path / "big.pptx") if "not found in" in w]
    assert time.time() - t < 8 and len(notes) == 1 and '"revenue"' not in notes[0]


def test_a_number_with_a_space_in_a_csv_field_is_found():
    from deck import _blob_nums, _found_in
    nums = _blob_nums("volume,1 230 tonnes\nother,12 345 678")
    assert _found_in("1,230 tonnes", nums) and _found_in("12.3m", nums) and not _found_in("1,240 tonnes", nums)


@pytest.mark.parametrize("gap", [1, 2, 7])
def test_a_wide_export_does_not_hold_up_the_save(tmp_path, gap):
    """Thousands of columns without a space, full or with empty cells: each cell was once a new start for one pattern."""
    row = lambda r: ",".join("" if c % gap else str(1000 + (r * c) % 8999) for c in range(3000))  # noqa: E731
    (tmp_path / "meters.csv").write_text("\n".join(map(row, range(100))), encoding="utf-8")
    d = Deck()
    d.given(str(tmp_path / "meters.csv"))
    d.figures({"known": "1,000", "unknown": "EUR 77.7m"})
    _page(d)
    t = time.monotonic()
    notes = _notes(d, tmp_path / "wide.pptx")
    assert time.monotonic() - t < 20
    assert any('"unknown"' in w and '"known"' not in w for w in notes)


def test_a_scale_said_once_still_holds_for_both_figures():
    assert _joined("from $0.9 and $1.2bn, 1,200 to 1,300 million and 3,10 or 12%") == "from $0.9bn and $1.2bn, 1,200million to 1,300 million and 3,10% or 12%"


def test_more_material_than_can_be_looked_through_calls_nothing_unknown(tmp_path, monkeypatch):
    monkeypatch.setattr("deck._FILE_MAX", 3000)
    for n in "ab":
        (tmp_path / f"{n}.csv").write_text("12,13\n" * 400, encoding="utf-8")
    d = Deck()
    d.given(str(tmp_path / "a.csv"), str(tmp_path / "b.csv"))
    d.figures({"unknown": "EUR 77.7m"})
    _page(d)
    notes = _notes(d, tmp_path / "much.pptx")
    assert any("more than can be looked through" in w for w in notes) and not any("not found in" in w for w in notes)


def test_a_workbook_used_to_its_last_corner_does_not_hold_up_the_save(tmp_path):
    """One cell in the last row and column: read cell by cell that is 17 thousand million of them."""
    from openpyxl import Workbook
    wb = Workbook()
    wb.active["A1"], wb.active["XFD1048576"] = 12, 13
    wb.save(tmp_path / "corner.xlsx")
    d = Deck()
    d.given(str(tmp_path / "corner.xlsx"))
    d.figures({"unknown": "EUR 55.5m"})
    _page(d)
    t = time.monotonic()
    notes = _notes(d, tmp_path / "corner.pptx")
    assert time.monotonic() - t < 20
    assert any("more than can be looked through" in w for w in notes) and not any("not found in" in w or "missing" in w for w in notes)


def test_material_is_read_no_further_than_it_is_looked_through(tmp_path, monkeypatch):
    import deck
    monkeypatch.setattr("deck._FILE_MAX", 12_000)
    names = [str(tmp_path / f"{n}.csv") for n in range(5)]
    for n in names:
        Path(n).write_text("1234\n" * 1000, encoding="utf-8")
    read, one = [], deck._read_one
    monkeypatch.setattr("deck._read_one", lambda p: read.append(p) or one(p))
    _, bad = deck._read_given(names)
    assert len(read) == 3 and any("more than can be looked through" in w for w in bad)
