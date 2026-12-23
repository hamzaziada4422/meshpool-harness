"""Mock OpenAI-compatible endpoint for testing Meshpool end to end (streaming + tool calls)."""
import base64
import json
import os
import re
import sys
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = sys.argv[2] if len(sys.argv) > 2 else "/tmp/mock_requests.jsonl"


LANDING_BUGGY = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" "
                 "content=\"width=device-width\"><title>Petal</title></head><body><h1>Petal flowers</h1>"
                 "<div style=\"width:2000px\">Fresh bouquets every morning</div><script>initGallery();</script>"
                 "</body></html>\n")
LANDING_FIXED = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" "
                 "content=\"width=device-width\"><title>Petal</title></head><body><h1>Petal flowers</h1>"
                 "<div style=\"max-width:100%\">Fresh bouquets every morning</div></body></html>\n")


MARKDOWN_DEMO = ("### Quarterly summary\n\nRevenue grew **12%** to $4.2M, led by *the new plan*.\n\n"
                 "- Three new customers signed\n- Churn fell to 2.1%\n- Hiring is on track\n\n"
                 "| Region | Revenue | Change |\n|---|---|---|\n| North | $1.9M | +14% |\n| South | $2.3M | +10% |\n\n"
                 "1. Close the Q4 deals\n2. Ship the `billing` update\n\n"
                 "```python\ndef growth(a, b):\n    return (b - a) / a\n```\n\n> Numbers are unaudited.\n")


# The mock picks every tool from the list the request offers, never a name it assumes. 0.0.21 audit (B10): it called
# write and bash, which meshpool Code (exec_command) and Auto (shell, apply_patch) do not have, and every step failed.
def _run(names, cmd):
    """A shell command in the tool set this chat offers: exec_command (meshpool Code), shell (Codex style, Auto),
    bash or terminal (Hermes). None when no command tool is offered."""
    if "exec_command" in names:
        return ("tool", "exec_command", {"cmd": cmd})
    if "shell" in names:
        return ("tool", "shell", {"command": ["bash", "-lc", cmd]})
    if "bash" in names:
        return ("tool", "bash", {"command": cmd})
    if "terminal" in names:
        return ("tool", "terminal", {"command": cmd})
    return None


def _write(names, path, content):
    """A file write in the tool set this chat offers: write_file (classic), apply_patch (Codex-style lanes), write,
    or a command tool (a here-document). A plain reply that says so when none is offered."""
    if "write_file" in names:
        return ("tool", "write_file", {"path": path, "content": content})
    if "apply_patch" in names:
        body = "".join("+" + ln + "\n" for ln in content.splitlines())
        return ("tool", "apply_patch", {"input": f"*** Begin Patch\n*** Add File: {path}\n{body}*** End Patch\n"})
    if "write" in names:
        return ("tool", "write", {"path": path, "content": content})
    run = _run(names, f"cat > '{path}' <<'MOCK_EOF'\n{content}{'' if content.endswith(chr(10)) else chr(10)}MOCK_EOF")
    return run or ("text", f"I could not write {path}: no tool that writes files was offered.")


def _read(names, path):
    """A file read in the tool set this chat offers, or None."""
    for n in ("read_file", "read"):
        if n in names:
            return ("tool", n, {"path": path})
    return None


GOAL_RUBRIC = {"criteria": [
    {"text": "plan.md exists in the project folder", "check": "Open plan.md.", "weight": 2, "must": True},
    {"text": "plan.md has the final launch date and owner", "check": "Read plan.md for a date and an owner.", "weight": 3,
     "must": True},
    {"text": "plan.md lists at least three risks", "check": "Count the risks in plan.md.", "weight": 2},
    {"text": "No placeholder text such as TBD", "check": "Search plan.md for TBD.", "weight": 1}]}


def goal_plan(messages, names):
    """Goal mode (0.0.20): the rubric writer, the goal reviewer and the working agent for "goal demo" goals. The first
    version of plan.md is a draft (below the bar), the second is final (it meets the bar)."""
    import os
    import re
    sysmsg = str(messages[0].get("content", ""))
    last = str(messages[-1].get("content", ""))
    if sysmsg.startswith("You write the rubric"):
        return ("text", json.dumps(GOAL_RUBRIC))
    if sysmsg.startswith("You are the INDEPENDENT REVIEWER of meshpool, in goal mode"):
        root = (re.search(r"project folder: ([^)\n]+)\)", last) or [None, ""])[1].strip()
        try:
            text = open(os.path.join(root, "plan.md"), encoding="utf-8").read() if root else ""
        except OSError:
            text = ""
        final = "Owner:" in text
        items = [{"id": "c1", "status": "met" if text else "not_met", "evidence": "plan.md is there" if text else "no plan.md"},
                 {"id": "c2", "status": "met" if final else "not_met",
                  "evidence": "Launch 12 March, owner Dana" if final else "no date or owner yet"},
                 {"id": "c3", "status": "met" if text.count("- Risk") >= 3 else "not_met", "evidence": f"{text.count('- Risk')} risks"},
                 {"id": "c4", "status": "met" if text and "TBD" not in text else "not_met",
                  "evidence": "no TBD" if text and "TBD" not in text else "TBD on line 2"}]
        return ("text", json.dumps({"items": items, "fix": [] if final else ["Add the launch date and the owner",
                                                                          "Replace TBD", "List three risks"]}))
    return None


def _json(text):
    try:
        v = json.loads(text)
        return v if isinstance(v, dict) else {}
    except (ValueError, TypeError):
        return {}


def _injected(m):
    """The images the agent adds after a screenshot tool ("Image returned by ...", core._attach_images): a user
    message the user did not write."""
    c = m.get("content")
    return m["role"] == "user" and isinstance(c, list) and bool(c) and isinstance(c[0], dict) and \
        str(c[0].get("text", "")).startswith("Image returned by")


