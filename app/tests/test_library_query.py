from engines.forge import library_pick as LP
from engines.forge import library_query as LQ


class _Client:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def chat(self, **kw):
        self.calls.append(kw)
        return {"choices": [{"message": {"content": self.replies.pop(0)}}]}


def _process(n=4):
    steps = [{"title": f"Step {i + 1}", "text": f"Do thing {i + 1}"} for i in range(n)]
    return {"archetype": "grid", "title": "How we roll it out", "layout": "full",
            "parts": [{"type": "process", "steps": steps}]}


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("MH_LIBRARY_QUERY", raising=False)
    LQ.set_client(_Client(["cycle"]))
    assert LQ.on() is False


def test_the_look_comes_from_the_vocabulary_and_varies(monkeypatch):
    monkeypatch.setenv("MH_LIBRARY_QUERY", "1")
    c = _Client(["I would use a cycle.", "banana", "process"])
    LQ.set_client(c)
    assert LQ.on()
    assert LQ.ask_look(_process(), ("process", "cycle")) == "cycle"
    assert LQ.ask_look(_process(), ("process", "cycle")) is None             # outside the vocabulary: ignored
    LQ.STATE.used["process"] = 3
    LQ.ask_look(_process(), ("process", "cycle", "timeline"))
    assert "process x3" in c.calls[-1]["messages"][1]["content"]              # the deck's used looks are in the prompt


def test_choose_can_draw_another_look_of_the_same_units():
    s = _process()
    kind, units, _ = LP.units_of(s)
    assert kind == "process" and "cycle" in LP.FAMILY["process"]
    assert LP.choose(s, kind="venn") is None or LP.choose(s, kind="venn")["picked_look"] == "process"   # not in the family: ignored


def test_pick_uses_the_sheet_number_and_zero_keeps_the_default(monkeypatch):
    monkeypatch.setenv("MH_LIBRARY_QUERY", "1")
    cands = [{"item": "a"}, {"item": "b"}, {"item": "c"}]
    monkeypatch.setattr(LQ, "sheet", lambda cs: (b"\x89PNG", len(cs)))
    from engines.forge import review
    monkeypatch.setattr(review, "image_part", lambda b: {"type": "image_url", "image_url": {"url": "data:,"}})
    LQ.set_client(_Client(["2", "0", "7"]))
    s = {"title": "t"}
    assert LQ.pick(s, cands)["item"] == "b"
    assert LQ.pick(s, cands) is None
    assert LQ.pick(s, cands) is None                                          # 7 is not on the sheet
    assert LQ.pick(s, cands[:1])["item"] == "a"                               # one candidate: no call


def test_chart_options_respect_series_limits():
    assert "doughnut" in LQ.chart_options("pie", 1, 4)
    assert LQ.chart_options("pie", 3, 4) == ("pie",)                          # a pie takes one series
    assert "line" not in LQ.chart_options("column", 1, 3)                     # too few points for a trend


def test_chart_kind_is_picked_from_its_family_and_varied(monkeypatch):
    monkeypatch.setenv("MH_LIBRARY_QUERY", "1")
    LQ.set_client(_Client(["I pick doughnut", "nonsense"]))
    slides = [{"title": "Mix", "chart": {"kind": "pie", "series": [[1, 2, 3]], "categories": ["a", "b", "c"]}},
              {"title": "Mix 2", "chart": {"kind": "pie", "series": [[1, 2, 3]], "categories": ["a", "b", "c"]}}]
    LQ.diversify_charts(slides)
    assert slides[0]["chart"]["kind"] == "doughnut"
    assert slides[1]["chart"]["kind"] == "pie"                                # answer outside the options: unchanged


def test_diversify_is_a_noop_when_off(monkeypatch):
    monkeypatch.delenv("MH_LIBRARY_QUERY", raising=False)
    slides = [{"title": "x", "chart": {"kind": "pie", "series": [[1]], "categories": ["a"]}}]
    assert LQ.diversify(slides)[0]["chart"]["kind"] == "pie"
