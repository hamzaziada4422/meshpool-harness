"""Working files leave the user's folder, results stay (agent/tidy.py, agent/worksteps.py). The Ferrari / Pirelli deck chat (Dec 2026)
asked for one PowerPoint and left about 70 working files in the folder: scripts, JSON batches, a CSV per sheet and
three working copies of the workbook."""
import json
import types
from pathlib import Path

import pytest

from meshpool_harness.agent import claims as CL
from meshpool_harness.agent import core as K
from meshpool_harness.agent import tidy as TD
from meshpool_harness.agent import worksteps as WS

pytestmark = pytest.mark.fast

FERRARI = ("Make a sell-side or M&A presentation (PowerPoint) about this model: whether Ferrari should acquire Pirelli "
           "or not and if there are other alternative options. Use CI capital colors")


def _touch(root: Path, rel: str, data: bytes = b"x") -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def _ran(*scripts, reply="The deck is ready: Deck.pptx.", extra=(), names=()):
    """What the turn did: ran these scripts, then ended on this reply."""
    return WS.Steps(reply, [f"python3 {s}" for s in scripts] + list(extra), list(names))


def _moved(root, before, texts, steps):
    return {p.relative_to(root).as_posix() for p in TD.strays(root, before, texts, 0.0, steps)}


def test_a_deck_request_keeps_the_deck_and_puts_the_working_files_away(tmp_path):
    given = _touch(tmp_path, "Pirelli and Ferrari Model.xlsx", b"user's own")
    notes = _touch(tmp_path, "old notes.txt")                       # there before the turn: never touched
    before = TD.snapshot(tmp_path)
    scripts = [f"diag_{i}.py" for i in range(5)] + ["dump.py", "build_deck.py"]
    for s in scripts:
        _touch(tmp_path, s, b"print(1)")
    _touch(tmp_path, "dump.py", b"out = f'_given/csv/{sheet}.csv'\nsave('ops0.json', 'names_map.txt', '_given/model.xlsx')\n")
    _touch(tmp_path, "build_deck.py", b"save('Ferrari Pirelli M&A.pptx')")
    work = [*scripts, "never_ran.py", "ops0.json", "names_map.txt", "_given/model.xlsx", "_given/csv/Cover.csv",
            "_given/csv/Summary.csv", "sweep5_sweep.xlsx"]
    for w in work:
        if w not in scripts:
            _touch(tmp_path, w)
    deck = _touch(tmp_path, "Ferrari Pirelli M&A.pptx")
    steps = _ran(*scripts, "sweep.py sweep5_sweep.xlsx", reply="The deck is Ferrari Pirelli M&A.pptx.")
    _touch(tmp_path, "sweep.py")
    work.append("sweep.py")
    assert _moved(tmp_path, before, [FERRARI], steps) == set(work)
    folder, moved = TD.put_away(tmp_path, TD.strays(tmp_path, before, [FERRARI], 0.0, steps), stamp="t1")
    assert len(moved) == len(work) and folder == tmp_path / ".meshpool" / "work" / "t1"
    assert (folder / "_given" / "csv" / "Cover.csv").is_file()
    assert not (tmp_path / "_given").exists()                        # the folders the move emptied are gone
    assert deck.is_file() and given.read_bytes() == b"user's own" and notes.is_file()
    assert "moved to .meshpool" in TD.note(tmp_path, folder, moved).replace("\\", "/")


def test_nothing_moves_on_words_alone(tmp_path):
    """The old rule moved every kind of file the request had no word for. Without a step that says so, nothing goes."""
    before = TD.snapshot(tmp_path)
    for n in ("Deck.pptx", "Deck.pdf", "app.js", "sales.csv", "probe.py", "bundle.zip", "old photo.png", "a.json"):
        _touch(tmp_path, n)
    for steps in (None, WS.Steps("Done."), WS.Steps("The deck is ready: Deck.pptx.")):
        assert _moved(tmp_path, before, [FERRARI], steps) == set()


def test_files_the_user_asked_for_stay(tmp_path):
    before = TD.snapshot(tmp_path)
    for n in ("LOGS.md", "Deck.pptx", "sales.csv", "probe.py"):
        _touch(tmp_path, n)
    texts = [FERRARI, "And give me the logs once it's done, in Markdown", "save the data as sales.csv"]
    assert _moved(tmp_path, before, texts, _ran("probe.py")) == {"probe.py"}
    assert _moved(tmp_path, before, texts + ["and keep the python script"], _ran("probe.py")) == set()


