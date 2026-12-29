"""The sums that decide which choices a deck can advise."""
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402

REASON = "The reserve crew covers weekend deliveries."


def _notes(d):
    return [what for _, what in d.notes]


def test_a_breach_names_the_worked_values_and_only_choices_that_keep_every_limit(tmp_path):
    d = Deck()
    d.options("Rush", "Steady", "Staged", "Hold")
    d.limits([("work hours", "at most", "1200 - 80", {"Rush": "38 * 31", "Steady": 740, "Staged": 1120, "Hold": 0}),
              ("annual surplus", "at least", 0, {"Rush": 50, "Steady": 25, "Staged": "81 - 81", "Hold": "37 - 51"})])
    (n, fault), = d.save(tmp_path / "choices.pptx")
    assert n == 1
    assert all(word in fault for word in ('"Rush"', "work hours", "1,178", "at most 1,120", '"Steady"', '"Staged"', "every limit", "fifth entry"))
    assert '"Hold"' not in fault and not d.notes


def test_a_floor_and_a_cap_can_leave_no_choice(tmp_path):
    d = Deck()
    d.options("Rush", "Hold")
    d.limits([("annual surplus", "at least", "8 - 5", {"Rush": "13 - 20", "Hold": 8}),
              ("storage space", "at most", 12, {"Rush": 11, "Hold": 15})])
    (_, fault), = d.save(tmp_path / "none.pptx")
    assert "annual surplus is -7, at least 3" in fault and "none" in fault.lower()


@pytest.mark.parametrize("where", ["absent", "one page", "two pages", "hidden", "notes", "table"])
def test_a_reason_must_be_said_on_one_visible_page(tmp_path, where):
    d = Deck()
    d.options("Rush", "Steady")
    d.limits([("work hours", "at most", 14, {"Rush": 16, "Steady": 11}, REASON)])
    if where == "one page":
        d.cover("Reserve crew covers weekend shifts", "Dispatch review")
    elif where == "two pages":
        d.cover("Reserve crew", "Dispatch review")
        d.section("Weekend deliveries")
    elif where == "hidden":
        d.cover(REASON, "Dispatch review").slide._element.set("show", "0")
    elif where == "notes":
        p = d.cover("Dispatch plan for the weekend", "Dispatch review")
        p.slide.notes_slide.notes_text_frame.text = REASON
    elif where == "table":
        p = d.page("Dispatch plan for the weekend")
        p.compare(p.body, ["Rush", "Steady"], [("Schedule", REASON, "Keep the usual route")])
    assert d.save(tmp_path / "reason.pptx") == []
    if where in ("one page", "table"):
        assert d.notes == []
    else:
        note, = _notes(d)
        assert REASON in note and "page" in note


@pytest.mark.parametrize("bad", ["19 / 0", "round(8.5)", "1e308 * 10", float("nan"), True, None, [], "\ud800"])
def test_an_unusable_choice_and_a_missing_choice_only_make_remarks(tmp_path, capsys, bad):
    d = Deck()
    d.options("Rush", "Steady", "Hold")
    d.limits([("work hours", "at most", 23, {"Rush": bad, "Steady": 15})])
    path = tmp_path / "unknown.pptx"
    assert d.save(path) == [] and path.is_file()
    notes = _notes(d)
    assert len(notes) == 2 and all("work hours" in note for note in notes)
    assert sum('"Rush"' in note for note in notes) == sum('"Hold"' in note for note in notes) == 1
    assert "not checked" not in capsys.readouterr().out


def test_an_unknown_bound_never_makes_a_fault(tmp_path):
    d = Deck()
    d.options("Rush", "Steady")
    d.limits([("work hours", "at most", "pending", {"Rush": 19, "Steady": 12})])
    assert d.save(tmp_path / "unknown-bound.pptx") == []
    note, = _notes(d)
    assert "work hours" in note and "limit" in note


def test_an_unknown_choice_cannot_be_called_feasible_or_ruled_out(tmp_path):
    d = Deck()
    d.options("Rush", "Steady")
    d.limits([("work hours", "at most", 18, {"Rush": 24})])
    (_, fault), = d.save(tmp_path / "uncertain.pptx")
    assert '"Rush"' in fault and "24" in fault and "18" in fault
    assert "none" not in fault.lower() and '"Steady" keeps' not in fault
    note, = _notes(d)
    assert '"Steady"' in note


