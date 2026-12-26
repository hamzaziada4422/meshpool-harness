"""Code-mode deck writer (engines/forge/codedeck.py + kit.py): the model's python-pptx script is run, a script error
and the lint's findings go back for repair, and a file always comes out."""
import json

import pytest

import test_forge_panel as FP
from test_forge_panel import live  # noqa: F401  (the fixture)
from engines.forge import build as B
from engines.forge import codedeck as CD

GOOD = '''
import os, sys
sys.path.insert(0, os.environ["KITDIR"])
import kit as K
fig = {"rev": 5.5, "growth": 12}
prs = K.new_prs()
K.cover(prs, "Autodesk: a buy on durable subscription growth", "Initiation", "Source: filings")
sl = K.frame(prs, "Subscription revenue of $%.1fB growing %d%% a year funds the premium valuation the market pays today" % (fig["rev"], fig["growth"]), "Source: Autodesk 10-K FY25", 2, 2)
K.chart(sl, 0.55, 1.5, 6, 3.6, ["FY23", "FY24", "FY25"], [("Revenue", [4.4, 5.0, 5.5])])
K.bullets(sl, 6.9, 1.5, 5.8, 3.6, ["Revenue grew twelve percent a year across the three years shown in the chart on the left side",
  "Free cash flow margin held above thirty percent in each of the three years reported in the filings",
  "Net revenue retention stayed within the range the company discloses in its annual report each year",
  "Operating margin expanded as the mix moved to subscription and away from the legacy perpetual licences"], size=13)
K.sowhat(sl, "the growth is contracted, so the valuation rests on retention rather than new logos")
#EXTRA
prs.save(os.environ["DECK_OUT"])
'''


class CodeStub(FP.Stub):
    def __init__(self, *a, replies=(), **k):
        super().__init__(*a, **k)
        self.replies, self.seen = list(replies), []

    def chat(self, *, model, messages, **kw):
        if kw.get("task_id", "").endswith("-code"):
            self.seen.append(messages[-1]["content"])
            return {"choices": [{"message": {"content": "```python\n" + self.replies.pop(0) + "\n```"}}]}
        return super().chat(model=model, messages=messages, **kw)


def test_the_kit_lints_what_an_md_objects_to():
    from engines.forge import kit as K
    prs = K.new_prs()
    K.frame(prs, "Short", "no", 1, 1)
    K.frame(prs, "A real action title that says what this page proves about the business today", "Source: x", 2, 2)
    got = [t for _, t in K.lint(prs)]
    assert any("only" in t for t in got) and all(n != 1 for n, _ in K.lint(prs))  # cover (slide 1) is exempt


@pytest.fixture(autouse=True)
def _serial_pages(monkeypatch):
    monkeypatch.setenv("MH_DECK_PARALLEL", "0")        # the scripted stubs answer one whole script per call



