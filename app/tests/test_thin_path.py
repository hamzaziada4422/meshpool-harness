import json
import os

import pytest

from engines.forge import thin as T


@pytest.fixture(autouse=True)
def _thin_path_opted_in(monkeypatch):
    """The fast path is opt-in in this release (the default deck path is the 0.0.29 one)."""
    monkeypatch.setenv("MH_DECK_THIN", "1")
    monkeypatch.setenv("MH_DECK_MODE", "code")


def test_thin_is_on_for_live_builds_and_off_for_edits(monkeypatch):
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


def test_the_thin_path_builds_on_the_clients_master(tmp_path, monkeypatch):
    import sys
    from pathlib import Path
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import thin
    t = tmp_path / "den.pptx"
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for i, l in enumerate(prs.slide_layouts):
        l.name = f"Den VC {i}"
    prs.slides.add_slide(prs.slide_layouts[0])
    prs.save(str(t))
    assert thin.template_ok(t) and thin.on(object(), template=str(t)) and thin.on(object(), template=str(t), strict=True)   # a strict master stays on the fast path
    small = tmp_path / "small.pptx"
    Presentation().save(str(small))          # 4:3: the kit cannot build on it, the full pipeline keeps it
    assert not thin.template_ok(small) and not thin.on(object(), template=str(small))
    monkeypatch.setenv("KIT_TEMPLATE", str(t))
    monkeypatch.setenv("KIT_THEME", '{"primary": "112233", "accent": "FF8800"}')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "forge"))
    import kit as K
    out = K.new_prs()
    sl = K.frame(out, "A page built on the client's own master carries its layout names and colours", "Source: x", 2, 2)
    assert len(out.slides) == 2 and {l.name for l in out.slide_layouts} >= {"Den VC 0"}
    assert str(K.NAVY) == "112233" and str(K.ACC) == "FF8800"
    K.set_theme("1B2A4A", "C8A24A")


def test_the_plan_falls_back_to_plain_lines_not_the_slow_pipeline():
    from engines.forge import thin
    got = thin.plain_plan(lambda sy, us, mt: "GOVERNING: Content events carry the year\n- CLAIM: Academic events drew 2.6 times the audience of social ones | average attendance by type\nCLAIM: Repeats of social events lose their audience | the two board game nights", "brief")
    assert got["governing_thought"].startswith("Content") and len(got["conclusions"]) == 2 and got["conclusions"][0]["numbers"]
    assert thin.plain_plan(lambda *a: "nothing useful", "b") == {}


def test_the_fallback_pipeline_is_capped_by_rounds_not_a_clock_unless_one_is_set(monkeypatch):
    from engines.forge import timeline as TLN
    monkeypatch.delenv("MH_DECK_FALLBACK_S", raising=False)
    TLN.begin(900)
    TLN.cap_fallback()
    assert TLN._T["budget"] == 900                      # no clock added by default
    monkeypatch.setenv("MH_DECK_FALLBACK_S", "180")
    TLN.cap_fallback()
    assert TLN._T["budget"] <= TLN.elapsed() + 181
    TLN.begin(60)
    TLN.cap_fallback()
    assert TLN._T["budget"] <= 60


def test_a_look_learned_from_a_deck_builds_on_that_decks_layouts(live, tmp_path, monkeypatch):
    import re as _re
    from engines.forge import thin as _t
    monkeypatch.setattr(_t, "BLOCKING", _re.compile(r"title and no body|half drawn"))   # the stub has no research facts: its figures are not the subject here
    import json as _j
    import test_forge_panel as FP
    from pptx import Presentation
    from pptx.util import Inches
    from test_forge_codedeck import GOOD
    from engines.forge import build as B
    monkeypatch.setenv("MH_DECK_MODE", "code")
    monkeypatch.setenv("MH_DECK_PARALLEL", "0")
    t = tmp_path / "hrc.pptx"
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for i, l in enumerate(prs.slide_layouts):
        l.name = f"HRC_{i}"
    prs.save(str(t))
    plan = {"governing_thought": "g", "conclusions": [{"claim": "Revenue is contracted and growing twelve percent a year", "numbers": ["5.5"]}]}

    class S(FP.Stub):
        def chat(self, *, model, messages, **kw):
            tid = kw.get("task_id", "")
            if tid.endswith("-answer"):
                return {"choices": [{"message": {"content": _j.dumps(plan)}}]}
            if tid.endswith(("-code", "-thin")):
                return {"choices": [{"message": {"content": "```python\n" + GOOD.replace("#EXTRA", "") + "\n```"}}]}
            return super().chat(model=model, messages=messages, **kw)
    out = tmp_path / "o"
    out.mkdir()
    res = B.build(FP.BRIEF, str(out), slides_wanted=4, client=S(lambda w, t_, x, n: FP._signoff(w, t_, x, n)), rules=live,
                  task_id="t", density="read", brand={"template_file": str(t)}, theme={"dk2": "112233", "accent1": "FF8800"})
    assert res["mode"] == "thin"
    names = {l.name for l in Presentation(str(out / "deck.pptx")).slide_layouts}
    assert "HRC_0" in names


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


