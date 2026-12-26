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


def _sheet(*kinds) -> dict:
    """The job sheet of the chat: which office files were asked for stands there, read by a model, and no longer in a word list here."""
    from engines.review import job
    return {**job._new(), "from": "model", "files": [{"id": f"f{i}", "kind": k, "what": k, "state": "asked"} for i, k in enumerate(kinds, 1)]}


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
    found = {p.relative_to(tmp_path).as_posix() for p in TD.strays(tmp_path, before, [FERRARI, _sheet("deck")])}
    assert found == set(work)
    folder, moved = TD.put_away(tmp_path, TD.strays(tmp_path, before, [FERRARI, _sheet("deck")]), stamp="t1")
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


def test_the_sheet_says_which_office_files_were_asked_for_and_without_it_none_is_moved(tmp_path):
    assert ".xlsx" in TD.asked(["Build a DCF for Autodesk", _sheet("workbook")])[0]
    assert ".xlsx" not in TD.asked(["make an LBO deck for Acme", _sheet("deck")])[0]
    assert not TD.asked(["make a deck about Model.xlsx"], existing=["Model.xlsx"])[0]
    before = TD.snapshot(tmp_path)
    deck, book, dump = (_touch(tmp_path, n) for n in ("Acme.pptx", "Acme model.xlsx", "rows.csv"))
    assert TD.strays(tmp_path, before, ["make a deck and a PDF of it", {}]) == []
    assert TD.strays(tmp_path, before, ["make a deck", _sheet("deck")]) == [book, dump] and deck.is_file()
    assert TD.strays(tmp_path, before, ["make a deck", _sheet("deck"), "another chat", {}]) == []            # one of two chats at work here is not known


class _Chat(types.SimpleNamespace):
    """A stand-in chat that can be referred to weakly, as the real one can."""


def _agent(tmp_path, said, profile="work"):
    ws = types.SimpleNamespace(turn_files=set(), turn_new=set(), root=tmp_path)
    ws._scratch = lambda env: env | {"TMPDIR": str(tmp_path / "scratch")}
    a = _Chat(profile=profile, root=tmp_path, ws=ws, _user_said=list(said), _asked_text=said[-1],
                              _OFFICE_KIND=K.Agent._OFFICE_KIND, events=[])
    a.emit = a.events.append
    return a


def _call(name, **args):
    return {"function": {"name": name, "arguments": json.dumps(args)}}


def test_a_workbook_changed_while_a_deck_was_asked_is_said_and_never_refused(tmp_path, monkeypatch):
    """It used to be refused on the words of the request, also when the person had asked for both in other words."""
    call = _call("mcp__meshpool-office__edit_office_file", path="Pirelli and Ferrari Model.xlsx", operations=[])

    def run(a, out="Saved Pirelli and Ferrari Model.xlsx"):
        a._guarded_tool_inner = lambda c, g, cut=False: out
        return K.Agent._guarded_tool(a, call, {})

    def real(said, profile="work"):
        a = K.Agent(str(tmp_path), profile=profile, emit=lambda e: None)
        a._user_said, a._asked_text = list(said), said[-1]
        return a
    monkeypatch.setattr(TD, "_sheet_of", lambda chat: _sheet("deck"))
    out = run(real([FERRARI]))
    assert out.startswith("Saved") and "Not run" not in out and "The user asked for a deck; this changed Pirelli and Ferrari Model.xlsx" in out
    assert "The user asked for" not in run(real([FERRARI]), "ERROR: the file is open in Excel")      # nothing changed
    monkeypatch.setattr(TD, "_sheet_of", lambda chat: _sheet("deck", "workbook"))
    assert run(real([FERRARI, "fix the broken formulas in the workbook first"])) == "Saved Pirelli and Ferrari Model.xlsx"
    monkeypatch.setattr(TD, "_sheet_of", lambda chat: {})                   # nobody has read the request: nothing is said about it
    assert run(real([FERRARI])) == "Saved Pirelli and Ferrari Model.xlsx"
    monkeypatch.setattr(TD, "_sheet_of", lambda chat: _sheet("deck"))
    assert run(real([FERRARI], profile="code")) == "Saved Pirelli and Ferrari Model.xlsx"


