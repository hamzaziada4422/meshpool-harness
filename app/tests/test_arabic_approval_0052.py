"""The approval card in Arabic (0.0.52): people agree to things on it, so no word of it may stay English, and its text
must name the buttons exactly as they are labelled, in both languages. The titles come from the server in English;
strings/en.json holds each one under ap.*, and what no string knows is asked about as it is, never guessed at."""
from __future__ import annotations

import json
import re
import shutil
import socket
import subprocess
from pathlib import Path

import pytest

from f1_support import App, new_page, sync_api

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
LATIN = re.compile(r"[A-Za-z]{2,}")


def _ar(titles: list, prefix: str = "ap.") -> list:
    """TW(prefix, title) in Arabic for each title, with node: the same code the page runs."""
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    en, ar = (json.loads((UI / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    prog = ("global.window = global; global.document = {documentElement: {}}; window.MP_STRINGS = "
            + json.dumps({"lang": "ar", "en": en, "cur": ar}) + ";\n" + (UI / "i18n.js").read_text(encoding="utf-8")
            + f"\nconsole.log(JSON.stringify({json.dumps(titles)}.map(x => TW({json.dumps(prefix)}, x))));")
    out = subprocess.run([node, "-"], input=prog, capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-800:]
    return json.loads(out.stdout)


def _english_left(s: str) -> list:
    """The Latin words outside the isolated parts (file names, commands) of an Arabic sentence, but product names."""
    return [w for w in LATIN.findall(re.sub("\u2066[^\u2069]*\u2069", "", s))
            if w not in ("meshpool", "PowerPoint", "Word", "PDF", "Office", "git", "commits", "stash", "reset", "hard",
                         "clean", "worktree", "gitignore", "xargs", "MCP", "mcp", "json")]


COMMANDS = {
    "rm -rf build": "build", "rm old.xlsx": "old.xlsx", "curl https://website.invalid/a": "website.invalid", "pip install pandas": "pandas",
    "git push": "", "git clone https://example.invalid/x": "", "git checkout -- a.py": "a.py", "git reset --hard": "", "git clean -fd": "",
    "git stash": "", "cat a.csv b.csv": "a.csv", "ls": "", "python3 calc.py": "calc.py", "python3 -c 'print(1)'": "", "cat ~/.ssh/id_rsa": "",
    "which python3 node": "", "find / -name x": "", "sed -i s/a/b/ a.txt": "a.txt", "echo hi > out.txt": "out.txt", "make all": "make",
    "ls && python3 a.py && make": "3", "soffice --headless --convert-to pdf Board.pptx": "Board.pptx",
    "cat > chart.py <<'EOF'\nimport csv\nopen('a.csv')\nEOF\npython3 chart.py": "chart.py", "python3 - <<'EOF'\nprint(1)\nEOF": "",
    "sudo dropdb prod": "",
}


def test_every_command_title_the_server_writes_has_an_arabic_sentence():
    from meshpool_harness.agent import core as K
    titles, want = [], []
    for cmd, name in COMMANDS.items():
        t = K._plain_command_title(cmd, "/work")
        s = str(K.approval_view("bash", t, cmd).get("sum") or "")
        for x in (t, s.rstrip("?") + "?" if s else t):
            titles.append(x)
            want.append((cmd, name if name in x else ""))
    for t, a, b, (cmd, name) in zip(titles, _ar(titles), _ar([re.sub(r"\)\?$", ")", t) for t in titles]), want, strict=True):
        a = a or b                                      # apTitle: "... from the internet? (pip install x)" has no mark at its end
        assert a, f"no Arabic for {t!r} ({cmd})"
        assert not _english_left(a), (t, a)
        assert name in a, (t, a)                       # what it acts on is never lost


def test_office_titles_and_lines_have_an_arabic_sentence(tmp_path):
    from meshpool_harness.agent import core as K
    calls = [("make_deck", {"save_as": "Q3.pptx", "files": ["a.csv"]}), ("make_deck", {}), ("make_document", {"filename": "Memo.docx"}),
             ("make_pdf", {"filename": "Memo.pdf"}), ("add_slides", {"deck": "Q3.pptx"}), ("convert_document", {"path": "Q3.pptx", "to": "pdf"}),
             ("convert_document", {"path": "Q3.docx", "to": "odt"}), ("analyze_data", {"files": ["a.csv"]}), ("office_task", {"engine": "sheets"}),
             ("fill_template", {"path": "T.docx"}), ("merge_decks", {"output": "All.pptx"}), ("other_tool", {"path": "x.docx"}),
             ("edit_office_file", {"path": "Memo.docx", "operations": [{"op": "tracked_delete", "find": "old text"}, {"op": "tracked_replace", "find": "a", "replace": "b"}]}),
             ("edit_office_file", {"path": "Memo.docx", "operations": [{"op": "replace_text", "find": "a", "replace": "b"}]}),
             ("edit_office_file", {"path": "Memo.docx", "output": "New.docx", "operations": [{"op": "replace_text", "find": "a", "replace": "b"}, {"op": "append_paragraph", "text": "end"}]}),
             ("edit_office_file", {"path": "B.xlsx", "operations": [{"op": "add_row"}, {"op": "delete_rows", "row": 4}, {"op": "freeze_panes"}]}),
             ("edit_office_file", {"path": "B.xlsx", "operations": [{"op": "insert_rows", "row": 4}]}),
             ("edit_office_file", {"path": "B.xlsx", "operations": [{"op": "insert_rows", "row": 4, "count": 2}]}),
             ("edit_office_file", {"path": "B.xlsx", "operations": [{"op": "rename_sheet", "sheet": "S1", "name": "S2"}]}),
             ("edit_office_file", {"path": "B.xlsx", "operations": [{"op": "set_format", "range": "B2:B9", "format": "pct"}]}),
             ("edit_office_file", {"path": "B.xlsx", "operations": [{"op": "roll_forward"}]}),
             ("edit_office_file", {"path": "B.xlsx", "operations": [{"op": "roll_forward", "periods": 3, "sheet": "S1"}]}),
             ("edit_office_file", {"path": "B.xlsx", "operations": [{"op": "roll_forward", "to": "Q3 2026", "actual": "2026"}, {"op": "freeze_panes"}]}),
             ("edit_office_file", {"path": "B.xlsx", "operations": [{"op": "add_like", "like": "قطاع ب", "name": "قطاع ج"}, {"op": "freeze_panes"}]}),
             ("edit_office_file", {"path": "B.xlsx", "operations": [{"op": "add_like", "like": "قطاع ب", "name": "قطاع ج", "inputs": [{"cell": "B3", "value": 0.2}, {"cell": "B4", "value": 30}]}]})]
    titles, lines = [], []
    for tool, args in calls:
        t, ls = K.office_card("mcp__meshpool_office__" + tool, args, tmp_path)
        titles.append(t + "?")
        lines += ls
    for t, a in zip(titles + lines, _ar(titles + lines), strict=True):
        assert a and not _english_left(a), (t, a)


def test_what_follows_the_last_period_of_a_roll_is_in_arabic_too():
    """The period's own name is kept as it is written, and must not take the rest of the sentence with it."""
    rest = "roll the model forward to Q3 2026; put in the actual figures of FY 2026; freeze the top rows"
    for t in (f"Change B.xlsx: {rest}?", f"Change B.xlsx: {rest}; 1 cell in column C (C4 to 5)?"):
        a = _ar([t])[0]
        kept = re.findall("\u2066([^\u2069]*)\u2069", a)
        assert kept[:3] == ["B.xlsx", "Q3 2026", "FY 2026"] and not any(w in a for w in ("roll", "figures", "freeze")), a


def test_the_questions_skip_permissions_still_asks_have_an_arabic_sentence():
    src = (UI.parent / "core" / "dangerous.py").read_text(encoding="utf-8")
    whys = [re.sub(r"\{.*?\}(?=[ ,.)])", "X", w.split(" if ")[0]) for w in re.findall(r'return f?"(It [^"]+)"', src)]
    whys = [w for w in whys if "{" not in w and "It X " not in w] + ["It force-pushes the shared branch main, which rewrites history others have.",
                                                "It deletes the shared branch main, which rewrites history others have."]
    assert len(whys) >= 18
    for w, a in zip(whys, _ar([w + " Go ahead?" for w in whys]), strict=True):
        assert a and not _english_left(a), (w, a)


def test_a_title_nobody_knows_is_not_guessed_at():
    got = _ar(["Frobnicate the widget", "Write a.py and run it (something else)?", "Fly to the moon Go ahead?"])
    assert got[0] is None and got[2] is None
    assert "something else" in (got[1] or "something else")


# ---- the card itself, in a real browser ----------------------------------------------------------------------------
def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module", params=["ar", "en"])
def page(request, tmp_path_factory):
    app = App(tmp_path_factory.mktemp("appr" + request.param), _port(), _port(), extra_env={"MH_TEST_UI_LANG": request.param})
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 860)
        pg.lang = request.param
        yield pg
        b.close()
    app.stop()


SHOW = """ev => { clearTimeout(S.cur?.pollT); S.cur = {id: "x1", total: 1, next: 0, log: [], tools: {}, turn: 0, outs: {}, view: {id: "x1", state: "waiting", scratch: ev.folder === false, workdir: "/work/Budget"}};
  $("#col").innerHTML = ""; S.mode = "chat";
  applyEv({type: "tool_start", id: "t1", name: "bash", summary: ev.detail, i: 1});
  applyEv({type: "approval", id: "ap1", i: 2, ...ev});
  const c = $("#appr-ap1");
  return {text: c.textContent, why: $(".apwhy", c).textContent, title: $("b", c).textContent, buttons: $$(".acts button", c).map(b => b.textContent), tips: $$(".acts [title]", c).map(b => b.title), step: $("#tool-t1").textContent}; }"""


def _show(page, kind, title, detail, **more):
    from meshpool_harness.ui.agent_api import _approval_view
    return page.evaluate(SHOW, {"kind": kind, "title": title, "detail": detail, "scope": "", "folder": True, "folder_name": "Budget",
                                **_approval_view(kind, title, detail), **more})


def test_the_text_names_the_buttons_as_they_are_labelled(page):
    r = _show(page, "bash", "Use the internet (website.invalid)?", "curl https://website.invalid/a", folder=False)
    allow, deny = r["buttons"][0], r["buttons"][-1]
    quoted = re.findall("[«“]([^»”]+)[»”]", r["why"])
    assert quoted == [allow, deny], r
    o = _show(page, "bash", "Run it?", "x", options=[{"id": "a", "kind": "allow_always", "label": "Yes, always"}, {"id": "b", "kind": "reject_once", "label": "No"}])
    assert re.findall("[«“]([^»”]+)[»”]", o["why"]) == o["buttons"], o          # an outside agent's own choice of buttons


def test_every_word_of_the_card_is_in_the_chosen_language(page):
    r = _show(page, "bash", "Use the internet (website.invalid)?", "curl https://website.invalid/a")
    if page.lang == "en":
        assert r["title"] == "Use the internet (website.invalid)?"
        assert r["buttons"] == ["Allow just this", "Allow for this whole chat", "Always allow in Budget", "Deny"]
        assert "Needs your approval" in r["step"] and "Details" in r["text"]
        return
    said = re.sub("\u2066[^\u2069]*\u2069", "", " ".join([r["title"], r["why"], *r["buttons"], *r["tips"], r["text"].replace("curl https://website.invalid/a", "")]))
    assert _english_left(said) == [], said
    assert "website.invalid" in r["title"] and "Needs your approval" not in r["step"]
    u = _show(page, "read", "Frobnicate the widget", "{}")
    assert "Frobnicate the widget" in u["title"] and u["title"].startswith("هل توافق")      # unknown words: shown, under an Arabic question


def test_the_answer_stays_in_the_chosen_language_and_the_step_row_moves_on(page):
    _show(page, "bash", "Use the internet (website.invalid)?", "curl https://website.invalid/a")
    got = page.evaluate("""() => { applyEv({type: "approval_done", id: "ap1", decision: "yes", i: 3}); const c = $("#appr-ap1"); return [c.textContent, $("#tool-t1 .st").textContent]; }""")
    assert got[1] == ""
    assert ("Allowed." in got[0]) == (page.lang == "en") and not re.search("[?؟]", got[0]), got