def test_a_helper_that_made_nothing_stays_when_the_reply_names_no_result(tmp_path):
    before = TD.snapshot(tmp_path)
    for n in ("Summary.docx", "table.csv", "chart.png", "run.py", "batch.json", "build.log"):
        _touch(tmp_path, n, b"save('Summary.docx')")
    ask = ["look at these numbers and tell me what stands out"]
    assert _moved(tmp_path, before, ask, _ran("run.py", reply="Three things stand out.")) == set()
    assert _moved(tmp_path, before, ask, _ran("run.py", reply="It is all in Summary.docx.")) == {"run.py"}


@pytest.mark.parametrize("reply", ["Run rename.py from a terminal.", "Saved `rename.py` and Guide.docx", "Use *rename\\_it.py*"])
def test_a_script_the_reply_names_stays(tmp_path, reply):
    before = TD.snapshot(tmp_path)
    name = "rename_it.py" if "_it" in reply else "rename.py"
    _touch(tmp_path, name, b"Guide.docx")
    _touch(tmp_path, "Guide.docx")
    assert _moved(tmp_path, before, ["help me rename my photos"], _ran(name, reply=reply)) == set()


@pytest.mark.parametrize("cmd", ["python -m py_compile tool.py", "node --check tool.js", "bash -n tool.sh", "cat tool.py",
                                 "python3 -c 'import ast; ast.parse(open(\"tool.py\").read())'", "pytest tool.py"])
def test_a_script_that_was_only_checked_is_no_helper(tmp_path, cmd):
    before = TD.snapshot(tmp_path)
    name = next(w for w in ("tool.py", "tool.js", "tool.sh") if w in cmd)
    _touch(tmp_path, name, b"Report.docx")
    _touch(tmp_path, "Report.docx")
    assert _moved(tmp_path, before, ["x"], WS.Steps("It is in Report.docx.", [cmd])) == set()


@pytest.mark.parametrize("cmd", ["python3 tool.py", "python3 -u './tool.py' a", "cd x && python tool.py > log.txt", "./tool.py",
                                 "TMP=1 /usr/bin/python3.12 /w/tool.py", "uv run tool.py", "py tool.py; ls",
                                 "cat > tool.py <<'EOF'\nReport.docx\nEOF\npython3 tool.py"])
def test_every_way_to_run_a_helper_counts(tmp_path, cmd):
    before = TD.snapshot(tmp_path)
    _touch(tmp_path, "tool.py", b"Report.docx")
    _touch(tmp_path, "Report.docx")
    assert _moved(tmp_path, before, ["write the report"], WS.Steps("Done.", [cmd])) == {"tool.py"}


def test_a_websites_own_server_stays_when_it_was_tried_out(tmp_path):
    before = TD.snapshot(tmp_path)
    _touch(tmp_path, "server.js", b"serve('index.html')")
    _touch(tmp_path, "index.html", b"<form action=/send>")
    steps = WS.Steps("Your page is ready: open index.html.", ["node server.js &"], ["index.html", "server.js"])
    assert _moved(tmp_path, before, ["a page with a contact form"], steps) == set()


def test_a_file_a_kept_one_uses_and_part_of_a_new_folder_stay(tmp_path):
    before = TD.snapshot(tmp_path)
    _touch(tmp_path, "make_report.py", b"Report.docx")
    _touch(tmp_path, "Report.docx")
    readme = _touch(tmp_path, "README.md", b"Run make_report.py every Monday.")
    ask = ["write the report"]
    assert _moved(tmp_path, before, ask, _ran("make_report.py", reply="Done.")) == set()
    readme.write_text("Hello")
    assert _moved(tmp_path, before, ask, _ran("make_report.py", reply="Done.")) == {"make_report.py"}
    _touch(tmp_path, "kit/make.py", b"Report.docx")
    _touch(tmp_path, "kit/notes.txt")
    assert _moved(tmp_path, before, ask, _ran("kit/make.py", reply="Done.")) == set()


