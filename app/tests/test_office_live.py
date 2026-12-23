"""Live document editing through the Office panel (agent/office_live.py, 0.0.35): the agent's document tools, the
bridge that waits for the panel, POST /api/agent/<id>/office, and the panel's pure helpers (office/tools.js).
No network, no model calls, no Office."""
import io
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import office_live as OL  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import tools as T  # noqa: E402
from meshpool_harness.core.tools import ToolError  # noqa: E402

OFFICE = Path(__file__).resolve().parents[1] / "meshpool_harness" / "office"
FIRST = "[I am in Excel, using the meshpool panel. Answer in this chat; do not create files unless I ask.]\n\nAdd a total"


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.delenv("MH_OFFICE_LIVE", raising=False)
    monkeypatch.delenv("MH_OFFICE_OP_TIMEOUT_S", raising=False)


class _Rec:
    def __init__(self):
        self.events = []

    def emit(self, ev):
        self.events.append(ev)


def _op(rec, limit=5):
    end = time.time() + limit
    while time.time() < end:
        for e in rec.events:
            if e.get("type") == "office_op":
                return e
        time.sleep(0.02)
    raise AssertionError("no office_op came")


def test_host_of_reads_only_the_panels_own_opening():
    assert OL.host_of(FIRST) == "Excel"
    assert OL.host_of("[I am in PowerPoint, using the meshpool panel. x]") == "PowerPoint"
    assert OL.host_of("[I am in Word, using the meshpool panel.") == "Word"
    assert OL.host_of("I am in Excel, using the meshpool panel.") == ""          # no bracket: not the panel
    assert OL.host_of("[I am in Office, using the meshpool panel.]") == ""
    assert OL.host_of("") == "" and OL.host_of(None) == ""


def test_each_host_gets_its_own_tools_and_names_do_not_clash():
    xl, pp, wd = (set(OL.names(h)) for h in ("Excel", "PowerPoint", "Word"))
    assert {"set_cell_range", "modify_workbook_structure", "modify_sheet_structure", "get_cell_ranges"} <= xl
    assert {"edit_slide_xml", "add_slide", "delete_slides", "duplicate_slide", "verify_slides"} <= pp
    assert {"edit_paragraphs", "search_replace", "set_track_changes", "get_paragraph_ooxml"} <= wd
    assert (xl & pp) == (xl & wd) == (pp & wd) == {"execute_office_js", "insert_image"}   # one name, per-host schema
    assert all("execute_office_js" in s for s in (xl, pp, wd))
    assert not (OL.ALL & set(T.SCHEMAS))                                    # never shadows a classic tool
    assert OL.READS < OL.ALL and "set_cell_range" not in OL.READS and "get_cell_ranges" in OL.READS
    for h in OL.HOSTS:
        for s in OL.schemas(h):
            f = s["function"]
            assert s["type"] == "function" and f["description"] and f["parameters"]["type"] == "object"
            assert set(f["parameters"].get("required", [])) <= set(f["parameters"]["properties"])
    assert OL.names("Outlook") == [] and OL.schemas("") == []


def test_checks_give_the_model_a_fix():
    with pytest.raises(ToolError, match="non-empty list of rows"):
        OL._check("set_cell_range", {"range": "A1", "cells": []})
    with pytest.raises(ToolError, match="non-empty list of rows"):
        OL._check("set_cell_range", {"range": "A1", "cells": [[]]})
    with pytest.raises(ToolError, match="20,000"):
        OL._check("set_cell_range", {"cells": [[{"value": 1}] * 200] * 101})
    with pytest.raises(ToolError, match="find and replace"):
        OL._check("edit_slide_xml", {"slide_index": 0})
    with pytest.raises(ToolError, match="edits"):
        OL._check("edit_paragraphs", {"edits": "replace it"})
    with pytest.raises(ToolError, match="code is empty"):
        OL._check("execute_office_js", {"code": "  "})
    with pytest.raises(ToolError, match="object"):
        OL._check("get_cell_ranges", ["A1"])
    ok = {"sheetId": 1, "range": "A1", "cells": [[{"value": "x"}]]}
    assert OL._check("set_cell_range", ok) is ok


