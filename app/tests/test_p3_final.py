"""What the phase 3 battery left open (real Work-mode turns on deepseek-v4.1-flash, every deck rendered and looked
at): replies that end on offers, replies that claim what the deck does not show, titles that claim "most" over numbers
that do not carry it, invented units and filler stats, contradictory provenance notes, wide exhibits in narrow
columns, and a chart drawn as the words of its spec. The reply texts below are the battery's own; the decks are
synthetic."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness import config as C  # noqa: E402
from meshpool_harness import replytext as RT  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402

# ---------- 1. replies that end on offers ------------------------------------------------------------------------------
# The endings of real battery replies the old detector let through (offers_instead returned "").
MISSED = [
    # r1 item 7, turn 2
    "Cutting those out of the file directly is a different kind of edit from the rebuild the tools do, one line back "
    "and I'll do it.",
    # r1 item 4
    "When the file tools are back, ask me to \"tidy the Mekko slide\" and I'll pull that legend inside the page, clear "
    "the caption, and re-check it, or if you only want the chart, I'll drop the cover and the estimate slide and hand "
    "you a single-slide version.",
    # r3 item 1, turn 2
    "If that margin bothers you, say so and I will rework that label, rebuilding again on the same request is unlikely "
    "to move it.",
    # r2 item 4
    "Two things I could offer: I can move the totals and player names into a separate legend strip to remove the "
    "overlap, or split the two narrowest regions out of the chart. Say which and I will redo it.",
    # r3 item 4
    "Tell me if you want that line dropped entirely so the slide is fully clean, or a different region grouping.",
    "If you have a source you trust more, send it and I'll re-cut the numbers.",
    # r1 item 6
    "Headshots: I've left them out, since none were supplied. If you send me four photos, I'll drop them in.",
    # r2 item 5
    "Swapping in your real dates, names and owners is a quick change if you want it.",
    # r1 item 2, turn 2
    "It is cosmetic and I'll leave it unless you want it looked at.",
    # the re-run, item 3 turn 2
    "I'd suggest I fix it directly by shortening the title to a single line, or by dropping the subtitle, tell me "
    "which and it's done.",
]


@pytest.mark.parametrize("ending", MISSED)
def test_the_offer_nudge_catches_the_battery_phrasings(ending):
    assert core.offers_instead("Built deck.pptx with one slide.\n\n" + ending), ending


@pytest.mark.parametrize("plain", [
    "Built deck.pptx with one slide. The SOM assumes a 5% share; the sources are on it.",
    "The title states the message, and the numbers sit in a strip along the bottom.",
    "Assumption I made: no unit was given, so the figures are shown as plain numbers.",
    "The slide figures come from your message, so tell the board they are management figures.",
    "Ask the finance team to confirm the FX rate before the meeting.",
])
def test_a_plain_ending_is_not_an_offer(plain):
    assert core.offers_instead(plain) == ""


R2_ITEM4_END = (
    "**On the numbers:** no public source breaks MENA e-commerce into region by player, so these shares are my "
    "estimate. They are indicative for shaping the argument, not audit-grade, tell me if you have internal or "
    "subscription numbers and I will drop them in and rebuild.\n\n"
    "Two things I could offer: I can move the totals and player names into a separate legend strip to remove the "
    "overlap, or split the two narrowest regions out of the chart. Say which and I will redo it.")


def _drop(text):
    return RT.drop_trailing_offer(text, core._OFFER_RX.search)


def test_a_trailing_offer_is_dropped_and_the_finding_before_it_kept():
    kept, dropped = _drop("I built the Mekko slide in mekko.pptx.\n\n" + R2_ITEM4_END)
    assert kept.endswith("They are indicative for shaping the argument, not audit-grade."), kept
    assert "Say which" not in kept and "Two things I could offer" not in kept and "tell me" not in kept
    assert "Say which and I will redo it." in dropped
    # r1 item 4: a subordinate clause is not a finding, the whole sentence goes
    r14 = ("- Still open from before: a small caption line on the Mekko slide and the cover's spacing.\n\n" + MISSED[1])
    kept, dropped = _drop("Where things stand on the deck (3 slides, in your project folder):\n\n" + r14)
    assert kept.endswith("the cover's spacing.") and "When the file tools" not in kept
    # r1 item 1, turn 2: the offer rides on a finding
    kept, _ = _drop("The updated slide is in your folder.\n\nOne thing I left alone: the tag top-right is a neutral "
                    "label I added, say the word if you'd like it changed to a specific quarter or company name.")
    assert kept.endswith("is a neutral label I added.")


@pytest.mark.parametrize("text", [
    # a question the agent needs answered to go on
    "I drafted both versions of the cover.\n\nWhich brand colours should the deck use, yours or the default navy?",
    # code is never touched
    "Run this to rebuild it:\n\n```\nmake deck  # say the word and I'll do it\n```",
    # too little would be left
    "Done. Say the word and I'll add a chart.",
])
def test_what_is_not_dropped(text):
    assert _drop(text) == (text, "")


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    for k, v in {"MESHPOOL_HOME": str(tmp_path / "home"), "MESHPOOL_MCP": str(tmp_path / "none.json"),
                 "MESHPOOL_API_KEY": "k", "MH_LOOK_REVIEW": "0", "MH_GRADER": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_FINISH_CHECK", raising=False)
    C.ensure_home()
    proj = tmp_path / "proj"
    proj.mkdir()
    return proj


def test_a_trailing_offer_ends_the_turn_and_goes_from_the_reply(env, monkeypatch):
    """An offer of more work ends the turn (EDITA_RUN_PLAN 1.4: no nudge to take it up); a statement that only offers
    more work after a finished answer is dropped from what is shown."""
    from tests.test_look_review import Model, agent, text_of, write
    reply = ("I built notes.md with the TAM, SAM and SOM, each with its figure and source.\n\n"
             "Cutting the caption is a different kind of edit, one line back and I'll do it.")
    m = Model(monkeypatch, [write("notes.md", "TAM 10\n"), reply, reply, reply])
    a, ev = agent(env)
    out = a.send("Write notes.md with the TAM, SAM and SOM of SME lending in Egypt")
    nudges = [text_of(m) for m in a.messages if m.get("role") == "user"
              and text_of(m).startswith("[meshpool] Your reply ends by offering")]
    assert nudges == [] and len(m.bodies) == 2
    shown = out if isinstance(out, str) else str(out)
    assert "one line back" not in shown and shown.rstrip().endswith("each with its figure and source."), shown
    last = [m for m in a.messages if m.get("role") == "assistant" and not m.get("tool_calls")][-1]
    assert "one line back" not in text_of(last)


def test_a_plain_answer_keeps_its_offer(env, monkeypatch):
    from tests.test_look_review import Model, agent
    Model(monkeypatch, ["A TAM is the whole market a product could serve, before any limit on reach.\n\n"
                        "Want me to size it for SME lending in Egypt?"])
    a, _ = agent(env)
    out = a.send("What is a TAM?")
    assert "Want me to size it" in (out if isinstance(out, str) else str(out))


def test_the_offer_is_dropped_above_the_looks_checked_line(env):
    """r4 re-run, item 3 turn 2: the look's "Checked:" line sat under the reply, so the offer was not the last
    paragraph and stayed ("... unless you want me to cut the callout text further")."""
    from tests.test_look_review import agent
    a, ev = agent(env)
    a.messages = [{"role": "user", "content": "add a bracket"},
                  {"role": "tool", "tool_call_id": "c1", "content": "saved"}]
    reply = ("The bracket is on revenue-bridge.pptx.\n\nOne thing I could not clear: the layout check flags the "
             "callouts. In the rendered slide they read as separate blocks, so I could not find a real overlap to "
             "fix; the wording stays as it is unless you want me to cut the callout text further.")
    a.messages.append({"role": "assistant", "content": reply})
    line = "**Checked:** the slide, rendered."
    a.last_look = {"turn": 1, "line": line}
    out = a._without_trailing_offer(reply + "\n\n" + line, {"msg0": 0})
    assert out.endswith(line) and "unless you want" not in out and "a real overlap to fix." in out, out
    assert "unless you want" not in a.messages[-1]["content"]


def test_the_rerun_endings():
    """The re-run (r6, item 1): turn 2's whole reply was "I'll have the slides engine rebuild the slide, no gray
    anywhere, and a stronger funnel." with no call; turn 1 ended "I can clean that single character if you want";
    and "`deck.pptx` — one slide" was shown as "`deck.pptx`one slide"."""
    assert core._announces_action("I'll have the slides engine rebuild the slide, no gray anywhere, and a stronger "
                                  "funnel.")
    assert core.offers_instead("One cosmetic item remains. I can clean that single character if you want.")
    assert RT.dashless("**File:** `Egypt.pptx` — one slide, in your folder.") == \
        "**File:** `Egypt.pptx`, one slide, in your folder."
    assert RT.dashless("— a line") == "a line"