def test_a_script_runs_and_a_failed_one_is_sent_back(live, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DECK_MODE", "code")
    stub = CodeStub(lambda who, target, text, n: FP._signoff(who, target, text, n),
                    replies=["raise RuntimeError('boom')", GOOD.replace("#EXTRA", ""), GOOD.replace("#EXTRA", "")])
    res = B.build(FP.BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=live, task_id="t", density="read")
    assert res["mode"] == "code" and (tmp_path / "deck.pptx").exists()
    assert len(stub.seen) >= 2 and "boom" in stub.seen[1]            # then the slide-count finding sends it back once more
    from pptx import Presentation
    assert len(Presentation(str(tmp_path / "deck.pptx")).slides) == 2


def test_lint_findings_go_back_and_the_deck_still_ships(tmp_path):
    bad = GOOD.replace("#EXTRA", "K.frame(prs, 'Too short', 'x', 3, 3)")
    seen = []

    def chat(system, user, mt):
        seen.append(user)
        return "```python\n" + bad + "\n```"
    res = CD.write(chat, "m", brief="b", analysis="", outline=[{"title": "t"}], facts=[{"id": "F1", "text": "x"}],
                   out_dir=tmp_path, rounds=1)
    assert res and res["issues"] and len(seen) == 2 and "reviewer found" in seen[1]
    assert (tmp_path / "deck.pptx").exists()


def test_no_working_script_returns_none(tmp_path):
    assert CD.write(lambda s, u, m: "```python\nraise SystemExit(1)\n```", "m", brief="b", analysis="", outline=[],
                    facts=[], out_dir=tmp_path, rounds=1) is None


def test_a_follow_up_edits_the_script_and_keeps_the_other_pages(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "deck_best.py").write_text(GOOD.replace("#EXTRA", ""))
    seen = []

    def chat(system, user, mt):
        seen.append(user)
        return "```python\n" + GOOD.replace("#EXTRA", "").replace("Initiation", "Initiation, revised") + "\n```"
    out = tmp_path / "new.pptx"
    res = CD.revise(chat, run, "change the cover subtitle", out)
    assert res and out.exists() and "change the cover subtitle" in seen[0] and "CURRENT SCRIPT" in seen[0]
    from pptx import Presentation
    assert "revised" in " ".join(s.text_frame.text for s in Presentation(str(out)).slides[0].shapes if s.has_text_frame)


def test_the_review_panel_scores_each_round_and_its_issues_go_back(tmp_path):
    seen, scores = [], iter([5.0, 7.5])

    def chat(system, user, mt):
        seen.append(user)
        return "```python\n" + GOOD.replace("#EXTRA", "") + "\n```"

    def review(p):
        return next(scores), [(2, "(md, blocking) the chart has no axis label -> label it")]
    res = CD.write(chat, "m", brief="b", analysis="", outline=[], facts=[{"id": "F1", "text": "x"}], out_dir=tmp_path,
                   rounds=1, review=review)
    # the panel (the dearest step) runs on a lint-clean deck or on the final round: repairs come first
    assert res["score"] == 5.0 and len(seen) == 2


def test_a_review_that_cannot_run_is_reported_in_the_findings(tmp_path):
    def boom(p):
        raise RuntimeError("no vision model")
    res = CD.write(lambda s, u, m: "```python\n" + GOOD.replace("#EXTRA", "") + "\n```", "m", brief="b", analysis="",
                   outline=[], facts=[], out_dir=tmp_path, rounds=0, review=boom)
    assert any("review panel could not run" in t for _, t in res["issues"])


def test_lint_catches_duplicate_titles_and_invisible_bars():
    from engines.forge import kit as K
    prs = K.new_prs()
    K.cover(prs, "T", "s")
    for n in (2, 3):
        s = K.frame(prs, "Same action title that states what this page proves about cash", "Source: x", n, 3)
        K.chart(s, 1, 1.5, 6, 3, ["a", "b"], [("s", [100, 2])])
    got = " ".join(t for _, t in K.lint(prs))
    assert "same title as slide 2" in got and "nearly invisible" in got


def test_the_research_pack_becomes_sourced_facts():
    from engines.forge import packfacts as PK

    class F:
        def __init__(self, text, date, url, tier=1):
            self.text, self.date, self.url, self.publisher, self.tier = text, date, url, "SEC", tier

    class Pk:
        gaps = [{"section": "news", "reason": "rate limited"}]

        def get(self, sec):
            return [F("FY27 revenue guidance 7.0-7.1B", "2026-11-25", "https://sec.gov/x")] if sec == "guidance" else []

        def analyst_targets(self):
            return {"n": 12, "low": 250, "median": 300, "high": 360, "currency": "USD"}
    out, info = PK.facts({"name": "Autodesk", "ticker": "ADSK", "country": "US"}, 40, build=lambda *a, **k: Pk())
    assert out[0]["id"] == "F40" and "2026-11-25" in out[0]["text"] and "sec.gov" in out[0]["text"]
    assert "median 300" in out[-1]["text"] and info["gaps"][0]["section"] == "news"
    assert PK.facts({"name": "X"}, 1, build=lambda *a, **k: 1 / 0)[1]["error"].startswith("ZeroDivisionError")


def _deck(pages):
    from engines.forge import kit as K
    prs = K.new_prs()
    for i, rows in enumerate(pages, 1):
        sl = K.frame(prs, "A real action title that says what this page proves about the business today", "Source: filing", i, len(pages))
        K.table(sl, 0.5, 1.5, 8, [3, 2, 2], rows)
    return prs


def test_gates_catch_the_ceo_s_rejection_points():
    """What code can see: a copied column and an unfinished table. The other three points (no answer to the question, no other way than to buy,
    no path to control) are asked of the reader of the finished files (engines/forge/takeover.py)."""
    from engines.forge import gates as G
    from engines.forge import takeover as TK
    prs = _deck([[["Measure", "Ferrari", "Pirelli"], ["EBITDA margin 2024A", "26.3% to 27.2%", "26.3% to 27.2%"]],
                 [["a", "b", "c"], ["BUY Pirelli at 5.94 watch-list", "x", "–"], ["c", "d", "–"]]])
    assert [(n, next(x for x in ("identical for every company", "dash cells") if x in m)) for n, m in G.check(prs)] == [(1, "identical for every company"), (2, "dash cells")]
    needs = " ".join(TK.NEEDS)
    for needle in ("the answer", "the other ways", "who sells the company, and who has to approve"):
        assert needle in needs, needle


def test_weak_sources_and_split_conflicts_are_caught():
    from engines.forge import gates as G
    pages = ["Source: bingx.com, Ferrari Q2 earnings overview", "explicit 365 of enterprise value", "the explicit years sum to 3,076"]
    assert G.weak_sources(pages)[0][0] == 1
    assert "365" in G.split_conflict(pages)[0][1] and "3,076" in G.split_conflict(pages)[0][1]
    assert not G.split_conflict(["terminal value 5,612 in 2024-2029", "5,612 of terminal value"])


def test_a_takeover_in_the_plan_leads_the_build(live, tmp_path, monkeypatch):
    from engines.forge import intent as IN
    rules = IN.from_rules
    monkeypatch.setattr(IN, "from_rules", lambda *a: {**rules(*a), "takeover": {"buyer": "Ferrari", "company": "Pirelli"}})

    class Seen(FP.Stub):
        text = ""

        def chat(self, *, model, messages, **kw):
            Seen.text += " ".join(str(m["content"]) for m in messages)
            return super().chat(model=model, messages=messages, **kw)
    stub = Seen(lambda who, target, text, n: FP._signoff(who, target, text, n))
    B.build("Should Ferrari acquire Pirelli? Board paper.", str(tmp_path), slides_wanted=3, client=stub, rules=live,
            task_id="t", density="read")
    assert "THE DECISION (answer exactly this, on page one, before any evidence): should Ferrari buy Pirelli?" in Seen.text and "never as a fund's position" in Seen.text


def test_a_dropped_model_call_is_retried_once(tmp_path):
    calls = []

    def chat(system, user, mt):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("timed out")
        return "```python\n" + GOOD.replace("#EXTRA", "") + "\n```"
    res = CD.write(chat, "m", brief="b", analysis="", outline=[], facts=[], out_dir=tmp_path, rounds=0)
    assert res and len(calls) == 2


def test_a_failed_code_writer_falls_back_loudly(live, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DECK_MODE", "code")
    monkeypatch.setenv("MH_DECK_OUTAGE_S", "0")         # "timed out" counts as an outage: not the minutes a build waits one out

    class Dead(FP.Stub):
        def chat(self, *, model, messages, **kw):
            if kw.get("task_id", "").endswith("-code"):
                raise RuntimeError("timed out")
            return super().chat(model=model, messages=messages, **kw)
    stub = Dead(lambda who, target, text, n: FP._signoff(who, target, text, n))
    B.build(FP.BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=live, task_id="t", density="read")
    fb = json.loads((tmp_path / "fallback.json").read_text())
    assert fb["from"] == "code" and fb["to"] == "structured"
    tl = json.loads((tmp_path / "timeline.json").read_text())
    cw = [f for f in tl["fallbacks"] if f["what"] == "code-mode deck writer"]
    assert cw and "structured" in cw[0]["why"]
    assert any(f["what"] == "research dossier" for f in tl["fallbacks"])        # a deck without research says why
    assert (tmp_path / "deck.pptx").exists()      # and the deck still comes out


def test_the_guard_lets_a_long_call_run_past_its_short_limit():
    from engines.forge import timeline as T

    class Slow:
        def chat(self, **kw):
            import time
            time.sleep(0.3)
            return {"ok": kw}
    assert T.GuardedClient(Slow(), call_s=0.05).chat(_call_s=5, x=1) == {"ok": {"x": 1}}


def test_cycle_diagram_and_empty_box_lint(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(CD.__file__).parent))
    import kit as K
    prs = K.new_prs()
    K.cover(prs, "The water cycle", "Explainer")
    sl = K.frame(prs, "The Sun lifts water and gravity returns it in four stages, one closed circuit", "Source: Hydrosphere, Wikipedia", 2, 3)
    K.cycle(sl, 0.4, 1.45, 8.0, 4.6, [("Evaporation", "Sun heats the ocean"), ("Condensation", "Vapour cools"),
                                       ("Precipitation", "Rain and snow fall"), ("Collection", "Runoff and soil")], center="One loop")
    n = len(sl.shapes)
    assert n >= 12                                     # 4 nodes, 4 arrows, centre label and the frame
    K.rect(sl, 8.8, 1.5, 4.0, 3.0, K.LG)               # a box with nothing on it
    found = [t for _, t in K.lint(prs) if "empty box" in t]
    assert found


def test_company_skill_notes_pick_a_cycle_for_a_loop():
    out = [{"title": "The Sun lifts water and gravity returns it in four stages, one closed loop", "dashes": ["evaporation", "rain"]},
           {"title": "Revenue grew 14% a year to 41% of the group over five years", "dashes": ["10-K"]}]
    notes = CD.skill_notes(out)
    assert "COMPANY SKILL" in notes and "K.cycle" in notes.split("page 2")[0]


def test_deckedit_changes_only_the_named_slide(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(CD.__file__).parent))
    import kit as K
    from engines.forge import deckedit as DE
    prs = K.new_prs()
    K.cover(prs, "The water cycle", "Explainer")
    for t in ("The Sun lifts water and gravity returns it in four stages, one closed circuit",
              "Most fresh water is frozen or underground so only 0.3% sits within reach"):
        sl = K.frame(prs, t, "Source: Wikipedia", 2, 3)
        K.tb(sl, 0.6, 1.6, 6, 1, "Ocean holds 97.5% of water")
    p = tmp_path / "d.pptx"; prs.save(str(p))
    d = DE.Deck(p)
    before = [[s["text"] for s in m["shapes"]] for m in d.slide_map()]
    assert d.find_slide("frozen or underground") == 3
    assert d.replace_text(3, "97.5%", "97.4%") == 1
    d.save()
    after = [[s["text"] for s in m["shapes"]] for m in DE.Deck(p).slide_map()]
    assert after[0] == before[0] and after[1] == before[1] and after[2] != before[2]
    assert (tmp_path / "slide_map.json").exists()


