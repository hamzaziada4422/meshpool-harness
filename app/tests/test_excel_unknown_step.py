"""A step this tool doesn't have, beside one that moves cells: nothing is written, not even the half that could be done."""
from __future__ import annotations

from pathlib import Path

import pytest
from tests.test_excel_edit_breaker_r1 import _here, book  # noqa: F401 (the fixture shuts LibreOffice off)

from meshpool_harness.agent.office_mcp_server import edit_office_file

ROWS = [["Line", "Jan 27", "Feb 27"], ["Sales", 10, 11], ["Rent", 4, 4], ["Left", "=B2-B3", "=C2-C3"]]
COLUMN = {"op": "insert_columns", "sheet": "M", "column": "C"}
CELL = {"op": "set_cell", "sheet": "M", "cell": "C2", "value": 12}
ROLL = {"op": "roll_forward", "sheet": "M", "to": "Mar 27"}


@pytest.mark.parametrize("steps", [[COLUMN, CELL, {"op": "roll_forward", "sheet": "M"}], [COLUMN, CELL, ROLL], [ROLL, COLUMN, CELL], [{"op": "add_column", "sheet": "M", "column": "C"}, ROLL],
                                   [{"op": "delete_row", "sheet": "M", "row": 3}, {"sheet": "M"}], [COLUMN, "then roll it"]], ids=["last", "with to", "first", "by another name", "no op", "no step"])
def test_nothing_is_written(steps):
    book(M=ROWS)
    p = Path("b.xlsx")
    was = p.read_bytes()
    msg, bad = edit_office_file(str(p), steps, in_place=True)
    assert bad and p.read_bytes() == was and "Did not change b.xlsx" in msg and "unknown op" in msg and "None of the steps was done" in msg, msg
    assert "roll_forward" in msg or ROLL not in steps


def test_beside_steps_that_move_nothing_the_others_are_done():
    book(M=ROWS)
    msg, bad = edit_office_file("b.xlsx", [CELL, {"op": "roll_forward", "sheet": "M"}], in_place=True)
    assert not bad and "M!C2" in msg and "unknown op 'roll_forward'" in msg, msg
