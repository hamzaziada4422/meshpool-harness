"""PR 6: what the builders saw beside their own work and was small enough to repair with it (found.md, "pr6 A1" to "pr6 A5").
The models and the outside agent are scripts; no network."""
import json
import re
import sys
import textwrap
import threading
from pathlib import Path

import pytest

from meshpool_harness import checks as CK
from meshpool_harness import harnesses as HR
from tests.test_deck_state_followup import make_deck
from tests.test_finish_recovery import _agent, _call, _env, _nudges, _say  # noqa: F401
from tests.test_found_a1 import photo
from tests.test_found_a2 import PNG, ask, chat, proj  # noqa: F401
from tests.test_found_b1 import start
from tests.test_look_review import Model


# ---------- the line under the answer --------------------------------------------------------------------------------------
@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("files", [1, 2])
@pytest.mark.parametrize("after", ["", "\n\nIt has two pages.\n\nOpen it from the card."])
def test_never_all_good_under_a_word_about_figures_that_are_in_no_file(lang, files, after):
    from meshpool_harness.agent import honesty
    bad = [{"file": "report.docx", "line": "Fees were EGP 4,120", "text": "4,120"}] * files
    said = honesty.compare_reply({"unsupported": bad}, "The report is ready.", lang=lang)
    assert CK.footer("Checked: looked at report.docx; no problems found.", {}, reply=f"The report is ready.\n\n{said}{after}")[0] == "Checked"


def test_never_all_good_under_a_check_that_was_not_made():
    from meshpool_harness.agent import honesty
    reply = "The report is ready.\n\nI checked the totals against the annual report.\n\nIt has two pages."
    fixed = honesty.rewrite_unbacked(reply, honesty.unbacked_claims(reply, []))
    assert fixed != reply and CK.footer("Checked: looked at report.docx; no problems found.", {}, reply=fixed)[0] == "Checked"


@pytest.mark.parametrize("reply", ["The report is ready.", "Everything in it comes from your files.", "الملف جاهز، وكل الأرقام من ملفاتك."])
def test_a_plain_answer_keeps_its_all_good(reply):
    assert CK.footer("Checked: looked at report.docx; no problems found.", {}, reply=reply)[0] == "Checked · all good"


@pytest.mark.parametrize("name", ["Fixed assets.xlsx", "Fixed income.pptx", "Plan and fixed costs.docx", "fixed.xlsx"])
def test_a_file_called_fixed_is_no_repair(name):
    assert CK.footer(f"Checked: looked at {name}; no problems found.", {})[0] == "Checked · all good"
    assert CK.footer(f"Checked: looked at Budget.xlsx and {name}; no problems found.", {})[0] == "Checked · all good"
    assert CK.footer(f"Checked: looked at {name}; fixed text over other text.", {})[0] == "Checked · fixed 1 thing"


@pytest.mark.parametrize("line, short", [
    ("Checked: fixed low contrast on 'See prices' and a console error.", "Checked · fixed 2 things"),
    ("Checked as a guest: fixed 2 things: the order form error and low contrast.", "Checked · fixed 2 things"),
    ("Checked as a guest. Fixed the total.", "Checked · fixed 1 thing"),
    ("Checked as a guest: fixed nothing.", "Checked · all good")])
def test_a_repair_is_still_counted(line, short):
    assert CK.footer(line, {})[0] == short


# ---------- an answer about a file that can't be read here ------------------------------------------------------------------
def look(name):
    return {"role": "assistant", "content": None, "tool_calls": [_call(1, "read_file", {"path": name})]}


