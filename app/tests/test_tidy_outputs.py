"""Only the files the user asked for stay in their folder (agent/tidy.py). The Ferrari / Pirelli deck chat (Dec 2026)
asked for one PowerPoint and left about 70 working files in the folder: scripts, JSON batches, a CSV per sheet and
three working copies of the workbook."""
import json
import types
from pathlib import Path

import pytest

from meshpool_harness.agent import core as K
from meshpool_harness.agent import tidy as TD

pytestmark = pytest.mark.fast

FERRARI = ("Make a sell-side or M&A presentation (PowerPoint) about this model: whether Ferrari should acquire Pirelli "
           "or not and if there are other alternative options. Use CI capital colors")


def _touch(root: Path, rel: str, data: bytes = b"x") -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def test_a_deck_request_keeps_the_deck_and_puts_the_working_files_away(tmp_path):
    given = _touch(tmp_path, "Pirelli and Ferrari Model.xlsx", b"user's own")
    notes = _touch(tmp_path, "old notes.txt")                       # there before the turn: never touched
    before = TD.snapshot(tmp_path)
    work = ["diag_names.py", "fix_dcf.py", "ops0.json", "names_map.txt", "recalc.sh", "_given/model.xlsx",
            "_given/csv/Cover.csv", "_given/csv/Summary.csv", "sweep5_sweep.xlsx", "check.pdf"]
    for w in work:
        _touch(tmp_path, w)
    deck = _touch(tmp_path, "Ferrari Pirelli M&A.pptx")
    found = {p.relative_to(tmp_path).as_posix() for p in TD.strays(tmp_path, before, [FERRARI])}
    assert found == set(work)
    folder, moved = TD.put_away(tmp_path, TD.strays(tmp_path, before, [FERRARI]), stamp="t1")
    assert len(moved) == len(work) and folder == tmp_path / ".meshpool" / "work" / "t1"
    assert (folder / "_given" / "csv" / "Cover.csv").is_file()
    assert not (tmp_path / "_given").exists()                        # the folders the move emptied are gone
    assert deck.is_file() and given.read_bytes() == b"user's own" and notes.is_file()
    assert "moved to .meshpool" in TD.note(tmp_path, folder, moved).replace("\\", "/")


def test_files_the_user_asked_for_stay(tmp_path):
    before = TD.snapshot(tmp_path)
    logs = _touch(tmp_path, "LOGS.md")
    deck = _touch(tmp_path, "Deck.pptx")
    data = _touch(tmp_path, "sales.csv")
    stray = _touch(tmp_path, "probe.py")
    texts = [FERRARI, "And give me the logs once it's done, in Markdown", "save the data as sales.csv"]
    assert TD.strays(tmp_path, before, texts) == [stray]
    assert logs.is_file() and deck.is_file() and data.is_file()


def test_with_no_kind_asked_only_pure_helpers_move(tmp_path):
    before = TD.snapshot(tmp_path)
    keep = [_touch(tmp_path, n) for n in ("Summary.docx", "table.csv", "chart.png", "notes.md")]
    helpers = [_touch(tmp_path, n) for n in ("run.py", "batch.json", "build.log")]
    got = TD.strays(tmp_path, before, ["look at these numbers and tell me what stands out"])
    assert sorted(got) == sorted(helpers)
    assert all(p.is_file() for p in keep)


def test_a_turn_in_a_folder_too_big_to_list_moves_nothing(tmp_path):
    assert TD.strays(tmp_path, None, [FERRARI]) == []


def test_a_workbook_request_keeps_the_workbook_and_a_deal_deck_does_not_ask_for_one():
    assert ".xlsx" in TD.asked(["Build a DCF for Autodesk"])[0]
    assert ".xlsx" in TD.asked(["fix the model and make a deck"])[0]
    assert ".xlsx" not in TD.asked(["make an LBO deck for Acme"])[0]
    assert ".xlsx" not in TD.asked([FERRARI])[0]
    # an attachment named in the message is the input, not a request for a workbook
    assert ".xlsx" not in TD.asked(["make a deck about Model.xlsx"], existing=["Model.xlsx"])[0]


def test_a_helper_script_in_the_users_folder_is_refused_with_the_private_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_HELPER_WRITE_GUARD", "1")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    why = TD.helper_refusal("fix_dcf.py", tmp_path, [FERRARI], str(scratch), existed=False)
    assert why.startswith("[meshpool] Not run") and str(scratch / "fix_dcf.py") in why
    assert TD.helper_refusal(str(scratch / "fix_dcf.py"), tmp_path, [FERRARI], str(scratch), False) == ""
    assert TD.helper_refusal("fix_dcf.py", tmp_path, [FERRARI], str(scratch), existed=True) == ""
    assert TD.helper_refusal("clean.py", tmp_path, ["write a python script that cleans the CSV"], "", False) == ""
    assert TD.helper_refusal("Deck.pptx", tmp_path, [FERRARI], "", False) == ""
    monkeypatch.delenv("MH_HELPER_WRITE_GUARD")          # off by default: the turn-end tidy puts the script away
    assert TD.helper_refusal("fix_dcf.py", tmp_path, [FERRARI], str(scratch), existed=False) == ""


def _agent(tmp_path, said, profile="work"):
    ws = types.SimpleNamespace(turn_files=set(), turn_new=set(), root=tmp_path)
    ws._scratch = lambda env: env | {"TMPDIR": str(tmp_path / "scratch")}
    a = types.SimpleNamespace(profile=profile, root=tmp_path, ws=ws, _user_said=list(said), _asked_text=said[-1],
                              _OFFICE_KIND=K.Agent._OFFICE_KIND, events=[])
    a.emit = a.events.append
    return a


