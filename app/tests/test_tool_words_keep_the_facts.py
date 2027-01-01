"""The descriptions of the office tools and the Excel guides were shortened (1 Jan 2027). What a model does otherwise without the sentence has to stay in them."""
from pathlib import Path

import pytest

from meshpool_harness.agent import office_mcp_server as S

SKILLS = Path(__file__).resolve().parents[1] / "defaults" / "skills"


@pytest.mark.parametrize("tool, facts", [
    ("fetch_financials", ("never guessed", "in a copy", "`map`", "`pages` optional")), ("revise_slides", ("`slides`: their numbers, optional",)), ("make_deck", ("brief_ok",)),
    ("deck_fill", ("the template is never changed",)), ("convert_document", ("`output`",)), ("find_icon", ("open-licence",)), ("read_document", ("absolute",))])
def test_a_tool_says_what_changes_how_it_is_called(tool, facts):
    said = S.TOOLS[tool][1]
    assert not [f for f in facts if f not in said], said


@pytest.mark.parametrize("skill, facts", [
    ("excel-model-edit", ("Row or column in or out", "leave the others")), ("excel-model", ("keeps its size when the data grows", "do not patch the saved workbook cell by cell"))])
def test_a_guide_keeps_its_warnings(skill, facts):
    said = (SKILLS / skill / "SKILL.md").read_text("utf-8")
    assert not [f for f in facts if f not in said]


def test_both_guides_say_the_same_on_telling_how_a_file_was_built():
    rule = "How the files were built: only if asked or needed."
    assert all(rule in (SKILLS / s / "SKILL.md").read_text("utf-8") for s in ("excel-model", "finance-work"))
