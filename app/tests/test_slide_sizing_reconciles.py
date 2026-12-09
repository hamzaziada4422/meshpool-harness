"""Release report, round 2: "Make a slide that shows the TAM, SAM, and SOM, like a final slide of the market for SME
lending in Egypt" now builds one clean .pptx slide, and three things were still wrong.

1. The numbers did not reconcile. The title said "Demand for MSME credit is US$190bn, but banks hold only US$11.6bn,
   so a US$46bn gap remains" (190 less 11.6 is not 46), and the SOM (the microfinance portfolio) was not a part of
   the SAM (bank credit). Nothing checked it: not the slide spec before rendering, not the built file.
2. The engine run on its own found no figure and delivered "The evidence gives no sized TAM, SAM or SOM". Its
   research turned "TAM", "SAM", "SOM" and "EGP" into tickers (Tamboran, Boston Beer, Somnigroup, EastGroup) and
   searched the web with the brief's whole question as the query.
3. A one-slide deck showed a section number "01" in its corner.

Each test fails on the code before the fix. No network and no paid model."""
import copy
import json
import sys
from pathlib import Path

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ASK = "Make a slide that shows the TAM, SAM, and SOM, like a final slide of the market for SME lending in Egypt"

# the live run's slide (office job 20261130-090521, slide 2), as the writer returned it
LIVE = {
    "node": "1", "archetype": "grid", "layout": "main_side", "look": "editorial", "section": "How big the market is",
    "title": "Demand for MSME credit is US$190bn, but banks hold only US$11.6bn, so a US$46bn gap remains",
    "title_prov": ["F2", "F3"],
    "parts": [
        {"type": "funnel", "heading": "The market narrows from US$190bn of demand to US$2.0bn winnable today",
         "stages": [
             {"label": "TAM: total demand", "value": "US$190bn", "prov": ["F2"],
              "text": "3.86m MSMEs need US$190bn of debt finance, formal and informal (EGP 10.3tn at EGP 54.2/USD)"},
             {"label": "SAM: bank credit held", "value": "US$11.6bn", "prov": ["F3"],
              "text": "SME and micro loan book held by Egyptian banks at Dec 2025 (EGP 630bn); banks have reclassified "
                      "about half into large enterprises"},
             {"label": "SOM: winnable today", "value": "US$2.0bn", "prov": ["F4"],
              "text": "Microfinance portfolio at Dec 2025, held by about 5m clients (EGP 107bn); bank lending to small "
                      "enterprises alone was US$5.6bn at mid-2026"}],
         "takeaway": {"text": "**US$46bn** of demand is neither supplied nor held by banks: US$190bn of demand less "
                              "US$144bn already supplied", "prov": ["F2"]},
         "bullets": [{"text": "Banks hold **US$11.6bn**, about **6%** of the US$190bn demand", "prov": ["F2", "F3"]}]},
        {"type": "stats", "heading": "The gap dwarfs what banks lend today",
         "items": [{"value": "US$46bn", "label": "MSME finance gap (IFC)", "prov": ["F2"]},
                   {"value": "US$144bn", "label": "credit already supplied", "prov": ["F2"]},
                   {"value": "US$5.6bn", "label": "bank lending to small firms, mid-2026", "prov": ["F4"]},
                   {"value": "EGP 54.2", "label": "per US$, Nov 2026", "prov": ["F1"]}]}],
    "source": {"text": "Central Bank of Egypt (Dec 2025, mid-2026); IFC MSME Finance Gap", "prov": ["F2"]},
    "footnotes": ["EGP converted at EGP 54.2/USD. TAM is potential demand across formal and informal enterprises; SAM "
                  "is bank-held SME and micro credit at Dec 2025; SOM is the microfinance portfolio at Dec 2025."],
}


