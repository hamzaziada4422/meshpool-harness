"""PR 6, repairs of the first review: the footer reads what the look says, not what the files are called
(checks.footer)."""

import pytest

from meshpool_harness import checks as CK


@pytest.mark.parametrize("name", ["Q4. fixed costs.xlsx", "Still open: items.xlsx", "3. Fixed, still open: b.docx", "Not checked: x.docx"])
def test_a_file_is_not_counted_by_its_name(name):
    line = f"Checked: looked at {name}; "
    foot = lambda rest: CK.footer(line + rest)[0]  # noqa: E731
    assert foot("no problems found.") == "Checked · all good"
    assert foot("fixed 1 thing: placeholder text.") == "Checked · fixed 1 thing"
    assert foot("still open: placeholder text.") == "Checked · 1 to look at: placeholder text"
    assert foot(f"fixed 2 things: small text in a.pptx and in {name}; still open: 1 thing: low contrast in {name}.") == "Checked · fixed 2 things · 1 to look at"


def test_no_look_at_all_still_reads_not_checked():
    assert CK.footer("Checked: could not draw a.pptx and b.docx: LibreOffice is not installed.")[0] == "Not checked"
    assert CK.footer("Checked as a florist: fixed 2 things: the form and the contrast. Still open: no date picker.")[0] \
        == "Checked · fixed 2 things · 1 to look at: no date picker"


def test_a_look_that_was_made_counts_beside_a_check_that_could_not_run():
    """One check of two didn't run: "Not checked" stood there although the pages had been looked at."""
    look = "Checked: looked at report.docx; no problems found."
    assert CK.footer(look, {"line": "", "not_checked": ["the formulas"]})[0] == "Checked · 1 not checked"
    assert CK.footer("Checked: could not draw the pages.", {"line": "", "not_checked": ["the formulas"]})[0] == "Not checked"
    assert CK.footer("", {"line": "Not checked: the formulas.", "not_checked": ["the formulas"]})[0] == "Not checked"
