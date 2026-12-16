"""The panel's screenshot tools and the document context it sends (0.0.35): screenshot_range (Excel),
screenshot_slide (PowerPoint) and screenshot_document (Word, a PDF export drawn by meshpool) are reads whose picture
reaches the model as an image after the tool results; every panel message carries <doc_context>. No network, no
model calls, no Office."""
import base64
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
from meshpool_harness.core.tools import ToolError  # noqa: E402

OFFICE = Path(__file__).resolve().parents[1] / "meshpool_harness" / "office"
FIRST = "[I am in Excel, using the meshpool panel. Answer in this chat; do not create files unless I ask.]\n\nTidy the table"
NODE = shutil.which("node")


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.delenv("MH_OFFICE_LIVE", raising=False)
    monkeypatch.delenv("MH_VISION", raising=False)


def _png(w=40, h=20) -> str:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _pdf(pages: int) -> str:
    """A real PDF of `pages` blank A4 pages, base64, as Word's getFileAsync(Pdf) slices put together."""
    from PIL import Image
    buf = io.BytesIO()
    imgs = [Image.new("RGB", (595, 842), "white") for _ in range(pages)]
    imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:])
    return base64.b64encode(buf.getvalue()).decode()


class _Agent:
    def __init__(self, blind=False):
        self.events, self.blind = [], blind

    def emit(self, ev):
        self.events.append(ev)

    def _model_is_blind(self):
        return self.blind


def _answer(agent, name, args, host, payload):
    """Run one tool through the bridge and answer it as the panel would."""
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("r", _try(OL.run, agent, name, args, host)), daemon=True)
    t.start()
    end = time.time() + 5
    while time.time() < end and not OL.bridge(agent).open_ids():
        time.sleep(0.01)
    op = next(e for e in agent.events if e.get("type") == "office_op")
    OL.bridge(agent).answer(op["id"], payload)
    t.join(5)
    return op, box["r"]


def _try(fn, *a):
    try:
        return fn(*a)
    except ToolError as e:
        return e


def test_each_host_has_its_screenshot_tool_and_it_is_a_read():
    for host, name in (("Excel", "screenshot_range"), ("PowerPoint", "screenshot_slide"), ("Word", "screenshot_document")):
        assert name in OL.names(host) and name in OL.READS
        assert all(name not in OL.names(h) for h in OL.HOSTS if h != host)
    assert OL.parse("screenshot_range", '{"sheetId": 1, "range": "A1:F20"}', "Excel") == {"sheetId": 1, "range": "A1:F20"}
    with pytest.raises(ToolError, match="missing required argument 'range'"):
        OL.parse("screenshot_range", '{"sheetId": 1}', "Excel")
    assert OL.parse("screenshot_document", "{}", "Word") == {}
    assert "screenshot_range" in OL.GUIDE["Excel"] and "screenshot_slide" in OL.GUIDE["PowerPoint"]
    assert "screenshot_document" in OL.GUIDE["Word"] and "<doc_context>" in OL.GUIDE["Excel"]


def test_a_range_picture_is_kept_for_the_model_and_the_result_says_so():
    a = _Agent()
    op, out = _answer(a, "screenshot_range", {"sheetId": 1, "range": "A1:E4"}, "Excel",
                      {"ok": True, "result": {"sheet": "Sales", "range": "A1:E4", "image": {"mime": "image/png", "data": _png()}}})
    assert op["write"] is False and op["summary"] == "screenshot range: A1:E4"
    res = json.loads(out)
    assert "image" not in res and res["sheet"] == "Sales"           # no base64 in the tool result
    assert "follows as an image" in res["picture"]
    (name, im), = a._office_shots
    assert name == "screenshot_range" and im["label"] == "Excel, A1:E4 on sheet Sales:" and im["data"] == _png()


def test_a_slide_picture_with_a_data_url_is_kept_bare():
    a = _Agent()
    _, out = _answer(a, "screenshot_slide", {"slide_index": 2}, "PowerPoint",
                     {"ok": True, "result": {"slide_index": 2, "image": {"mime": "image/png", "data": "data:image/png;base64," + _png()}}})
    assert "slide 3" in json.loads(out)["picture"]
    assert a._office_shots[0][1]["data"] == _png() and a._office_shots[0][1]["label"] == "PowerPoint, slide 3:"


def test_a_word_page_is_drawn_from_the_pdf_export():
    a = _Agent()
    _, out = _answer(a, "screenshot_document", {"page": 2}, "Word", {"ok": True, "result": {"page": 2, "pdf": _pdf(3)}})
    res = json.loads(out)
    assert res["page"] == 2 and res["pages"] == 3 and "pdf" not in res
    im = a._office_shots[0][1]
    assert im["label"] == "Word, page 2 of 3:" and base64.b64decode(im["data"])[:4] == b"\x89PNG"
    from PIL import Image
    assert Image.open(io.BytesIO(base64.b64decode(im["data"]))).size[0] == 1100