def _call(name, **args):
    return {"function": {"name": name, "arguments": json.dumps(args)}}


def test_the_agent_refuses_to_repair_the_workbook_when_a_deck_was_asked(tmp_path):
    a = _agent(tmp_path, [FERRARI])
    why = K.Agent._scope_guard(a, "edit_office_file", _call("mcp__meshpool-office__edit_office_file",
                                                            path="Pirelli and Ferrari Model.xlsx", operations=[]))
    assert why.startswith("[meshpool] Not run") and "deck" in why
    a = _agent(tmp_path, [FERRARI, "fix the broken formulas in the workbook first"])
    assert K.Agent._scope_guard(a, "edit_office_file", _call("edit_office_file", path="Model.xlsx")) == ""
    a = _agent(tmp_path, [FERRARI], profile="code")
    assert K.Agent._scope_guard(a, "edit_office_file", _call("edit_office_file", path="Model.xlsx")) == ""


def test_the_agent_refuses_an_add_file_patch_for_a_script_in_the_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_HELPER_WRITE_GUARD", "1")
    a = _agent(tmp_path, [FERRARI])
    patch = "*** Begin Patch\n*** Add File: diag_names.py\n+print(1)\n*** End Patch"
    why = K.Agent._helper_write_guard(a, "apply_patch", _call("apply_patch", input=patch))
    assert why.startswith("[meshpool] Not run") and "scratch" in why
    ok = f"*** Begin Patch\n*** Add File: {tmp_path / 'scratch' / 'diag.py'}\n+print(1)\n*** End Patch"
    assert K.Agent._helper_write_guard(a, "apply_patch", _call("apply_patch", input=ok)) == ""


def test_turn_end_puts_away_and_says_so(tmp_path):
    a = _agent(tmp_path, [FERRARI])
    a._tidy_before, a._tidy_t0 = TD.snapshot(tmp_path), 0.0
    _touch(tmp_path, "Deck.pptx")
    p = _touch(tmp_path, "sweep5_sweep.xlsx")
    a.ws.turn_files = {str(p)}
    K.Agent._tidy_outputs(a)
    assert not p.exists() and (tmp_path / "Deck.pptx").is_file()
    assert a.ws.turn_files == set()
    assert a.events and "sweep5_sweep.xlsx" in a.events[0]["text"]


def test_an_arabic_request_names_its_kind_too():
    assert ".pptx" in TD.asked(["اعمل عرض تقديمي عن شركة أديداس من عشر شرائح"])[0]
    assert ".xlsx" in TD.asked(["ابني نموذج مالي في إكسل"])[0]
    assert TD.asked(["حلل الملف وقل لي النتائج"])[0] == set()


def test_an_arabic_request_is_a_request_for_the_engines():
    from meshpool_harness.agent import office_jobs as OJ
    assert OJ.check_request("slides", "اعمل عرض تقديمي عن شركة أديداس من عشر شرائح") is None
    assert OJ.check_request("slides", "placeholder")


def test_a_decks_signed_sidecars_move_together_and_its_checks_still_find_them(tmp_path):
    """Stress run, Dec 2026: the Arabic deck's provenance JSON was put away and its .sig stayed in the user's folder."""
    from engines.forge import integrity as IG
    before = TD.snapshot(tmp_path)
    deck = _touch(tmp_path, "مستقبل الطاقة.pptx", b"deck bytes")
    side = _touch(tmp_path, "مستقبل الطاقة.provenance.json", json.dumps({"slides": []}).encode())
    assert IG.sign(side, deck)
    lone = _touch(tmp_path, "other.provenance.json.sig")           # no deliverable beside it: an ordinary stray
    moved = TD.hide_sidecars(tmp_path, before)
    assert {a.name for a, _ in moved} == {side.name, side.name + ".sig"}
    left = TD.snapshot(tmp_path)
    assert deck.name in left and side.name not in left and side.name + ".sig" not in left
    found = IG.sidecar_path(deck, "provenance")
    assert found is not None and ".meshpool" in found.parts and IG.trusted(found, deck)
    assert lone in TD.strays(tmp_path, before, ["make a deck"])     # .sig is working material when nothing owns it


def test_a_backup_copy_the_agent_kept_is_put_away_even_when_no_kind_was_named(tmp_path):
    """Stress run, Dec 2026: "Sort scores.xlsx by Score" left a corrupt scores_backup.xlsx beside the sorted file."""
    _touch(tmp_path, "scores.xlsx", b"user's own")
    before = TD.snapshot(tmp_path)
    backup = _touch(tmp_path, "scores_backup.xlsx")
    sorted_ = _touch(tmp_path, "scores_sorted.xlsx")
    got = TD.strays(tmp_path, before, ["Sort scores.xlsx by Score from highest to lowest."])
    assert backup in got and sorted_ not in got


def test_preview_renders_of_a_workbook_chart_are_put_away(tmp_path):
    """Stress run, Dec 2026: "Make an Excel workbook from sales.csv with a chart" left preview-1.png and preview-2.png."""
    _touch(tmp_path, "sales.csv")
    before = TD.snapshot(tmp_path)
    book = _touch(tmp_path, "sales.xlsx")
    pngs = [_touch(tmp_path, "preview-1.png"), _touch(tmp_path, "revenue_chart.png")]
    got = TD.strays(tmp_path, before, ["Make an Excel workbook from sales.csv with a chart of monthly revenue."])
    assert book not in got and all(p in got for p in pngs)
    png_ask = TD.strays(tmp_path, before, ["Make a PNG chart of revenue from sales.csv"])
    assert pngs[1] not in png_ask and book in png_ask             # asked as a picture: the picture stays
