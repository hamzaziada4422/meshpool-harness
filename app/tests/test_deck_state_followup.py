"""B7: in a chat with a finished deck, the words of a follow-up do not decide what the model can do.

office_intent.deck_followup() matches a list of English verbs and nouns. "Less text", "I hate the colours", "add my
logo", "the second slide is empty", "translate the deck to Arabic", "now give me speaker notes", "export it as a PDF",
"turn this into a one pager", and every Arabic message, matched nothing: the model was not told which deck the chat
has, and in a Work chat opened again (the engine tools are remembered only while the app runs) it was not even offered
a deck tool. A message that did match was told to call revise_slides, also when it asked for a PDF or for notes.

Now the model gets the deck's state (its file, its slides by number and title) and the deck tools, and chooses. The
model is a script here: what is checked is what it is sent. No network, no paid model."""
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.office_intent import SEP  # noqa: E402
from tests.test_look_review import Model, agent, text_of  # noqa: E402
from tests.test_phase2_routes import ASK, FACTS, OfficeMCP, Writer, offline  # noqa: E402,F401

TITLES = ["Kenyan tea exports to 2030", "Exports grew 8% a year since 2019", "Freight takes a third of the price",
          "Three buyers to sign by June"]
# the asks of the brief, and others people make
ENGLISH = ["less text", "I hate the colours", "add my logo", "the second slide is empty", "translate the deck to Arabic",
           "now give me speaker notes", "export it as a PDF", "turn this into a one pager", "shorter please",
           "use our template", "delete the last slide", "split slide 3 in two", "is slide 4 right? it looks empty",
           "undo that"]
ARABIC = ["نص أقل", "لا تعجبني الألوان", "أضف شعارنا", "الشريحة الثانية فارغة", "ترجم العرض إلى الإنجليزية",
          "أعطني ملاحظات المتحدث", "صدّره بصيغة PDF", "حوّله إلى صفحة واحدة"]
DECK_TOOLS = {"revise_slides", "add_slides", "edit_office_file", "convert_document"}


def make_deck(path, titles=TITLES):
    prs = Presentation()
    for t in titles:
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = t
    prs.save(str(path))
    return path