def test_result_shape_errors_and_cut():
    assert OL._shape({"ok": True, "result": {"a": 1}}) == '{"a":1}'
    assert OL._shape({"ok": True, "result": "plain"}) == "plain"
    assert OL._shape({"ok": True, "result": ""}) == "Done."
    with pytest.raises(ToolError, match="Sheet not found"):
        OL._shape({"ok": False, "error": "Sheet not found: 9"})
    with pytest.raises(ToolError, match="did not say why"):
        OL._shape({"ok": False})
    big = OL._shape({"ok": True, "result": "x" * (OL.MAX_RESULT + 10)})
    assert big.startswith("x" * 100) and "[cut: the result had" in big and len(big) < OL.MAX_RESULT + 300


def test_summary_says_exactly_what_a_delete_or_structure_step_does():
    """The panel's confirm card shows the summary: it names the rows, sheet or slides, whatever the model explained."""
    assert OL.summary("modify_sheet_structure", {"sheetId": 1, "operation": "delete", "dimension": "rows", "reference": "5"}) == "delete rows 5 on sheet 1"
    assert OL.summary("modify_sheet_structure", {"sheetId": 2, "operation": "delete", "dimension": "rows", "reference": "5", "count": 3}) == "delete rows 5 to 7 on sheet 2"
    assert OL.summary("modify_sheet_structure", {"sheetId": 1, "operation": "insert", "dimension": "columns", "reference": "C", "count": 2}) == "insert columns 2 from C on sheet 1"
    assert OL.summary("modify_workbook_structure", {"operation": "delete", "sheetId": 2}) == "delete sheet 2"
    assert OL.summary("delete_slides", {"slide_indices": [0, 4], "explanation": "Tidy up"}) == "delete slides 1, 5 (Tidy up)"
    assert OL.summary("execute_office_js", {"code": "x"}) == "run Office.js code it wrote"
    assert OL.summary("clear_cell_range", {"sheetId": 1, "range": "A1:B9", "clearType": "all"}) == "clear all of A1:B9 on sheet 1"
    assert OL.summary("edit_paragraphs", {"edits": [{"action": "delete"}] * 4 + [{"action": "replace"}]}) == "edit 5 paragraphs, deleting 4"
    assert OL.summary("modify_sheet_structure", {"sheetId": 1, "operation": "delete", "count": "x"}) == "delete rows on sheet 1"
    assert OL.summary("delete_slides", {"slide_indices": "3"}) == "delete slides"


def test_summary_is_short_and_says_where():
    assert OL.summary("set_cell_range", {"range": "D1:D9"}) == "set cell range: D1:D9"
    assert OL.summary("edit_slide_xml", {"slide_index": 2}) == "edit slide xml: slide 3"
    assert OL.summary("set_cell_range", {"explanation": "Add totals", "range": "A1"}) == "Add totals"
    assert len(OL.summary("get_cell_ranges", {"ranges": ["A1:Z999"] * 9})) <= 80


def test_run_waits_for_the_panel_and_returns_its_result():
    rec = _Rec()
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("r", OL.run(
        rec, "set_cell_range", {"sheetId": 1, "range": "D1", "cells": [[{"value": "Total"}]]}, "Excel")), daemon=True)
    t.start()
    ev = _op(rec)
    assert ev["tool"] == "set_cell_range" and ev["host"] == "Excel" and ev["write"] is True
    assert ev["args"]["range"] == "D1" and ev["summary"] == "set cell range: D1"
    assert OL.bridge(rec).open_ids() == [ev["id"]]
    time.sleep(0.3)
    assert t.is_alive()                                           # it waits for the document
    OL.bridge(rec).answer(ev["id"], {"ok": True, "result": {"written": "Sheet1!D1"}})
    t.join(5)
    assert json.loads(box["r"]) == {"written": "Sheet1!D1"}
    assert {"type": "office_op_done", "id": ev["id"], "ok": True} in rec.events
    assert OL.bridge(rec).open_ids() == []
    with pytest.raises(ValueError, match="no longer waiting"):
        OL.bridge(rec).answer(ev["id"], {"ok": True})


