"""Found in use, 1 January 2027, eleventh round, on the page. Stand-ins, no network."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_one_answer_0052 import _live  # noqa: E402
from test_ux018 import _fake_chat, app, page, sync_api  # noqa: E402,F401 - fixtures

pytest.importorskip("playwright.sync_api")


# ---------- Stop while a script saves over a good file -------------------------------------------------------------------
def test_the_line_about_a_cut_off_file_names_undo_only_when_it_helps(page):  # noqa: F811
    _fake_chat(page)
    why = "it is not a valid Office file"
    said = page.evaluate("""rows => { applyEv({type: 'user', text: 'add the VAT', i: 1}); applyEv({type: 'interrupted', text: 'Stopped. Send a message to continue.', i: 2});
        return rows.map((broken, n) => { applyEv({type: 'files', files: [], broken, missing: [], i: 3 + n}); return [...document.querySelectorAll('#col .note.warn')].pop().innerText; }); }""",
                         [[{"path": "a/Jobs 2026.xlsx", "why": why, "kept": True}, {"path": "New.xlsx", "why": why}], [{"path": "New.xlsx", "why": why}]])
    assert said == [f"This did not come out right: Jobs 2026.xlsx ({why}), New.xlsx ({why}). The version of Jobs 2026.xlsx from before this reply is kept. "
                    "Undo under this reply brings it back.", f"This did not come out right: New.xlsx ({why})."]
    assert page.errors == []


# ---------- the links under a turn that meshpool closed on ------------------------------------------------------------------
ASK, TYPED = "make me a second sheet with the totals per firm\n\nand sort them by cost", "also: who did the most expensive\njob of the year?"
CLOSED = {"type": "interrupted", "restarted": True, "resend": ASK, "text": "meshpool closed while this was running, so it stopped."}
STATE = """() => [$('#input').value, S.attachments.map(a => a.name), $$('#col .note button').map(b => b.textContent + (b.disabled ? ' off' : ''))]"""


def _cut(page, ev, typed="", atts=()):  # noqa: F811
    _live(page, [{"type": "user", "text": "make me"}, ev, {"type": "turn_end", "synthetic": True}])
    page.evaluate("""([t, atts]) => { S.filled = null; S.attachments = atts.map(name => ({name, pasted: true, text: 'x'})); renderAttach();
        $('#input').value = t; $('#input').dispatchEvent(new Event('input')); }""", [typed, list(atts)])


@pytest.mark.parametrize("typed, box", [(TYPED, f"{ASK}\n\n{TYPED}"), ("", ASK), ("نعم", f"{ASK}\n\nنعم")])
def test_put_it_back_loses_nothing_that_was_typed_and_leaves_continue(page, typed, box):  # noqa: F811
    _cut(page, CLOSED, typed, ["Pasted text 1"])
    page.click("#col [data-resend]")
    assert page.evaluate(STATE) == [box, ["Pasted text 1"], ["Continue"]] and page.errors == []


def test_put_it_back_brings_the_files_of_the_request_first(page):  # noqa: F811
    line = "\n\nAttached files (in meshpool's attachments for this chat): /m/runs/_uploads/chat-x/roof.png"
    _cut(page, {**CLOSED, "resend": "look at this" + line + "\n\nand this"}, TYPED, ["Mine"])
    page.click("#col [data-resend]")
    assert page.evaluate(STATE) == [f"look at this\n\nand this\n\n{TYPED}", ["roof.png", "Mine"], ["Continue"]]


def test_continue_sends_past_the_message_box(page):  # noqa: F811
    _cut(page, CLOSED, TYPED, ["Pasted text 1"])
    got, answer = [], [500, 200]

    def sent(r):
        got.append(r.request.post_data_json)
        r.fulfill(status=answer.pop(0), content_type="application/json", body='{"error": "The disk is full."}')
    page.route("**/api/agent/*/send", sent)
    page.click("#col [data-cont]")
    page.wait_for_selector("text=The disk is full.")
    assert page.evaluate(STATE) == [TYPED, ["Pasted text 1"], ["Continue", "Put it back in the message box"]]        # it did not go: pressed again
    page.evaluate("() => { S.cur.view = {state: 'idle'}; }")
    page.click("#col [data-cont]")
    page.wait_for_function("() => S.cur.view.state === 'working'")
    assert [(b["text"], b.get("images"), b.get("files")) for b in got] == [("Continue where you left off.", None, None)] * 2
    assert page.evaluate(STATE)[:2] == [TYPED, ["Pasted text 1"]]


def test_the_undo_dialog_names_the_file_under_its_new_name(page):  # noqa: F811
    _fake_chat(page)
    page.route("**/undo_plan", lambda r: r.fulfill(content_type="application/json", body=json.dumps({
        "kept": ["Plan.docx", "Old.docx"], "gone": ["Plan.docx", "Old.docx"], "moved": {"Plan.docx": "Done/Year plan.docx"}, "words": {"Plan.docx": "lost_after", "Old.docx": "lost_after"}})))
    page.evaluate("() => { S.cur.view = {turns: [{n: 1, changed: [{path: 'Plan.docx', status: 'added'}]}]}; undoTurn(1); }")
    page.wait_for_selector("text=holds the same")
    said = page.evaluate("document.body.innerText").replace("\u2066", "").replace("\u2068", "").replace("\u2069", "")
    assert "Plan.docx isn't brought back, because it was renamed, moved or deleted after this reply. Year plan.docx (in Done) holds the same" in said
    assert said.count("holds the same") == 1 and "Old.docx isn't brought back" in said
