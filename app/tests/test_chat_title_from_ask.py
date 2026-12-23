"""B4 (brief 6.1): a chat is named from what the person asked. A file the chat made names it only when its name says
more than the ask: "Bundle these two together" became "d", a calculator chat "index", a three-file job "tracker". A
link in the ask is part of it: "Download the logo from https://..." became "Download the logo from and save it".

Scripted model: no model calls."""
from __future__ import annotations

import json
import os
import re

import pytest

from meshpool_harness import chat_titles as CT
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


PANEL = ("[I am in Excel, using the meshpool panel. Answer in this chat; do not create files unless I ask. "
         "Keep it short.]\n\n")
LISBON = "Make a deck, a memo and an Excel tracker for the Lisbon launch"
TWO_STEP = "I need your help with something. Compare our rents by city"


@pytest.mark.parametrize("ask,files", [
    # a good name for one of the files, about something the person did not ask for
    ("Build me a simple calculator app", ["index.html", "README.md", "IMPLEMENTATION_PLAN.md"]),
    ("Build me a simple calculator app", ["USER_GUIDE.md"]),
    ("Build a website for my bakery", ["index.html", "contact_us.html", "privacy_policy.html"]),
    ("اعمل موقع للمخبز", ["index.html", "privacy_policy.html"]),
    # it shares the subject, but it names one of several files
    ("Build me a simple calculator app", ["index.html", "Calculator_User_Guide.md"]),
    ("Write a calculator in Python", ["calculator.py", "Calculator_User_Guide.md"]),
    ("Build me a simple calculator app", ["Calculator_User_Guide.md", "Calculator_Test_Cases.md"]),
    # the subject comes after what the title shows
    (LISBON, ["deck.pptx", "memo.docx", "project_tracker.xlsx"]),
    (LISBON, ["deck.pptx", "memo.docx", "action_items.xlsx"]),
    (LISBON, ["Launch_Plan_Draft.docx"]),
    (TWO_STEP, ["raw_data_export.csv"]),
    ("Make me a deck\n\nIt is for our bakery in Lisbon", ["speaker_script.docx"]),
    # the panel's own words are not the ask, and its ask counts whole
    (PANEL + "Compare our rents by city", ["raw_data_export.csv"]),
])
def test_a_file_about_something_else_does_not_name_the_chat(named, ask, files):
    assert named(ask, files) == A.nice_title(ask)


@pytest.mark.parametrize("ask,files,want", [
    (LISBON, ["deck.pptx", "memo.docx", "Lisbon_Launch_Tracker.xlsx"], "Lisbon Launch Tracker"),
    (TWO_STEP, ["Rents_By_City.xlsx"], "Rents By City"),
    ("Make me a deck\n\nRidgeway runs 3 plants. PdM pays back in a year.", ["Ridgeway_PdM_Client_Deck.pptx"],
     "Ridgeway PdM Client Deck"),
    ("Make a deck and a memo about tea exports", ["Egypt_Tea_Exports_Deck.pptx", "Egypt_Tea_Exports_Memo.docx"],
     "Egypt Tea Exports: deck and memo"),
    # a message that only hands over the attached file asks for nothing
    ("This is the Northfield bench. Make a deck for Ridgeway.\n\nAttached files (in the project folder): bench.pdf",
     ["Ridgeway_PdM_Client_Deck.pptx"], "Ridgeway PdM Client Deck"),
    (PANEL + "Go ahead", ["Ridgeway_Client_Deck.pptx"], "Ridgeway Client Deck"),
    (PANEL + "Put that in a deck", ["Ridgeway_Client_Deck.pptx"], "Ridgeway Client Deck"),
    (PANEL + "Rents!A1:B2:\n<selection>\nBerlin\t900\n</selection>\n\n<doc_context>{\"sheets\": [\"Rents\"]}</doc_context>"
     "\n\nGo ahead", ["Ridgeway_Client_Deck.pptx"], "Ridgeway Client Deck"),
])
def test_a_file_that_says_what_was_asked_and_more_names_the_chat(named, ask, files, want):
    assert named(ask, files) == want


