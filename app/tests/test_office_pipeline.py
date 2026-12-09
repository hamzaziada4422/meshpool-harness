"""The deterministic office pipelines, with a scripted model: no network, no cost."""
import json
import re
import shutil
from pathlib import Path

import pytest

from engines.office_kits import pipeline as PL

try:
    import openpyxl  # noqa: F401
    import pptx  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False
needs = pytest.mark.skipif(not HAVE, reason="kit packages not installed")


class Scripted:
    """A client whose answers come from a function of the prompt; counts calls."""
    def __init__(self, fn):
        self.fn, self.n = fn, 0

    def chat(self, *, model, messages, **kw):
        self.n += 1
        return {"choices": [{"message": {"content": json.dumps(self.fn(messages, self.n))}}]}


def _deck(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    for i, title in enumerate(["Cover title sample", "Body headline sample here", "Body headline two", "Thank you"], 1):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = title
        tb = s.shapes.add_textbox(Inches(1), Inches(3), Inches(6), Inches(0.5))
        tb.text_frame.text = f"{i:02d}" if i > 1 else "Sample subtitle"
    prs.save(tmp_path / "t.pptx")
    return tmp_path / "t.pptx"


@needs
def test_deck_build_runs_in_small_checked_steps(tmp_path):
    tpl = _deck(tmp_path)

    def model(msgs, n):
        user = msgs[1]["content"]
        if "TEMPLATE SLIDES" in user:
            return {"deck_title": "Review", "footer": "Review", "slides": [
                {"template_slide": 1, "message": "Cover"}, {"template_slide": 2, "message": "Events drew 93 people"},
                {"template_slide": 3, "message": "Research lost half"}, {"template_slide": 4, "message": "Close"}]}
        ids = [int(x) for x in re.findall(r"- id (\d+):", user)]
        return {"text": {str(i): "Math seminar drew 93" for i in ids}, "delete": []}

    out = tmp_path / "out.pptx"
    text, failed = PL.deck_build(str(tpl), str(out), notes="Math seminar drew 93 attendees.", slides="4-4", client=Scripted(model), model="m")
    assert not failed, text
    assert out.is_file() and "4 slides" in text and "Model steps:" in text
    from pptx import Presentation
    assert len(Presentation(str(out)).slides) == 4


@needs
def test_a_too_long_answer_is_sent_back_then_cut_by_code(tmp_path):
    tpl = _deck(tmp_path)
    calls = {"slide": 0}

    def model(msgs, n):
        user = msgs[1]["content"]
        if "TEMPLATE SLIDES" in user:
            return {"deck_title": "R", "footer": "R", "slides": [{"template_slide": i, "message": "m"} for i in (1, 2, 3, 4)]}
        ids = [int(x) for x in re.findall(r"- id (\d+):", user)]
        calls["slide"] += 1
        return {"text": {str(i): "word " * 600 for i in ids}, "delete": []}        # never fits

    out = tmp_path / "o.pptx"
    text, failed = PL.deck_build(str(tpl), str(out), notes="facts", slides="4-4", client=Scripted(model), model="m")
    assert not failed and out.is_file()
    assert "cut to fit" in text and calls["slide"] > 4        # retried, then cut by code, never a loop


def test_dcf_sanity_rules():
    ex = json.loads((PL.KT.EXCEL / "examples" / "dcf_inputs.json").read_text())
    assert PL._dcf_sanity(ex) == ""
    bad = json.loads(json.dumps(ex)); bad["terminal"]["g"] = 0.5
    assert "terminal growth" in PL._dcf_sanity(bad)
    bad = json.loads(json.dumps(ex)); bad["scenarios"]["Base"]["growth"][0] = 18
    assert "plausible" in PL._dcf_sanity(bad)


@needs
def test_dcf_build_end_to_end_with_a_scripted_model(tmp_path):
    ex = json.loads((PL.KT.EXCEL / "examples" / "dcf_inputs.json").read_text())
    answers = [{"company": "x"}, ex]                       # the first answer is wrong, the second is fine
    client = Scripted(lambda m, n: answers[min(n - 1, 1)])
    (tmp_path / "facts.md").write_text(json.dumps({k: ex[k] for k in ("price", "shares", "base_revenue", "base_nwc", "bridge")}))
    out = tmp_path / "d.xlsx"
    text, failed = PL.dcf_build("Example Foods", str(out), facts=str(tmp_path / "facts.md"), client=client, model="m")
    assert out.is_file() and client.n == 2, text
    assert "Independent verification" in text and "Audit" in text


def test_grounding_finds_figures_in_other_units():
    nums = PL._numbers("Revenue 41,526 mn. Shares 3.2 bn. Price 34.37")
    assert PL._grounded(41526, nums) and PL._grounded(3200, nums) and PL._grounded(34.37, nums)
    assert not PL._grounded(1.0, nums) and not PL._grounded(99, nums)


@needs
def test_dcf_build_refuses_to_invent_the_companys_own_figures(tmp_path):
    ex = json.loads((PL.KT.EXCEL / "examples" / "dcf_inputs.json").read_text())
    client = Scripted(lambda m, n: ex if n == 1 else {"missing": ["price", "shares", "base_revenue"]})
    (tmp_path / "f.md").write_text("The company makes cigarettes. Beta 0.6.")
    text, failed = PL.dcf_build("X", str(tmp_path / "x.xlsx"), facts=str(tmp_path / "f.md"), client=client, model="m")
    assert failed and "cannot be built yet" in text and "price" in text and not (tmp_path / "x.xlsx").exists()