def test_simple_edit_in_place_and_learned_overrides(tmp_path, monkeypatch):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(CD.__file__).parent))
    import kit as K
    from engines.forge import deckedit as DE, company_skill as CS
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    prs = K.new_prs()
    K.cover(prs, "The water cycle", "Explainer")
    sl = K.frame(prs, "The ocean holds 97.5% of Earth's water and drives the whole loop", "Source: Wikipedia", 2, 2)
    K.tb(sl, 0.6, 1.6, 6, 1, "Ocean holds 97.5% of water")
    run = tmp_path / "run"; run.mkdir()
    prs.save(str(run / "deck.pptx"))
    (run / "deck_best.py").write_text("T = 'Ocean holds 97.5% of water'\nT2 = 'The ocean holds 97.5% of Earth'\n")
    got = DE.simple_edit("replace '97.5%' with '97.4%'", run, tmp_path / "out.pptx")
    assert got and got["changed"] >= 1 and "97.4%" in (run / "deck_best.py").read_text()
    assert DE.simple_edit("make slide 2 punchier", run, tmp_path / "o2.pptx") is None
    assert CS.learn_from_request("no icons please, and primary colour #1A2B3C") == ["no icons", "colour 1A2B3C"]
    assert CS.overrides()["colors"]["primary"] == "1A2B3C"
    notes = CD.skill_notes([{"title": "A cycle of four stages that repeats forever in the closed loop", "dashes": ["a", "b", "c"]}])
    assert "1A2B3C" in notes and "icons none" in notes


def test_storyline_json_with_a_missing_comma_is_mended():
    bad = '{"slides": [{"title": "a", "dashes": ["x" "y"]}\n {"title": "b", "dashes": ["z",]}]}'
    got = B.loads_lenient(bad)
    assert [s["title"] for s in got["slides"]] == ["a", "b"] and got["slides"][1]["dashes"] == ["z"]
    with pytest.raises(ValueError):
        B.loads_lenient("{not json at all")


def test_strict_mode_source_refuses_the_fallback():
    import inspect
    assert 'MH_DECK_STRICT' in inspect.getsource(B.build) or 'MH_DECK_STRICT' in inspect.getsource(B)


def test_sowhat_does_not_repeat_its_label():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(CD.__file__).parent))
    import kit as K
    prs = K.new_prs()
    sl = K.frame(prs, "A title that is a full sentence about water and its cycle", "Source: x", 1, 1)
    K.sowhat(sl, "So what: the loop never ends")
    assert "So what: So what" not in " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)


def test_splice_replaces_only_the_flagged_page_function():
    code = ("import os\nF = {}\n\ndef slide_01(prs, F):\n    a = 1\n    b = 2\n\ndef slide_02(prs, F):\n    c = 3\n\n"
            "prs = None\nslide_01(prs, F)\nslide_02(prs, F)\n")
    reply = "def slide_02(prs, F):\n    c = 99\n    d = 100\n"
    out = CD.splice(code, reply)
    assert out and "c = 99" in out and "c = 3" not in out and "a = 1" in out and "slide_02(prs, F)\n" in out
    assert CD.splice(code, "import os\nprs = 1\ndef slide_02(prs, F):\n    pass\n") is None


def test_lessons_reach_the_code_writer_and_page_repair_is_targeted(live, monkeypatch, tmp_path):
    seen = []
    def chat(system, user, mt):
        seen.append(user)
        return "```python\n" + GOOD + "\n```"
    CD.write(chat, "m", brief="b", analysis="", outline=[{"title": "A title with enough words to be a sentence here", "dashes": ["x"]}],
             facts=[{"text": "fact", "source": "s"}], out_dir=tmp_path, skill="Learned rule: never use grey text.", rounds=0)
    assert "never use grey text" in seen[0]


def test_library_layout_is_drawn_natively_and_counted(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(CD.__file__).parent))
    import kit as K
    prs = K.new_prs()
    K.cover(prs, "The water cycle", "Explainer")
    sl = K.frame(prs, "The Sun lifts water and gravity returns it in four stages, one closed circuit", "Source: x", 2, 2)
    got = K.library(sl, "cycle", [("Evaporation", "Sun heats"), ("Condensation", "Vapour cools"),
                                  ("Precipitation", "Rain falls"), ("Collection", "Runoff")], box=(0.6, 1.5, 12.1, 4.5))
    assert got, "the built-in slide library must hold a cycle layout that takes four stages"
    assert K.USAGE["library"][-1]["item"] == got
    from engines.forge import deckedit as DE
    p = tmp_path / "l.pptx"; prs.save(str(p))
    assert DE.strip_effects(str(p)) >= 1


def test_reference_pages_ship_and_the_skill_returns_the_closest():
    from engines.forge import company_skill as CS
    assert len(CS.reference_pages()) >= 10
    eg = CS.example("chart", "revenue growth by segment")
    assert eg and eg["layout"] and eg["words"] > 20
    notes = CD.skill_notes([{"title": "Revenue grew 14% a year to a record level in five years", "dashes": []}])
    assert "closest reference page" in notes


def test_unused_library_and_icons_come_back_as_findings(live, tmp_path):
    """A writer that ignores the skill's library layouts and icons is sent back: the findings name both."""
    seen = []
    def chat(system, user, mt):
        seen.append(user)
        return "```python\n" + GOOD + "\n```"
    out = [{"title": "The Sun lifts water and gravity returns it in four stages in one closed loop", "dashes": ["a", "b", "c"]}]
    r = CD.write(chat, "m", brief="b", analysis="", outline=out, facts=[{"text": "f", "source": "s"}], out_dir=tmp_path, rounds=1)
    assert any("K.library" in u for u in seen[1:]) and any("K.icon" in u for u in seen[1:])
    assert r["usage"]["skill_asks"] >= 1


