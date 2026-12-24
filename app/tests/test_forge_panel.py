"""The senior partner and the MD inside the deck build (engines/forge/critics.py, research.py, build.py): the
storyboard loop with research before any slide is written, the deck loop that routes each issue to the step that
fixes it, keeps the best version, reports honestly when the reviewers cannot run, and holds the slide count."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.forge import build as B, critics as C, research as RS  # noqa: E402
from engines.forge.common import load_rules  # noqa: E402
from engines.review import personas as P  # noqa: E402

BRIEF = ("Make a 4-slide deck on Northwind's regional growth for the board.\n"
         "Facts\n- North revenue $120m, South $90m, East $60m in 2025\n- North grew 18% in 2025\n"
         "- Group margin was 14% in 2025")
GOOD = {"partner": {"storyboard": {"answer": 9, "storyline": 9, "evidence": 9, "visual_plan": 9},
                    "deck": {"storyline": 9, "proof": 9, "visuals": 9, "craft": 9, "language": 9}},
        "md": {"storyboard": {"deal_logic": 9, "sourcing": 9, "risk": 9},
               "deck": {"accuracy": 9, "sourcing": 9, "consistency": 9, "rigour": 9, "honesty": 9, "polish": 9}}}


def _scores(who, target, v):
    return {k: v for k in GOOD[who][target]}


def _plan(extra=None):
    sl = [{"node": "0", "title": "Northwind regional growth", "archetype": "cover"},
          {"node": "1.1", "section": "Growth", "title": "North revenue reached $120m in 2025", "archetype": "bar_takeaway",
           "visual": "bar chart", "evidence": ["F1"]},
          {"node": "1.2", "section": "Growth", "title": "North grew 18% in 2025", "archetype": "column_trend",
           "visual": "column chart", "evidence": ["F2"]},
          {"node": "2.1", "section": "Margin", "title": "Group margin held at 14% in 2025", "archetype": "bar_takeaway",
           "visual": "benchmark bars", "evidence": ["F3"]}]
    return {"governing_thought": "North drives the growth", "slides": sl + (extra or [])}


def _slide_body(x):
    if x["archetype"] == "cover":
        return dict(x, subtitle="Board", date="November 2026")
    return dict(x, subtitle="Revenue by region, $m, 2025", takeaway={"text": "North leads growth", "prov": ["F1"]},
                chart={"kind": "bar", "categories": ["East", "North", "South"],
                       "series": [{"name": "Revenue", "values": [60, 120, 90]}], "unit": "$m"},
                bullets=[{"text": "North revenue was $120m, the largest of the three regions this year", "prov": ["F1"]},
                         {"text": "South revenue was $90m and East revenue was $60m in the same year", "prov": ["F1"]}],
                source={"text": "Company data", "prov": ["F1"]})


class Stub:
    """Writer, storyline and reviewers in one: `reviewer(who, target, material, n)` gives each reply."""

    def __init__(self, reviewer, story=None, replan=None, deck_replan=None, fix=None):
        self.reviewer, self.story, self.replan, self.deck_replan, self.fix = reviewer, story, replan, deck_replan, fix
        self.calls = {"partner": {"storyboard": 0, "deck": 0}, "md": {"storyboard": 0, "deck": 0}}
        self.content, self.fixes, self.models = {}, [], []

    def chat(self, *, model, messages, **kw):
        sys_, user = messages[0]["content"], messages[-1]["content"]
        text = " ".join(p.get("text", "") for p in user if isinstance(p, dict)) if isinstance(user, list) else user
        if "You are reviewing" in sys_:
            who = "partner" if "senior partner" in sys_ else "md"
            target = "storyboard" if "STORYBOARD" in sys_ else "deck"
            self.calls[who][target] += 1
            self.models.append(model)
            body = self.reviewer(who, target, text, self.calls[who][target])
            if isinstance(body, Exception):
                raise body
        elif sys_.startswith("REVISION"):
            body = self.replan()
        elif "engagement manager at a top strategy firm" in sys_:
            body = self.story or _plan()
        elif "raised storyline issues" in sys_:
            body = self.deck_replan()
        elif "Fix this one consulting slide" in sys_:
            self.fixes.append(text)
            body = json.loads(text.split("Slide:\n", 1)[1].split("\n\nFacts", 1)[0])
            if self.fix:
                body = self.fix(body)
        elif "ONE consulting slide" in sys_:
            x = json.loads(text.split("This slide: ", 1)[1].split("\n\nFacts", 1)[0])
            self.content[x["node"]] = text
            body = _slide_body(x)
        elif "You revise a consulting storyboard" in sys_:
            body = json.loads(text.split("Storyboard:\n", 1)[1])
        else:
            body = {"edits": []}
        return {"choices": [{"message": {"content": json.dumps(body)}}]}


@pytest.fixture
def live(monkeypatch, tmp_path):
    """Reviewers on for stub clients, fake page images (no LibreOffice render for the reviewer), one rule round."""
    from PIL import Image
    monkeypatch.setattr(B, "_review_on", lambda client, rules: True)

    def pngs(pptx, out_dir, width):
        from pptx import Presentation
        out = []
        for i in range(1, len(Presentation(pptx).slides) + 1):
            p = tmp_path / f"page{i}.png"
            Image.new("RGB", (8, 5), "white").save(p)
            out.append((i, p))
        return out
    monkeypatch.setattr(C, "deck_pngs", pngs)
    monkeypatch.setenv("MH_DECK_PROFILE", "full")        # these tests drive the multi-round loop; the fast one has its own
    rules = load_rules()
    rules["repair"]["max_rounds"] = 0
    # 0.0.33: the review panel is off by default (the builder does the work); these tests drive the loop itself
    per = rules.setdefault("review", {}).setdefault("personas", {})
    per["max_review_rounds"], per["max_storyboard_rounds"] = 3, 2
    return rules


def _signoff(who, target, text, n):
    return {"scores": _scores(who, target, 9), "headline": "Ready"}


def test_storyboard_loop_researches_replans_and_new_facts_reach_the_writer(live, tmp_path, monkeypatch):
    asked = []

    def investigate(qs, facts, **kw):
        asked.extend(q["question"] for q in qs)
        f = {"id": f"F{RS.next_fact_no(facts)}", "text": "Northwind backlog was $300m at end-2025 "
             "(Source: example.com, Annual report; https://example.com/ar)", "url": "https://example.com/ar"}
        return {"facts": [f], "questions": [{"question": qs[0]["question"], "status": "found", "facts": [f["id"]],
                                             "sources": [f["url"]]},
                                            {"question": qs[1]["question"], "status": "nothing found", "facts": [],
                                             "sources": []}], "seconds": 0.1}
    monkeypatch.setattr(RS, "investigate", investigate)
    monkeypatch.setattr(RS, "network_ok", lambda timeout=3.0: True)

    def reviewer(who, target, text, n):
        if target == "deck":
            return _signoff(who, target, text, n)
        if "F4:" not in text:                                  # round 1: the backlog is missing
            return {"scores": _scores(who, target, 6), "headline": "No backlog",
                    "issues": [{"severity": "major", "scope": "research", "where": "slide 3",
                                "issue": "growth claim has no forward evidence", "fix": "Find Northwind's 2025 backlog"}],
                    "research_requests": [{"question": "What was Northwind's backlog at end-2025?", "why": "proves growth"}]}
        return _signoff(who, target, text, n)

    replanned = _plan([{"node": "2.2", "title": "One slide too many", "archetype": "bar_takeaway", "evidence": ["F3"]}])
    replanned["slides"][2] = dict(replanned["slides"][2], title="Backlog of $300m underpins North's growth",
                                  evidence=["F2", "F4"])
    stub = Stub(reviewer, replan=lambda: replanned)
    res = B.build(BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=live, task_id="t", density="balanced", research=True)

    sb = json.loads((tmp_path / "storyboard.json").read_text())
    assert [r["signed_off"] for r in sb["rounds"]] == [False, True]
    assert sb["rounds"][0]["research"]["facts"][0]["id"] == "F4" and sb["rounds"][0]["replanned"]
    assert "What was Northwind's backlog at end-2025?" in asked and "Find Northwind's 2025 backlog" in asked
    assert "F4: Northwind backlog was $300m" in stub.content["1.2"]      # the new fact reaches the content call
    assert "https://example.com/ar" in stub.content["1.2"]
    rep = res["panel"]
    assert rep["storyboard"]["signed_off"] and rep["storyboard"]["rounds"][0]["new_facts"] == ["F4"]
    assert rep["storyboard"]["rounds"][0]["research"][1]["status"] == "nothing found"   # recorded, not invented
    assert rep["status"] == "signed_off" and rep["deck"]["rounds"][0]["signed_off"]
    from pptx import Presentation
    assert len(Presentation(res["pptx"]).slides) == 4                    # the extra planned slide was cut
    qa = json.loads((tmp_path / "qa.json").read_text())
    assert qa["panel"]["research"]["steps"][0]["new_facts"][0]["id"] == "F4"
    from engines.forge.engine import panel_sentence
    s = panel_sentence(rep)
    assert "Storyboard: 2 review rounds" in s and "Senior partner 9.0/10 signs off; MD 9.0/10 signs off" in s


def test_deck_loop_routes_content_layout_and_storyline_and_stops_on_signoff(live, tmp_path):
    def reviewer(who, target, text, n):
        if target == "storyboard" or n >= 2:
            return _signoff(who, target, text, n)
        if who == "partner":
            return {"scores": _scores(who, target, 7), "headline": "Not yet", "issues": [
                {"severity": "major", "scope": "content", "where": "slide 2", "issue": "title not proved",
                 "fix": "state the 18% growth on the page"},
                {"severity": "major", "scope": "layout", "where": "slide 3", "issue": "bars are not sorted",
                 "fix": "sort the bars largest first"},
                {"severity": "major", "scope": "layout", "where": "slide 4", "issue": "the page is half empty",
                 "fix": "add a stats part"},
                {"severity": "major", "scope": "storyline", "where": "slides 3-4",
                 "issue": "margin should come before growth rate", "fix": "swap slides 3 and 4"}]}
        return {"scores": _scores(who, target, 7), "issues": [
            {"severity": "blocking", "scope": "data", "where": "slide 2", "issue": "the $120m is not dated",
             "fix": "say 2025"}]}

    swap = {"slides": [{"from": [1], "title": "Northwind regional growth", "archetype": "cover"},
                       {"from": [2], "title": "North revenue reached $120m in 2025", "archetype": "bar_takeaway"},
                       {"from": [4], "title": "Group margin held at 14% in 2025", "archetype": "bar_takeaway"},
                       {"from": [3], "title": "North grew 18% in 2025", "archetype": "column_trend"}]}
    stub = Stub(reviewer, deck_replan=lambda: swap)
    res = B.build(BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=live, task_id="t", density="balanced")

    rv = json.loads((tmp_path / "review.json").read_text())
    assert [r["signed_off"] for r in rv["rounds"]] == [False, True] and stub.calls["partner"]["deck"] == 2
    act = rv["rounds"][0]["actions"]
    assert act["storyline"]["status"] == "applied"
    assert act["layout_fixed"] == {"4": "bars sorted largest first"}       # old slide 3, now 4: deterministic
    fixed_text = "\n".join(stub.fixes)
    assert "[review] (partner, major, content) title not proved" in fixed_text
    assert "[review] (md, blocking, data) the $120m is not dated" in fixed_text
    assert "the page is half empty" in fixed_text and "pick an archetype" in fixed_text   # layout -> writer
    slides = json.loads((tmp_path / "slides.json").read_text())
    assert [s["title"] for s in slides][2:] == ["Group margin held at 14% in 2025", "North grew 18% in 2025"]
    assert slides[3]["chart"]["categories"] == ["North", "South", "East"]
    assert len(slides) == 4 and res["panel"]["status"] == "signed_off"


def test_a_worse_round_is_reverted_to_the_best_slides(live, tmp_path):
    def reviewer(who, target, text, n):
        if target == "storyboard":
            return _signoff(who, target, text, n)
        if n == 1:
            return {"scores": _scores(who, target, 7.5), "issues": [
                {"severity": "major", "scope": "content", "where": "slide 2", "issue": "so-what missing",
                 "fix": "add the implication"}]}
        return {"scores": _scores(who, target, 6), "issues": [
            {"severity": "major", "scope": "content", "where": "slide 2", "issue": "worse now", "fix": "undo"}]}

    stub = Stub(reviewer, fix=lambda s: dict(s, title="A worse title nobody asked for"))
    B.build(BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=live, task_id="t", density="balanced")
    rv = json.loads((tmp_path / "review.json").read_text())
    assert [r["score"] for r in rv["rounds"]] == [7.5, 6.0]   # one round without a gain ends the loop (max_stall 1): later rounds only resample
    assert rv["rounds"][1]["reverted_to"] == 1 and rv["kept_round"] == 1
    slides = json.loads((tmp_path / "slides.json").read_text())
    assert slides[1]["title"] == "North revenue reached $120m in 2025"    # the best version, not the last
    assert "[REVIEW] Senior partner and MD (major, content): so-what missing Fix: add the implication" in \
        slides[1]["_qa"] and "[REVIEW]" not in slides[1].get("notes", "")   # qa.json, never the notes (0.0.19)
    qa = json.loads((tmp_path / "qa.json").read_text())
    assert qa["panel"]["status"] == "revise" and [r["score"] for r in qa["panel"]["deck"]["rounds"]] == [7.5, 6.0]


def test_reviewers_that_cannot_run_are_reported_not_scored(live, tmp_path):
    stub = Stub(lambda *a: RuntimeError("HTTP 401: Invalid or missing API key"))
    res = B.build(BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=live, task_id="t", density="balanced")
    rep = res["panel"]
    assert rep["status"] == "not_run" and rep["line"].startswith("Senior partner and MD could not review the deck")
    assert "refused the key" in rep["line"] and "/10" not in rep["line"]
    assert rep["deck"]["rounds"][0]["score"] is None and len(rep["deck"]["rounds"]) == 1
    assert len(rep["storyboard"]["rounds"]) == 1 and rep["storyboard"]["rounds"][0]["score"] is None
    assert stub.calls["partner"]["storyboard"] == 1                      # a refused key stops the model chain
    qa = json.loads((tmp_path / "qa.json").read_text())
    assert qa["panel"]["status"] == "not_run" and qa["panel"]["deck"]["rounds"][0]["why_not_run"] == \
        "the model gateway refused the key"
    from engines.forge.engine import panel_sentence
    s = panel_sentence(rep)
    assert "could not run (the model gateway refused the key)" in s and "no review score" in s


def test_a_review_nobody_planned_is_not_said_to_have_failed():
    """24 Dec 2026: rules.yaml plans no deck review, and the answer to every deck said its reviewers did not answer."""
    from engines.forge.engine import panel_sentence
    rep = B.panel_report({"rounds": [], "why_no_research": "no network"}, [], None, [], True, False)
    assert rep["status"] == "off" and panel_sentence(rep) == ""


def test_the_slide_count_holds_when_a_replan_adds_slides():
    slides = [{"archetype": "cover", "title": "c"}, {"archetype": "grid", "title": "a"},
              {"archetype": "agenda", "title": "Agenda"}, {"archetype": "closing", "title": "z"}]
    locked = lambda i: slides[i]["archetype"] == "agenda"  # noqa: E731
    five = [{"from": [1]}, {"from": [2]}, {"from": [3]}, {"from": [], "title": "New", "archetype": "grid"}, {"from": [4]}]
    assert B.check_replan(five, slides, locked)[1].startswith("re-plan has 5 slides")
    merged = [{"from": [1]}, {"from": [2, 4]}, {"from": [3]}, {"from": [], "title": "x", "archetype": "grid"}]
    assert "closing slide must stay last" in B.check_replan(merged, slides, locked)[1]
    moved = [{"from": [1]}, {"from": [3]}, {"from": [2]}, {"from": [4]}]
    assert B.check_replan(moved, slides, locked)[1] == ""
    twice = [{"from": [1]}, {"from": [2]}, {"from": [2]}, {"from": [4]}]
    assert B.check_replan(twice, slides, locked)[1] == "re-plan uses a slide twice"
    gone = [{"from": [1]}, {"from": [2]}, {"from": [], "title": "x", "archetype": "grid"}, {"from": [4]}]
    assert "locked slide 3" in B.check_replan(gone, slides, locked)[1]


def test_research_takes_facts_only_from_passages_and_records_misses(tmp_path):
    page = ("Northwind Annual Report 2025. Northwind reported revenue of $270 million in 2025, up 12% from 2024. "
            "The order backlog stood at $300 million at the end of 2025, the highest in the company's history. "
            "Management expects the backlog to convert over the next two years.")
    search = lambda q, n, recency="", region="", site="": (  # noqa: E731
        [{"url": "https://ir.northwind.example/annual-report-2025", "title": "Annual report"}]
        if "backlog" in q.lower() else [])
    fetch = lambda url: {"title": "Northwind Annual Report 2025", "text": page * 2, "url": url, "date": "2026-02-01"}  # noqa: E731
    facts = [{"id": "F1", "text": "x 1"}, {"id": "F7", "text": "y 7"}, {"id": "W2", "text": "z"}]

    class Inventor:                                         # a model that adds a number the passage does not state
        def chat(self, *, model, messages, **kw):
            pid = messages[-1]["content"].split("[", 1)[1].split("]", 1)[0]
            return {"choices": [{"message": {"content": json.dumps({"facts": [
                {"passage": pid, "text": "The order backlog stood at $300 million at the end of 2025"},
                {"passage": pid, "text": "The order backlog stood at $450 million at the end of 2025"}]})}}]}
    res = RS.investigate(["What was Northwind's order backlog at the end of 2025?", "Zebra migration in Kenya"],
                         facts, client=Inventor(), models=["m"], out_dir=str(tmp_path), search_fn=search, fetch_fn=fetch)
    got = res["facts"]
    assert got[0]["id"] == "F8" and "$300 million" in got[0]["text"]           # the model's fact first
    assert not any("$450" in f["text"] for f in got)                           # the number the passage does not state
    assert all(any(w in page for w in (f["text"].split(" (Source")[0],)) for f in got)   # every fact is a sentence of the page
    assert [f["id"] for f in got] == [f"F{8 + i}" for i in range(len(got))]    # the harvest of the primary page follows, numbered on
    assert "https://ir.northwind.example/annual-report-2025" in got[0]["text"] and got[0]["url"]
    assert [q["status"] for q in res["questions"] if not q["question"].startswith("(harvest)")] == ["found", "nothing found"]
    again = RS.investigate(["What was Northwind's order backlog at the end of 2025?"], facts + got, client=Inventor(),
                           models=["m"], out_dir=str(tmp_path / "c"), search_fn=search, fetch_fn=fetch)
    assert again["facts"] == []                             # a later research step never re-adds the same fact
    plain = RS.investigate(["Northwind order backlog end of 2025"], facts, out_dir=str(tmp_path / "b"),
                           search_fn=search, fetch_fn=fetch)       # no model: deterministic sentence pick
    assert plain["facts"] and all("$300 million" in f["text"] or "$270 million" in f["text"] for f in plain["facts"])


def test_research_is_off_unless_allowed(monkeypatch):
    rules = load_rules()
    monkeypatch.setattr(RS, "network_ok", lambda timeout=3.0: True)
    assert RS.allowed(object(), rules, "brief")[0] is False                       # stub client
    assert RS.allowed(object(), rules, "brief", option=True)[0] is True
    assert RS.allowed(object(), rules, "Use only the facts provided.", option=None)[0] is False
    monkeypatch.setenv("MH_RESEARCH", "0")
    assert RS.allowed(object(), rules, "brief", option=True) == (False, "research off (MH_RESEARCH=0)")
    monkeypatch.delenv("MH_RESEARCH")
    monkeypatch.setattr(RS, "network_ok", lambda timeout=3.0: False)
    assert RS.allowed(object(), rules, "brief", option=True) == (False, "no network")
    q = RS.questions_from({"reviews": [{"persona": "md", "research_requests": [{"question": "Q one?"}] * 2}],
                           "issues": [{"scope": "research", "fix": "Find X", "issue": "x", "persona": "partner"},
                                      {"scope": "content", "fix": "no", "issue": "y"}]})
    assert [x["question"] for x in q] == ["Q one?", "Find X"]


def test_deck_pages_are_batched_and_each_persona_merged(tmp_path):
    from PIL import Image
    pngs = []
    for i in range(1, 9):
        p = tmp_path / f"p{i}.png"
        Image.new("RGB", (4, 3)).save(p)
        pngs.append((i, p))
    slides = [{"archetype": "grid", "title": f"T{i}"} for i in range(1, 9)]
    mats = C.deck_material(pngs, slides, 6)
    assert len(mats) == 2 and sum(1 for p in mats[0] if p["type"] == "image_url") == 6
    assert "Slide 7 [grid]: T7" in " ".join(p.get("text", "") for p in mats[1])

    class Two:
        def chat(self, *, model, messages, **kw):
            who = "partner" if "senior partner" in messages[0]["content"] else "md"
            first = "pages 1-6" in messages[1]["content"][0]["text"]
            v = 9 if first else 7
            body = {"scores": _scores(who, "deck", v),
                    "issues": [] if first else [{"severity": "major", "scope": "layout", "where": "slide 8",
                                                 "issue": "crowded", "fix": "cut"}]}
            return {"choices": [{"message": {"content": json.dumps(body)}}]}
    cfg = C.settings(load_rules())
    pn = C.deck_panel(Two(), "", slides, str(tmp_path), cfg, pngs=pngs)
    assert pn["batches"] == 2 and pn["scores"] == {"partner": 8.0, "md": 8.0}
    assert pn["signed_off"] and len(pn["issues"]) == 1     # a major issue does not block sign-off above the bar
    assert pn["issues"][0]["persona"] == "md, partner"
    assert C.verdict_line(pn) == "Senior partner 8.0/10 signs off; MD 8.0/10 signs off"


def test_verdict_line_reads_like_the_room():
    pn = {"reviews": [P.parse_review(json.dumps({"scores": {"storyline": 8.5, "proof": 8.5, "visuals": 8.5,
                                                            "craft": 8, "language": 8}}), "partner", "deck"),
                      P.parse_review(json.dumps({"scores": {"accuracy": 7, "sourcing": 8, "valuation": 8, "honesty": 8,
                                                            "polish": 8}, "issues": [
                          {"severity": "major", "scope": "data", "where": "slide 6", "issue": "Premium does not tie",
                           "fix": "recompute"}]}), "md", "deck")], "not_run": []}
    assert C.verdict_line(pn) == ("Senior partner 8.4/10 signs off; MD 7.7/10: revise, top issue: Premium does not tie "
                                  "(slide 6)")
    notes = C.review_notes(dict(pn, issues=P.merge_issues(pn["reviews"])), 8)
    assert notes == {6: ["[REVIEW] MD (major, data): Premium does not tie Fix: recompute"]}


def test_xbrl_facts_give_the_latest_reported_figures_with_their_filing_and_skip_stale_tags():
    from engines.forge.research import xbrl_facts
    tick = {"0": {"cik_str": 1769628, "ticker": "CRWV", "title": "CoreWeave, Inc."}}
    facts = {"facts": {"us-gaap": {
        "NetIncomeLoss": {"units": {"USD": [
            {"start": "2026-01-01", "end": "2026-09-30", "val": -2.08e9, "form": "10-Q", "filed": "2026-11-12", "accn": "0001769628-26-000300"},
            {"start": "2026-01-01", "end": "2026-06-30", "val": -1.37e9, "form": "10-Q", "filed": "2026-08-12", "accn": "x"}]}},
        "InterestExpense": {"units": {"USD": [
            {"start": "2024-01-01", "end": "2024-03-31", "val": 1e8, "form": "10-Q", "filed": "2024-05-01", "accn": "y"}]}}}}}
    out = xbrl_facts(["CoreWeave"], 7, ticker_map=tick, fetch=lambda cik: facts)
    assert [f["id"] for f in out] == ["F7"]
    assert "net income (loss) -$2.08B for the period 2026-01-01 to 2026-09-30 (10-Q filed 2026-11-12" in out[0]["text"]
    assert "interest expense" not in " ".join(f["text"] for f in out)          # a 2024 tag is not current


def test_only_the_facts_given_still_allows_sourced_research_when_the_brief_says_so():
    from engines.forge.research import NO_RESEARCH_RE as R
    assert not R.search("Use only the facts given and any sourced research.")
    assert R.search("Use only the facts given.") and R.search("Do not research.")


def test_review_revisions_go_to_the_whole_deck_in_one_pass_and_keep_numbers_tied(live, tmp_path):
    """Per-slide fixes broke what tied across pages and every live round scored lower; the reviewers' revisions now
    go to one call that rewrites the whole deck, and the per-slide writer is used only as a fallback."""
    def reviewer(who, target, text, n):
        if target == "storyboard" or n >= 2:
            return _signoff(who, target, text, n)
        return {"scores": _scores(who, target, 7), "issues": [
            {"severity": "blocking", "scope": "data", "where": "slide 2", "issue": "the $120m is not dated",
             "fix": "say 2025 on every slide that uses it"}]}
    seen = []

    class WholeDeck(Stub):
        def chat(self, *, model, messages, **kw):
            if "revising a whole consulting deck" in messages[0]["content"]:
                user = messages[-1]["content"]
                seen.append(user)
                deck = json.loads(user.split("Deck:\n", 1)[1].split("\n\nFacts:", 1)[0])
                for s in deck[1:]:
                    s["footnotes"] = list(s.get("footnotes") or []) + ["All figures are for 2025"]
                return {"choices": [{"message": {"content": json.dumps({"slides": deck})}}]}
            return super().chat(model=model, messages=messages, **kw)
    stub = WholeDeck(reviewer)
    B.build(BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=live, task_id="t", density="balanced")
    rv = json.loads((tmp_path / "review.json").read_text())
    act = rv["rounds"][0]["actions"]
    assert act["revision"] == "whole deck" and act["rewritten"] == [2, 3, 4]
    assert not any("[review]" in f for f in stub.fixes)                  # no review issue went slide by slide
    assert "the $120m is not dated" in seen[0]
    slides = json.loads((tmp_path / "slides.json").read_text())
    assert all("All figures are for 2025" in (s.get("footnotes") or []) for s in slides[1:]) and len(slides) == 4


def test_market_facts_give_price_range_beta_and_risk_free_rate_with_sources():
    from engines.forge import research as R
    t0, wk = 1_700_000_000, 7 * 86400
    idx = [100 * (1.01 if i % 2 else 0.995) ** i for i in range(60)]
    stock = [50.0]
    for i in range(1, 60):                                      # moves 2x the index every week
        stock.append(stock[-1] * (1 + 2 * (idx[i] / idx[i - 1] - 1)))

    def series(vals, step):
        return {"timestamp": [t0 + i * step for i in range(len(vals))], "indicators": {"quote": [{"close": vals}]}}

    def fetch(sym, rng, iv):
        if sym == "^GSPC":
            return series(idx, wk)
        if sym == "^TNX":
            return series([4.1, 4.2], 86400)
        if sym == "^IRX":
            return series([3.9, 3.8], 86400)
        return series(stock, wk) if iv == "1wk" else series([90.0, 120.5, 101.25], 86400)

    got = R.market_facts([("ACME CORP", "ACME")], 7, fetch=fetch)
    txt = [f["text"] for f in got]
    assert [f["id"] for f in got] == ["F7", "F8", "F9", "F10", "F11"]
    assert "share price $101.25" in txt[0] and "finance.yahoo.com/quote/ACME" in txt[0]
    assert "$90.00 to $120.50" in txt[1]
    assert "beta" in txt[2] and abs(float(txt[2].split("beta ")[1].split()[0]) - 2.0) < 0.3
    assert "13-week Treasury bill yield 3.80%" in txt[3] and "10-year Treasury yield 4.20%" in txt[4]
    assert all(f["research"] and f["source"] for f in got)


def test_market_facts_skip_a_ticker_the_feed_cannot_serve():
    from engines.forge import research as R

    def fetch(sym, rng, iv):
        raise OSError("down")
    assert R.market_facts([("ACME CORP", "ACME")], 1, fetch=fetch) == []


def test_economics_facts_compute_the_capital_allocation_arithmetic_with_their_inputs():
    from engines.forge import research as R
    co = "ACME CORP"
    def f(i, label, value, annual=True):
        return {"id": f"F{i}", "company": co, "label": label, "value": value, "annual": annual, "text": label}
    facts = [f(1, "operating cash flow", 15e9), f(2, "capital expenditure", 5e9), f(3, "cash and cash equivalents", 20e9),
             f(4, "share price", 100.0), f(5, "shares outstanding", 1e9), f(6, "diluted EPS", 5.0),
             f(7, "operating income", 10e9), f(8, "income tax expense", 2e9), f(9, "net income (loss)", 6e9),
             f(10, "shareholders' equity", 30e9), f(11, "long-term debt (non-current)", 10e9),
             f(12, "dividends paid", 1e9, annual=False)]
    got = {x["label"]: x["text"] for x in R.economics_facts(facts, 20)}
    assert "$10.00B" in got["free cash flow"] and "F1" in got["free cash flow"] and "F2" in got["free cash flow"]
    assert "4.0x" in got["cash cover of capex"]
    assert "$100.00B" in got["market capitalisation"]
    k = "scaling rule for any amount returned"
    assert "10.00M shares" in got[k] and "$1.00 per share" in got[k] and "not a proposed amount" in got[k]
    assert "5.00%" in got["earnings yield"]
    assert "$5.05" in got["diluted EPS after a $1B buyback"]          # 5 x 1000M / 990M
    assert "18.8%" in got["after-tax return on capital"]               # 10B x (1 - 25%) / 40B
    assert all(x["derived"] and x["research"] for x in R.economics_facts(facts, 20))
    assert R.economics_facts([f(1, "operating cash flow", 15e9)], 20) == []    # a missing input skips the line


def test_a_model_that_returns_no_json_never_becomes_a_blank_deck(tmp_path):
    import engines.forge.build as B

    class Thinker:                                  # a reasoning model that spent its budget thinking
        def chat(self, *, model, messages, **kw):
            return {"choices": [{"message": {"content": ""}, "finish_reason": "length"}]}
    with pytest.raises(RuntimeError, match="storyline came back empty"):
        B.build("Board briefing\nFacts\n- Revenue $10M in 2025", str(tmp_path), slides_wanted=4, client=Thinker())
    with pytest.raises(RuntimeError, match="returned no JSON"):
        B._call(Thinker(), "m", "s", "u", "t")


def test_nested_id_lists_from_a_model_are_flattened():
    import engines.forge.build as B
    got = B._flat_ids({"slides": [{"title_prov": [["F1"], "F2", None, [["F3"]]], "items": [{"prov": [["F4", "F5"]]}],
                                   "title": "x", "evidence": "F9"}]})
    s = got["slides"][0]
    assert s["title_prov"] == ["F1", "F2", "F3"] and s["items"][0]["prov"] == ["F4", "F5"]
    assert s["evidence"] == "F9" and s["title"] == "x"


def test_a_deck_at_the_round_cap_says_what_is_still_open():
    from engines.forge.engine import panel_sentence
    issues = [{"severity": "blocking", "where": "slide 2", "issue": "Title says below peers; slide 6 says in line."},
              {"severity": "major", "where": "slide 6", "issue": "Lower half empty"},
              {"severity": "major", "where": "slide 4", "issue": "No source on the chart"},
              {"severity": "major", "where": "slide 8", "issue": "Two peer sets"},
              {"severity": "major", "where": "slide 9", "issue": "Orphan word"}]
    rep = {"status": "revise", "line": "MD 7.1/10: revise", "deck": {"rounds": [{}] * 10,
                                                                    "final": {"open_issues": issues}}}
    s = panel_sentence(rep)
    assert "after 10 rounds" in s and "Not signed off: 5 open issues (1 blocking)" in s
    assert "slide 2: Title says below peers; slide 6 says in line" in s and "slide 6: Lower half empty" in s
    assert "The rest are in qa.json." in s and "Orphan word" not in s


def test_with_no_model_that_reads_images_the_partner_reads_the_deck_as_text(tmp_path, monkeypatch):
    """A text-only model (meshpool-fast refuses images): the one review of the fast profile must still run, on the words
    and figures of every page, never be skipped."""
    from PIL import Image
    pngs = []
    for i in range(1, 4):
        p = tmp_path / f"p{i}.png"
        Image.new("RGB", (4, 3)).save(p)
        pngs.append((i, p))
    slides = [{"archetype": "cover", "title": "Coffee"},
              {"archetype": "exhibit_argument", "title": "The legend is folklore", "dashes": ["Mocha by 1450 (F2)"]},
              {"archetype": "closing", "title": "What it means", "takeaway": "The room mattered more than the drink"}]
    seen = []

    class TextOnly:
        def chat(self, *, model, messages, **kw):
            body = messages[1]["content"]
            assert isinstance(body, str), "a text reviewer gets no image parts"
            seen.append(body)
            return {"choices": [{"message": {"content": json.dumps({"scores": _scores("partner", "deck", 7), "issues": [
                {"severity": "major", "scope": "content", "where": "slide 2", "issue": "thin", "fix": "add the date"}]})}}]}
    monkeypatch.setattr(C, "deck_models", lambda cfg: [])
    monkeypatch.setattr(C, "text_models", lambda cfg: ["text-model"])
    cfg = C.settings(load_rules())
    cfg["who"] = ["partner"]
    pn = C.deck_panel(TextOnly(), "", slides, str(tmp_path), cfg, pngs=pngs)
    assert pn["read_as"] == "text" and pn["scores"]["partner"] is not None and pn["issues"]
    assert "Mocha by 1450 (F2)" in seen[0] and "Slide 3 [closing]: What it means" in seen[0]


def test_the_fast_profile_reviews_the_finished_deck_once_by_the_partner_and_applies_it_once(live, tmp_path, monkeypatch):
    """The default (MH_DECK_PROFILE=fast): no storyboard rounds, one review of the deck by the senior partner, one pass
    that applies it, and the deck ships (the hour-long builds of the Dec 2026 logs spent their time in review loops)."""
    monkeypatch.setenv("MH_DECK_PROFILE", "fast")

    def reviewer(who, target, text, n):
        return {"scores": _scores(who, target, 7), "headline": "Not yet", "issues": [
            {"severity": "major", "scope": "content", "where": "slide 2", "issue": "title not proved",
             "fix": "state the 18% growth on the page"}]}
    stub = Stub(reviewer)
    B.build(BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=live, task_id="t", density="balanced")
    assert stub.calls["partner"]["storyboard"] == 0 and stub.calls["md"]["storyboard"] == 0
    assert stub.calls["partner"]["deck"] == 1 and stub.calls["md"]["deck"] == 0
    assert "[review] (partner, major, content) title not proved" in "\n".join(stub.fixes)
    rv = json.loads((tmp_path / "review.json").read_text())
    assert len(rv["rounds"]) == 1 and rv["rounds"][0].get("kept_revision")
