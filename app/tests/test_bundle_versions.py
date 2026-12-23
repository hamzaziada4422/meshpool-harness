"""F2: a word that chooses between versions (final, new, latest) is never filler, and a zip never carries what is not the
chat's: hidden files and the person's own. The harness is that of test_bundle_chat.py."""
from __future__ import annotations

import os
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_bundle_chat import (A, _asked, _chat, _model_zip, _put, _zip, _zips, down, save)  # noqa: E402,F401

DF = {"Memo draft.md": "d", "Memo final.md": "f", "Plan draft.md": "pd", "Plan final.md": "pf"}
FINALS = {"Memo final.md", "Plan final.md"}
OFFER = {"Offer v1.md": "1", "Offer v2.md": "2", "Terms.md": "t"}
REPORT = {"Report old.md": "o", "Report new.md": "n", "Budget.csv": "b"}
CLIENT = {"Offer internal.md": "SECRET", "Offer client.md": "c", "Terms.md": "t"}
MIX = {"Sales memo.md": "m", "Offer letter.md": "l", "Budget 2026.csv": "1", "notes.md": "n"}
AR = {"المذكرة مسودة.md": "1", "المذكرة النهائية.md": "2", "الرواتب.md": "3"}
AB, C = {"a.md": "1", "b.md": "2"}, {"c.md": "3"}
SURE, OPEN = True, False


def _pick(steps, ask, now=None, theirs=None):
    from meshpool_harness.ui import bundle_api as BA
    root = Path("/chat")

    def reply(files):
        return {"n": 0, "at": (0, 1), "files": {n: BA._row(root / n, n, root) for n in files}, "dropped": set(), "zips": [], "attached": []}
    files, sure = BA._pick([reply(x) for x in steps], reply(now or {}), ask, root, dict.fromkeys(theirs or [], (0, 0)))
    return set(files), sure


# (the files of each reply, the message, the files a reply without a zip gets, are these certain). Certain is what makes a
# zip of the model's own go: only when the names of the files answer the word.
@pytest.mark.parametrize("steps,ask,want,sure", [
    ([DF], "zip the final memo and the final plan", FINALS, SURE), ([DF], "zip Memo final and Plan final", FINALS, SURE),
    ([DF], "zip the final versions", FINALS, SURE), ([DF], "zip just the final files please", FINALS, SURE),
    ([DF], "zip all the final versions", FINALS, SURE), ([DF], "send me the final versions in one zip", FINALS, SURE),
    ([DF], "make a zip of the final versions", FINALS, SURE), ([DF], "zip the final memo", {"Memo final.md"}, SURE),
    ([DF], "zip the final memo and plan", FINALS, OPEN), ([DF], "zip the finished versions", FINALS, SURE),
    ([DF], "zip the drafts", {"Memo draft.md", "Plan draft.md"}, SURE), ([DF], "zip the latest versions", set(), OPEN), ([DF], "zip the memo", set(), OPEN), ([DF], "zip these", set(DF), SURE),
    ([{**DF, "Terms.md": "t"}], "zip the final versions", FINALS, OPEN),
    ([REPORT], "zip the new report and the budget", {"Report new.md", "Budget.csv"}, SURE), ([REPORT], "zip the old report", {"Report old.md"}, SURE),
    ([REPORT, {"Report.md": "3"}], "zip the new report", {"Report.md"}, OPEN),
    ([{"New York report.md": "1"}, {"Report.md": "2"}], "zip the new report", {"Report.md"}, OPEN),
    ([OFFER], "zip the latest offer and the terms", {"Offer v2.md", "Terms.md"}, SURE), ([OFFER], "zip the new version", {"Offer v2.md"}, OPEN),
    ([OFFER], "zip Offer v1 and the terms", {"Offer v1.md", "Terms.md"}, SURE),
    ([CLIENT], "zip the latest version", set(), OPEN), ([CLIENT], "zip the final versions", set(), OPEN),
    ([AB, C], "zip the latest file", set(C), OPEN), ([AB, C], "zip the new files", set(C), OPEN), ([AB, C], "zip the file", set(C), OPEN),
    ([AB, C], "zip it", set(C), OPEN), ([AB, C], "zip these", {*AB, *C}, SURE), ([AB, C], "zip the files you just made", set(C), OPEN),
    ([AB, C], "zip the other files", set(), OPEN), ([AB], "zip the ones I made", set(), OPEN), ([AB], "zip the final versions", set(AB), OPEN),
    ([MIX], "zip one file only", set(), OPEN), ([MIX], "zip this document", set(), OPEN), ([MIX], "zip all the letters", {"Offer letter.md"}, SURE),
    ([MIX], "put everything in a new zip", set(MIX), SURE), ([MIX], "zip everything into one file", set(MIX), SURE),
    ([{"letters/a.md": "1", "other.md": "2"}], "zip the folder", set(), OPEN),
    ([{"Results.csv": "1", "Memo.md": "2"}], "zip the results", {"Results.csv", "Memo.md"}, OPEN),
    ([AR], "اضغط الملفات النهائية", {"المذكرة النهائية.md"}, OPEN), ([AR], "اضغط هذه المذكرة النهائية", {"المذكرة النهائية.md"}, SURE),
    ([AR], "اضغط هذه الملفات", set(AR), SURE), ([MIX], "اضغط الرسائل", {"Offer letter.md"}, SURE), ([MIX], "اضغط التقارير", set(), OPEN),
    ([AB, C], "اضغط الملفات الجديدة", set(C), OPEN)])