@pytest.fixture()
def proj(tmp_path, monkeypatch):
    for k, v in {"MESHPOOL_HOME": str(tmp_path / "home"), "MESHPOOL_MCP": str(tmp_path / "none.json"),
                 "MESHPOOL_API_KEY": "k", "MH_LOOK_REVIEW": "0", "MH_GRADER": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    p = tmp_path / "proj"
    p.mkdir()
    return p


def sent(monkeypatch, proj, ask, route="reopened", deck=True):
    """(hidden part of the message, office tools offered, what the chat shows, the agent) on the model's first call.
    reopened: a new Agent on a chat whose deck was built before the app was closed. same: the engine tools are on."""
    m = Model(monkeypatch, ["Done."] * 4)
    a, events = agent(proj)
    a.mcp = OfficeMCP(proj, "chat")
    a.chat_mode = route == "chat_mode"
    if route == "same":
        a.office_engines = a.office_on = True
    a.chat_deck = str(make_deck(proj / "Tea.pptx")) if deck else ""
    a.send(ask)
    users = [text_of(x) for x in m.bodies[0]["messages"] if x.get("role") == "user"]
    users = [u for u in users if ask in u]
    assert users, "the user's message reached the model"
    names = {t["function"]["name"].rsplit("__", 1)[-1] for t in m.bodies[0].get("tools") or []}
    shown = [e["text"] for e in events if e.get("type") == "user"]
    return SEP.join(users[-1].split(SEP)[1:]), names, shown, a


# ---------- the model gets the deck and the tools ---------------------------------------------------------------------
@pytest.mark.parametrize("route", ["reopened", "chat_mode"])
@pytest.mark.parametrize("ask", ENGLISH + ARABIC)
def test_a_follow_up_is_offered_the_deck_tools(proj, monkeypatch, ask, route):
    _, names, _, _ = sent(monkeypatch, proj, ask, route)
    assert DECK_TOOLS <= names, f"{ask!r}: only {sorted(names)}"


@pytest.mark.parametrize("route", ["reopened", "same"])
@pytest.mark.parametrize("ask", ENGLISH + ARABIC)
def test_a_follow_up_comes_with_the_decks_state(proj, monkeypatch, ask, route):
    hidden, _, shown, _ = sent(monkeypatch, proj, ask, route)
    assert "Tea.pptx" in hidden, f"{ask!r}: the model is not told which deck the chat has"
    missing = [t for t in TITLES if t not in hidden]
    assert not missing, f"{ask!r}: 'the second slide' means nothing without the slides; missing {missing}"
    assert shown == [ask], "the note is for the model only"


def test_the_state_is_the_deck_as_it_is_now(proj, monkeypatch):
    """The person (or a revision) changed the file since it was built: its slides are read when the message is sent."""
    hidden, _, _, a = sent(monkeypatch, proj, "less text")
    make_deck(proj / "Tea.pptx", TITLES[:1] + ["Growers earn 12% more"])
    m = Model(monkeypatch, ["Done."])
    a.send("shorter please")
    last = [text_of(x) for x in m.bodies[0]["messages"] if x.get("role") == "user"][-1]
    assert "Growers earn 12% more" in last and TITLES[3] not in last


@pytest.mark.parametrize("ask,tool", [("make it a PDF", "convert_document"), ("export it as a PDF", "convert_document"),
                                      ("can you add speaker notes to the deck", "edit_office_file"),
                                      ("now give me speaker notes", "edit_office_file")])
def test_the_note_does_not_choose_the_wrong_tool(proj, monkeypatch, ask, tool):
    """"Make it a PDF" matched the words, so the note ordered a rebuild of the slides and forbade the notes tool."""
    hidden, _, _, _ = sent(monkeypatch, proj, ask, "same")
    assert tool in hidden, f"{ask!r}: the note does not name {tool}: {hidden[-500:]!r}"
    assert "only a plain typo fix may use edit_office_file" not in hidden


# ---------- outside agents ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ask", ["less text", "translate the deck to Arabic", "export it as a PDF", "الشريحة الثانية فارغة"])
def test_outside_agents_get_the_state_and_the_tools(tmp_path, monkeypatch, ask):
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.ui import agent_api as A
    s = A.Session.__new__(A.Session)
    s.id, s.workdir, s.lock = "20261223-130000-acp", str(tmp_path), threading.RLock()
    s.harness, s.agent, ready = {"type": "acp", "id": "codex"}, type("Ag", (), {})(), []
    s._office_ready = lambda edit_only=False: ready.append(edit_only)
    deck = make_deck(tmp_path / "Tea.pptx")
    monkeypatch.setattr(OJ, "chat_deck", lambda scope: str(deck))
    note = s._deck_followup(ask)
    assert "Tea.pptx" in note and TITLES[1] in note and "revise_slides" in note, f"{ask!r}: {note!r}"
    assert ready, "the office tools are on for this message"


# ---------- a whole app chat -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ask", ["less text", "export it as a PDF", "صدّره بصيغة PDF", "turn this into a one pager"])
def test_an_app_chat_opened_again_gets_the_state(proj, monkeypatch, ask):
    """The app's own session, on a chat whose job folder says which deck was delivered. "Export it as a PDF" was sent
    on Codex's one-tool request, with no word of the deck. Off that request, a new PDF's own note (capabilities.note,
    "write this file yourself (reportlab)") must not come in its place."""
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.ui import agent_api as A
    deck = make_deck(proj / "Tea.pptx")
    s = A.Session(workdir=str(proj), mode="auto", harness="meshpool-work", kind="cowork", no_mcp=True)
    job = OJ.scratch_root(s.id) / "20261223-120000-slides-aaaa1111"
    job.mkdir(parents=True)
    (job / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
    assert OJ.chat_deck(s.id) == str(deck)
    m = Model(monkeypatch, ["Done."] * 6)
    s.send(ask)
    end = time.time() + 30
    while time.time() < end and not (s.state == "idle" and any(e.get("type") == "turn_end" for e in s.events)):
        time.sleep(0.02)
    assert m.bodies, "the message reached the model"
    said = "\n".join(text_of(x) for x in m.bodies[0]["messages"] if x.get("role") == "user")
    assert TITLES[1] in said, f"{ask!r}: the model is not told about the deck: {said[:600]!r}"
    assert "reportlab" not in said, "a PDF of the deck is an export of it, not a new file written by hand"


# ---------- meshpool run: no model picks the tool, so the engine must not build another deck over the one named ---------
@pytest.mark.parametrize("ask", ["The second slide of {d} is empty", "احذف النص الزائد في {d}"])
def test_meshpool_run_does_not_build_a_new_deck_over_the_named_one(tmp_path, offline, monkeypatch, ask):  # noqa: F811
    """`meshpool run "less text in deck.pptx"`: the words were not on the list, so a new deck was briefed and
    saved over the person's deck."""
    from engines.forge.engine import solve
    out = tmp_path / "mh_out"
    out.mkdir()
    w = Writer()
    deck = Path(solve(ASK + FACTS, workdir=str(out), task_id="t1", client=w, files=[])["artifacts"][0])
    monkeypatch.setenv("MH_CHECKPOINT_ROOT", str(out))
    got = solve(ask.format(d=deck.name), workdir=str(out), task_id="t2", client=w, files=[str(deck)])
    assert "Built " not in got["answer"], got["answer"][:300]
    assert len(Presentation(str(deck)).slides) == 1, "the person's one slide deck is still that deck"


# ---------- which slide -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ask,want", [
    ("the second slide is empty", [2]), ("the last slide is too busy", [4]), ("slide two is empty", [2]),
    ("الشريحة الثانية فارغة", [2]), ("غيّر عنوان الشريحة 3", [3]), ("غيّر عنوان الشريحة ٣", [3])])
