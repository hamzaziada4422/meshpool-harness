"""Three faults found while finance people's cases were run in the app on 26 Dec 2026."""
import subprocess

from openpyxl import Workbook

from engines.sheets.qa import CHECK_SHEETS, hollow_checks
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import permrules, tools


def test_what_follows_the_script_reaches_it_and_the_permission_rules_see_it():
    argv = ["bash", "-c", 'printf "%s|%s" "$1" "$2"', "x", "a b.csv", "$(id)"]
    script = tools.shell_script(argv)
    assert subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout == "a b.csv|$(id)"     # was "|"
    assert any("a b.csv" in c for c in permrules.commands_of("shell", {"command": argv}))
    assert tools.shell_script(["bash", "-lc", "pytest -q"]) == "pytest -q" == tools.shell_script(["bash", "-c", "pytest -q", "x"])


def test_a_checks_sheet_is_known_in_other_languages():
    for name in ("Checks", "Contrôles", "Controlli", "Kontrollen", "Prüfungen", "Verificaciones", "التحقق"):
        assert CHECK_SHEETS.search(name), name
    for name in ("Market check", "Controlling", "Controls", "Control room", "Controllers"):
        assert not CHECK_SHEETS.search(name), name
    wb = Workbook()
    wb.active.title = "Contrôles"
    wb.active["A1"], wb.active["B1"] = "Bilan équilibré", '=IF(1=1,"OK","ERREUR")'
    en = Workbook()
    en.active.title = "Checks"
    en.active["A1"], en.active["B1"] = "Balance sheet balances", '=IF(1=1,"OK","ERROR")'
    assert len(hollow_checks(wb)) == len(hollow_checks(en))


def test_a_question_about_a_paper_is_not_told_to_make_one():
    a = Agent.__new__(Agent)
    for asked, file in (("What should a board paper for a refinancing cover?", False), ("Is a one-page memo to the board enough here?", False),
                        ("Can you make me a deck on churn?", True), ("Make a deck on churn. What is the trend?", True)):
        a._asked_text = asked
        assert a._asks_styled_file() is file, asked