def test_run_reports_a_failed_step_and_a_read_is_not_a_write():
    rec = _Rec()
    box = {}

    def go():
        try:
            OL.run(rec, "get_cell_ranges", {"sheetId": 4, "ranges": ["A1"]}, "Excel")
        except ToolError as e:
            box["err"] = str(e)
    t = threading.Thread(target=go, daemon=True)
    t.start()
    ev = _op(rec)
    assert ev["write"] is False
    OL.bridge(rec).answer(ev["id"], {"ok": False, "error": "There is no sheet 4. The workbook has 2 sheets."})
    t.join(5)
    assert box["err"].startswith("There is no sheet 4")


def test_run_refuses_another_hosts_tool_without_asking_the_panel():
    rec = _Rec()
    with pytest.raises(ToolError, match="works in PowerPoint, and this chat is in Excel"):
        OL.run(rec, "edit_slide_xml", {"slide_index": 0, "xml": "<p:sld/>"}, "Excel")
    assert rec.events == []


def test_run_gives_up_when_the_panel_is_gone(monkeypatch):
    monkeypatch.setattr(OL, "timeout_s", lambda: 0.3)
    rec = _Rec()
    with pytest.raises(ToolError, match="did not answer within"):
        OL.run(rec, "get_workbook_info", {}, "Excel")
    assert rec.events[-1] == {"type": "office_op_done", "id": rec.events[0]["id"], "ok": False}
    assert OL.bridge(rec).open_ids() == []


def test_run_stops_on_stop():
    rec = _Rec()
    stop = {"on": False}
    box = {}

    def go():
        try:
            OL.run(rec, "get_workbook_info", {}, "Excel", stopped=lambda: stop["on"])
        except ToolError as e:
            box["err"] = str(e)
    t = threading.Thread(target=go, daemon=True)
    t.start()
    _op(rec)
    stop["on"] = True
    t.join(5)
    assert not t.is_alive() and "Stopped" in box["err"]


def test_timeout_setting(monkeypatch):
    assert OL.timeout_s() == 600.0
    monkeypatch.setenv("MH_OFFICE_OP_TIMEOUT_S", "1")
    assert OL.timeout_s() == 5.0                                    # never shorter than a slow sync
    monkeypatch.setenv("MH_OFFICE_OP_TIMEOUT_S", "x")
    assert OL.timeout_s() == 600.0


def _names(a):
    return {s["function"]["name"] for s in a.tool_schemas()}


def test_panel_chats_get_the_document_tools_and_others_do_not(tmp_path, monkeypatch):
    a = Agent(str(tmp_path), mode="ask", profile="work")
    assert not (_names(a) & OL.ALL)                                 # a plain chat: no document tools
    a.messages.append({"role": "user", "content": FIRST})
    assert a._office_live_host() == "Excel"
    got = _names(a)
    assert set(OL.names("Excel")) <= got and "edit_slide_xml" not in got
    a.plan = True
    got = _names(a)
    assert "get_cell_ranges" in got and "set_cell_range" not in got  # planning only reads
    b = Agent(str(tmp_path), mode="ask", profile="work")
    b.messages.append({"role": "user", "content": [{"type": "text", "text": FIRST.replace("Excel", "Word")}]})
    assert b._office_live_host() == "Word" and "edit_paragraphs" in _names(b)
    monkeypatch.setenv("MH_OFFICE_LIVE", "0")
    c = Agent(str(tmp_path), mode="ask", profile="work")
    c.messages.append({"role": "user", "content": FIRST})
    assert c._office_live_host() == "" and not (_names(c) & OL.ALL)


