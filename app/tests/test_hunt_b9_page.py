"""Found in use, 1 January 2027, ninth round, on the page. Stand-ins, no network.
B9_PICS=folder keeps the pictures; MH_TEST_UI_LANG=ar draws the Arabic page."""
import json
import os
import re
import shutil
import sys
import unicodedata
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ui_bugs018 import _code_chat, _fake_chat, app, page  # noqa: E402,F401 - fixtures

ARABIC = os.environ.get("MH_TEST_UI_LANG") == "ar"


def _picture(page, name):  # noqa: F811
    if os.environ.get("B9_PICS"):
        page.screenshot(path=f"{os.environ['B9_PICS']}/{name}{'-ar' if ARABIC else ''}.png")


# ---------- what the import from another app leaves behind ------------------------------------------------------------
@pytest.fixture
def claude(app):  # noqa: F811
    d = Path(app["work"]).parent / "home/.claude"
    (d / "commands").mkdir(parents=True)
    (d / "agents").mkdir()
    yield d
    shutil.rmtree(d)


def _left(page):  # noqa: F811
    page.evaluate("() => { document.querySelector('#impT')?.remove(); const b = document.createElement('div'); b.id = 'impT'; b.style.cssText = 'position:fixed;inset:40px 200px;z-index:99;background:var(--bg);overflow:auto'; document.body.appendChild(b); window.__done = importPanel(b); }")
    page.evaluate("() => window.__done")
    return page.evaluate("[...document.querySelectorAll('#impT .impleft')].map(x => x.innerText.replace(/\\s+/g, ' '))")


def test_the_import_list_names_what_stays_behind(page, claude):  # noqa: F811
    """Found in use 6.2-h19: `git push` was denied in Claude Code, and after the import nobody heard that meshpool doesn't hold it."""
    (claude / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Bash(git push:*)", "Read(<img src=x onerror=window.bad=1>\")"], "ask": ["WebFetch"]}}))
    (claude / "commands/month-end.md").write_text("Close the month.")
    (claude / "agents/clerk.md").write_text("You file papers.")
    said = _left(page)                                       # an agent that has only such things is shown too, with nothing to press
    _picture(page, "import-only")
    assert len(said) == 1 and all(x in said[0] for x in ("Claude Code", "Bash(git push:*)", "<img src=x onerror=window.bad=1>\")", "WebFetch", "month-end", "clerk"))
    assert page.query_selector("#impT #impGo") is None
    if not ARABIC:
        assert said[0].startswith("Not taken over from Claude Code. Rules that never allow: Bash(git push:*), Read(") and "Commands: month-end. Sub-agents: clerk. The rules do not hold in meshpool." in said[0]
    (claude / "skills/tidy-desk").mkdir(parents=True)
    (claude / "skills/tidy-desk/SKILL.md").write_text("---\nname: tidy-desk\ndescription: Tidies the desk\n---\nWrite it.")
    assert _left(page) == said
    page.click("#impT [data-key]")
    _picture(page, "import")
    page.click("#impT #impGo")
    page.wait_for_selector("#impT #impRes.ok")
    assert page.evaluate("document.querySelector('#impT .impleft').innerText.includes('git push')")      # and it still stands there after the import
    assert page.evaluate("window.bad") is None and page.errors == []


def test_the_import_list_is_short_about_many_rules_and_silent_about_none(page, claude):  # noqa: F811
    (claude / "settings.json").write_text(json.dumps({"permissions": {"deny": [f"Bash(tool{i:02d}:*)" for i in range(30)]}}))
    said = _left(page)[0]
    assert "tool19" in said and "tool20" not in said and "10" in said.split("tool19")[1]
    (claude / "settings.json").write_text("{}")
    assert _left(page) == [] and page.query_selector("#impT h3") is None
    (claude / "CLAUDE.md").write_text("Use tabs.")
    assert _left(page) == [] and page.query_selector("#impT #impGo") and page.errors == []


