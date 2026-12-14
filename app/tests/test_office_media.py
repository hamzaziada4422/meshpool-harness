"""Native charts on slides and picture files in the open document (0.0.35): read_slide_charts and edit_slide_chart
(PowerPoint) write a chart part with its data in an embedded workbook; insert_image (PowerPoint, Excel, Word) reads a
picture file on this computer, and the panel fetches it from meshpool by the step's id, so it never sits in the chat.
No network, no model calls, no Office."""
import base64
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import office_live as OL  # noqa: E402
from meshpool_harness.core.tools import ToolError  # noqa: E402

OFFICE = Path(__file__).resolve().parents[1] / "meshpool_harness" / "office"
NODE = shutil.which("node")
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


class _Agent:
    def __init__(self):
        self.events = []

    def emit(self, ev):
        self.events.append(ev)


def _pic(tmp_path, name, size=(640, 320), fmt=None, mode="RGB"):
    from PIL import Image
    p = tmp_path / name
    Image.new(mode, size, (200, 20, 20) if mode == "RGB" else (200, 20, 20, 128)).save(p, fmt)
    return p


def _decoded(b64):
    from PIL import Image
    return Image.open(io.BytesIO(base64.b64decode(b64)))


def _try(fn, *a):
    try:
        return fn(*a)
    except ToolError as e:
        return e


def test_the_tools_are_where_they_belong():
    pp = OL.names("PowerPoint")
    assert {"read_slide_charts", "edit_slide_chart", "insert_image"} <= set(pp)
    assert "read_slide_charts" in OL.READS and "edit_slide_chart" not in OL.READS and "insert_image" not in OL.READS
    for h in OL.HOSTS:
        assert "insert_image" in OL.names(h)
    assert "edit_slide_chart" not in OL.names("Excel") and "edit_slide_chart" not in OL.names("Word")
    assert "edit_slide_chart" in OL.GUIDE["PowerPoint"] and all("insert_image" in OL.GUIDE[h] for h in OL.HOSTS)
    a = OL.parse("edit_slide_chart", json.dumps({"slide_index": 1, "operation": "create", "chart_type": "column",
                                                 "categories": ["Q1", "Q2"], "series": [{"name": "Rev", "values": [1, 2]}]}),
                 "PowerPoint")
    assert a["series"][0]["values"] == [1, 2]
    with pytest.raises(ToolError, match="missing required argument 'path'"):
        OL.parse("insert_image", '{"sheetId": 1}', "Excel")


@pytest.mark.parametrize("args,why", [
    ({"operation": "update"}, "update needs shape_id"),
    ({"operation": "delete"}, "delete needs shape_id"),
    ({"operation": "create", "chart_type": "pie"}, "create needs categories, series"),
    ({"operation": "create", "chart_type": "line", "categories": ["a", "b"], "series": [{"name": "x", "values": [1]}]},
     "1 values for 2 categories"),
    ({"operation": "create", "chart_type": "line", "categories": ["a"], "series": [{"name": "x", "values": ["1"]}]},
     "a list of numbers"),
    ({"operation": "create", "chart_type": "bar", "categories": ["a"], "series": [{"name": "x", "values": [1], "color": "red"}]},
     "not a hex colour"),
])
def test_a_chart_call_that_cannot_work_gets_a_fix_before_the_panel_sees_it(args, why):
    with pytest.raises(ToolError, match=why):
        OL._check("edit_slide_chart", dict(args, slide_index=0))


def test_png_and_jpeg_go_as_they_are(tmp_path):
    for name, mime in (("a.png", "image/png"), ("b.jpg", "image/jpeg")):
        p = _pic(tmp_path, name)
        got = OL.image(None, str(p))
        assert got["mime"] == mime and (got["w"], got["h"]) == (640, 320)
        assert base64.b64decode(got["b64"]) == p.read_bytes()