def test_a_panel_chat_edits_the_open_file_not_a_copy_on_disk(tmp_path, monkeypatch):
    """In Excel, Word or PowerPoint the work is done in the open document: no office_task builds and none of the office
    server's file tools (LibreOffice recalculation, conversion, renders); the reader stays for attached files."""
    def fn(n):
        return {"type": "function", "function": {"name": n, "parameters": {"type": "object", "properties": {}}}}
    on_disk = ["office_task", "mcp__meshpool_office__edit_office_file", "mcp__meshpool-office__convert_document"]
    a = Agent(str(tmp_path), mode="ask", profile="work")
    monkeypatch.setattr(a, "_tool_schemas", lambda: [fn(n) for n in ["read_file", *on_disk,
                                                                      "mcp__meshpool_office__read_document"]])
    assert set(on_disk) <= _names(a)                                # a plain chat keeps them
    a.messages.append({"role": "user", "content": FIRST})
    got = _names(a)
    assert not (set(on_disk) & got) and {"read_file", "mcp__meshpool_office__read_document"} <= got
    assert "set_cell_range" in got
    assert "no LibreOffice" in OL.GUIDE["Excel"] and "Do not ask the user before a change" in OL.GUIDE["Excel"]


def test_a_delegate_or_grader_never_edits_the_document(tmp_path):
    a = Agent(str(tmp_path), mode="ask", profile="work")
    a.messages.append({"role": "user", "content": FIRST})
    a._delegate_depth = 1
    assert a._office_live_host() == ""
    g = Agent(str(tmp_path), mode="ask", profile="work")
    g.messages.append({"role": "user", "content": FIRST})
    g._is_grader = True
    assert g._office_live_host() == ""


def _script(agent, replies):
    seq = list(replies)

    def fake(base, key, body, stream):
        return {"choices": [{"message": seq.pop(0), "finish_reason": "stop"}], "usage": {}}, False
    agent._post = fake


def _call(name, args, cid="c1"):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def test_the_agent_edits_through_the_panel_without_a_server_prompt(tmp_path):
    events = []
    a = Agent(str(tmp_path), emit=events.append, mode="ask", profile="work")
    a.interactive = True
    _script(a, [_call("set_cell_range", {"sheetId": 1, "range": "D1", "cells": [[{"formula": "=B2*2"}]]}),
                {"role": "assistant", "content": "Added the total in D1."}])
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("r", a.send(FIRST)), daemon=True)
    t.start()
    end = time.time() + 10
    while time.time() < end and not a.office_open_ops():
        time.sleep(0.02)
    ops = a.office_open_ops()
    assert len(ops) == 1
    assert not [e for e in events if e.get("type") == "approval"]   # the panel asks, not the server
    op = next(e for e in events if e.get("type") == "office_op")
    assert op["id"] == ops[0] and op["args"]["cells"] == [[{"formula": "=B2*2"}]]
    a.office_result(op["id"], {"ok": True, "result": {"written": "Sheet1!D1", "values": [[84]]}})
    t.join(10)
    assert box["r"] == "Added the total in D1."
    out = [m["content"] for m in a.messages if m["role"] == "tool"][0]
    assert '"written":"Sheet1!D1"' in out
    first_user = next(m for m in a.messages if m["role"] == "user")
    assert OL.GUIDE["Excel"][:40] in str(first_user["content"])      # how to work in the document, once
    with pytest.raises(ValueError):
        a.office_result(op["id"], {"ok": True})


def test_the_session_and_its_view_carry_the_open_steps(tmp_path):
    from meshpool_harness.ui import agent_api as API
    s = API.Session.__new__(API.Session)

    class _A:
        def __init__(self):
            self.got = None

        def office_result(self, op, payload):
            self.got = (op, payload)
    s.agent = _A()
    s.office_result("op-1", {"ok": True, "result": 1})
    assert s.agent.got == ("op-1", {"ok": True, "result": 1})
    s.agent = object()
    with pytest.raises(ValueError):
        s.office_result("op-1", {"ok": True})


def _office_body(path, payload, headers=None):
    from meshpool_harness.ui import server as S
    h = S.OfficeHandler.__new__(S.OfficeHandler)
    raw = json.dumps(payload).encode()
    h.path, h.rfile = path, io.BytesIO(raw)
    h.headers = dict(headers or {}, **{"Content-Length": str(len(raw))})
    return h._json()


