"""Being right, whichever model runs (item CORRECT). About 60 replies that are wrong in a way a program can see, and
about 60 that are right. A wrong one must be put right by the model before the person sees it, or carry a plain line
about it; a right one must reach the person word for word, with no extra round. The cases are in correctness_cases.py."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from correctness_cases import RIGHT, WRONG  # noqa: E402
from correctness_play import play  # noqa: E402

# a wrong reply the model will not correct: one of each kind is enough
STUBBORN = ["number-digits-swapped-csv", "total-under-the-table", "currency-swapped", "date-wrong-weekday",
            "source-page-says-another-number", "quote-invented", "done-last-step-failed", "part-read-summary",
            "stale-text-file", "formula-asked-value-typed"]


def _added(final, draft):
    return final.replace(draft, "")


@pytest.mark.parametrize("name", WRONG)
def test_a_wrong_reply_is_put_right_before_the_person_sees_it(name, tmp_path, monkeypatch):
    case = WRONG[name]
    draft = case["turns"][-1][-1]
    r = play(case, tmp_path, monkeypatch)
    assert not r.errors, r.errors
    told = "\n".join(r.notes) + "\n" + (_added(r.final, draft) if draft in r.final else "")
    assert r.final.strip() != draft.strip(), f"the person got the wrong reply as it was: {r.final!r}"
    assert any(w.lower() in told.lower() for w in case["says"]), f"caught, but not for what is wrong: {told!r}"


@pytest.mark.parametrize("name", STUBBORN)
def test_a_wrong_reply_the_model_keeps_gets_a_plain_note_beside_it(name, tmp_path, monkeypatch):
    """The line stood under the reply and in it, so it went along when a person copied her text for compliance, three times, and wrong. It is
    meshpool's own note now."""
    case = WRONG[name]
    draft = case["turns"][-1][-1]
    r = play(case, tmp_path, monkeypatch, stubborn=True)
    assert not r.errors, r.errors
    notes = " ".join(e["text"] for e in r.events if e.get("about_reply"))
    assert any(w.lower() in notes.lower() for w in case["says"]), f"nothing tells the person: {notes!r}"
    assert "check" not in _added(r.final, draft).lower()
    assert "[meshpool]" not in r.final
    assert r.extra <= 3, f"{r.extra} extra rounds"             # told once or twice, then delivered with the line


@pytest.mark.parametrize("name", ["done-file-never-made", "done-empty-file", "done-one-of-three-missing",
                                  "number-digits-swapped-csv"])
def test_the_wrong_draft_is_folded_away_when_it_is_sent_back(name, tmp_path, monkeypatch):
    """The page takes a first answer away on a "reply_superseded" event of the kind "again" (agent/sendback.py). Without it "Done. I saved it as
    sales.xlsx" stays on the screen above "I have not made the Excel file yet"."""
    r = play(WRONG[name], tmp_path, monkeypatch)
    assert r.extra >= 1 and r.folded, f"the draft stays on the screen (extra rounds: {r.extra})"


@pytest.mark.parametrize("name", RIGHT)
def test_a_right_reply_is_not_delayed_or_changed(name, tmp_path, monkeypatch):
    case = RIGHT[name]
    r = play(case, tmp_path, monkeypatch)
    assert not r.errors, r.errors
    assert "does not match their own file" not in r.asked, "the model is told to drop the number the person gave"
    assert r.extra == 0, f"sent back: {r.notes}"
    assert r.final == case["turns"][-1][-1], f"changed: {r.final!r}"