def fixed_slide():
    """The same slide reconciled: the gap is demand less all credit supplied, and the SOM is bank lending to small
    firms, a part of the bank SME book."""
    s = copy.deepcopy(LIVE)
    s["title"] = "Demand for MSME credit is US$190bn, but only US$144bn is supplied, so a US$46bn gap remains"
    f = s["parts"][0]
    f["heading"] = "The market narrows from US$190bn of demand to US$5.6bn winnable today"
    f["stages"][2] = {"label": "SOM: winnable today", "value": "US$5.6bn", "prov": ["F4"],
                      "text": "Bank lending to small enterprises at mid-2026 (EGP 301bn), a part of the bank SME book"}
    s["footnotes"] = ["EGP converted at EGP 54.2/USD. SOM is bank lending to small enterprises at mid-2026."]
    return s


# the agent's own facts, handed to the engine in the request (live run 1)
AGENT_FACTS = [
    {"id": "F1", "text": "Data (use exactly these; FX at EGP 54.2 per USD, Nov 2026):"},
    {"id": "F2", "text": "TAM = US$190bn. Egypt's 3.86m MSMEs need an estimated US$190bn of debt finance, against an "
                         "estimated US$144bn already supplied, leaving a US$46bn MSME finance gap (IFC)."},
    {"id": "F3", "text": "SAM = US$11.6bn (~EGP 630bn): the SME/micro loan book actually held by Egyptian banks at Dec "
                         "2025, the addressable segment of formal, bankable SME credit."},
    {"id": "F4", "text": "SOM = US$2.0bn (~EGP 107bn): Egypt's microfinance portfolio at Dec 2025, held by ~5m clients. "
                         "Bank lending to small enterprises alone was EGP 301bn (US$5.6bn) as of mid-2026."},
]


# ---------- 1. the numbers reconcile ----------------------------------------------------------------------------------
def test_the_live_slide_fails_with_the_exact_errors():
    from engines.forge import sizing as SZ
    msgs = SZ.slide_checks([LIVE], sizing_asked=True)[1]
    text = " | ".join(msgs)
    assert "SAM US$11.6bn and SOM US$2.0bn do not nest" in text
    assert "SOM is microfinance, not a part of bank credit" in text and "Pick a SOM inside SAM" in text
    assert "US$190bn less US$11.6bn is US$178bn, not the US$46bn gap" in text
    assert len(msgs) == 2, msgs                       # the reconciled callout and the 6% share are not flagged


def test_the_reconciled_slide_passes():
    from engines.forge import sizing as SZ
    assert SZ.slide_checks([fixed_slide()], sizing_asked=True) == {}


@pytest.mark.parametrize("text,want", [
    ("Banks hold US$11.6bn, about 16% of the US$190bn demand", "is 6.1% of US$190bn, not 16%"),
    ("SAM is US$11.6bn (EGP 700bn) at EGP 54.2 per US$", "EGP 700bn at EGP 54.2 per US$ is US$12.9bn, not US$11.6bn"),
    ("The US$46bn gap is US$190bn of demand less US$11.6bn of bank credit", "less US$11.6bn is US$178bn"),
    ("SOM of US$5bn is 10x the US$2bn we lend today", "US$5bn is 2.5x US$2bn, not 10x"),
])
def test_shares_conversions_and_gaps_that_do_not_hold(text, want):
    from engines.forge import sizing as SZ
    got = " ".join(SZ.text_issues([text]))
    assert want in got, got


@pytest.mark.parametrize("text", [
    "Banks hold US$11.6bn, about 6% of the US$190bn demand",
    "SAM is US$11.6bn (EGP 630bn) at EGP 54.2 per US$",
    "US$46bn gap: US$190bn of demand less US$144bn already supplied",
    "The finance gap is US$46bn: US$190bn of demand less US$144bn supplied",
    "Demand is US$190bn and supply US$144bn; revenue grew 12% to US$3bn",
    "Banks lent US$5.6bn to small firms by mid-2026, up 20% on a year earlier",
    "A US$46bn gap remains, larger than the US$11.6bn banks hold and the US$2.0bn microfinance book",
    "Over 5% of US$190bn is US$11.6bn",
])
def test_figures_that_hold_or_are_not_one_sum_are_left_alone(text):
    from engines.forge import sizing as SZ
    assert SZ.text_issues([text]) == []