@pytest.mark.parametrize("name", ["slip.jpg", "scan.pdf", "bad.xlsx", "long.csv"])
def test_a_right_answer_about_a_file_that_was_not_read_whole_is_not_sent_back(tmp_path, monkeypatch, name):
    monkeypatch.setenv("MH_OCR", "0")
    from meshpool_harness import docread
    monkeypatch.setattr(docread, "_ocr_images", lambda *a, **k: {}, raising=False)
    a, seen, evs, root = _agent(tmp_path, [look(name), _say("The total is £412.75.")] + [_say("The total is £412.75.")] * 2)
    if name == "slip.jpg":
        photo(root / name)
    elif name == "scan.pdf":
        from PIL import Image
        Image.new("RGB", (800, 1000), "white").save(root / name)
    elif name == "bad.xlsx":
        (root / name).write_bytes(b"PK\x03\x04 cut off")
    else:
        (root / name).write_text("day,sales\n" + "".join(f"{i},{i * 7}.5\n" for i in range(60000)), encoding="utf-8")
    a.send(f"What is the total on {name}? I paid 1,250.00 before.")
    assert not _nudges(a), _nudges(a)


def test_an_invented_figure_about_a_file_that_was_read_still_goes_back(tmp_path):
    a, seen, evs, root = _agent(tmp_path, [look("fees.csv"), _say("The total is £412.75.")] + [_say("The total is £412.75.")] * 2)
    (root / "fees.csv").write_text("item,fee\nVisit,130\nPaint,90\n", encoding="utf-8")
    a.send("What is the total on fees.csv? I paid 1,250.00 before.")
    assert "412.75" in " ".join(_nudges(a))


# ---------- an outside agent hears of a file that was changed by hand ----------------------------------------------------------
WRITER = textwrap.dedent('''
    import json, os, sys
    def send(o): sys.stdout.write(json.dumps(o) + "\\n"); sys.stdout.flush()
    for line in sys.stdin:
        m = json.loads(line)
        if "method" not in m: continue
        meth, mid = m["method"], m.get("id")
        if meth == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": 1, "agentInfo": {"name": "fake"}, "agentCapabilities": {}}})
        elif meth == "session/new":
            send({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": "s1"}})
        elif meth == "session/prompt":
            with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
                f.write(json.dumps([p.get("text", "") for p in m["params"]["prompt"]]) + "\\n")
            if not os.path.exists("sales.csv"):
                open("sales.csv", "w", encoding="utf-8").write("branch,sales\\nMaadi,1250\\n")
            send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "s1", "update": {
                "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Made sales.csv."}}}})
            send({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}})
        elif mid is not None:
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
''')


@pytest.fixture()
def outside(proj, tmp_path, monkeypatch):  # noqa: F811
    """A chat on an outside agent that writes sales.csv, and what each message was when it reached that agent."""
    script, log = tmp_path / "writer.py", tmp_path / "prompts.jsonl"
    script.write_text(WRITER, encoding="utf-8")
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    real = HR.get
    man = {"id": "fakecodex", "name": "Codex", "mode": "cowork", "type": "acp", "command": sys.executable, "args": [str(script)],
           "available": True, "ready": True, "provider": "key", "office": True}
    monkeypatch.setattr(HR, "get", lambda hid, model=None: dict(man) if hid == "fakecodex" else real(hid, model))
    s = chat(proj, ("fakecodex", "cowork"))
    monkeypatch.setattr(s, "_office_ready", lambda edit_only=False: None)

    def said(text):
        n = sum(e.get("type") == "turn_end" for e in s.events)
        done = threading.Event()
        s.send(text)
        for _ in range(1500):
            if s.state == "idle" and sum(e.get("type") == "turn_end" for e in s.events) > n:
                break
            done.wait(0.02)
        assert log.exists(), [e for e in s.events if e.get("type") == "error"]
        return "\n".join(json.loads(log.read_text(encoding="utf-8").splitlines()[-1]))
    yield s, said
    s.close()


def test_an_outside_agent_is_told_of_a_file_changed_by_hand(outside, proj, monkeypatch):  # noqa: F811
    s, said = outside
    assert "changed outside this chat" not in said("Make a table of our sales")
    assert (proj / "sales.csv").is_file()
    assert "changed outside this chat" not in said("Thanks, one more line about it please"), "nobody changed it"
    (proj / "sales.csv").write_text("branch,sales\nMaadi and Degla,1250\n", encoding="utf-8")
    got = said("Now a one-page memo from it")
    assert got.count("changed outside this chat") == 1 and '"sales.csv"' in got
    from meshpool_harness.agent import office_jobs as OJ
    monkeypatch.setattr(OJ, "chat_deck", lambda scope: str(make_deck(proj / "Tea.pptx")))
    got = said("and shorter")
    assert "changed outside this chat" in got and "Tea.pptx" in got, "beside the note on the deck, not in its place"
    assert "changed outside" not in " ".join(str(e.get("text")) for e in s.events if e.get("type") == "user")


