"""B4 (brief 6.1): a chat is named from what the person asked. A file the chat made names it only when its name says
more than the ask: "Bundle these two together" became "d", a calculator chat "index", a three-file job "tracker". A
link in the ask is part of it: "Download the logo from https://..." became "Download the logo from and save it".

Scripted model: no model calls."""
from __future__ import annotations

import json
import os
import re

import pytest

from meshpool_harness.ui import agent_api as A
from test_rescore2_behaviour import _idle, _model, chat, home  # noqa: F401

SID = "ab12cd34ef58"
LONG_LINK = "https://docs.example.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcdEFGH/edit?gid=0#gid=0"


@pytest.fixture
def named(tmp_path, monkeypatch):
    """The name a chat shows once its turn made `files` (oldest first): the saved title, else the cleaned first message."""
    monkeypatch.setattr(A, "SESSIONS", tmp_path / "sessions")
    (tmp_path / "sessions" / SID).mkdir(parents=True)
    root = tmp_path / "w"
    root.mkdir()

    def run(ask, files, meta=None, reset=False):
        if meta:
            A.write_meta(SID, **meta)
        for i, f in enumerate(files):
            (root / f).parent.mkdir(parents=True, exist_ok=True)
            (root / f).write_bytes(b"x")
            os.utime(root / f, (1.7e9 + i, 1.7e9 + i))
        A.retitle_from_work(SID, root, [{"path": f} for f in files], asked=ask, reset=reset)
        return A.read_meta(SID).get("title") or A.nice_title(ask)
    return run


# ------------------------------------------------------------------------------- a file name that says less than the ask
@pytest.mark.parametrize("ask,files", [
    # the three seen in the audit
    ("Bundle these two together so I can email them", ["d.xlsx"]),
    ("Build me a simple calculator app", ["index.html"]),
    ("Make a deck, a memo and an Excel tracker for the Lisbon launch", ["deck.pptx", "memo.docx", "tracker.xlsx"]),
    # names every tool gives by default
    ("Make a deck about tea exports", ["deck.pptx"]),
    ("Make a deck about tea exports", ["deck (2).pptx"]),
    ("Compare our rents by city", ["main.html"]),
    ("Compare our rents by city", ["output.xlsx"]),
    ("Compare our rents by city", ["untitled.xlsx"]),
    ("Compare our rents by city", ["README.md"]),
    ("Compare our rents by city", ["Document 1.docx"]),
    # two words, but not two real ones
    ("Compare our rents by city", ["final_v2.xlsx"]),
    ("Compare our rents by city", ["report_20261223_143022.pdf"]),
    ("Compare our rents by city", ["3f9a1c2e-77aa-4b21-9c1d-0a1b2c3d4e5f.pdf"]),
    # several files that share a first word which names nothing
    ("Build a landing page for my bakery", ["site/page_1.html", "site/page_2.html"]),
    ("Build a landing page for my bakery", ["site/index.html", "site/about.html"]),
    # two real words that say less than the ask
    ("Build a landing page for my bakery in Lisbon", ["landing_page.html"]),
    ("اعمل عرض تقديمي عن الشاي", ["deck.pptx"]),
])
def test_a_file_name_that_says_less_than_the_ask_does_not_name_the_chat(named, ask, files):
    assert named(ask, files) == A.nice_title(ask)


def test_a_name_that_says_nothing_never_replaces_a_better_one(named):
    """The newest file is a scratch name: the title the first reply gave, or an earlier file's good name, stays."""
    assert named("Ok", ["output.xlsx"], {"title": "A price list for spring bouquets", "auto_title": True,
                                         "reply_title": "A price list for spring bouquets"}) \
        == "A price list for spring bouquets"


def test_a_real_file_name_still_replaces_the_title_the_first_reply_gave(named):
    """"Go ahead" was answered "The spring price list is ready to send" as the file landed: the file says it better."""
    said = "The spring price list is ready to send"
    assert named("Go ahead", ["Ridgeway_PdM_Client_Deck.pptx"], {"title": said, "auto_title": True, "reply_title": said}) \
        == "Ridgeway PdM Client Deck"


