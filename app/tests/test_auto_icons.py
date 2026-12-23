"""Automatic icons (forge/auto_icons.py): a native list, step or figure layout of 3 to 6 units draws one icon per unit,
chosen from the unit's own words, and no step number beside it; a unit with no confident match leaves the whole layout
without icons; MH_AUTO_ICONS=0 gives the layouts as they were; one icon set per deck."""
import re
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engines.forge import auto_icons as AI  # noqa: E402

PROCESS = [{"title": "Supplier terms", "text": "Extend payment terms by 15 days"},
           {"title": "Spring buying", "text": "Trim seasonal orders by $12M"},
           {"title": "Capex", "text": "Defer $6M of projects"},
           {"title": "Track weekly", "text": "Treasury reports every Monday"}]
FIGURES = [{"value": "$4.2M", "label": "Revenue growth"}, {"value": "40", "label": "Hours saved per week"},
           {"value": "3,200", "label": "Patients served"}]
NEXT = [{"action": "Approve the budget", "detail": "Board sign-off on the $4M plan", "owner": "CFO"},
        {"action": "Hire the team", "detail": "Six engineers and a product lead", "owner": "COO"},
        {"action": "Launch the product", "detail": "First customers in March", "owner": "CEO"}]


@pytest.fixture(autouse=True)
def _native(monkeypatch):
    monkeypatch.setenv("MH_LIBRARY_PICK", "0")          # the native layouts, not a library template
    monkeypatch.delenv("MH_AUTO_ICONS", raising=False)
    monkeypatch.delenv("MH_ICON_NUMBERS", raising=False)


def _grid(part, title="Four levers release cash"):
    return {"archetype": "grid", "layout": "full", "title": title, "parts": [part]}


def _closing(steps=NEXT):
    return {"archetype": "closing", "title": "Approve the plan and start hiring", "steps": steps}


def _render(tmp_path, slides, name="d.pptx", **kw):
    from engines.forge.render import render
    out = tmp_path / name
    r = render(slides, str(out), fix_labels=False, **kw)
    assert not r.get("errors"), r.get("errors")
    return out


def _slides(path):
    from pptx import Presentation
    return list(Presentation(str(path)).slides)


def _descr(sh):
    return sh._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr").get("descr") or ""


def _icons(sl):
    return [sh for sh in sl.shapes if _descr(sh).startswith("icon:")]


def _slide_xml(path):
    z = zipfile.ZipFile(path)
    return {n: z.read(n) for n in sorted(z.namelist()) if re.match(r"ppt/slides/slide\d+\.xml$", n)}


def test_pick_is_one_distinct_icon_per_unit_or_none():
    keys = AI.pick([(None, st["title"], st["text"]) for st in PROCESS])
    assert keys and len(keys) == 4 and len(set(keys)) == 4
    assert AI.pick([(None, st["title"], st["text"]) for st in PROCESS[:2]]) is None          # under 3 units
    assert AI.pick([(None, st["title"], st["text"]) for st in PROCESS * 2]) is None          # over 6 units
    odd = PROCESS[:3] + [{"title": "Zorblat quux", "text": "Frobnicate the wibble"}]
    assert AI.pick([(None, st["title"], st["text"]) for st in odd]) is None                   # never a stand-in


def test_a_four_step_process_draws_an_icon_on_every_step(tmp_path):
    sl = _slides(_render(tmp_path, [_grid({"type": "process", "steps": PROCESS})]))[0]
    icons = _icons(sl)
    assert len(icons) == 4 and all(sh.name.startswith("ov_Icon_") for sh in icons)   # ov_Icon_<key>: the deck's
    assert len({sh.name for sh in icons}) == 4                                        # one-set pass redraws by it
    texts = [sh.text_frame.text.strip() for sh in sl.shapes if sh.has_text_frame and sh.name != "Firm"]   # page no.
    assert not any(re.fullmatch(r"0?\d", t) for t in texts)                  # no step number beside an icon
    steps = sorted((sh for sh in sl.shapes if re.match(r"ov_Step\d+_\d+$", sh.name)), key=lambda s_: s_.left)
    for ic, st in zip(sorted(icons, key=lambda s_: s_.left), steps):          # each icon over its own step,
        assert abs(ic.left - st.left) < 20000 and ic.top < st.top              # above its text
    assert len({(ic.width, ic.height) for ic in icons}) == 1                   # one size


def test_a_row_of_three_figures_draws_an_icon_per_figure(tmp_path):
    sl = _slides(_render(tmp_path, [_grid({"type": "stats", "items": FIGURES}, "Three figures show the gain")]))[0]
    icons = _icons(sl)
    assert len(icons) == 3
    assert len({(ic.width, ic.height) for ic in icons}) == 1


def test_next_steps_trade_their_numbers_for_icons(tmp_path, monkeypatch):
    sl = _slides(_render(tmp_path, [_closing()]))[0]
    assert len(_icons(sl)) == 3
    assert not [sh for sh in sl.shapes if sh.name.startswith("role_numeral_")]
    monkeypatch.setenv("MH_ICON_NUMBERS", "1")                               # numbers kept on request
    sl = _slides(_render(tmp_path, [_closing()], "n.pptx"))[0]
    assert [sh.text_frame.text for sh in sl.shapes if sh.name.startswith("role_numeral_")] == ["1", "2", "3"]
    assert not _icons(sl)