def test_a_request_beside_the_handed_over_file_still_names_the_chat(named):
    ask = ("This is our price list, compare it with the market\n\nAttached files (in the project folder): prices.xlsx")
    assert named(ask, ["Meeting_Agenda.docx"]) == A.nice_title(ask)


def test_undo_of_a_later_file_keeps_the_name_of_the_file_that_is_still_there(named):
    ask, was = "Make a deck about tea exports", {"title": "Egypt Tea Exports 2026", "auto_title": True}
    assert named(ask, ["Egypt_Tea_Exports_2026.pptx", "chart.csv"], was, reset=True) == "Egypt Tea Exports 2026"


RIDGEWAY = "Ridgeway_Client_Deck.pptx"
ATTACHED = "\n\nAttached files (in the project folder): notes.docx"
NO_SUBJECT = [
    "Make me a powerpoint", "Make me a PowerPoint", "Make me a Power Point", "Turn this into a PowerPoint",
    "Please create a PowerPoint presentation from the attached file" + ATTACHED, "Make slides from the attached file",
    "I attached my data, make a deck", "Put it together for me", "Execute the plan", "Resume the task", "Follow the brief",
    "Follow the instructions in the file", "Use the attached", "As discussed", "Finish what we started", "See attached",
    "Create a professional presentation", "Based on this, prepare the board deck", "Redo it in Arabic", "Perfect, build it",
    "Make a deck for my client", "نفذ المهمة الآن", "حول الملف إلى عرض", "اعمل العرض", "ابدأ العمل", "نعم، تفضل",
    "Make a pitch deck", "Make me an executive presentation", "Build the deck we talked about", "I need a deck by Monday",
    "Prepare a presentation for the board meeting", "اعمل لي عرض من الملف ده", "عايز عرض تقديمي", "كمل الشغل",
    "اعملي بريزنتيشن", "أنشئ عرضًا تقديميًا من الملف المرفق",
]


@pytest.mark.parametrize("ask", NO_SUBJECT)
def test_an_ask_with_no_subject_takes_the_name_of_the_file_it_made(named, ask):
    assert named(ask, [RIDGEWAY]) == "Ridgeway Client Deck"


@pytest.mark.parametrize("ask,files,want", [
    # the kind of thing asked for is the only thing that can name the chat
    ("Build me a website", ["index.html", "privacy_policy.html"], None),
    ("Build me a website", ["home.html", "privacy_policy.html"], None),
    ("Build me a web app", ["index.html", "USER_GUIDE.md"], None),
    ("Build me a web app", ["app.py", "USER_GUIDE.md"], None),
    ("Create a web page", ["index.html", "IMPLEMENTATION_PLAN.md"], None),
    ("اعمل موقع", ["index.html", "privacy_policy.html"], None),
    ("Make me a deck", ["deck.pptx", "speaker_script.docx"], None),
    ("Make me a spreadsheet", ["sheet.xlsx", "change_log.md"], None),
    ("Go ahead", ["index.html", "USER_GUIDE.md"], None),
    ("Build me a website", ["Bakery_Lisbon.html", "style.css"], "Bakery Lisbon"),
    ("Build me a website", ["Rosa_Bakery_Home.html", "Rosa_Bakery_Menu.html"], "Rosa Bakery: home and menu"),
    ("Build a dashboard", ["index.html", "data_dictionary.html"], None),
    ("Make a pitch deck", ["deck.pptx", "speaker_script.docx"], None),
    ("Make a pitch deck", ["Client_Presentation.pptx"], None),                    # says no more than the ask
    ("Make a Tesla deck", ["Market_Outlook_2026.pptx"], None),                    # a name in the ask is its subject
    ("Make an ESG deck", ["Market_Outlook_2026.pptx"], None),
    ("Make a deck about tea", ["Market_Outlook_2026.pptx"], None),
    ("Fix the budget spreadsheet", ["Formula_Audit.xlsx"], None),
    ("Write an executive summary", ["Ridgeway_Plant_Summary.docx", "chart_data.csv"], "Ridgeway Plant Summary"),
    ("Make me a deck", [RIDGEWAY, "speaker_script.docx"], "Ridgeway Client Deck"),
    ("Make me a deck", ["Ridgeway_PdM_Memo.docx"], "Ridgeway PdM Memo"),          # no deck yet: the memo says it best
    ("Make me a one page summary", ["Ridgeway_Plant_Summary.docx"], "Ridgeway Plant Summary"),
])
def test_an_ask_that_names_only_a_kind_of_thing_takes_a_name_of_that_kind(named, ask, files, want):
    assert named(ask, files) == (want or A.nice_title(ask))


