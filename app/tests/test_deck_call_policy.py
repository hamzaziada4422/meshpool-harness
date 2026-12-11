"""The deck build's one call policy (engines/forge/timeline.py GuardedClient) and the things it reports: no duplicate
call while an abandoned one can still answer, a deadline that leaves the client's own backoff room, outages waited
out for any stage, a per-build call and cost budget that ends rounds cleanly, the call journal a resumed build replays,
and the one plain line in the reply when rounds were cut, fallbacks used or steps lost. Stub models only."""
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engines.forge import timeline as TLN  # noqa: E402


def _ok(text="{}"):
    return {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 100, "completion_tokens": 50}}


class Count:
    def __init__(self, fail=None):
        self.n, self.fail = 0, list(fail or [])

    def chat(self, **kw):
        self.n += 1
        if self.fail:
            raise self.fail.pop(0)
        return _ok(f'{{"n": {self.n}}}')


@pytest.fixture()
def fresh(monkeypatch):
    for k in ("MH_DECK_MAX_CALLS", "MH_DECK_MAX_TOKENS", "MH_DECK_MAX_USD", "MH_DECK_CALL_S", "MH_ENGINE_JOB",
              "MH_ENGINE_CALL_WAIT_S", "MH_DECK_OUTAGE_S", "MH_STORY_OUTAGE_S"):
        monkeypatch.delenv(k, raising=False)
    waits = []
    monkeypatch.setattr(TLN, "_wait", waits.append)
    TLN.begin(None)
    return waits


def _msg(t="hello"):
    return {"model": "m", "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": t}],
            "max_tokens": 10}


# ---------------------------------------------------------------- A1: one per-call policy
def test_the_deadline_leaves_room_for_the_clients_own_backoff(fresh, monkeypatch):
    monkeypatch.setenv("MH_DECK_CALL_S", "240")
    assert TLN.call_deadline() == pytest.approx(240)
    monkeypatch.setenv("MH_ENGINE_JOB", "1")                     # inside an engine job the client waits out a rate
    monkeypatch.setenv("MH_ENGINE_CALL_WAIT_S", "300")           # limit itself for up to 300 s: the guard must not
    assert TLN.call_deadline() >= 300 + 240 - 1                  # abandon a call the client is still waiting on


def test_an_outage_is_waited_out_for_any_stage_and_the_call_is_not_duplicated(fresh):
    c = Count(fail=[ConnectionError("502 Bad Gateway"), ConnectionError("503 down")])
    r = TLN.GuardedClient(c, call_s=5).chat(**_msg())
    assert json.loads(r["choices"][0]["message"]["content"]) == {"n": 3}
    assert c.n == 3 and fresh == [10.0, 20.0]                    # one call per attempt, waits 10 s then 20 s
    with pytest.raises(ValueError):                              # a bad answer is not an outage: no wait, no retry
        TLN.GuardedClient(Count(fail=[ValueError("not JSON")]), call_s=5).chat(**_msg())
    assert fresh == [10.0, 20.0]


def test_an_outage_longer_than_the_window_goes_up(fresh, monkeypatch):
    monkeypatch.setenv("MH_DECK_OUTAGE_S", "15")
    c = Count(fail=[ConnectionError("down")] * 5)
    with pytest.raises(ConnectionError):
        TLN.GuardedClient(c, call_s=5).chat(**_msg())
    assert c.n == 2 and fresh == [10.0]                          # 10 s fits the 15 s window, 10 + 20 does not


def test_a_hung_call_is_sent_once_and_reported(fresh):
    calls = []

    class Hang:
        def chat(self, **kw):
            calls.append(1)
            threading.Event().wait(3)
    with pytest.raises(TLN.TimedOut, match="not sent again"):
        TLN.GuardedClient(Hang(), call_s=0.05).chat(**_msg())
    assert len(calls) == 1
    assert "1 model call did not answer in time" in TLN.reply_line(TLN.report())