def test_other_kinds_are_drawn_again_and_big_ones_scaled(tmp_path):
    got = OL.image(None, str(_pic(tmp_path, "c.bmp")))
    assert got["mime"] == "image/jpeg" or got["mime"] == "image/png"
    assert _decoded(got["b64"]).format in ("PNG", "JPEG")
    got = OL.image(None, str(_pic(tmp_path, "d.gif", mode="RGBA", fmt="GIF")))
    assert got["mime"] == "image/png" and _decoded(got["b64"]).format == "PNG"
    got = OL.image(None, str(_pic(tmp_path, "e.webp", mode="RGBA")))
    assert got["mime"] == "image/png"                                  # transparency kept
    got = OL.image(None, str(_pic(tmp_path, "big.png", size=(4800, 1200))))
    assert (got["w"], got["h"]) == (OL.MAX_IMG_SIDE, OL.MAX_IMG_SIDE // 4)
    assert _decoded(got["b64"]).size == (got["w"], got["h"])


def test_a_file_that_is_not_a_usable_picture_gets_a_plain_reason(tmp_path):
    with pytest.raises(ToolError, match="there is no file"):
        OL.image(None, str(tmp_path / "nope.png"))
    (tmp_path / "logo.svg").write_text("<svg/>")
    with pytest.raises(ToolError, match="Convert it to PNG"):
        OL.image(None, str(tmp_path / "logo.svg"))
    (tmp_path / "notes.png").write_text("not a picture")
    with pytest.raises(ToolError, match="not a picture meshpool can read"):
        OL.image(None, str(tmp_path / "notes.png"))


def test_a_relative_path_is_read_from_the_chats_folder(tmp_path):
    from meshpool_harness.core.tools import Workspace
    _pic(tmp_path, "in_root.png")

    class A(_Agent):
        ws = Workspace(str(tmp_path), str(tmp_path / "run"))
    assert OL.image(A(), "in_root.png")["w"] == 640


def test_the_picture_waits_in_meshpool_for_the_panel_and_never_goes_in_the_event(tmp_path):
    p = _pic(tmp_path, "logo.png")
    agent = _Agent()
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("r", _try(OL.run, agent, "insert_image",
                                                                   {"path": str(p), "slide_index": 0}, "PowerPoint")),
                         daemon=True)
    t.start()
    end = time.time() + 5
    while time.time() < end and not OL.bridge(agent).open_ids():
        time.sleep(0.01)
    op = next(e for e in agent.events if e.get("type") == "office_op")
    assert op["args"]["image"] == {"mime": "image/png", "w": 640, "h": 320} and "b64" not in json.dumps(op)
    assert op["summary"] == "insert image: logo.png on slide 1" and op["write"] is True
    blob = OL.bridge(agent).blob(op["id"])
    assert blob["ok"] and base64.b64decode(blob["b64"]) == p.read_bytes()
    with pytest.raises(KeyError):
        OL.bridge(agent).blob("op-000000000000")
    OL.bridge(agent).answer(op["id"], {"ok": True, "result": {"shape_id": "4"}})
    t.join(5)
    assert json.loads(box["r"]) == {"shape_id": "4"}
    with pytest.raises(KeyError):                                       # gone once the step is answered
        OL.bridge(agent).blob(op["id"])


def test_a_missing_picture_is_refused_before_the_panel_is_asked(tmp_path):
    agent = _Agent()
    with pytest.raises(ToolError, match="there is no file"):
        OL.run(agent, "insert_image", {"path": str(tmp_path / "x.png"), "sheetId": 1}, "Excel")
    assert agent.events == []


def test_the_panel_can_fetch_the_picture_through_its_listener():
    from meshpool_harness.ui import server as S
    assert S.OfficeHandler._GET.fullmatch("/api/agent/abc-1/office/op-0123456789ab")
    assert not S.OfficeHandler._GET.fullmatch("/api/agent/abc-1/office/../../etc")
    assert not S.OfficeHandler._GET.fullmatch("/api/agent/abc-1/office")
    src = Path(S.__file__).read_text()
    assert 'office/(op-[0-9a-f]{12})", u.path)' in src and ".office_blob(m.group(2))" in src