def _pictures(messages, after):
    """PNG pictures the model was shown after message `after`: (count, the label of the last one)."""
    n, label = 0, ""
    for m in messages[after + 1:]:
        if not _injected(m):
            continue
        for part in m["content"]:
            if part.get("type") == "text" and part.get("text", "").endswith(":") and "Image returned" not in part["text"]:
                label = part["text"]
            url = (part.get("image_url") or {}).get("url", "") if part.get("type") == "image_url" else ""
            png = base64.b64decode(url.split(",", 1)[1]) if url.startswith("data:image/") else b""
            if png[:8] == b"\x89PNG\r\n\x1a\n":
                n += 1
                if os.environ.get("MOCK_IMG_DIR"):            # to look at what the model was shown
                    Path(os.environ["MOCK_IMG_DIR"], re.sub(r"\W+", "_", label)[:60] + ".png").write_bytes(png)
    return n, label


def _demo_pictures() -> dict:
    """Picture files the image demos put in documents: a PNG with transparency and a BMP (which meshpool turns into
    a PNG on the way), both 640 x 320."""
    import tempfile
    from PIL import Image, ImageDraw
    d = Path(tempfile.gettempdir()) / "mp_mock_office"
    d.mkdir(exist_ok=True)
    out = {"png": d / "logo.png", "bmp": d / "photo.bmp"}
    if not out["png"].exists():
        im = Image.new("RGBA", (640, 320), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((20, 20, 300, 300), fill=(31, 78, 121, 255))
        im.save(out["png"])
    if not out["bmp"].exists():
        im = Image.new("RGB", (640, 320), (200, 220, 240))
        ImageDraw.Draw(im).rectangle((40, 40, 600, 280), fill=(192, 0, 0))
        im.save(out["bmp"])
    return {k: str(v) for k, v in out.items()}


def _office_media(u, names, done):
    """The chart and picture demos: native charts on slides (create, read, update, delete) and picture files in
    PowerPoint, Excel and Word."""
    step = len(done)
    last = done[-1]["content"] if done else ""
    pic = _demo_pictures()

    def js(i=-1):
        try:
            return json.loads(done[i]["content"])
        except (ValueError, IndexError, TypeError):
            return {}
    if "live ppt chart demo" in u:
        if "edit_slide_chart" not in names:
            return ("text", "no chart tools")
        if step == 0:
            return ("tool", "edit_slide_chart", {"slide_index": 1, "operation": "create", "chart_type": "column",
                                                 "title": "Revenue by quarter", "categories": ["Q1", "Q2", "Q3", "Q4"],
                                                 "series": [{"name": "Revenue", "values": [120, 135, 150, 170], "color": "#1F4E79"}],
                                                 "data_labels": True, "left": 480, "top": 140, "width": 440, "height": 340})
        if step == 1:
            return ("tool", "read_slide_charts", {"slide_index": 1})
        if step == 2:
            ch = (js().get("charts") or [{}])[0]
            if ch.get("title") != "Revenue by quarter" or ch.get("series", [{}])[0].get("values") != [120, 135, 150, 170]:
                return ("text", "the new chart did not read back: " + last[:400])
            return ("tool", "edit_slide_chart", {"slide_index": 1, "operation": "update", "shape_id": ch["shape_id"],
                                                 "title": "Revenue and cost", "legend": "bottom",
                                                 "series": [{"name": "Revenue", "values": [120, 135, 150, 170], "color": "#1F4E79"},
                                                            {"name": "Cost", "values": [80, 85, 90, 95], "color": "#C00000"}]})
        if step == 3:
            return ("tool", "read_slide_charts", {"slide_index": 1})
        if step == 4:
            return ("tool", "insert_image", {"path": pic["bmp"], "slide_index": 0, "left": 800, "top": 20, "width": 120})
        if step == 5:
            return ("tool", "edit_slide_chart", {"slide_index": 2, "operation": "create", "chart_type": "doughnut",
                                                 "categories": ["Hire", "Ship"], "series": [{"name": "Effort", "values": [3, 7]}]})
        if step == 6:
            return ("tool", "edit_slide_chart", {"slide_index": 2, "operation": "delete", "shape_id": str(js().get("created"))})
        if step == 7:
            return ("tool", "read_slide_charts", {"slide_index": 2})
        ch = (js(3).get("charts") or [{}])[0]
        sers = "; ".join(f"{x.get('name')}={','.join(map(str, x.get('values') or []))} {x.get('color')}" for x in ch.get("series", []))
        p = js(4)
        return ("text", f"Charts done. Chart {ch.get('chart_type')} '{ch.get('title')}' over {','.join(ch.get('categories') or [])}: {sers}; "
                        f"legend {ch.get('legend')}, labels {str(ch.get('data_labels')).lower()}. Picture {p.get('width')}x{p.get('height')} "
                        f"at {p.get('left')},{p.get('top')}. Slide 3 charts after delete: {len(js().get('charts', []))}. (end)")
    if "live ppt master demo" in u:
        if "edit_slide_master" not in names:
            return ("text", "no master tools (end)")
        masters = (js(0).get("masters") or [{}]) if step else []
        m = masters[0] if masters else {}
        if step == 0:
            return ("tool", "read_slide_masters", {})
        if step == 1:
            title = next((x for x in m.get("shapes", []) if x.get("placeholder") == "Title"), None)
            if not title:
                return ("text", "no title placeholder on the master: " + last[:300] + " (end)")
            return ("tool", "edit_slide_master", {"master_id": m["id"], "edits": [
                {"action": "update", "shape_id": title["id"], "font_color": "#1F4E79", "font_name": "Georgia", "bold": True},
                {"action": "add", "shape_type": "textBox", "text": "Confidential - Q3 Review", "left": 48, "top": 505,
                 "width": 300, "height": 24, "font_size": 10, "font_color": "#7F7F7F"}]})
        if step == 2:
            lay = next((x for x in m.get("layouts", []) if x.get("name") == "Title and Content"), None)
            return ("tool", "edit_slide_master", {"master_id": m["id"], "layout_id": lay["id"], "edits": [
                {"action": "add", "shape_type": "rectangle", "left": 0, "top": 0, "width": 960, "height": 12,
                 "fill": "#1F4E79", "line_color": "none", "name": "Top band"}]})
        if step == 3:
            return ("tool", "read_slide_masters", {"master_id": m["id"]})
        if step == 4:
            foot = next((x for x in js().get("masters", [{}])[0].get("shapes", []) if "Confidential" in str(x.get("text"))), None)
            if not foot:
                return ("text", "the footer text box did not read back: " + last[:300] + " (end)")
            return ("tool", "edit_slide_master", {"master_id": m["id"], "edits": [{"action": "delete", "shape_id": foot["id"]}]})
        if step == 5:
            return ("tool", "read_slide_masters", {})
        mm = js().get("masters", [{}])[0]
        t = next((x for x in mm.get("shapes", []) if x.get("placeholder") == "Title"), {})
        band = next((x for lay in mm.get("layouts", []) if lay.get("name") == "Title and Content" for x in lay.get("shapes", [])
                     if x.get("name") == "Top band"), {})
        left = sum(1 for x in mm.get("shapes", []) if "Confidential" in str(x.get("text")))
        f = t.get("font") or {}
        return ("text", f"Masters done. Title {f.get('color')} {f.get('name')} bold {str(f.get('bold')).lower()}. "
                        f"Band {band.get('fill')} {band.get('width')}x{band.get('height')} line {band.get('line')} on Title and Content. "
                        f"Footer after delete: {left}. (end)")
    if "live xl image demo" in u:
        if step == 0:
            return ("tool", "insert_image", {"path": pic["png"], "sheetId": 1, "cell": "E2", "width": 160, "name": "Logo"})
        r = js()
        return ("text", f"Picture placed: {r.get('picture')} at {r.get('cell')} {r.get('width')}x{r.get('height')}. (end)"
                if r else "That failed: " + last[:300] + " (end)")
    if "live word image demo" in u:
        if step == 0:
            return ("tool", "insert_image", {"path": pic["png"], "paragraph_index": 1, "width": 200, "alt_text": "Team logo"})
        if step == 1:
            return ("tool", "insert_image", {"path": pic["png"] + ".missing"})
        return ("text", f"Picture in: paragraph {js(0).get('paragraph_index')} {js(0).get('width')}x{js(0).get('height')}. "
                        f"Missing file: {last[:160]} (end)")
    return ("text", "unknown media demo")


def _office_live(u, names, done, utext="", pics=(0, "")):
    """Scripted turns for the live Office E2E: each step is one document tool, chosen from what the earlier steps
    returned, the way a model works in the panel (reads first, fixes its own errors, retries refused writes, looks at
    a screenshot). `utext` is the panel's message (with its <doc_context>); `pics` the pictures shown so far."""
    step = len(done)
    last = done[-1]["content"] if done else ""
    m = re.search(r"<doc_context>(.*?)</doc_context>", utext, re.S)
    dc = _json(m.group(1)) if m else {}
    seen = f"Picture: {pics[0]} seen ({pics[1].rstrip(':')})" if pics[0] else "Picture: none"

    def js(i=-1):
        try:
            return json.loads(done[i]["content"])
        except (ValueError, IndexError, TypeError):
            return {}
    if re.search(r"live (ppt chart|ppt master|xl image|word image) demo", u):
        return _office_media(u, names, done)
    if "live xl demo" in u:
        if "set_cell_range" not in names:
            return ("text", "no document tools")
        plan = [
            ("get_workbook_info", {}),
            ("get_cell_ranges", {"sheetId": 1, "ranges": ["A1:C5"]}),
            ("set_cell_range", {"sheetId": 1, "range": "D1", "cells": [[{"value": "Total", "style": {"bold": True, "fill": "#DDEBF7"}}]]}),
            ("set_cell_range", {"sheetId": 1, "range": "D2", "cells": [[{"formula": "=B2+C2"}]], "copyToRange": "D3:D5"}),
            ("set_cell_range", {"sheetId": 1, "range": "E1:E2", "cells": [[{"value": "Share"}], [{"formula": "=D2/F1"}]], "copyToRange": "E3:E5"}),
        ]
        if step < len(plan):
            return ("tool",) + plan[step]
        if step == 5:                                   # the share formulas divide by an empty cell: fix them
            if "#DIV/0!" not in last:
                return ("text", "expected #DIV/0! in the last step, got: " + last[:300])
            return ("tool", "set_cell_range", {"sheetId": 1, "range": "E2", "allow_overwrite": True, "copyToRange": "E3:E5",
                                               "cells": [[{"formula": "=D2/SUM(D$2:D$5)", "style": {"numberFormat": "0.0%"}}]]})
        if step == 6:
            return ("tool", "set_cell_range", {"sheetId": 1, "range": "A1", "cells": [[{"value": "Area"}]]})
        if step == 7:                                   # refused: A1 holds "Region"; the user asked to rename it
            if "already holds data" not in last:
                return ("text", "expected the overwrite refusal, got: " + last[:300])
            return ("tool", "set_cell_range", {"sheetId": 1, "range": "A1", "cells": [[{"value": "Area"}]], "allow_overwrite": True})
        if step == 8:
            return ("tool", "modify_sheet_structure", {"sheetId": 1, "operation": "delete", "dimension": "rows", "reference": "5"})
        if step == 9:
            return ("tool", "modify_sheet_structure", {"sheetId": 1, "operation": "freeze", "dimension": "rows", "reference": "1"})
        if step == 10:
            return ("tool", "modify_workbook_structure", {"operation": "create", "sheetName": "Summary"})
        if step == 11:
            sid = js().get("sheetId")
            if not sid:
                return ("text", "no sheetId for Summary: " + last[:300])
            return ("tool", "set_cell_range", {"sheetId": sid, "range": "A1:B1", "cells": [[{"value": "Grand total"}, {"formula": "=SUM(Sales!D2:D4)"}]]})
        if step == 12:
            return ("tool", "modify_object", {"operation": "create", "sheetId": 1, "objectType": "chart",
                                              "properties": {"source": "A1:B4", "title": "Q1 by region", "anchor": "G2"}})
        if step == 13:                                  # code that deletes is asked about first; the test declines it
            return ("tool", "execute_office_js", {"code": "context.workbook.worksheets.getItem('Sales').getRange('A1:E1').clear();",
                                                  "explanation": "Office.js code: clear the header"})
        if step == 14:
            if "did not allow" not in last:
                return ("text", "expected the user to decline the code, got: " + last[:300])
            return ("tool", "screenshot_range", {"sheetId": 1, "range": "A1:E4", "explanation": "look at the table"})
        total = next((r["values"][0][1] for r in map(lambda m: _json(m["content"]), done) if r.get("sheet") == "Summary"), None)
        sel = dc.get("selection")
        sheets = ",".join(f"{x.get('name')}={x.get('usedRange')}" for x in dc.get("sheets", []))
        return ("text", f"Done. Grand total on Summary: {total}. Chart: {js(-3).get('chart')}. {seen}. "
                        f"Context: {dc.get('file')}; {sheets}; active {(dc.get('activeSheet') or {}).get('name')}; selection {sel}.")
    if "live ppt demo" in u:
        if "edit_slide_xml" not in names:
            return ("text", "no document tools")
        if "old office" in u:                           # PowerPointApi below 1.8: the slide edit says why it cannot
            if step == 0:
                return ("tool", "edit_slide_text", {"slide_index": 1, "shape_id": "3", "xml": "<a:p><a:r><a:t>x</a:t></a:r></a:p>"})
            return ("text", "That step failed: " + last[:300])
        if step == 0:
            return ("tool", "get_presentation_info", {})
        if step == 1:
            return ("tool", "list_slide_shapes", {"slide_index": 1})
        if step == 2:
            body = next((s for s in js().get("shapes", []) if s.get("placeholder") == "Body"), None)
            if not body:
                return ("text", "no body placeholder on slide 2: " + last[:300])
            return ("tool", "edit_slide_text", {"slide_index": 1, "shape_id": str(body["id"]), "xml":
                    '<a:p><a:r><a:rPr lang="en-US" b="1"/><a:t>Revenue up 12%</a:t></a:r></a:p>'
                    '<a:p><a:r><a:rPr lang="en-US"/><a:t>Costs flat & stable</a:t></a:r></a:p>'})
        if step == 3:
            return ("tool", "read_slide_xml", {"slide_index": 0})
        if step == 4:                                   # a wrong guess at the XML first
            return ("tool", "edit_slide_xml", {"slide_index": 0, "edits": [{"find": "<a:t>DRAFT</a:t>", "replace": "<a:t>Final</a:t>"}]})
        if step == 5:
            if "not in the slide XML" not in last:
                return ("text", "expected the find to fail, got: " + last[:300])
            return ("tool", "edit_slide_xml", {"slide_index": 0, "edits": [{"find": "<a:t>Draft</a:t>", "replace": "<a:t>Final</a:t>"}]})
        if step == 6:
            return ("tool", "add_slide", {"layout": "Title and Content", "title": "Risks", "body": "- Supply delays\n- FX swings", "position": 2})
        if step == 7:
            return ("tool", "duplicate_slide", {"slide_index": 1})
        if step == 8:
            return ("tool", "get_presentation_info", {})
        if step == 9:
            nxt = next((s["index"] for s in js().get("slides", []) if s.get("title") == "Next steps"), None)
            if nxt is None:
                return ("text", "no Next steps slide: " + last[:300])
            return ("tool", "delete_slides", {"slide_indices": [nxt]})
        if step == 10:
            return ("tool", "move_slide", {"slide_index": 3, "to_index": 1})
        if step == 11:
            return ("tool", "verify_slides", {})
        if step == 12:
            return ("tool", "screenshot_slide", {"slide_index": 1})
        return ("text", f"The deck is updated. {seen}. Context: {dc.get('slides')} slides. Check: " + done[-2]["content"][:200])
    if "live word demo" in u:
        if "edit_paragraphs" not in names:
            return ("text", "no document tools")
        if step == 0:
            return ("tool", "get_document_structure", {})
        if step == 1:
            return ("tool", "get_document_text", {})
        if step == 2:
            return ("tool", "set_track_changes", {"mode": "trackAll"})
        if step == 3:
            return ("tool", "search_replace", {"find": "teh", "replace": "the", "wholeWord": True})
        if step == 4:
            return ("tool", "edit_paragraphs", {"edits": [
                {"paragraph_index": 3, "action": "replace", "text": "Budget is $40,000."},
                {"paragraph_index": 4, "action": "insert_before", "ooxml":
                    '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Timeline</w:t></w:r></w:p>'
                    '<w:p><w:r><w:t>Design in July, build in August.</w:t></w:r></w:p>'},
                {"paragraph_index": 5, "action": "replace", "markdown": "- Hiring may slip\n- Vendor costs may rise"},
                {"paragraph_index": 1, "action": "insert_after", "text": "Launch a reliable app for field teams."}]})
        if step == 5:
            return ("tool", "get_document_text", {})
        lines = js(5).get("text", "") if step >= 6 else ""
        at = lambda word: next((int(ln[1:ln.index("]")]) for ln in lines.split("\n") if word in ln), None)  # noqa: E731
        if step == 6:
            if at("Budget") is None:
                return ("text", "no Budget paragraph: " + last[:300])
            return ("tool", "add_comment", {"paragraph_index": at("Budget"), "find": "$40,000", "comment": "Confirm with finance"})
        if step == 7:
            return ("tool", "get_paragraph_ooxml", {"paragraphIndex": at("Timeline")})
        if step == 8:
            return ("tool", "screenshot_document", {"page": 1})
        return ("text", f"Edited the plan with tracked changes on; the budget has a comment for finance. {seen}. "
                        f"Context: {dc.get('paragraphs')} paragraphs, tracking {dc.get('trackChanges')}. (end)")
    return ("text", "unknown live demo")


def goal_demo(messages, names, step):
    lu = max(i for i, m in enumerate(messages) if m["role"] == "user")
    u = str(messages[lu]["content"]).lower()
    if "goal ask demo" in u:                      # a goal turn that asks the user first (ask_user), then works
        if step == 0 and not any(m["role"] == "tool" and "answered" in str(m.get("content", "")) for m in messages):
            if "ask_user" not in names:
                return ("text", "I need to know the launch date and the owner before I write the plan.\nGOAL: NEEDS YOU: "
                                "What is the launch date, and who owns the launch?")
            return ("tool", "ask_user", {"questions": [{"header": "Date", "question": "When is the launch?",
                                                        "options": [{"label": "12 March", "recommended": True}, {"label": "1 April"}]},
                                                       {"header": "Owner", "question": "Who owns the launch?",
                                                        "options": [{"label": "Dana", "recommended": True}, {"label": "Sam"}]}]})
        if step <= 1:
            return _write(names, "plan.md", "# Launch plan\nLaunch: 12 March. Owner: Dana.\n- Risk: supplier delay\n"
                                            "- Risk: budget\n- Risk: hiring\n")
        return ("text", "Finished plan.md.\nGOAL: READY")
    if "goal demo" not in u:
        return None
    if step == 0:
        final = "last check:" in u
        body = ("# Launch plan\nLaunch: 12 March. Owner: Dana.\n- Risk: supplier delay\n- Risk: budget\n- Risk: hiring\n"
                if final else "# Launch plan\nLaunch: TBD\n- Risk: supplier delay\n")
        return _write(names, "plan.md", body)
    return ("text", ("Finished plan.md with the date, the owner and three risks." if "last check:" in u else
                     "Wrote a first draft of plan.md.") + "\nGOAL: READY")


def _asked_tools(messages, names):
    """A message holding TOOLS:[["read_document", {"path": "a.pdf"}], ...] is a list of tool calls to make in that order
    (all_tools.py). "REF" in a value: the first element of the page the browser showed last; "JOB": the last job's id."""
    lu = max((i for i, m in enumerate(messages) if m["role"] == "user" and "TOOLS:[" in str(m.get("content"))), default=None)
    if lu is None or any(m["role"] == "user" for m in messages[lu + 1:]):
        return None
    c = messages[lu]["content"]
    t = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    try:
        calls = json.JSONDecoder().raw_decode(t[t.index("TOOLS:[") + 6:])[0]
    except ValueError:
        return None
    done = [str(m.get("content")) for m in messages[lu + 1:] if m["role"] == "tool"]
    if len(done) >= len(calls):
        return ("text", f"Done: {len(done)} tool calls.")
    import re as _re
    name, args = calls[len(done)]
    seen = " ".join(done)
    ref, job = _re.findall(r"\[?(?:ref=)?(e\d+)\]", seen), _re.findall(r"job[ _]?(?:id)?[ :=\"']+([\w-]{6,})", seen)
    args = {k: (ref[0] if ref else "e1") if v == "REF" else (job[-1] if job else "none") if v == "JOB" else v for k, v in args.items()}
    full = next((n for n in names if n == name or n.endswith("__" + name)), None)
    if not full and name == "shell" and "exec_command" in names:
        return ("tool", "exec_command", {"cmd": args["command"]})
    server = "browser" if name.startswith(("browser_", "ui_")) or name == "view_output" else "meshpool-office"
    return ("tool", full or f"mcp__{server}__{name}", args)


def plan(messages, tools):
    names = {t["function"]["name"] for t in tools or []}
    asked = _asked_tools(messages, names)
    if asked:
        return asked
    g = goal_plan(messages, names)
    if g:
        return g
    if str(messages[0].get("content", "")).startswith("You are the INDEPENDENT REVIEWER"):   # the grader (0.0.11)
        ev = str(messages[-1].get("content", ""))
        fixed = "Fixed:" in ev
        items = [{"requirement": "A problem slide", "status": "met", "evidence": "slide 1 is titled Problem"},
                 {"requirement": "A solution slide", "status": "met", "evidence": "slide 2 is titled Solution"},
                 {"requirement": "A pricing slide with the three plan prices", "status": "met" if fixed else "not_met",
                  "evidence": "slide 3 shows Starter 9, Team 29, Business 99" if fixed else "no slide mentions pricing"},
                 {"requirement": "Slides are in English", "status": "met", "evidence": "all text is English"}]
        if not fixed:
            items.append({"requirement": "Charts render on a phone", "status": "unverified", "evidence": "no browser available to look"})
        return ("text", json.dumps({"expectations": [i["requirement"] for i in items], "verdict": "pass" if fixed else "partial",
                                    "acceptance": "accept" if fixed else "would_send_back",
                                    "acceptance_reasons": [] if fixed else ["You asked for a pricing slide and there is none."],
                                    "items": items, "blockers": [] if fixed else ["Pricing slide missing"],
                                    "fix": [] if fixed else ["Add a pricing slide with the three plan prices"]}))
    lu = max(i for i, m in enumerate(messages) if m["role"] == "user")
    lc = messages[lu]["content"]
    lt = (lc if isinstance(lc, str) else " ".join(x.get("text", "") for x in lc if isinstance(x, dict))).lower()
    if str(messages[0].get("content", "")).startswith("You are a reviewer. You did not build"):   # the look reviewer (agent/lookreview.py)
        who = ("a customer on her phone ordering a birthday cake from the bakery" if "bakery" in lt else
               "a finance director reading this memo before a board meeting" if "memo" in lt or "deck" in lt else
               "a shopper on her phone looking for fresh bouquets at the Petal flower shop")
        if "actions: up to" in lt:                                                    # the first call: persona and actions
            return ("text", json.dumps({"persona": who, "actions": [{"do": "click", "target": "Order now", "width": "phone"}]
                                        if "bakery" in lt else []}))
        broken = "sideways" in lt or "initgallery" in lt or "did not work" in lt
        probs = ([{"what": "sideways scrolling on the phone", "where": "the banner", "severity": "blocker"},
                  {"what": "a script error in place of the gallery", "where": "gallery", "severity": "major"}]
                 if broken else [])
        return ("text", json.dumps({"persona": who, "can_do_the_job": not broken, "problems": probs, "pass": not broken}))

    if "landing page demo" in lt:                           # the look-at-it review (agent/look.py, 0.0.18)
        step = len([m for m in messages[lu + 1:] if m["role"] == "tool"])
        review = "look at what you made" in lt
        page = LANDING_FIXED if review else LANDING_BUGGY
        if step == 0:
            return _write(names, "index.html", page)            # a Code chat: exec_command and a here-document
        return ("text", "Fixed the wide banner and the script error. The landing page is index.html."
                if review else "Made the landing page: index.html.")
    if "big job demo" in str(messages[-1].get("content", "")).lower() or any("big job demo" in str(m.get("content", "")).lower() for m in messages if m["role"] == "user"):
        done_ = [m for m in messages if m["role"] == "tool"]
        if not done_:
            return ("tool", "todo_write", {"items": [{"content": "Problem slide", "status": "completed"}, {"content": "Solution slide", "status": "completed"}, {"content": "Pricing slide", "status": "completed"}]})
        if any("[Independent review]" in str(m.get("content", "")) for m in messages if m["role"] == "user"):
            return ("text", "Fixed: added the pricing slide with the three plan prices.")
        return ("text", "Everything is done: the deck has problem, solution and pricing slides.")
    last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
    c = messages[last_user]["content"]
    utext = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    done = [m for m in messages[last_user + 1:] if m["role"] == "tool"]
    step = len(done)
    u = utext.lower()
    gd = goal_demo(messages, names, step)
    if gd:
        return gd
    if "office table demo" in u:                          # the Office panel: a table to insert into a sheet
        return ("text", "Here is the table:\n\n| Region | Sales | Share |\n|---|---:|---|\n| North | 120 | =B2/SUM(B$2:B$3) |\n| South | 80 | =B3/SUM(B$2:B$3) |\n\nInsert it where you like.")
    if "office live demo" in u:                           # 0.0.35: the panel's document tools, end to end
        if "set_cell_range" not in names:
            return ("text", "no document tools")
        if step == 0:
            return ("tool", "get_workbook_info", {})
        if step == 1:
            return ("tool", "set_cell_range", {"sheetId": 1, "range": "D1", "cells": [[{"value": "Total"}],
                                                                                   [{"formula": "=B2*2"}]]})
        if step == 2:
            return ("tool", "modify_workbook_structure", {"operation": "create", "sheetName": "Summary"})
        return ("text", "Added Total in D1:D2 and a Summary sheet. Last step: " + done[-1]["content"][:200])
    ru = max(i for i, m in enumerate(messages) if m["role"] == "user" and not _injected(m))
    rc = messages[ru]["content"]
    rtext = rc if isinstance(rc, str) else " ".join(x.get("text", "") for x in rc if isinstance(x, dict))
    if re.search(r"live (xl|ppt|word)( \w+)? demo", rtext.lower()):    # the live E2E (testkit/office_live.js); a screenshot's
        return _office_live(rtext.lower(), names, [m for m in messages[ru + 1:] if m["role"] == "tool"],   # image
                            rtext, _pictures(messages, ru))                                             # is not the user's
    if "office slide demo" in u:
        return ("text", "Quarterly results\n- Sales grew **12%**\n- Costs held flat\n- Two new regions")
    if "office question demo" in u and not done:
        return ("tool", "ask_user", {"questions": [{"question": "Which quarter?", "options": [{"label": "Q1"}, {"label": "Q2"}]}]}) if "ask_user" in names else ("text", "no ask_user")
    if "the goal of this chat" in u and "goal test" in u:   # /goal: three turns, one file each, then done
        n = sum(1 for m in messages if m["role"] == "user" and "the goal of this chat" in str(m["content"]).lower())
        if step == 0:
            return _write(names, f"goal{n}.txt", f"part {n}\n")
        return ("text", f"Wrote goal{n}.txt.\nGOAL: DONE" if n >= 3 else f"Wrote goal{n}.txt.\nGOAL: CONTINUE with part {n + 1}")
    if "raise all prices by 10%" in u:                     # Undo of an office edit (Maya's Flowers): set_range in place
        ed = next((n for n in names if n.endswith("edit_office_file")), "mcp__meshpool-office__edit_office_file")
        if step == 0:
            prices = [69, 42, 48, 150, 65, 38, 55, 72, 88, 135, 28, 59]
            return ("tool", ed, {"path": "Bouquet Price List.xlsx", "in_place": True, "operations": [
                {"op": "set_range", "sheet": "Inputs", "start": "C4", "values": [[round(p * 1.1, 2)] for p in prices]}]})
        return ("text", "All 12 prices in Bouquet Price List.xlsx are 10% higher.")
    mf = __import__("re").search(r"make the file (\S+)", u)
    if mf:                                                 # Undo and rewind tests: one file per message
        if step == 0:
            return _write(names, mf.group(1).strip(".,"), "made for " + mf.group(1) + "\n")
        return ("text", "Made " + mf.group(1).strip(".,") + ".")
    if "remember that" in u:                              # memory: shared by every agent through meshpool-assistant
        mem = next((n for n in names if n.endswith("memory_save")), None)
        if step == 0 and mem:
            fact = utext[utext.lower().index("remember that") + 14:].split("\n")[0].split("\u200b")[0].strip(" .")
            return ("tool", mem, {"fact": fact})
        return ("text", "Saved to memory: " + (done[-1]["content"][:120] if done else "no memory tool"))
    if "schedule a daily" in u:                           # scheduled tasks through meshpool-assistant
        sch = next((n for n in names if n.endswith("schedule_task")), None)
        if step == 0 and sch:
            return ("tool", sch, {"prompt": "Write a one-line market brief.", "when": "daily", "time": "08:30",
                                  "name": "Morning brief"})
        return ("text", "Scheduled: " + (done[-1]["content"][:160] if done else "no schedule tool"))
    if "what do you remember" in u:                       # the first message of a new chat carries memory
        return ("text", "Memory in my context: " + ("yes" if "prefers eur" in u else "no"))
    if "ok" == u.strip(" .") or "single word" in u:
        return ("text", "ok")
    if "word doc" in u:
        doc = next((n for n in names if n.endswith("make_document")), None)
        if step == 0 and doc:
            return ("tool", doc, {"markdown": "# Spend report\n\n- Cache hit **82%**\n\n| Team | Spend |\n|---|---|\n| Infra | 120 |", "filename": "spend.docx"})
        return ("text", "Saved. " + (done[-1]["content"][:200] if done else "no tool"))
    if "mcp" in u:
        calc = next((n for n in names if n.endswith("calculate")), None)
        if step == 0 and calc:
            return ("tool", calc, {"expression": "(1200*0.15)/12"})
        return ("text", f"The MCP calculator says: {done[-1]['content'] if done else 'no tool'}")
    if "think slowly" in u and "stopped your previous request" not in u:   # a model that takes 30 s to answer
        return ("text", "SLOW: done thinking.")
    if "fetch the slow page" in u:                         # a tool call that blocks for 30 s
        import re as _re
        url = (_re.search(r"https?://\S+", utext) or [None])[0]
        if step == 0 and url and "fetch_url" in names:
            return ("tool", "fetch_url", {"url": url})
        return ("text", "Fetched the slow page.")
    if "count slowly" in u:                               # a command that prints over a few seconds (live output)
        cmd = "for i in 1 2 3 4 5 6; do echo tick $i; sleep 1; done"
        if step == 0 and _run(names, cmd):                 # exec_command, shell, bash or terminal: what is offered
            return _run(names, cmd)
        return ("text", "Counted.")
    if "long task" in u and "stopped your previous request" not in u:
        if step == 0 and _run(names, "sleep 25; echo slept"):
            return _run(names, "sleep 25; echo slept")
        return ("text", "Long task finished.")
    if "check the website" in u:                         # the internet: a step Ask always asks about, sandbox or not
        cmd = "curl -sS --max-time 2 http://website.invalid/ || true"       # .invalid never resolves, so nothing leaves
        if step == 0 and _run(names, cmd):
            return _run(names, cmd)
        return ("text", "Website check: " + (done[-1]["content"][-80:].replace("\n", " ") if done else "no command tool"))
    if "say hello in french" in u:                      # a skill's instructions reached the model (Pi, ACP agents)
        return ("text", "Bonjour! (the claude-skill instructions were applied)")
    if "$claude-skill" in u:                             # built-in agents load a mentioned skill with use_skill
        if step == 0 and "use_skill" in names:
            return ("tool", "use_skill", {"name": "claude-skill"})
        if done and "french" in done[-1]["content"].lower():
            return ("text", "Bonjour! (the claude-skill instructions were applied)")
        return ("text", "The skill did not load: " + (done[-1]["content"][:120] if done else "no tool"))
    if "open the test page" in u:                        # browser use through the browser MCP server
        import re as _re
        url = (_re.search(r"https?://\S+", utext) or [None])[0]
        op = next((n for n in names if n.endswith("browser_open")), None)
        ty = next((n for n in names if n.endswith("browser_type")), None)
        if step == 0 and op and url:
            return ("tool", op, {"url": url.rstrip(".")})
        if step == 1 and ty:
            ref = (_re.search(r"\[(e\d+)\][^\n]*Date", done[-1]["content"]) or [None, "e1"])[1]
            return ("tool", ty, {"ref": ref, "text": "10/23/2016"})
        return ("text", "Browser: " + " || ".join(m["content"][:300].replace("\n", " ") for m in done))
    if "check the code" in u:                            # MH_OBSERVE tools in the app agent
        if step == 0 and "probe" in names:
            return ("tool", "probe", {"command": "python3 -m pytest -q"})
        return ("text", "Code tools: " + " || ".join(m["content"][:400].replace("\n", " ") for m in done))
    if "take a screenshot of my screen" in u:            # computer use
        sc = next((n for n in names if n.endswith("screenshot") and "browser" not in n), None)
        if step == 0 and sc:
            return ("tool", sc, {})
        return ("text", "Computer use: " + (done[-1]["content"][:300] if done else "no computer tool"))
    if "read the pdf" in u:
        if not _read(names, "report.pdf") and _run(names, "true"):
            # Codex 0.171 replica (every code chat since 0.0.16): no document reader, so its one command tool reads it
            if step == 0:
                return _run(names, "python3 -c \"import re; d=open('report.pdf','rb').read(); "
                                   "print('Pages:', len(re.findall(rb'/Type\\s*/Page\\b', d)))\"")
            return ("text", "Read: " + done[-1]["content"][-120:].replace("\n", " "))
        if step == 0 and _read(names, "report.pdf"):
            return _read(names, "report.pdf")
        rd = next((n for n in names if n.endswith("read_document")), None)
        if rd and step <= 3 and not any("Page" in m["content"] or "page" in m["content"] for m in done[1:]):
            return ("tool", rd, {"path": "model.pbix" if step == 1 else "report.pdf"})
        if step <= 2 and "tool_search" in names and not rd:      # Pi since 0.0.16: office tools load on request
            return ("tool", "tool_search", {"query": "read_document"})
        return ("text", "Read: " + " || ".join(m["content"][:120].replace("\n", " ") for m in done))
    if "markdown demo" in u:                              # a rich reply streamed slowly: headings, lists, a table, code
        return ("text", MARKDOWN_DEMO)
    if "chart demo" in u:                                 # a chart as data in the reply (G4)
        return ("text", 'Here it is:\n\n```chart\n{"type": "column", "title": "Sales by city", "labels": ["Cairo", "Dubai", '
                        '"Oman"], "values": [120, 95.5, 40]}\n```\n\nThat is the chart.')
    if "arabic demo" in u:                                # a reply in Arabic (read aloud picks an Arabic voice)
        return ("text", "الإيرادات زادت **12%** هذا الربع.")
    if "error demo" in u:                                 # the model fails half way through its reply
        return ("text", "FAILMID:Here is the start of the answer. The first point is that")
    if "show python code" in u:                           # a fenced code block (copy button, colours in the app)
        return ("text", "Here it is:\n\n```python\ndef add(a, b):\n    return a + b  # sum\n```\n\nThat is all.")
    if "think out loud" in u:                             # streamed reasoning_content before the answer
        return ("text", "THINK:I should answer briefly.|Done thinking.")
    if "hello" in u:
        if "exec_command" in names and not names & {"apply_patch", "write_file", "write"}:
            # Codex 0.171 replica (every code chat since 0.0.16): one command tool writes and runs the file
            if step == 0:
                return ("tool", "exec_command", {"cmd": "printf \"print('hello from meshpool')\\n\" > hello.py && "
                                                        "(python3 hello.py || python hello.py)"})
            return ("text", "I created **hello.py** and ran it. Output:\n```\n" + done[-1]["content"][-60:] + "\n```")
        if step == 0:                                    # write_file, apply_patch, write or a command tool
            return _write(names, "hello.py", "print('hello from meshpool')\n")
        if step == 1:
            run = _run(names, "python3 hello.py || python hello.py")     # exec_command, shell, bash or terminal
            if run:
                return run
            return ("text", "I created **hello.py**, but no tool to run commands was offered, so I did not run it.")
        return ("text", "I created **hello.py** and ran it. Output:\n```\n" + done[-1]["content"][-60:] + "\n```")
    if "finish" in u or "harness" in u:                 # one-shot harness engines: call finish
        if step == 0 and _run(names, "echo 42") and ("finish" not in names or "bash" in names):
            return _run(names, "echo 42")
        if "finish" in names:
            return ("tool", "finish", {"answer": "The answer is 42.", "evidence": ["echo 42"]})
        return ("text", "The answer is 42.")
    return ("text", "Hello from the mock model. I read your message: " + utext[:80])


def _fault(messages):
    """Fault injection: the last user message holds FAULT:<kind> (429, 402, 401, 500, slow, stall, cutnostop)."""
    for m in reversed(messages):
        if m.get("role") == "user":
            c = m.get("content"); t = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict))
            import re as _re
            k = _re.search(r"FAULT:(\w+)", t or ""); return k.group(1) if k else ""
    return ""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        info = __import__("os").environ.get("MOCK_LLM_INFO", "")      # optional {"discount_pct":..,"pricing_note":..}
        if self.path.endswith("/meshpool/info"):
            out = (info or "{}").encode()
            self.send_response(200 if info else 404); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out); return
        out = json.dumps({**({"meshpool": json.loads(info)} if info else {}), "object": "list", "data": [{"id": m, "object": "model", "owned_by": o, "context_length": 131072} for m, o in [("deepseek-v4.1-flash","deepseek"),("deepseek-v4.1","deepseek"),("z-ai/glm-5","z-ai"),("mistralai/devstral-2","mistralai"),("openai/gpt-5.1","openai"),("openai/gpt-5.1-mini","openai"),("deepseek/deepseek-v4.1-flash","deepseek"),("qwen/qwen3-coder","qwen"),("moonshotai/kimi-k2","moonshotai")]]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not body.get("model"):
            open("/tmp/mock_none.json","w").write(json.dumps(body)[:3000])  # LAST_NONE
        with open(LOG, "a") as f:
            f.write(json.dumps({"model": body.get("model"), "path": self.path, "auth": self.headers.get("Authorization"),
                                "stream": body.get("stream"), "cache_key": body.get("prompt_cache_key"),
                                "n_tools": len(body.get("tools") or []), "n_msgs": len(body.get("messages", [])),
                                "tool_names": [t["function"]["name"] for t in body.get("tools") or []],
                                "has_ctx": "No em dashes" in json.dumps(body), "has_mem": "The user prefers" in json.dumps(body),
                                "style": (lambda t: t.split("Writing style for your replies: ", 1)[1][:160] if "Writing style for your replies: " in t else "")(json.dumps(body))}) + "\n")
        if self.headers.get("Authorization") != "Bearer test-key-1234":
            self.send_response(401); self.end_headers(); self.wfile.write(b'{"error":"bad key"}'); return
        fault = _fault(body["messages"])
        if fault in ("429", "402", "401", "500"):                       # provider errors, plain JSON bodies
            msgs = {"429": "rate limit exceeded", "402": "insufficient credits: spend cap reached", "401": "invalid api key", "500": "internal error"}
            self.send_response(int(fault)); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"error": {"message": msgs[fault]}}).encode()); return
        if fault == "slow":                                             # a long wait before the first token
            time.sleep(float(__import__("os").environ.get("MOCK_FAULT_SLOW", "45")))
        if fault in ("stall", "cutnostop") and body.get("stream"):
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
            for w in ("Here ", "is ", "half "):
                self.wfile.write(b"data: " + json.dumps({"id": "x", "choices": [{"index": 0, "delta": {"content": w}}]}).encode() + b"\n\n"); self.wfile.flush()
            if fault == "stall":                                        # the stream goes silent, connection open
                time.sleep(float(__import__("os").environ.get("MOCK_FAULT_STALL", "300")))
            self.close_connection = True; return                       # cutnostop: closed with no finish_reason and no [DONE]
        time.sleep(float(__import__("os").environ.get("MOCK_LLM_DELAY", "0") or 0))   # a slower model, for screenshots
        p = plan(body["messages"], body.get("tools"))
        if p[0] == "text" and str(p[1]).startswith("SLOW:"):
            time.sleep(30)
        if p[0] == "tool":
            msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"call_{time.time_ns()}", "type": "function",
                   "function": {"name": p[1], "arguments": json.dumps(p[2])}}]}
        else:
            msg = {"role": "assistant", "content": p[1]}
        # an honest prompt size for a big request: a fixed 1000 reads as a server that cut the prompt (H-02, _prompt_cut)
        sent = int(len(json.dumps([body.get("messages"), body.get("tools") or []])) / 3.5) + 1
        usage = {"prompt_tokens": max(1000, sent), "completion_tokens": 50, "prompt_tokens_details": {"cached_tokens": 800}}
        if not body.get("stream"):
            if str(msg.get("content") or "").startswith("FAILMID:"):
                self.send_response(502); self.end_headers(); self.wfile.write(b'{"error":"upstream failed"}'); return
            if str(msg.get("content") or "").startswith("THINK:"):
                msg["content"] = msg["content"].split("|", 1)[1]
            out = json.dumps({"id": "x", "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}], "usage": usage}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out); return
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        def ev(d):
            self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n"); self.wfile.flush()
        if str(msg.get("content") or "").startswith("THINK:"):
            thought, msg["content"] = msg["content"][6:].split("|", 1)
            ev({"id": "x", "choices": [{"index": 0, "delta": {"reasoning_content": thought}}]})
        if str(msg.get("content") or "").startswith("FAILMID:"):       # half a reply, then the connection drops
            for w in msg["content"][8:].split(" "):
                ev({"id": "x", "choices": [{"index": 0, "delta": {"content": w + " "}}]})
                time.sleep(0.05)
            self.wfile.flush()
            self.close_connection = True
            return
        if msg.get("content"):
            words = msg["content"].split(" ")
            slow = msg["content"] == MARKDOWN_DEMO                    # slow enough to see a reply mid-stream
            for i, w in enumerate(words):
                ev({"id": "x", "choices": [{"index": 0, "delta": {"content": w + (" " if i < len(words) - 1 else "")}}]})
                time.sleep(0.12 if slow else 0.01)
        else:
            c = msg["tool_calls"][0]
            ev({"id": "x", "choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": c["id"], "type": "function",
                "function": {"name": c["function"]["name"], "arguments": ""}}]}}]})
            a = c["function"]["arguments"]
            for k in range(0, len(a), 7):
                ev({"id": "x", "choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": a[k:k + 7]}}]}}]})
        ev({"id": "x", "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls" if not msg.get("content") else "stop"}]})
        ev({"id": "x", "choices": [], "usage": usage})
        self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()


if __name__ == "__main__":                       # importable: a test can ask plan() which tool it would call
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
