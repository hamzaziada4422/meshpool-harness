"""Phase 2, items 1 and 3 (release report, Nov 2026): every route that can get a slide or deck request reaches the deck
engine, and a follow-up on that deck ("fix the funnel", "no gray text", "the numbers don't add up") is rebuilt by the
engine, never patched shape by shape.

The old chat: "Make a slide that shows the TAM, SAM, and SOM ..." was drawn as a PNG with PIL, and each follow-up
moved and recoloured shapes by hand until the slide broke. Now:
- Chat and Work (meshpool's own agent, lean or not), goal turns: a slide request offers make_deck, a command that
  draws the slide as a picture is not run, make_deck builds the .pptx and no .png is delivered;
- the office direct route (Codex 0.171's request, core.office_c171_for) keeps a deck follow-up on the Work route,
  with the engine tools and a note to use revise_slides;
- outside agents (ACP: Codex, Hermes; Pi): the office server's edit tools include revise_slides, the follow-up note
  goes with the message, and Pi gets the deck tools declared up front for a slide request;
- `meshpool run` / `meshpool work` route a slide request to the slides engine, and a revise request to revise_deck;
- a scripted two-turn chat: make_deck, then "I don't want any gray text ever, and make the funnel look better":
  the shape edit is refused, revise_slides rebuilds the slide with the engine in the same layout family (a writer
  that changes the archetype is asked again), the chat's no-gray rule holds and the deck is saved in place.

No network and no paid model: the model and the engine's writer are scripts, the engine runs in this process."""
import copy
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import config as C  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402

PN = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
ASK = "Make a slide that shows the TAM, SAM, and SOM, like a final slide of the market for SME lending in Egypt"
FOLLOW = "I don't want any gray text ever, and make the funnel look better"
FACTS = ("\n\nFacts\n- F1: All SME credit demand in Egypt is $120bn in 2025\n- F2: Formal SMEs with a payments history "
         "hold $40bn of it\n- F3: A digital lender can win $6bn by 2028\n")
SLIDE = {"node": "1", "title": "A digital lender can reach $6bn of a $120bn SME credit market by 2028",
         "archetype": "market_sizing", "unit": "$bn", "highlight": 2,
         "tiers": [{"label": "TAM", "name": "Total addressable market", "value": 120,
                    "basis": "All SME credit demand in Egypt, 2025", "prov": ["F1"]},
                   {"label": "SAM", "name": "Serviceable available market", "value": 40,
                    "basis": "Formal SMEs with a payments history", "prov": ["F2"]},
                   {"label": "SOM", "name": "Serviceable obtainable market", "value": 6,
                    "basis": "What a digital lender can win by 2028", "prov": ["F3"]}],
         "takeaway": {"text": "The reachable market is 15% of what can be served", "prov": ["F3"]},
         "source": {"text": "Company market model 2025", "prov": ["F1"]}}


class Writer:
    """The engine's model, scripted: the storyline, the slide, and a revision that first tries another archetype (a
    funnel) and keeps market_sizing when told to."""

    def __init__(self):
        self.revisions = []

    def chat(self, *, model, messages, **kw):
        sys_, user = messages[0]["content"], messages[-1]["content"]
        if "engagement manager" in sys_:
            body = {"governing_thought": SLIDE["title"], "structure": "SCR",
                    "slides": [{"node": "1", "title": SLIDE["title"], "archetype": "market_sizing",
                                "evidence": ["F1", "F2", "F3"]}]}
        elif "ONE consulting slide" in sys_:
            body = copy.deepcopy(SLIDE)
        elif "Revise this one consulting slide" in sys_:
            self.revisions.append({"strict": "Do NOT change the archetype" in sys_, "ask": user.split("\n\n")[0]})
            s = json.loads(user.split("Slide:\n", 1)[1].split("\n\nFacts", 1)[0])
            if not self.revisions[-1]["strict"]:
                body = {"node": "1", "title": s["title"], "archetype": "funnel",
                        "stages": [{"label": t["label"], "value": f"${t['value']}bn", "text": t["basis"]}
                                   for t in s["tiers"]]}
            else:
                body = copy.deepcopy(s)
                body["tiers"][2]["basis"] = "Share a digital lender can win with today's team by 2028"
        else:
            body = {"edits": []}
        return {"choices": [{"message": {"content": json.dumps(body)}, "finish_reason": "stop"}]}