@pytest.mark.parametrize("said,want", [
    (["hi", "Compare our rents by city"], 1), (["Hello, can you help me?", "Compare our rents by city"], 1),
    (["Hi! I'm Dana from sales", "how are you?", "Make me a deck"], 2), (["السلام عليكم", "اعمل عرض عن الشاي"], 1),
    (["Go ahead", "Make the font bigger"], 0), (["Make me a deck", "Tea exports"], 0), (["hi", "thanks, hi"], 1),
    (["Can you help me with this?" + ATTACHED, "Make the font bigger"], 0), (["Help me write a letter", "To Rosa"], 0),
    (["hi"], 0),
])
def test_the_message_a_chat_is_named_from_is_the_first_that_is_more_than_a_hello(said, want):
    assert CT.first_request(said) == said[want]
    assert CT.first_request([]) == ""


@pytest.mark.parametrize("line,want", [
    ("Highlight the top rows in green", "Highlight the top rows in green"),              # was "Ghlight the top rows..."
    ("History of tea in Egypt", "History of tea in Egypt"), ("Hi Dana, compare rents", "Compare rents"),
])
def test_only_a_whole_word_is_a_greeting(line, want):
    assert A.nice_title(line) == want


def _turn(files, reply="It is ready."):
    write = "; ".join(f"echo {i} > {f}; sleep 0.02" for i, f in enumerate(files))
    call = {"id": "c1", "type": "function", "function": {"name": "shell", "arguments": json.dumps({"command": write})}}
    return ([{"role": "assistant", "content": "", "tool_calls": [call]}] if files else []) + [
        {"role": "assistant", "content": reply}]


@pytest.mark.parametrize("turns,want", [
    ([("hi", []), ("Build me a simple calculator app", ["index.html", "USER_GUIDE.md"])], "Build me a simple calculator app"),
    ([("hi", []), ("Build me a simple calculator app", ["index.html"])], "Build me a simple calculator app"),
    ([("Hello, can you help me?", []), ("Compare our rents by city", ["raw_data_export.csv"])], "Compare our rents by city"),
    ([("hi", []), ("Make me a PowerPoint", [RIDGEWAY])], "Ridgeway Client Deck"),
    # a later message is about the work under way, not a new name
    ([("Go ahead", [RIDGEWAY]), ("Make the fonts bigger and add a memo", ["Ridgeway_Client_Memo.docx"])],
     "Ridgeway Client: deck and memo"),
    ([("Make me a PowerPoint", [RIDGEWAY])], "Ridgeway Client Deck"),
    ([("Build me a website", ["index.html", "privacy_policy.html"])], "Build me a website"),
])
def test_the_name_the_app_shows_after_each_of_these_chats(chat, monkeypatch, turns, want):  # noqa: F811
    S, proj, made = chat
    v = S.create({"kind": "cowork", "harness": "meshpool-work", "workdir": str(proj), "mode": "bypass"})
    made.append(v["id"])
    s = S.LIVE[v["id"]]
    for ask, files in turns:
        _model(monkeypatch, _turn(files, "Hello! What would you like to make?" if not files else "It is ready."))
        s.send(ask)
        _idle(s)
        assert all((proj / f).is_file() for f in files)
    assert s.view(0)["title"] == want


