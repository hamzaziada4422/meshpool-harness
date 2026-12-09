"""A requested company template/look is never dropped silently (shared engine layer)."""
from engines.forge import engine as E


def test_a_broken_look_is_said_in_the_reply(monkeypatch):
    from engines.forge import brand as B
    monkeypatch.setattr(B, "for_request", lambda task: (_ for _ in ()).throw(ValueError("bad profile")))
    look, prof = E.brand_from("a deck in the Den VC style", [])
    assert prof is None
    note = E.look_notice(look, None, False)
    assert "NOT used" in note and "ValueError" in note


def test_a_template_that_did_not_reach_the_file_is_said(tmp_path):
    from pptx import Presentation
    t = tmp_path / "t.pptx"
    prs = Presentation()
    for i, l in enumerate(prs.slide_layouts):
        l.name = f"Den VC {i}"
    prs.save(str(t))
    o = tmp_path / "o.pptx"
    Presentation().save(str(o))
    E.LOOK_PROBLEM["why"] = None
    assert "NOT used" in E.look_notice({"template": str(t)}, str(o), True)
    assert E.look_notice({"template": str(t)}, str(t), True) == ""
    assert E.look_notice({}, str(o), False) == ""


def test_an_attached_deck_called_a_template_is_followed():
    t = ("The attached PowerPoint is just a template: follow its design (colours, fonts, layouts, title style, page furniture), "
         "but none of its content. It has nothing to do with the association or its topic.")
    assert E.asks_for_look(t, ["/x/template.pptx"])
    assert not E.asks_for_look(t, [])                                   # no deck attached: nothing to follow
    assert not E.asks_for_look("Summarise the attached deck in five bullets", ["/x/a.pptx"])
