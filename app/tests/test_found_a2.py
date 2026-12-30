"""PR 6, A2: a change asked for as a question in a chat that made a file is work, not a 25 second answer (found.md c5), and a
message taken back while the agent works comes back with its pictures (pr4 A4). The model is a script; no network."""
import base64
import json
import re
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import pace as PACE
from meshpool_harness.agent import core
from tests.test_look_review import Model, text_of, write
from tests.ui_rig import Rig, rig_fixture

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
rig = rig_fixture("found_a2")
# each is "quick" by its words alone
FOLLOW_UPS = ["Could you use a darker blue instead?", "Can you round the figures to thousands?", "Give me what you have.",
              "Can you send it again, I can't find it?", "Peux-tu arrondir les chiffres ?", "Tu peux inverser les deux colonnes ?",
              "ممكن تخلي اللون أغمق?", "Kannst du die Zahlen runden?"]
KINDS = [("meshpool-work", "cowork"), ("meshpool-code", "code")]


@pytest.fixture()
def proj(tmp_path, monkeypatch):
    for k, v in {"MESHPOOL_HOME": str(tmp_path / "home"), "MESHPOOL_MCP": str(tmp_path / "none.json"), "MESHPOOL_API_KEY": "k",
                 "MH_LOOK_REVIEW": "0", "MH_GRADER": "0", "MH_CLAIMS": "0"}.items():
        monkeypatch.setenv(k, v)
    p = tmp_path / "Quarter close"                      # the person's own folder: it held files before the chat
    p.mkdir()
    (p / "main.py").write_text("def total(rows):\n    return sum(rows)\n", encoding="utf-8")
    (p / "notes.md").write_text("Budget is in EGP.\n", encoding="utf-8")
    return p


def chat(proj, kind=KINDS[0], **kw):
    from meshpool_harness.ui import agent_api as A
    return A.Session(workdir=str(proj), mode="auto", harness=kind[0], kind=kind[1], no_mcp=True, **kw)


def ask(s, m, text, **kw):
    """One turn. Returns what the model was sent with this message, the notes included."""
    n, ends = len(m.bodies), sum(e.get("type") == "turn_end" for e in s.events)
    s.send(text, **kw)
    end = time.time() + 40
    while time.time() < end and not (s.state == "idle" and sum(e.get("type") == "turn_end" for e in s.events) > ends):
        time.sleep(0.02)
    assert len(m.bodies) > n, f"the message reached the model: {[e for e in s.events if e.get('type') == 'error']}"
    got = [text_of(x) for x in m.bodies[n]["messages"] if x.get("role") == "user" and text[:20] in text_of(x)]
    return got[-1]


def quick(said):
    return PACE.NOTE.strip() in said or "Do not create or change files" in said


@pytest.fixture()
def after_a_file(proj, monkeypatch):
    def make(kind=KINDS[0]):
        m = Model(monkeypatch, [write("price list.html", "<h1 style='color:blue'>Prices</h1>\n"), "Made it."])
        s = chat(proj, kind)
        ask(s, m, "Make me a page with our prices")
        assert (proj / "price list.html").is_file()
        return s, m
    return make


@pytest.mark.parametrize("kind", KINDS, ids=["work", "code"])
def test_a_change_asked_as_a_question_gets_full_time_after_a_file_was_made(after_a_file, kind):
    s, m = after_a_file(kind)
    cut = []
    for t in FOLLOW_UPS:
        assert PACE.classify(t) == "quick", t                       # its words alone say so: the chat has to be asked
        if quick(ask(s, m, t)) or s.agent.pace_deadline:
            cut.append(t)
    assert not cut


def test_also_after_the_app_was_closed_and_opened_again(after_a_file):
    from meshpool_harness.ui import agent_api as A
    s, m = after_a_file()
    s.agent.save()
    again = A.Session(resume_id=s.id, no_mcp=True)
    assert [t for t in FOLLOW_UPS if quick(ask(again, m, t))] == []


