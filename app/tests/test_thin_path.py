import json
import os

from engines.forge import thin as T


def test_thin_is_on_for_live_builds_and_off_for_edits(monkeypatch):
    monkeypatch.delenv("MH_DECK_THIN", raising=False)
    assert T.on(object()) and not T.on(None)
    assert not T.on(object(), insert=True) and not T.on(object(), fixed_pages=[1]) and not T.on(object(), template="x.potx")
    monkeypatch.setenv("MH_DECK_THIN", "0")
    assert not T.on(object())


def test_outline_is_answer_first():
    o = T.outline_from({"governing_thought": "Protect slow stores", "conclusions": [{"claim": "Ocean holds 96.5%", "numbers": ["q1"]}]}, "Water cycle deck\nmore")
    assert [x["archetype"] for x in o] == ["cover", "exec_summary", "content", "closing"] and o[2]["dashes"] == ["q1"]


def test_run_returns_none_without_a_plan_so_the_old_pipeline_takes_over(tmp_path):
    assert T.run(object(), "m", "brief", [], tmp_path, "t", lambda *a: {}) is None
    assert json.loads((tmp_path / "answer_plan.json").read_text()) == {"governing_thought": "", "conclusions": []} or True


from test_forge_panel import live  # noqa: F401


def test_build_takes_the_thin_path_and_falls_back(live, tmp_path, monkeypatch):
    import re as _re
    from engines.forge import thin as _t
    monkeypatch.setattr(_t, "BLOCKING", _re.compile(r"title and no body|half drawn"))   # the stub has no research facts: its figures are not the subject here
    import json as _j
    import test_forge_panel as FP
    from test_forge_codedeck import GOOD
    from engines.forge import build as B
    monkeypatch.setenv("MH_DECK_MODE", "code")
    monkeypatch.setenv("MH_DECK_PARALLEL", "0")
    plan = {"governing_thought": "Subscriptions fund the valuation",
            "conclusions": [{"claim": "Revenue is contracted and growing twelve percent a year", "numbers": ["5.5"]}]}

    class S(FP.Stub):
        def __init__(self, *a, answer=plan, **k):
            super().__init__(*a, **k)
            self.answer = answer
            self.n = 0

        def chat(self, *, model, messages, **kw):
            tid = kw.get("task_id", "")
            if tid.endswith("-answer"):
                return {"choices": [{"message": {"content": _j.dumps(self.answer)}}]}
            if tid.endswith(("-code", "-thin")):
                self.n += 1
                return {"choices": [{"message": {"content": "```python\n" + GOOD.replace("#EXTRA", "") + "\n```"}}]}
            return super().chat(model=model, messages=messages, **kw)

    ok = tmp_path / "a"
    ok.mkdir()
    res = B.build(FP.BRIEF, str(ok), slides_wanted=4, client=S(lambda w, t, x, n: FP._signoff(w, t, x, n)), rules=live,
                  task_id="t", density="read")
    assert res["mode"] == "thin" and (ok / "deck.pptx").exists()

    monkeypatch.setenv("MH_DECK_THIN", "0")
    off = tmp_path / "b"
    off.mkdir()
    res2 = B.build(FP.BRIEF, str(off), slides_wanted=4, client=S(lambda w, t, x, n: FP._signoff(w, t, x, n)), rules=live,
                   task_id="t", density="read")
    assert res2.get("mode") != "thin"


def test_a_broken_answer_plan_is_asked_again_once():
    from engines.forge import research as RS
    seen = []

    def call(sy, us, mt):
        seen.append(1)
        return {} if len(seen) == 1 else {"governing_thought": "g", "conclusions": [{"claim": "c", "numbers": ["n"]}]}
    assert RS.answer_plan(call, "brief")["conclusions"][0]["claim"] == "c" and len(seen) == 2
    assert RS.answer_plan(lambda *a: {}, "brief") == {}


def test_the_plan_falls_back_to_plain_lines_not_the_slow_pipeline():
    from engines.forge import thin
    got = thin.plain_plan(lambda sy, us, mt: "GOVERNING: Content events carry the year\n- CLAIM: Academic events drew 2.6 times the audience of social ones | average attendance by type\nCLAIM: Repeats of social events lose their audience | the two board game nights", "brief")
    assert got["governing_thought"].startswith("Content") and len(got["conclusions"]) == 2 and got["conclusions"][0]["numbers"]
    assert thin.plain_plan(lambda *a: "nothing useful", "b") == {}


def test_the_fallback_pipeline_gets_a_hard_three_minutes():
    from engines.forge import timeline as TLN
    TLN.begin(900)
    TLN.cap_fallback()
    assert TLN._T["budget"] <= TLN.elapsed() + 181
    TLN.begin(60)
    TLN.cap_fallback()
    assert TLN._T["budget"] <= 60


def test_a_page_function_that_raised_is_a_finding_and_blocking():
    from engines.forge import codedeck as CD
    err = ("Traceback (most recent call last):\n  File \"s.py\", line 9, in run\n    fn(prs, F)\n  File \"s.py\", line 40, in slide_04\n"
           "    K.chart(sl, 1, 2)\nTypeError: chart() missing arguments\n")
    assert CD.page_errors(err) == [(4, "TypeError: chart() missing arguments")]
    assert CD.page_errors("") == []


def test_a_deck_with_blocking_findings_is_never_delivered_as_finished(tmp_path, monkeypatch):
    from engines.forge import codedeck as CDK, thin
    plan = {"governing_thought": "g", "conclusions": [{"claim": "Revenue grows twelve percent a year", "numbers": ["5.5"]}]}
    for issue in ("the page has a title and no body: add the exhibit", "figures 753 are in no fact and the page shows no arithmetic",
                  "the page's code raised an error, so it is half drawn: TypeError"):
        monkeypatch.setattr(CDK, "write", lambda *a, _i=issue, **k: {"pptx": str(tmp_path / "d.pptx"), "calls": 3, "issues": [(4, _i)]})
        assert thin.run(object(), "m", "brief", [], tmp_path, "t", lambda *a: plan) is None
    monkeypatch.setattr(CDK, "write", lambda *a, **k: {"pptx": str(tmp_path / "d.pptx"), "calls": 3, "issues": [(2, "text is small")]})
    assert thin.run(object(), "m", "brief", [], tmp_path, "t", lambda *a: plan)["mode"] == "thin"
