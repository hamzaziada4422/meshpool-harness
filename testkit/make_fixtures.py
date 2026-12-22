"""The fixtures the consumer journeys need (testkit/run_all.sh, e2e_full.py, journeys.py; list in JOURNEYS.md): a fake
home with the skills and MCP servers the importer reads, and a project folder with one file of each kind the previews
open. Two runs into the same folder write the same bytes, and nothing here uses the network.

    python testkit/make_fixtures.py QA_DIR      makes QA_DIR/fakehome and QA_DIR/proj-src
"""
from __future__ import annotations

import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_doc_fixtures import _pbix, _picture  # noqa: E402

DATE = "2026-01-02T03:04:05Z"

# The app starts this over stdio (journeys.py: an MCP tool is called in chat)
CALC_MCP = '''"""Smallest stdio MCP server with one tool, `calculate`, for testkit/journeys.py."""
import json
import sys


def send(obj):
    sys.stdout.write(json.dumps(obj) + "\\n")
    sys.stdout.flush()


for line in sys.stdin:
    try:
        msg = json.loads(line)
    except ValueError:
        continue
    mid, method = msg.get("id"), msg.get("method")
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2024-11-05",
              "capabilities": {"tools": {}}, "serverInfo": {"name": "calc", "version": "1"}}})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": [{"name": "calculate",
              "description": "Evaluate an arithmetic expression.",
              "inputSchema": {"type": "object", "properties": {"expression": {"type": "string"}},
                              "required": ["expression"]}}]}})
    elif method == "tools/call":
        expr = msg["params"]["arguments"].get("expression", "0")
        try:
            value = eval(expr, {"__builtins__": {}})   # test fixture only: arithmetic from the mock model
        except Exception as exc:  # noqa: BLE001
            value = str(exc)
        send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": str(value)}]}})
    elif mid is not None:
        send({"jsonrpc": "2.0", "id": mid, "result": {}})
'''

PARAGRAPHS = [
    "Revenue grew 12 percent in the first quarter, led by three new customers and one large renewal in the north.",
    "Costs held flat. Cloud spend fell after two unused clusters were shut down, and hiring stayed on plan.",
    "Next quarter the team opens two regions, moves billing to the new system and reviews supplier prices again.",
    "The main risk is a late delivery from one supplier. A second supplier is ready to start within two weeks.",
]
ROWS = [("Region", "Revenue", "Costs"), ("North", 1900, 1240), ("South", 2300, 1510), ("East", 1120, 830), ("West", 980, 760)]


def _text(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode("utf-8"))                 # bytes: the same file on Windows


def _same_zip(p: Path, data: bytes | None = None) -> None:
    """Rewrite a zip (docx, pptx, xlsx, pbix) with fixed times, so a second run writes the same bytes."""
    src = zipfile.ZipFile(io.BytesIO(p.read_bytes() if data is None else data))
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as out:
        for name in src.namelist():
            body = src.read(name)
            if name == "docProps/core.xml":             # created and modified
                body = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", DATE.encode(), body)
            info = zipfile.ZipInfo(name, (2026, 1, 2, 3, 4, 4))
            info.compress_type = zipfile.ZIP_DEFLATED
            out.writestr(info, body)


def fake_home(home: Path, python: str) -> None:
    # mock_llm.py answers the skill journey only when it reads "say hello in french"
    _text(home / ".claude/skills/claude-skill/SKILL.md",
          "---\nname: claude-skill\ndescription: Greets the user in French.\n---\n\nSay hello in French.\n")
    _text(home / ".codex/skills/codex-skill/SKILL.md",
          "---\nname: codex-skill\ndescription: Writes a short changelog.\n---\n\nWrite a short changelog.\n")
    _text(home / "calc_mcp.py", CALC_MCP)
    _text(home / ".config/Claude/claude_desktop_config.json", json.dumps(
        {"mcpServers": {"desk-server": {"command": python, "args": [str(home / "calc_mcp.py")]}}}, indent=1) + "\n")
    _text(home / ".cursor/mcp.json", json.dumps(
        {"mcpServers": {"cursor-server": {"command": "echo", "args": ["cursor"]}}}, indent=1) + "\n")
    _text(home / ".codex/config.toml", '[mcp_servers.codex-server]\ncommand = "echo"\nargs = ["codex"]\n')


def _docx(p: Path) -> None:
    import docx
    d = docx.Document()
    d.add_heading("Quarterly report", 1)
    for t in PARAGRAPHS:
        d.add_paragraph(t)
    tb = d.add_table(rows=0, cols=3)
    for r in ROWS:
        for cell, v in zip(tb.add_row().cells, r):
            cell.text = str(v)
    d.save(str(p))
    _same_zip(p)


def _pptx(p: Path) -> None:
    from pptx import Presentation
    pr = Presentation()
    for title, body in (("Quarterly report", PARAGRAPHS[:2]), ("Next steps", PARAGRAPHS[2:])):
        s = pr.slides.add_slide(pr.slide_layouts[1])
        s.shapes.title.text = title
        s.placeholders[1].text = "\n".join(body)
    pr.save(str(p))
    _same_zip(p)


def _xlsx(p: Path) -> None:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Regions"
    for r in ROWS:
        ws.append(r)
    notes = wb.create_sheet("Notes")
    for t in PARAGRAPHS:
        notes.append([t])
    wb.save(str(p))
    _same_zip(p)


def _report_pdf(p: Path) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    st = getSampleStyleSheet()
    t = Table([[str(c) for c in r] for r in ROWS])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey)]))
    SimpleDocTemplate(str(p), pagesize=A4, title="Quarterly report", invariant=1).build(
        [Paragraph("Quarterly report", st["Title"]), Paragraph(" ".join(PARAGRAPHS), st["BodyText"]), Spacer(1, 12), t])


def project(d: Path) -> None:
    d.mkdir(parents=True, exist_ok=True)
    _docx(d / "sample.docx")
    _pptx(d / "sample.pptx")
    _xlsx(d / "sample.xlsx")
    _text(d / "data.csv", "month,revenue,costs\n" + "".join(
        f"{2024 + i // 12}-{i % 12 + 1:02d},{1000 + 37 * i},{700 + 21 * i}\n" for i in range(30)))
    _report_pdf(d / "report.pdf")
    _picture(["Invoice 2041", "Total due: 1,250.00 EUR", "Due date: 15 March 2026"]).save(
        d / "scan.pdf", "PDF", creationDate=time.gmtime(0), modDate=time.gmtime(0))
    _pbix(d / "model.pbix")
    _same_zip(d / "model.pbix")
    _picture(["Привет, мир!", "Счёт номер 2041", "Итого: 1250 рублей"]).save(d / "ru.png")
    _text(d / "attached.txt", "A note to attach to a message.\n")
    _text(d / "notes/readme.md", "# Notes\n\nFiles for the consumer journeys (testkit/make_fixtures.py).\n")


def main(qa: Path, python: str = sys.executable) -> None:
    qa = qa.resolve()
    fake_home(qa / "fakehome", python)
    project(qa / "proj-src")
    print(f"Made {qa / 'fakehome'} and {qa / 'proj-src'}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python testkit/make_fixtures.py QA_DIR")
    main(Path(sys.argv[1]))