def test_two_guards_never_stack():
    inner = Count()
    g = TLN.GuardedClient(TLN.GuardedClient(inner, call_s=7))
    assert g._inner is inner and g._call_s == 7
    assert isinstance(g, TLN.GuardedClient) and g.__class__ is Count      # isinstance(client, LiveClient) sees through


# ---------------------------------------------------------------- A3: the per-build call and cost budget
def test_the_call_budget_ends_rounds_cleanly_then_refuses_calls(fresh, monkeypatch):
    monkeypatch.setenv("MH_DECK_MAX_CALLS", "2")
    c = Count()
    g = TLN.GuardedClient(c, call_s=5)
    g.chat(**_msg("a"))
    assert not TLN.over_budget("deck review")
    g.chat(**_msg("b"))
    assert TLN.over_budget("deck review")                        # the soft cap: no new round starts
    rep = TLN.report()
    assert rep["cut_why"]["deck review"] == "cost" and rep["spend"]["calls"] == 2
    g.chat(**_msg("c"))                                          # a round already running may finish its calls...
    with pytest.raises(TLN.BudgetSpent):                         # ...up to 1.5x, then nothing more is sent
        g.chat(**_msg("d"))
    assert c.n == 3
    assert "model-call and cost limit, deck review stopped early" in TLN.reply_line(TLN.report())


def test_the_cost_cap_counts_tokens_and_money(fresh, monkeypatch):
    monkeypatch.setenv("MH_DECK_MAX_TOKENS", "200")
    g = TLN.GuardedClient(Count(), call_s=5)
    g.chat(**_msg("a"))
    assert not TLN.spend_over()
    g.chat(**_msg("b"))                                          # 2 x 150 tokens > 200
    assert TLN.spend_over() and TLN.report()["spend"]["tokens"] == 300


# ---------------------------------------------------------------- A2: the call journal (resumed builds)
def test_a_resumed_build_replays_every_answered_call(fresh):
    kept: dict = {}
    TLN.bind_journal(lambda k: None, kept.__setitem__)          # the first run: nothing to read, every answer kept
    c1 = Count()
    g = TLN.GuardedClient(c1, call_s=5)
    a1 = g.chat(**_msg("cover words"))
    a2 = g.chat(**_msg("cover words"))                           # the same request twice is two steps
    g.chat(**dict(_msg('repair <run id="abc123"/>')))
    assert c1.n == 3 and len(kept) == 3
    TLN.begin(None)                                              # the resumed run, reading the journal
    TLN.bind_journal(kept.get, kept.__setitem__)
    c2 = Count()
    g2 = TLN.GuardedClient(c2, call_s=5)
    text = lambda r: r["choices"][0]["message"]["content"]  # noqa: E731
    assert text(g2.chat(**_msg("cover words"))) == text(a1) == '{"n": 1}'
    assert text(g2.chat(**_msg("cover words"))) == text(a2) == '{"n": 2}'   # each kept answer in its own order
    g2.chat(**_msg('repair <run id="ffee99"/>'))                # a fresh run id is the same request
    assert c2.n == 0 and TLN.report()["spend"]["replayed"] == 3
    g2.chat(**_msg("something new"))
    assert c2.n == 1


def test_notes_survive_a_resume():
    TLN.begin(None)
    saved = {}
    TLN._T["persist"] = saved.update
    TLN.fallback("whole-deck writer", "it returned no JSON")
    TLN.lost("the peer comparison", "TimeoutError")
    TLN.begin(None)
    TLN.restore(saved)
    line = TLN.reply_line(TLN.report())
    assert "one-author deck writer failed" in line and "the peer comparison did not run (TimeoutError)" in line


