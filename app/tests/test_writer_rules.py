"""First-pass quality (engines/forge/writer_rules.py): one compact WRITING RULES block made from rules.yaml in every
writer, planner and repair prompt, one title rule, the figure sheet, the MD's top demands and the reviewers' rubric fitted
by priority, and the deterministic pre-check with autofix and one targeted retry before the draw. Stub models only."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engines.forge import writer_rules as WR  # noqa: E402
from engines.forge.common import load_rules  # noqa: E402

R = load_rules()
ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- the block and the one title rule
def test_the_block_carries_the_checkers_own_rules_and_stays_short():
    blk = WR.block("read", "exhibit_argument")
    T = R["pptx"]["titles"]
    for b in WR._banned_words(R)[:10]:
        assert f'"{b}"' in blk
    assert f"at most {T['max_words']} words" in blk and f"at most {T['max_lines']} lines" in blk
    w, b = WR.caps("read", "exhibit_argument")
    assert f"at most {w} words of body text and at most {b} bullets" in blk
    assert "no em dashes" in blk and "Clarity" in blk and "bars start at zero" in blk
    assert len(blk) < 2000 and len(WR.block("read", deck=True)) < 2000


def test_every_prompt_states_the_same_title_rule():
    from engines.forge import build as B
    rule = WR.title_rule()
    assert rule in B.CONSULTING and rule in B.SLIDE_SHAPE and "__TITLE_RULE__" not in B.SLIDE_SHAPE + B.CONSULTING
    src = (Path(B.__file__)).read_text()
    assert not re.search(r"(?i)titles?[^\n]{0,60}<= ?15 words", src)          # the old contradicting 15-word rule
    assert str(R["pptx"]["titles"]["max_words"]) in rule


# ---------------------------------------------------------------- autofix and the pre-check
def test_autofix_fixes_what_needs_no_model():
    s = {"archetype": "exhibit_argument", "title": "North revenue grew 18% in 2025.",
         "bullets": [{"text": "Moreover, margins held — at 14%!"}], "source": {"text": "Company accounts"}}
    done = WR.autofix(s)
    assert s["title"] == "North revenue grew 18% in 2025"
    assert s["bullets"][0]["text"] == "Margins held, at 14%."
    assert len(done) == 2


def test_precheck_tags_what_the_checker_would_flag():
    ban = WR._banned_words(R)[0]
    s = {"archetype": "exhibit_argument", "title": " ".join(["word"] * 30),
         "bullets": [{"text": f"We {ban} the plan; ZQX costs rise"} for _ in range(WR.caps("read", "exhibit_argument")[1] + 2)]}
    f = WR.precheck(s, "read")
    assert any(x.startswith("[P21]") and ban in x for x in f)
    assert any(x.startswith("[P11]") and "30 words" in x for x in f)
    assert any(x.startswith("[P10]") and "bullets" in x for x in f)
    assert any(x.startswith("[clarity]") and "ZQX" in x for x in f)
    assert not any("ZQX" in x for x in WR.precheck(s, "read", known="the ZQX programme"))   # the user's own term
    assert WR.precheck({"archetype": "cover", "title": "Northwind"}, "read") == []


def test_one_targeted_retry_is_kept_only_when_it_is_better():
    bad = {"archetype": "exhibit_argument", "title": "Market overview", "bullets": [{"text": "North grew 18%"}]}
    asked = []

    def retry(findings, slide):
        asked.append(findings)
        return dict(slide, title="North grew 18% and now leads the market")
    got, rep = WR.check_slide(json.loads(json.dumps(bad)), "read", R, "", retry=retry)
    assert len(asked) == 1 and any("[P11]" in x for x in asked[0])
    assert got["title"].startswith("North grew") and rep["retried"] and not WR.hard(rep["left"])
    worse = lambda f, s: dict(s, archetype="cover")                          # noqa: E731 - a changed archetype
    got2, _ = WR.check_slide(json.loads(json.dumps(bad)), "read", R, "", retry=worse)
    assert got2["archetype"] == "exhibit_argument" and got2["title"] == "Market overview"
    ok = {"archetype": "exhibit_argument", "title": "North grew 18% and now leads the market"}
    calls = []
    WR.check_slide(ok, "read", R, "", retry=lambda f, s: calls.append(1))
    assert calls == []                                                       # a clean slide costs no call


def test_the_figure_sheet_lists_the_storylines_figures_once():
    plan = [{"node": "0", "archetype": "cover", "title": "Plan 2026"},
            {"node": "1", "archetype": "exhibit_argument", "title": "North grew 18% to $420m",
             "dashes": ["North $420m (F3)", "no figure here", "North $420m (F3)"]},
            {"node": "2", "archetype": "exhibit_argument", "title": "Margins held"}]
    sheet = WR.figure_sheet(plan, {"governing_thought": "Grow North: 14% margin"})
    assert sheet.startswith("FIGURE SHEET") and "[1] North grew 18% to $420m" in sheet
    assert sheet.count("North $420m (F3)") == 1 and "Plan 2026" not in sheet and "no figure" not in sheet
    assert "(the answer) Grow North: 14% margin" in sheet
    assert WR.figure_sheet([{"node": "1", "archetype": "x", "title": "No numbers"}]) == ""
    assert len(WR.figure_sheet(plan * 50, limit=400)) <= 420


# ---------------------------------------------------------------- the rubric and the MD's demands
def test_the_rubric_fits_by_priority_and_keeps_the_mds_dislikes():
    from engines.review import personas as PS
    txt = PS.rubric_text("deck")
    assert len(txt) <= 3500 and txt.count("dislikes:") == txt.count("looks for")
    short = PS.rubric_text("deck", limit=1800)
    assert len(short) <= 1800 and "dislikes:" in short.split("\n\n")[-1]


def test_the_mds_top_demands_are_short():
    from engines.forge import md_playbook as MP
    top = MP.top()
    if top:
        assert top.lstrip().startswith("WHAT THE MD ALWAYS DEMANDS") and len(top) <= 950
        assert all(len(x) <= 170 for x in top.splitlines()[1:])


# ---------------------------------------------------------------- the prompts a build sends
def test_a_build_sends_the_rules_to_the_planner_and_every_writer(tmp_path, monkeypatch):
    from test_slides_resume import BRIEF, _Client, deck_env  # noqa: F401
    import engines.forge.build as B
    from engines.forge import common, validate_pptx
    from engines.forge import timeline as TLN

    def no_soffice(*a, **k):
        raise FileNotFoundError("soffice is not started in these tests")
    monkeypatch.setattr(common, "soffice_convert", no_soffice)
    monkeypatch.setattr(validate_pptx, "soffice_convert", no_soffice)
    for k, v in {"MH_LIBRARY_THUMBS": "0", "MH_FETCH_LOGOS": "0", "MH_DOSSIER": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_RESUME", raising=False)
    monkeypatch.setattr(TLN, "_wait", lambda s: None)
    monkeypatch.setattr(B, "MODEL", "main")
    monkeypatch.setattr(B, "STORY_MODEL", "main")
    seen = []

    class Rec(_Client):
        def chat(self, *, model, messages, **kw):
            seen.append((messages[0]["content"], messages[1]["content"]))
            return super().chat(model=model, messages=messages, **kw)
    B.build(BRIEF, str(tmp_path), 4, client=Rec(), task_id="t")
    story = [s for s, _ in seen if "engagement manager" in s]
    writers = [(s, u) for s, u in seen if "ONE consulting slide" in s]
    assert story and all("WRITING RULES" in s for s in story)
    assert writers and all("WRITING RULES" in s and "This slide (" in s for s, _ in writers)
    assert all("FIGURE SHEET" in u for _, u in writers)                    # the storyline's figures, to every writer
    pc = json.loads((tmp_path / "precheck.json").read_text())
    assert pc["slides"] and pc["stats"]["slides"] >= 1


# ---------------------------------------------------------------- the measurement over recorded decks
def test_the_measurement_runs_over_recorded_decks():
    sys.path.insert(0, str(ROOT / "testkit"))
    import writer_rules_eval as EV
    paths = EV.fixtures(ROOT)
    assert len(paths) >= 12
    m = EV.measure(paths[:12])
    assert m["slides"] > 50 and m["hard_after"] <= m["hard_before"]
    sz = EV.prompt_sizes()
    assert 0 < sz["slide_writer"]["rules_block"] < 2000 and sz["slide_writer"]["with"] > sz["slide_writer"]["without"]
