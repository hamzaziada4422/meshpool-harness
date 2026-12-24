"""REVIEWEDITS in the real app: after a reply that changed files, a person sees what changed in each one, keeps it all,
puts it all back or puts back one change, and goes on chatting. A scripted model makes real edits to a document, a
workbook, a deck and a script (review_support.py); nothing here calls a paid model.

What the page offers (the engine behind it: test_review_edits.py):

- "5 files changed" under the reply ([data-diff], as today) opens the changes, in a chat and in a code session alike:
  `#rv`, one `.rv-file[data-path]` for each file, one `.rv-change[data-change]` for each change with the old and the new
  words, `[data-rv="back"]` on each change, and `[data-rv="keep_all"]` and `[data-rv="back_all"]` once.
- Nothing asks for an answer: the edits are in the files already, and someone who only wants the result never sees `#rv`.
- GET /api/agent/<chat>/changes?turn=N and POST /api/agent/<chat>/put_back {turn, path, change}. Putting back leaves the
  conversation alone, works while the agent is busy with other files, and the agent is told with the next message."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

import openpyxl
import pytest
import review_support as R
from f1_support import sync_api

ASK = "Raise the prices everywhere"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    a = R.App(tmp_path_factory.mktemp("review"))
    yield a
    a.stop()


@pytest.fixture(scope="module")
def pw():
    exe = os.environ.get("MH_TEST_CHROMIUM") or next((x for x in ("/opt/pw-browsers/chromium",) if os.path.exists(x)), None)
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch(**({"executable_path": exe, "args": ["--no-sandbox"]} if exe else {}))
        except Exception as e:  # noqa: BLE001
            if os.environ.get("CI"):
                raise
            pytest.skip(f"no Chromium for Playwright here: {e}")
        yield b
        b.close()


@pytest.fixture()
def chat(app, tmp_path):
    """A chat whose one reply changed four files and made one: (folder, chat id, reply number)."""
    d = tmp_path / "Shop"
    d.mkdir()
    R.make_files(d)
    sid = app.new_chat(d)
    v = app.ask(sid, ASK, [R.edit_command(d)])
    assert v["state"] == "idle" and v["turns"], v["state"]
    assert R.cells(d / "Budget.xlsx")["B2"] == 11, "the scripted agent did not edit the files"
    return d, sid, v["turns"][-1]["n"]


def _open(pw, app, sid, lang="en", theme="light", width=1280, height=860):
    app.call("/api/settings", {"values": {"MH_UI_LANG": lang}})
    pg = pw.new_page(viewport={"width": width, "height": height})
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.add_init_script(f"try {{ localStorage.setItem('mp_onbDone', '1'); localStorage.setItem('mp_theme', JSON.stringify('{theme}')); }} catch (e) {{}}")
    pg.goto(app.base + "/")
    pg.wait_for_function("() => typeof S === 'object' && S.projects && S.projects.length > 0", timeout=30000)
    pg.evaluate("id => openThread(id)", sid)
    pg.wait_for_selector("#col .turnfoot [data-diff]", timeout=30000)
    return pg


def _changes(pg):
    """Open the changes from the reply's own button, the only place a new user looks."""
    pg.locator("#col .turnfoot [data-diff]").last.click()
    try:
        pg.wait_for_selector("#rv .rv-change", timeout=6000)
    except sync_api.TimeoutError:
        pytest.fail("'files changed' shows no change, only: " + repr(pg.evaluate("(document.querySelector('#pbody') || {}).innerText")))


def _row(pg, name):
    return pg.locator(f'#rv .rv-file[data-path="{name}"]')


def _until(fn, secs=15):
    end = time.time() + secs
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.2)
    return False