def test_a_band_larger_than_the_one_above_does_not_nest():
    from engines.forge import sizing as SZ
    s = {"archetype": "funnel", "title": "x", "stages": [
        {"label": "TAM", "value": "US$190bn", "text": "all SME credit demand"},
        {"label": "SAM", "value": "US$2.0bn", "text": "bank SME loans"},
        {"label": "SOM", "value": "US$5.6bn", "text": "bank loans to small firms"}]}
    assert "SOM is larger than SAM" in " ".join(SZ.slide_checks([s])[1])


def test_the_agents_facts_that_do_not_nest_reach_the_planner():
    from engines.forge import sizing as SZ
    notes = SZ.fact_notes(AGENT_FACTS)
    assert notes and "SOM is microfinance, not a part of bank credit" in notes[0]


def test_p34_catches_it_in_the_built_file_and_after_a_hand_edit(tmp_path):
    from engines.forge import render as R
    from engines.forge import validate_pptx as VP
    bad = tmp_path / "live.pptx"
    R.render([copy.deepcopy(LIVE)], str(bad), carry=False, density="present", fix_labels=False)
    v = VP.validate(str(bad), VP.load_rules(), render=False, density="present")
    p34 = [f for f in v["failures"] if f["rule"] == "P34"]
    assert v["rules"]["P34"] == "fail" and p34 and p34[0]["fix_scope"] == "content"
    assert "not a part of bank credit" in p34[0]["message"] and "is US$178bn" in p34[0]["message"]

    good = tmp_path / "fixed.pptx"
    R.render([fixed_slide()], str(good), carry=False, density="present", fix_labels=False)
    assert VP.validate(str(good), VP.load_rules(), render=False, density="present")["rules"]["P34"] == "pass"

    prs = Presentation(str(good))                     # a hand edit of the title breaks the sum again
    t = prs.slides[0].shapes.title.text_frame
    t.text = "Demand for MSME credit is US$190bn, but banks hold only US$11.6bn, so a US$46bn gap remains"
    edited = tmp_path / "edited.pptx"
    prs.save(str(edited))
    v2 = VP.validate(str(edited), VP.load_rules(), render=False, density="present")
    assert v2["rules"]["P34"] == "fail"


class Scripted:
    """The model's side of a one-slide build: the storyline, the slide, its fix, and the sizing assumptions."""

    def __init__(self, first, fixed=None, assume=None):
        self.first, self.fixed, self.assume = first, fixed, assume
        self.prompts: list[tuple[str, str, str]] = []

    def chat(self, *, model, messages, task_id="", **kw):
        sys_, user = messages[0]["content"], messages[-1]["content"]
        self.prompts.append((task_id, sys_, user))
        if "engagement manager" in sys_:
            body = {"governing_thought": "SME lending in Egypt is large", "structure": "SCR",
                    "slides": [{"node": "1", "title": self.first["title"], "archetype": "grid",
                                "section": "How big the market is", "evidence": ["F2", "F3", "F4"]}]}
        elif "ONE consulting slide" in sys_:
            body = copy.deepcopy(self.first)
        elif "Fix this one consulting slide" in sys_:
            body = copy.deepcopy(self.fixed or self.first)
        elif "size a market" in sys_:
            body = self.assume or {}
        else:
            body = {"edits": []}
        return {"choices": [{"message": {"content": json.dumps(body)}}]}