# ---------------------------------------------------------------- A3: the reply line
def test_the_reply_line_is_one_plain_sentence_or_nothing():
    assert TLN.reply_line({"cut": [], "fallbacks": [], "lost": [], "timeouts": []}) == ""
    line = TLN.reply_line({"cut": ["deck review", "the final rewrite of slides over a limit"],
                           "cut_why": {"deck review": "time", "the final rewrite of slides over a limit": "cost"},
                           "fallbacks": [{"what": "research dossier", "why": "x"}],
                           "lost": [{"what": "The analysis step (what the facts mean together)", "why": "TimedOut"}],
                           "timeouts": [{"stage": "x"}, {"stage": "y"}]})
    assert line.startswith(" Note: To stay within the build's time limit, deck review stopped early")
    assert "cost limit, the final rewrite of slides over a limit stopped early" in line
    assert "The analysis step (what the facts mean together) did not run (TimedOut)" in line
    assert "2 model calls did not answer in time and were skipped" in line
    assert "research dossier" not in line and line.count(".") <= 2 and "\n" not in line


# ---------------------------------------------------------------- A3: the trace loop honours the budget
def test_figure_tracing_past_the_budget_runs_no_model_and_takes_figures_out_by_code(tmp_path, monkeypatch):
    from engines.forge import trace as TR
    from test_trace_complete import BRIEF, RULES, _draw, _slides
    slides = _slides("Revenue reached $512m in 2025, up 31%", ["Margin rose to 22%"])
    p = tmp_path / "d.pptx"
    _draw(slides, p)
    monkeypatch.setattr(TR, "_over_budget", lambda what: True)
    asked = []
    out = TR.complete(p, brief=BRIEF, facts=[], rules=RULES, slides=slides, redraw=lambda: _draw(slides, p),
                      revise=lambda asks: asked.append(asks) or set(asks),
                      research=lambda qs: asked.append(qs) or [])
    assert asked == []                                           # no research, no rewrite call
    assert out["rounds"] == 1 and any("budget was spent" in n for n in out["notes"])


# ---------------------------------------------------------------- A4: silent failures reach the reply
def test_a_failed_company_lookup_is_a_failure_not_no_company(monkeypatch):
    from engines.research import dossier as D
    monkeypatch.setenv("MH_SEC_GUESS", "0")
    ident = D.identify("A deck on Acme Corp", Count(fail=[RuntimeError("gateway down")] * 4), ["m1", "m2"])
    assert ident["companies"] == [] and "gateway down" in ident["error"]
    errs: list = []
    assert D._chat_json(Count(), [], "s", "u", "t", errors=errs) is None and errs == ["no model returned JSON"]


def test_user_choice_tells_an_opt_out_from_a_failure():
    from engines.forge import research as RS
    assert RS.user_choice("MH_RESEARCH=0")
    assert RS.user_choice("the request asks for no outside research")
    assert not RS.user_choice("the search provider timed out")


