"""F2: what a person sees of several files as one result: "Download all", one card for a folder or a website, a card for
a zip. The contract is in test_bundle.py. Skipped when no Chromium can start here."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"

DRAW = """([paths, extra]) => {
    applyEv({type: "user", text: "Make them", i: 0});
    const files = paths.filter(p => !/\\.(css|js)$/.test(p)).map(p => ({path: p, name: p.split("/").pop(), size: 9, inside: true, abs: "/x/" + p, new: true}));
    const turns = [{n: 1, title: "Make them", changed: paths.map(p => ({path: p, status: "added", add: 1, del: 0}))}];
    for (const e of [{type: "assistant", text: "Done.", i: 1}, {type: "files", files, broken: [], missing: [], i: 2, ...extra},
                     {type: "turn_end", i: 3}, {type: "checkpoint", turns, i: 4}]) applyEv(e);
}"""
STUB = """(answer) => { window._calls = []; const old = window.fetch;
    window.fetch = async (u, o) => { if (!String(u).startsWith("/api/bundle")) return old(u, o);
        window._calls.push([String(u), JSON.parse(o.body)]); await new Promise(r => setTimeout(r, 300));
        return new Response(JSON.stringify(answer), {status: answer.error ? 400 : 200, headers: {"Content-Type": "application/json"}}); }; }"""
OK = {"ok": True, "name": "Bakery plan.zip", "path": "/d/Bakery plan.zip", "size": 9, "count": 2, "left_out": []}


def _draw(page, cid, paths, **extra):  # noqa: F811
    _fake_chat(page, cid, view={"workdir": page.app["work"]})
    page.evaluate(DRAW, [paths, extra])
    page.wait_for_selector("#col .pvcards .pvcard")


def _shown(page):  # noqa: F811
    return page.evaluate("() => [...document.querySelectorAll('#col .pvcards .pvcard .pvcm b')].map(b => b.title || b.textContent)")


def test_download_all_on_a_reply_with_two_files_and_not_with_one(page):  # noqa: F811
    _draw(page, "t-bd-one", ["a.docx"])
    assert page.locator("#col [data-dlall]").count() == 0
    _draw(page, "t-bd-two", ["a.docx", "b.pdf"])
    assert page.locator("#col [data-dlall]").count() == 1, "two files and no way to save both at once"
    page.evaluate(STUB, OK)
    b = page.locator("#col [data-dlall]")
    b.focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")                                       # pressed twice: one zip
    page.wait_for_selector("#toasts :text('Bakery plan.zip')")
    assert page.evaluate("window._calls") == [["/api/bundle/save", {"chat": "t-bd-two", "turn": 1}]]
    assert b.is_enabled() and page.evaluate("document.activeElement.matches('[data-dlall]')"), "the focus was lost"
    assert page.errors == [], page.errors


def test_one_document_in_two_formats_is_two_files(page):  # noqa: F811
    _draw(page, "t-bd-alt", ["memo.docx", "memo.pdf"])
    assert page.locator("#col [data-dlall]").count() == 1


@pytest.mark.parametrize("answer,want", [
    ({**OK, "left_out": [{"name": "Annual memo.docx", "why": "gone"}]}, "Annual memo.docx"),
    ({"error": "Your disk is full, so the file could not be saved. Free some space and try again."}, "disk is full")])
def test_what_could_not_be_saved_is_said(page, answer, want):  # noqa: F811
    _draw(page, "t-bd-err", ["a.docx", "b.pdf"])
    assert page.locator("#col [data-dlall]").count() == 1
    page.evaluate(STUB, answer)
    page.click("#col [data-dlall]")
    page.wait_for_selector(f"#toasts :text('{want}')")
    assert page.locator("#col [data-dlall]").is_enabled()


def test_a_folder_and_a_website_are_one_card_each(page):  # noqa: F811
    letters = [f"letters/{i}.docx" for i in range(12)]
    _draw(page, "t-bd-dir", ["site/index.html", "site/css/a.css", "site/js/a.js", *letters, "memo.docx"])
    got = _shown(page)
    assert len(got) == 3 and page.locator("#col [data-bundle]").count() == 2, got
    page.evaluate(STUB, OK)
    for sel, want in (("letters", {"folder": "letters"}), ("site/index.html", {"page": "site/index.html"})):
        page.evaluate("window._calls = []")
        page.click(f"#col [data-bundle='{sel}'] [data-pvdl]")
        page.wait_for_function("() => window._calls.length")
        assert page.evaluate("window._calls[0][1]") == {"chat": "t-bd-dir", "turn": 1, **want}
    assert page.errors == [], page.errors


def test_a_page_at_the_top_of_the_folder_is_one_thing_and_two_letters_are_two(page):  # noqa: F811
    _draw(page, "t-bd-top", ["index.html", "style.css", "letters/a.docx", "letters/b.docx"])
    assert page.locator("#col [data-bundle='index.html']").count() == 1
    assert sorted(_shown(page))[:2] == ["a.docx", "b.docx"]


def test_a_zip_is_a_card_with_the_number_of_files(page):  # noqa: F811
    _draw(page, "t-bd-zip", ["both.zip", "z.docx"], bundle={"zips": [{"path": "both.zip", "count": 2}]})
    assert "both.zip" in _shown(page), "the zip the person asked for has no card"
    assert "2 files" in page.inner_text("#col .pvwrap:has([data-pv='both.zip'])")


def test_the_artifacts_panel_has_download_all(page):  # noqa: F811
    _draw(page, "t-bd-panel", ["a.docx", "b.pdf"])
    page.evaluate("""() => { S.cur.view.turns = [{n: 1, changed: [{path: "a.docx", status: "added"}, {path: "b.pdf", status: "added"}]}];
        const d = document.createElement("div"); d.id = "bdtest"; document.body.appendChild(d); panelOutputs(d); }""")
    assert page.locator("#bdtest #oOpen").count() == 1                    # the panel is drawn
    assert page.locator("#bdtest #oAll").count() == 1
    page.evaluate(STUB, OK)
    page.evaluate("document.querySelector('#bdtest #oAll').click()")
    page.wait_for_function("() => window._calls.length")
    assert page.evaluate("window._calls[0][1]") == {"chat": "t-bd-panel"}


def test_a_row_drawn_again_keeps_its_own_replys_files(page):  # noqa: F811
    """The Office note draws a row again when its answer comes: the first reply then showed the second one's zip."""
    _draw(page, "t-bd-again", ["a.docx", "b.pdf"])
    page.evaluate("""() => { const f = S.cur.lastFoot;
        applyEv({type: "user", text: "zip these", i: 5});
        applyEv({type: "files", files: [{path: "both.zip", name: "both.zip", size: 9, inside: true, abs: "/x/both.zip", new: true}], broken: [], missing: [], bundle: {zips: [{path: "both.zip", count: 2}]}, i: 6});
        pvTurnCards(S.cur, f, 1); applyEv({type: "turn_end", i: 7}); pvTurnCards(S.cur, f, 1); }""")
    assert _shown(page) == ["a.docx", "b.pdf", "both.zip"]
    assert page.locator("#col [data-dlall]").count() == 1


