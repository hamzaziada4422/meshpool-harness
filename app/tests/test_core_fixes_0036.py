"""0.0.36 final review: what kind of Word document a request asks for, and reading ahead only for financial work."""
from engines.review import doc_kinds as K


def test_the_deliverable_decides_not_the_first_kind_named():
    ask = "Summarize the attached Acme supply contract in a one-page memo for the CEO"
    assert K.classify(ask, "word", "Memo: Acme supplier risks") == "memo"
    assert K.classify(ask, "word", "") == "memo"


def test_a_letter_beside_an_nda_is_graded_as_a_letter():
    assert K.classify("Draft an NDA and a short cover letter", "word", "Dear Ms Lee, please find enclosed") == "letter"
    assert K.classify("Draft an NDA and a short cover letter", "word", "MUTUAL NON-DISCLOSURE AGREEMENT") == "contract"


def test_one_kind_named_still_wins_over_the_text():
    assert K.classify("write a staff memo on our leave policy", "word", "This agreement sets out the policy") == "memo"
    assert K.classify("", "word", "MEMORANDUM") == "memo"
    assert K.classify("", "word", "") == "document"


def test_a_contract_pdf_read_for_a_memo_does_not_read_the_folder_ahead(tmp_path, monkeypatch):
    from meshpool_harness import prewarm as PW
    from meshpool_harness.agent import office_mcp_server as S
    started = []
    monkeypatch.setattr(PW, "on", lambda: True)
    monkeypatch.setattr(PW, "start", lambda xs: started.append(xs))
    monkeypatch.setattr(PW, "candidates", lambda a, d: [tmp_path / "x.pdf"])
    monkeypatch.setattr(S._CALL, "asked", "Write a memo on the supplier terms in this agreement", raising=False)
    S._read_ahead_beside(tmp_path / "supply agreement.pdf")
    assert not started
    S._read_ahead_beside(tmp_path / "annual report 2023.pdf")
    assert started
    started.clear()
    S._read_ahead_beside(tmp_path / "supply agreement.pdf", financial=True)
    assert started


def test_a_page_lock_held_elsewhere_is_given_up_after_the_wait(tmp_path, monkeypatch):
    import fcntl
    import os
    import time
    import pytest
    if os.name == "nt":
        pytest.skip("posix flock")
    from meshpool_harness import scanread as SR
    cf = tmp_path / "page.json"
    held = open(str(cf) + ".lock", "a+b")
    fcntl.flock(held.fileno(), fcntl.LOCK_EX)
    monkeypatch.setattr(SR, "PAGE_LOCK_WAIT", 0.5)
    t = time.monotonic()
    with SR._page_lock(cf):
        pass
    assert 0.4 < time.monotonic() - t < 3
    held.close()
    with SR._page_lock(cf):                       # free now: taken at once
        pass


def test_a_second_logo_removed_on_its_own_is_saved(tmp_path):
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import merge as M
    logo = tmp_path / "logo.png"
    Image.new("RGB", (40, 20), (20, 60, 120)).save(logo)
    prs = Presentation()
    blank = prs.slide_layouts[6]
    for i in range(6):
        s = prs.slides.add_slide(blank)
        if i:
            s.shapes.add_picture(str(logo), Inches(0.3), Inches(0.2), Inches(1), Inches(0.5))
        if i == 5:                                  # the added slide: the logo where the deck has it, and a 2nd copy
            s.shapes.add_picture(str(logo), Inches(8.5), Inches(7.0), Inches(1), Inches(0.4))
    p = tmp_path / "d.pptx"
    prs.save(p)
    M.carry_chrome(str(p), [6])
    pics = [sh for sh in Presentation(p).slides[5].shapes if sh.shape_type == 13]
    assert len(pics) == 1


def test_a_theme_used_in_charts_tables_or_tints_is_the_brand():
    from collections import Counter
    from engines.forge.brand import stock_theme
    theme = {"accent1": "7A2E8C", "accent2": "2E8C6A", "accent3": "8C6A2E"}
    unused = Counter({"2251FF": 40, "051C2C": 90})
    assert stock_theme(theme, unused, slides=12) is True                         # the converter's theme: not the look
    assert stock_theme(theme, unused, Counter({"accent2": 3}), slides=12) is False   # a chart or table style uses it
    assert stock_theme(theme, Counter({"B68BC2": 20, "051C2C": 90}), slides=12) is False   # a tint of accent1
    assert stock_theme(theme, unused, slides=1) is False                         # one slide is too little to judge


def test_revising_a_built_deck_that_later_had_slides_added_never_drops_them(tmp_path):
    import json
    from pptx import Presentation
    from engines.forge import engine as E
    run = tmp_path / "run"
    run.mkdir()
    (run / "slides.json").write_text(json.dumps([{"title": "a"}, {"title": "b"}]))
    prs = Presentation()
    for _ in range(3):
        prs.slides.add_slide(prs.slide_layouts[6])
    deck = tmp_path / "d.pptx"
    prs.save(deck)
    assert E._slides_since_built(run, deck) == (2, 3)
    prs2 = Presentation()
    for _ in range(2):
        prs2.slides.add_slide(prs2.slide_layouts[6])
    prs2.save(deck)
    assert E._slides_since_built(run, deck) is None