def test_also_after_stop_halfway(proj, monkeypatch):
    """"Give me what you have." after Stop: the draft is there and nobody may touch it."""
    s = chat(proj)

    def stop(names):
        s.stop()
        return "..."
    m = Model(monkeypatch, [write("draft.html", "<h1>Half</h1>\n"), stop])
    ask(s, m, "Make me a page with our prices")
    assert (proj / "draft.html").is_file()
    assert not quick(ask(s, m, "Give me what you have."))


def test_also_when_the_chat_changed_a_file_that_was_there(proj, monkeypatch):
    m = Model(monkeypatch, [write("notes.md", "Budget is in EGP thousands.\n"), "Changed."])
    s = chat(proj)
    if "edit" in ask(s, m, "Update notes.md: the budget is in thousands") and "thousands" not in (proj / "notes.md").read_text():
        pytest.fail("the stand-in did not change the file")
    assert not quick(ask(s, m, "Could you say it in millions instead?"))


def test_also_when_the_person_sent_a_file_that_lies_in_the_folder(proj, monkeypatch):
    """A file sent from the chat's own folder is used where it is, not copied to the attachments."""
    (proj / "sales.csv").write_bytes(b"month,sales\nOct,1200\nNov,1350\n")
    m = Model(monkeypatch, [])
    s = chat(proj)
    ask(s, m, "Here are the sales of the last two months, read them please", files=[
        {"name": "sales.csv", "data": base64.b64encode((proj / "sales.csv").read_bytes()).decode()}])
    assert not s.attachments_dir().is_dir() or not any(s.attachments_dir().iterdir())
    assert not quick(ask(s, m, "is november higher than last year?"))


# ---------- what stays quick ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind", KINDS, ids=["work", "code"])
@pytest.mark.parametrize("text", ["what does this do?", "Is this any good?", "What's the capital of France?", "À quoi ça sert ?"])
def test_a_question_in_a_folder_of_files_stays_quick_when_the_chat_made_nothing(proj, monkeypatch, kind, text):
    m = Model(monkeypatch, [])
    s = chat(proj, kind)
    ask(s, m, "hello there")
    assert quick(ask(s, m, text)), "files in the folder are not files of this chat"


def test_a_file_another_chat_made_there_changes_nothing(after_a_file, proj, monkeypatch):
    after_a_file()
    m = Model(monkeypatch, [])
    s = chat(proj)
    ask(s, m, "hello there")
    assert quick(ask(s, m, "what does this do?"))


# ---------- a message taken back keeps its pictures ---------------------------------------------------------------------------
def pics():
    return [{"name": n, "mime": "image/png", "data": PNG} for n in ("shop.png", "till.png")]


def same(got):
    return [(p["name"], p["mime"], p["data"]) for p in got or []] == [("shop.png", "image/png", PNG), ("till.png", "image/png", PNG)]


def test_from_the_running_turn_it_comes_back_with_both_pictures(proj, monkeypatch):
    from meshpool_harness.ui import agent_api as A
    s = A.Session.__new__(A.Session)
    ev = []
    s.lock, s.queue, s.emit = threading.RLock(), [], ev.append
    s.agent = core.Agent(str(proj), mode="auto", emit=ev.append)
    s.agent.steer("an earlier one")
    s.agent.steer("Use these two\n\n\u200b[The user attached an image: 'shop.png'.]", pics())
    got = s.take_back()
    assert got["text"] == "Use these two" and same(got.get("images")), {k: str(v)[:80] for k, v in got.items()}
    assert PNG not in json.dumps(ev), "the pictures go back to the page, not into the saved chat"
    assert s.take_back()["text"] == "an earlier one" and s.take_back() == {"text": None}