def test_files_changed_shows_each_change_in_plain_words(app, chat, pw):
    d, sid, _ = chat
    pg = _open(pw, app, sid)
    _changes(pg)
    for name, words in {"Proposal.docx": ["100 pounds", "120 pounds", "30 days", "14 days"], "Budget.xlsx": ["Prices", "B2", "10", "11"],
                        "Pitch.pptx": ["Slide 2", "4,000", "5,000", "What happens next"], "shop.py": ["n * 10", "n * 12"]}.items():
        text = _row(pg, name).inner_text()
        assert not [w for w in words if w not in text], (name, text)
    assert _row(pg, "Summary.md").count() == 1
    assert not re.search(r"binary|@@|\bturn \d|undefined|null", pg.locator("#rv").inner_text(), re.I)
    assert not pg.errors


def test_one_change_goes_back_and_the_chat_goes_on(app, chat, pw):
    d, sid, _ = chat
    pg = _open(pw, app, sid)
    _changes(pg)
    _row(pg, "Budget.xlsx").locator('.rv-change [data-rv="back"]').first.click()
    assert _until(lambda: R.cells(d / "Budget.xlsx")["B2"] == 10), "the cell did not go back"
    assert R.cells(d / "Budget.xlsx")["B3"] == 22 and R.doc_text(d / "Proposal.docx")[1].startswith("The price is 120")
    assert pg.locator(".dlg").count() == 0                                  # one small change needs no question
    assert pg.locator("#col .msg-user").count() == 1                        # the conversation stays, unlike Undo
    # the person goes on typing with the changes open, and the agent knows what was put back
    n = len((app.tmp / "mock.jsonl").read_text().splitlines())
    app.cases.write_text(json.dumps({"What is next": []}))
    pg.fill("#input", "What is next?")
    pg.press("#input", "Enter")
    pg.wait_for_function("() => document.querySelectorAll('#col .msg-user').length === 2", timeout=20000)
    app.idle(sid)
    sent = "\n".join((app.tmp / "mock.jsonl").read_text().splitlines()[n:])
    assert re.search(r"put back[^\"]{0,200}Budget\.xlsx|Budget\.xlsx[^\"]{0,200}put back", sent), "the agent was not told, so it works from the old values"


def test_put_back_all_and_keep_all(app, chat, pw):
    d, sid, _ = chat
    new = {p.name: p.read_bytes() for p in d.iterdir()}
    pg = _open(pw, app, sid)
    _changes(pg)
    pg.click('#rv [data-rv="keep_all"]')
    pg.wait_for_selector("#rv", state="hidden", timeout=8000)
    assert {p.name: p.read_bytes() for p in d.iterdir()} == new
    _changes(pg)                                                            # changed their mind: still there
    pg.click('#rv [data-rv="back_all"]')
    if pg.locator(".dlg [data-a='1']").count():
        pg.click(".dlg [data-a='1']")
    assert _until(lambda: not (d / "Summary.md").exists() and R.cells(d / "Budget.xlsx")["B3"] == 20)
    assert R.doc_text(d / "Proposal.docx") == R.PARAS and (d / "shop.py").read_text() == R.CODE
    assert pg.locator("#col .msg-user").count() == 1


def test_a_code_session_has_the_same_view(app, tmp_path, pw):
    d = tmp_path / "Shop"
    d.mkdir()
    R.make_files(d)
    sid = app.new_chat(d, "code")
    app.ask(sid, ASK, [R.edit_command(d)])
    pg = _open(pw, app, sid)
    _changes(pg)
    assert "120 pounds" in _row(pg, "Proposal.docx").inner_text()
    _row(pg, "shop.py").locator('.rv-change [data-rv="back"]').first.click()
    assert _until(lambda: "n * 10" in (d / "shop.py").read_text()) and "tax(price(n))" in (d / "shop.py").read_text()


def test_a_change_goes_back_while_the_agent_works_on_something_else(app, chat):
    d, sid, n = chat
    ch = next(f for f in app.call(f"/api/agent/{sid}/changes?turn={n}")["files"] if f["path"] == "Budget.xlsx")["changes"][0]
    app.send(sid, "wait for it", ["sleep 8"])
    assert _until(lambda: app.call(f"/api/agent/{sid}?since=0")["state"] == "working")
    r = app.call(f"/api/agent/{sid}/put_back", {"turn": n, "path": "Budget.xlsx", "change": ch["id"]})
    assert r["put_back"] == ["Budget.xlsx"] and R.cells(d / "Budget.xlsx")["B2"] == 10
    v = app.idle(sid)
    assert not (v["turns"][-1].get("changed") if v["turns"][-1]["n"] != n else None), "the person's choice was booked to the agent's reply"


