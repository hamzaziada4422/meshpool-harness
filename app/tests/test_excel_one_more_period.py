"""Somebody asks for one more month, quarter or year. No single step does it (the one that did was taken out on 1 Jan 2027: 19 of 152 new workbooks were
wrong and it said nothing). The model does it with the steps there are, as the guide says, and nothing offers a step that isn't there."""
from __future__ import annotations

import json
from pathlib import Path

import openpyxl
import pytest

from meshpool_harness.agent import office_mcp_server as OM
from tests.edit_books import edit, formulas, make, shown
from tests.test_look_review import Model, agent, call, text_of
from tests.test_phase2_routes import OfficeMCP, chat, offline  # noqa: F401 (fixtures: a chat of its own, nothing outside)

APP = Path(__file__).resolve().parents[1]
GUIDES = ["defaults/skills/excel-model-edit/SKILL.md", "defaults/skills/office-edit-helpers/SKILL.md", "defaults/skills/finance-three-statement-model/SKILL.md",
          "engines/office_kits/excel/EDITING_MODELS.md", "engines/office_kits/excel/PLAYBOOK.md", "engines/office_kits/excel/STANDARDS.md"]
YEAR = [[2028], ["=D2*(1+Inputs!$B$2)"], ["=E2*Inputs!$B$3"], [-5], ["=SUM(E3:E4)"], ["=-E5*Inputs!$B$4"], ["=E5+E6"]]
PRE = "mcp__meshpool_office__"


class Excel(OfficeMCP):
    """Every tool of the office server is offered, as in a chat about a workbook."""

    def schemas(self):
        return [{"type": "function", "function": {"name": PRE + k, "description": t.description, "parameters": t.schema}} for k, t in self.tools.items()]


def test_the_model_adds_a_year_with_the_steps_there_are(chat, monkeypatch):  # noqa: F811
    proj = chat["proj"]
    p = make("appendix", proj)
    was = {c: shown(p, "Model", c) for c in (f"{c}{r}" for c in "BCD" for r in range(2, 8))}
    steps = [{"op": "insert_columns", "sheet": "Model", "column": "E"}, {"op": "set_range", "sheet": "Model", "start": "E1", "values": YEAR},
             {"op": "set_cell", "sheet": "Summary", "cell": "B2", "value": "=SUM(Model!B7:E7)"}]
    answer = "2028 is in column E of Model. Summary!B2 adds up to 2028 now; Summary!B1 is still net income of 2027, and the chart ends in 2027."
    m = Model(monkeypatch, [call(PRE + "excel_map", {"path": p.name}, "a1"), call(PRE + "edit_office_file", {"path": p.name, "operations": steps, "in_place": True}, "a2"),
                            call(PRE + "excel_audit", {"path": p.name}, "a3"), answer])
    a, _ = agent(proj)
    a.mcp, a.chat_mode = Excel(proj, chat["chat"]), True                 # as the app starts it for a person
    a.send(f"Roll the model in {p.name} forward by one year")
    offered = json.dumps(m.bodies[0], ensure_ascii=False)
    assert PRE + "edit_office_file" in {t["function"]["name"] for t in m.bodies[0]["tools"]} and "roll_forward" not in offered
    assert [n for n, _ in a.mcp.calls] == ["excel_map", "edit_office_file", "excel_audit"]
    out = [text_of(x) for x in a.messages if x.get("role") == "tool"]
    assert "Changed " in out[1] and "Summary!B2 [Sum]: =SUM(Model!B7:D7)" in out[1], out[1]
    assert {c: shown(p, "Model", c) for c in was} == pytest.approx(was)
    sales = 100 * 1.1 ** 3
    net = (sales * .3 - 5) * .75
    assert shown(p, "Model", "E2") == pytest.approx(sales) and shown(p, "Model", "E7") == pytest.approx(net)
    assert shown(p, "Summary", "B2") == pytest.approx(sum(was[f"{c}7"] for c in "BCD") + net) and shown(p, "Summary", "B1") == pytest.approx(was["D7"])
    assert text_of(a.messages[-1]).startswith(answer)


def test_the_guide_says_how_and_promises_no_step():
    for f in GUIDES:
        assert "roll_forward" not in (APP / f).read_text(encoding="utf-8"), f
    text = (APP / GUIDES[0]).read_text(encoding="utf-8")
    part = text.partition("**One more month, quarter or year.**")[2].partition("\n\n")[0]
    assert all(w in part for w in ("every sheet", "`set_range`", "old figures", "`excel_audit`", "model's end")), part


@pytest.mark.parametrize("op", ["roll_forward", "roll", "add_period"])
def test_a_step_that_isnt_there_is_said_and_changes_nothing(tmp_path, op):
    p = make("appendix", tmp_path)
    was = p.read_bytes()
    msg, bad = OM.edit_office_file(str(p), [{"op": op, "periods": 1}], in_place=True)
    assert bad and op in msg and "insert_columns" in msg and p.read_bytes() == was and "roll" not in OM.XLSX_OPS, msg


def test_a_year_put_in_leaves_what_ended_before_it(tmp_path):
    """Why the guide says to look: a total that ended on the last year still does, and the chart too."""
    p = make("appendix", tmp_path)
    edit(p, {"op": "insert_columns", "sheet": "Model", "column": "E"}, {"op": "set_range", "sheet": "Model", "start": "E1", "values": YEAR})
    assert formulas(p)["Summary", "B2"] == "=SUM(Model!B7:D7)" and openpyxl.load_workbook(p).defined_names["net"].attr_text == "Model!$B$7:$D$7"