def test_a_chart_delete_says_what_it_deletes():
    assert OL.summary("edit_slide_chart", {"slide_index": 2, "operation": "delete", "shape_id": "7"}) == \
        "delete chart 7 on slide 3"
    assert OL.summary("edit_slide_chart", {"slide_index": 2, "operation": "create"}) == "edit slide chart: slide 3"


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_panel_writes_chart_parts_that_parse_for_every_chart_type():
    js = f"""
    const t = require({json.dumps(str(OFFICE / "tools.js"))});
    const spec = {{title: "Q & A", categories: ["Q1", "Q2", "Q3"], series: [{{name: "Rev", values: [1, 2.5, null], color: "#1f4e79"}},
                  {{name: "Cost", values: [3, 4, 5]}}], stacked: true, dataLabels: true, numberFormat: "#,##0"}};
    const out = {{}};
    for (const k of t.CHART_TYPES) out[k] = t.chartXml(Object.assign({{type: k}}, spec));
    const rels = t.addRel("", "chart", "../charts/chart1.xml");
    const rels2 = t.addRel(rels.xml, "image", "../media/a&b.png");
    console.log(JSON.stringify({{charts: out, book: t.chartWorkbook(Object.assign({{type: "bar"}}, spec)),
      rels: [rels.id, rels2.id, t.relOf(rels2.xml, "rId2"), t.dropRel(rels2.xml, "rId1").includes("rId1")],
      path: t.partPath("ppt/slides/slide1.xml", "../charts/chart2.xml"), relsOf: t.relsPathOf("ppt/charts/chart2.xml"),
      ct: t.withContentType(t.withContentType('<Types xmlns="x"></Types>', {{part: "ppt/charts/chart1.xml", type: "c"}}), {{ext: "png", type: "image/png"}}),
      free: t.freePart(["ppt/charts/chart1.xml"], "ppt/charts", "chart", "xml"),
      chartBox: t.placeBox({{}}, null, {{width: 960, height: 540}}),
      picBox: t.placeBox({{width: 120}}, {{width: 480, height: 240}}, {{width: 960, height: 540}}),
      fitBox: t.placeBox({{}}, {{width: 1920, height: 1080}}, {{width: 960, height: 540}}),
      pie: t.chartSpec({{type: "pie", categories: ["a"], series: [{{name: "x", values: [1]}}, {{name: "y", values: [2]}}]}}),
      risky: [t.risky("edit_slide_chart", {{operation: "delete"}}), t.risky("edit_slide_chart", {{operation: "update"}}), t.risky("insert_image", {{}})],
      reads: [t.MPT_READS.has("read_slide_charts"), t.MPT_READS.has("edit_slide_chart")]}}));
    """
    out = json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, timeout=30, check=True).stdout)
    want = {"column": "barChart", "bar": "barChart", "line": "lineChart", "pie": "pieChart", "doughnut": "doughnutChart",
            "area": "areaChart"}
    for kind, xml in out["charts"].items():
        root = ET.fromstring(xml.split("?>", 1)[1].strip())
        plot = root.find(f"{C}chart/{C}plotArea")
        assert plot.find(f"{C}{want[kind]}") is not None, kind
        assert root.find(f"{C}externalData") is not None
        assert root.find(f"{C}chart/{C}title").find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}t").text == "Q & A"
        sers = plot.find(f"{C}{want[kind]}").findall(f"{C}ser")
        assert len(sers) == (1 if kind in ("pie", "doughnut") else 2)
        pts = sers[0].find(f"{C}val/{C}numRef/{C}numCache").findall(f"{C}pt")
        assert [p.find(f"{C}v").text for p in pts] == ["1", "2.5"]              # the gap is left out
        assert (plot.find(f"{C}valAx") is None) == (kind in ("pie", "doughnut"))
    assert 'barDir val="bar"' in out["charts"]["bar"] and 'barDir val="col"' in out["charts"]["column"]
    assert 'grouping val="stacked"' in out["charts"]["column"] and 'grouping val="standard"' in out["charts"]["line"]
    assert 'srgbClr val="1F4E79"' in out["charts"]["column"] and '<a:ln w="28575"' in out["charts"]["line"]
    for name, text in out["book"].items():
        ET.fromstring(text.split("?>", 1)[-1].strip())
    sheet = out["book"]["xl/worksheets/sheet1.xml"]
    assert re.search(r'<c r="B1" t="inlineStr"><is><t xml:space="preserve">Rev</t>', sheet) and '<c r="C4"><v>5</v>' in sheet
    assert "B4" not in sheet                                             # an empty value is an empty cell
    assert out["rels"][:2] == ["rId1", "rId2"] and out["rels"][2]["target"] == "../media/a&amp;b.png" and not out["rels"][3]
    assert out["path"] == "ppt/charts/chart2.xml" and out["relsOf"] == "ppt/charts/_rels/chart2.xml.rels"
    assert 'Override PartName="/ppt/charts/chart1.xml" ContentType="c"' in out["ct"] and 'Default Extension="png"' in out["ct"]
    assert out["free"] == "ppt/charts/chart2.xml"
    e = 12700
    assert out["chartBox"] == {"x": 96 * e, "y": round(118.8 * e), "cx": 768 * e, "cy": 378 * e}
    assert out["picBox"] == {"x": 420 * e, "y": 240 * e, "cx": 120 * e, "cy": 60 * e}    # its shape kept, centred
    assert out["fitBox"]["cx"] == 768 * e and out["fitBox"]["cy"] == 432 * e             # fitted in 80% of the slide
    assert len(out["pie"]["series"]) == 1 and out["pie"]["legend"] == "right"
    assert out["risky"] == [True, False, False] and out["reads"] == [True, False]


def test_the_panel_fetches_the_picture_before_it_runs_the_step():
    pane = (OFFICE / "taskpane.js").read_text()
    assert "args.image && !args.image.b64" in pane and "`/api/agent/${S.id}/office/${op.id}`" in pane