# ---------- Files and outputs in a folder that two chats share --------------------------------------------------------
def test_files_and_outputs_leave_out_what_another_chat_wrote(page):  # noqa: F811
    """Found in use 3.2-h16: this chat answered a question, another changed the workbook meanwhile, and the panel listed it here."""
    _fake_chat(page)
    def outs(turns, *events):
        return page.evaluate("""([turns, events]) => { S.cur.view = {...S.cur.view, turns}; S.cur.log = events; return outputFiles().map(o => o.path); }""", [turns, list(events)])
    def files(*paths, theirs=None):
        return {"type": "files", "files": [{"path": p, "inside": True, "new": True} for p in paths], **({} if theirs is None else {"shared": {"theirs": theirs, "ours": [], "unsure": []}})}
    book, cafe = "Invoices by supplier.xlsx", "عروض/Café.xlsx"
    assert outs([], files(book, theirs=[book])) == []
    assert outs([], files(book, "Memo.docx", theirs=[book])) == ["Memo.docx"]
    assert outs([], files(cafe, theirs=[unicodedata.normalize("NFD", cafe)])) == []
    assert outs([], files(book, theirs=[]), files(book, theirs=[book])) == [book]                            # made here, changed there later
    assert outs([], files(book, theirs=[book]), files(book, theirs=[])) == [book]                            # and the other way round
    assert outs([{"n": 1, "changed": [{"path": book, "status": "modified"}]}], files(book, theirs=[book])) == [book]     # both did
    assert outs([], files(book)) == [book] and page.errors == []                                             # a chat of an older version


# ---------- code that can be read ------------------------------------------------------------------------------------
PATCH = """--- a/report.py
+++ b/report.py
@@ -98,3 +98,3 @@ def total
 from letters import total
-def rent(flat, name="Mrs Haddad"):
+def rent(flat, name="Mrs Haddad", months=12):
 # إيجار السيد حداد في الشقة
@@ -12345,1 +12345,2 @@
 a = 1
+b = "%s"
""" % ("aVeryLongWord" * 9)


@pytest.mark.parametrize("patch,digits", [(PATCH, 5), ("--- /dev/null\n+++ b/new.py\n@@ -0,0 +1,2 @@\n+import os\n+import re\n", 3), ("--- a/old.py\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-import os\n-import re\n", 3)])
def test_side_by_side_gives_the_code_the_room(page, patch, digits):  # noqa: F811
    """Found in use 5.1-h10: the "@@" row, one cell over all four, set the widths, so a line number had as much room as the code, and words were cut."""
    r = page.evaluate("""p => { document.body.insertAdjacentHTML('beforeend', `<div class="sbs-wrap" id="sbsT" style="position:fixed;inset-block-start:0;right:0;width:439px;z-index:99;background:var(--bg)">${splitHTML(p)}</div>`);
        const box = document.querySelector('#sbsT'), row = [...box.querySelectorAll('tr:not(.f, .h)')], r = document.createRange();
        const lines = t => { r.selectNodeContents(t); return [...new Set([...r.getClientRects()].map(b => Math.round(b.top)))].length; };
        return {w: [...row[0].children].map(c => c.getBoundingClientRect().width), over: box.scrollWidth - box.clientWidth, num: Math.max(...[...box.querySelectorAll('.ln')].filter(c => c.textContent).map(lines)),
                cut: row.flatMap(x => [...x.querySelectorAll('.tx')]).filter(c => { const n = c.firstChild, t = c.textContent; if (!n || t.includes('aVery')) return false;
                  return [...t.matchAll(/[\\p{L}]+/gu)].some(m => { r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length); return new Set([...r.getClientRects()].map(b => Math.round(b.top))).size > 1; }); }).length}; }""", patch)
    _picture(page, f"side-by-side-{digits}")
    a, code, b, code2 = r["w"]
    assert a == b and a < 25 + 8 * digits and abs(code - code2) < 1 and code > 160 and r["over"] <= 0
    assert r["num"] == 1 and r["cut"] == 0 and page.errors == []