def test_a_turn_knows_the_files_its_whole_message_names(outside, proj):  # noqa: F811
    """"No Excel file was made" stood under a PDF made of Preise.xlsx: only the first line of the message was looked at."""
    s, said = outside
    (proj / "Preise.xlsx").write_bytes(b"x")
    said("Hello,\n\nplease make a table of what is in Preise.xlsx.")
    assert s.cp.turns()[-1]["named"] == ["Preise.xlsx"]


# ---------- a message that waits ------------------------------------------------------------------------------------------------
def slow(proj, monkeypatch):  # noqa: F811
    """A chat in the middle of a turn whose agent takes no message while it works, and the switch that lets it go on."""
    s, go = chat(proj), threading.Event()
    Model(monkeypatch, [lambda names: (go.wait(20), "Done.")[1]] + ["Done."] * 4)
    monkeypatch.setattr(type(s.agent), "steer", property(lambda self: (_ for _ in ()).throw(AttributeError("steer"))))
    s.send("Tell me about the budget")
    return s, go


def ends(s, n=1):
    wait = threading.Event()
    for _ in range(1500):
        if s.state == "idle" and sum(e.get("type") == "turn_end" for e in s.events) >= n:
            return
        wait.wait(0.02)
    raise AssertionError("the turn did not end")


SHOT = [{"name": "shop.png", "mime": "image/png", "data": PNG}]


def test_the_line_for_a_waiting_message_shows_what_the_person_wrote(proj, monkeypatch):  # noqa: F811
    s, go = slow(proj, monkeypatch)
    assert s.send("Use this one", images=SHOT) == {"queued": True}
    line = [e for e in s.events if e.get("type") == "queued"][-1] if any(e.get("type") == "queued" for e in s.events) else None
    seen = []
    s.emit, emit = lambda ev: (seen.append(ev), emit(ev))[1], s.emit
    s.send("and this", images=SHOT)
    assert [e["text"] for e in seen if e["type"] == "queued"] == ["and this"], (line, seen)
    go.set()
    ends(s)


def test_a_message_that_waits_for_a_stop_is_taken_back(proj, monkeypatch):  # noqa: F811
    s, go = slow(proj, monkeypatch)
    s.agent.stop = lambda *a, **k: None                          # the stop has not landed yet: a file is being drawn
    s.stop()
    assert s.send("Use this one", images=SHOT) == {"queued": True, "after_stop": True}
    s.send("and make it shorter")
    assert s.take_back() == {"text": "and make it shorter"}
    got = s.take_back()
    assert got["text"] == "Use this one" and [(i["name"], i["data"]) for i in got["images"]] == [("shop.png", PNG)]
    assert not s._after_stop and s._box().rows == [r for r in s._box().rows if r["place"] != "after"]
    assert s.take_back()["text"] is None
    go.set()
    ends(s)
    assert "Use this one" not in " ".join(str(e.get("text")) for e in s.events if e.get("type") == "user"), "it doesn't run any more"


def test_messages_sent_together_come_back_with_all_their_words(proj, monkeypatch):  # noqa: F811
    s, go = slow(proj, monkeypatch)
    s.send("Use this one", images=SHOT)
    s.agent.stop = lambda *a, **k: None
    s.send("[draft] and do it now", interrupt=True)              # Send now, with the first one waiting
    got = s.take_back()
    assert got["text"] == "Use this one\n\n[draft] and do it now" and len(got["images"]) == 1
    go.set()
    ends(s)