@pytest.fixture()
def offline(monkeypatch, tmp_path):
    """The slides engine with no reviewers, no research, no clarity read and no LibreOffice render."""
    from engines.forge import build as B
    from engines.forge import common as CM
    monkeypatch.setattr(B, "_review_on", lambda client, rules: False)
    for k, v in {"MH_PERSONAS": "0", "MH_DOSSIER": "0", "MH_CLARITY": "0", "MH_ASK_AUTO": "1",
                 "MH_LIBRARY_PICK": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(CM, "find_soffice", lambda *a, **k: None)
    rules = copy.deepcopy(CM.load_rules())
    rules["repair"]["max_rounds"] = 1
    monkeypatch.setattr(B, "load_rules", lambda *a, **k: rules)
    return B


def _arch(path) -> str:
    return Presentation(str(path)).slides[0]._element.find(f"{PN}cSld").get("name")


# ---------- the engine: a follow-up rebuilds the slide from the deck's own plan ------------------------------------------
def test_revise_deck_rebuilds_in_the_same_layout_family_with_the_rule(tmp_path, offline, monkeypatch):
    from engines.forge import requested as RQ
    from engines.forge.engine import solve
    proj, jobs = tmp_path / "proj", tmp_path / "chat" / "office-jobs"
    proj.mkdir()
    first = jobs / "20261130-100000-slides-aaaa1111"
    first.mkdir(parents=True)
    w = Writer()
    res = solve(ASK + FACTS, workdir=str(first), task_id="t1", client=w, files=[])
    built = Path(res["artifacts"][0])
    assert "arch:market_sizing" in _arch(built) and len(Presentation(str(built)).slides) == 1
    deck = proj / "egypt_sme_lending.pptx"
    shutil.copy2(built, deck)
    (first / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
    before = deck.read_bytes()
    second = jobs / "20261130-100500-slides-bbbb2222"
    second.mkdir()
    monkeypatch.setenv("MH_CHECKPOINT_ROOT", str(proj))
    req = f"[revise deck: {deck}] [slides: ] {FOLLOW}\nStyle rule from the user: no gray text anywhere."
    got = solve(req, workdir=str(second), task_id="t2", client=w, files=[str(deck)])
    assert got["ok"] and got["artifacts"] == [str(deck)], got
    assert sorted(p.name for p in proj.iterdir()) == [deck.name], "saved in place, no copy beside it"
    assert deck.read_bytes() != before
    assert "arch:market_sizing" in _arch(deck), "the layout family stays"
    assert [r["strict"] for r in w.revisions] == [False, True], "a writer that changed the archetype is asked again"
    assert "gray" in w.revisions[0]["ask"] and "funnel" in w.revisions[0]["ask"]
    assert RQ.gray_text(str(deck)) == [], "the chat's no-gray rule holds on the rebuilt slide"
    text = " ".join(sh.text_frame.text for sh in Presentation(str(deck)).slides[0].shapes if sh.has_text_frame)
    assert "today's team" in text, "the revision is in the deck"
    assert got["answer"].startswith("Rebuilt slide 1 of egypt_sme_lending.pptx") and "market_sizing" in got["answer"]
    assert (second / "slides.json").is_file() and (second / "storyline.json").is_file(), "the next follow-up's plan"


def _draft_deck(tmp_path, w):
    """A deck the engine built and marked as a draft (it failed a hard check), as the chat holds it."""
    from engines.forge.engine import solve
    proj, jobs = tmp_path / "proj", tmp_path / "chat" / "office-jobs"
    proj.mkdir()
    first = jobs / "20261130-100000-slides-aaaa1111"
    first.mkdir(parents=True)
    built = Path(solve(ASK + FACTS, workdir=str(first), task_id="t1", client=w, files=[])["artifacts"][0])
    deck = proj / "egypt_sme_lending (DRAFT, failed checks).pptx"
    shutil.copy2(built, deck)
    (first / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
    second = jobs / "20261130-100500-slides-bbbb2222"
    second.mkdir()
    return proj, deck, second


def test_a_revised_draft_that_passes_takes_the_decks_own_name_back(tmp_path, offline, monkeypatch):
    """0.0.36 gate: the revision of a draft was saved over 'deck (DRAFT, failed checks).pptx' and reported as done,
    so a deck that now passed was still handed over under the draft's name."""
    from engines.forge.engine import solve
    w = Writer()
    proj, deck, second = _draft_deck(tmp_path, w)
    monkeypatch.setenv("MH_CHECKPOINT_ROOT", str(proj))
    got = solve(f"[revise deck: {deck}] [slides: ] {FOLLOW}", workdir=str(second), task_id="t2", client=w,
                files=[str(deck)])
    assert got["ok"] and got["artifacts"] == [str(proj / "egypt_sme_lending.pptx")], got
    assert sorted(p.name for p in proj.iterdir()) == ["egypt_sme_lending.pptx"], "the draft became the deck"
    assert "in place of the draft" in got["answer"] and not got["answer"].startswith("NOT READY")


def test_a_revised_draft_that_still_fails_stays_a_draft_and_says_so_first(tmp_path, offline, monkeypatch):
    from engines.forge import engine as E
    w = Writer()
    proj, deck, second = _draft_deck(tmp_path, w)
    monkeypatch.setenv("MH_CHECKPOINT_ROOT", str(proj))
    monkeypatch.setattr(E, "qa_after", lambda path, kept: [{"rule": "P14", "slide": 1, "message": "x"}])
    got = E.solve(f"[revise deck: {deck}] [slides: ] {FOLLOW}", workdir=str(second), task_id="t2", client=w,
                  files=[str(deck)])
    assert not got["ok"] and got["artifacts"] == [str(deck)], got
    assert sorted(p.name for p in proj.iterdir()) == [deck.name]
    assert got["answer"].startswith("NOT READY TO SEND: the revised deck still fails")


def test_a_deck_the_engine_did_not_build_is_not_patched(tmp_path, offline):
    from engines.forge.engine import solve
    proj = tmp_path / "proj"
    proj.mkdir()
    deck = proj / "theirs.pptx"
    Presentation().save(str(deck))
    job = tmp_path / "chat" / "office-jobs" / "20261130-100000-slides-cccc3333"
    job.mkdir(parents=True)
    got = solve(f"[revise deck: {deck}] fix the funnel", workdir=str(job), task_id="t", client=Writer(),
                files=[str(deck)])
    assert not got["ok"] and "add_slides" in got["answer"] and "not built by meshpool's slides engine" in got["answer"]


def test_which_slides_a_follow_up_is_about():
    from engines.forge.engine import revise_slides_asked
    deck = [{"archetype": "cover", "title": "Pricing"}, {"archetype": "funnel", "title": "Leads become customers"},
            {"archetype": "bar_takeaway", "title": "Revenue grew"}]
    assert revise_slides_asked("fix the funnel", 3, deck) == [2]
    assert revise_slides_asked("make slide 3 cleaner", 3, deck) == [3]
    assert revise_slides_asked("no gray text anywhere", 3, deck) == [1, 2, 3]
    assert revise_slides_asked("whatever", 3, deck, "2, 3") == [2, 3]
    assert revise_slides_asked("fix it", 1, deck[:1]) == [1]


# ---------- the follow-up is recognised -------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [FOLLOW, "fix the funnel", "the numbers don't add up", "make it look like think-cell",
                                  "There's still a lot of overlapping text. The arrows don't make sense."])
def test_follow_ups_on_a_built_deck(text):
    from meshpool_harness.office_intent import deck_followup
    assert deck_followup(text, "/p/deck.pptx")
    assert not deck_followup(text, ""), "no deck in the chat: not a revision"


@pytest.mark.parametrize("text", ["Make a 10-slide deck on pricing for the board", "What is a TAM?", "thanks!",
                                  "fix the bug in export.py"])
def test_other_messages_are_not_revisions(text):
    from meshpool_harness.office_intent import deck_followup
    assert not deck_followup(text, "/p/deck.pptx")


# ---------- meshpool's own agent: Chat, Work, goal turns --------------------------------------------------------------
class OfficeMCP:
    """The office server's tools, in this process: each call runs office_mcp_server's own function for this chat."""

    def __init__(self, proj, chat):
        from meshpool_harness.agent import office_mcp_server as OS
        self.proj, self.chat, self.tools, self.calls, self.last_images = proj, chat, OS.tools(), [], []

    def schemas(self):
        keep = ("make_deck", "add_slides", "revise_slides", "edit_office_file", "convert_document", "check_deck")
        return [{"type": "function", "function": {"name": f"mcp__meshpool_office__{k}", "description": t.description,
                                                  "parameters": t.schema}} for k, t in self.tools.items() if k in keep]

    def has(self, name):
        return name.startswith("mcp__meshpool_office__") and name.rsplit("__", 1)[-1] in self.tools

    def coerce(self, name, args):
        return args

    def annotations(self, name):
        return {}

    def builtin_tool_names(self, mod):
        return set()

    def call(self, name, args):
        from meshpool_harness.agent.mcp_stdio import ToolFailed
        self.calls.append((name.rsplit("__", 1)[-1], dict(args)))
        try:
            return self.tools[name.rsplit("__", 1)[-1]].fn(**args, _project=str(self.proj), _chat=self.chat), False
        except ToolFailed as e:
            return str(e), True


@pytest.fixture()
def chat(tmp_path, monkeypatch, offline):
    """A chat whose office jobs run the slides engine in this process (scripted writer)."""
    from meshpool_harness.agent import office_jobs as OJ
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    for k, v in {"MESHPOOL_HOME": str(tmp_path / "home"), "MESHPOOL_MCP": str(tmp_path / "none.json"),
                 "MESHPOOL_API_KEY": "k", "MH_LOOK_REVIEW": "0", "MH_GRADER": "0", "OFFICE_WAIT_S": "60"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_SLIDE_GUARD", raising=False)
    from meshpool_harness.agent import office_mcp_server as OMS
    for k in ("WAIT", "JOB_WAIT"):                      # the scripted model never asks again; a busy computer is slow
        monkeypatch.setattr(OMS, k, 300.0)
    C.ensure_home()
    proj = tmp_path / "proj"
    proj.mkdir()
    writer = Writer()

    def run(jid, timeout=None, should_stop=None, env_extra=None):
        from engines.forge.engine import solve
        j = OJ.JOBS[jid]
        cmd = j["cmd"]
        files = cmd[cmd.index("--files") + 1:] if "--files" in cmd else []
        old = os.environ.get("MH_CHECKPOINT_ROOT")
        os.environ["MH_CHECKPOINT_ROOT"] = str(j["root"])
        try:
            r = solve(j["request"], workdir=str(j["out"]), task_id=jid, client=writer, files=files)
            j["result"] = {"ok": r["ok"], "steps": [dict(r, engine="slides")]}
        except Exception as e:  # noqa: BLE001
            j["result"], j["stderr"] = {}, f"{type(e).__name__}: {e}"
        finally:
            if old is None:
                os.environ.pop("MH_CHECKPOINT_ROOT", None)
            else:
                os.environ["MH_CHECKPOINT_ROOT"] = old
            j["finishing"] = True
            OJ.deliver(jid)
            j["done"] = time.time()
            j["event"].set()
    monkeypatch.setattr(OJ, "run", run)
    monkeypatch.setattr(OJ, "_qa", lambda j: "")
    OJ.JOBS.clear()                                   # a build of another test is never this chat's build
    return {"proj": proj, "writer": writer, "chat": "20261130-120000-" + tmp_path.name[-20:], "OJ": OJ}


def _script(monkeypatch, replies):
    from tests.test_look_review import Model
    return Model(monkeypatch, replies)


def _call(name, args, cid):
    from tests.test_look_review import call
    return call(name, args, cid)


def _shell(cmd, cid):
    def pick(names):
        if "exec_command" in names:
            return _call("exec_command", {"cmd": cmd}, cid)
        if "bash" in names:
            return _call("bash", {"command": cmd}, cid)
        return _call("shell", {"command": ["bash", "-lc", cmd]}, cid)
    return pick


PNG = ("python3 - <<'EOF'\nfrom PIL import Image, ImageDraw\nim = Image.new('RGB', (800, 450), 'white')\n"
       "ImageDraw.Draw(im).text((40, 40), 'TAM USD 10.8 bn', fill=(107, 114, 128))\nim.save('tam_sam_som.png')\nEOF")
SHAPES = ("python3 - <<'EOF'\nfrom pptx import Presentation\np = Presentation('egypt_sme_lending.pptx')\n"
          "for sh in p.slides[0].shapes:\n    sh.left = sh.left + 10000\np.save('egypt_sme_lending.pptx')\nEOF")


def _texts(a, role):
    from tests.test_look_review import text_of
    return [text_of(m) for m in a.messages if m.get("role") == role]


DECK = """cd "$TMPDIR" && cat > one.py <<'EOF'
from deck import Deck
d = Deck()
p = d.page("SME lending in Egypt is a 4.2 billion market", source="Company data")
p.table(p.body, [["Market", "USD billion"], ["TAM", "30.0"], ["SAM", "11.5"], ["SOM", "4.2"]])
d.save("%s")
EOF
python3 one.py"""


@pytest.mark.parametrize("route", ["work_lean", "chat_mode", "work_full", "goal"])
def test_a_slide_request_is_written_by_the_model_on_every_route_of_the_own_agent(chat, monkeypatch, route):
    """Until 26 Dec 2026 each route sent a new slide to the engine and refused a script. The owner ended that (work as Claude
    Cowork does): the model writes the .pptx with the page parts. A slide drawn as a picture is still not a slide."""
    from pptx import Presentation

    from tests.test_look_review import agent
    if route == "work_full":
        monkeypatch.setenv("MH_LEAN_WORK", "0")
    f = chat["proj"] / "egypt_sme_lending.pptx"
    m = _script(monkeypatch, [_shell(PNG, "p1"), _shell(DECK % f, "d1"),
                              "Built egypt_sme_lending.pptx: one slide with the TAM, SAM and SOM."])
    a, _ = agent(chat["proj"])
    a.mcp = OfficeMCP(chat["proj"], chat["chat"])
    a.chat_mode = route == "chat_mode"
    a.goal_active = route == "goal"
    a.send(ASK)
    names = {t["function"]["name"] for t in m.bodies[0].get("tools") or []}
    assert "mcp__meshpool_office__edit_office_file" in names, sorted(names)
    out = _texts(a, "tool")
    assert out[0].startswith("Not run: a slide is a"), out[0][:200]
    assert not list(chat["proj"].glob("*.png")), "no picture is delivered for a slide"
    assert f.is_file() and len(Presentation(str(f)).slides) == 1, out


def test_an_image_asked_for_may_be_drawn(chat, monkeypatch):
    from tests.test_look_review import agent
    _script(monkeypatch, [_shell(PNG, "p1"), "Here is the picture."])
    a, _ = agent(chat["proj"])
    a.send(ASK + ", as a PNG image")
    assert not _texts(a, "tool")[0].startswith("Not run"), "a picture the user asked for is not refused"


def test_two_turn_chat_revises_through_the_engine(chat, monkeypatch):
    """Turn 1 builds the slide; turn 2, the user's follow-up: the note names revise_slides, a python-pptx edit of the
    shapes is not refused, revise_slides rebuilds the slide with the engine and saves the deck in place."""
    from meshpool_harness import chat_rules as CR
    from engines.forge import requested as RQ
    from tests.test_look_review import agent
    proj = chat["proj"]
    m = _script(monkeypatch, [
        _call("mcp__meshpool_office__make_deck", {"request": ASK + FACTS, "slides": 1, "brief_ok": True,
                                                  "save_as": "egypt_sme_lending.pptx"}, "d1"),
        "Built egypt_sme_lending.pptx: one slide with the TAM, SAM and SOM.",
        _shell(SHAPES, "s1"),
        _call("mcp__meshpool_office__revise_slides", {"deck": "egypt_sme_lending.pptx", "request": FOLLOW}, "r1"),
        "I rebuilt the slide with no gray text and a cleaner sizing diagram."])
    a, _ = agent(proj)
    a.mcp = OfficeMCP(proj, chat["chat"])
    a.send(ASK)
    deck = proj / "egypt_sme_lending.pptx"
    assert deck.is_file() and chat["OJ"].chat_deck(chat["chat"]) == str(deck)
    before = deck.read_bytes()
    d = C.runs_dir() / "sessions" / chat["chat"]           # the session keeps the chat's rule (agent_api does this)
    d.mkdir(parents=True, exist_ok=True)
    CR.remember(chat["chat"], FOLLOW, lambda cid, **kw: (d / "meta.json").write_text(json.dumps(kw)))
    a.chat_deck = chat["OJ"].chat_deck(chat["chat"])
    assert a.office_c171_for(FOLLOW) is False, "the follow-up does not go to Codex's hand-edit request"
    a.send(FOLLOW)
    users = _texts(a, "user")
    assert "revise_slides" in users[-1] and "egypt_sme_lending.pptx" in users[-1]
    names = {t["function"]["name"] for t in m.bodies[2].get("tools") or []}
    assert "mcp__meshpool_office__revise_slides" in names, sorted(names)
    outs = _texts(a, "tool")
    assert not any("Not run" in o for o in outs), outs
    assert [c[0] for c in a.mcp.calls] == ["make_deck", "revise_slides"]
    assert chat["writer"].revisions and "gray" in chat["writer"].revisions[0]["ask"]
    assert deck.read_bytes() != before and sorted(p.name for p in proj.iterdir()) == [deck.name]
    assert "arch:market_sizing" in _arch(deck)
    assert RQ.gray_text(str(deck)) == []
    assert not list(proj.glob("*.png"))


# ---------- the office direct route (Codex 0.171's request) -----------------------------------------------------------
def test_office_direct_route_keeps_a_deck_follow_up_on_the_engine(tmp_path, monkeypatch):
    for k, v in {"MESHPOOL_API_KEY": "k", "MH_LEAN_WORK": "1", "MH_OFFICE_DIRECT": "1",
                 "MH_WORK_OFFICE_STYLE": "c171", "MH_PROFILES_DEFAULTS": "none"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    deck = tmp_path / "deck.pptx"
    Presentation().save(str(deck))
    a = core.Agent(str(tmp_path), mode="auto", profile="work", emit=lambda e: None)
    assert a.office_c171_for("Fix the typo in deck.pptx"), "no built deck: an edit of the user's file, as before"
    a.chat_deck = str(deck)
    assert not a.office_c171_for("fix the funnel in deck.pptx")
    assert not a.office_c171_for(ASK), "a new slide: the engine route, as before"


# ---------- outside agents: ACP (Codex, Hermes) and Pi -----------------------------------------------------------------
def test_outside_agents_get_revise_slides_and_the_note(tmp_path, monkeypatch):
    import threading as th
    from meshpool_harness.agent import office_mcp_server as OS
    from meshpool_harness.harnesses import acp, pi_rpc
    from meshpool_harness.ui import agent_api as A
    from meshpool_harness import capabilities as CAP
    monkeypatch.setenv("MH_OFFICE_TOOLS", "edit")
    assert "revise_slides" in OS.tools() and "make_deck" not in OS.tools(), "the edit set changes a built deck"
    monkeypatch.delenv("MH_OFFICE_TOOLS")
    assert {"make_deck", "revise_slides"} <= set(OS.tools())
    spec = acp.lean_mcp([], True, str(tmp_path), True, True)[0]
    assert {"name": "MH_OFFICE_TOOLS", "value": "edit"} in spec["env"]
    assert "from deck import Deck" in CAP.note(["presentation"], {"type": "acp"}) and \
        "never a picture" in CAP.note(["presentation"], {"type": "acp"})
    pi = pi_rpc.office_direct(ASK)
    assert "make_deck" not in pi and pi.get("revise_slides") == "direct"      # a new deck is one script (26 Dec 2026)
    assert "make_deck" not in pi_rpc.office_direct("Sort data.xlsx by date")
    s = A.Session.__new__(A.Session)
    s.id, s.workdir, s.lock = "20261130-130000-acp", str(tmp_path), th.RLock()
    s.harness = {"type": "acp", "id": "codex"}
    s.agent = type("Ag", (), {})()
    ready = []
    s._office_ready = lambda edit_only=False: ready.append(edit_only)
    from meshpool_harness.agent import office_jobs as OJ
    deck = tmp_path / "deck.pptx"
    Presentation().save(str(deck))
    monkeypatch.setattr(OJ, "chat_deck", lambda scope: str(deck))
    note = s._deck_followup(FOLLOW)
    assert "revise_slides" in note and "deck.pptx" in note and ready
    from meshpool_harness.deck_state import says_change
    thanks = s._deck_followup("thanks, that's great")      # the state goes with every message; no word list decides
    assert says_change(note) and not says_change(thanks), "only a change to the slides turns the slide guard on"
    s.harness = {"type": "x", "id": "meshpool-work"}
    assert s._deck_followup(FOLLOW) == "" and s.agent.chat_deck == str(deck), "own agents add the note themselves"


# ---------- meshpool run / meshpool work ------------------------------------------------------------------------------
def test_the_engine_route_sends_slides_to_the_slides_engine():
    from meshpool_harness.router.rules import decide
    assert "slides" in decide(ASK, [], None, ".")[0]


def test_chat_deck_is_the_last_delivered_deck(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_jobs as OJ
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    base = OJ.scratch_root("20261130-140000-x")
    a, b = base / "20261130-140001-slides-a", base / "20261130-140502-slides-b"
    for d in (a, b):
        d.mkdir(parents=True)
    d1, d2 = tmp_path / "one.pptx", tmp_path / "two.pptx"
    d1.write_bytes(b"x")
    (a / "delivered.json").write_text(json.dumps({"files": [str(d1)]}))
    assert OJ.chat_deck("20261130-140000-x") == str(d1)
    d2.write_bytes(b"y")
    (b / "delivered.json").write_text(json.dumps({"files": [str(d2)]}))
    assert OJ.chat_deck("20261130-140000-x") == str(d2)
    d2.unlink()
    assert OJ.chat_deck("20261130-140000-x") == str(d1), "a deck that is gone is skipped"
    assert OJ.chat_deck("") == ""


def test_meshpool_run_revises_a_deck_it_built(tmp_path, offline, monkeypatch):
    """`meshpool run "fix the funnel in deck.pptx" --out X`: the deck the engine built in X is revised, not rebuilt
    from nothing."""
    from engines.forge.engine import solve
    out = tmp_path / "mh_out"
    out.mkdir()
    w = Writer()
    res = solve(ASK + FACTS, workdir=str(out), task_id="t1", client=w, files=[])
    deck = Path(res["artifacts"][0])
    monkeypatch.setenv("MH_CHECKPOINT_ROOT", str(out))
    got = solve(f"In {deck.name}, {FOLLOW}", workdir=str(out), task_id="t2", client=w, files=[str(deck)])
    assert got["answer"].startswith(f"Rebuilt slide 1 of {deck.name}"), got["answer"]
    assert w.revisions and "arch:market_sizing" in _arch(deck)


def test_an_outside_agent_may_not_draw_a_slide_as_a_picture(tmp_path):
    """ACP agents (Codex, Hermes) ask meshpool before each command: on a slide turn, a command that draws the slide
    with PIL is refused, even in Full access; the same command for an image the user asked for, or on another turn,
    is allowed."""
    from meshpool_harness.harnesses.acp import ACPAgent
    a = ACPAgent.__new__(ACPAgent)
    a.plan, a.mode, a.root, a.approve, a._stop = False, "auto", tmp_path, None, False
    seen = []
    a._emit = seen.append
    opts = [{"optionId": "allow", "kind": "allow_once"}, {"optionId": "deny", "kind": "reject_once"}]
    tc = {"kind": "execute", "title": "python3", "rawInput": {"command": ["bash", "-lc", PNG]}}
    a._asked_text, a._deck_turn = ASK, False
    assert a._permission({"toolCall": tc, "options": opts}) == {"outcome": "selected", "optionId": "deny"}
    assert seen and "never a picture" in seen[0]["text"]          # and no longer the name of an engine (26 Dec 2026)
    a._asked_text = ASK + ", as a PNG image"
    assert a._permission({"toolCall": tc, "options": opts})["optionId"] == "allow"
    a._asked_text, a._deck_turn = "Sort data.xlsx by date", False
    assert a._permission({"toolCall": tc, "options": opts})["optionId"] == "allow"
    a._asked_text, a._deck_turn = "fix the funnel", True
    assert a._permission({"toolCall": tc, "options": opts})["optionId"] == "deny"


def test_the_office_job_gives_the_engine_the_users_own_deck(monkeypatch, tmp_path):
    """A live run: revise_slides got the job folder's staged copy of the deck, so the rebuilt slide was saved as
    "<name> (updated).pptx" beside the user's deck instead of in place. The engine now gets the deck by its real
    path, as add_slides does."""
    from meshpool_harness import cli
    seen = {}

    class Stub:
        @staticmethod
        def solve(task, **kw):
            seen.update(kw)
            return {"ok": True, "answer": "a", "artifacts": []}
    monkeypatch.setattr(cli, "_engine", lambda name: Stub)
    monkeypatch.setenv("MESHPOOL_API_KEY", "dummy")
    deck = tmp_path / "proj" / "egypt.pptx"
    deck.parent.mkdir()
    Presentation().save(str(deck))
    cli.run_request(f"[revise deck: {deck.name}] [slides: 1] fix the funnel", [str(deck)], str(tmp_path / "job"),
                    engine="slides", client=object())
    assert seen.get("files") == [str(deck.resolve())], seen


def test_reading_a_built_deck_is_not_refused(tmp_path, monkeypatch):
    """Live run, turn 2: two read-only looks at the deck (its theme colours with unzip and grep, its XML with
    ElementTree) were refused as shape edits. Nor is a small edit in code refused: the model chooses the tool."""
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    a = core.Agent(str(tmp_path), mode="auto", profile="work", emit=lambda e: None)
    a._asked_text, a.deck_followup = FOLLOW, str(tmp_path / "deck.pptx")
    read = ("f='deck.pptx'; unzip -p \"$f\" ppt/theme/theme1.xml | grep -o 'srgbClr val=\"[0-9A-F]*\"' | sort | uniq -c")
    parse = ("python3 - <<'PY'\nfrom xml.etree import ElementTree as ET\nimport zipfile\nz = zipfile.ZipFile('deck.pptx')\n"
             "x = ET.fromstring(z.read('ppt/slides/slide1.xml'))\nprint(len(x.findall('.//{*}srgbClr')))\nPY")
    assert a._slide_by_hand(read) == "" and a._slide_by_hand(parse) == ""
    assert a._slide_by_hand(SHAPES) == ""
