"""Every figure comes from the material, has a sum, or is called an assumption (defaults/skills/slides/deck.py)."""
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
SLIDES = APP / "defaults" / "skills" / "slides"
sys.path.insert(0, str(SLIDES))
from deck import Deck  # noqa: E402



def _notes(d, path):
    faults = d.save(path)
    assert not [w for _, w in faults if "sum gives" in w or "not found in" in w or "cannot be read" in w]
    return [w for _, w in d.notes]


def _page(d, title="The year held"):
    p = d.page(title, source="Accounts")
    p.text(p.body, "The shops traded through the year.")
    return p


@pytest.fixture
def request_txt(tmp_path, monkeypatch):
    f = tmp_path / "said" / "request.txt"
    f.parent.mkdir()
    monkeypatch.setenv("MH_REQUEST", str(f))
    return f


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


def test_what_the_person_wrote_counts_as_material(tmp_path, monkeypatch, request_txt):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "facts.md").write_text("Cork lost 640 thousand.\n", encoding="utf-8")
    request_txt.write_text("Please put extra rent of EUR 40k on the page.\n", encoding="utf-8")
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


def test_every_command_is_told_where_this_chats_words_are(tmp_path):
    from meshpool_harness.core.tools import Workspace
    ws = Workspace(str(tmp_path), str(tmp_path / "run"))
    ws.person_words = lambda: ["Cork lost EUR 640k.", "Extra rent is EUR 40k."]
    env = ws._scratch({})
    folder, said = Path(env["TMPDIR"]), Path(env["MH_REQUEST"])
    try:
        text = said.read_text(encoding="utf-8")
        assert "Cork lost EUR 640k." in text and "Extra rent is EUR 40k." in text
        assert (folder / "deck.py").is_file()
        assert not list(folder.rglob("request.txt"))            # a script may pack that folder whole for the person
        ws.person_words = lambda: ["My name stays out.\nOnly 12 later words."]
        ws._scratch({})
        again = said.read_text(encoding="utf-8")
        assert again == "Only 12 later words."                  # the lines with a figure, and nothing else
        ws.person_words = lambda: ["No figure at all."]
        assert "MH_REQUEST" not in ws._scratch({"MH_REQUEST": "/of/another/chat"})
        assert not said.exists()
        ws.person_words = lambda: ["7 é" * 100_000]
        ws._scratch({})
        assert 150_000 < said.stat().st_size <= 200_000
    finally:
        import shutil
        shutil.rmtree(folder, True)


def test_the_agent_puts_the_persons_words_on_the_workspace(tmp_path):
    from meshpool_harness.agent.core import Agent
    a = Agent(str(tmp_path), mode="auto", profile="work")
    a._user_said = ["Sales reached EUR 8.9m."]
    env = a.ws._scratch({})
    folder = Path(env["TMPDIR"])
    try:
        assert "Sales reached EUR 8.9m." in Path(env["MH_REQUEST"]).read_text(encoding="utf-8")
    finally:
        import shutil
        shutil.rmtree(folder, True)


@pytest.mark.parametrize("repo", [False, True])
def test_the_persons_words_never_lie_in_a_project(tmp_path, monkeypatch, repo):
    """TMPDIR can point into the project: git and the cards of a turn's files would show what the person wrote."""
    import tempfile
    from meshpool_harness.core.tools import Workspace
    root = tmp_path / "proj" / "app"
    inside = (tmp_path / "proj" if repo else root) / "local-tmp"
    inside.mkdir(parents=True)
    root.mkdir(exist_ok=True)
    if repo:
        (tmp_path / "proj" / ".git").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(inside))
    ws = Workspace(str(root), str(tmp_path / "run"))
    ws.person_words = lambda: ["Cork lost EUR 640k."]
    folder = Path(ws._scratch({})["TMPDIR"])
    assert inside in folder.parents and not list((tmp_path / "proj").rglob("request.txt"))


def test_a_new_conversation_starts_without_the_words_of_the_last(tmp_path):
    from meshpool_harness.agent.core import Agent
    a = Agent(str(tmp_path), mode="auto", profile="work")
    a._user_said = ["Sales reached EUR 8.9m."]
    a.reset()
    a._user_said = [*a._user_said, "Rent is EUR 40k."]
    env = a.ws._scratch({})
    folder = Path(env["TMPDIR"])
    try:
        assert Path(env["MH_REQUEST"]).read_text(encoding="utf-8") == "Rent is EUR 40k."
    finally:
        import shutil
        shutil.rmtree(folder, True)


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