def test_a_damaged_company_settings_file_is_said(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    from engines.forge import brand as B
    from engines.forge import engine as E
    B.store_dir().joinpath("profiles.json").write_text("{not json", encoding="utf-8")
    look, prof = E.brand_from("A 10-slide deck on the market")
    assert prof is None
    note = E.look_notice(look, None, False)
    assert "NOT used" in note and "company settings file could not be read" in note
    B.store_dir().joinpath("profiles.json").unlink()            # no file at all is simply no company: nothing said
    E.brand_from("A 10-slide deck on the market")
    assert E.look_notice({}, None, False) == ""


def test_a_missing_company_master_is_said(tmp_path, monkeypatch):
    from engines.forge import brand as B
    assert B.master_missing({"template_mode": "master", "template": str(tmp_path / "gone.potx")}) \
        == "the company master file gone.potx is missing"
    assert B.master_missing({"template_mode": "colours", "template": str(tmp_path / "gone.potx")}) is None


def test_a_theme_word_keeps_the_company_template(tmp_path, monkeypatch):
    """'ocean theme' with a company template: the template stays and the colours go into it (the old path dropped the
    template silently). A template set to be followed exactly keeps its colours, and the reply says so."""
    from test_brand import GREEN, make_deck, make_logo
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    from engines.forge import brand as B
    from engines.forge import engine as E
    from engines.forge.template import PALETTES
    deck = make_deck(tmp_path / "wide.pptx", make_logo(tmp_path / "logo.png"))
    B.save(B.learn([deck]), activate=True)
    look, prof = E.brand_from("A deck on the market, ocean theme, sans fonts")
    assert Path(look["template"]).exists()
    assert look["theme"]["accent1"] == PALETTES["ocean"]["accent1"] != GREEN and look["theme"]["fonts"]["major"] == "Arial"
    assert E.look_notice(look, None, True) == ""
    look, _ = E.brand_from("A deck on the market, accent #7C3AED")
    assert look["theme"]["accent1"] == "7C3AED" and look["theme"]["fonts"]["major"] == "Calibri"   # the rest stays
    strict = dict(prof, strict_master=True, follow_exactly=True, template_mode="master")
    E.LOOK_PROBLEM.update(why=None, note=None)
    look2 = E.with_asked_colours(B, strict, {"palette": "ocean"})
    assert look2.get("strict") and look2["template"]
    note = E.look_notice(look2, None, True)
    assert "the ocean colours were not applied" in note and "followed exactly" in note


# ---------------------------------------------------------------- the reply says it, end to end
def test_the_engine_reply_says_when_rounds_were_cut_and_steps_lost(tmp_path, monkeypatch):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import engine as FE

    def fake_build(brief, out, n, **k):
        prs = Presentation()
        for i in range(n):
            s = prs.slides.add_slide(prs.slide_layouts[1])
            s.shapes.title.text = f"North revenue grew 18% in part {i + 1}"
            s.placeholders[1].text = "North grew 18% on new stores, while the South held its share and the East shrank. " * 2
            s.shapes.add_textbox(Inches(1), Inches(6), Inches(4), Inches(1)).text_frame.text = "Source: accounts"
        p = Path(out) / "deck.pptx"
        prs.save(p)
        return {"pptx": str(p), "rules": {}, "calls": 3, "rounds": 1, "unresolved": {},
                "timeline": {"cut": ["deck review"], "cut_why": {"deck review": "time"}, "fallbacks": [],
                             "lost": [{"what": "the peer comparison", "why": "TimedOut"}], "timeouts": []}}
    monkeypatch.setattr("engines.forge.build.build", fake_build)
    monkeypatch.setattr(FE, "brand_from", lambda task, files=None: ({}, None))
    monkeypatch.setenv("MH_CLAIM_REPAIR", "0")
    res = FE.solve("A 3-slide deck on Northwind's regional growth", workdir=str(tmp_path), task_id="t")
    a = res["answer"]
    assert "Note: To stay within the build's time limit, deck review stopped early" in a
    assert "the peer comparison did not run (TimedOut)" in a


def test_a_slide_fix_that_keeps_failing_is_reported_as_lost(tmp_path, monkeypatch):
    from test_slides_resume import BRIEF, _Client
    import engines.forge.build as B
    from engines.forge import common, validate_pptx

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
    fixes = []

    class BadFix(_Client):
        def chat(self, *, model, messages, **kw):
            if "Fix this one consulting slide" in messages[0]["content"]:
                fixes.append(1)
                return {"choices": [{"message": {"content": "sorry, no JSON"}}]}
            return super().chat(model=model, messages=messages, **kw)
    res = B.build(BRIEF, str(tmp_path), 4, client=BadFix(), task_id="t")
    if not fixes:
        pytest.skip("no slide needed a fix in this stub build")
    lost = [x["what"] for x in res["timeline"]["lost"]]
    assert any(w.startswith("The rewrite of slide") for w in lost), lost
    assert "The rewrite of slide" in TLN.reply_line(res["timeline"])