def test_what_a_helper_wrote_or_imports(tmp_path):
    """A script that builds a small app writes its app.js: the script goes, the app stays. A module it imports goes."""
    before = TD.snapshot(tmp_path)
    _touch(tmp_path, "make_app.py", b"import brand_colours\nwrite('app.js'); write('popup.html')")
    for n in ("brand_colours.py", "app.js", "popup.html"):
        _touch(tmp_path, n)
    assert _moved(tmp_path, before, ["a web page for my shop"], _ran("make_app.py", reply="Done.")) == {"make_app.py", "brand_colours.py"}


def test_one_file_for_each_region_from_one_script_stays(tmp_path):
    before = TD.snapshot(tmp_path)
    _touch(tmp_path, "split.py", b"save(f'{region}.csv')")
    _touch(tmp_path, "deck.py", b"save('Totals.pptx')")
    files = {_touch(tmp_path, f"{r}.csv").name for r in ("north", "south", "east", "west")} | {_touch(tmp_path, "Totals.pptx").name}
    got = _moved(tmp_path, before, ["Split this by region and make a deck of the totals"],
                 _ran("split.py", "deck.py", reply="Totals.pptx has the totals; each region has its own file."))
    assert got == {"split.py", "deck.py"} and not got & files


def test_a_turn_that_unpacked_thousands_of_files_moves_none(tmp_path, monkeypatch):
    monkeypatch.setattr(WS, "TOO_MANY", 3)
    before = TD.snapshot(tmp_path)
    for n in ("a.py", "Deck.pptx", "b.txt", "c.txt"):
        _touch(tmp_path, n, b"Deck.pptx")
    assert _moved(tmp_path, before, ["x"], _ran("a.py", reply="Done.")) == set()


def test_before_a_reply_nothing_moves(tmp_path):
    """The turn was stopped: "continue" goes on from these files."""
    before = TD.snapshot(tmp_path)
    _touch(tmp_path, "build.py", b"Deck.pptx")
    _touch(tmp_path, "Deck.pptx")
    assert _moved(tmp_path, before, [FERRARI], _ran("build.py", reply="")) == set()


def test_a_turn_in_a_folder_too_big_to_list_moves_nothing(tmp_path):
    assert TD.strays(tmp_path, None, [FERRARI]) == []


def test_a_workbook_request_keeps_the_workbook_and_a_deal_deck_does_not_ask_for_one():
    assert ".xlsx" in TD.asked(["Build a DCF for Autodesk"])[0]
    assert ".xlsx" in TD.asked(["fix the model and make a deck"])[0]
    assert ".xlsx" not in TD.asked(["make an LBO deck for Acme"])[0]
    assert ".xlsx" not in TD.asked([FERRARI])[0]
    # an attachment named in the message is the input, not a request for a workbook
    assert ".xlsx" not in TD.asked(["make a deck about Model.xlsx"], existing=["Model.xlsx"])[0]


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


def test_the_agent_refuses_to_repair_the_workbook_when_a_deck_was_asked(tmp_path):
    a = _agent(tmp_path, [FERRARI])
    why = K.Agent._scope_guard(a, "edit_office_file", _call("mcp__meshpool-office__edit_office_file",
                                                            path="Pirelli and Ferrari Model.xlsx", operations=[]))
    assert why.startswith("[meshpool] Not run") and "deck" in why
    a = _agent(tmp_path, [FERRARI, "fix the broken formulas in the workbook first"])
    assert K.Agent._scope_guard(a, "edit_office_file", _call("edit_office_file", path="Model.xlsx")) == ""
    a = _agent(tmp_path, [FERRARI], profile="code")
    assert K.Agent._scope_guard(a, "edit_office_file", _call("edit_office_file", path="Model.xlsx")) == ""


def test_a_helper_script_may_be_written_in_the_folder_and_the_tidy_knows_who_ran_it(tmp_path):
    """MH_HELPER_WRITE_GUARD refused such a write mid-turn (off by default; removed with the word lists it read)."""
    a = _agent(tmp_path, [FERRARI])
    TD.begin(a, TD.snapshot(tmp_path), 0.0)
    patch = "*** Begin Patch\n*** Add File: diag_names.py\n+print('Deck.pptx')\n*** End Patch"
    WS.note(a, _call("apply_patch", input=patch))
    WS.note(a, _call("shell", command=["bash", "-lc", "python3 diag_names.py"]))
    WS.note(a, _call("mcp__meshpool-office__make_document", path="Memo.docx", text="see\nother.csv"))
    WS.note(a, {"function": {"name": "shell", "arguments": "{not json"}})
    assert a._work_steps.commands == ["python3 diag_names.py"]
    assert a._work_steps.names == ["diag_names.py", "Memo.docx"]
    assert not hasattr(TD, "helper_refusal") and not hasattr(K.Agent, "_helper_write_guard")