@pytest.fixture()
def offline(monkeypatch):
    from engines.forge import build as B
    from engines.forge import common as CM
    monkeypatch.setattr(B, "_review_on", lambda client, rules: False)
    for k, v in (("MH_PERSONAS", "0"), ("MH_DOSSIER", "0"), ("MH_CLARITY", "0"), ("MH_DESIGN", "archetype")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(CM, "find_soffice", lambda *a, **k: None)
    rules = copy.deepcopy(CM.load_rules())
    rules["repair"]["max_rounds"] = 1
    monkeypatch.setattr(B, "load_rules", lambda *a, **k: rules)
    return B


def _request(facts):
    return ASK + "\n" + "\n".join(f["text"] for f in facts) + "\nDensity: present. 1 slide."


def test_the_writer_gets_the_error_before_anything_is_drawn(offline, tmp_path, monkeypatch):
    from engines.forge import render as R
    drawn = []
    real = R.render
    monkeypatch.setattr(offline, "render", lambda *a, **k: (drawn.append(1), real(*a, **k))[1])
    stub = Scripted(LIVE, fixed_slide())
    res = offline.build(_request(AGENT_FACTS), str(tmp_path), 1, client=stub, task_id="t")
    fixes = [(tid, u) for tid, s, u in stub.prompts if "Fix this one consulting slide" in s]
    assert fixes and fixes[0][0] == "t-fix1-sizing", [f[0] for f in fixes]
    assert "SOM is microfinance, not a part of bank credit" in fixes[0][1]
    assert "is US$178bn, not the US$46bn gap" in fixes[0][1]
    # the planner and the writer were told the facts do not nest
    story = next(u for tid, s, u in stub.prompts if "engagement manager" in s)
    assert "do not reconcile" in story and "not a part of bank credit" in story
    assert res["rules"].get("P34") == "pass"
    title = Presentation(res["pptx"]).slides[0].shapes.title.text_frame.text
    assert "only US$144bn is supplied" in title


def test_a_sized_market_with_no_figures_is_sized_from_labelled_assumptions(offline, tmp_path):
    """Nothing in the facts sizes the market: the engine sizes it from assumptions (computed here, so the bands
    nest), the writer is told to show the method, an empty sizing goes back, and the answer says so."""
    from engines.forge import sizing as SZ
    from engines.forge.engine import figures_sentence
    assume = {"market": "SME lending in Egypt",
              "units": {"name": "SMEs", "count": 3_500_000, "basis": "formal and informal firms"},
              "need_share": {"value": 0.4, "basis": "share that borrows"},
              "ticket_usd": {"value": 20000, "basis": "average loan"},
              "serviceable_share": {"value": 0.25, "what": "formal SMEs a bank can lend to", "basis": "formality"},
              "obtainable_share": {"value": 0.05, "basis": "new lender in 3 to 5 years"}}
    empty = {"node": "1", "archetype": "funnel", "title": "The evidence gives no sized TAM, SAM or SOM",
             "stages": [{"label": "TAM", "value": "[GAP: market value]", "text": "every SME borrower"},
                        {"label": "SAM", "value": "[GAP: reachable]", "text": "the slice a lender can reach"},
                        {"label": "SOM", "value": "[GAP: obtainable]", "text": "the share a lender can win"}]}
    sized = {"node": "1", "archetype": "funnel",
             "title": "Egypt SME lending is a US$28bn market; a new lender can win US$350m",
             "stages": [{"label": "TAM", "value": "US$28bn", "text": "3.5m SMEs x 40% that borrow x US$20k"},
                        {"label": "SAM", "value": "US$7bn", "text": "25% of TAM: formal SMEs a bank can lend to"},
                        {"label": "SOM", "value": "US$350m", "text": "5% of SAM in 3 to 5 years"}],
             "footnotes": ["Estimates from stated assumptions, not published data."]}
    stub = Scripted(empty, sized, assume)
    res = offline.build(ASK + "\nDensity: present. 1 slide.", str(tmp_path), 1, client=stub, task_id="t")
    facts = json.loads((Path(tmp_path) / "facts.json").read_text())
    est = [f["text"] for f in facts if f.get("assumption")]
    assert any("TAM = 3.5m SMEs x 40% x US$20k = US$28bn" in t for t in est), est
    assert any("SAM = TAM US$28bn x 25% = US$7bn" in t for t in est) and any("SOM = SAM US$7bn x 5% = US$350m" in t
                                                                              for t in est)
    writer = next(u for tid, s, u in stub.prompts if "ONE consulting slide" in s)
    assert SZ.SIZING_NOTE in writer
    fix = next(u for tid, s, u in stub.prompts if "Fix this one consulting slide" in s)
    assert "(TAM, SAM, SOM) carry no figure" in fix
    assert res["sizing"] == "assumptions"
    assert "sizes TAM, SAM and SOM from stated assumptions" in figures_sentence(res)


def test_a_tam_sam_som_ask_answered_without_the_bands_goes_back():
    """Live run of this fix (engine on its own): research found one bank portfolio figure and the plan drew a
    portfolio chart with no TAM, SAM or SOM on it."""
    from engines.forge import sizing as SZ
    chart = {"node": "1.1", "archetype": "exhibit_argument",
             "title": "Egypt's SME lending pool is EGP 630bn, but half has already graduated to large corporates",
             "chart": {"kind": "bar", "categories": ["SME portfolio", "Upgraded", "Residual SME pool"],
                       "series": [{"name": "EGP bn", "values": [630, 315, 315]}], "unit": "EGP bn"}}
    assert SZ.bands_asked(ASK) and not SZ.bands_asked("Size the EV charging market in Germany")
    msgs = SZ.slide_checks([chart], sizing_asked=True, bands=True)[1]
    assert "no slide shows them" in msgs[0]
    assert SZ.slide_checks([chart], sizing_asked=True) == {}
    assert SZ.slide_checks([fixed_slide()], sizing_asked=True, bands=True) == {}
    one_bank_figure = [{"id": "F2", "text": "He said the total SME portfolio in the banking sector has reached about "
                        "EGP 630 billion, noting that nearly 50% of this portfolio, around EGP 315 billion, has been "
                        "upgraded (Source: Business Today, Egypt SME lending grows strongly; https://x.eg/a)"}]
    words = ["SME", "lending", "Egypt"]
    assert SZ.has_figures(one_bank_figure, words) and not SZ.sized_by(one_bank_figure, words)
    assert SZ.sized_by(AGENT_FACTS, words)


def test_assumption_bands_always_nest_and_add_up():
    from engines.forge import sizing as SZ
    got = SZ.assumptions_to_facts({"units": {"name": "SMEs", "count": 2e6}, "need_share": {"value": 50},
                                   "ticket_usd": {"value": 10000}, "serviceable_share": {"value": 0.3},
                                   "obtainable_share": {"value": 0.1}}, 7)
    assert got[0]["id"] == "F7" and all(f["assumption"] for f in got)
    texts = [f["text"] for f in got]
    assert SZ.fact_notes(got) == []
    assert any("= US$10bn" in t for t in texts) and any("= US$3bn" in t for t in texts) \
        and any("= US$300m" in t for t in texts)
    assert SZ.assumptions_to_facts({"units": {"count": 0}}, 1) == []


# ---------- 2. research finds the market, not Tamboran ----------------------------------------------------------------
def test_acronyms_are_not_tickers_and_prefixes_are_not_names():
    from engines.forge import research as RS
    tick = {"0": {"ticker": "TBN", "title": "Tamboran Resources Corp", "cik_str": 1},
            "1": {"ticker": "COST", "title": "COSTCO WHOLESALE CORP /NEW", "cik_str": 2}}
    seen = []
    out = RS.xbrl_facts(["TAM", "Costco"], 1, ticker_map=tick, fetch=lambda cik: seen.append(cik) or {"facts": {}})
    assert out == [] and seen == ["0000000002"]          # Costco is looked up; "TAM" is not Tamboran


def test_research_for_a_market_reads_no_filings(monkeypatch, tmp_path):
    """With no company (the dossier found none), no filing is looked up; with none given, capitals such as TAM,
    SAM, SOM, SME and EGP are not taken for company names."""
    from engines.forge import research as RS
    from engines.research import library as LIB

    class Corpus:
        failures: list = []
        qcount = qbudget = 0

        def __init__(self, *a, **k):
            pass

        def search_and_read(self, queries, **k):
            return []

        def edgar_search(self, q, **k):
            calls.append(("edgar", q))
            return []

        def find(self, *a, **k):
            return []

        def save(self):
            pass
    calls: list = []
    monkeypatch.setattr(LIB, "Corpus", Corpus)
    monkeypatch.setattr(RS, "xbrl_facts", lambda names, no, **k: calls.append(("xbrl", list(names))) or [])
    monkeypatch.setattr(RS, "market_facts", lambda *a, **k: [])
    monkeypatch.setenv("MH_RESEARCH_ECONOMICS", "0")
    q = "What is the TAM, SAM and SOM for SME lending in Egypt, in EGP?"
    RS.investigate([{"question": q, "queries": ["Egypt SME lending market size"]}], [], out_dir=str(tmp_path),
                   names=[])
    assert calls == [("xbrl", [])]
    calls.clear()
    RS.investigate([{"question": q, "queries": ["Egypt SME lending market size"]}], [], out_dir=str(tmp_path))
    names = [n for kind, x in calls if kind == "xbrl" for n in x]
    assert not {"TAM", "SAM", "SOM", "SME", "EGP"} & set(names), calls
    assert all('"TAM"' not in x and '"SME"' not in x for kind, x in calls if kind == "edgar"), calls


def test_the_dossier_asks_for_the_market_size_with_queries_a_person_would_type():
    from engines.research import dossier as D
    ident = {"companies": [], "questions": ["What is the total addressable market for SME lending in Egypt, and how "
                                            "is it defined (formal vs informal SMEs)?"]}
    qs = D.sizing_questions(ASK, ident, "2026-11-30")
    qtext = " ".join(x for q in qs for x in q["queries"])
    assert "Egypt SME lending market size" in qtext and "Egypt SME lending finance gap IFC" in qtext
    assert "central bank Egypt SME lending loans outstanding" in qtext
    brief_q = D.questions_for(ident)[0]
    assert D._queries(brief_q, ident) == []          # investigate() writes short queries, not the sentence
    assert D.sizing_questions("Make a 6 slide deck on pricing for the board", ident) == []


# ---------- 3. one slide, no section number ---------------------------------------------------------------------------
def test_one_slide_gets_no_section_number(tmp_path):
    from engines.forge import render as R
    one = tmp_path / "one.pptx"
    R.render([fixed_slide()], str(one), carry=False, density="present", fix_labels=False)
    names = [sh.name for sh in Presentation(str(one)).slides[0].shapes]
    assert "ov_SectionNo" not in names
    texts = [sh.text_frame.text.strip() for sh in Presentation(str(one)).slides[0].shapes if sh.has_text_frame]
    assert "01" not in texts
    two = tmp_path / "two.pptx"                          # two slides keep their section numbers
    R.render([fixed_slide(), dict(fixed_slide(), section="What to do next")], str(two), carry=False,
             density="present", fix_labels=False)
    assert all("ov_SectionNo" in [sh.name for sh in sl.shapes] for sl in Presentation(str(two)).slides)


def test_a_wrong_multiple_is_told_the_figure_it_would_give():
    from engines.forge import sizing as S
    out = S.share_issues("Guide of $1.18B to $1.42B is the precedent range, 13.1x 2025 EBITDA of $82M", {})
    assert out and "17.3x $82M, not 13.1x" in out[0] and "13.1x $82M would be $1.07B" in out[0]
    assert "Fix the multiple" in out[0]
    out = S.share_issues("The SAM is $4.0B, 30% of the $10B TAM", {})
    assert out and "30% of $10B would be $3.0B" in out[0] and "Fix the share" in out[0]
