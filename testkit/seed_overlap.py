"""What overlap_audit.js needs on top of seed_heavy.py, synth_long_session.py and seed_memory.py: long names everywhere,
a project with files, chats with every kind of card, real documents to preview, code chats with changes and a pull
request, and scheduled tasks. Usage: seed_overlap.py HOME [PROJECT_DIR]"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

home = Path(sys.argv[1]).resolve()
proj = Path(sys.argv[2] if len(sys.argv) > 2 else f"{home}-proj").resolve()
os.environ["MESHPOOL_HOME"] = str(home)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from meshpool_harness import assistant as A  # noqa: E402
from meshpool_harness import project_store as PS  # noqa: E402

LONG = "Quarterly revenue reconciliation and supplier price comparison for the whole of the Gulf region, second draft"
WORD = "supplier_price_comparison_2026_q3_final_reviewed_by_finance_v12"
now = time.time()


def git(*a):
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *a], cwd=proj, check=True, capture_output=True)


# ---------- a code project: a repository with changes
proj.mkdir(parents=True, exist_ok=True)
(proj / "src").mkdir(exist_ok=True)
(proj / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
(proj / "README.md").write_text("# Demo\n\nA small project.\n", encoding="utf-8")
(proj / "src" / f"{WORD}.py").write_text("x = 1\n", encoding="utf-8")
git("init", "-q", "-b", "main")
git("add", "-A")
git("commit", "-qm", "init")
git("checkout", "-qb", "feature/a-rather-long-branch-name-for-the-price-comparison")
(proj / "src" / "calc.py").write_text("def add(a, b):\n    \"\"\"Add two numbers.\"\"\"\n    return a + b\n\n\ndef total(rows):\n    return sum(rows)\n", encoding="utf-8")
(proj / "src" / "new_file.py").write_text("print('new')\n", encoding="utf-8")

# ---------- projects
long_pj = PS.create(LONG, "A project whose name, description and files are all longer than the space they get. " * 3,
                    "Write in plain English. Lead with the answer.")["id"]
code_pj = PS.create("Website redesign", "The marketing site.", link={"type": "folder", "path": str(proj)})["id"]
PS.update(long_pj, pinned=True)
PS.update(code_pj, pinned=True)
for name, text in ((f"{WORD}.md", "# Notes\n"), ("board-notes.md", "The board meets on 3 March.\n")):
    PS.knowledge_add(long_pj, name, text.encode())

# ---------- real documents in the chat's folder
work = home / "chatwork"
work.mkdir(exist_ok=True)
from docx import Document  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from PIL import Image  # noqa: E402
from pptx import Presentation  # noqa: E402

d = Document()
d.add_heading("Board summary", 1)
for i in range(12):
    d.add_paragraph(f"Paragraph {i + 1}. Revenue grew by 12% to $4.2M, led by the new plan.")
d.save(work / "Board summary Q3.docx")
wb = Workbook()
ws = wb.active
ws.title = "Revenue"
wb.create_sheet("A sheet with a rather long name")
wb.create_sheet("Notes")
for r in range(60):
    ws.append([f"Region {r}", r * 1000, r * 3.5, "A longer note that runs past the width of its column"] + list(range(12)))
wb.save(work / f"{WORD}.xlsx")
pr = Presentation()
for i in range(5):
    s = pr.slides.add_slide(pr.slide_layouts[1])
    s.shapes.title.text = f"Slide {i + 1}: revenue grew in every region"
    s.placeholders[1].text = "North\nSouth\nEast"
pr.save(work / "Launch deck.pptx")
Image.new("RGB", (900, 500), (31, 111, 208)).save(work / "chart.png")
(work / "Pricing notes.md").write_text("# Pricing\n\n- One\n- Two\n\n| A | B |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
(work / "Site mock.html").write_text("<h1>Hello</h1><p>A page.</p>", encoding="utf-8")
FILES = ["Board summary Q3.docx", f"{WORD}.xlsx", "Launch deck.pptx", "Pricing notes.md", "Site mock.html"]


def chat(sid, title, events, *, kind="cowork", workdir=work, at=now - 300, **meta):
    f = home / "runs" / "sessions" / sid
    f.mkdir(parents=True, exist_ok=True)
    for e in events:
        e.setdefault("t", at)
    harness = "meshpool-code" if kind == "code" else "meshpool-work"
    msgs = [{"role": "system", "content": "system"}]
    msgs += [{"role": e["type"], "content": e["text"]} for e in events if e["type"] in ("user", "assistant")]
    (f / "session.json").write_text(json.dumps({
        "id": sid, "workdir": str(workdir), "title": title, "created": at, "updated": at, "harness": harness, "kind": kind,
        "usage": {"in": 1, "cached": 0, "out": 1, "calls": 1}, "events": events, "messages": msgs}), encoding="utf-8")
    (f / "transcript.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    (f / "transcript.state.json").write_text('{"running": false}', encoding="utf-8")
    (f / "meta.json").write_text(json.dumps({"kind": kind, "mode": "auto", "plan": False, "unread": False, "scratch": False, **meta}), encoding="utf-8")


def step(i, name, summary, out="Done\n", ok=True):
    return [{"type": "tool_start", "id": f"c{i}", "name": name, "summary": summary, "mcp": False, "diff": ""},
            {"type": "tool_end", "id": f"c{i}", "name": name, "ok": ok, "denied": False, "output": out}]


def end(**kw):
    return {"type": "turn_end", "turn": {"in": 12000, "cached": 900, "out": 800, "calls": 4},
            "session": {"in": 12000, "cached": 900, "out": 800, "calls": 4}, "context": None, **kw}


ANSWER = ("### Quarterly summary\n\nRevenue grew **12%** to $4.2M, led by *the new plan*.\n\n- Three new customers signed\n"
          "- Churn fell to 2.1%\n\n| Region | Revenue | Change | Owner | Comment |\n|---|---|---|---|---|\n"
          "| North | $1.9M | +14% | Layla Haddad | Ahead of plan since the second month |\n| South | $2.3M | +10% | Omar | On plan |\n\n"
          "```python\ndef growth(a, b):\n    return (b - a) / a  # a comment that makes this line longer than the narrow column can show at once\n```\n\n"
          "> Numbers are unaudited.\n")
ev = [{"type": "user", "text": "Make the board pack from the workbook. " + LONG, "images": [], "plan": False},
      {"type": "assistant", "text": "I will read the workbook first.", "streamed": True, "has_tools": True},
      *step(1, "read_file", f"{WORD}.xlsx"), *step(2, "bash", "python3 build_pack.py --input " + WORD + ".xlsx --region gulf"),
      *step(3, "write_file", "Board summary Q3.docx"), *step(4, "bash", "python3 check.py", "Traceback: no such file\n", ok=False),
      {"type": "assistant", "text": ANSWER, "streamed": True, "has_tools": False},
      {"type": "files", "files": [{"path": p, "name": p, "inside": True, "new": True} for p in FILES]}, end(),
      {"type": "user", "text": "Show the chart here", "images": [], "plan": False},
      {"type": "assistant", "text": "Here is the chart.", "streamed": True, "has_tools": False},
      {"type": "files", "files": [{"path": "chart.png", "name": "chart.png", "inside": True, "new": True}]}, end()]
chat("20261220-100000-0001", LONG, ev, project_id=long_pj, pinned=True)
chat("20261220-100000-0002", "A chat that failed", [
    {"type": "user", "text": "Compare the prices", "images": [], "plan": False}, *step(1, "read_file", "prices.csv"),
    {"type": "error", "text": "The model did not answer. Check your connection and try again.", "again": True, "detail": "HTTP 502 Bad Gateway\nupstream connect error"},
    {"type": "user", "text": "Again", "images": [], "plan": False},
    {"type": "interrupted", "text": "Stopped because meshpool was closed.", "restarted": True}, end()], at=now - 400)
chat("20261220-100000-0003", "Fix the price comparison and its rather long module name", [
    {"type": "user", "text": "Add a total function", "images": [], "plan": False},
    {"type": "plan", "items": [{"text": "Read the module", "status": "completed"}, {"text": "Add the function and a test for it, and run the whole suite", "status": "in_progress"}, {"text": "Report", "status": "pending"}]},
    *step(1, "bash", "git status --short"), *step(2, "bash", "sed -n 1,200p src/" + WORD + ".py"),
    {"type": "assistant", "text": "I added `total` to `src/calc.py`.", "streamed": True, "has_tools": False}, end()],
     kind="code", workdir=proj, at=now - 500, project_id=code_pj,
     pr={"number": 39, "title": "Add totals to the price comparison", "draft": True, "additions": 128, "deletions": 34, "repo": "acme/site"})
chat("20261220-100000-0004", WORD, [
    {"type": "user", "text": WORD * 3, "images": [], "plan": False},
    {"type": "assistant", "text": "`" + WORD * 3 + "`", "streamed": True, "has_tools": False}, end()], kind="code", workdir=proj, at=now - 90000)

A.add_task(LONG[:78], "Check supplier prices, compare them with last week and tell me what moved. " * 4, "weekly")
A.add_task("Morning briefing", "Summarise my calendar and unread mail before the day starts.", "weekdays")
print("seeded overlap")