def test_nobody_is_asked_anything(app, chat, pw):
    """Calm: the result is there, the box is free, and the changes open only when asked for."""
    d, sid, _ = chat
    pg = _open(pw, app, sid)
    assert pg.locator("#rv").count() == 0 and pg.locator(".dlg").count() == 0
    assert pg.evaluate("document.activeElement.id") == "input" or pg.locator("#input").is_enabled()


@pytest.mark.parametrize("lang,theme,width,height", [("en", "light", 1280, 860), ("en", "dark", 420, 700), ("ar", "light", 420, 700), ("ar", "dark", 1280, 860)])
def test_languages_themes_and_a_small_window(app, chat, pw, lang, theme, width, height):
    d, sid, _ = chat
    pg = _open(pw, app, sid, lang, theme, width, height)
    _changes(pg)
    box = pg.evaluate("""() => { const r = document.querySelector('#rv').getBoundingClientRect(), b = [...document.querySelectorAll('#rv [data-rv]')];
        return {left: r.left, right: r.right, wide: document.documentElement.scrollWidth, dir: getComputedStyle(document.querySelector('#rv')).direction,
                out: b.filter(x => { const q = x.getBoundingClientRect(); return q.width && (q.left < -1 || q.right > innerWidth + 1); }).length, n: b.length,
                small: b.filter(x => { const q = x.getBoundingClientRect(); return q.height < 24; }).length}; }""")
    assert box["n"] >= 10 and not box["out"] and not box["small"] and box["left"] >= -1 and box["right"] <= width + 1 and box["wide"] <= width + 1, box
    assert box["dir"] == ("rtl" if lang == "ar" else "ltr")
    if lang == "ar":
        words = pg.evaluate("""() => { const own = [...document.querySelectorAll('#rv [data-rv], #rv .rv-where, #rv h3')].map(x => (x.innerText || '') + ' ' + (x.getAttribute('aria-label') || '')).join(' ');
            return own.replace(/[\\w.-]+\\.(docx|xlsx|pptx|py|md)/g, '').replace(/\\b(Prices|[A-Z]{1,3}\\d+)\\b/g, ''); }""")
        assert re.search("[\u0600-\u06ff]", words) and not re.search("[A-Za-z]{3,}", words), words
    assert not pg.errors


MIXED = """
import os, sys
if os.path.exists(__file__ + ".done"):                  # the scripted model repeats its command when a later message quotes the request
    sys.exit()
open(__file__ + ".done", "w").close()
import openpyxl, docx
from docx.enum.section import WD_ORIENT
from openpyxl.chart import LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import PatternFill
wb = openpyxl.load_workbook("Budget.xlsx"); ws = wb["Prices"]
ws.insert_rows(3); ws["A3"], ws["B3"], ws["B6"] = "Orchids", 15, "=AVERAGE(B2:B5)"
ws._charts = []; ch = LineChart(); ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=5), titles_from_data=True); ws.add_chart(ch, "D2")
ws["B4"].comment = Comment("Is this still right?", "ai"); ws.freeze_panes = "A2"
ws.conditional_formatting.add("B2:B5", CellIsRule(operator="lessThan", formula=["15"], fill=PatternFill("solid", bgColor="FF0000")))
wb.save("Budget.xlsx")
d = docx.Document("Proposal.docx"); d.paragraphs[1].runs[0].text = "The price is 90 pounds a month."
d.add_comment(d.paragraphs[2].runs, "Six weeks, or four?", "AI", "A"); s = d.sections[0]; s.orientation = WD_ORIENT.LANDSCAPE; s.page_width, s.page_height = s.page_height, s.page_width
d.save("Proposal.docx")
"""