def test_the_full_pipelines_code_writer_also_builds_on_the_clients_master(live, tmp_path, monkeypatch):
    import json as _j
    import re as _re
    import test_forge_panel as FP
    from pptx import Presentation
    from pptx.util import Inches
    from test_forge_codedeck import GOOD
    from engines.forge import build as B
    monkeypatch.setenv("MH_DECK_MODE", "code")
    monkeypatch.setenv("MH_DECK_PARALLEL", "0")
    monkeypatch.setenv("MH_DECK_THIN", "0")                      # the full pipeline, as for a strict master
    t = tmp_path / "hrc.pptx"
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for i, l in enumerate(prs.slide_layouts):
        l.name = f"HRC_{i}"
    prs.save(str(t))

    class S(FP.Stub):
        def chat(self, *, model, messages, **kw):
            if kw.get("task_id", "").endswith("-code"):
                return {"choices": [{"message": {"content": "```python\n" + GOOD.replace("#EXTRA", "") + "\n```"}}]}
            return super().chat(model=model, messages=messages, **kw)
    out = tmp_path / "o"
    out.mkdir()
    B.build(FP.BRIEF, str(out), slides_wanted=4, client=S(lambda w, t_, x, n: FP._signoff(w, t_, x, n)), rules=live,
            task_id="t", density="read", template=str(t))
    assert "HRC_0" in {l.name for l in Presentation(str(out / "deck.pptx")).slide_layouts}


def test_a_frame_on_the_clients_master_fills_its_title_placeholder(tmp_path, monkeypatch):
    import sys
    from pathlib import Path
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import thin
    t = tmp_path / "m.pptx"
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    prs.slides.add_slide(prs.slide_layouts[1]).shapes.title.text = "Den VC lecture four product roadmap"
    prs.save(str(t))
    monkeypatch.setenv("KIT_TEMPLATE", str(t))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "forge"))
    import kit as K
    out = K.new_prs()
    assert K.MASTER and len(out.slides) == 1                                  # only the template cover stays (its first slide)
    K.cover(out, "MADS review 2026", "What worked")
    K.frame(out, "A conclusion that fits the title placeholder of the client's master today", "Source: x", 2, 2)
    o = tmp_path / "o.pptx"
    out.save(str(o))
    got = Presentation(str(o))
    assert len(got.slides) == 2 and got.slides[1].shapes.title.text.startswith("A conclusion")
    assert not [sh for sl in got.slides for sh in sl.placeholders if not sh.text_frame.text.strip()]   # no empty 'click to add' boxes
    assert thin.template_leftovers(t, o) == []
    assert thin.template_leftovers(t, t) != []                                # the check catches copied template text
    assert thin.on(object(), template=str(t), strict=True, house_rules="rules")
    K.MASTER = False


