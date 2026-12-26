"""What a deck states stays only when the user's file, their words or an exact sum bears it out (engines/forge/truth.py). The faults are
those six people found in their decks on 24 December 2026, on another table."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engines.forge import data_claims as D  # noqa: E402
from engines.forge import truth as T  # noqa: E402

DEPOTS = """Depot,Town,Region,Square metres,Rent EUR per sqm,Vans,Score,Opens,Status
DP-01,Marlow,North,900,100,300,90,Feb 2027,Lease agreed
DP-02,Ashby,North,400,120,200,85,Apr 2027,Lease agreed
DP-03,Corwen,South,500,80,250,82,Jul 2027,In talks
DP-04,Datchet,South,1000,60,400,79,Sep 2027,In talks
DP-05,Elmley,East,450,140,150,74,Jan 2028,Visited
DP-06,Fairwell,East,600,50,300,70,May 2028,To visit
DP-07,Garth,North,300,150,120,62,2029,On hold
"""
ASK = "Make a 3 slide deck for management about the best depots in this file"


def facts(more=()):
    rows = [r.split(",") for r in DEPOTS.strip().splitlines()]
    return [{"id": f"F{i}", "text": "; ".join(f"{k}: {v}" for k, v in zip(rows[0], r))} for i, r in enumerate(rows[1:], 1)] + list(more)


SRC = T.sources(facts(), DEPOTS, ASK)

FALSE = [
    ("DP-04 pays EUR 60 a metre, the lowest rent of all", "lowest"),
    ("DP-04 pays the lowest rent", "the table has 50"),
    ("DP-04 is the cheapest depot", "cheapest"),
    ("Close the two before the rents go up", "price"),
    ("Both leases will be signed during 2027", "signing"),
    ("All five clear the confirmation threshold", "threshold"),
    ("The scoring model puts DP-01 first", "model"),
    ("The executive committee decides today", "committee"),
    ("Visit DP-05 in the spring", "Visited"),
    ("DP-06 was scored on partial data", "has this data"),
    ("Two were judged on incomplete figures", "nothing is missing"),
    ("The top four cost EUR 178,000 a year", "178,000"),
    ("DP-03 is not in the top four", "among the first"),
    ("DP-01 scores 85 and DP-02 scores 90", "DP-02's"),
    ("No depot opens before July 2027", "Feb 2027"),
    ("Visit reports due in H1 2027", "H1"),
    ("DP-05 opens last", "last"),
    ("DP-01 holds 90, or 17% of the total score", "not added up"),
    ("[GAP: DP-06 rent per sqm]", "has this data"),
    ("Customers prefer the northern depots", "demand"),
    ("DP-04 مستودع بإيجار 60، وهو أدنى إيجار في القائمة", "50"),
    ("نغلق العقدين قبل ارتفاع الإيجار", "price"),
    ("يحسم القرار في اللجنة التنفيذية", "committee"),
]
TRUE = [
    "DP-01 scores highest at 90", "DP-06 pays the lowest rent, EUR 50 a metre", "DP-07 has the lowest score, 62, and the highest rent, EUR 150",
    "The top four cost EUR 238,000 a year", "Two leases are agreed and two are in talks", "DP-03 and DP-04 together hold 650 vans",
    "Rent runs from EUR 50 to 150 a metre", "DP-01 pays EUR 300 a van each year", "The North averages a score of 79", "DP-04 is EUR 20 a metre cheaper than DP-03",
    "Visit DP-06 next", "Hold DP-07 until its rent falls below EUR 150", "Close DP-03 and DP-04 at EUR 80 a metre or less", "Three depots open in 2027 after March",
    "85 less 82 is 3 points", "DP-02 scores 85, the lowest of the two agreed", "DP-04 opens in Sep 2027", "DP-07 opens last",
    "DP-05 يدفع 140 لكل متر مقابل 60 للمستودع DP-04", "نستبعد DP-07 بسبب أعلى إيجار 150",
]


@pytest.mark.parametrize("line,why", FALSE)
def test_a_line_nothing_bears_out_is_found(line, why):
    got = T.line_problem(line, SRC)
    assert got and why.lower() in got.lower(), got


@pytest.mark.parametrize("line", TRUE)
def test_a_true_line_or_a_recommendation_stays(line):
    assert T.line_problem(line, SRC) == ""


def test_what_the_user_says_themselves_is_a_source():
    src = T.sources(facts(), DEPOTS, ASK + ". The investment committee meets in H1 2027 and our cap is EUR 95 a metre.")
    assert T.line_problem("The investment committee decides in H1 2027 on a cap of EUR 95", src) == ""
    said = [{"id": "F9", "text": "For the investment committee", "agent_said": True}]
    assert T.line_problem("The investment committee decides", T.sources(facts(said), DEPOTS, ASK))      # the assistant's words are none


def deck():
    return [{"archetype": "bar_takeaway", "topic": "Best four", "title": "The best four score 79 or more, and rents are about to go up",
             "chart": {"kind": "bar", "categories": ["DP-01", "DP-02", "DP-04", "DP-05"], "series": [{"name": "Score", "values": [90, 85, 79, 74]}],
                       "descriptors": ["a", "b", "c", "d"], "highlight_categories": ["DP-05"]},
             "bullets": [{"text": "The gap from first to last is 16 points"}, {"text": "Two of the leases are agreed"}],
             "metrics": [{"value": "74", "label": "lowest of the four"}, {"value": "90", "label": "highest score"}],
             "notes": "Two leases are agreed. The rents will rise in spring."},
            {"archetype": "table_takeaway", "title": "DP-04 brings the most vans", "table": {
                "columns": ["Depot", "Rent", "Vans"], "rows": [["DP-01", "100", "300"], ["DP-02", "120", "200"], ["DP-03", "80", "250"], ["DP-04", "90", "400"]]},
             "bullets": [{"text": "DP-04 holds 400 vans"}]},
            {"archetype": "next_steps", "title": "Close the talks and visit DP-06", "steps": [
                {"action": "Visit DP-06", "detail": "It was scored on partial data", "timing": "Q1 2027"},
                {"action": "Hold DP-06 and DP-07", "detail": "Their scores are 70 and 62"},
                {"action": "Close DP-03 and DP-04", "detail": "Both are in talks"}]}]


def test_the_gate_puts_right_what_it_can_and_takes_out_the_rest():
    s = deck()
    rep = T.gate(s, SRC)
    assert T.problems(s, SRC) == []
    one, two, three = s
    assert one["chart"]["categories"] == ["DP-01", "DP-02", "DP-03", "DP-04"] and one["chart"]["series"][0]["values"] == [90, 85, 82, 79]
    assert "descriptors" not in one["chart"] and one["chart"]["highlight_categories"] == []
    assert "about to go up" not in one["title"] and one["title"].strip()
    assert [b["text"] for b in one["bullets"]] == ["Two of the leases are agreed"]              # 16 points was true of the wrong four
    assert [m["value"] for m in one["metrics"]] == ["90"]
    assert one["notes"] == "Two leases are agreed."
    assert two == deck()[1] and [x["id"] for x in rep["left"]] == ["s2"]                         # a cell that is not the file's is asked about
    assert [x["action"] for x in three["steps"]] == ["Visit DP-06", "Close DP-03 and DP-04"]
    assert "timing" not in three["steps"][0] and "detail" not in three["steps"][0]              # the step itself is sound
    assert "took out" in T.in_words(rep) and "right" in T.in_words(rep)


def test_a_true_deck_is_not_touched():
    s = [{"archetype": "text", "title": "DP-01 scores highest at 90", "bullets": [{"text": x} for x in TRUE if x != "DP-07 opens last"], "notes": "DP-01 leads."}]
    was = copy.deepcopy(s)
    rep = T.gate(s, SRC)
    assert s == was and not rep["edits"] and T.in_words(rep) == ""


def test_the_users_own_pages_and_decks_without_a_table_are_left_alone():
    s = [{"archetype": "text", "fixed": True, "title": "Rents will rise", "bullets": [{"text": "DP-04 is the cheapest depot"}]}]
    was = copy.deepcopy(s)
    assert T.gate(s, SRC)["edits"] == [] and s == was
    s = [{"archetype": "text", "title": "Competitors are growing 40% a year", "bullets": [{"text": "x"}]}]
    assert T.gate(s, T.sources([{"id": "F1", "text": "A deck about our market"}], "", "a deck"))["edits"] == []


def test_a_line_both_readers_call_false_goes_even_when_the_correction_cannot_be_used():
    class Says:
        def __init__(self, second):
            self.n, self.second = 0, second

        def chat(self, **k):
            self.n += 1
            ids = [i for i, _, t in D.all_lines(slides) if "behind" in t]
            if "second reader" in k["messages"][0]["content"]:
                return {"choices": [{"message": {"content": json.dumps({"items": [{"id": i, "answer": self.second} for i in ids]})}}]}
            return {"choices": [{"message": {"content": json.dumps({"edits": [{"id": i, "text": "DP-03 stands 9,999 behind", "why": "x"} for i in ids]})}}]}
    for second, gone in (("yes", True), ("no", False)):
        slides = [{"archetype": "text", "title": "DP-01 leads", "bullets": [{"text": "DP-03 stands well behind every other depot"}, {"text": "DP-01 scores 90"}]}]
        rep = D.review(slides, facts(), Says(second), main_model="m")
        assert bool(rep["doubted"]) is gone and len(slides[0]["bullets"]) == 2
        T.gate(slides, SRC, set(rep["doubted"]))
        assert len(slides[0]["bullets"]) == (1 if gone else 2)


def test_lines_are_read_against_a_file_of_words_too():
    memo = "The Marlow depot opened in March. Its team of nine moved from Ashby. " * 5
    seen = []

    class Says:
        def chat(self, **k):
            seen.append(k["messages"])
            if "second reader" in k["messages"][0]["content"]:
                return {"choices": [{"message": {"content": json.dumps({"items": [{"id": "s1.1", "answer": "yes"}]})}}]}
            return {"choices": [{"message": {"content": json.dumps({"edits": [{"id": "s1.1", "text": "", "why": "nowhere in the files"}]})}}]}
    s = [{"archetype": "text", "title": "The Marlow depot is open for business", "bullets": [{"text": "It opened because the old lease had run out"}, {"text": "Nine people moved there from Ashby"}]}]
    rep = D.review(s, [{"id": "F1", "text": "a deck on Marlow"}], Says(), main_model="m", files_text=memo)
    assert len(s[0]["bullets"]) == 1 and rep["changed"] == 1 and "FILES" in seen[0][1]["content"]
    assert D.review(s, [{"id": "F1", "text": "x", "url": "https://a.example"}], Says(), main_model="m", files_text=memo)["checked"] == 0


# ---- the assistant's own request is no file of the user's
def test_the_request_the_app_wrote_in_the_job_folder_is_not_an_attachment(tmp_path):
    from engines.forge import engine as E
    for n in ("depots.csv", "request.txt", "deck.pptx", "job.json"):
        (tmp_path / n).write_text(DEPOTS if n == "depots.csv" else "{}")
    names = lambda: [Path(x).name for x in E._inputs(str(tmp_path), None)]  # noqa: E731
    (tmp_path / "job.json").write_text(json.dumps({"paths": ["/u/depots.csv"], "delivered": ["/u/My deck.pptx"]}))
    assert names() == ["depots.csv"]
    (tmp_path / "job.json").write_text(json.dumps({"paths": ["/u/depots.csv", "/u/request.txt"]}))
    assert "request.txt" in names()                          # the user attached a file of that name
    (tmp_path / "job.json").unlink()
    assert names() == ["deck.pptx", "depots.csv", "request.txt"]      # a folder of the user's own


def test_an_invented_figure_in_the_request_is_not_a_fact_and_a_right_sum_is(tmp_path):
    from engines.forge import build as B
    ask = "The top four cost EUR 238,000 a year.\nThe market pays EUR 175 a metre.\nFor the executive committee and the board of 2027."
    f = B.facts_from_brief(ask + "\n--- depots.csv ---\n" + "\n".join(x["text"] for x in facts()), ASK)
    assert sum(bool(x.get("agent_asserted")) for x in f) == 2
    T.bear_out(f, DEPOTS, ASK)
    assert [x["text"] for x in f if x.get("agent_asserted")][0].startswith("The market pays")
    assert any(x.get("worked_out") and "238,000" in x["text"] and "unsourced" not in x["text"] for x in f)
    assert "238,000" not in (D.given_words(f) or "") and "committee" not in (D.given_words(f) or "")


# ---- a whole build, with a writer that keeps every false line however often it is told
from test_slides_resume import _Client, deck_env  # noqa: E402, F401


class Stubborn(_Client):
    def chat(self, *, model, messages, **kw):
        got = super().chat(model=model, messages=messages, **kw)
        d = json.loads(got["choices"][0]["message"]["content"])
        if d.get("archetype") == "bar_takeaway":
            d.update(title="The best four depots score 79 or more", subtitle="Score out of 100",
                     chart={"kind": "bar", "categories": ["DP-01", "DP-02", "DP-04", "DP-05"], "series": [{"name": "Score", "values": [90, 85, 79, 74]}]},
                     takeaway={"text": "Sign the four before the rents go up"},
                     bullets=[{"text": "Two leases are agreed and two are in talks"}, {"text": "DP-04 pays EUR 60 a metre, the lowest rent of all"},
                              {"text": "The executive committee sets a threshold of 88"}])
            got = {"choices": [{"message": {"content": json.dumps(d)}}]}
        return got


def test_no_false_line_reaches_the_file_whatever_the_writer_does(tmp_path, deck_env):  # noqa: F811
    from pptx import Presentation
    from engines.forge import build as B
    brief = ASK + "\n--- depots.csv ---\n" + "\n".join(["| " + " | ".join(DEPOTS.splitlines()[0].split(",")) + " |", "|" + "---|" * 9]
                                                       + ["| " + " | ".join(x.split(",")) + " |" for x in DEPOTS.strip().splitlines()[1:]])
    res = B.build(brief, str(tmp_path), 2, client=Stubborn(), task_id="t")
    said = " ".join(s.text_frame.text for p in Presentation(res["pptx"]).slides for s in p.shapes if s.has_text_frame)
    notes = " ".join(p.notes_slide.notes_text_frame.text for p in Presentation(res["pptx"]).slides if p.has_notes_slide)
    for bad in ("go up", "lowest rent", "committee", "threshold"):
        assert bad not in said and bad not in notes, bad
    assert "Two leases are agreed" in said
    chart = next(s.chart for p in Presentation(res["pptx"]).slides for s in p.shapes if s.has_chart)
    assert sorted(chart.plots[0].categories) == ["DP-01", "DP-02", "DP-03", "DP-04"]
    assert "depots.csv" in said and "Company accounts" not in said, "the source line names the file, not accounts nobody gave"
    assert res["truth"]["removed"] >= 3 and not any("[truth]" in m for v in res["unresolved"].values() for m in v)


class Works(Stubborn):
    """The same writer, with a reader that shows its working of each line."""
    ways = {"lowest rent": 'min(T1, key=lambda r: r["Rent EUR per sqm"])["Depot"] == "DP-04"', "Two leases": 'len([r for r in T1 if r["Status"] == "Lease agreed"]) == 2',
            "best four": 'sorted(r["Score"] for r in T1)[-4] >= n1'}

    def chat(self, *, model, messages, **kw):
        if "show how each line" in str(messages[0].get("content")):
            import re
            lines = re.findall(r"(?m)^(\d+\.\d+): (.*)$", messages[1]["content"].rpartition("LINES\n")[2])
            assert not any("60" in t or "79" in t for _, t in lines), "the figures are hidden"
            self.seen = getattr(self, "seen", 0) + len(lines)
            return {"choices": [{"message": {"content": json.dumps({"lines": [{"id": i, "n": {}, "tests": [w for k, w in self.ways.items() if k in t],
                                                                              "outside": "The executive committee sets" if "committee" in t else ""} for i, t in lines]})}}]}
        return super().chat(model=model, messages=messages, **kw)


def test_the_workings_of_every_line_reach_the_last_gate_of_a_whole_build(tmp_path, deck_env):  # noqa: F811
    from pptx import Presentation
    from engines.forge import build as B
    brief = ASK + "\n--- depots.csv ---\n" + "\n".join(["| " + " | ".join(DEPOTS.splitlines()[0].split(",")) + " |", "|" + "---|" * 9]
                                                       + ["| " + " | ".join(x.split(",")) + " |" for x in DEPOTS.strip().splitlines()[1:]])
    client = Works()
    res = B.build(brief, str(tmp_path), 2, client=client, task_id="t")
    said = " ".join(s.text_frame.text for p in Presentation(res["pptx"]).slides for s in p.shapes if s.has_text_frame)
    ran = {x["line"]: x["says"] for x in json.loads((tmp_path / "workings.json").read_text())}
    assert client.seen and "true" in ran.values() and "false" in ran.values()
    assert "Two leases are agreed" in said and "lowest rent" not in said and "committee" not in said


FILED = ASK + ", compare with the Cushman rent survey\n--- depots.csv ---\n" + DEPOTS + "\n--- خطة الفروع.txt ---\nThe company opened its accounts office in 2020. Board memo of May."
WEB = [{"id": "F9", "text": "Rents rose 4% in 2026 (Knight Frank, https://kf.example/rents)", "url": "https://kf.example/rents", "label": "Knight Frank", "research": True}]


@pytest.mark.parametrize("said, prov, want", [
    ("depots.csv", [], "depots.csv"), ("Depots.csv; team analysis", [], "Depots.csv"), ("Source: depots.csv, rows 1 to 7", [], "Source: depots.csv, rows 1 to 7"),
    ("Board memo", [], "Board memo"), ("Cushman rent survey", [], "Cushman rent survey"), ("Knight Frank, 2026", ["F9"], "Knight Frank, 2026"),
    ("خطة الفروع", [], "خطة الفروع"), ("Illustrative figures", [], "Illustrative figures"),
    ("Company accounts", [], "depots.csv, خطة الفروع.txt"), ("McKinsey Global Logistics Report 2025", [], "depots.csv, خطة الفروع.txt"),
    ("McKinsey Global Logistics Report 2025", ["F9"], "Knight Frank"), ("تقرير وزارة النقل", [], "depots.csv, خطة الفروع.txt"),
    ("depots.csv; JLL market outlook", [], "depots.csv")])
def test_a_source_line_names_what_was_given_or_read(said, prov, want):
    slides = [{"title": "x", "source": {"text": said, "prov": prov}}, {"title": "y", "parts": [{"source": said}]}]
    T.right_sources(slides, FILED, WEB)
    assert slides[0]["source"]["text"] == want
    if not prov:
        assert slides[1]["parts"][0]["source"] == want


def test_a_source_line_goes_when_nothing_was_given():
    slides = [{"title": "Sales are 5", "source": {"text": "Company accounts"}}, {"title": "y", "source": "Internal data"}]
    assert len(T.right_sources(slides, "Make a slide: sales are 5", [])) == 2
    assert all("source" not in s for s in slides)


# ---- a chart or a table beside the file's own one: asked about with both values, never written over
def beside(values, name="Rent EUR per sqm", **more):
    return {"archetype": "bar_takeaway", "title": "DP-01 leads", "chart": {"kind": "bar", "categories": ["DP-01", "DP-02", "DP-03", "DP-04", "DP-05"],
                                                                           "series": [{"name": name, "values": list(values)}], **more}}


OTHER = {                                                  # what may stand under the file's own row names, though most of its figures are the file's
    "a scenario": beside([100, 120, 80, 72, 140], "Rent if DP-04 renews"),
    "a restated year": beside([90, 85, 82, 81, 74], "Score, restated"),
    "a rounded column": beside([900, 400, 500, 1000, 400], "Square metres, to the nearest hundred"),
    "another currency for one": beside([100, 120, 80, 51.6, 140], "Rent, DP-04 in GBP"),
    "un scénario": beside([100, 120, 80, 72, 140], "Loyer si DP-04 est renouvelé"),
    "سيناريو": beside([100, 120, 80, 72, 140], "الإيجار بعد التجديد"),
}


@pytest.mark.parametrize("what", OTHER)
def test_another_column_under_the_same_row_names_is_never_written_over(what):
    s = [copy.deepcopy(OTHER[what])]
    T.gate(s, SRC)
    assert s == [OTHER[what]]
    rows = [[c, str(v)] for c, v in zip(OTHER[what]["chart"]["categories"], OTHER[what]["chart"]["series"][0]["values"])]
    s = [{"archetype": "table_takeaway", "title": "DP-01 leads", "table": {"columns": ["Depot", "Value"], "rows": rows}}]
    was = copy.deepcopy(s)
    T.gate(s, SRC)
    assert s == was


def test_the_writer_and_the_person_are_asked_with_both_values():
    s = [beside([100, 120, 80, 72, 140])]
    got, = T.exhibits(s, SRC)
    assert got.slide == 1 and "72" in got.text and "60" in got.why and "Rent EUR per sqm" in got.why
    rep = T.gate(s, SRC)
    assert "DP-04" in T.in_words(rep) and "72" in T.in_words(rep) and "60" in T.in_words(rep)


def test_a_figure_the_person_gave_is_right_and_not_asked_about():
    src = T.sources(facts(), DEPOTS, ASK + ". If the lease of DP-04 is renewed its rent is EUR 72 a metre.")
    assert T.exhibits([beside([100, 120, 80, 72, 140])], src) == []
    assert T.exhibits([beside([100, 120, 80, 60, 140])], SRC) == []


def test_a_chart_of_the_best_keeps_the_figures_that_are_not_the_files():
    s = [{"archetype": "bar_takeaway", "title": "The best four score 79 or more",
          "chart": {"kind": "bar", "categories": ["DP-01", "DP-02", "DP-04", "DP-05"], "series": [{"name": "Score", "values": [90, 85, 79, 83]}]}}]
    was = copy.deepcopy(s[0]["chart"])
    T.gate(s, SRC)
    assert s[0]["chart"] == was                              # DP-05 was scored again: which four are the best is not for code to say