@pytest.fixture()
def mixed(app, tmp_path):
    """A chat whose reply changed cells and words, and a formula, a chart, comments, frozen rows, a color rule and the page."""
    d = tmp_path / "Shop"
    d.mkdir()
    R.make_files(d)
    script = tmp_path / "edit.py"
    script.write_text(MIXED)
    sid = app.new_chat(d)
    app.ask(sid, ASK, [f'cd "{d}" && "{sys.executable}" "{script}"'])
    return d, sid


@pytest.mark.parametrize("lang,theme,width,height", [("en", "light", 1280, 860), ("ar", "dark", 420, 700)])
def test_what_is_not_words_or_cells_has_its_own_row(app, mixed, pw, lang, theme, width, height):
    d, sid = mixed
    pg = _open(pw, app, sid, lang, theme, width, height)
    _changes(pg)
    text = _row(pg, "Budget.xlsx").inner_text() + _row(pg, "Proposal.docx").inner_text()
    said = {"en": ["frozen rows or columns", "color rules", "Column chart", "Line chart", "comment", "Is this still right?", "=AVERAGE(B2:B5)", "Page layout", "Portrait", "Landscape", "Six weeks, or four?"],
            "ar": ["الصفوف أو الأعمدة المجمّدة", "قواعد الألوان", "رسم أعمدة", "رسم خطي", "تعليق", "=AVERAGE(B2:B5)", "تخطيط الصفحة", "عرضي"]}[lang]
    assert not [w for w in said if w not in text], text
    assert not re.search(r"\brv\.|undefined|null", text)
    assert pg.evaluate("() => document.documentElement.scrollWidth") <= width + 1
    if lang == "ar":
        own = " ".join(pg.locator("#rv .rv-where, #rv .rv-n, #rv [data-rv]").all_inner_texts())
        assert not re.search("[A-Za-z]{3,}", own.replace("Prices", "")), own
    assert not pg.errors


def test_the_frozen_rows_go_back_and_the_chart_stays(app, mixed, pw):
    d, sid = mixed
    pg = _open(pw, app, sid)
    _changes(pg)
    row = _row(pg, "Budget.xlsx").locator(".rv-change").filter(has_text="frozen rows or columns")
    row.locator('[data-rv="back"]').click()

    def there():
        ws = openpyxl.load_workbook(d / "Budget.xlsx")["Prices"]
        return ws.freeze_panes, type(ws._charts[0]).__name__, ws["B4"].comment.text if ws["B4"].comment else "", ws["B6"].value
    assert _until(lambda: there() == (None, "LineChart", "Is this still right?", "=AVERAGE(B2:B5)")), there()
    assert _until(lambda: row.locator('[data-rv="again"]').count() == 1)
    row.locator('[data-rv="again"]').click()
    assert _until(lambda: there()[0] == "A2"), there()


def test_putting_back_a_later_reply_does_not_bring_back_an_earlier_one(app, tmp_path, pw):
    """Two replies on one document: the first is put back, then the second. Both are back, and the page says so for both."""
    d = tmp_path / "Shop"
    d.mkdir()
    R.make_files(d)
    sid = app.new_chat(d)
    py = f'cd "{d}" && "{sys.executable}" -c "import docx; d = docx.Document(\'Proposal.docx\'); d.paragraphs[%d].runs[0].text = \'%s\'; d.save(\'Proposal.docx\')"'
    app.ask(sid, "Make the offer dearer", [py % (1, "The price is 120 pounds a month.")])
    turns = [t["n"] for t in app.ask(sid, "Shorten the payment term", [py % (3, "Payment is due in 14 days.")])["turns"]]
    pg = _open(pw, app, sid)
    old = list(R.PARAS)
    for i, want in ((0, [*old[:3], "Payment is due in 14 days.", *old[4:]]), (1, old)):
        pg.locator("#col .turnfoot [data-diff]").nth(i).click()
        pg.wait_for_selector("#rv .rv-change", timeout=8000)
        assert _until(lambda i=i: ("120" if i == 0 else "14 days") in pg.locator("#rv").inner_text())
        pg.locator('#rv [data-rv="back_all"]').click()
        assert _until(lambda want=want: R.doc_text(d / "Proposal.docx") == want), R.doc_text(d / "Proposal.docx")
    for n in turns:
        assert app.call(f"/api/agent/{sid}/changes?turn={n}")["files"][0]["state"] == "put_back"