def test_which_version_is_meant(steps, ask, want, sure):
    assert _pick(steps, ask) == (want, sure)


def test_my_files_can_be_those_of_the_folder():
    assert _pick([AB], "zip my files", theirs=["cv.docx"]) == (set(AB), OPEN)
    assert _pick([AB], "zip my files") == (set(AB), SURE)


CLAIM = "They are in all.zip. The drafts are not in it."


@pytest.mark.parametrize("steps,ask,names", [
    ([DF], "zip the final memo and the final plan", FINALS), ([DF], "zip the latest versions", FINALS), ([DF], "zip only the final versions", FINALS),
    ([{"Memo draft.md": "d", "Plan draft.md": "pd"}, {"Memo final.md": "f", "Plan final.md": "pf"}], "zip the final memo and the final plan", FINALS),
    ([REPORT], "zip the new report and the budget", {"Report new.md", "Budget.csv"}), ([OFFER], "zip the new version", {"Offer v2.md"}),
    ([CLIENT], "zip the latest version", {"Offer client.md"}), ([AB, C], "zip the latest file", {"c.md"}), ([AB, C], "zip the file", {"a.md"}),
    ([MIX], "zip one file only", {"Sales memo.md"}), ([DF], "zip the memo", {"Memo final.md"}), ([AR], "اضغط الملفات النهائية", {"المذكرة النهائية.md"})])
def test_the_models_right_zip_is_never_made_again(A, down, steps, ask, names):  # noqa: F811
    s = _chat(A, [*[("write them", x, "Done.") for x in steps], (ask, _model_zip("all.zip", sorted(names)), CLAIM)])
    zips, ev = _zips(s)
    assert [set(_zip(z["abs"])) for z in zips] == [names] and ev["bundle"] == {"path": "all.zip", "count": len(names), "left_out": []}


@pytest.mark.parametrize("model", ["claims it", "too much", "half"])
def test_the_final_ones_arrive_whatever_the_model_does(A, down, model):  # noqa: F811
    made = {"too much": _model_zip("all.zip", list(DF)), "half": _model_zip("all.zip", ["Memo final.md"])}.get(model)
    s, zips, ev = _asked(A, "zip the final memo and the final plan", made, CLAIM, ("four", DF, "Done."))
    assert zips == [FINALS] and ev["bundle"]["count"] == 2 and _zips(s)[0][0]["name"] == "all.zip"


def test_no_zip_and_no_way_to_tell_is_said(A, down):  # noqa: F811
    s, zips, ev = _asked(A, "zip the latest version", None, "The zip is below.", ("three", CLIENT, "Done."))
    assert zips == [] and ev["bundle"]["why"] == "unclear" and "Do not make a zip" not in s.bodies[-1]


# ------------------------------------------------------------------------------------------ nothing of the person's own
OWN = {".env": "API_KEY=secret", "salaries.csv": "Sara,900", "sub/old.md": "old", ".ssh/id": "key"}
MADE = {"Annual memo.md": "memo", "Plan.md": "plan"}


def _whole_folder(name="all.zip", skip=()):
    def work(root):
        out = root.parent / "t.zip"
        with zipfile.ZipFile(out, "w") as z:
            for dp, _, fn in os.walk(root):
                for f in fn:
                    if f not in skip:
                        z.write(os.path.join(dp, f), os.path.relpath(os.path.join(dp, f), root))
        out.replace(root / name)
    return work


def _mine(A, tmp_path, ask, work, reply="Both files are in all.zip.", made=MADE, own=OWN):  # noqa: F811
    root = tmp_path / "Mine"
    root.mkdir()
    _put(root, own)
    s = _chat(A, [("write a memo and a plan", made, "Done."), (ask, work, reply)], folder=root)
    zips, ev = _zips(s)
    return s, [set(_zip(z["abs"])) for z in zips], ev


