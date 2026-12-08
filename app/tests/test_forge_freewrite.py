"""Free-write path (engines/forge/build.py write_whole_deck): one author writes every slide in one call, so a figure is
worked out once. Falls back to one call per slide when the reply is unusable."""
import json

import test_forge_panel as FP
from test_forge_panel import live  # noqa: F401  (the fixture)
from engines.forge import build as B


class Whole(FP.Stub):
    def __init__(self, *a, whole="ok", **k):
        super().__init__(*a, **k)
        self.whole, self.deck_calls, self.slide_calls = whole, 0, 0

    def chat(self, *, model, messages, **kw):
        sys_, user = messages[0]["content"], messages[-1]["content"]
        if "write a WHOLE consulting deck" in sys_:
            self.deck_calls += 1
            self.model = model
            if self.whole == "bad":
                return {"choices": [{"message": {"content": json.dumps({"slides": []})}}]}
            lines = user.split("dashes under each title (write each slide to prove its title with them):\n", 1)[1]
            planned = [json.loads(l) for l in lines.split("\n\nFacts", 1)[0].split("\n") if l.startswith("{")]
            body = {"figures": [{"name": "north revenue", "value": "$120m", "basis": "2025", "facts": ["F1"]}],
                    "slides": [FP._slide_body(x) for x in planned]}
            return {"choices": [{"message": {"content": json.dumps(body)}}]}
        if "ONE consulting slide" in sys_:
            self.slide_calls += 1
        return super().chat(model=model, messages=messages, **kw)


def test_one_call_writes_the_whole_deck(live, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DECK_MODE", "free")
    monkeypatch.setenv("MH_DECK_WRITER_MODEL", "strong-writer")
    stub = Whole(lambda who, target, text, n: FP._signoff(who, target, text, n))
    B.build(FP.BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=live, task_id="t", density="read")
    assert stub.deck_calls == 1 and stub.slide_calls == 0 and stub.model == "strong-writer"
    assert json.loads((tmp_path / "figures.json").read_text())[0]["value"] == "$120m"
    assert len(json.loads((tmp_path / "slides.json").read_text())) == 4


def test_an_unusable_reply_falls_back_to_one_call_per_slide(live, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DECK_MODE", "free")
    stub = Whole(lambda who, target, text, n: FP._signoff(who, target, text, n), whole="bad")
    B.build(FP.BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=live, task_id="t", density="read")
    assert stub.deck_calls == 1 and stub.slide_calls >= 3
    assert len(json.loads((tmp_path / "slides.json").read_text())) == 4


def test_the_company_skill_reaches_the_whole_deck_prompt(live, tmp_path, monkeypatch):
    from engines.forge import company_skill as CS

    class Sk:
        def brief(self):
            return "SKILL-BRIEF-MARKER dense, action titles"

        def plan(self, spec):
            return {"layout": "Chart and takeaway", "use": "to prove a number", "avoid": "", "warnings": []}
    monkeypatch.setattr(CS, "active", lambda: Sk())
    monkeypatch.setenv("MH_DECK_MODE", "free")
    seen = {}

    class Spy(Whole):
        def chat(self, *, model, messages, **kw):
            if "write a WHOLE consulting deck" in messages[0]["content"]:
                seen["sys"], seen["user"] = messages[0]["content"], messages[-1]["content"]
            return super().chat(model=model, messages=messages, **kw)
    stub = Spy(lambda who, target, text, n: FP._signoff(who, target, text, n))
    B.build(FP.BRIEF, str(tmp_path), slides_wanted=4, client=stub, rules=live, task_id="t", density="read")
    assert "SKILL-BRIEF-MARKER" in seen["sys"] and '"layout": "Chart and takeaway"' in seen["user"]
