"""A revision keeps what the first request asked of the deck's chrome. 0.0.36 client run: "with the CI Capital logo
on the title slide" put the logo on the cover; revise_slides then rebuilt the cover without it, and on another cover
design, because the revision's own words did not name the logo."""
import json
import shutil
from pathlib import Path

from engines.forge import engine as E, units
from engines.forge.chrome import chrome_look


def _deck(p: Path):
    from pptx import Presentation
    prs = Presentation()
    for _ in range(3):
        prs.slides.add_slide(prs.slide_layouts[6])
    prs.save(str(p))


def test_the_first_request_s_logo_and_cover_survive_a_revision(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(units._LOCAL, "words", "", raising=False)       # no message of an earlier test in this thread
    run, work, proj = tmp_path / "run1", tmp_path / "jobs" / "run2", tmp_path / "proj"
    for d in (run, work, proj):
        d.mkdir(parents=True)
    for name in ("facts.json", "storyline.json"):
        (run / name).write_text("{}")
    (run / "slides.json").write_text(json.dumps([{"title": "Introducing CI Capital", "archetype": "cover"},
                                                 {"title": "Results"}, {"title": "Reach"}]))
    E._keep_chrome(run, chrome_look("Make a 3-slide deck with the CI Capital logo on the title slide.", None))
    deck = proj / "CI Capital Introduction.pptx"
    _deck(deck)
    monkeypatch.setattr(E, "source_run", lambda d, j: run)
    got = {}

    def fake_build(brief, workdir, n, **kw):
        got.update(kw)
        out = Path(workdir) / "deck.pptx"
        shutil.copy(deck, out)
        return {"pptx": str(out), "calls": 0, "rounds": 0, "rules": {}, "not_checked": [], "unresolved": {},
                "review": None, "panel": {"status": "off"}}
    monkeypatch.setattr("engines.forge.build.build", fake_build)
    E.revise_deck("Fix the cut-off sentence on slide 1.", str(deck), workdir=str(work), task_id="t")
    assert got["brand"]["client"] == "CI Capital"
    assert json.loads((work / E.CHROME_FILE).read_text())["client"] == "CI Capital"     # and the next revision too


def test_nothing_kept_reads_as_nothing(tmp_path):
    assert E._kept_chrome(tmp_path) == {}
    (tmp_path / E.CHROME_FILE).write_text("not json")
    assert E._kept_chrome(tmp_path) == {}
