"""Golden flows for file delivery: a reply may call a file made only if it is on disk, every file a turn made reaches
the chat as a card event, and Save to Downloads works or says why not (core/deliver.py)."""
import os
from pathlib import Path

import pytest

from tests.golden.harness import run_flow, transcript
from tests.golden.replay import Say, run, write_file
from meshpool_harness.core import deliver as DL

ASK = "Make me a budget workbook called Budget.xlsx."


def _files_events(out):
    return [e for e in out.s.events if e.get("type") == "files"]


def test_a_reply_that_claims_a_file_nobody_made_is_sent_back_then_corrected(proj, model):
    out = run_flow(proj, model(Say("Done. I created Budget.xlsx with all the figures.")), ASK)
    assert "no such file exists" in out.sent_to_model()                       # the model heard it, twice at most
    assert sum("no such file exists" in str(m) for m in out.requests[-1]["messages"]) == 2
    texts = " ".join(e.get("text", "") for e in out.s.events if e.get("type") == "assistant")
    assert "could not confirm that Budget.xlsx exists" in texts               # and the person is told plainly
    ev = _files_events(out)
    assert ev and "Budget.xlsx" in ev[-1]["missing"] and not ev[-1]["files"]


def test_a_file_that_was_made_arrives_as_a_card_event_before_the_turn_ends(proj, model):
    steps = [write_file("notes.txt", "revenue 10\ncost 4\n"), Say("Saved notes.txt with the figures.")]
    out = run_flow(proj, model(*steps), "Save notes.txt")
    ev = _files_events(out)
    assert ev, transcript(out)
    f = ev[-1]["files"]
    assert [x["path"] for x in f] == ["notes.txt"] and f[0]["inside"] and f[0]["size"] > 0
    assert not ev[-1]["missing"]
    types = [e["type"] for e in out.s.events]
    assert types.index("files") < len(types) - 1 - types[::-1].index("turn_end") + 1


def test_a_working_name_in_the_reply_is_not_sent_back_when_the_deck_is_there(proj, model):
    """0.0.47: the deck was made as water_cycle_mckinsey.pptx and the reply also said "deck.pptx". The model was told
    twice that no such file exists, and "I could not confirm that deck.pptx exists" was added under the deck."""
    make = "python3 -c \"import zipfile; zipfile.ZipFile('water_cycle_mckinsey.pptx', 'w').writestr('a.xml', '<a/>')\""
    out = run_flow(proj, model(run(make), Say("I built deck.pptx with five slides.")), "make a 5 slide deck on the water cycle")
    assert (proj / "water_cycle_mckinsey.pptx").exists(), transcript(out)
    assert "no such file exists" not in out.sent_to_model()
    assert "could not confirm that" not in " ".join(e.get("text", "") for e in out.s.events if e.get("type") == "assistant")
    ev = _files_events(out)
    assert [f["name"] for f in ev[-1]["files"]] == ["water_cycle_mckinsey.pptx"] and not ev[-1]["missing"], ev


def test_a_workbook_that_is_not_a_real_workbook_is_never_celebrated(proj, model):
    steps = [write_file("Budget.xlsx", "this is not a zip"), Say("Saved Budget.xlsx.")]
    out = run_flow(proj, model(*steps), ASK)
    ev = _files_events(out)
    assert ev and not ev[-1]["files"]                                            # no card for it
    assert ev[-1]["broken"] or "Budget.xlsx" in ev[-1]["missing"]                # and the reply is called out


def test_a_broken_file_is_listed_with_its_reason(tmp_path):
    (tmp_path / "Budget.xlsx").write_text("this is not a zip")
    good, bad = DL.verified(["Budget.xlsx"], tmp_path)
    assert not good and "not a valid Office file" in bad[0]["why"]


def test_a_file_outside_the_folder_is_still_delivered(tmp_path):
    out = tmp_path / "elsewhere"
    out.mkdir()
    f = out / "Notes.txt"
    f.write_text("x")
    good, bad = DL.verified([str(f)], tmp_path / "proj")
    assert not bad and good[0]["inside"] is False and good[0]["abs"] == str(f.resolve())


def test_an_offer_to_make_a_file_is_not_a_claim():
    assert DL.claimed_files("I can create Budget.xlsx if you like.") == []
    assert DL.claimed_files("Want me to save it as plan.pdf?") == []
    assert DL.claimed_files("Open data.csv to see the input.") == []
    assert DL.claimed_files("I created `Budget Q3.xlsx` for you.") == ["Budget Q3.xlsx"]
    assert DL.claimed_files("Saved the deck to /tmp/x/deck.pptx.") == ["/tmp/x/deck.pptx"]


def test_check_file_rules(tmp_path):
    (tmp_path / "e.xlsx").write_bytes(b"")
    (tmp_path / "bad.pdf").write_bytes(b"hello")
    (tmp_path / "ok.pdf").write_bytes(b"%PDF-1.4 x")
    assert not DL.check_file(tmp_path / "nope.docx")["ok"]
    assert DL.check_file(tmp_path / "e.xlsx")["why"] == "it is empty"
    assert DL.check_file(tmp_path / "bad.pdf")["why"] == "it is not a valid PDF"
    assert DL.check_file(tmp_path / "ok.pdf")["ok"]


def test_save_to_downloads_copies_proves_and_never_overwrites(tmp_path):
    src = tmp_path / "Plan.pdf"
    src.write_bytes(b"%PDF-1.4 plan")
    d = tmp_path / "dl"
    a = DL.save_to_downloads(src, d)
    b = DL.save_to_downloads(src, d)
    assert Path(a["path"]).read_bytes() == src.read_bytes() and a["name"] == "Plan.pdf"
    assert b["name"] == "Plan (2).pdf"
    assert not list(d.glob(".meshpool-*"))


def test_save_to_downloads_says_why_when_macos_blocks_it(tmp_path, monkeypatch):
    src = tmp_path / "Plan.pdf"
    src.write_bytes(b"%PDF-1.4 plan")

    def deny(*a, **k):
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(DL.shutil, "copyfile", deny)
    monkeypatch.setattr(DL.sys, "platform", "darwin")          # elsewhere the sentence names no macOS setting
    with pytest.raises(DL.SaveError, match="Privacy & Security"):
        DL.save_to_downloads(src, tmp_path / "dl")


def test_save_to_downloads_refuses_a_file_that_is_gone(tmp_path):
    with pytest.raises(DL.SaveError, match="does not exist"):
        DL.save_to_downloads(tmp_path / "gone.xlsx", tmp_path / "dl")


def test_the_save_route_only_saves_files_inside_the_chat_folder_or_ones_a_turn_reported(tmp_path, monkeypatch):
    from meshpool_harness.ui import files_api as FA
    monkeypatch.setenv("MH_DOWNLOADS_DIR", str(tmp_path / "dl"))
    outside = tmp_path / "secret.pdf"
    outside.write_bytes(b"%PDF-1.4 s")
    with pytest.raises(ValueError, match="not one this chat made"):
        FA.save_downloads({"abs": str(outside)})
    DL.register([{"abs": str(outside.resolve())}])
    r = FA.save_downloads({"abs": str(outside)})
    assert Path(r["path"]).parent == tmp_path / "dl"