@pytest.mark.parametrize("dark", [False, True])
def test_the_word_found_in_a_file_can_be_read(page, dark):  # noqa: F811
    """Found in use 5.1-h9: the current hit was a strong orange patch over its letters, 1.5 to 1."""
    page.emulate_media(color_scheme="dark" if dark else "light")
    work = Path(page.app["work"]) / "alpha"
    (work / "find.py").write_text('def rent(flat):  # the default rent\n    return "def"\n\naaa = 1\n', encoding="utf-8")
    cid = _code_chat(page, str(work))
    page.wait_for_function("id => S.cur?.id === id && S.cur.view", arg=cid)
    page.evaluate("() => openPreview(curRoot(), 'find.py')")
    page.wait_for_selector("#edTa")
    page.click("#edFindBtn")
    page.fill("#edFq", "def")
    page.wait_for_selector("#edFm mark.cur")
    got = page.evaluate("""() => { const c = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
        const rgba = v => { c.clearRect(0, 0, 1, 1); c.fillStyle = v; c.fillRect(0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data]; };
        const lum = a => { const f = a.slice(0, 3).map(x => (x /= 255) <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4); return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]; };
        return [...document.querySelectorAll('#edFm mark')].map(m => { const s = getComputedStyle(m), ink = rgba(s.color), on = rgba(s.backgroundColor), [x, y] = [lum(ink), lum(on)].sort((p, q) => q - p);
          return {ratio: (x + .05) / (y + .05), full: ink[3] === 255 && on[3] === 255, on: on.join()}; }); }""")
    _picture(page, f"find-{'dark' if dark else 'light'}")
    assert len(got) == 3 and all(m["full"] and m["ratio"] >= 4.5 for m in got)
    assert got[0]["on"] != got[1]["on"] == got[2]["on"]      # the one the arrows stand on is told apart
    page.fill("#edFq", "aa")                                 # hits never overlap: the letters of the layer are those of the file
    assert page.evaluate("document.querySelector('#edFm').textContent === document.querySelector('#edTa').value + '\\n'") and page.errors == []


# ---------- the search in Settings ------------------------------------------------------------------------------------
def _found(page, *words):  # noqa: F811
    return [page.evaluate("""q => { const i = $('#mnavq'); i.value = q; i.dispatchEvent(new Event('input')); return $$('.mnav [data-g]:not([hidden])').map(b => b.dataset.hit); }""", w) for w in words]


def test_settings_search_finds_the_rows_on_the_pages(page):  # noqa: F811
    """Found in use 1.1-h1: "No settings match." for words that stand on the pages: only their names and a list kept by hand were read."""
    page.evaluate("() => { openSettings('profile'); }")
    page.wait_for_selector("#mnavq")
    assert _found(page, "language", "reply language", "motion", "contrast", "transcript width", "saved rules", "quiet hours", "storage limit") == [
        ["profile"], ["profile"], ["appearance"], ["appearance"], ["appearance"], ["permissions"], ["notify"], ["data"]]
    assert _found(page, "your name", "plans folder", "brave")[0][0] == "profile" and _found(page, "plans folder", "brave") == [["advanced"], ["web"]]       # rows named by the settings file
    assert page.evaluate("document.querySelector('#madv').open") is False or _found(page, "crash report") == [["advanced"]]
    # what was found before is found as before, first: by a page's name or by the words kept for it
    assert [x[0] for x in _found(page, "ask before", "folder", "approval", "sign in", "theme", "memory")] == ["permissions", "permissions", "permissions", "general", "appearance", "personal"]
    assert _found(page, "esc(", "zzz", "language zzz", "innerhtml") == [[], [], [], []] and page.query_selector("#mnavNone")
    assert all(len(x) < 5 for x in _found(page, "chat", "meshpool", "new")) and page.errors == []
    if ARABIC:
        assert _found(page, "لغة الرد", "الحركة", "حركة") == [["profile"], ["appearance"], ["appearance"]]


def test_every_row_in_settings_is_found(page):  # noqa: F811
    missed = []
    for sec in ("profile", "appearance", "notify", "personal", "styles", "permissions", "data", "advanced"):
        page.evaluate("s => { openSettings(s); }", sec)
        page.wait_for_selector("#mbody :is(.sr-t > b, .field > span)")
        for row in page.evaluate("[...document.querySelectorAll('#mbody :is(.sr-t > b, .field > span:first-child, .switchrow)')].map(x => x.innerText.trim()).filter(x => x.length > 4)"):
            if sec not in _found(page, row)[0]:
                missed.append((sec, row, _found(page, row)[0]))
    assert [m for m in missed if not m[2]] == [] and page.errors == []
