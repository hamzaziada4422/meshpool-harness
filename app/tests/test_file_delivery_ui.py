"""A "files" event (the server checked the file on disk, core/deliver.py) draws a card with Download and Show in
folder, in a Chat and in a Work chat; a missing or broken file gets a plain line, not a card; Download goes through
the server's save and falls back to the browser's with the reason shown. Skipped when no Chromium can start here."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401


def test_a_verified_file_is_a_card_with_download_and_show(page):
    _fake_chat(page, "t-files-card", view={"workdir": page.app["work"]})
    got = page.evaluate("""() => {
        applyEv({type: "user", text: "Make it", i: 0});
        for (const e of [{type: "assistant", text: "Saved Budget.xlsx.", i: 1},
                         {type: "files", files: [{path: "Budget.xlsx", name: "Budget.xlsx", size: 9, inside: true, abs: "/x/Budget.xlsx"}], broken: [], missing: [], i: 2},
                         {type: "turn_end", i: 3}]) applyEv(e);
        return {cards: [...document.querySelectorAll('#col .pvcard .pvcm b')].map(b => b.textContent),
                dl: document.querySelectorAll('#col [data-pvdl]').length, show: document.querySelectorAll('#col [data-pvshow]').length};
    }""")
    assert got == {"cards": ["Budget.xlsx"], "dl": 1, "show": 1}, got
    assert page.errors == [], page.errors


def test_a_missing_file_gets_a_plain_line_and_no_card(page):
    _fake_chat(page, "t-files-missing", view={"workdir": page.app["work"]})
    got = page.evaluate("""() => {
        applyEv({type: "user", text: "Make it", i: 0});
        for (const e of [{type: "assistant", text: "Done: Budget.xlsx.", i: 1},
                         {type: "files", files: [], broken: [], missing: ["Budget.xlsx"], i: 2},
                         {type: "turn_end", i: 3}]) applyEv(e);
        return {cards: document.querySelectorAll('#col .pvcard').length, note: [...document.querySelectorAll('#col .note.warn')].map(n => n.textContent).join(" ")};
    }""")
    assert got["cards"] == 0 and '"Budget.xlsx", but no such file was saved' in got["note"], got
    assert page.errors == [], page.errors


def test_a_missing_file_can_be_made_with_one_click_and_the_line_goes_once_it_is_there(page):
    """The owner, 0.0.55: the old line told the person to ask for the file again."""
    _fake_chat(page, "t-files-again", view={"workdir": page.app["work"]})
    got = page.evaluate("""() => {
        const sent = [], was = window.sendNow; window.sendNow = () => { sent.push($("#input").value); $("#input").value = ""; };
        const line = () => [...document.querySelectorAll('#col .note.warn')].filter(n => n.textContent.includes("Budget.xlsx"));
        applyEv({type: "user", text: "Make it", i: 0});
        for (const e of [{type: "assistant", text: "Done: Budget.xlsx.", i: 1}, {type: "files", files: [], broken: [], missing: ["Budget.xlsx"], i: 2},
                         {type: "turn_end", i: 3}]) applyEv(e);
        const first = line().length, b = line()[0].querySelector("button"), name = b.textContent;
        $("#input").value = "my own words"; b.click(); const kept = $("#input").value, none = sent.length;
        $("#input").value = ""; b.click(); window.sendNow = was;
        applyEv({type: "user", text: sent[0], i: 4});
        applyEv({type: "files", files: [{path: "Budget.xlsx", name: "Budget.xlsx", size: 9, inside: true, abs: "/x/Budget.xlsx"}], broken: [], missing: [], i: 5});
        return {first, name, kept, none, sent, left: line().length};
    }""")
    assert got == {"first": 1, "name": "Make it now", "kept": "my own words", "none": 0, "left": 0,
                   "sent": ["Make Budget.xlsx now and save it in this chat's folder."]}, got
    assert page.errors == [], page.errors


def test_download_uses_the_servers_save_and_says_why_when_it_fails(page):
    _fake_chat(page, "t-files-dl", view={"workdir": page.app["work"]})
    got = page.evaluate("""async () => {
        const calls = [], toasts = [];
        const oldFetch = window.fetch, oldToast = window.toast;
        window.fetch = async (u, o) => { calls.push(String(u).split("?")[0]); const b = JSON.parse(o.body);
          return b.path === "bad.xlsx" ? new Response(JSON.stringify({error: "macOS did not let meshpool write to your Downloads folder."}), {status: 400, headers: {"Content-Type": "application/json"}})
                                       : new Response(JSON.stringify({ok: true, name: "good.xlsx", path: "/Users/x/Downloads/good.xlsx"}), {headers: {"Content-Type": "application/json"}}); };
        window.toast = (t) => toasts.push(t);
        await pvDownload("/r", "good.xlsx"); await pvDownload("/r", "bad.xlsx");
        window.fetch = oldFetch; window.toast = oldToast;
        return {calls, toasts};
    }""")
    assert got["calls"] == ["/api/fs/save_downloads", "/api/fs/save_downloads"], got
    assert got["toasts"][0] == "Saved good.xlsx to Downloads" and "Downloads folder" in got["toasts"][1], got