def test_turn_end_puts_away_and_says_so(tmp_path):
    a = _agent(tmp_path, [FERRARI])
    TD.begin(a, TD.snapshot(tmp_path), 0.0)
    _touch(tmp_path, "Deck.pptx")
    p = _touch(tmp_path, "build_deck.py", b"save('Deck.pptx')")
    a.ws.turn_files = {str(p)}
    WS.note(a, _call("shell", command="python3 build_deck.py"))
    a._last_final = "Done."
    K.Agent._tidy_outputs(a)
    assert not p.exists() and (tmp_path / "Deck.pptx").is_file()
    assert a.ws.turn_files == set()
    assert a.events and "build_deck.py" in a.events[0]["text"]
    assert TD.put_away_since(tmp_path, 0.0) == {"build_deck.py"}


def test_chats_at_work_in_one_folder_never_move_each_others_files(tmp_path):
    """Six chats in one project (testkit/all_tools.py): the chat that ended first moved away what another had just made,
    so its next step said "is not a file". A finished workbook went the same way when the first chat made a deck."""
    deck, model = _agent(tmp_path, ["make a PowerPoint deck"]), _agent(tmp_path, ["build an Excel workbook"])
    for a in (deck, model):
        a._in_turn = True
        TD.begin(a, TD.snapshot(tmp_path), 0.0)
    made = [_touch(tmp_path, n) for n in ("Deck.pptx", "Model.xlsx")] + [_touch(tmp_path, "build.py", b"Deck.pptx")]
    WS.note(deck, _call("shell", command="python3 build.py"))
    deck._last_final = model._last_final = "Done."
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


def test_a_copy_is_not_put_away_for_its_name(tmp_path):
    """"Sort scores.xlsx by Score" left scores_backup.xlsx beside the sorted file (stress run, Dec 2026), and the rule
    made for it hid every document called before, old, copy or preview. A name says nothing: it stays."""
    _touch(tmp_path, "scores.xlsx", b"user's own")
    before = TD.snapshot(tmp_path)
    backup = _touch(tmp_path, "scores_backup.xlsx")
    sorted_ = _touch(tmp_path, "scores_sorted.xlsx")
    got = TD.strays(tmp_path, before, ["Sort scores.xlsx by Score from highest to lowest."], 0.0,
                    WS.Steps("Sorted: scores_sorted.xlsx.", ["cp scores.xlsx scores_backup.xlsx"]))
    assert backup not in got and sorted_ not in got


def test_preview_renders_of_a_workbook_chart_are_put_away(tmp_path):
    """Stress run, Dec 2026: "Make an Excel workbook from sales.csv with a chart" left preview-1.png and preview-2.png:
    pictures the agent made to look at its own work (agent/claims.py scratch_pictures). A chart, or a preview the person
    asked for, stays."""
    book = _touch(tmp_path, "sales.xlsx")
    pngs = [_touch(tmp_path, "preview-1.png"), _touch(tmp_path, "revenue_chart.png")]
    ask = "Make an Excel workbook from sales.csv with a chart of monthly revenue."
    assert CL.scratch_pictures(pngs, "Done.", [book], ask) == [pngs[0]]
    for a in ("Make a workbook and a preview of it for the client", "Make a workbook and a picture of each sheet",
              "اعمل ملف إكسل وصورة منه"):
        assert CL.scratch_pictures(pngs, "Done.", [book], a) == []


def test_versions_the_person_asked_for_stay_when_the_reply_names_one(tmp_path):
    made = [_touch(tmp_path, n) for n in ("Letter v1.docx", "Letter v2.docx")]
    reply = "Letter v2.docx is the warm one; the formal one is beside it."
    assert CL.stray_files(made, reply, tmp_path, "Write the letter twice, a formal v1 and a warm v2") == []
    assert CL.stray_files(made, reply, tmp_path, "Write the letter") == [made[0]]