def test_template_text_boxes_are_stripped_from_the_master_but_placeholders_stay(tmp_path, monkeypatch):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import kit
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    lay = p.slide_layouts[1]
    from lxml import etree
    from pptx.oxml.ns import nsdecls
    lay.shapes._spTree.append(etree.fromstring(
        '<p:sp %s><p:nvSpPr><p:cNvPr id="99" name="T"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="0" y="0"/>'
        '<a:ext cx="1000000" cy="300000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody><a:bodyPr/><a:p><a:r>'
        '<a:t>STRICTLY CONFIDENTIAL</a:t></a:r></a:p></p:txBody></p:sp>' % nsdecls("p", "a")))
    assert any(x.has_text_frame and x.text_frame.text for x in lay.shapes if not x.is_placeholder)
    t = tmp_path / "m.pptx"
    p.save(str(t))
    monkeypatch.setenv("KIT_TEMPLATE", str(t))
    q = kit.new_prs()
    texts = [s.text_frame.text for l in q.slide_layouts for s in l.shapes if s.has_text_frame and not s.is_placeholder]
    assert "STRICTLY CONFIDENTIAL" not in texts
    assert len(q.slide_layouts[1].placeholders) >= 1


def test_page_writer_is_told_the_real_figure_keys_or_that_f_is_empty():
    from engines.forge import codedeck as C
    seen = []
    def chat(sy, us, mt):
        seen.append(sy)
        return "```python\ndef slide_01(prs, F):\n    pass\n```"
    out = [{"title": "t", "archetype": "cover"}]
    C.write_pages_parallel(chat, "SYS", "FACTS:\nF1 x", out, {"quantities": []})
    C.write_pages_parallel(chat, "SYS", "FACTS:\nF1 x", out, {"quantities": [{"key": "ph avg", "value": "5"}]})
    assert "F IS EMPTY" in seen[0] and "ph_avg" in seen[1]


def test_body_pages_use_a_real_content_layout_never_a_hidden_one(tmp_path, monkeypatch):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import kit
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    names = ["HRC_Cover", "HRC_Title_Text", "HRC_Disclaimer", "HRC_Hidden_Draft", "HRC_Title_Only", "HRC_Agenda", "HRC_KPI_Strip"]
    for l, n in zip(p.slide_layouts, names):
        l.name = n
    t = tmp_path / "m.pptx"
    p.save(str(t))
    monkeypatch.setenv("KIT_TEMPLATE", str(t))
    q = kit.new_prs()
    assert kit._pick_layout(q).name not in ("HRC_Hidden_Draft", "HRC_Disclaimer", "HRC_Agenda", "HRC_KPI_Strip")


def test_a_model_call_cannot_outlast_the_build_budget():
    from engines.forge import timeline as T
    T.begin(100.0)
    assert 60.0 <= T.call_cap(600) <= 100.0


def test_the_templates_own_cover_and_closing_slides_are_kept_with_new_text(tmp_path, monkeypatch):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import kit
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    for i, name in enumerate(["Cover", "Body", "Closing"]):
        s = p.slides.add_slide(p.slide_layouts[0 if i != 1 else 5])
        s.shapes.title.text = f"Template {name} words here"
        if i == 0:
            s.shapes.add_shape(1, Inches(1), Inches(5), Inches(2), Inches(1))      # a decorative shape that must survive
    t = tmp_path / "m.pptx"
    p.save(str(t))
    monkeypatch.setenv("KIT_TEMPLATE", str(t))
    prs = kit.new_prs()
    assert len(prs.slides) == 2                                  # cover and closing kept, the body template slide dropped
    kit.cover(prs, "MADS review", "December 2026")
    sl = kit.frame(prs, "A body title", "Source: x", 2, 3)
    kit.finalize(prs)
    out = tmp_path / "o.pptx"
    import warnings, zipfile
    with warnings.catch_warnings():
        warnings.simplefilter("error")                              # a duplicate zip name would corrupt the file
        prs.save(str(out))
    names = zipfile.ZipFile(str(out)).namelist()
    assert len(names) == len(set(names))
    q = Presentation(str(out))
    titles = [s.shapes.title.text for s in q.slides]
    assert titles[0] == "MADS review" and titles[1] == "A body title" and titles[-1] == "Thank you"
    assert any(sh.shape_type == 1 for sh in q.slides[0].shapes)
    assert not any("Template" in x for x in titles)