def test_turn_end_puts_away_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(TD, "_sheet_of", lambda chat: _sheet("deck"))
    a = _agent(tmp_path, [FERRARI])
    TD.begin(a, TD.snapshot(tmp_path), 0.0)
    _touch(tmp_path, "Deck.pptx")
    p = _touch(tmp_path, "sweep5_sweep.xlsx")
    a.ws.turn_files = {str(p)}
    K.Agent._tidy_outputs(a)
    assert not p.exists() and (tmp_path / "Deck.pptx").is_file()
    assert a.ws.turn_files == set()
    assert a.events and "sweep5_sweep.xlsx" in a.events[0]["text"]


def test_chats_at_work_in_one_folder_never_move_each_others_files(tmp_path):
    """Six chats in one project (testkit/all_tools.py): the chat that ended first moved away what another had just made,
    so its next step said "is not a file". A finished workbook went the same way when the first chat made a deck."""
    deck, model = _agent(tmp_path, ["make a PowerPoint deck"]), _agent(tmp_path, ["build an Excel workbook"])
    for a in (deck, model):
        a._in_turn = True
        TD.begin(a, TD.snapshot(tmp_path), 0.0)
    made = [_touch(tmp_path, n) for n in ("Deck.pptx", "Model.xlsx", "style.json")]
    deck._in_turn = False
    K.Agent._tidy_outputs(deck)
    assert all(p.is_file() for p in made)                            # the other chat is still at work with them
    model._in_turn = False
    K.Agent._tidy_outputs(model)
    assert made[0].is_file() and made[1].is_file() and not made[2].exists()      # both got theirs, the scratch is put away
    assert not TD._TOGETHER


def test_a_chat_in_a_folder_inside_another_keeps_its_files(tmp_path):
    (tmp_path / "sub").mkdir()
    outer, inner = _agent(tmp_path, ["make a PowerPoint deck"]), _agent(tmp_path / "sub", ["build an Excel workbook"])
    for a in (outer, inner):
        a._in_turn = True
        TD.begin(a, TD.snapshot(a.root), 0.0)
    _touch(tmp_path, "Deck.pptx")
    model = _touch(tmp_path, "sub/Model.xlsx")
    outer._in_turn = False
    K.Agent._tidy_outputs(outer)
    assert model.is_file()


def test_a_deck_built_for_another_chat_stays_when_it_arrives_during_this_turn(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    from meshpool_harness.agent import office_jobs as OJ
    root = tmp_path / "work"
    root.mkdir()
    a = _agent(root, ["write a memo in Word"])
    TD.begin(a, TD.snapshot(root), 0.0)
    memo, deck = _touch(root, "Memo.docx"), _touch(root, "Sales.pptx")
    rec = OJ.scratch_root("other-chat") / "job1" / "job.json"
    rec.parent.mkdir(parents=True)
    rec.write_text(json.dumps({"scope": "other-chat", "delivered": [str(deck)]}))
    K.Agent._tidy_outputs(a)
    assert memo.is_file() and deck.is_file()


@pytest.mark.parametrize("msg,kind,end", [("اعمل عرض تقديمي عن شركة أديداس من عشر شرائح", "deck", ".pptx"), ("ابني نموذج مالي في إكسل", "workbook", ".xlsx"), ("Prepare a memo on Adidas", "document", ".docx")])
def test_the_kinds_come_from_a_reading_in_any_language(tmp_path, monkeypatch, msg, kind, end):
    """The Arabic words for a deck and a workbook stood in a list here. The reader of the request knows them now."""
    from engines.review import job
    from test_job_sheet import file, says
    ask = says({"files": [file(kind, kind, msg)]})
    monkeypatch.setattr(job, "model", lambda: ask)
    root = tmp_path / "proj"
    root.mkdir()
    before = TD.snapshot(root)
    job.begin(tmp_path / "chat", [msg], root, ask)
    made, dump = _touch(root, "Adidas" + end), _touch(root, "rows.csv")
    job.news(tmp_path / "chat")
    s = job.wait_for(tmp_path / "chat", 5)
    assert end in TD.asked([msg, s])[0] and made not in TD.strays(root, before, [msg, s])
    assert (dump in TD.strays(root, before, [msg, s])) is (kind != "workbook")


def test_an_arabic_request_names_its_kind_too():
    assert ".pdf" in TD.asked(["احفظه بي دي إف"])[0]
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
    got = TD.strays(tmp_path, before, ["Make an Excel workbook from sales.csv with a chart of monthly revenue.", _sheet("workbook")])
    assert book not in got and all(p in got for p in pngs)
    png_ask = TD.strays(tmp_path, before, ["Make a PNG chart of revenue from sales.csv"])
    assert pngs[1] not in png_ask and book not in png_ask         # asked as a picture: the picture stays, and no office file goes that nobody has read about