def test_the_panel_listener_narrows_a_step_result():
    got = _office_body("/api/agent/x/office", {"op": "op-" + "a" * 90, "ok": "yes", "result": {"v": [[1]]},
                                                "error": "e" * 5000, "since": 4, "workdir": "/"})
    assert got == {"op": "op-" + "a" * 61, "ok": False, "result": {"v": [[1]]}, "error": "e" * 4000, "since": 4}
    assert _office_body("/api/agent/x/office", {"op": "op-1", "ok": True})["ok"] is True
    rep = _office_body("/api/agent/x/reply", {"question_id": "q1", "answers": [{"selected": ["Q3"]}], "x": 1})
    assert rep["question_id"] == "q1" and rep["answers"] == [{"selected": ["Q3"]}] and "x" not in rep


def test_the_panel_listener_refuses_a_huge_body():
    from meshpool_harness.ui import server as S
    h = S.OfficeHandler.__new__(S.OfficeHandler)
    h.path, h.rfile = "/api/agent/x/office", io.BytesIO(b"{}")
    h.headers = {"Content-Length": str(S.OfficeHandler.MAX_RESULT + 1)}
    with pytest.raises(ValueError, match="too large"):
        h._json()


def test_the_panel_ships_its_tools_and_zip_reader():
    from meshpool_harness.ui import server as S
    assert S.OfficeHandler._FILES.fullmatch("/office/tools.js")
    assert S.OfficeHandler._FILES.fullmatch("/office/jszip.min.js")
    html = (OFFICE / "taskpane.html").read_text("utf-8")
    assert html.index("jszip.min.js") < html.index("tools.js")
    assert 'id="undoAll"' in html and 'id="editMode"' in html