def test_a_layout_with_an_unmatchable_unit_gets_no_icons(tmp_path):
    steps = PROCESS[:3] + [{"title": "Zorblat quux", "text": "Frobnicate the wibble"}]
    nxt = NEXT[:2] + [{"action": "Zorblat quux", "detail": "Frobnicate the wibble", "owner": "CEO"}]
    deck = _slides(_render(tmp_path, [_grid({"type": "process", "steps": steps}), _closing(nxt)]))
    assert not _icons(deck[0]) and not _icons(deck[1])
    assert [sh.text_frame.text for sh in deck[1].shapes if sh.name.startswith("role_numeral_")] == ["1", "2", "3"]


def test_off_switch_gives_the_layouts_as_they_were(tmp_path, monkeypatch):
    slides = [_grid({"type": "process", "steps": PROCESS}),
              _grid({"type": "stats", "items": FIGURES}, "Three figures show the gain"), _closing()]
    monkeypatch.setenv("MH_AUTO_ICONS", "0")
    off = _render(tmp_path, [dict(s) for s in slides], "off.pptx")
    assert not any(_icons(sl) for sl in _slides(off))
    assert [sh.text_frame.text for sh in _slides(off)[2].shapes if sh.name.startswith("role_numeral_")] == \
        ["1", "2", "3"]
    monkeypatch.setenv("MH_AUTO_ICONS", "1")                                 # on, with no unit matched: the same
    monkeypatch.setattr(AI, "pick", lambda units: None)                      # file, shape for shape
    none = _render(tmp_path, [dict(s) for s in slides], "none.pptx")
    assert _slide_xml(off) == _slide_xml(none)


@pytest.mark.parametrize("icon_set", [None, "phosphor"])
def test_one_icon_set_per_deck(tmp_path, icon_set):
    slides = [_grid({"type": "process", "steps": PROCESS}),
              _grid({"type": "stats", "items": FIGURES}, "Three figures show the gain"), _closing()]
    kw = {"icon_set": icon_set} if icon_set else {}
    deck = _slides(_render(tmp_path, slides, **kw))
    sets = {_descr(sh).split(":")[1] for sl in deck for sh in _icons(sl)}
    assert sum(len(_icons(sl)) for sl in deck) == 10
    assert sets == {icon_set or "lucide"}


def test_agenda_sections_trade_their_numbers_for_icons(tmp_path):
    secs = [("Revenue growth", "Sales rose 9% a year"), ("Customers", "Who buys and why"),
            ("Cost savings", "Where $40M comes from"), ("Hiring plan", "Twelve new managers")]
    ag = {"archetype": "agenda", "title": "The plan answers five questions",
          "sections": [{"no": str(i + 1), "title": t, "detail": d} for i, (t, d) in enumerate(secs)]}
    sl = _slides(_render(tmp_path, [ag]))[0]
    assert len(_icons(sl)) == 4
    assert not [sh for sh in sl.shapes if sh.name.startswith("ov_AgendaNo")]


def test_five_next_steps_take_icons_under_the_raised_cap_and_the_cap_still_holds(tmp_path):
    """P9 caps a slide at 6 icons (rules.yaml; the user raised it from 4 on 14 Dec): five next steps that all match
    take an icon each in place of their numbers, and a slide already at the cap takes no more."""
    five = NEXT + [{"action": "Report results monthly", "detail": "To the board", "owner": "CFO"},
                   {"action": "Open two new stores", "detail": "Berlin and Hamburg", "owner": "COO"}]
    assert AI.pick([(None, st["action"], st["detail"]) for st in five])      # every step matches
    sl = _slides(_render(tmp_path, [_closing(five)]))[0]
    assert len(_icons(sl)) == 5
    assert AI._cap(None) == 6
    assert not AI.room(sl, {"archetype": "closing"}, 2)                     # 5 + 2 is over the cap


def test_icons_keep_their_meaning_when_the_deck_redraws_them_in_one_set(tmp_path):
    """A deck with library icons and bundled ones is redrawn in one set from each icon's shape name
    (ov_Icon_<key>): every next step keeps its own icon, never one drawn from a name like "Step1"."""
    from pptx import Presentation
    from pptx.enum.dml import MSO_THEME_COLOR as TC
    from engines.forge import render as R
    prs = Presentation(str(_render(tmp_path, [_closing()])))
    sl = prs.slides[0]
    lib = R.draw_icon(sl, "users", 9, 6.4, 0.3, TC.ACCENT_1, "people", "ov_Icon_users", icon_set="lucide")
    lib._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr").set(
        "descr", "icon:library:people")
    assert R._one_icon_family(prs) >= 1                           # one family now; which one depends on what it can show (0.0.52)
    steps = [sh for sh in sl.shapes if _descr(sh).startswith("icon:") and sh.name != "ov_Icon_users"]
    after = [_descr(sh).split(":") for sh in steps]
    assert len(after) == 3 and len({a[1] for a in after}) == 1 and after[0][1] != "library"
    assert len({a[2] for a in after}) == 3, after                 # three different drawings
    assert sorted(sh.name[len("ov_Icon_"):] for sh in steps) == sorted(
        k for k in AI.pick([(None, st["action"], st["detail"]) for st in NEXT]))


def test_an_automatic_icon_never_brings_a_second_set_into_the_deck(monkeypatch):
    from engines.forge import compose
    monkeypatch.setattr(compose, "meaning_icon", lambda text, taken=(): "tabler:login" if "login" in text.lower()
                        else {"Approve the budget": "stamp", "Hire the team": "user-plus"}.get(text))
    units = [(None, "Approve the budget", ""), (None, "Hire the team", ""), (None, "Finish the login", "")]
    assert AI.pick(units) is None                                 # a Tabler icon in a Lucide deck: no icons