def test_from_the_queue_it_comes_back_with_both_pictures_and_the_words_as_typed(proj, monkeypatch):
    m = Model(monkeypatch, [])
    s = chat(proj)
    ask(s, m, "hello there")
    seen = []
    s.listeners.append(seen.append)
    with s.lock:                                         # as while Undo holds the turn: messages wait in the queue
        s.state, s._undo_token = "working", s._turn_id
    s.send("the first one")
    s.send("Use these two", images=pics())
    assert len(s.queue) == 2
    got = s.take_back()
    assert same(got.get("images")), {k: str(v)[:80] for k, v in got.items()}
    assert got["text"].split("\u200b")[0].strip() == "Use these two"
    assert PNG not in json.dumps(seen, default=str)
    assert s.take_back() == {"text": "the first one"}, "a message without pictures comes back as before"
    with s.lock:
        s.state, s._undo_token = "idle", None


def got_by_the_model(rig, cid):
    """(words, number of pictures) of each message the model has, from the chat as it is saved."""
    from meshpool_harness import session_store as SS
    d = next(p.parent for p in rig.mh.rglob("session.json") if p.parent.name == cid)
    out = []
    for x in SS.read(d)["messages"]:
        if x["role"] == "user":
            c = x["content"] if isinstance(x["content"], list) else [{"type": "text", "text": x["content"]}]
            out.append((" ".join(p.get("text", "") for p in c), sum(p.get("type") == "image_url" for p in c)))
    return out


def busy(rig, pg, folder, seconds):
    """A chat whose model is in the middle of a command: a message sent now waits until it ends."""
    rig.new(pg, folder)
    cid = rig.send(pg, Rig.tools([Rig.sh(f"touch started; sleep {seconds}")], "Please wait a little."))
    end = time.time() + 40
    while not (folder / "started").exists() and time.time() < end:
        pg.wait_for_timeout(50)
    assert (folder / "started").exists()
    return cid


@pytest.mark.parametrize("draft", ["", "and make it short"])
def test_in_the_page_the_pictures_are_back_in_the_box_and_arrive_when_sent_again(rig, draft):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        cid = busy(rig, pg, rig.folder("Shop" + str(len(draft))), 12)
        pg.set_input_files("#fileIn", [{"name": n, "mimeType": "image/png", "buffer": base64.b64decode(PNG)} for n in ("shop.png", "till.png")])
        pg.wait_for_function("() => S.attachments.length === 2")
        pg.fill("#input", "Use these two")
        pg.press("#input", "Enter")
        pg.wait_for_selector("[data-takeback]")
        assert pg.evaluate("() => S.attachments.length") == 0
        if draft:
            pg.fill("#input", draft)
        pg.click("[data-takeback]")
        pg.wait_for_function("() => document.querySelector('#input').value.includes('Use these two')")
        pg.wait_for_timeout(300)
        box = pg.input_value("#input")
        assert "\u200b" not in box and "[The user" not in box and box.count("Use these two") == 1
        assert not draft or draft in box, "what was typed meanwhile stays"
        assert pg.evaluate("() => S.attachments.map(a => [a.name, !!a.image, !!a.data])") == [["shop.png", True, True], ["till.png", True, True]]
        chips = pg.locator(".att-chip:visible").all_inner_texts()
        assert sum("shop.png" in c or "till.png" in c for c in chips) == 2 or \
            pg.locator("#attach img:visible, .att-chip img:visible").count() == 2, chips
        pg.wait_for_function("() => S.cur.view.state === 'idle'", timeout=60000)
        n = pg.locator(".turnfoot").count()
        pg.press("#input", "Enter")
        pg.wait_for_function("n => document.querySelectorAll('.turnfoot').length > n && S.cur.view.state === 'idle'", arg=n, timeout=60000)
        assert pg.errors == []
    sent = [(t, k) for t, k in got_by_the_model(rig, cid) if "Use these two" in t]
    assert [k for _, k in sent] == [2], "sent once, with both pictures"


def test_the_words_alone_come_back_as_before(rig):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        busy(rig, pg, rig.folder("Words"), 8)
        pg.fill("#input", "also the totals")
        pg.press("#input", "Enter")
        pg.wait_for_selector("[data-takeback]")
        pg.click("[data-takeback]")
        pg.wait_for_function("() => document.querySelector('#input').value === 'also the totals'")
        assert pg.evaluate("() => S.attachments.length") == 0 and pg.errors == []