@pytest.mark.parametrize("now", [False, True], ids=["when it is done", "send now"])
def test_messages_sent_together_are_all_shown_and_all_read(proj, monkeypatch, now):  # noqa: F811
    """The words after the first one's picture were nowhere in the chat, and the app read only "Use this one" as the request."""
    s, go = slow(proj, monkeypatch)
    s.send("Use this one", images=SHOT)
    s.send("and make a one-page memo from it", images=SHOT, interrupt=now)
    go.set()
    ends(s, 2)
    last = [e for e in s.events if e.get("type") == "user"][-1]
    assert last["text"] == "Use this one\n\nand make a one-page memo from it" and last["images"] == ["shop.png"] * 2


def test_the_notes_of_messages_sent_together_all_reach_the_agent():
    from meshpool_harness.ui import message_files as MF
    one, two = "a\n\nb\n\n\u200b[note 1]\n\n[note 2]", "c\n\n\u200b[note 3]"
    assert MF.together([one, "", two]) == "a\n\nb\n\nc\n\n\u200b[note 1]\n\n[note 2]\n\n[note 3]"
    assert MF.together([one]) == one and MF.together(["a", "b"]) == "a\n\nb" and MF.together(["\n\n\u200b[only a picture]"]) == "\n\n\u200b[only a picture]"


# ---------- Try again ----------------------------------------------------------------------------------------------------------
def test_try_again_never_sends_another_messages_picture(proj, monkeypatch):  # noqa: F811
    """With an outside agent the app has no copy of what the model got: it took the pictures of the last message sent."""
    s = chat(proj)
    m = Model(monkeypatch, ["Read."] * 4)
    other = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC"
    ask(s, m, "Read this slip", images=[{"name": "image.png", "mime": "image/png", "data": PNG}])
    ask(s, m, "And this other one", images=[{"name": "image.png", "mime": "image/png", "data": other}])
    s.harness = dict(s.harness, type="acp")
    s.agent.messages = []
    at = [i for i, e in enumerate(s.events) if e.get("type") == "user"]
    assert [im["data"] for im in s._retry_images(at[0])] == [PNG] and [im["data"] for im in s._retry_images(at[1])] == [other]
    for f in Path(s.attachments_dir()).glob("*.png"):
        f.unlink()
    assert not s._retry_images(at[0]), "gone: no picture rather than another one"


# ---------- the terminal --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("last", [False, True])
def test_the_persons_hook_runs_when_the_terminal_ends(monkeypatch, proj, tmp_path, last):  # noqa: F811
    from meshpool_harness.agent import extras as EXE
    ran = []
    monkeypatch.setattr(EXE, "run_hooks", lambda root, event, *a, **k: ran.append((Path(root), event)) or [])
    kw = {"prompt": "how are costs?", "output_last_message": str(tmp_path / "last.txt")} if last else {}
    start(monkeypatch, proj, **kw)
    assert [r for r in ran if r[1] == "SessionEnd"] == [(proj, "SessionEnd")], ran


# ---------- @file ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["sales 2026.csv", "budget (2).csv", "مبيعات نوفمبر.csv", "reports/till a.csv", "sales.csv"])
@pytest.mark.parametrize("said", ["Attached: @{}", "Look at @{} please, and @notes.md", "What is in @{}?", "@{}, thanks"])
def test_the_text_of_a_named_file_goes_with_the_message(tmp_path, name, said):
    """/attach takes such a name since c9: without its text the model got a name only, and for @sales.csv the whole table."""
    from meshpool_harness.agent import extras as EX
    (tmp_path / "reports").mkdir()
    (tmp_path / name).write_text("branch,sales\nMaadi,1250\n", encoding="utf-8")
    (tmp_path / "notes.md").write_text("EGP", encoding="utf-8")
    text = said.format(name)
    got = EX.expand_mentions(text, tmp_path)
    assert got.startswith(text) and f"[@{name}]\nbranch,sales\nMaadi,1250" in got
    assert ("[@notes.md]\nEGP" in got) is ("notes.md" in text)


@pytest.mark.parametrize("text", ["Write to nour@example.com about sales", "@nobody is here", "Ask @Mona about sales 2026", "@../secret plan.txt",
                                  "@", "a @ b"])
def test_an_at_sign_that_names_no_file_adds_nothing(tmp_path, text):
    from meshpool_harness.agent import extras as EX
    (tmp_path / "in").mkdir()
    (tmp_path / "secret plan.txt").write_text("private", encoding="utf-8")
    assert EX.expand_mentions(text, tmp_path / "in") == text


