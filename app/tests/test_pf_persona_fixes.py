"""Persona tester fixes for 0.0.18 (PF-nn): Office files open in another app, chat titles, the keep-awake process,
memory categories and the onboarding import."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
from docx import Document

from meshpool_harness.agent import office_mcp_server as O


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / ".home"))
    return tmp_path


def _memo(p: Path, text: str = "The budget is 4,000.") -> bytes:
    d = Document()
    d.add_paragraph(text)
    d.save(str(p))
    return p.read_bytes()


def _text(p: Path) -> str:
    return "\n".join(x.text for x in Document(str(p)).paragraphs)


# ---------- PF-02: an in-place Office edit wrote over a file another app had open -----------------------------------

@pytest.mark.parametrize("lock, app", [(".~lock.Halden-memo.docx#", "LibreOffice"),
                                       ("~$Halden-memo.docx", "Microsoft Office"),
                                       ("~$lden-memo.docx", "Microsoft Office")])     # Word shortens long names
def test_pf02_open_file_gets_a_copy_not_an_in_place_write(project, lock, app):
    memo = project / "Halden-memo.docx"
    before = _memo(memo)
    (project / lock).write_text("user,host,123;")
    msg, err = O.edit_office_file("Halden-memo.docx", [{"op": "replace_text", "find": "4,000", "replace": "4,500"}],
                                  in_place=True)
    assert not err, msg
    assert memo.read_bytes() == before                          # the open file is left alone
    copy = project / "Halden-memo (edited).docx"
    assert "4,500" in _text(copy)
    assert f"open in {app}" in msg and "Halden-memo.docx is unchanged" in msg and str(copy) in msg


def test_pf02_excel_owner_file_and_a_named_output_that_is_open(project):
    from openpyxl import Workbook, load_workbook
    wb = Workbook()
    wb.active["A1"] = 1
    wb.save(str(project / "Budget.xlsx"))
    wb.save(str(project / "Out.xlsx"))
    (project / "~$Budget.xlsx").write_bytes(b"x")
    msg, err = O.edit_office_file("Budget.xlsx", [{"op": "set_cell", "sheet": "Sheet", "cell": "A1", "value": 2}],
                                  in_place=True)
    assert not err and "open in Microsoft Office" in msg, msg
    assert load_workbook(str(project / "Budget.xlsx"))["Sheet"]["A1"].value == 1
    assert load_workbook(str(project / "Budget (edited).xlsx"))["Sheet"]["A1"].value == 2
    (project / ".~lock.Out.xlsx#").write_text("x")             # an explicit output that is open elsewhere
    msg, err = O.edit_office_file("Budget.xlsx", [{"op": "set_cell", "sheet": "Sheet", "cell": "A1", "value": 3}],
                                  output="Out.xlsx")
    assert not err and "open in LibreOffice" in msg, msg
    assert load_workbook(str(project / "Out.xlsx"))["Sheet"]["A1"].value == 1
    assert load_workbook(str(project / "Out (copy).xlsx"))["Sheet"]["A1"].value == 3


def test_pf02_no_lock_still_edits_in_place(project):
    memo = project / "Halden-memo.docx"
    _memo(memo)
    (project / "~$other.docx").write_text("x")                  # another file's lock does not count
    msg, err = O.edit_office_file("Halden-memo.docx", [{"op": "replace_text", "find": "4,000", "replace": "4,500"}],
                                  in_place=True)
    assert not err and msg.startswith("Changed"), msg
    assert "4,500" in _text(memo)


# ---------- PF-03: chat titles cut a path in the middle and stopped at "Hi" -----------------------------------------

@pytest.mark.parametrize("first, title", [
    ("Summarise the PDF at /home/daniel/Reports/q3.pdf", "Summarise the PDF at q3.pdf"),
    ("Hi! The file budget.xlsx has errors, fix them", "The file budget.xlsx has errors, fix them"),
    ("Hi!\nPlease tidy ~/Documents/notes.md", "Tidy notes.md"),
    ("Hello, can you read C:\\Users\\dan\\Docs\\memo.docx", "Read memo.docx"),
    ('Hey Sam, what is in "/home/d/My Reports/q 3.pdf"?', "What is in q 3.pdf"),
    ("Summarise /home/daniel/Reports/2024/Quarterly-financial-statements-final.pdf please",
     "Summarise Quarterly-financial-statements-final.pdf…"),
    ("hi there", "Hi there"),
    ("/plan build a thing", "Build a thing"),
    ("Compare this and/or that", "Compare this and/or that"),
])
def test_pf03_titles_keep_paths_whole_and_skip_greetings(first, title):
    from meshpool_harness.ui.agent_api import nice_title
    assert nice_title(first) == title


def test_pf03_agent_title_does_not_cut_a_path_at_80_characters(tmp_path):
    from meshpool_harness.agent.core import Agent
    from meshpool_harness.ui.agent_api import nice_title
    from test_agent_robustness import _script
    msg = "Summarise the PDF at /home/daniel/Reports/2024/Board/Finance/Quarterly/statements/final-version.pdf"
    a = Agent(str(tmp_path), mode="auto")
    _script(a, [{"role": "assistant", "content": "Done."}])
    a.send(msg)
    assert a.title == msg
    assert nice_title(a.title) == "Summarise the PDF at final-version.pdf"
    b = Agent(str(tmp_path), mode="auto")
    _script(b, [{"role": "assistant", "content": "Done."}])
    b.send("Hi!\nThe file budget.xlsx has errors")
    assert nice_title(b.title) == "The file budget.xlsx has errors"


# ---------- PF-04: onboarding copied another app's chats unless unticked, said "1 chats", and began at step 2 -------

APP_JS = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "app.js"


def test_pf04_chat_import_is_opt_in_with_a_plural_that_fits():
    js = APP_JS.read_text(encoding="utf-8")
    assert '<input type="checkbox" id="oLocal">' in js and 'id="oLocal" checked' not in js
    en = json.loads((APP_JS.parent / "strings" / "en.json").read_text(encoding="utf-8"))
    # the count stands by itself, so both texts fit one chat and many ("1 chats imported." was the finding)
    assert "T('onb.copy_past_chats'" in js and en["onb.copy_past_chats"] == "Copy my past chats from {apps} into meshpool ({n})"
    assert "T('onb.chats_imported'" in js and en["onb.chats_imported"] == "Chats imported: {n}" and "} chats imported." not in js
    assert 'store("onbFull", 1)' in js.split("function showOnboarding()", 1)[1].split("\n}", 1)[0]


def test_pf04_a_start_without_the_model_step_says_step_1(tmp_path):
    import re
    import shutil
    import subprocess
    js = APP_JS.read_text(encoding="utf-8")
    src = re.search(r"^const onbSteps = .*$", js, re.M).group(0)
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed: the read checks passed")
    probe = tmp_path / "probe.js"
    step = json.loads((APP_JS.parent / "strings" / "en.json").read_text(encoding="utf-8"))["signin.step"]
    probe.write_text(f"const T = (k, v) => k === 'signin.step' ? {json.dumps(step)}.replace(/{{(\\w+)}}/g, (_, x) => v[x]) : k;\n"
                     "let full = null; const store = k => k === 'onbFull' ? full : null;\n" + src + "\n"
                     "const say = h => h ? h.match(/<small>(.*?)<\\/small>/)[1] + ' ' + (h.match(/class=\"on\"/g) || []).length : '-';\n"
                     "console.log([say(onbSteps(2))].join('|'));\n"
                     "full = 1; console.log([say(onbSteps(1)), say(onbSteps(2))].join('|'));\n")
    out = subprocess.run([node, str(probe)], capture_output=True, text=True, timeout=30).stdout.splitlines()
    # CXO U-OB9: importing is an optional link, not step 3. The full first run has two steps; without the model step
    # the folder step is the only one and draws no step line.
    assert out == ["-", "Step 1 of 2 1|Step 2 of 2 2"]


# ---------- PF-05: systemd-inhibit that exits at once stayed a zombie child for the whole turn ----------------------

def test_pf05_a_holder_that_exits_is_reaped_and_not_started_again(monkeypatch):
    import subprocess
    from meshpool_harness import awake as AW
    monkeypatch.setattr(AW, "_count", 0)
    monkeypatch.setattr(AW, "_proc", None)
    monkeypatch.setattr(AW, "_gave_up", False, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("MH_KEEP_AWAKE", raising=False)
    # what systemd-inhibit does with no D-Bus: "Failed to connect to bus", exit 1
    monkeypatch.setattr(AW, "_command", lambda: [sys.executable, "-c", "raise SystemExit(1)"])
    made, real = [], subprocess.Popen

    def popen(*a, **k):
        made.append(real(*a, **k))
        return made[-1]
    monkeypatch.setattr(AW.subprocess, "Popen", popen)
    AW.hold()
    try:
        t0 = time.time()
        while made[0].returncode is None and time.time() - t0 < 5:    # nothing here waits on it: only the app can
            time.sleep(0.05)
        assert made[0].returncode == 1                                # reaped while the turn still runs
        assert AW._proc is None
    finally:
        AW.release()
    AW.hold()                                                          # the next turn does not start a dead holder
    AW.release()
    assert len(made) == 1


# ---------- PF-06: "Write in British English and sign emails ..." was filed under People -----------------------------

@pytest.mark.parametrize("text, cat", [
    ("Write in British English and sign emails as Daniel Okafor, Finance Director", "preferences"),
    ('Write in British English and sign emails to clients "Best, Dan"', "preferences"),
    ("Signs emails with Kind regards, Dan", "preferences"),
    ("Use British spelling", "preferences"),
    ("Replies in French to the Paris team", "preferences"),
    ("My manager is Sara", "people"),                     # unchanged
    ("Works with Omar on the launch", "people"),
    ("Speaks Arabic and English", "about"),
    ("Sara signs off the budget", "about"),
    ("Uses Excel for the forecast", "tools"),
])
def test_pf06_writing_instructions_are_how_you_like_work(text, cat):
    from meshpool_harness import memstore as MS
    assert MS.classify(text) == cat


def test_pf06_a_stated_fact_lands_under_how_you_like_work(tmp_path, monkeypatch):
    from meshpool_harness import assistant as A
    from meshpool_harness import memstore as MS
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    MS._ENSURED.clear()
    MS._CACHE.clear()
    A.save_settings(memory_on=True, instructions_on=True)
    f, made = MS.add("Write in British English and sign emails as Daniel, Finance Director")
    assert made and f["category"] == "preferences"
    assert MS.CATEGORY_LABELS[f["category"]] == "How you like work"


# ---------- PF-07 / PF-08: past-chat search and the chat count, after importing another app's chats ----------------

@pytest.fixture
def imported(tmp_path, monkeypatch):
    """A fresh home with one chat (from a ChatGPT export) and one Claude Code session from this computer."""
    import json
    import meshpool_harness.agent.core as core
    import meshpool_harness.ui.agent_api as A
    from meshpool_harness import chat_import as CI
    from test_chat_import import chatgpt_zip
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mp"))
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "mp" / "runs"))
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "user" / ".claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "user" / ".codex"))
    (tmp_path / "mp").mkdir()
    proj = tmp_path / "user" / "code" / "etl"
    proj.mkdir(parents=True)
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "mp" / "runs" / "sessions")
    monkeypatch.setattr(A, "SESSIONS", tmp_path / "mp" / "runs" / "sessions")
    monkeypatch.setattr(A, "_ROWS", {})
    monkeypatch.setattr(A, "_RAW", {})
    cc = tmp_path / "user" / ".claude" / "projects" / "-code-etl"
    cc.mkdir(parents=True)
    rows = [{"type": "summary", "summary": "Fix the loader"},
            {"type": "user", "cwd": str(proj), "timestamp": "2026-05-01T09:00:00Z",
             "message": {"role": "user", "content": "The loader dropped the header and many rows"}},
            {"type": "assistant", "cwd": str(proj), "timestamp": "2026-05-01T09:00:05Z",
             "message": {"role": "assistant", "content": [{"type": "text", "text": "Fixed the parser."}]}}]
    (cc / "s1.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    CI.import_export(str(chatgpt_zip(tmp_path / "gpt.zip")), context=False)
    assert CI.import_local(["claude-code"])["imported"] == 1
    return tmp_path


def test_pf07_search_finds_every_word_in_any_order(imported):
    from meshpool_harness.ui import agent_api as A
    from meshpool_harness.ui import hub as HUB
    one = [h["title"] for h in A.search("dropped")]
    assert one == ["Fix the loader"]
    for q in ("dropped rows", "rows dropped", "ROWS   header dropped"):
        hits = A.search(q)
        assert [h["title"] for h in hits] == ["Fix the loader"], q
        assert "dropped" in hits[0]["snippet"]
    assert A.search("dropped columns") == []                   # every word must be there
    assert [h["title"] for h in A.search("tier enterprise")] == ["Pricing the Q3 launch"]
    groups = {g["key"]: [i["title"] for i in g["items"]] for g in HUB.search("rows dropped")["groups"]}
    assert groups.get("code") == ["Fix the loader"]
    groups = {g["key"]: [i["title"] for i in g["items"]] for g in HUB.search("launch pricing")["groups"]}
    assert groups.get("sessions") == ["Pricing the Q3 launch"]


def test_pf08_settings_counts_chats_as_the_sidebar_does(imported):
    from meshpool_harness.ui import agent_api as A
    from meshpool_harness.ui import hub as HUB
    from meshpool_harness.ui import account_api as SV
    rows = A.listing()
    sidebar_chats = [r for r in rows if not HUB.is_code_session(r)]
    d = SV.data_info()
    assert len(sidebar_chats) == 1 and d["chats"] == 1          # it said "2 chats" next to a list of one
    assert d["code"] == 1 and d["total"] == 2
    js = (Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "settings.js").read_text(encoding="utf-8")
    assert "code session${d.code === 1" in js and "d.total" in js
