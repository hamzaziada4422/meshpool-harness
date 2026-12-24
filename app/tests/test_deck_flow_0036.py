"""0.0.36 run, "1 slide added to my deck": the turn was slow and odd. The agent read meshpool's own source and ran
`python -m meshpool_harness`; the look reviewed slides 1 and 2 instead of the added slide 13; the review kept going
after "give me the file now"; QA findings named "slide 1" for the slide that went in as slide 13; the added slide
could not be revised; "(updated)", "-final", mh_out and review pictures were left in the folder; and the reply asked
two questions. Fictional decks only."""
import json
import shutil
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches

from engines.forge import engine as E
from meshpool_harness.agent import check_guard as CG
from meshpool_harness.agent import claims as CL
from meshpool_harness.agent import look as L
from meshpool_harness.agent import office_jobs as OJ
from meshpool_harness.agent import office_mcp_server as S


def _deck(p: Path, titles):
    prs = Presentation()
    for t in titles:
        s = prs.slides.add_slide(prs.slide_layouts[6])
        tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
        tb.text_frame.text = t
    prs.save(str(p))
    return p


def _texts(p: Path):
    return [" ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame) for s in Presentation(str(p)).slides]


# ---------- 1. the app's own source and command line are not part of a user's task ---------------------------------------
def test_reads_of_the_app_source_and_its_cli_are_refused_in_a_user_task(tmp_path):
    proj = tmp_path / "Harbor Biscuit Co"
    proj.mkdir()
    (proj / "engines").mkdir()
    (proj / "engines" / "physics.py").write_text("x = 1\n")
    app = CG.APP
    refused = [
        ("read_file", {"path": str(app / "engines" / "forge" / "engine.py")}),
        ("read_file", {"path": str(app / "meshpool_harness" / "agent" / "look.py")}),
        ("grep", {"pattern": "def add_to_deck", "path": str(app / "engines")}),
        ("glob", {"pattern": str(app) + "/engines/**/*.py"}),
        ("bash", {"command": "python -m meshpool_harness run 'add a slide to Board.pptx'"}),
        ("bash", {"command": "python3 -c 'import meshpool_harness, inspect'"}),
        ("bash", {"command": f"sed -n 1,80p {app}/engines/forge/engine.py"}),
    ]
    for name, args in refused:
        got = CG.refuse(name, args, "work", proj, read_only=name in ("read_file", "grep", "glob"))
        assert got.startswith("Not run:") and "Use your tools" in got, (name, args)
    allowed = [
        ("read_file", {"path": "Board.pptx"}),
        ("read_file", {"path": str(proj / "engines" / "physics.py")}),
        ("read_file", {"path": str(app / "defaults" / "skills" / "deck-library" / "SKILL.md")}),
        ("grep", {"pattern": "meshpool_harness", "path": "."}),
        ("bash", {"command": "python3 engines/physics.py && cat notes.md"}),
        ("bash", {"command": "python3 src/engines/solver.py"}),
        ("bash", {"command": "python -m engines.forge.sketch slides.json out.png"}),
    ]
    for name, args in allowed:
        assert CG.refuse(name, args, "work", proj, read_only=name in ("read_file", "grep", "glob")) == "", (name, args)


def test_the_app_s_own_checkout_may_read_its_source():
    root = CG.APP.parent
    assert CG.refuse("read_file", {"path": str(CG.APP / "engines" / "forge" / "engine.py")}, "work", root,
                     read_only=True) == ""
    assert CG.refuse("bash", {"command": "python -m meshpool_harness check"}, "work", root) == ""


# ---------- 2. the look shows the slides that were added ----------------------------------------------------------------
def test_changed_pages_prefers_the_added_slides():
    texts = [f"slide {i}" for i in range(1, 14)]
    assert L.changed_pages("Board.pptx", texts, "add 1 slide to my deck", added=[13]) == [13]
    assert L.changed_pages("Board.pptx", texts, "add 1 slide to my deck") == [1, 2]       # nothing known: as before
    assert L.changed_pages("Board.pptx", texts, "", added=[40]) == [1, 2]                 # not in this deck


class _Agent:
    def __init__(self, root):
        self.root = Path(root)
        self.messages, self.events = [], []
        self._turn_no = 1
        self.plan = False

    def emit(self, e):
        self.events.append(e)

    def _check_stop(self):
        pass

    def _trace_note(self, *a):
        pass


def _ready(tmp_path):
    a = _Agent(tmp_path)
    deck = tmp_path / "Board.pptx"
    g = {"msg0": 0, "look": {"rounds": 0, "kind": "doc",
                             "target": {"file": str(deck), "label": deck.name, "files": [str(deck)]}}}
    return a, g


def test_the_look_is_given_the_slides_add_slides_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LOOK_REVIEW", "1")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    a, g = _ready(tmp_path)
    a.messages += [{"role": "user", "content": "Add one slide on Bayview Mills' margins to Board.pptx"},
                   {"role": "tool", "content": "The slides engine finished; its quality checks passed.\nFiles:\n"
                    "- Board.pptx\nWhat the build did: Added 1 slide to Board.pptx as slide 13 and saved it as "
                    "Board.pptx (the same deck, changed in place)."}]
    assert L.added_pages(a, g, str(tmp_path / "Board.pptx")) == [13]
    assert L.added_pages(a, g, str(tmp_path / "Other.pptx")) == []
    seen = {}

    def render(path, out_dir, tag="r1", request="", added=None):
        seen["added"] = added
        return {"findings": [], "shots": [], "text": "[slide 13]\nMargins"}
    L.gate(a, g, "Added the slide to Board.pptx.", render_doc_fn=render)
    assert seen["added"] == [13]


def test_added_pages_reads_a_range_and_a_revision():
    a = _Agent(".")
    a.messages = [{"role": "tool", "content": "Added 2 slides to Deck.pptx as slides 4-5 and saved it as Deck.pptx."}]
    assert L.added_pages(a, {}, "Deck.pptx") == [4, 5]
    a.messages.append({"role": "tool", "content": "Rebuilt slide 5 of Deck.pptx with the slides engine, as asked."})
    assert L.added_pages(a, {}, "Deck.pptx") == [5]


# ---------- 3. "give me the file now" ends the review -------------------------------------------------------------------
@pytest.mark.parametrize("said", ["give me the file now", "Just send it.", "stop reviewing, deliver now",
                                  "Latest message:\nOk give me the file now\n\nEarlier messages:\nadd a slide"])
def test_a_hand_over_message_skips_further_review_rounds(tmp_path, monkeypatch, said):
    monkeypatch.setenv("MH_LOOK_REVIEW", "1")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    a, g = _ready(tmp_path)
    _deck(tmp_path / "Board.pptx", ["Acme"])
    a.messages.append({"role": "user", "content": said})
    calls = []

    def render(path, out_dir, tag="r1"):
        calls.append(tag)
        return {"findings": [{"rule": "placeholder", "msg": "slide 1: TODO", "sel": "", "views": []}], "shots": []}
    again, final = L.gate(a, g, "Here is Board.pptx.", render_doc_fn=render)
    assert not again and calls == [] and g["look"]["done"]
    assert final.startswith("Here is Board.pptx.") and "Checked:" in final


def test_an_earlier_hand_over_does_not_stop_a_new_request(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LOOK_REVIEW", "1")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    a, g = _ready(tmp_path)
    a.messages += [{"role": "user", "content": "give me the file now"},
                   {"role": "user", "content": "Latest message:\nNow add a slide on Acme's costs\n\n"
                                               "Earlier messages:\ngive me the file now"}]
    assert not L.hand_over_now(a, g)
    calls = []

    def render(path, out_dir, tag="r1"):
        calls.append(tag)
        return {"findings": [], "shots": [], "text": "[slide 1]\nCosts"}
    L.gate(a, g, "Added it.", render_doc_fn=render)
    assert calls                                                       # the look ran


# ---------- 4 and 5. findings by the slide's place in the deck, and a revision that replaces only that slide -----------
def test_findings_are_renumbered_to_the_merged_deck():
    got = E.merged_findings({1: ["[P10] Slide 1: 130 words of body text"], 2: ["slide 2 has no source"]}, 13, 2)
    assert got == {13: ["[P10] Slide 13: 130 words of body text"], 14: ["slide 14 has no source"]}
    assert E.merged_findings({"slide 1": ["x"]}, 5, 1) == {"slide 5": ["x"]}
    assert E.merged_findings({3: ["slide 3"]}, 5, 1) == {3: ["slide 3"]}          # not one of the new slides


def _fake_build(title, findings=None):
    def build(brief, workdir, n, **kw):
        out = Path(workdir)
        out.mkdir(parents=True, exist_ok=True)
        _deck(out / "deck.pptx", [title] * n)
        for name in ("facts.json", "storyline.json"):
            (out / name).write_text("[]" if name == "facts.json" else "{}")
        (out / "slides.json").write_text(json.dumps([{"title": title, "archetype": "bar_takeaway"}] * n))
        (out / "qa.json").write_text(json.dumps({"unresolved": {str(k): v for k, v in (findings or {}).items()}}))
        build.kw = kw
        return {"pptx": str(out / "deck.pptx"), "calls": 0, "rounds": 0, "rules": {}, "not_checked": [],
                "unresolved": dict(findings or {}), "review": None, "panel": {"status": "off"}}
    return build


def test_an_added_slide_is_numbered_by_its_place_and_can_be_revised_in_place(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MH_CHECKPOINT_ROOT", raising=False)
    proj, jobs = tmp_path / "proj", tmp_path / "jobs"
    for d in (proj, jobs / "j1-slides", jobs / "j2-slides"):
        d.mkdir(parents=True)
    deck = _deck(proj / "Board.pptx", [f"Harbor Biscuit Co page {i}" for i in range(1, 13)])
    monkeypatch.setattr(E, "_plain_office", lambda d: True)
    monkeypatch.setattr("engines.forge.build.build",
                        _fake_build("Bayview Mills margins", {1: ["[P10] Slide 1: 130 words of body text"]}))
    r = E.add_to_deck("Add 1 slide on Bayview Mills margins", str(deck), workdir=str(jobs / "j1-slides"),
                      task_id="t", root=str(proj))
    assert r["ok"] and r["added_slides"] == [13] and r["deck_slides"] == 13
    assert "as slide 13" in r["answer"] and "on slide 13" in r["answer"]
    qa = json.loads((jobs / "j1-slides" / "qa.json").read_text())
    assert list(qa["unresolved"]) == ["13"] and "Slide 13" in qa["unresolved"]["13"][0]
    assert json.loads((jobs / "j1-slides" / E.ADDED_FILE).read_text())["slides"] == [13]
    before = _texts(deck)
    assert len(before) == 13 and before[12] == "Bayview Mills margins"
    # the revision of the added slide: only slide 13 changes, every other slide stays as it was
    monkeypatch.setattr("engines.forge.build.build", _fake_build("Bayview Mills margins, revised"))
    r2 = E.revise_deck("Make slide 13 shorter", str(deck), workdir=str(jobs / "j2-slides"), task_id="t2",
                       root=str(proj), slides_given="13")
    after = _texts(deck)
    assert r2["ok"] and len(after) == 13, r2
    assert after[:12] == before[:12] and after[12] == "Bayview Mills margins, revised"
    assert "every other slide is untouched" in r2["answer"] and r2["added_slides"] == [13]
    from engines.forge.build import build as used
    assert used.kw["insert"] is True and list(used.kw["revise"]) == [1]       # slide 1 of the add run's own plan


def test_a_slide_the_add_run_did_not_make_is_drawn_from_its_own_words(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    proj, jobs = tmp_path / "proj", tmp_path / "jobs"
    for d in (proj, jobs / "j1-slides", jobs / "j2-slides"):
        d.mkdir(parents=True)
    deck = _deck(proj / "Board.pptx", ["Acme one", "Acme two"])
    monkeypatch.setattr(E, "_plain_office", lambda d: True)
    monkeypatch.setattr("engines.forge.build.build", _fake_build("Acme three"))
    E.add_to_deck("Add 1 slide", str(deck), workdir=str(jobs / "j1-slides"), task_id="t", root=str(proj))
    monkeypatch.setattr("engines.forge.build.build", _fake_build("Redrawn"))
    r = E.revise_deck("Fix slide 1", str(deck), workdir=str(jobs / "j2-slides"), task_id="t2", root=str(proj),
                      slides_given="1")
    assert r["ok"], r["answer"]
    assert _texts(deck) == ["Redrawn", "Acme two", "Acme three"]            # never the add run's plan over the deck


def test_merge_replace_swaps_one_slide_in_place(tmp_path):
    from engines.forge.merge import replace
    base = _deck(tmp_path / "b.pptx", ["one", "two", "three"])
    new = _deck(tmp_path / "n.pptx", ["TWO"])
    assert replace(str(base), str(new), str(tmp_path / "o.pptx"), {2: 1}) == 1
    assert _texts(tmp_path / "o.pptx") == ["one", "TWO", "three"]


# ---------- 6. only the deliverable stays in the project folder ---------------------------------------------------------
class _CP:
    def __init__(self, root, added):
        self.root = str(root)
        self._added = added

    def turns(self):
        return [{"done": False, "changed": [{"path": p, "status": "added"} for p in self._added]}]


def test_intermediate_files_are_moved_out_of_the_project(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    proj = tmp_path / "proj"
    (proj / "mh_out" / "run1").mkdir(parents=True)
    _deck(proj / "Board.pptx", ["Acme"])                                   # the user's own deck: never moved
    for n in ("Board (updated).pptx", "Board-final.pptx"):
        shutil.copy(proj / "Board.pptx", proj / n)
    (proj / "review_slide13.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (proj / "mh_out" / "run1" / "deck.pptx").write_bytes(b"x")
    import os
    import time
    later = time.time() + 5
    os.utime(proj / "Board-final.pptx", (later, later))
    added = ["Board (updated).pptx", "Board-final.pptx", "review_slide13.png", "mh_out/run1/deck.pptx"]
    a = _Agent(proj)
    a.ws = type("W", (), {"turn_files": []})()
    a.checkpoint = _CP(proj, added)
    moved = L._tidy_scratch(a, "Added the slide; it is in Board-final.pptx.")
    assert sorted(p.name for p in moved) == ["Board (updated).pptx", "deck.pptx", "review_slide13.png"]
    left = sorted(p.name for p in proj.iterdir())
    assert left == ["Board-final.pptx", "Board.pptx"], left
    assert any((L.out_dir(a) / "scratch").rglob("*review_slide13.png"))


def test_the_newest_variant_is_the_deliverable_when_the_reply_names_none(tmp_path):
    _deck(tmp_path / "Board.pptx", ["Acme"])
    shutil.copy(tmp_path / "Board.pptx", tmp_path / "Board (updated).pptx")
    assert CL.stray_files([tmp_path / "Board (updated).pptx"], "Done.", tmp_path) == []
    assert CL.scratch_pictures([tmp_path / "render-13.png"], "Done.", [tmp_path / "Board.pptx"]) == []   # not a file
    (tmp_path / "render-13.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    assert CL.scratch_pictures([tmp_path / "render-13.png"], "Done.", [tmp_path / "Board.pptx"]) \
        == [tmp_path / "render-13.png"]


# ---------- 7. at most one question, only when blocked ------------------------------------------------------------------
def test_the_deck_reply_note_allows_at_most_one_question():
    assert "at most one question" in OJ.DECK_REPLY and "only when the task is blocked" in OJ.DECK_REPLY


# ---------- review 2: the one-revision allowance matches any spelling of the deck's path --------------------------------
def test_the_revision_allowance_matches_another_spelling_of_the_same_deck(tmp_path, monkeypatch):
    a = "Add 1 slide on Acme's costs to Board.pptx"
    monkeypatch.setattr(S, "_DECK_CHECK_FAILED", set())
    (tmp_path / "sub").mkdir()
    monkeypatch.setattr(S, "_project", lambda: tmp_path / "sub" / "..")       # an unresolved project folder
    monkeypatch.setattr(S.OJ, "JOBS", {"0": {"scope": "c1", "engine": "slides", "asked": a, "done": True,
                                             "request": "[add to deck: Board.pptx]", "result": "Added 1 slide."}})
    monkeypatch.setattr(S, "_scope", lambda: "c1")
    monkeypatch.setattr(S._CALL, "asked", a, raising=False)
    monkeypatch.delenv("MH_REVISE_GUARD", raising=False)
    deck = _deck(tmp_path / "Board.pptx", ["Acme"])
    assert S._revise_unasked("Board.pptx").startswith("Not revised")
    S._note_deck_check(deck, ("1 thing to put right.\nPut right, in this order:\n- the title does not add up", False))
    assert S._revise_unasked("Board.pptx") == ""
    assert S._revise_unasked("./Board.pptx") == ""