def test_one_slide_named_in_words_is_that_slide(ask, want):
    """The engine reads the slide from the request when no number is passed. "The second slide" was every slide."""
    from engines.forge.engine import revise_slides_asked
    slides = [{"archetype": "cover", "title": "Pricing"}, {"archetype": "bar", "title": "Exports"},
              {"archetype": "table", "title": "Freight"}, {"archetype": "closing", "title": "Buyers"}]
    assert revise_slides_asked(ask, 4, slides) == want


# ---------- what must stay as it is (these pass before the fix) ----------------------------------------------------------
@pytest.mark.parametrize("ask", ["thanks!", "شكرا", "What is a TAM?", "fix the bug in export.py",
                                 "Make a 10-slide deck on pricing for the board"])
def test_other_messages_are_not_called_a_change_to_the_deck(proj, monkeypatch, ask):
    hidden, _, _, _ = sent(monkeypatch, proj, ask, "same")
    assert "This message asks to change" not in hidden


def test_no_deck_no_state(proj, monkeypatch):
    hidden, _, _, _ = sent(monkeypatch, proj, "less text", deck=False)
    assert "revise_slides" not in hidden and "Tea.pptx" not in hidden


def test_a_chart_of_other_data_is_still_drawn_in_a_chat_with_a_deck(proj, monkeypatch):
    """The state is information. It must not turn on the refusals meant for a change to the deck."""
    if os.environ.get("MH_SLIDE_GUARD") == "0":
        pytest.skip("the guard is off")
    _, _, _, a = sent(monkeypatch, proj, "plot sales.csv by month", "same")
    a._asked_text = "plot sales.csv by month"
    cmd = "python3 -c \"import matplotlib.pyplot as plt; plt.plot([1,2]); plt.savefig('sales.png')\""
    assert a._slide_by_hand(cmd) == ""


# ---------- a deck no engine drew (owner, 26 Dec 2026: work as Claude Cowork does) --------------------------------------
def _own(monkeypatch, proj, ask, touched=()):
    m = Model(monkeypatch, ["Done."] * 4)
    a, _ = agent(proj)
    a.mcp = OfficeMCP(proj, "chat")
    monkeypatch.setattr(a, "_chat_touched", lambda: {str(p) for p in touched})
    a.send(ask)
    said = [text_of(x) for x in m.bodies[0]["messages"] if x.get("role") == "user"][-1]
    return said, {t["function"]["name"].rsplit("__", 1)[-1] for t in m.bodies[0].get("tools") or []}


def test_their_own_deck_is_changed_in_place_and_never_redrawn(proj, monkeypatch):
    """A monthly pack came back in the engine's look: the note told the model to redraw its slides."""
    make_deck(proj / "Pack Sep.pptx")
    said, names = _own(monkeypatch, proj, "october please, same as last time\n\nAttached files (in the project folder): Pack Sep.pptx")
    assert TITLES[1] in said and "copy the file under its new name" in said and "revise_slides" not in said
    assert "edit_office_file" in names and not {"revise_slides", "add_slides", "make_deck"} & names


def test_a_follow_up_is_about_the_deck_the_chat_just_made(proj, monkeypatch):
    """"Now 5 slides" came with the pages of the old pack they had sent, not of the new one."""
    old, new = make_deck(proj / "Pack Sep.pptx"), make_deck(proj / "Pack Oct.pptx", ["October: costs rose", "Cash"])
    os.utime(old, (1, 1))
    said, names = _own(monkeypatch, proj, "chairman now says 5 slides", [new])
    assert "Pack Oct.pptx" in said and "October: costs rose" in said and "revise_slides" not in said and "edit_office_file" in names
    os.utime(new, (2, 2))                                    # they send another deck after that: it is about that one
    os.utime(old, (3, 3))
    said, _ = _own(monkeypatch, proj, "same for this\n\nAttached files (in the project folder): Pack Sep.pptx", [new])
    assert "Pack Sep.pptx\", " in said
