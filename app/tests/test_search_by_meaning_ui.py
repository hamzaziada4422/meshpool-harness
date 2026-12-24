"""G12 in the real app: a chat found by meaning shows its passage in the search window and opens at that passage, not at
the end of the chat; a file found by its text shows the passage and opens. English and Arabic. No model is called."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit" / "search_bench"))
import search_set as bench  # noqa: E402
import test_wf_ui018 as UI  # noqa: E402
from test_wf_ui018 import page  # noqa: E402,F401  (a browser page on the app below)

FILLER = "This paragraph is about the paint in the hall, the lamps and the order of the chairs. " * 6


def _long_chat(sessions: Path, sid: str, title: str, ask: str, reply: str) -> None:
    """The passage is in the second reply of twenty, far above the end of the chat."""
    msgs = [{"role": "user", "content": "Hello."}, {"role": "assistant", "content": FILLER},
            {"role": "user", "content": ask}, {"role": "assistant", "content": reply}]
    for i in range(18):
        msgs += [{"role": "user", "content": f"Next one, number {i}."}, {"role": "assistant", "content": FILLER}]
    d = sessions / sid
    d.mkdir(parents=True)
    (d / "session.json").write_text(json.dumps(
        {"id": sid, "title": title, "workdir": str(d), "updated": time.time() - 90000, "kind": "cowork",
         "harness": "meshpool-work", "model": "m", "messages": msgs}, ensure_ascii=False), encoding="utf-8")
    (d / "meta.json").write_text(json.dumps({"kind": "cowork", "title": title}, ensure_ascii=False), encoding="utf-8")


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("meaningui")
    home, mh, work = tmp / "home", tmp / "mh", tmp / "home" / "work"
    for d in (home, mh, work):
        d.mkdir(parents=True)
    from meshpool_harness.ui import agent_api as A
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("MESHPOOL_HOME", str(mh))
        mp.setenv("MH_LEARN", "0")
        from meshpool_harness import config as C
        sessions = C.runs_dir() / "sessions"
        mp.setattr(A, "SESSIONS", sessions)
        data = bench.load()
        data["chats"] = [c for c in data["chats"] if c["id"] not in ("c-leave", "a-pay")]
        bench.seed(sessions, work, data)
        _long_chat(sessions, "l-leave", "Handbook section 4", "Write section 4 of our staff handbook.",
                   "This section covers time away from the office.\n\nStaff receive **24 days of paid annual leave** each year.")
        _long_chat(sessions, "l-pay", "كشف نوفمبر", "راجع كشف شهر نوفمبر.", "الكشف سليم.\n\nإجمالي الرواتب ٤١٢ ألف جنيه، وتُصرف يوم ٢٨.")
        _long_chat(sessions, "l-zh", "合同审查", "请检查合同。", "我看过了。\n\n这份租赁合同规定每月五日付款。")
    A.list_dirty()
    port = UI._port()
    (mh / "meshpool.config").write_text("MESHPOOL_API_KEY=test-key-1234\nMESHPOOL_BASE_URL=http://127.0.0.1:9/v1\n")
    env = {k: v for k, v in os.environ.items() if not re.match(r"(OPENAI_|CODEX_|GITHUB_|GH_)", k)}
    env.update(HOME=str(home), USERPROFILE=str(home), MESHPOOL_HOME=str(mh), PYTHONPATH=str(UI.REPO / "app"), PYTHONUTF8="1",
               MH_LEARN="0", MH_SLOTS_DIR=str(tmp / "slots"), MH_UI_OPEN_PAGE="1")
    env.pop("MESHPOOL_CONFIG", None)
    with open(tmp / "ui.log", "w") as log:
        p = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--no-browser", "--port", str(port)],
                             cwd=str(UI.REPO / "app"), env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            UI._wait(f"http://127.0.0.1:{port}/")
            yield {"base": f"http://127.0.0.1:{port}", "work": str(work), "home": str(home)}
        finally:
            p.kill()
            p.wait(10)


def _search(page, q: str) -> list[dict]:
    """Type q in the search window; the rows once they are drawn."""
    page.evaluate("() => { S.mode = 'chat'; openSearch('all', ''); }")
    page.fill("#srchIn", q)
    page.wait_for_function("() => document.querySelector('#srchSpin').hidden && document.querySelector('#srchList .sempty, #srchList .sres:not(.sk)')")
    page.wait_for_timeout(400)                       # the typing pause, then the answer
    page.wait_for_function("() => document.querySelector('#srchSpin').hidden && !document.querySelector('#srchList .sk')")
    return page.evaluate("""() => [...document.querySelectorAll('#srchList .sres')].map((r, i) => ({i,
        title: r.querySelector('.stt').firstChild.textContent, passage: (r.querySelector('.ssn') || {}).textContent || ''}))""")


@pytest.mark.parametrize("q,title,passage", [
    ("how many vacation days do employees get", "Handbook section 4", "paid annual leave"),
    ("امتى المرتبات بتنزل", "كشف نوفمبر", "إجمالي الرواتب")], ids=["English", "Arabic"])
def test_a_chat_found_by_meaning_opens_at_the_passage(page, q, title, passage):
    rows = _search(page, q)
    row = next((r for r in rows[:3] if r["title"] == title), None)
    assert row and bench.plain(passage) in bench.plain(row["passage"]), rows
    page.click(f"#srchList .sres[data-i='{row['i']}']")
    page.wait_for_function("() => document.querySelectorAll('#col .msg-ai').length > 10")
    page.wait_for_timeout(1200)
    got = page.evaluate("""() => { const c = document.querySelector('#conv'), b = c.getBoundingClientRect();
        const seen = [...document.querySelectorAll('#col .msg-ai p')].filter(p => { const a = p.getBoundingClientRect(); return a.height && a.top >= b.top && a.bottom <= b.bottom; });
        return {seen: seen.map(p => p.textContent).join(' '), atEnd: c.scrollHeight - c.scrollTop - c.clientHeight < 40}; }""")
    assert bench.plain(passage) in bench.plain(got["seen"]) and not got["atEnd"], got
    assert page.errors == [], page.errors


@pytest.mark.parametrize("q,name,passage", [
    ("how to cancel the contract", "draft-v3.docx", "sixty days written notice"),
    ("عقوبة التأخر في التنفيذ", "عقد المقاول.docx", "غرامة ألفي جنيه")], ids=["a file a chat made", "a project file, Arabic"])
def test_a_file_found_by_meaning_shows_its_passage_and_opens(page, q, name, passage):
    rows = _search(page, q)
    row = next((r for r in rows if r["title"] == name), None)
    assert row and bench.plain(passage) in bench.plain(row["passage"]), rows
    page.click(f"#srchList .sres[data-i='{row['i']}']")
    page.wait_for_function("name => !document.querySelector('#srch') && document.body.innerText.includes(name)", arg=name)
    assert page.errors == [], page.errors


@pytest.mark.parametrize("q,title,passage,marked", [
    ("landlord's deposit", "Office move notes", "deposit", "landlord"), ("landlord’s deposit", "Office move notes", "deposit", "landlord"),
    ("租赁合同", "合同审查", "这份租赁合同规定每月五日付款", "租赁合同")], ids=["apostrophe", "curly apostrophe", "Chinese"])
def test_a_word_with_an_apostrophe_or_without_spaces_is_found_and_marked(page, q, title, passage, marked):
    rows = _search(page, q)
    row = next((r for r in rows[:3] if r["title"] == title), None)
    assert row and passage in row["passage"], rows
    marks = page.evaluate("i => [...document.querySelectorAll(`#srchList .sres[data-i='${i}'] mark`)].map(m => m.textContent)", row["i"])
    assert any(m.startswith(marked) for m in marks), marks
    assert page.errors == [], page.errors


def test_enter_opens_the_chat_with_the_name_that_was_typed(page):
    """"Annual memo" was second, under a chat that says it more often, and Enter opened the wrong one."""
    rows = _search(page, "office move notes")
    assert rows[0]["title"] == "Office move notes", rows[:3]
    page.keyboard.press("Enter")
    page.wait_for_function("() => !document.querySelector('#srch') && S.cur && S.cur.view && S.cur.view.title === 'Office move notes'")
    assert page.errors == [], page.errors


SLOW = "() => { const real = api; api = async (u, ...a) => { if (u.includes('hub/search')) await new Promise(r => setTimeout(r, 400)); return real(u, ...a); }; }"


def _type(page, first: str = "") -> None:
    """The search window with its first list on the screen, and `first` typed and answered."""
    page.evaluate("() => { S.mode = 'chat'; openSearch('all', ''); }")
    if first:
        page.keyboard.type(first)
        page.wait_for_timeout(300)
    page.wait_for_function("() => document.querySelector('#srchList .sres:not(.sk), #srchList .sempty') && document.querySelector('#srchSpin').hidden")


def _opened(page, title: str) -> None:
    page.wait_for_function("t => !document.querySelector('#srch') && S.cur && S.cur.view && S.cur.view.title === t", arg=title)
    assert page.errors == [], page.errors


@pytest.mark.parametrize("wait", [0, 90, 220], ids=["at once", "in the typing pause", "while it loads"])
def test_enter_right_after_typing_opens_what_was_typed(page, wait):
    """The rows on the screen were still those of the empty box, so Enter opened the newest chat."""
    page.evaluate(SLOW)
    _type(page)
    page.keyboard.type("office move notes")
    page.wait_for_timeout(wait)
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")                              # an impatient second Enter changes nothing
    _opened(page, "Office move notes")


def test_enter_after_typing_more_opens_nothing_from_the_list_before(page):
    page.route("**/api/hub/search?*zeppelin*", lambda r: r.fulfill(json={"q": "x", "tab": "all", "groups": [], "left": 0, "cut": []}))
    _type(page, "office move notes")
    page.keyboard.type(" zeppelin")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('#srchList .sempty')")
    page.wait_for_timeout(300)
    assert page.evaluate("() => !!document.querySelector('#srch') && document.activeElement.id") == "srchIn"
    page.fill("#srchIn", "handbook section")                  # and that Enter is not kept for the next words
    page.wait_for_function("() => document.querySelector('#srchList .sres:not(.sk)')")
    page.wait_for_timeout(300)
    assert page.evaluate("() => !!document.querySelector('#srch')")
    page.keyboard.type(" 4")
    page.keyboard.press("Enter")
    _opened(page, "Handbook section 4")


def test_enter_after_a_letter_typed_and_taken_back(page):
    page.evaluate(SLOW)
    _type(page)
    page.keyboard.type("office move notes")
    page.wait_for_timeout(250)                                # this search is on its way
    page.keyboard.type("x")
    page.keyboard.press("Backspace")
    page.keyboard.press("Enter")
    _opened(page, "Office move notes")


@pytest.mark.parametrize("then", ["type", "erase", "close"])
def test_an_enter_that_waits_is_forgotten_when_the_person_goes_on(page, then):
    page.evaluate(SLOW)
    _type(page)
    before = page.evaluate("() => S.cur && S.cur.id")
    page.keyboard.type("office move notes")
    page.keyboard.press("Enter")
    if then == "close":
        page.keyboard.press("Escape")
        page.evaluate("() => openSearch('all', '')")          # opened again before the answer to the first one
    else:
        page.keyboard.press("Backspace" if then == "erase" else "x")
    page.wait_for_timeout(1800)
    assert page.evaluate("() => [!!document.querySelector('#srch'), S.cur && S.cur.id]") == [True, before]
    assert page.errors == [], page.errors


def test_enter_asks_again_after_a_search_that_failed(page):
    _type(page)
    page.route("**/api/hub/search?*", lambda r: r.fulfill(status=500, json={"error": "The search stopped."}))
    page.keyboard.type("office move notes")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('#srchList .sempty')")
    page.unroute("**/api/hub/search?*")
    page.keyboard.press("Enter")
    page.wait_for_function("() => !document.querySelector('#srch') && S.cur && S.cur.view && S.cur.view.title === 'Office move notes'")


def test_nothing_found_is_one_sentence_with_what_was_typed(page):
    assert _search(page, "<b>zeppelin</b> timetable & more") == []
    said = page.evaluate("() => document.querySelector('#srchList').innerText.trim()")
    assert said == "Nothing matches “<b>zeppelin</b> timetable & more”. Try fewer or other words.", said
    page.keyboard.press("Enter")                              # there is nothing to open
    assert page.evaluate("() => !!document.querySelector('#srch') && document.activeElement.id") == "srchIn"
    assert page.errors == [], page.errors


def test_a_file_that_is_too_long_is_named_under_nothing_found(page):
    page.route("**/api/hub/search?*", lambda r: r.fulfill(json={"q": "x", "tab": "all", "groups": [], "left": 0, "cut": ["a <i>.txt", "b.csv"]}))
    _search(page, "zeppelin")
    said = page.evaluate("() => document.querySelector('#srchList').innerText")
    assert "Only the first part of these very long files is searched: a <i>.txt, b.csv" in said, said


def test_the_long_file_is_named_when_the_reading_ends_with_the_window_open(page):
    asked = []
    def answer(r):
        asked.append(1)
        done = len(asked) > 2
        r.fulfill(json={"q": "x", "tab": "all", "groups": [], "left": 0 if done else 1, "cut": ["huge.txt"] if done else []})
    page.route("**/api/hub/search?*", answer)
    _search(page, "zeppelin")
    page.wait_for_function("() => document.querySelector('#srchList').innerText.includes('huge.txt')")
    assert page.errors == [], page.errors