@pytest.mark.parametrize("ask", ["zip these", "send me everything", "zip the memo and the plan", "اضغط هذه الملفات"])
@pytest.mark.parametrize("reply", ["Both files are in all.zip.", "The zip is below."])
def test_the_whole_folder_is_no_answer_to_zip_these(A, save, down, tmp_path, ask, reply):  # noqa: F811
    s, zips, ev = _mine(A, tmp_path, ask, _whole_folder(), reply)
    assert zips == [set(MADE)] and ev["bundle"] == {"path": "all.zip", "count": 2, "left_out": []}
    st, r = save(chat=s.id)
    assert st == 200 and set(_zip(r["path"])) == set(MADE)


def test_a_zip_under_another_name_is_not_in_download_all(A, save, down, tmp_path):  # noqa: F811
    s, zips, ev = _mine(A, tmp_path, "zip these", _whole_folder(), "Both are in both.zip.")
    assert zips == [set(MADE)] and ev["bundle"]["path"] == "both.zip" and ev["bundle"]["replaced"] == ["all.zip"]
    assert set(_zip(save(chat=s.id)[1]["path"])) == set(MADE)


@pytest.mark.parametrize("ask", ["zip the latest versions", "zip these but not the salary notes", "zip the scribbles"])
def test_a_choice_that_is_the_models_holds_no_private_file(A, down, tmp_path, ask):  # noqa: F811
    s, zips, ev = _mine(A, tmp_path, ask, _whole_folder(), made=DF)
    assert zips == [set(DF)] and ev["bundle"]["count"] == 4
    assert {x["name"] for x in ev["bundle"]["left_out"]} == set(OWN) and {x["why"] for x in ev["bundle"]["left_out"]} == {"link"}


@pytest.mark.parametrize("ask,own,want", [
    ("zip the plan and my notes", {"notes.txt": "mine", ".env": "k"}, {"Plan.md", "notes.txt"}),
    ("zip Plan.md and salaries.csv", {"salaries.csv": "1", "x.txt": "2"}, {"Plan.md", "salaries.csv"}),
    ("zip the plan and the Q3 stuff", {"third quarter.csv": "1", "x.txt": "2"}, {"Plan.md", "third quarter.csv"}),
    ("zip my files", {"cv.md": "1"}, {"cv.md", *MADE})])
def test_a_file_of_their_own_that_they_asked_for_stays(A, down, tmp_path, ask, own, want):  # noqa: F811
    s, zips, ev = _mine(A, tmp_path, ask, _model_zip("all.zip", sorted(want)), own=own)
    assert zips == [want] and not ev["bundle"]["left_out"]


def test_a_zip_of_the_folder_itself_is_what_was_asked_for(A, down, tmp_path):  # noqa: F811
    s, zips, ev = _mine(A, tmp_path, "zip this folder", _whole_folder())
    assert zips == [{*OWN, *MADE}] and "bundle" not in ev


def test_a_readme_of_the_models_own_does_not_hide_a_leak(A, down, tmp_path):  # noqa: F811
    """What is in the zip and nowhere in the chat is not let through, wherever it came from."""
    _put(tmp_path, {"elsewhere/key.txt": "secret"})

    def work(root):
        with zipfile.ZipFile(root / "all.zip", "w") as z:
            for n in MADE:
                z.write(root / n, n)
            z.write(tmp_path / "elsewhere/key.txt", "key.txt")
    assert _mine(A, tmp_path, "zip these", work)[1] == [set(MADE)]


def test_an_earlier_zip_of_the_chat_is_not_called_a_strangers_file(A, down, tmp_path):  # noqa: F811
    root = tmp_path / "Mine"
    root.mkdir()
    _put(root, OWN)
    s = _chat(A, [("write them", DF, "Done."), ("zip these", {}, "The zip is below."), ("zip the latest versions", _whole_folder(), CLAIM)], folder=root)
    zips, ev = _zips(s)
    assert [set(_zip(z["abs"])) for z in zips] == [set(DF)] and {x["name"] for x in ev["bundle"]["left_out"]} == set(OWN)


def test_other_files_of_the_chat_may_be_with_these(A, down):  # noqa: F811
    s = _chat(A, [("one", AB, "Done."), ("two", {"c.md": "3", "d.md": "4"}, "Done."),
                  ("zip these", _model_zip("all.zip", ["a.md", "b.md", "c.md", "d.md"]), "All in all.zip.")])
    assert set(_zip(_zips(s)[0][0]["abs"])) == {"a.md", "b.md", "c.md", "d.md"}
