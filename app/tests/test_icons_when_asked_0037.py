"""Icons and the user's words (auto_icons.wanted). 0.0.37 made icons opt-in; 0.0.41 turns them on by default, drawn
as filled badges ("McKinsey style slides with icons"). The user's own words still turn them off ("no icons",
"without icons"): then every layout numbers its units and a writer-given icon is dropped. MH_AUTO_ICONS forces either
way; MH_ICONS_WHEN_UNKNOWN=0 turns them off when no user words are known."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engines.forge import auto_icons as AI  # noqa: E402
from engines.forge import units as UN  # noqa: E402

PROCESS = [{"title": "Supplier terms", "text": "Extend payment terms by 15 days", "icon": "handshake"},
           {"title": "Spring buying", "text": "Trim seasonal orders by $12M"},
           {"title": "Capex", "text": "Defer $6M of projects"},
           {"title": "Track weekly", "text": "Treasury reports every Monday"}]
FIGURES = [{"value": "$4.2M", "label": "Revenue growth", "icon": "trending-up"},
           {"value": "40", "label": "Hours saved per week", "icon": "clock"},
           {"value": "3,200", "label": "Patients served", "icon": "users"}]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("MH_LIBRARY_PICK", "0")
    monkeypatch.delenv("MH_AUTO_ICONS", raising=False)
    monkeypatch.delenv("MH_ICONS_WHEN_UNKNOWN", raising=False)
    yield
    UN.set_user_words("")


def _deck(tmp_path):
    from engines.forge.render import render
    slides = [{"archetype": "grid", "layout": "full", "title": "Four levers release cash",
               "parts": [{"type": "process", "steps": PROCESS}]},
              {"archetype": "grid", "layout": "full", "title": "Three results from the first year",
               "parts": [{"type": "stats", "items": FIGURES}]}]
    out = tmp_path / "d.pptx"
    r = render(slides, str(out), fix_labels=False)
    assert not r.get("errors"), r.get("errors")
    from pptx import Presentation
    n = 0
    for sl in Presentation(str(out)).slides:
        for sh in sl.shapes:
            d = sh._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr").get("descr")
            n += bool(d and d.startswith("icon:"))
    return n


@pytest.mark.parametrize("words,want", [
    ("Build a sell-side deck on Edita from my DCF", True),   # 0.0.41: on by default
    ("Make the deck, with icons on the steps", True),
    ("Use icons please", True),
    ("Redo it with no icons", False),
    ("Build it without icons", False),
    ("", True),                                           # nothing known: the house default, icons on
])
def test_wanted_follows_the_users_words(words, want):
    UN.set_user_words(words)
    assert AI.wanted() is want


def test_unknown_words_can_default_off(monkeypatch):
    UN.set_user_words("")
    monkeypatch.setenv("MH_ICONS_WHEN_UNKNOWN", "0")
    assert not AI.wanted()


def test_env_forces(monkeypatch):
    UN.set_user_words("Build the deck")
    monkeypatch.setenv("MH_AUTO_ICONS", "1")
    assert AI.wanted()
    UN.set_user_words("with icons")
    monkeypatch.setenv("MH_AUTO_ICONS", "0")
    assert not AI.wanted()


def test_strip_drops_writer_icons_only_when_not_wanted():
    s = [{"parts": [{"type": "stats", "items": FIGURES}, {"type": "badges", "style": "icon"}]}]
    UN.set_user_words("Build the deck, no icons")
    out = AI.strip(s)
    assert all("icon" not in it for it in out[0]["parts"][0]["items"])
    assert "style" not in out[0]["parts"][1]
    assert FIGURES[0]["icon"] == "trending-up"           # the input is left as it was
    UN.set_user_words("with icons")
    assert AI.strip(s) is s


def test_deck_that_says_no_icons_has_none(tmp_path):
    UN.set_user_words("Build a sell-side initiation deck on Edita from my DCF workbook, no icons")
    assert _deck(tmp_path) == 0


def test_deck_without_ask_has_icons_by_default(tmp_path):
    UN.set_user_words("Build a sell-side initiation deck on Edita from my DCF workbook")
    assert _deck(tmp_path) > 0


def test_deck_with_ask_has_icons(tmp_path):
    UN.set_user_words("Build the deck with icons")
    assert _deck(tmp_path) > 0


def test_an_agenda_draws_no_icons_when_told_not_to(tmp_path):
    """The agenda fell back to one icon per row whatever the user said (live Edita deck, slide 3)."""
    from pptx import Presentation
    from engines.forge.render import render
    secs = [("Revenue growth", "Sales rose 9% a year"), ("Customers", "Who buys and why"),
            ("Cost savings", "Where $40M comes from"), ("Hiring plan", "Twelve new managers"),
            ("Valuation", "What the shares are worth")]
    ag = {"archetype": "agenda", "title": "The plan answers five questions",
          "sections": [{"no": str(i + 1), "title": t, "detail": d} for i, (t, d) in enumerate(secs)]}
    UN.set_user_words("Build a McKinsey style deck on Edita from my DCF without icons")
    out = tmp_path / "a.pptx"
    render([ag], str(out), fix_labels=False)
    names = [sh.name for sl in Presentation(str(out)).slides for sh in sl.shapes]
    assert not [n for n in names if "Icon" in n]
    assert [n for n in names if n.startswith("ov_AgendaNo")]