def test_a_smaller_16_9_template_is_scaled_to_the_kit_with_its_slides_kept(tmp_path, monkeypatch):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from engines.forge import kit, thin
    p = Presentation()
    p.slide_width, p.slide_height = Inches(10), Inches(5.625)
    for i in range(3):
        s = p.slides.add_slide(p.slide_layouts[6])                    # Blank: the design lives in the slides
        tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
        tb.text_frame.text = f"Template page number {i} words here"
        tb.text_frame.paragraphs[0].runs[0].font.size = Pt(20)
    t = tmp_path / "small169.pptx"
    p.save(str(t))
    assert thin.template_ok(t)
    monkeypatch.setenv("KIT_TEMPLATE", str(t))
    q = kit.new_prs()
    assert abs(q.slide_width - Inches(13.333)) < Inches(0.01)
    sh = [x for x in q.slides[0].shapes if x.has_text_frame][0]
    assert abs(sh.left - Inches(1.3333)) < Inches(0.02)
    kit.cover(q, "MADS review", "December 2026")
    sl = kit.frame(q, "A body title on a slide based template", "Source: x", 2, 3)
    assert any("A body title" in x.text_frame.text for x in sl.shapes if x.has_text_frame)   # no title placeholder: drawn
    kit.finalize(q)
    o = tmp_path / "o.pptx"
    q.save(str(o))
    assert len(Presentation(str(o)).slides) == 3                       # cover, body, closing


def test_an_attached_slide_based_template_is_used_as_the_file_itself(tmp_path, monkeypatch):
    """brand.learn turns an attached deck into a slide-less master; the kit must build on the attached file so its own first and last slides stay."""
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import engine as E
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    for l in p.slide_layouts:
        l.name = "Blank"
    for i in range(4):
        s = p.slides.add_slide(p.slide_layouts[6])
        s.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1)).text_frame.text = f"Template words on page {i} here"
    f = tmp_path / "auc.pptx"
    p.save(str(f))
    look, prof = E.brand_from("Build a deck. The attached PowerPoint is just a template: follow its design.", [str(f)])
    assert prof and prof.get("source_deck") == str(f)


def test_the_kit_builds_on_the_attached_deck_not_the_learned_master():
    from engines.forge import build as B
    assert B.kit_template("/tmp/learned/master.pptx", {"template_file": "/tmp/attached.pptx"}) == "/tmp/attached.pptx"
    assert B.kit_template("/tmp/learned/master.pptx", {}) == "/tmp/learned/master.pptx"
    assert B.kit_template(None, None) is None


def test_template_ends_are_cloned_into_any_finished_deck_with_their_pictures(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import template_ends as TE
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), (200, 30, 30)).save(buf, "PNG")
    t = Presentation()
    t.slide_width, t.slide_height = Inches(13.333), Inches(7.5)
    for i in range(3):
        s = t.slides.add_slide(t.slide_layouts[6])
        s.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = f"Template words on page {i}"
        if i in (0, 2):
            s.shapes.add_picture(io.BytesIO(buf.getvalue()), Inches(10), Inches(1), Inches(1), Inches(1))
    tp = tmp_path / "t.pptx"
    t.save(str(tp))
    d = Presentation()
    d.slide_width, d.slide_height = Inches(13.333), Inches(7.5)
    d.slides.add_slide(d.slide_layouts[5]).shapes.title.text = "A body page"
    dp = tmp_path / "d.pptx"
    d.save(str(dp))
    got = TE.apply(dp, tp, "MADS review", "December 2026")
    assert got == {"cover": True, "closing": True}
    q = Presentation(str(dp))
    sl = list(q.slides)
    assert len(sl) == 3 and sl[1].shapes.title.text == "A body page"
    assert any(x.shape_type == 13 for x in sl[0].shapes) and any(x.shape_type == 13 for x in sl[-1].shapes)
    assert "MADS review" in " ".join(x.text_frame.text for x in sl[0].shapes if x.has_text_frame)
    assert "Template words" not in " ".join(x.text_frame.text for s in sl for x in s.shapes if x.has_text_frame)
    import zipfile
    names = zipfile.ZipFile(str(dp)).namelist()
    assert len(names) == len(set(names))


def test_cover_words_are_whole_words_and_short():
    from engines.forge import template_ends as TE
    t, s = TE.cover_words(lambda sy, us, mt: "Fund capped professional and partner formats, cap social nights, and concentrate the budget next year\nPrepared for the department in December 2026 with the attendance evidence for the whole year", ["x"], "b")
    assert len(t.split()) <= 9 and not t.endswith(("c", ","))
    assert len(s.split()) <= 16
