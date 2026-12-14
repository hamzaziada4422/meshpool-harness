"""0.0.34: a one-line description holding a colon (as Claude Code writes them) is read without a warning."""
from meshpool_harness import skills as S


def test_colon_in_plain_description_is_valid():
    t = "---\nname: daily-plan\ndescription: Plan the day: what to do, in what order.\n---\n\n# Daily plan\n"
    assert S.front_ok(t) == (True, "")
    assert S.parse(t)[0]["description"].startswith("Plan the day: what to do")


def test_really_broken_front_matter_still_flagged():
    ok, why = S.front_ok("---\nname: x\ndescription: [unclosed\n---\nbody\n")
    assert not ok and why


def test_loaded_skill_is_not_logged_as_skipped(capsys):
    S._LOGGED.clear()
    S._note_problem("x", "/tmp/x/SKILL.md", "reason", "d1", loaded=True)
    S._note_problem("y", "/tmp/y/SKILL.md", "reason", "d2", loaded=False)
    err = capsys.readouterr().err
    assert "Read the skill x" in err and "Skipped the skill y" in err