NODE = shutil.which("node")


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_tools_js_pure_helpers():
    js = r"""
const t = require(process.argv[1]);
const out = {};
out.col = [t.colNum("A"), t.colNum("Z"), t.colNum("AA"), t.colName(1), t.colName(28), t.colName(703)];
out.parse = t.parseRange("Sheet1!B2:D5");
out.bare = t.bareAddress("'My Sheet'!A1:B2");
out.cell = [t.cellInput({value: 3}), t.cellInput({formula: "=A1+1"}), t.cellInput({value: "=x"})];
out.guard = t.guardFormulas([["=WEBSERVICE(\"http://x\")", "=SUM(A1:A2)"]]);
out.edits = t.applyEdits("<a>one</a><b>two</b>", [{find: "one", replace: "1"}]);
try { t.applyEdits("<a>x</a><a>x</a>", [{find: "x", replace: "y"}]); out.dup = "no error"; }
catch (e) { out.dup = String(e.message || e); }
try { t.applyEdits("<a/>", [{find: "zzz", replace: "y"}]); out.miss = "no error"; }
catch (e) { out.miss = String(e.message || e); }
out.amp = t.fixAmpersands("<a:t>R&D &amp; ops &#38; &lt;</a:t>");
out.overlap = [t.overlapArea({left:0,top:0,width:10,height:10},{left:5,top:5,width:10,height:10}),
               t.overlapArea({left:0,top:0,width:1,height:1},{left:5,top:5,width:1,height:1})];
out.risky = [t.risky("modify_workbook_structure", {operation: "delete"}), t.risky("get_cell_ranges", {}),
             t.risky("delete_slides", {}), t.risky("set_cell_range", {allow_overwrite: true})];
out.asks = Object.fromEntries([
  ["code_writes", t.risky("execute_office_js", {code: "context.workbook.worksheets.getItem('A').getRange('A1').values=[[1]]"})],
  ["code_deletes", t.risky("execute_office_js", {code: "sheet.getRange('5:5').delete('Up')"})],
  ["code_clears", t.risky("execute_office_js", {code: "r.clear(); await context.sync()"})],
  ["clear_formats", t.risky("clear_cell_range", {clearType: "formats"})],
  ["clear_contents", t.risky("clear_cell_range", {})],
  ["insert_rows", t.risky("modify_sheet_structure", {operation: "insert"})],
  ["delete_chart", t.risky("modify_object", {operation: "delete"})],
  ["new_sheet", t.risky("modify_workbook_structure", {operation: "create"})],
  ["one_para_deleted", t.risky("edit_paragraphs", {edits: [{action: "delete", paragraph_index: 2}]})],
  ["para_replaced", t.risky("edit_paragraphs", {edits: [{action: "replace", paragraph_index: 2, text: "x"}]})],
  ["text_removed", t.risky("search_replace", {find: "DRAFT", replace: ""})],
  ["text_replaced", t.risky("search_replace", {find: "2025", replace: "2026"})],
  ["shape_removed", t.risky("edit_slide_xml", {edits: [{find: "<p:sp><p:nvSpPr/></p:sp>", replace: ""}]})],
  ["shape_moved", t.risky("edit_slide_xml", {edits: [{find: '<a:off x="1"/>', replace: '<a:off x="2"/>'}]})],
  ["whole_slide", t.risky("edit_slide_xml", {xml: "<p:sld/>"})],
  ["text_edit", t.risky("edit_slide_text", {})], ["dup_slide", t.risky("duplicate_slide", {})]]);
out.reads = t.MPT_READS.has("get_cell_ranges") && !t.MPT_READS.has("set_cell_range");
console.log(JSON.stringify(out));
"""
    r = subprocess.run([NODE, "-e", js, str(OFFICE / "tools.js")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout.strip().splitlines()[-1])
    assert o["col"] == [1, 26, 27, "A", "AB", "AAA"]
    assert o["bare"] == "A1:B2"
    assert o["edits"] == "<a>1</a><b>two</b>"
    assert "2" in o["dup"] or "more than once" in o["dup"] or "unique" in o["dup"]
    assert o["miss"] != "no error"
    assert "R&amp;D" in o["amp"] and "&amp;amp;" not in o["amp"] and "&#38;" in o["amp"] and "&lt;" in o["amp"]
    assert o["overlap"][0] == 25 and o["overlap"][1] == 0
    assert o["risky"][0] is True and o["risky"][1] is False and o["risky"][2] is True
    assert o["risky"][3] is False                                    # an overwrite is an edit: Undo has it
    asks = {k for k, v in o["asks"].items() if v}                   # only deletes ask (the default setting)
    assert asks == {"code_deletes", "code_clears", "clear_contents", "delete_chart", "one_para_deleted",
                    "text_removed", "shape_removed", "whole_slide"}
    assert o["reads"] is True
    cells, held = o["guard"]
    assert cells[0][0].startswith("'=WEBSERVICE") and cells[0][1] == "=SUM(A1:A2)" and held == [[0, 0]]


def test_parse_checks_the_arguments_against_the_document_tools_schema():
    got = OL.parse("set_cell_range", json.dumps({"sheetId": "2", "range": "A1", "cells": [[{"value": 1}]]}), "Excel")
    assert got["sheetId"] == 2                                       # coerced like the classic tools
    assert OL.parse("get_workbook_info", "", "Excel") == {}
    with pytest.raises(ToolError, match="missing required argument"):
        OL.parse("set_cell_range", {"range": "A1"}, "Excel")
    with pytest.raises(ToolError, match="unknown argument 'colour'"):
        OL.parse("get_workbook_info", {"colour": "red"}, "Excel")
    with pytest.raises(ToolError, match="not valid JSON"):
        OL.parse("get_workbook_info", "{nope", "Excel")
    with pytest.raises(ToolError, match="unknown tool 'edit_slide_xml' in Excel"):
        OL.parse("edit_slide_xml", "{}", "Excel")


def test_the_panel_listener_marks_every_chat_it_starts_as_the_panels():
    got = _office_body("/api/agent", {"task": "sum column D", "harness": "hermes", "office": "Excel", "workdir": "/"})
    assert got == {"kind": "cowork", "task": "sum column D", "office": "Excel"}
    assert _office_body("/api/agent", {"task": "t", "office": "<b>x</b>"})["office"] == "Office"
    assert _office_body("/api/agent", {"task": "t"})["office"] == "Office"


def test_a_panel_chat_runs_on_meshpools_agent_and_is_not_listed_in_the_app(tmp_path, monkeypatch):
    """The panel's chat edits the open file with the document tools, which only meshpool's own agent has: never Auto's
    pick or a default of Hermes or Codex, which would answer in words. It lives in the panel, not the app's list."""
    from meshpool_harness import config as C
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "userhome"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "userhome"))
    monkeypatch.setenv("MH_HARNESS_COWORK", "meshpool-auto")
    monkeypatch.setattr(A, "SESSIONS", tmp_path / "sessions")
    A.SESSIONS.mkdir()
    for name, v in (("LIVE", {}), ("_METAS", {}), ("_ROWS", {})):
        monkeypatch.setattr(A, name, v)
    made = []

    class Fake:
        def __init__(self, workdir=None, kind="code", harness=None, **kw):
            import uuid
            self.id = uuid.uuid4().hex[:8]
            (A.SESSIONS / self.id).mkdir()
            self.workdir, self.kind, self.state = workdir, kind, "idle"
            self.harness = {"id": harness or "meshpool-auto"}
            self.agent = type("G", (), {"title": "", "deleted": False})()
            made.append(self)

        def view(self, since):
            return {"id": self.id, "workdir": self.workdir}

        def emit(self, ev):
            pass

        def close(self):
            pass

    monkeypatch.setattr(A, "Session", Fake)
    C.ensure_home()
    v = A.create({"kind": "cowork", "task": "build a DCF in this workbook", "office": "Excel"})
    assert made[-1].harness["id"] == "meshpool-work" and made[-1].kind == "cowork"
    assert A.read_meta(v["id"])["office"] == "Excel"
    w = A.create({"kind": "cowork", "task": "plain chat", "harness": "meshpool-work"})
    A.list_dirty()
    ids = {r["id"] for r in A.listing()}
    assert w["id"] in ids and v["id"] not in ids