@pytest.mark.parametrize("enc, words, shown", [
    ("cp1256", "التاريخ;الفرع;القيمة\n01/11/2026;مدينة نصر;596000\n", True), ("cp1252", "Libellé;Montant\nLoyer d'août;1 250,50\nCrédit reçu;80\n", True),
    ("utf-8", "الفرع;القيمة\nمدينة نصر;596000\n", True), ("cp1251", "Отчёт о продажах;Сумма\nМосква;1250\nКазань и Пермь;800\n", False)])
def test_a_named_file_in_an_old_encoding_comes_as_words_or_is_left_to_a_tool(tmp_path, enc, words, shown):
    """The same fault as c4, on the way of @file."""
    from meshpool_harness.agent import extras as EX
    (tmp_path / "till.csv").write_bytes(words.encode(enc))
    got = EX.expand_mentions("Sum up @till.csv", tmp_path)
    assert "\ufffd" not in got and (words.splitlines()[1] in got) is shown and ("use a tool to read it" in got) is not shown


# ---------- a dash in a table ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("row, want", [
    ("| Smouha | — | 940 |", "| Smouha | - | 940 |"), ("| — | — | — |", "| - | - | - |"), ("|—|1|—|", "|-|1|-|"),
    ("| **Total** | **—** | 12 |", "| **Total** | **-** | 12 |"), ("| سموحة | — | 940 |", "| سموحة | - | 940 |")])
def test_a_dash_for_an_empty_cell_is_no_comma(row, want):
    from meshpool_harness.replytext import DeltaDashes, dashless
    table = "| Branch | Budget | Sales |\n|---|---|---|\n"
    assert dashless(table + row + "\n") == table + want + "\n"
    for size in (1, 2, 5, 400):
        d, text = DeltaDashes(), table + row + "\n"
        assert "".join(d.feed(text[i:i + size]) for i in range(0, len(text), size)) + d.flush() == table + want + "\n"


def test_a_dash_between_words_still_goes():
    from meshpool_harness.replytext import DeltaDashes, dashless
    for text in ("Sales rose — costs did not.", "| Smouha | up — a lot | 940 |"):
        d = DeltaDashes()
        assert re.search(r"(rose|up), (costs|a)", dashless(text)) and re.search(r"(rose|up), (costs|a)", d.feed(text) + d.flush())


# ---------- the run record -------------------------------------------------------------------------------------------------------
def test_a_picture_as_hex_in_a_command_does_not_hold_the_run_record_up():
    import time

    from meshpool_harness.core import runtrace as R
    text = "python3 -c 'open(1).write(bytes.fromhex(\"" + "89504e470d0a1a0a" * 6000 + "\"))' # for hana@example.com"
    t = time.monotonic()
    out = R.scrub(text)
    assert time.monotonic() - t < 5, "96,000 letters took half a minute"
    assert out == text.replace("hana@example.com", "[email]")


def test_the_run_record_hides_the_addresses_it_hid():
    import random
    import re

    from meshpool_harness.core import runtrace as R
    old, r = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), random.Random(7)
    for _ in range(20000):
        s = "".join(r.choice(["a", "b1", ".", "@", "-", "_", " ", "com", "x@y.co", "é", "+", "ن"]) for _ in range(r.randint(1, 12)))
        assert R._EMAIL.sub(lambda m: "[email]" if m[1] else m[0], s) == old.sub("[email]", s), s


def test_the_deck_guide_for_other_agents_imports_what_it_tells_them_to_call(monkeypatch):
    """"help(Page.table) answers for one", and only Deck was imported: Claude Code or Codex got a NameError."""
    from meshpool_harness import chat_text as CHAT
    monkeypatch.setattr(CHAT, "company_look", lambda: "")
    way = CHAT.deck_way()
    line = re.search(r"from deck import ([\w, ]+?)\s*(?:#|$)", way, re.M)
    assert line and set(re.findall(r"help\((\w+)", way)) <= set(line[1].split(", ")), line