def _live(chat):  # noqa: F811
    S, proj, made = chat
    v = S.create({"kind": "cowork", "harness": "meshpool-work", "workdir": str(proj), "mode": "bypass"})
    made.append(v["id"])
    return S.LIVE[v["id"]]


def _say(s, monkeypatch, ask, files, reply="It is ready."):
    _model(monkeypatch, _turn(files, reply))
    s.send(ask)
    _idle(s)
    return s.view(0)["title"]


def test_undo_in_a_real_chat_gives_back_the_name_of_what_is_left_and_a_typed_name_stays(chat, monkeypatch):  # noqa: F811
    s = _live(chat)
    assert _say(s, monkeypatch, "Go ahead", ["Alpha_Beta_Deck.pptx"], "Done.") == "Alpha Beta Deck"
    assert _say(s, monkeypatch, "Add a memo", ["Gamma_Delta_Memo.docx"]) == "Gamma Delta Memo"
    s.revert(2)
    assert s.view(0)["title"] == "Alpha Beta Deck"
    s.revert(1)
    assert s.view(0)["title"] == "Go ahead"
    A.write_meta(s.id, title="index", renamed=True)                          # the person typed it: never changed
    assert _say(s, monkeypatch, "Go ahead", ["Alpha_Beta_Deck.pptx"]) == "index"


def test_the_request_after_a_hello_replaces_the_name_the_reply_gave_even_with_no_file(chat, monkeypatch):  # noqa: F811
    s = _live(chat)
    assert _say(s, monkeypatch, "hi", [], "Hi there. I'm meshpool, your assistant for documents.").startswith("I'm meshpool")
    assert _say(s, monkeypatch, "Compare our rents by city", [], "Berlin is the highest.") == "Compare our rents by city"


def test_undo_of_the_only_request_gives_the_hello_its_name_back(named):
    was = {"title": "Build me a simple calculator app", "auto_title": True}
    assert named("hi", [], was, reset=True) == "Hi"


@pytest.mark.parametrize("ask,files,want", [
    ("Build me a simple calculator app", ["index.html", "app.js", "style.css"], "Build me a simple calculator app"),
    ("Build me a simple calculator app", ["index.html", "USER_GUIDE.md"], "Build me a simple calculator app"),
    (LISBON, ["deck.pptx", "memo.docx", "project_tracker.xlsx"], A.nice_title(LISBON)),
    (PANEL + "Go ahead", ["Ridgeway_Client_Deck.pptx"], "Ridgeway Client Deck"),
])
def test_the_name_the_app_shows_after_a_turn_that_made_files(chat, monkeypatch, ask, files, want):  # noqa: F811
    """The whole way: a message, a turn that writes the files, and the name the sidebar and the chat show."""
    S, proj, made = chat
    write = "; ".join(f"echo {i} > {f}" for i, f in enumerate(files))
    _model(monkeypatch, [{"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
        "name": "shell", "arguments": json.dumps({"command": write})}}]},
                         {"role": "assistant", "content": "It is ready."}])
    v = S.create({"kind": "cowork", "harness": "meshpool-work", "workdir": str(proj), "mode": "bypass"})
    made.append(v["id"])
    s = S.LIVE[v["id"]]
    s.send(ask)
    _idle(s)
    # app.js is not checked: agent/tidy.py moves scripts out of the folder after a work chat's turn
    assert all((proj / f).is_file() for f in files if not f.endswith(".js")), [e.get("output") or e.get("text") for e in s.events if e.get("type") in ("tool_end", "error")]
    assert s.view(0)["title"] == want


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
    for s in ("a:\n" * 50000, "<selection>" * 20000, "<doc_context>" * 20000):
        CT.request_text(PANEL + s)
    assert time.time() - t < 2