def _deck_bytes(tag: str) -> bytes:
    buf = io.BytesIO()
    import zipfile
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ppt/presentation.xml", f"<p:presentation>{tag}</p:presentation>")
    return buf.getvalue()


def test_redesign_deck_rebuilds_the_open_deck_and_puts_it_in_place(tmp_path):
    """0.0.50: a whole-deck restyle in the PowerPoint panel goes to the deck engine, not to edit_slide_xml by hand
    (which PowerPoint refused with InvalidArgument). The panel sends the deck, the engine rebuilds it, the panel puts
    the new slides in place."""
    import base64
    rec = _Rec()
    rec.root = tmp_path
    seen = {}
    old, new = _deck_bytes("old"), _deck_bytes("new")        # once each: a deck holds the time it was saved

    def office(args):
        seen.update(args)
        src = tmp_path / args["files"][0]
        assert src.read_bytes() == old
        src.write_bytes(new)                  # the engine saves in place
        return "Redesigned all 6 slides.", True
    rec._office = office
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("r", OL.run(
        rec, "redesign_deck", {"request": "McKinsey style with icons"}, "PowerPoint")), daemon=True)
    t.start()
    ev = _op(rec)
    assert ev["tool"] == "export_deck" and ev["write"] is False
    OL.bridge(rec).answer(ev["id"], {"ok": True, "result": {"pptx": base64.b64encode(old).decode(),
                                                             "name": "Water cycle.pptx"}})
    for _ in range(100):
        put = [e for e in rec.events if e.get("type") == "office_op" and e["tool"] == "replace_deck"]
        if put:
            break
        time.sleep(0.05)
    assert put and put[0]["write"] is True and "b64" not in put[0]["args"]["blob"]
    blob = OL.bridge(rec).blob(put[0]["id"])
    assert base64.b64decode(blob["b64"]) == new
    OL.bridge(rec).answer(put[0]["id"], {"ok": True, "result": {"slides": 6, "replaced": 6}})
    t.join(5)
    out = json.loads(box["r"])
    assert out["redesigned"] is True and out["slides"] == 6
    assert seen["engine"] == "slides" and seen["brief_ok"] is True
    assert seen["request"].startswith("[revise deck: Water cycle.pptx] Redesign the whole deck.")
    assert "McKinsey" in seen["request"]


