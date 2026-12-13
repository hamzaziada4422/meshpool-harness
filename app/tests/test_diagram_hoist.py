"""A diagram's items nested under its archetype name are lifted to where the renderer reads them."""
from engines.forge import render as R


def test_nested_funnel_stages_are_lifted():
    s = {"archetype": "funnel", "title": "t", "funnel": {"stages": [{"label": "a"}, {"label": "b"}], "note": "n"}}
    out = R.hoist_payload(s)
    assert out["stages"] == [{"label": "a"}, {"label": "b"}] and out["note"] == "n" and "funnel" not in out
    assert "stages" not in s                               # the input is left as it was


def test_a_list_under_the_archetype_name_is_the_items():
    out = R.hoist_payload({"archetype": "pyramid", "pyramid": [{"title": "x"}]})
    assert out["levels"] == [{"title": "x"}]


def test_items_already_in_place_win_and_other_slides_pass_through():
    s = {"archetype": "cycle", "steps": [{"title": "a"}], "cycle": {"steps": [{"title": "b"}]}}
    assert R.hoist_payload(s) is s
    t = {"archetype": "chart", "chart": {"kind": "bar"}}
    assert R.hoist_payload(t) is t
    assert R.normalize({"archetype": "funnel", "funnel": {"stages": [{"label": "a"}]}})["stages"] == [{"label": "a"}]
