"""Slide masters and layouts (0.0.35): read_slide_masters lists the deck's masters, their layouts and the shapes on each;
edit_slide_master adds, changes or deletes shapes there, so a footer, logo text, colour band or title font changes on
every slide at once. Deleting a master shape asks first. No network, no model calls, no Office."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import office_live as OL  # noqa: E402
from meshpool_harness.core.tools import ToolError  # noqa: E402

OFFICE = Path(__file__).resolve().parents[1] / "meshpool_harness" / "office"
NODE = shutil.which("node")


def test_the_tools_are_powerpoint_only_and_the_read_is_a_read():
    assert {"read_slide_masters", "edit_slide_master"} <= set(OL.names("PowerPoint"))
    for h in ("Excel", "Word"):
        assert "edit_slide_master" not in OL.names(h) and "read_slide_masters" not in OL.names(h)
    assert "read_slide_masters" in OL.READS and "edit_slide_master" not in OL.READS
    assert "edit_slide_master" in OL.GUIDE["PowerPoint"]
    with pytest.raises(ToolError, match="missing required argument 'master_id'"):
        OL.parse("edit_slide_master", '{"edits": [{"action": "add"}]}', "PowerPoint")
    a = OL.parse("edit_slide_master", json.dumps({"master_id": "m1", "layout_id": "l2", "edits": [
        {"action": "add", "shape_type": "rectangle", "left": 0, "top": 0, "width": 960, "height": 12, "fill": "#1F4E79"}]}),
        "PowerPoint")
    assert a["edits"][0]["shape_type"] == "rectangle"


@pytest.mark.parametrize("edits,why", [
    ([], "a list of 1 to 100"),
    ([{"action": "add"}] * 101, "a list of 1 to 100"),
    (["footer"], "needs action add, update or delete"),
    ([{"action": "move"}], "needs action add, update or delete"),
    ([{"action": "update", "bold": True}], r"edit 1 \(update\) needs shape_id"),
    ([{"action": "add"}, {"action": "delete"}], r"edit 2 \(delete\) needs shape_id"),
    ([{"action": "add", "fill": "navy"}], "fill 'navy' is not a hex colour"),
    ([{"action": "update", "shape_id": "4", "font_color": "#12345"}], "font_color '#12345' is not a hex colour"),
])
def test_a_master_edit_that_cannot_work_gets_a_fix_before_the_panel_sees_it(edits, why):
    with pytest.raises(ToolError, match=why):
        OL._check("edit_slide_master", {"master_id": "m1", "edits": edits})


def test_a_good_master_edit_passes_and_none_is_a_colour():
    OL._check("edit_slide_master", {"master_id": "m1", "edits": [
        {"action": "add", "shape_type": "line", "line_color": "1f4e79", "fill": "none"},
        {"action": "update", "shape_id": "3", "font_color": "#FFFFFF"},
        {"action": "delete", "shape_id": "9"}]})


def test_the_confirm_card_says_what_changes_and_what_goes():
    one = {"master_id": "2147483648", "edits": [{"action": "delete", "shape_id": "5"}]}
    assert OL.summary("edit_slide_master", one) == "edit master 2147483648: 1 change, deleting 1 shape"
    two = {"master_id": "m1", "layout_id": "Title and Content",
           "edits": [{"action": "add"}, {"action": "update", "shape_id": "2"}]}
    assert OL.summary("edit_slide_master", two) == "edit layout Title and Content: 2 changes"


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_panel_asks_only_before_a_master_shape_is_deleted():
    js = f"""
    const t = require({json.dumps(str(OFFICE / "tools.js"))});
    const r = e => t.risky("edit_slide_master", {{master_id: "m1", edits: e}});
    console.log(JSON.stringify({{
      risky: [r([{{action: "delete", shape_id: "4"}}]), r([{{action: "add"}}, {{action: "delete", shape_id: "4"}}]),
              r([{{action: "add"}}, {{action: "update", shape_id: "2"}}]), r(undefined)],
      reads: [t.MPT_READS.has("read_slide_masters"), t.MPT_READS.has("edit_slide_master")]}}));
    """
    out = json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, timeout=30, check=True).stdout)
    assert out["risky"] == [True, True, False, False]
    assert out["reads"] == [True, False]


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_panel_runs_master_tools_in_powerpoint_only():
    js = f"""
    const t = require({json.dumps(str(OFFICE / "tools.js"))});
    const msg = (h, n) => t.MPTools.run(h, n, {{master_id: "m1", edits: [{{action: "add"}}]}}).then(() => "ok", e => e.message);
    Promise.all([msg("PowerPoint", "read_slide_masters"), msg("PowerPoint", "edit_slide_master"),
                 msg("Excel", "edit_slide_master"), msg("Word", "read_slide_masters")]).then(r => console.log(JSON.stringify(r)));
    """
    out = json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, timeout=30, check=True).stdout)
    assert not any("does not work in" in m for m in out[:2]), out
    assert out[2:] == ["edit_slide_master does not work in Excel.", "read_slide_masters does not work in Word."]