def test_the_newest_file_with_a_real_name_is_used_when_a_later_one_has_none(named):
    assert named("Go ahead", ["Ridgeway_PdM_Client_Deck.pptx", "output.xlsx"]) == "Ridgeway PdM Client Deck"


def test_after_undo_a_file_with_no_real_name_does_not_name_the_chat(named):
    """Undo removed the good file and left output.xlsx: the chat goes back to its first message."""
    ask = "Compare our rents by city"
    assert named(ask, ["output.xlsx"], {"title": "Berlin Rent Outlook 2026", "auto_title": True}, reset=True) \
        == A.nice_title(ask)


@pytest.mark.parametrize("ask,files,want", [
    ("Go ahead", ["Ridgeway_PdM_Client_Deck.pptx"], "Ridgeway PdM Client Deck"),
    ("Go ahead with that memo", ["Ridgeway_PdM_Memo.docx"], "Ridgeway PdM Memo"),
    ("Make me a deck", ["Ridgeway_PdM_Client_Deck.pptx"], "Ridgeway PdM Client Deck"),
    ("Go ahead", ["Ridgeway_PdM_Client_Deck.pptx", "Ridgeway_PdM_Memo.docx"], "Ridgeway PdM: deck and memo"),
])
def test_a_file_name_that_says_more_than_the_ask_still_names_the_chat(named, ask, files, want):
    assert named(ask, files) == want


def test_a_calculator_chat_keeps_its_name_in_the_app(chat, monkeypatch):  # noqa: F811
    """The whole way: a message, a turn that writes three files, and the name the sidebar and the chat show."""
    S, proj, made = chat
    write = ("echo '<!doctype html><title>Calculator</title><script src=app.js></script>' > index.html; "
             "echo 'let x = 1;' > app.js; echo 'b{}' > style.css")
    _model(monkeypatch, [{"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
        "name": "shell", "arguments": json.dumps({"command": write})}}]},
                         {"role": "assistant", "content": "The calculator is ready."}])
    v = S.create({"kind": "cowork", "harness": "meshpool-work", "workdir": str(proj), "mode": "bypass"})
    made.append(v["id"])
    s = S.LIVE[v["id"]]
    s.send("Build me a simple calculator app")
    _idle(s)
    assert (proj / "index.html").is_file(), [e.get("output") or e.get("text") for e in s.events if e.get("type") in ("tool_end", "error")]
    assert s.view(0)["title"] == "Build me a simple calculator app"


# ------------------------------------------------------------------------------------------------- links in the ask
@pytest.mark.parametrize("ask,site,rest", [
    ("Download the logo from https://acme.com/brand/logo.svg and save it", "acme.com", ("Download the logo from", "and save it")),
    ("Download the logo from https://acme.com/logo.svg", "acme.com", ("Download the logo from",)),
    ("Summarise https://www.example.com/2026/12/01/business/tea.html", "example.com", ("Summarise",)),
    ("Compare https://acme.com and https://globex.com", "globex.com", ("Compare acme.com and",)),
    ("What does the plan at (https://acme.com/pricing) cost?", "acme.com", ("What does the plan at", "cost")),
    ('Translate "https://acme.com/about" to Arabic', "acme.com", ("Translate", "to Arabic")),
    ("Get the numbers from http://localhost:8080/data.json", "localhost", ("Get the numbers from",)),
    ("حمل الشعار من https://acme.com/logo.svg واحفظه", "acme.com", ("حمل الشعار من", "واحفظه")),
    ("https://acme.com/pricing", "acme.com", ()),
])
def test_a_link_in_the_ask_stays_in_the_title(ask, site, rest):
    t = A.nice_title(ask)
    assert site in t.lower(), t
    for words in rest:
        assert words in t, t
    assert "://" not in t and t.count("(") == t.count(")") and t.count('"') % 2 == 0, t