def test_a_page_past_the_end_or_a_bad_export_is_a_plain_error():
    a = _Agent()
    _, err = _answer(a, "screenshot_document", {"page": 5}, "Word", {"ok": True, "result": {"page": 5, "pdf": _pdf(2)}})
    assert isinstance(err, ToolError) and "no page 5" in str(err) and "page 1 to 2" in str(err)
    a = _Agent()
    _, err = _answer(a, "screenshot_document", {}, "Word", {"ok": True, "result": {"page": 1, "pdf": base64.b64encode(b"hello").decode()}})
    assert isinstance(err, ToolError) and "did not send a PDF" in str(err)
    a = _Agent()
    _, err = _answer(a, "screenshot_range", {"sheetId": 1, "range": "A1"}, "Excel", {"ok": True, "result": {"sheet": "S"}})
    assert isinstance(err, ToolError) and "no picture" in str(err)
    assert not getattr(a, "_office_shots", None)


def test_a_model_without_vision_is_told_and_gets_no_image(monkeypatch):
    a = _Agent(blind=True)
    _, out = _answer(a, "screenshot_slide", {"slide_index": 0}, "PowerPoint",
                     {"ok": True, "result": {"image": {"mime": "image/png", "data": _png()}}})
    assert "cannot look at pictures" in json.loads(out)["picture"] and not getattr(a, "_office_shots", None)
    monkeypatch.setenv("MH_VISION", "0")
    a = _Agent()
    _, out = _answer(a, "screenshot_slide", {"slide_index": 0}, "PowerPoint",
                     {"ok": True, "result": {"image": {"mime": "image/png", "data": _png()}}})
    assert "cannot look at pictures" in json.loads(out)["picture"]


def test_the_agent_shows_the_picture_to_the_model_after_the_tool_result(tmp_path):
    a = Agent(str(tmp_path), emit=lambda e: None, mode="ask", profile="work")
    a.interactive = True
    seen = []
    replies = [{"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
                   "name": "screenshot_range", "arguments": json.dumps({"sheetId": 1, "range": "A1:C3"})}}]},
               {"role": "assistant", "content": "The table looks right."}]

    def fake(base, key, body, stream):
        seen.append(json.loads(json.dumps(body["messages"])))
        return {"choices": [{"message": replies.pop(0), "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("r", a.send(FIRST)), daemon=True)
    t.start()
    end = time.time() + 10
    while time.time() < end and not a.office_open_ops():
        time.sleep(0.02)
    a.office_result(a.office_open_ops()[0], {"ok": True, "result": {"sheet": "Sheet1", "range": "A1:C3",
                                                                    "image": {"mime": "image/png", "data": _png()}}})
    t.join(10)
    assert box["r"] == "The table looks right."
    last = seen[-1]
    i = next(k for k, m in enumerate(last) if m["role"] == "tool")
    assert "follows as an image" in last[i]["content"] and "base64" not in last[i]["content"]
    pic = last[i + 1]
    assert pic["role"] == "user" and isinstance(pic["content"], list)
    assert pic["content"][0]["text"] == "Image returned by screenshot_range:"
    assert any(p.get("type") == "image_url" and p["image_url"]["url"].startswith("data:image/png;base64,") for p in pic["content"])
    assert not a._office_shots                                      # shown once


def test_the_panel_listener_takes_a_word_pdf_export():
    from meshpool_harness.ui import server as S
    assert S.OfficeHandler.MAX_RESULT > OL.MAX_PDF * 4 // 3 + 64 * 1024     # 12 MB of PDF as base64, in JSON


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_panel_sends_the_document_context_and_shows_only_the_users_words():
    js = f"""
    const t = require({json.dumps(str(OFFICE / "tools.js"))});
    const p = require({json.dumps(str(OFFICE / "taskpane.js"))});
    const doc = {{file: "Q1.xlsx", sheets: [{{id: 1, name: "Sales", usedRange: "A1:C5"}}], activeSheet: {{id: 1, name: "Sales"}}, selection: "B2"}};
    console.log(JSON.stringify({{
      msg: p.buildMessage("Excel", null, "Tidy the table", true, doc),
      none: p.buildMessage("Excel", null, "Tidy the table", false, null),
      reads: ["screenshot_range", "screenshot_slide", "screenshot_document"].every(n => t.MPT_READS.has(n)),
      risky: ["screenshot_range", "screenshot_slide", "screenshot_document"].some(n => t.risky(n, {{}})),
      api: typeof t.MPTools.context}}));
    """
    out = json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, timeout=30, check=True).stdout)
    assert '<doc_context>{"file":"Q1.xlsx","sheets":[{"id":1,"name":"Sales","usedRange":"A1:C5"}]' in out["msg"]
    assert out["msg"].endswith("</doc_context>\n\nTidy the table")
    assert out["none"] == "Tidy the table"
    assert out["reads"] and not out["risky"] and out["api"] == "function"
    pane = (OFFICE / "taskpane.js").read_text()
    assert "add(\"user\", esc(text))" in pane                       # the panel shows the typed words only
    assert "buildMessage(S.host, ctx, text, first, doc)" in pane