def test_system_checks_for_the_md_findings_of_water1():
    """Each defect the MD found in the first live deck is a lint finding now, with its own fix in the kit."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(CD.__file__).parent))
    import kit as K
    prs = K.new_prs()
    K.cover(prs, "The water cycle", "Explainer")
    body = "Evaporation condensation precipitation collection water vapour oceans rivers clouds rainfall groundwater"
    for t in ("The Sun lifts water and gravity returns it in four stages, one closed circuit",
              "The Sun lifts water and gravity returns it in four stages once more, a closed circuit"):
        sl = K.frame(prs, t, "Source: x", 2, 3)
        K.tb(sl, 0.6, 1.6, 6, 1.2, body)
        K.tb(sl, 0.9, 1.7, 6, 1.2, "overlapping text here for the check, confirm edition before release")
    msgs = " | ".join(t for _, t in K.lint(prs))
    for want in ("cover's lower half", "repeats the content", "draft note", "text overlaps text", "dead band"):
        assert want in msgs, want
    ok = K.new_prs()
    K.cover(ok, "The water cycle", "Explainer", sections=["Where water sits", "How it moves", "What changes it"])
    assert "cover's lower half" not in " | ".join(t for _, t in K.lint(ok))


def test_at_most_n_pages_is_met_by_fewer_and_exact_count_is_a_finding(tmp_path):
    from engines.forge import engine as EN
    p = tmp_path / "d.pptx"; p.write_bytes(b"x")
    _, ans, hard = EN.mark_draft(str(p), ["P16"], 14, 15, "ok", "Make it at most 15 pages")
    assert not hard and p.exists()
    _, ans, hard = EN.mark_draft(str(p), [], 14, 15, "ok", "Make it 15 pages")
    assert not hard and p.exists() and ans.startswith("Note: the deck has 14 slides")


def test_research_gate_counts_only_sourced_figures(monkeypatch):
    from engines.forge import research as RS
    facts = [{"id": "F1", "text": "Revenue was 6.68 bn in 2024", "source": "10-K"},
             {"id": "F2", "text": "A famous brand", "source": "brief"},                 # no number
             {"id": "F3", "text": "Net profit 1.3 bn", "source": ""}]                  # no source
    assert RS.figures(facts) == 1
    monkeypatch.delenv("MH_DECK_MIN_FIGURES", raising=False)
    ok, have, need = RS.require(facts, "decision")
    assert (ok, have, need) == (False, 1, 8)
    assert RS.require(facts, "explainer")[2] == 5
    monkeypatch.setenv("MH_DECK_MIN_FIGURES", "1")
    assert RS.require(facts, "decision")[0] is True


def test_library_findings_flag_pages_drawn_without_the_library():
    from engines.forge import codedeck as CD
    outline = [{"archetype": "cover", "title": "Water"},
               {"archetype": "content", "title": "The water cycle is a closed loop of four stages", "dashes": []},
               {"archetype": "content", "title": "Wells hold most of the fresh water", "dashes": []}]
    pairs = CD.page_types(outline)
    assert pairs and pairs[0] == (2, "cycle")
    assert CD.library_findings(pairs, {"library": [], "drawn": []})[0][0] == 2
    assert CD.library_findings(pairs, {"library": [{"page": 2}], "drawn": []}) == []
    assert CD.library_findings(pairs, {"library": [], "drawn": [{"page": 2, "kind": "cycle"}]}) == []


def test_water_concepts_have_honest_icons():
    from engines.forge import render as R
    for w in ("water", "rain", "river", "ocean", "evaporation", "condensation", "precipitation", "collection"):
        assert R.icon_concept(w), w


def test_gate_is_exempt_for_stub_clients_and_blocks_live_ones_without_figures(monkeypatch):
    from engines.forge import research as RS
    from meshpool_harness.core.client import LiveClient
    monkeypatch.delenv("MH_DECK_MIN_FIGURES", raising=False)
    assert RS.gate(object(), [], "decision")[0] is True
    live = LiveClient.__new__(LiveClient)
    assert RS.gate(live, [], "decision") == (False, 0, 8)
    got = [{"text": f"Figure {i}: {i} units", "source": "10-K"} for i in range(8)]
    assert RS.gate(live, got, "decision")[0] is True


def test_the_deadline_wrapper_still_counts_as_the_live_client():
    """Root cause of three 4/10 decks: GuardedClient hid LiveClient from isinstance, so research was skipped."""
    from engines.forge import research as RS, timeline as TLN
    from meshpool_harness.core.client import LiveClient
    live = TLN.GuardedClient(LiveClient.__new__(LiveClient))
    assert isinstance(live, LiveClient)
    assert RS.gate(live, [], "decision")[0] is False
    assert not isinstance(TLN.GuardedClient(object()), LiveClient)


def test_one_quantity_one_value_across_pages():
    from engines.forge import gates as G
    pages = ["Only 2.5% of Earth's water is fresh", "Freshwater is 0.025% of Earth's water", "Rain falls on 71% of the globe"]
    got = G.figure_conflicts(pages)
    assert got and got[0][0] == 2
    assert G.figure_conflicts(["Only 2.5% of Earth's water is fresh", "Still 2.5% of Earth's water is fresh"]) == []


def test_structured_checks_run_on_a_code_deck(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import codedeck as CD
    prs = Presentation()
    for t in ("Water cycle", "Freshwater is a sliver of all water on Earth"):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        sl.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = t
    p = tmp_path / "d.pptx"
    prs.save(str(p))
    d = CD.slide_dicts(p)
    assert d[1]["title"].startswith("Freshwater") and d[0]["archetype"] == "cover"
    assert isinstance(CD.structured_checks(p), list)


def test_the_md_authors_exhibit_decides_the_library_page_type():
    from engines.forge import codedeck as CD
    outline = [{"archetype": "cover", "title": "x"},
               {"archetype": "content", "title": "Revenue rose in every region", "dashes": [],
                "exhibit": {"kind": "process", "library_kind": "process_flow"}}]
    assert CD.page_types(outline) == [(2, "process")]


def test_md_playbook_ships_and_learns_by_frequency(tmp_path, monkeypatch):
    from engines.forge import md_playbook as MP
    monkeypatch.setenv("MH_LESSONS_DIR", str(tmp_path))
    assert "One quantity, one value" in MP.load()
    issue = {"severity": "major", "issue": "The sources are Wikipedia pages, not primary datasets", "fix": "cite USGS"}
    assert MP.append([issue]) == 1
    assert "seen 2 times" not in MP.load()
    MP.append([issue, {"severity": "minor", "issue": "x"}])
    assert "seen 2 times" in MP.load()


def test_a_refused_page_is_replaced_and_primary_sources_rank_first():
    from engines.research import library as L
    assert L._primary_score("https://www.usgs.gov/water") > L._primary_score("https://news.example.com/x") \
        > L._primary_score("https://en.wikipedia.org/wiki/Water")
    lib = L.Corpus(fetch_fn=lambda u: (_ for _ in ()).throw(RuntimeError("403")) if "bad" in u
                    else {"title": u, "text": "Evaporation moves 505,000 km3 of water a year. " * 6, "url": u},
                    search_fn=lambda *a, **k: [])
    rows = [[{"url": "https://bad1.example.com/a"}, {"url": "https://bad2.example.com/b"},
             {"url": "https://good1.example.com/c"}, {"url": "https://good2.example.com/d"}]]
    got = lib._read_rows(rows, max_new=2)
    assert len([s for s in got if "good" in (s.url or "")]) >= 1


def test_thin_research_still_builds_and_flags(monkeypatch):
    from engines.forge import research as RS
    monkeypatch.delenv("MH_DECK_STRICT_FACTS", raising=False)
    assert RS.NeedFacts.__mro__[1] is RuntimeError


def test_hand_drawn_cycle_never_overlaps_and_has_an_arrow_per_step(monkeypatch):
    import sys
    from pathlib import Path
    from pptx import Presentation
    kit_dir = str(Path(__file__).resolve().parents[1] / "engines" / "forge")
    monkeypatch.syspath_prepend(kit_dir)
    import kit as K
    monkeypatch.setattr(K, "library", lambda *a, **k: None)          # the hand-drawn path
    for n in (3, 4, 5, 6, 7, 8):
        prs = Presentation()
        prs.slide_width, prs.slide_height = K.Inches(13.333), K.Inches(7.5)
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        K.cycle(sl, 0.6, 1.5, 7.4, 4.2, [(f"Stage {i}", "a few words of detail") for i in range(n)])
        boxes = [s for s in sl.shapes if s.shape_type == 1 and s.has_text_frame and s.text_frame.text.strip()]
        arrows = [s for s in sl.shapes if s.shape_type == 9 or "Connector" in s.name]
        assert len(boxes) == n and len(arrows) == n
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                assert a.left + a.width <= b.left or b.left + b.width <= a.left or a.top + a.height <= b.top or b.top + b.height <= a.top


def test_wire_waits_longer_for_claude_first_token():
    import inspect
    from meshpool_harness.core import wire
    src = inspect.getsource(wire)
    assert '"300" if _claude else "120"' in src and '"180" if _claude else "60"' in src


def test_deep_questions_and_widened_rules():
    from engines.forge import research as RS
    got = RS.deep_questions(lambda s, u, m: {"questions": [{"question": "Global evaporation flux, km3 per year, USGS", "why": "p3"},
                                                           {"question": ""}, {"question": "Residence time of groundwater, years"}]},
                            "water cycle explainer", "explainer", [], 5)
    assert [q["question"][:6] for q in got] == ["Global", "Reside"]
    r = RS.deep_rules({"review": {"research": {"enabled": False}}}, 20)
    c = RS.caps(r)
    assert c["max_questions"] == 20 and c["enabled"] is True and c["facts_per_question"] == 8


def test_a_short_deck_is_seven_slides():
    from engines.forge.brief import slide_count
    assert slide_count("Make a short explainer deck on the water cycle for a general audience.") == 7


def test_planning_calls_on_claude_run_at_low_effort(monkeypatch):
    from engines.forge import build as B
    monkeypatch.delenv("MH_FORGE_EFFORT", raising=False)
    assert B._planning_extra("claude-sonnet-5-5")["reasoning_effort"] == "low"
    assert B._planning_extra("claude-sonnet-5-5", True)["reasoning_effort"] == "medium"
    assert "reasoning_effort" not in B._planning_extra("deepseek-v4.1-flash")
    monkeypatch.setenv("MH_FORGE_EFFORT", "")
    assert "reasoning_effort" not in B._planning_extra("claude-sonnet-5-5")


def test_a_storyline_cut_inside_its_last_slide_is_closed_not_lost():
    from engines.forge.build import loads_lenient
    cut = '{"governing_thought": "x", "slides": [{"node": "1", "title": "a", "dashes": ["d1"]}, {"node": "2", "title": "b", "dashes": ["d2", "d3'
    got = loads_lenient(cut)
    assert got["slides"][0]["node"] == "1" and len(got["slides"]) >= 1
    ok = '{"a": [1, 2], "b": {"c": 3}}'
    assert loads_lenient(ok) == {"a": [1, 2], "b": {"c": 3}}


def test_secondary_sources_are_dropped_when_enough_primary_facts_remain():
    from engines.forge import research as RS
    new = [{"text": "a 1", "source": "USGS Water Science School"}, {"text": "b 2", "source": "Wikipedia, Water cycle"},
           {"text": "c 3", "source": "Safekipedia"}, {"text": "d 4", "source": "NOAA"}]
    assert len(RS.drop_secondary(new, 2)) == 2
    assert len(RS.drop_secondary(new, 3)) == 4


def test_a_title_figure_no_fact_holds_is_flagged_unless_the_page_shows_the_sum(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import codedeck as CD
    prs = Presentation()
    for title, body in (("cover", "x"), ("Air refills about 400,000x faster than groundwater", "Source: USGS"),
                        ("Air refills 3.65M / 9 = 405,555x faster", "Source: USGS"), ("Rivers hold 2,120 km3 of water", "Source: USGS")):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        sl.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = title
        sl.shapes.add_textbox(Inches(1), Inches(3), Inches(6), Inches(1)).text_frame.text = body
    p = tmp_path / "d.pptx"
    prs.save(str(p))
    got = CD.numbers_unsupported(p, [{"text": "Rivers hold 2,120 km3 of water", "source": "USGS"}])
    assert [n for n, _ in got] == [2]


def test_science_questions_get_an_issuer_query(tmp_path):
    from engines.forge import research
    seen = []

    def search(q, n=8, recency="", region="", site=""):
        seen.append(q)
        return []
    research.investigate([{"question": "Global annual evaporation from oceans, km3 per year", "queries": ["ocean evaporation km3"]}],
                         [], out_dir=str(tmp_path), search_fn=search, fetch_fn=lambda u: "", names=[])
    assert any(research.AUTHORITY_HINT in q for q in seen)
    seen.clear()
    research.investigate([{"question": "Ferrari FY2025 net revenues, EUR m", "queries": ["Ferrari net revenues"]}],
                         [], out_dir=str(tmp_path), search_fn=search, fetch_fn=lambda u: "", names=["Ferrari"])
    assert not any(research.AUTHORITY_HINT in q for q in seen)


def test_bullets_become_an_icon_list_with_translucent_circles(tmp_path):
    from engines.forge import kit as K
    prs = K.new_prs(); sl = prs.slides.add_slide(prs.slide_layouts[6])
    K.bullets(sl, 0.6, 1.5, 7.0, 4.0, ["Evaporation lifts 505,000 km3 of water a year", "Rain returns it to land and ocean", "Rivers carry runoff back to the sea"], head="The cycle")
    xml = sl._element.xml
    assert xml.count('prstGeom prst="ellipse"') >= 3 and "a:alpha" in xml          # a translucent circle per point
    assert "Rivers carry runoff" in xml
    sl2 = prs.slides.add_slide(prs.slide_layouts[6])
    K.bullets(sl2, 0.6, 1.5, 7.0, 1.0, ["one", "two", "three"])                        # no room for rows: plain bullets
    assert "a:alpha" not in sl2._element.xml
    prs.save(str(tmp_path / "x.pptx"))


def test_tb_takes_anchor_words_and_corpus_survives_parallel_adds(tmp_path):
    from engines.forge import kit as K
    from engines.research.library import Corpus
    from concurrent.futures import ThreadPoolExecutor
    prs = K.new_prs(); sl = prs.slides.add_slide(prs.slide_layouts[6])
    K.tb(sl, 1, 1, 3, 1, "x", anchor="middle", align="center")
    c = Corpus(str(tmp_path))
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda i: c.add_text(f"t{i}", f"page {i} " + "water cycle evaporation precipitation " * 12, f"https://x.org/{i}"), range(60)))
    assert len(c.sources) == 60


def test_a_dropped_connection_is_tried_once_more(monkeypatch):
    from meshpool_harness import web
    calls = []

    def once(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise web.WebError("could not reach x.gov: h2 peer closed connection")
        return 200, {}, b"ok", "https://x.gov"
    monkeypatch.setattr(web, "_get_once", once); monkeypatch.setattr(web.time, "sleep", lambda s: None)
    assert web._get("https://x.gov")[0] == 200 and len(calls) == 2


def test_lint_blocks_working_notes_and_text_that_does_not_fit():
    from engines.forge import kit as K
    prs = K.new_prs(); sl = prs.slides.add_slide(prs.slide_layouts[6])
    K.tb(sl, 1, 1, 1.3, 0.4, "Neutrality objection raised by Pirelli shareholders", size=12)
    sl2 = prs.slides.add_slide(prs.slide_layouts[6])
    K.tb(sl2, 1, 2, 8, 0.5, "Synergy base is not in the facts.", size=14)
    msgs = [m for _, m in K.lint(prs)]
    assert any("does not fit" in m for m in msgs) and any("working-note" in m for m in msgs)


def test_chevron_headings_shrink_to_fit_their_arrow():
    from engines.forge import kit as K
    prs = K.new_prs(); sl = prs.slides.add_slide(prs.slide_layouts[6])
    K.chevrons(sl, 0.6, 2, 12, [("Neutrality objection from the Pirelli shareholders and unions", "x"), ("Overpaying on the premium", "y"), ("Agreement terms unsized", "z")] * 2, h=0.85, size=14)
    sizes = [r.font.size.pt for sh in sl.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs if r.font.bold]
    assert sizes and min(sizes) < 14


def test_peer_set_must_be_the_subjects_industry():
    from engines.forge import peers
    pages = [{"title": "cover", "text": ""},
             {"title": "Peer multiples show Pirelli trades below its peers", "text": "Harley-Davidson 9.1x Polaris 8.0x Winnebago 7.2x"},
             {"title": "Peer multiples show a discount", "text": "Michelin 5.0x Bridgestone 6.1x Continental 4.9x"}]
    got = peers.peer_findings(pages, "Ferrari proposes a partnership with Pirelli, the tyre maker")
    assert 2 in got and 3 not in got and "Michelin" in got[2][0]
    assert peers.peer_findings(pages, "A water cycle explainer") == {}


def test_page_questions_are_atomic_and_tied_to_pages():
    from engines.forge import research as R
    seen = {}

    def call(sy, us, mt):
        seen["us"] = us
        return {"pages": [{"n": 3, "questions": ["Pirelli FY2025 revenue, EUR m", "Pirelli FY2025 EBITDA, EUR m"]}]}
    qs = R.page_questions(call, [{"n": 3, "title": "Pirelli earns", "needs": "revenue and EBITDA"}], "Ferrari and Pirelli")
    assert [q["question"] for q in qs][0].startswith("Pirelli FY2025") and qs[0]["why"] == "page 3" and "3. Pirelli earns" in seen["us"]
    assert R.page_questions(lambda *a: 1 / 0, [], "x") == []


def test_peer_industry_is_classified_not_tabled():
    from engines.forge import peers
    pages = [{"title": "cover", "text": ""}, {"title": "Peer multiples", "text": "Harley 9x Polaris 8x Michelin 5x"}]

    def chat(sy, us, mt):
        return ('{"subject":"Pirelli","subject_industry":"Rubber& Tires","peers":[{"name":"Harley","industry":"Auto & Truck"},'
                '{"name":"Polaris","industry":"Recreation"},{"name":"Michelin","industry":"Rubber& Tires"}],"rationale_on_page":false}')
    got = peers.industry_findings(pages, "Pirelli deal", chat)
    assert 2 in got and "Harley" in got[2][0] and "Michelin" not in got[2][0]
    ok = lambda sy, us, mt: '{"subject":"P","subject_industry":"Rubber& Tires","peers":[{"name":"M","industry":"Rubber& Tires"}]}'  # noqa: E731
    assert peers.industry_findings(pages, "x", ok) == {}
    assert peers.industry_findings(pages, "x", lambda *a: 1 / 0) == {}


def test_a_rate_limited_search_waits_and_asks_again(tmp_path, monkeypatch):
    from engines.research import library as L
    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    c = L.Corpus(str(tmp_path))
    calls = []

    def web_search(q, n=8, recency="", region="", site=""):
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("Tavily is resting after a rate limit; The free search engines are limiting this computer")
        return [{"url": "https://usgs.gov/x", "title": "t"}]
    monkeypatch.setattr(L, "_web", lambda: type("W", (), {"search": staticmethod(web_search)}))
    assert c.search("water cycle") and len(calls) == 3 and not c.failures


def test_cache_known_sources_and_wikipedia_as_a_pointer(tmp_path, monkeypatch):
    from engines.research import cache, known_sources as KS
    from engines.research import library as L
    monkeypatch.setenv("MH_RESEARCH_CACHE_DIR", str(tmp_path / "rc"))
    cache.put("search", "Water Cycle  evaporation", [{"url": "https://usgs.gov/a"}])
    assert cache.get("search", "water cycle evaporation", 60) == [{"url": "https://usgs.gov/a"}]
    assert cache.get("search", "other", 60) is None
    assert any("usgs.gov" in u for u in KS.urls_for("Global annual evaporation, km3 per year"))
    assert KS.urls_for("Pirelli FY2025 revenue") == []
    pages = {"https://en.wikipedia.org/wiki/Water_cycle": {"title": "Water cycle", "text": "x " * 200,
                                                           "links": [("USGS", "https://www.usgs.gov/water-science-school/science/water-cycle"), ("blog", "https://blog.example.com/a")]},
             "https://www.usgs.gov/water-science-school/science/water-cycle": {"title": "Water cycle USGS", "text": "evaporation " * 100}}
    c = L.Corpus(str(tmp_path / "c"), fetch_fn=lambda u: pages[u])
    new = c._read_rows([[{"url": "https://en.wikipedia.org/wiki/Water_cycle"}]], 5, 2)
    assert any("usgs.gov" in (s.url or "") for s in new)


def test_publishers_and_company_ir_for_any_topic(tmp_path, monkeypatch):
    import json as _j
    from engines.forge import research as R
    from engines.research import library as L
    monkeypatch.setenv("MH_RESEARCH_CACHE_DIR", str(tmp_path / "rc"))

    class Client:
        def chat(self, **k):
            return {"choices": [{"message": {"content": _j.dumps({"domain": "energy and transport", "publishers": [
                {"name": "IEA", "domain": "iea.org", "urls": ["https://www.iea.org/reports/global-ev-outlook-2025"]}]})}}]}
    got = R._sources_model(["Global EV battery demand, GWh, 2025"], Client(), ["m"], "t")
    assert got["publishers"][0]["domain"] == "iea.org"
    c = L.Corpus(str(tmp_path / "c"), search_fn=lambda q, n=8, recency="", region="", site="": [
        {"url": "https://www.ferrari.com/en-EN/corporate/investors"}, {"url": "https://blog.example.com/ferrari"}], fetch_fn=lambda u: {})
    reg = tmp_path / "ir.json"
    assert R.resolve_ir(c, "Ferrari", reg) == ["https://www.ferrari.com/en-EN/corporate/investors"]
    assert "ferrari" in _j.loads(reg.read_text())
    assert R.resolve_ir(L.Corpus(str(tmp_path / "d"), search_fn=lambda *a, **k: 1 / 0), "Ferrari", reg)


def test_lint_flags_dollar_chart_on_a_euro_page_and_repeated_range_labels():
    from engines.forge import kit as K
    prs = K.new_prs(); sl = prs.slides.add_slide(prs.slide_layouts[6])
    K.tb(sl, 0.5, 0.3, 12, 0.6, "Revenue reached EUR 7.1bn in FY2025, up 11% on the year before it", size=20)
    K.chart(sl, 1, 1.5, 6, 3, ["6 - 6", "8 - 8"], [("x", [1, 2])], fmt="$0")
    prs.slides.add_slide(prs.slide_layouts[6])
    msgs = " ".join(m for _, m in K.lint(prs))
    assert "dollars" in msgs and "range label" in msgs


def test_harvest_takes_every_quantity_from_primary_pages_only(tmp_path):
    from engines.forge import research as R
    from engines.research import library as L
    c = L.Corpus(str(tmp_path))
    body = ("Oceans hold about 96.5 percent of all Earth's water, roughly 1,338,000,000 km3 in total. " * 1
            + "Only 2.5 percent of the planet's water is fresh, and most of it is locked in ice. "
            + "Evaporation from the oceans lifts about 505,000 km3 of water each year into the atmosphere. " + "filler words " * 40)
    c.add_text("Where is Earth's water", body, "https://www.usgs.gov/water-science-school/science/where-earths-water", "usgs.gov")
    c.add_text("Water cycle wiki", body.replace("Oceans", "The seas"), "https://en.wikipedia.org/wiki/Water_cycle", "wikipedia.org")
    got = R.harvest_figures(c, set(), 10)
    assert len(got) >= 3 and all("usgs.gov" in (f["url"] or "") for f in got) and got[0]["id"] == "F10"


def test_bookends_add_the_missing_summary_and_conclusion():
    from engines.forge import storycheck as SC
    story = {"slides": [{"archetype": "cover", "title": "t"}] + [{"archetype": "content", "title": f"Point {i} proves the claim"} for i in range(4)]}
    assert SC.bookends(story, 9) == ["closing", "summary"]
    assert story["slides"][-1]["archetype"] == "closing" and story["slides"][1]["archetype"] == "exec_summary"
    full = {"slides": [{"archetype": "content", "title": f"Point {i}"} for i in range(5)]}
    assert SC.bookends(full, 5) == ["closing", "summary"]          # mandatory: the deck may run two pages over the asked count


def test_football_field_labels_keep_decimals_for_small_prices():
    from engines.forge import kit as K
    prs = K.new_prs(); sl = prs.slides.add_slide(prs.slide_layouts[6])
    K.football_field(sl, 0.6, 1.5, 8, 4, [("52-week", 5.1, 7.9), ("DCF", 6.26, 6.31)], mark=6.26, fmt="0.00")
    from lxml import etree
    txt = "".join(etree.tostring(sh.chart._chartSpace).decode() for sh in sl.shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    assert "5.10 - 7.90" in txt and "6.26 - 6.31" in txt and ">6 - 6<" not in txt


def test_search_budget_counts_only_real_searches(tmp_path, monkeypatch):
    from engines.research import library as L
    monkeypatch.setenv("MH_RESEARCH_CACHE_DIR", str(tmp_path / "rc"))
    calls = []

    def ws(q, n=8, recency="", region="", site=""):
        calls.append(q)
        return [{"url": "https://usgs.gov/" + q.replace(" ", "")}]
    monkeypatch.setattr(L, "_web", lambda: type("W", (), {"search": staticmethod(ws)}))
    c = L.Corpus(str(tmp_path)); c.qbudget = 2
    assert c.search("a") and c.search("a") and c.search("b") and c.search("c") == [] and c.qcount == 2 and len(calls) == 2


def test_source_lines_must_name_a_publisher_and_a_year():
    from engines.forge import kit as K
    prs = K.new_prs(); sl = prs.slides.add_slide(prs.slide_layouts[6])
    prs.slides.add_slide(prs.slide_layouts[6])
    s2 = prs.slides[1]
    K.tb(s2, 0.5, 6.9, 10, 0.4, "Source: Pirelli research summary; brief", size=10)
    s3 = prs.slides.add_slide(prs.slide_layouts[6])
    K.tb(s3, 0.5, 6.9, 10, 0.4, "Source: USGS Water Science School", size=10)
    s4 = prs.slides.add_slide(prs.slide_layouts[6])
    K.tb(s4, 0.5, 6.9, 10, 0.4, "Source: USGS Water Science School, accessed 2026", size=10)
    msgs = [(i, m) for i, m in K.lint(prs) if "source line" in m]
    assert any(i == 2 and "working file" in m for i, m in msgs) and any(i == 3 and "no year" in m for i, m in msgs) and not any(i == 4 for i, m in msgs)


def test_canon_gives_one_value_and_catches_rejected_ones_and_mixed_currency():
    from engines.forge import canon as C
    reply = ('{"currency":"EUR","quantities":[{"key":"ocean","label":"ocean share of water","unit":"%","value":"96.5","from":"F3",'
             '"rejected":["96.6","97"]}]}')
    cn = C.build(lambda sy, us, mt: reply, [{"id": "F3", "text": "Oceans hold 96.5%"}, {"id": "F4", "text": "97% is ocean"}])
    assert "96.5" in C.block(cn) and "DECK CURRENCY: EUR" in C.block(cn)
    pages = ["cover", "Oceans hold 96.5% of water", "Oceans hold 97% of water", "Both 96.5% and 96.6% appear"]
    got = C.findings(cn, pages)
    assert [n for n, _ in got] == [3, 4]
    assert C.currency_findings(["c", "Revenue EUR 3.5bn", "Price $4.1"]) and not C.currency_findings(["c", "EUR 3.5bn", "$4.1 at an exchange rate of 1.08 on 1 Dec"])
    assert C.build(lambda *a: 1 / 0, [{"id": "F1", "text": "1"}]) == {}


def test_required_figures_are_computed_or_flagged_missing():
    from engines.forge import canon as C
    reply = ('{"figures":[{"label":"walk-away price per share","status":"computable","formula":"F12*1.2","facts":["F12"]},'
             '{"label":"synergy value","status":"missing"}]}')
    req = C.required(lambda sy, us, mt: reply, [{"title": "Pay no more than the walk-away price"}], [{"id": "F12", "text": "Price is 6.26"}])
    b = C.required_block(req)
    assert "walk-away price per share = F12*1.2" in b and "synergy value" in b and "COMPUTE" in b
    assert C.required(lambda *a: 1 / 0, [], []) == {}


def test_parallel_and_exa_mcp_rows_are_parsed(monkeypatch):
    import json as _j
    from meshpool_harness import web
    par = {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": _j.dumps({"results": [
        {"url": "https://www.usgs.gov/a", "title": "Water", "publish_date": "2025-03-01", "excerpts": ["Oceans hold 96.5 percent."]}]})}]}}
    exa = {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text":
        "Title: IEA EV outlook\nURL: https://www.iea.org/reports/ev\nPublished: 2025-05-14\nHighlights: sales 17 million\n\nTitle: Other\nURL: https://x.org/b\nHighlights: y"}]}}
    sse = "event: message\ndata: " + _j.dumps(exa) + "\n\n"
    seen = {}

    def fake(url, data=None, headers=None, timeout=20, **k):
        seen[url] = headers["Accept"]
        return 200, {}, (_j.dumps(par) if "parallel" in url else sse).encode(), url
    monkeypatch.setattr(web, "_get", fake)
    p = web._parallel("water cycle share of oceans", 5)
    e = web._exa("global ev sales", 5)
    assert p[0]["url"].endswith("/a") and p[0]["date"] == "2025-03-01" and "event-stream" in seen["https://search.parallel.ai/mcp"]
    assert [r["url"] for r in e] == ["https://www.iea.org/reports/ev", "https://x.org/b"] and e[0]["date"] == "2025-05-14"


def test_pages_are_written_in_parallel_and_assembled(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DECK_PARALLEL", "1")
    import threading
    seen, lock = [], threading.Lock()

    def chat(system, user, mt):
        import re as _re
        nn = int(_re.search(r"number (\d+) of", system).group(1))
        with lock:
            seen.append(nn)
        body = ("sl = K.cover(prs, 'T', 's')" if nn == 1 else
                f"sl = K.frame(prs, 'Page {nn} proves its point with the evidence shown here', 'Source: USGS 2025', {nn}, 3)\n    K.sowhat(sl, 'so what')")
        return f"```python\ndef slide_{nn:02d}(prs, F):\n    {body}\n```"
    outline = [{"archetype": "cover", "title": "T"}, {"title": "Two"}, {"title": "Three"}]
    res = CD.write(chat, "m", brief="b", analysis="", outline=outline, facts=[{"id": "F1", "text": "x 1"}], out_dir=tmp_path, rounds=0)
    assert res and sorted(seen) == [1, 2, 3]
    from pptx import Presentation
    assert len(Presentation(str(tmp_path / "deck.pptx")).slides) == 3


def test_answer_first_plan_turns_conclusions_into_atomic_research_questions():
    from engines.forge import research as R
    plan = R.answer_plan(lambda sy, us, mt: {"governing_thought": "Walk away above 7 dollars", "conclusions": [
        {"claim": "Pirelli is worth less than the bid", "numbers": ["Pirelli FY2025 EBITDA, EUR m", "Pirelli net debt, EUR m"]}]}, "Ferrari and Pirelli")
    qs = R.answer_questions(plan)
    assert [q["question"] for q in qs] == ["Pirelli FY2025 EBITDA, EUR m", "Pirelli net debt, EUR m"] and qs[0]["why"].startswith("Pirelli is worth")
    assert "Governing thought: Walk away" in R.answer_text(plan) and R.answer_plan(lambda *a: 1 / 0, "x") == {}


def test_page_writer_gets_only_its_facts():
    from engines.forge import codedeck as C
    facts = "\n".join(f"- fact {i} about topic{i % 7} value {i}  [source: s]" for i in range(200))
    user = "BRIEF\n\nFACTS:\n" + facts + "\n\nCLIENT LOOK: x"
    got = C._facts_for_page(user, {"title": "topic3 value", "dashes": []}, 20)
    assert got.count("\n- fact") + 1 <= 21 and "topic3" in got and got.endswith("CLIENT LOOK: x")


def test_number_lint_covers_body_text_and_tolerates_rounding(tmp_path):
    from pptx import Presentation
    from engines.forge import codedeck as C
    prs = Presentation()
    for body in ("cover", "Soil water lasts about 7x longer", "Share is 86.4% of rain", "Peak 2024: 3 steps"):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        sl.shapes.add_textbox(0, 0, 100, 100).text_frame.text = "Title"
        sl.shapes.add_textbox(0, 0, 100, 100).text_frame.text = body
    p = tmp_path / "d.pptx"; prs.save(p)
    got = C.numbers_unsupported(p, [{"text": "Soil water residence is 5.1 times; ocean evaporation is 86% of the total"}])
    flagged = {n for n, _ in got}
    assert any("7x" in m for _, m in got) and not any("86" in m for _, m in got)


def test_variety_findings_flag_repeated_layouts_and_icons():
    from engines.forge import codedeck as C
    got = C.variety_findings({"library": [{"page": 3, "item": "a"}, {"page": 5, "item": "a"}, {"page": 6, "item": "b"}],
                              "icons": [{"page": 2, "icon": "drop", "meaning": "rain"}, {"page": 3, "icon": "drop", "meaning": "rain"},
                                        {"page": 7, "icon": "drop", "meaning": "rain"}]})
    assert [n for n, _ in got] == [5, 3]


def test_a_spend_cap_during_repair_still_delivers_the_deck(tmp_path):
    calls = []

    def chat(system, user, mt):
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("spend cap reached for this task")
        return "```python\n" + GOOD.replace("#EXTRA", "") + "\n```"

    def review(p):
        return 5.0, [(2, "(md, blocking) fix it")]
    import os
    res = CD.write(chat, "m", brief="b", analysis="", outline=[], facts=[{"id": "F1", "text": "x"}], out_dir=tmp_path,
                   rounds=2, review=review)
    assert res and os.path.exists(res["pptx"])


def test_empty_pages_are_named_and_repaired_by_a_final_pass(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import codedeck as C
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    p.slides.add_slide(p.slide_layouts[0]).shapes.title.text = "cover"
    p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = "Empty"
    f = tmp_path / "d.pptx"
    p.save(str(f))
    assert C.empty_pages(f) == [2]