def test_names_ignore_case_and_outer_spaces_and_float_roundoff_keeps_the_limit(tmp_path):
    d = Deck()
    d.limits([("share of capacity", "at most", 0.6, {"rush": "0.2 + 0.4", " STEADY ": 0.5}),
              ("hours delivered", "at least", "20 / 2", {" RUSH ": 10, "steady": 10})])
    d.options(" Rush ", "Steady")
    assert d.save(tmp_path / "boundary.pptx") == [] and d.notes == []


def test_float_tolerance_does_not_hide_a_whole_unit_over_the_limit(tmp_path):
    d = Deck()
    d.options("Rush", "Steady")
    d.limits([("work hours", "at most", "9007199254740992", {"Rush": 9007199254740993, "Steady": 21})])
    (_, fault), = d.save(tmp_path / "whole-unit.pptx")
    assert "9,007,199,254,740,993, at most 9,007,199,254,740,992" in fault


def test_a_remark_with_unprintable_text_does_not_interrupt_save(tmp_path, capsys):
    d = Deck()
    d.options("Rush", "Steady")
    d.limits([("work hours", "at most", 14, {"Rush": 16, "Steady": 11}, "The reserve crew\ud800 can help.")])
    assert d.save(tmp_path / "odd-reason.pptx") == []
    note, = _notes(d)
    assert "The reserve crew" in note and note in capsys.readouterr().out


def test_conflicting_values_for_the_same_choice_only_make_a_remark(tmp_path):
    d = Deck()
    d.options("Rush", "Steady")
    d.limits([("work hours", "at most", 16, {"Rush": 15, " RUSH ": 18, "Steady": 12})])
    assert d.save(tmp_path / "conflicting.pptx") == []
    note, = _notes(d)
    assert '"Rush"' in note and "work hours" in note


def test_missing_limits_asks_once_and_an_empty_list_clears_the_remark(tmp_path, capsys):
    d = Deck()
    d.options("Rush", "Steady")
    for _ in range(2):
        assert d.save(tmp_path / "undeclared.pptx") == []
        note, = _notes(d)
        assert "material" in note and "d.limits([])" in note
        assert capsys.readouterr().out.count(note) == 1
    d.limits([])
    assert d.save(tmp_path / "unlimited.pptx") == [] and d.notes == []
    assert "d.limits" not in capsys.readouterr().out


def test_limits_without_options_asks_once_and_clears_when_options_are_given(tmp_path):
    d = Deck()
    d.limits([("work hours", "at most", 19, {"Rush": 18, "Steady": 13})])
    assert d.save(tmp_path / "unnamed.pptx") == []
    note, = _notes(d)
    assert "d.options()" in note
    d.options("Rush", "Steady")
    assert d.save(tmp_path / "named.pptx") == [] and d.notes == []


def test_saving_twice_reports_each_item_once_and_replacing_limits_clears_them(tmp_path, capsys):
    d = Deck()
    d.options("Rush", "Steady", "Hold")
    d.limits([("work hours", "at most", 14, {"Rush": 16, "Steady": 11})])
    for _ in range(2):
        (_, fault), = d.save(tmp_path / "repeat.pptx")
        note, = _notes(d)
        out = capsys.readouterr().out
        assert out.count(fault) == out.count(note) == 1
    d.limits([("work hours", "at most", 16, {"Rush": 16, "Steady": 11, "Hold": 9})])
    assert d.save(tmp_path / "corrected.pptx") == [] and d.notes == []
    out = capsys.readouterr().out
    assert fault not in out and note not in out


@pytest.mark.parametrize("bad", [(), [{}], [("hours", "under", 7, {})], [("hours", "at most", 7, [])], [("hours", "at most", 7)]])
def test_bad_entry_shape_has_a_working_example(bad):
    d = Deck()
    with pytest.raises(ValueError, match=r'd\.limits\(\[\(.+"at most".+\{.+\}'):
        d.limits(bad)


@pytest.mark.parametrize("reason", ["12", "\u2014", "2.1-0.4"])
def test_a_reason_without_words_is_no_reason(tmp_path, reason):
    d = Deck()
    d.options("Rush", "Steady")
    d.limits([("work hours", "at most", 14, {"Rush": 16, "Steady": 11}, reason)])
    assert [w for _, w in d.save(tmp_path / "deck.pptx") if "breaks a limit" in w]
