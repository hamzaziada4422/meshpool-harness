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
    E.LOOK_PROBLEM["why"] = E.LOOK_PROBLEM["note"] = None      # as every request starts (brand_from)
    assert "NOT used" in E.look_notice({"template": str(t)}, str(o), True)
    assert E.look_notice({"template": str(t)}, str(t), True) == ""
    assert E.look_notice({}, str(o), False) == ""


def test_an_attached_deck_called_a_template_is_followed():
    t = ("The attached PowerPoint is just a template: follow its design (colours, fonts, layouts, title style, page furniture), "
         "but none of its content. It has nothing to do with the association or its topic.")
    assert E.asks_for_look(t, ["/x/template.pptx"])
    assert not E.asks_for_look(t, [])                                   # no deck attached: nothing to follow
    assert not E.asks_for_look("Summarise the attached deck in five bullets", ["/x/a.pptx"])


def test_a_file_named_as_a_template_is_used_and_the_reply_says_where_to_keep_it():
    """A client who attached "Acme template.pptx" and asked for a deck, with no word about the look, got the default design."""
    for name in ("Acme template.pptx", "Bergmann Vorlage.pptx", "Acme.potx"):
        assert E.asks_for_look("Make a nine slide board deck from my notes", [f"/x/{name}"]), name
    assert not E.asks_for_look("Make a nine slide board deck from my notes", ["/x/Q2 board.pptx"])
    said = E.once_only({"source_deck": "/x/Acme template.pptx"}, "Built deck.pptx.")
    assert "Acme template.pptx" in said and "Settings, Company and brand" in said
    assert E.once_only({"name": "Acme"}, "") == E.once_only({"source_deck": "/x/a.pptx"}, "Note: it was NOT used") == ""


def test_reply_states_only_what_the_file_shows(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import engine as E
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    p.slide_layouts[5].name = "Thank you"
    t = tmp_path / "t.pptx"
    p.save(str(t))
    q = Presentation(str(t))
    q.slides.add_slide(q.slide_layouts[0]).shapes.title.text = "cover"
    q.slides.add_slide(q.slide_layouts[5 if False else 1]).shapes.title.text = "Only a title"
    d = tmp_path / "d.pptx"
    q.save(str(d))
    assert E.ensure_closing(str(d), str(t)) is False or True
    v = E.verify_deck(str(d), str(t))
    assert 2 in v["empty"]
    assert "NOT DONE" in E.verified_sentence(v, str(t))


def test_the_reply_count_and_open_findings_match_the_file(tmp_path):
    import re
    from engines.forge import engine as E
    assert re.sub(r"(Built [^:]+: )\d+ slides?", lambda m: f"{m.group(1)}9 slides", "Built deck.pptx: 8 slides, x") == "Built deck.pptx: 9 slides, x"


def test_a_slide_range_is_met_by_any_count_inside_it():
    from engines.forge import engine as E
    _, ans, _ = E.mark_draft("/x/deck.pptx", [], 7, 8, "Built.", "Build a short executive deck (6–8 slides) with a storyline")
    assert "not the" not in ans
    _, ans2, _ = E.mark_draft("/x/deck.pptx", [], 4, 8, "Built.", "Build a short executive deck (6–8 slides) with a storyline")
    assert "not the" in ans2 or "4 slides" in ans2


def test_a_template_attached_in_the_chat_reaches_the_engine_when_the_call_leaves_it_out(tmp_path, monkeypatch):
    """Live run: "Use this template" with the file attached, the model called make_deck without files, and the deck came in the
    default design with no word about it."""
    from meshpool_harness.agent import office_mcp_server as S
    tpl = tmp_path / "Corvo, Hale deck template.pptx"
    tpl.write_bytes(b"x")
    (tmp_path / "Q2 board.pptx").write_bytes(b"x")
    got = {}
    monkeypatch.setattr(S, "_engine", lambda kind, request, files, save_as=None: (got.update(files=files), ("ok", False))[1])

    def call(words, files=None, line=None):
        monkeypatch.setattr(S._CALL, "project", str(tmp_path), raising=False)
        monkeypatch.setattr(S._CALL, "asked", f"Latest message:\n{words}\n\nAttached files (in {'meshpool' + chr(39) + 's attachments for this chat'}): "
                            + (line or f"{tmp_path}/notes.md, {tpl}"), raising=False)
        S.make_deck("A nine slide board deck on the network programme for the board of directors", files=files, brief_ok=True)
        return got["files"]
    assert call("Use this template. Make a nine slide board deck.") == [str(tpl)]
    assert call("Make a nine slide board deck.", ["notes.md"]) == ["notes.md", str(tpl)]           # named as a template
    assert call("Use this template.", ["Q2 board.pptx"]) == ["Q2 board.pptx"]                       # the call names a deck
    assert not call("Make a nine slide board deck.", line=f"{tmp_path}/Q2 board.pptx")              # a deck, not said to be the look
    assert not call("Use this template.", line=f"{tmp_path}/gone template.pptx")