def test_what_the_zip_lacks_stands_in_the_chat(page):  # noqa: F811
    _draw(page, "t-bd-lack", ["both.zip"], bundle={"zips": [{"path": "both.zip", "count": 1}], "left_out": [{"name": "letters/a.docx", "why": "gone"}]})
    assert "a.docx (no longer there)" in page.inner_text("#col .note.warn")


def test_a_project_has_download_all(page):  # noqa: F811
    pid = page.evaluate("async () => { const p = await post('/api/pj', {name: 'Bakery'}); await post(`/api/pj/${p.id}`, {action: 'knowledge_add', name: 'brief.md', data: btoa('brief')}); await loadPj(); await openProject(p.id); return p.id; }")
    page.evaluate(STUB, OK)
    page.click("#pjAll")
    page.wait_for_selector("#toasts :text('Bakery plan.zip')")
    assert page.evaluate("window._calls") == [["/api/bundle/save", {"project": pid}]]


def test_a_zip_opens_as_a_list_of_what_is_in_it(page):  # noqa: F811
    import zipfile
    with zipfile.ZipFile(Path(page.app["work"]) / "both.zip", "w") as z:
        z.writestr("خطاب.docx", "x" * 3000)
        z.writestr("letters/a.docx", "x")
    page.evaluate("w => post('/api/projects', {action: 'add', path: w}).then(() => openPreview(w, 'both.zip'))", page.app["work"])
    page.wait_for_selector("#pvStage .bdlist li")
    assert page.evaluate("[...document.querySelectorAll('#pvStage .bdlist bdi')].map(x => x.textContent)") == ["خطاب.docx", "letters/a.docx"]
    assert page.errors == [], page.errors


def test_a_zip_that_was_not_made_is_said_with_one_button(page):  # noqa: F811
    _draw(page, "t-bd-none", ["a.docx"], bundle={"none": 3})
    assert "There is no zip in this reply." in page.inner_text("#col .bdnone")
    page.evaluate(STUB, OK)
    page.focus("#col .bdnone button")
    page.keyboard.press("Enter")
    page.wait_for_selector("#toasts :text('Bakery plan.zip')")
    assert page.evaluate("window._calls") == [["/api/bundle/save", {"chat": "t-bd-none"}]]
    _draw(page, "t-bd-none0", ["a.docx"], bundle={"none": 0})
    assert "not made any files yet" in page.inner_text("#col .bdnone") and page.locator("#col .bdnone button").count() == 0
    assert page.errors == [], page.errors


HELD = {"path": "all.zip", "count": 6, "other": ["salaries.csv", "sub/old.md"], "others": 2, "known": True, "hidden": [".env", ".ssh/id"], "hiddens": 2}


