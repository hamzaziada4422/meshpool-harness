"""What is wrong with a file is told to the person, in the chat, by the app: a locked, cut-off, misnamed, empty or very long
file gave a note only the model could read. One plain sentence a file, still there after a restart; a good file says nothing."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sync_api = pytest.importorskip("playwright.sync_api")

from tests import bring_files as BF  # noqa: E402
from ui_rig import rig_fixture  # noqa: E402

rig = rig_fixture("bringtold", {"MH_VISION": "0"})
TECH = re.compile(r"\b\w+(?:Error|Exception|Found)\b|/tmp/|\.meshpool")


def _files(folder: Path) -> dict:
    f = BF.make(folder, "locked", "cut", "misnamed", "empty_word", "scan")
    f["long"] = folder / "data book.pdf"
    BF.contract(f["long"], 200, text=BF.MEMO)
    return f


def _attach(pg, *files):
    pg.evaluate("() => { document.getElementById('pick')?.remove(); const i = document.createElement('input'); i.type = 'file'; i.multiple = true; "
                "i.id = 'pick'; i.style.display = 'none'; document.body.append(i); }")
    pg.set_input_files("#pick", [str(f) for f in files])
    pg.evaluate("() => addAttachments([...document.getElementById('pick').files])")
    pg.wait_for_function("n => S.attachments.length === n", arg=len(files))


def _lines(pg, name: str) -> list[str]:
    """What the chat shows about this file, without its chip and without the model's own words. The copy is put on the page for a
    moment: innerText of a node that is not drawn has no line breaks, and every file seemed to be on one line."""
    text = pg.evaluate("""() => { const c = document.querySelector('#col').cloneNode(true); c.querySelectorAll('.flink, .msg-ai, .md').forEach(x => x.remove());
        document.body.append(c); const t = c.innerText; c.remove(); return t; }""")
    return [ln for ln in re.sub("[\u2066-\u2069\u200e\u200f]", "", text).splitlines() if name in ln and ln.strip() != name]


WANT = {"locked": "password", "cut": "damaged|download|cut off", "misnamed": "PDF", "empty_word": "no text|empty|nothing", "scan": "scan|picture", "long": "80"}


def test_each_file_with_something_wrong_gets_one_sentence_and_keeps_it(rig, tmp_path):
    f = _files(tmp_path)
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        _attach(pg, *f.values())
        cid = rig.say(pg, "What is in these?")
        missing = {k for k, p in f.items() if len(_lines(pg, p.name)) != 1 or not re.search(WANT[k], _lines(pg, p.name)[0], re.I)}
        assert not missing, {k: _lines(pg, f[k].name) for k in missing}
        assert not any(TECH.search(x) for p in f.values() for x in _lines(pg, p.name))
        rig.say(pg, "And the first one?")
        assert all(len(_lines(pg, p.name)) == 1 for p in f.values())                    # not said again in a follow-up
        pg.context.browser.close()
        rig.restart()
        pg = rig.page(pw)
        pg.evaluate("id => openThread(id)", cid)
        pg.wait_for_function("() => document.querySelector('#col')?.innerText.includes('What is in these?')")
        assert all(len(_lines(pg, p.name)) == 1 for p in f.values())
        pg.context.browser.close()


def test_good_files_say_nothing(rig, tmp_path):
    f = BF.right(tmp_path)
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        _attach(pg, *(f[k] for k in ("word", "macro_word", "book", "deck", "pk_csv", "landscape")))
        rig.say(pg, "What is in these?")
        assert not [x for k in ("word", "macro_word", "book", "deck", "pk_csv", "landscape") for x in _lines(pg, f[k].name)]
        pg.context.browser.close()


def test_odd_but_right_files_say_nothing(rig, tmp_path):
    f = BF.more_right(tmp_path)
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        _attach(pg, *(f[k] for k in ("80 pages.pdf", "secured.pdf", "form.pdf", "photos.pdf", "jpeg.png", "tags.csv", "macro.xlsm", "files.zip")))
        rig.say(pg, "What is in these?")
        assert pg.locator("[data-said]").count() == 0
        pg.context.browser.close()


def test_in_arabic_the_sentence_is_arabic_and_runs_from_the_right(rig, tmp_path):
    f = _files(tmp_path)
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        _attach(pg, *f.values())
        cid = rig.say(pg, "What is in these?")
        english = {k: _lines(pg, p.name) for k, p in f.items()}
        pg.context.browser.close()
        rig.env["MH_TEST_UI_LANG"] = "ar"                      # the same chat, opened in the other language
        try:
            rig.restart()
            pg = rig.page(pw)
            pg.evaluate("id => openThread(id)", cid)
            pg.wait_for_selector("[data-said]")
            said = {k: _lines(pg, p.name) for k, p in f.items()}
            assert all(len(v) == 1 and re.search("[\u0621-\u064a]{3}", v[0]) and v != english[k] for k, v in said.items()), said
            assert not any(TECH.search(v[0]) for v in said.values())
            assert pg.eval_on_selector_all("[data-said]", "xs => xs.every(x => getComputedStyle(x).direction === 'rtl')")
            assert pg.errors == []
            pg.context.browser.close()
        finally:
            del rig.env["MH_TEST_UI_LANG"]
            rig.restart()


def test_an_arabic_name_does_not_turn_the_english_sentence_round(rig, tmp_path):
    p = tmp_path / "\u0639\u0642\u062f \u0627\u0644\u062a\u0648\u0631\u064a\u062f.pdf"
    p.write_bytes(BF.make(tmp_path / "from", "locked")["locked"].read_bytes())
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        _attach(pg, p)
        rig.say(pg, "\u0634\u0648\u0641 \u062f\u0647")
        assert pg.eval_on_selector_all("[data-said]", "xs => xs.map(x => getComputedStyle(x).direction)") == ["ltr"]
        assert len(_lines(pg, p.name)) == 1 and pg.errors == []
        pg.context.browser.close()


def test_what_turns_out_while_it_answers_joins_the_message(rig, tmp_path):
    """The model refused the pages of a scan: agent_api._scans_unseen sends the sentence after the message."""
    f = BF.make(tmp_path, "scan")["scan"]
    rig.env["MH_VISION"] = "1"
    rig.restart()
    try:
        with sync_api.sync_playwright() as pw:
            pg = rig.page(pw)
            rig.new(pg)
            _attach(pg, f)
            rig.say(pg, "What is the total?")
            assert _lines(pg, f.name) == []
            for _ in range(2):
                pg.evaluate("n => evFilesSaid({files_said: [{text: n + ' has scanned pages.', text_say: [['read.scan_blind', {name: n}]]}]}, colEl())", f.name)
            assert len(_lines(pg, f.name)) == 1 and pg.errors == []
            pg.context.browser.close()
    finally:
        rig.env["MH_VISION"] = "0"
        rig.restart()


def test_a_file_added_while_it_works_gets_its_sentence_and_no_path(rig, tmp_path):
    f = BF.make(tmp_path, "locked")["locked"]
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        rig.send(pg, rig.tools([rig.sh("sleep 12")]))
        pg.wait_for_function("() => S.cur?.view?.state === 'working'")
        _attach(pg, f)
        rig.send(pg, "Use this one too")
        pg.wait_for_selector(".msg-user.steer [data-said]")
        added = pg.inner_text(".msg-user.steer")
        assert "password" in added and not TECH.search(added) and "Attached files (in" not in added, added
        assert pg.locator(".msg-user.steer .flink").count() == 1
        pg.wait_for_function("() => !['working', 'starting', 'waiting'].includes(S.cur.view.state)", timeout=60000)
        pg.context.browser.close()


def test_a_message_taken_back_has_its_file_as_a_chip(rig, tmp_path):
    f = BF.make(tmp_path, "locked")["locked"]
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        rig.send(pg, rig.tools([rig.sh("sleep 12")]))
        pg.wait_for_function("() => S.cur?.activityTool")      # its step runs: a message before that is read at once
        _attach(pg, f)
        rig.send(pg, "Use this one too")
        pg.wait_for_selector(".msg-user.steer [data-said]")
        pg.fill("#input", "and be quick")
        pg.click("[data-takeback]")
        pg.wait_for_function("() => S.attachments.length === 1")
        assert pg.input_value("#input") == "Use this one too\n\nand be quick"
        pg.wait_for_function("() => !['working', 'starting', 'waiting'].includes(S.cur.view.state)", timeout=60000)
        rig.say(pg, pg.input_value("#input"))                  # and it goes again with its file, which is said again
        assert pg.evaluate("() => [...document.querySelectorAll('.msg-user')].at(-1).querySelectorAll('[data-said]').length") == 1
        assert not any("Attached files (in" in x for x in pg.locator(".msg-user").all_inner_texts()) and pg.errors == []
        pg.context.browser.close()


def test_a_message_sent_again_after_undo_says_it_once(rig, tmp_path):
    f = BF.make(tmp_path, "locked")["locked"]
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        _attach(pg, f)
        rig.say(pg, "Read this")
        pg.evaluate("() => { ask = async () => true; }")
        pg.evaluate("() => undoTurn(S.cur.view.turns.at(-1).n)")
        pg.wait_for_function("() => S.attachments.length === 1 && !document.querySelector('.msg-user')")
        rig.say(pg, "Read this please")
        assert len(_lines(pg, f.name)) == 1 and "password" in _lines(pg, f.name)[0]
        pg.context.browser.close()
