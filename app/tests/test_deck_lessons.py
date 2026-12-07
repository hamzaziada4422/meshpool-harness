"""Deck lessons (engines/review/memory): the MD's review and the user's comments become deduplicated lessons in the
user's memory (Memory page, scope "Decks"), read by every writer prompt and every review; a firm folder shares them;
switches turn them off."""
import json

import pytest

from meshpool_harness import assistant as A
from meshpool_harness import memstore as MS
from engines.review import memory as M


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    for k in ("MH_LESSONS_DIR", "MH_MEMORY", "MH_DECK_LESSONS", "MH_LEARN"):
        monkeypatch.delenv(k, raising=False)
    MS._ENSURED.clear()
    MS._CACHE.clear()
    A.save_settings(memory_on=True, instructions_on=True)
    yield tmp_path


class Stub:
    def __init__(self, lessons):
        self.lessons, self.seen = lessons, []

    def chat(self, *, model, messages, **kw):
        self.seen.append(messages)
        return {"choices": [{"message": {"content": json.dumps({"lessons": self.lessons})}}]}


RULE = "Two titles must never contradict each other: 'below peers' on one page, 'in line with peers' on another"


def test_md_review_lessons_land_in_memory_once_and_feed_the_writer():
    reviews = [{"persona": "md", "status": "ok", "issues": [
        {"severity": "blocking", "issue": "Slide 2 says below peers, slide 6 says in line", "fix": "align"}]}]
    got = M.learn("slides", reviews, Stub([RULE]), "m")
    assert got == [RULE]
    rows = MS.facts(scope="harness:decks")
    assert [r["text"] for r in rows] == [RULE] and rows[0]["kind"] == "learned"
    assert rows[0]["category"] == "preferences" and rows[0]["source"]["text"].startswith("MD and partner review")
    assert MS.scope_label("harness:decks") == "Decks"
    again = "Titles must never contradict each other ('below peers' on one page and 'in line with peers' on another)"
    assert M.learn("slides", reviews, Stub([again]), "m") == []              # the same rule in other words: kept once
    assert len(MS.facts(scope="harness:decks")) == 1
    assert RULE in M.load("slides") and RULE in M.lessons_block("slides")


def test_a_user_comment_becomes_a_lesson_and_an_edit_on_the_memory_page_wins(home):
    stub = Stub(["Every chart page states its so-what in the title: 'Revenue' -> 'Revenue doubled in four years'"])
    got = M.learn_from_comment("slides", "these titles are just labels, every title should say the point",
                               stub, "m", deck=str(home / "Board.pptx"))
    assert len(got) == 1 and "USER COMMENT" in stub.seen[0][1]["content"]
    f = MS.facts(scope="harness:decks")[0]
    assert f["source"]["text"].startswith("Your comment on Board.pptx")
    MS.update(f["id"], text="Every chart title states the point, with its number")
    assert M.lessons_block("slides") == "- Every chart title states the point, with its number"
    MS.archive(f["id"])
    assert M.lessons_block("slides") == ""                                   # archived on the page: no longer used
    assert M.learn_from_comment("slides", "short", stub, "m") == []          # too short to hold a rule


def test_a_firm_folder_shares_lessons(tmp_path, monkeypatch):
    firm = tmp_path / "firm"
    monkeypatch.setenv("MH_LESSONS_DIR", str(firm))
    M.record("slides", [RULE], "MD review")
    assert RULE in (firm / "lessons_slides.md").read_text()
    MS._CACHE.clear()
    A.save_settings(memory_on=False)                                         # a colleague with memory off still
    assert RULE in M.load("slides") and RULE in M.lessons_block("slides")    # reads the firm's lessons


def test_switches_turn_lessons_off(monkeypatch):
    monkeypatch.setenv("MH_DECK_LESSONS", "0")
    assert M.record("slides", [RULE], "x") == [] and M.lessons_block("slides") == ""
    monkeypatch.delenv("MH_DECK_LESSONS")
    A.save_settings(memory_on=False)
    M.record("slides", [RULE], "x")
    assert MS.facts(scope="harness:decks") == []                             # memory off: nothing saved there


def test_revising_a_deck_starts_the_lesson_in_the_background(monkeypatch):
    from engines.forge import engine as E
    calls = []
    monkeypatch.setattr(M, "learn_from_comment", lambda *a, **k: calls.append(a))
    t = E._learn_comment("the headlines on slides 2 and 6 contradict each other", object(), "m", "/x/Deck.pptx")
    t.join(5)
    assert [c[0] for c in calls] == ["slides", "analyst"] and calls[0][4] == "/x/Deck.pptx"   # both memories learn
    assert E._learn_comment("ok", object(), "m", "d") is None


def test_the_analyst_has_its_own_seeded_memory_and_scope():
    assert M.SCOPES["analyst"] == "harness:analyst"
    txt = M.load("analyst")
    assert "user's own request" in txt and "full-year" in txt