def test_the_card_of_a_zip_names_what_is_not_the_chats_and_keeps_keys_back(page):  # noqa: F811
    _draw(page, "t-bd-held", ["all.zip"], bundle={"zips": [HELD]})
    said = page.inner_text("#col .bdnotes")
    assert "Also holds 2 files this chat did not make: salaries.csv, old.md." in said and ".env, .ssh/id" in said
    assert "4 files" in page.inner_text("#col .pvwrap:has([data-pv='all.zip'])"), "the number is not what Download gives"
    page.evaluate(STUB, {**OK, "left_out": [{"name": ".env", "why": "hidden"}]})
    page.click("#col [data-pvdl='all.zip']")
    page.wait_for_selector("#toasts :text('.env')")
    page.focus("#col .bdnotes button")
    page.keyboard.press("Enter")
    page.wait_for_function("() => window._calls.length == 2")
    page.evaluate("pvDownload('/x', 'all.zip')")                       # the preview, a menu: the same rule
    page.wait_for_function("() => window._calls.length == 3")
    zip_ = {"chat": "t-bd-held", "zip": "all.zip"}
    assert [c[1] for c in page.evaluate("window._calls")] == [zip_, {**zip_, "whole": True}, zip_]
    assert page.errors == [], page.errors


@pytest.mark.parametrize("z,want", [
    ({"count": 0, "state": "broken"}, "damaged"), ({"count": 0, "state": "empty"}, "This zip is empty."),
    ({"count": 1, "lacks": ["letters/b.pdf"]}, "Not in the zip: b.pdf."), ({"count": 3, "differs": ["a.docx"]}, "Not the same in the zip as in this chat: a.docx."),
    ({"count": 2, "other": ["Read me.txt"], "others": 1}, "not among this chat's files: Read me.txt.")])
def test_what_is_wrong_with_a_zip_stands_under_its_card(page, z, want):  # noqa: F811
    _draw(page, "t-bd-wrong", ["both.zip", "a.docx", "b.pdf"], bundle={"zips": [{"path": "both.zip", **z}]})
    assert want in page.inner_text("#col .bdnotes")
    dead = "state" in z
    assert page.locator("#col [data-pvdl='both.zip']").count() == (0 if dead else 1), "a zip that does not open is not handed over"
    if z["count"] < 2 or "differs" in z:
        assert page.locator("#col [data-dlall]").count() == 1, "the zip is not whole and nothing else saves both files"
    assert page.errors == [], page.errors


def test_a_zip_is_never_behind_the_other_cards_nor_silent_on_the_desktop(page):  # noqa: F811
    _draw(page, "t-bd-many", [*(f"{c}.docx" for c in "abcdefgh"), "all.zip"], bundle={"zips": [HELD]})
    assert _shown(page)[0] == "all.zip" and "salaries.csv" in page.inner_text("#col .bdnotes")
    _fake_chat(page, "t-bd-desk", view={"workdir": page.app["work"]})
    page.evaluate("""z => { applyEv({type: "user", text: "zip it on my desktop", i: 0});
        applyEv({type: "files", files: [{path: z.path, name: "all.zip", size: 9, inside: false, abs: z.path, new: true}], broken: [], missing: [], bundle: {zips: [z]}, i: 1}); }""",
                  {**HELD, "path": "/home/me/Desktop/all.zip"})
    assert "salaries.csv" in page.inner_text("#col .bdnotes")
    page.evaluate(STUB, OK)
    page.click("#col [data-xdl]")
    page.wait_for_function("() => window._calls.length")
    assert page.evaluate("window._calls[0][1]") == {"chat": "t-bd-desk", "zip": "/home/me/Desktop/all.zip"}
    assert page.errors == [], page.errors


def test_the_words_are_there_in_both_languages():
    en, ar = (json.loads((UI / "strings" / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    keys = {k for k in en if k.startswith("bundle.")}
    assert en.get("bundle.download_all") == "Download all"
    assert keys == {k for k in ar if k.startswith("bundle.")}
    assert not any("\u2014" in en[k] or "\u2014" in ar[k] or en[k] == ar[k] for k in keys)


def test_download_all_on_a_reply_whose_files_have_no_card(page):  # noqa: F811
    """A small tool: app.py, config.yaml, run.sh. "11 files changed" and no way to save them (the last review)."""
    _fake_chat(page, "t-bd-code", view={"workdir": page.app["work"]})
    page.evaluate(DRAW, [["app.py", "config.yaml", "run.sh", "q.sql"], {}])
    page.wait_for_selector("#col .pvcards [data-dlall]")
    assert page.locator("#col .pvcards .pvcard").count() == 0
    page.evaluate(STUB, OK)
    page.focus("#col [data-dlall]")
    page.keyboard.press("Enter")
    page.wait_for_function("() => window._calls.length")
    assert page.evaluate("window._calls[0][1]") == {"chat": "t-bd-code", "turn": 1}
    _fake_chat(page, "t-bd-code1", view={"workdir": page.app["work"]})
    page.evaluate(DRAW, [["app.py"], {}])
    assert page.locator("#col .pvcards").count() == 0 and page.errors == []


def test_another_chats_files_are_not_counted(page):  # noqa: F811
    _draw(page, "t-bd-shared", ["a.docx", "b.docx"], shared={"ours": ["a.docx"], "theirs": ["b.docx"], "unsure": []})
    assert _shown(page) == ["a.docx"]
    assert page.locator("#col [data-dlall]").count() == 0