def test_a_markdown_link_reads_as_its_words():
    t = A.nice_title("See [our site](https://acme.com/about) and fix the copy")
    assert "our site" in t and "and fix the copy" in t and not re.search(r"[\[\]()]", t), t


@pytest.mark.parametrize("ask,words", [
    (LONG_LINK + " sum column B by month", "um column B"),
    ("https://acme.com/pricing\nSummarise this page for me", "ummarise this page"),
])
def test_the_words_after_a_link_name_the_chat(tmp_path, ask, words):
    """The agent kept the first 80 characters, or the first line, of the message: all link, and no request."""
    from meshpool_harness.agent.core import Agent
    from test_agent_robustness import _script
    a = Agent(str(tmp_path), mode="auto")
    _script(a, [{"role": "assistant", "content": "Done."}])
    a.send(ask)
    assert words in A.nice_title(a.title), (a.title, A.nice_title(a.title))


def test_a_title_never_shows_what_is_private_in_a_link():
    t = A.nice_title("Read https://dan:hunter2@acme.com/report?token=s3cret#x and sum it up")
    assert "hunter2" not in t and "s3cret" not in t, t


def test_a_chat_that_is_only_a_link_is_still_named_from_the_reply():
    assert A.reply_title("https://acme.com/pricing", "# Acme pricing plans\n\nThree plans.") == "Acme pricing plans"


@pytest.mark.parametrize("ask,want", [
    ("Summarise this:\nhttps://acme.com/tea", "Summarise this: acme.com"),
    ("Hi!\nhttps://acme.com/tea\nSummarise this page", "Acme.com: Summarise this page"),
    ("- https://acme.com\n- https://globex.com\nCompare these", "Acme.com, globex.com: Compare these"),
    ("Is https://en.wikipedia.org/wiki/Tea_(drink) right?", "Is en.wikipedia.org right"),
    ("\u8bf7\u770bhttps://acme.com/a\u5e76\u603b\u7ed3", "\u8bf7\u770bacme.com\u5e76\u603b\u7ed3"),            # no spaces around it
    ("List the tables in postgres://bob:pw@db.acme.com/x", "List the tables in db.acme.com"),
    ("https://acme.com/a\n\nAttached files (in the project folder): a.pdf", "Acme.com"),
    ("Clone git@github.com:a/b.git", "Clone b.git"),                                  # not a web link: as before
])
def test_links_on_their_own_line_and_next_to_other_text(ask, want):
    assert A.nice_title(ask) == want


def test_a_link_with_a_long_site_name_is_still_only_a_link():
    assert A.thin_message("https://docs.google.com/document/d/1/edit") and not A.thin_message("Fix budget.xlsx")


def test_a_chat_named_by_an_older_version_after_a_scratch_file_gets_its_own_name_back(named):
    """0.0.52 and before saved "index": the next turn that ends puts the first message back."""
    ask = "Build me a simple calculator app"
    assert named(ask, ["index.html"], {"title": "index", "auto_title": True}) == A.nice_title(ask)


def test_a_file_name_with_more_to_say_names_the_chat_whatever_the_language(named):
    assert named("\u062a\u0627\u0628\u0639", ["\u0635\u0627\u062f\u0631\u0627\u062a_\u0627\u0644\u0634\u0627\u064a.pptx"]) \
        == "\u0635\u0627\u062f\u0631\u0627\u062a \u0627\u0644\u0634\u0627\u064a"
    assert named("Make a deck about tea exports", ["Egypt_Tea_Exports_2026.pptx"]) == "Egypt Tea Exports 2026"


def test_title_rules_stay_fast_on_a_pasted_wall_of_text():
    import time
    t = time.time()
    for s in ("[" * 300000, "https://" * 30000, "[a](" * 50000, "(" * 99000 + "https://a.com" + ")" * 99000, "a." * 100000):
        A.nice_title(s), A.thin_message(s)
    assert time.time() - t < 2