def test_redesign_deck_leaves_the_deck_alone_when_the_engine_fails(tmp_path):
    import base64
    rec = _Rec()
    rec.root = tmp_path
    rec._office = lambda args: ("ERROR: no model", False)
    box = {}

    def go():
        try:
            OL.run(rec, "redesign_deck", {"request": "uplift"}, "PowerPoint")
        except ToolError as e:
            box["e"] = str(e)
    t = threading.Thread(target=go, daemon=True)
    t.start()
    ev = _op(rec)
    OL.bridge(rec).answer(ev["id"], {"ok": True, "result": {"pptx": base64.b64encode(_deck_bytes("x")).decode()}})
    t.join(5)
    assert "not changed" in box["e"]
    assert not [e for e in rec.events if e.get("type") == "office_op" and e["tool"] == "replace_deck"]


def test_the_guides_point_at_redesign_and_research():
    assert "redesign_deck" in OL.GUIDE["PowerPoint"] and "edit_slide_xml" in OL.GUIDE["PowerPoint"]
    assert "web_research" in OL.GUIDE["Excel"] and "never tell the user you cannot" in OL.GUIDE["Excel"]
    assert "redesign_deck" in OL.names("PowerPoint") and "redesign_deck" not in OL.names("Excel")
    assert "export_deck" not in OL.names("PowerPoint") and "replace_deck" not in OL.names("PowerPoint")


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_slide_xml_is_repaired_before_powerpoint_sees_it():
    """0.0.50: PowerPoint refuses a slide whose XML is out of schema order with InvalidArgument; the panel puts it
    in order first, and names a missing picture or chart id instead of sending it."""
    js = r"""
const t = require(process.argv[1]);
const x = '<p:sp><p:nvSpPr><p:cNvPr id="2" name="a"/></p:nvSpPr><p:spPr><a:solidFill><a:srgbClr val="FF0000"/></a:solidFill><a:xfrm><a:off x="1" y="1"/></a:xfrm></p:spPr><p:txBody><a:bodyPr/></p:txBody></p:sp>' +
 '<p:sp><p:nvSpPr><p:cNvPr id="2" name="b"/></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:p><a:r><a:rPr lang="en-US"/><a:t>x</a:t></a:r><a:pPr algn="l"/></a:p>' +
 '<a:p><a:r><a:rPr b="1"><a:latin typeface="Arial"/><a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:rPr><a:t>y</a:t></a:r></a:p></p:txBody></p:sp>';
const r = t.repairSlideXml(x);
const ok = '<a:p><a:pPr algn="l"/><a:r><a:rPr lang="en-US"/><a:t>x</a:t></a:r></a:p>';
console.log(JSON.stringify({fixed: r.fixed, again: t.repairSlideXml(r.xml).fixed, xml: r.xml,
  miss: t.missingRels('<a:blip r:embed="rId9"/><a:blip r:embed="rId2"/>', '<Relationship Id="rId2" Target="x"/>')}));
"""
    r = subprocess.run([NODE, "-e", js, str(OFFICE / "tools.js")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout.strip().splitlines()[-1])
    assert o["again"] == []                                      # repaired XML needs no more repair
    assert '<a:xfrm><a:off x="1" y="1"/></a:xfrm><a:solidFill>' in o["xml"]
    assert '<a:pPr algn="l"/><a:r>' in o["xml"]
    assert '<a:solidFill><a:srgbClr val="000000"/></a:solidFill><a:latin typeface="Arial"/>' in o["xml"]
    assert 'id="3" name="b"' in o["xml"] and "<a:endParaRPr" in o["xml"]
    assert o["miss"] == ["rId9"]