def test_the_keyboard_is_enough(app, chat, pw):
    d, sid, _ = chat
    pg = _open(pw, app, sid)
    pg.locator("#col .turnfoot [data-diff]").last.focus()
    pg.keyboard.press("Enter")
    try:
        pg.wait_for_selector("#rv .rv-change", timeout=6000)
    except sync_api.TimeoutError:
        pytest.fail("Enter on 'files changed' shows no change")
    assert pg.evaluate("!!document.activeElement.closest('#rv')"), "the focus stays behind, in the chat"
    bad = pg.evaluate("[...document.querySelectorAll('#rv [data-rv=\"back\"]')].filter(b => b.tagName !== 'BUTTON' || !/\\S+ \\S+/.test(b.getAttribute('aria-label') || '')).length")
    assert bad == 0, "a button that says only 'Put back' does not say of what"
    b = _row(pg, "Proposal.docx").locator('.rv-change [data-rv="back"]').first
    b.focus()
    pg.keyboard.press("Enter")
    assert _until(lambda: R.doc_text(d / "Proposal.docx")[1] == R.PARAS[1])
    assert pg.evaluate("document.activeElement !== document.body"), "the focus was lost with the button"
    pg.keyboard.press("Escape")
    pg.wait_for_selector("#rv", state="hidden", timeout=6000)
    assert pg.evaluate("document.activeElement.matches('[data-diff], #input')")


def test_undo_says_which_files_it_will_leave_alone(app, chat, pw):
    """Undo asks the server what it will really do before it asks the person. The server had the answer but no address for
    it (404), so the question promised to put back a document the person had edited since, and then left it."""
    d, sid, n = chat
    R.own_line(d / "Proposal.docx")
    pg = _open(pw, app, sid)
    pg.locator("#col .turnfoot [data-undo]").last.click()
    pg.wait_for_selector(".dlg", timeout=10000)
    text = pg.locator(".dlg").inner_text()
    line = next(x for x in text.splitlines() if "Proposal.docx" in x)
    assert "stays as it is" in line, text
    assert app.call(f"/api/agent/{sid}/undo_plan", {"turn": n})["kept"] == ["Proposal.docx"]


def test_every_chat_address_the_page_calls_exists():
    """The class of that fault: a button or a dialog that calls /api/agent/<chat>/<name> which the server does not know."""
    ui = R.REPO / "app" / "meshpool_harness" / "ui"
    page = "\n".join(p.read_text(encoding="utf-8") for p in ui.glob("*.js"))
    called = set(re.findall(r"/api/agent/\$\{[^}]+\}/(\w+)", page))
    server = "\n".join(p.read_text(encoding="utf-8") for p in ui.glob("*.py"))
    known = {w for rx in re.findall(r'r"/api/agent/\(\[\\w-\]\+\)/([^"]+)"', server) for w in re.findall(r"\w+", rx)}
    assert len(called) > 15 and not called - known, sorted(called - known)


def test_undo_speaks_the_persons_language(app, chat, pw):
    """The older way back, Undo of a whole reply, is the same act: its question was English only."""
    d, sid, _ = chat
    pg = _open(pw, app, sid, "ar")
    pg.locator("#col .turnfoot [data-undo]").last.click()
    pg.wait_for_selector(".dlg", timeout=10000)
    text = re.sub(r"[\w.-]+\.(docx|xlsx|pptx|py|md)", "", pg.locator(".dlg").inner_text())
    assert not re.search("[A-Za-z]{3,}", text), text
