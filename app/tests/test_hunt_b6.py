"""Faults the standing hunt found, round 6: each test does what the person did."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import docx
import openpyxl
import pytest
from pptx import Presentation

from meshpool_harness import xl_values as XV
from meshpool_harness.agent import office_mcp_server as S

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def shared(tmp_path, monkeypatch):
    """The shared folder, and the call of one chat working in it."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "home" / "runs"))
    w = tmp_path / "Shared"
    w.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(w))
    chat("ines")
    yield w
    S._CALL.chat = S._CALL.project = S._CALL.asked = None


def chat(name: str) -> None:
    S._CALL.chat = name


def budget(w: Path, name: str = "Budget 2027.xlsx") -> Path:
    wb = openpyxl.Workbook()
    s = wb.active
    s.title = "Costs"
    s.append(["Item", "Jan", "Feb", "Mar", "Total"])
    for i, (n, *v) in enumerate([("Food", 4200, 4350, 4900), ("Staff", 6100, 6100, 6400), ("Van", 850, 850, 910), ("Rent", 1900, 1900, 1900)], 2):
        s.append([n, *v, f"=SUM(B{i}:D{i})"])
    wb.create_sheet("Guests").append(["Event", "Guests"])
    wb.save(w / name)
    return w / name


def colleague(f: Path, change=lambda wb: wb["Costs"].insert_rows(2)) -> None:
    wb = openpyxl.load_workbook(f)
    change(wb)
    wb.save(f)
    os.utime(f, ns=(f.stat().st_mtime_ns + 10**7,) * 2)


def rows(f: Path) -> dict:
    return {r[0]: list(r[1:4]) for r in openpyxl.load_workbook(f)["Costs"].values if r[0]}


RENT = [{"op": "set_range", "sheet": "Costs", "range": "B5:D5", "values": [[2000, 2000, 2000]]}]


# ---- an edit by address after somebody else has saved the file ----------------------------------------------------------------
@pytest.mark.parametrize("steps", [
    RENT,
    [{"op": "set_cell", "sheet": "Costs", "cell": "B5", "value": 2000}],
    [{"op": "rename_sheet", "sheet": "Guests", "name": "Events"}, {"op": "delete_rows", "sheet": "Costs", "row": 5}],
    [{"op": "add_row", "sheet": "Costs", "values": ["Half the rent", "=B5/2"]}],
])
def test_a_row_put_in_by_a_colleague_stops_an_edit_by_address(shared, steps):
    f = budget(shared)
    assert not S.read_document(str(f))[1]
    colleague(f)
    before = f.read_bytes()
    said, bad = S.edit_office_file(str(f), steps)
    assert bad and said.startswith("Did not change Budget 2027.xlsx") and "Read it again" in said
    assert f.read_bytes() == before
    S.read_document(str(f), sheet="Costs")
    assert not S.edit_office_file(str(f), steps)[1]                 # after a new read it works


def test_write_cells_goes_by_address_too(shared):
    f = budget(shared)
    S.read_document(str(f), range="Costs!A1:E5")
    colleague(f)
    said, bad = S.write_cells(str(f), "Costs", [{"ref": "B5", "value": 2000}])
    assert bad and "Read it again" in said and rows(f)["Van"] == [850, 850, 910]


def test_a_slide_put_in_by_a_colleague(shared):
    f, p = shared / "Plan.pptx", Presentation()
    for t in ("Plan 2027", "Costs", "Next steps"):
        p.slides.add_slide(p.slide_layouts[1]).shapes.title.text = t
    p.save(f)
    S.read_document(str(f))
    ids = p.slides._sldIdLst
    ids.insert(0, ids[2])                                           # the same slides in another order
    p.save(f)
    said, bad = S.edit_office_file(str(f), [{"op": "set_title", "slide": 2, "text": "Costs in euros"}])
    assert bad and "Read it again" in said
    assert not S.edit_office_file(str(f), [{"op": "replace_text", "find": "Costs", "replace": "Costs in euros"}])[1]
    said, bad = S.edit_office_file(str(f), [{"op": "set_title", "slide": 2, "text": "Money"}])
    assert bad and "Read it again" in said                           # replacing a word was no reading of it


def test_a_table_row_of_a_letter_but_not_a_replaced_word(shared):
    f, d = shared / "Offer.docx", docx.Document()
    t = d.add_table(2, 2)
    t.cell(0, 0).text, t.cell(1, 0).text = "Menu", "Drinks"
    d.add_paragraph("Kind regards, Ines")
    d.save(f)
    S.read_document(str(f))
    t.add_row().cells[0].text = "Flowers"
    d.save(f)
    step = {"op": "set_table_cell", "table": 1, "row": 2, "column": 2, "text": "40"}
    assert "Read it again" in S.edit_office_file(str(f), [step])[0]
    assert not S.edit_office_file(str(f), [{"op": "replace_text", "find": "Ines", "replace": "Ines and Paul"}])[1]


def test_what_meshpool_writes_itself_does_not_stop_the_next_edit(shared, monkeypatch):
    f = budget(shared)
    S.read_document(str(f))
    assert not S.edit_office_file(str(f), RENT)[1]
    assert not S.edit_office_file(str(f), [{"op": "insert_rows", "sheet": "Costs", "row": 2}])[1]
    monkeypatch.setattr(XV, "_DONE", {})                            # the app's own process fills the results at the turn's end
    monkeypatch.setattr(XV, "_compute", lambda *_a, **_k: {("Costs", "E3"): 13450, ("Costs", "E6"): 6000})
    XV.fill(f)
    os.utime(f, ns=(f.stat().st_mtime_ns + 10**7,) * 2)
    assert openpyxl.load_workbook(f, data_only=True)["Costs"]["E3"].value == 13450
    assert not S.edit_office_file(str(f), [{"op": "set_cell", "sheet": "Costs", "cell": "B6", "value": 2100}])[1]
    assert rows(f)["Rent"] == [2100, 2000, 2000]


def test_a_file_saved_again_with_the_same_words_or_never_read_is_edited(shared):
    f = budget(shared)
    colleague(f)
    assert not S.edit_office_file(str(f), RENT)[1]                   # never read: nothing is known, nothing is said
    f = budget(shared, "Other.xlsx")
    S.read_document(str(f))
    colleague(f, lambda wb: wb["Costs"].column_dimensions.__getitem__("A").__setattr__("width", 30))
    assert not S.edit_office_file(str(f), RENT)[1]
    colleague(f)
    chat("another")
    assert not S.edit_office_file(str(f), RENT)[1]                   # another chat that never read it


def test_undo_costs_one_read_and_nobody_is_blamed(shared):
    f = budget(shared)
    S.read_document(str(f))
    before = f.read_bytes()
    S.edit_office_file(str(f), RENT)
    f.write_bytes(before)                                            # Undo
    said, bad = S.edit_office_file(str(f), RENT)
    assert bad and not any(w in said.lower() for w in ("somebody", "someone", "colleague", "user"))
    S.read_document(str(f))
    assert not S.edit_office_file(str(f), RENT)[1] and rows(f)["Rent"] == [2000] * 3


def _rezipped(f: Path, change) -> None:
    import zipfile
    with zipfile.ZipFile(f) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    with zipfile.ZipFile(f, "w") as z:
        for n, data in parts.items():
            z.writestr(n, change(n, data.decode()).encode() if n.endswith(".xml") else data)
    os.utime(f, ns=(f.stat().st_mtime_ns + 10**7,) * 2)


def _as_another_program_saves(name: str, xml: str) -> str:
    """LibreOffice's attributes, Excel's one formula for a whole column, a paragraph in other pieces, other names for shapes."""
    if name == "xl/worksheets/sheet1.xml":
        xml = xml.replace("<f>SUM(B2:D2)</f>", '<f t="shared" ref="E2:E5" si="0">SUM(B2:D2)</f>')
        for i in (3, 4):
            xml = xml.replace(f"<f>SUM(B{i}:D{i})</f>", '<f t="shared" si="0"/>')
        return xml.replace("<f>", '<f aca="false">').replace("<v>1900</v>", "<v>1900.0</v>")
    if name == "word/document.xml":
        return xml.replace("Kind regards, Ines</w:t>", 'Kind </w:t></w:r><w:r><w:t xml:space="preserve">regards, Ines</w:t></w:r></w:p><w:p><w:r><w:t></w:t>')
    return xml.replace(' name="Title 1"', ' name="PlaceHolder 1"').replace("<a:t>Costs</a:t>", "<a:t>Co</a:t></a:r><a:r><a:t>sts</a:t>")


@pytest.mark.parametrize("saved", ["changed by hand", "LibreOffice"])
def test_a_plain_save_in_another_program_costs_nothing(shared, tmp_path, saved):
    import shutil
    if saved == "LibreOffice" and not shutil.which("soffice"):
        pytest.skip("LibreOffice isn't here")
    w, d, p = budget(shared), docx.Document(), Presentation()
    d.add_table(2, 2).cell(1, 0).text = "Drinks"
    d.add_paragraph("Kind regards, Ines")
    for t in ("Plan", "Costs"):
        p.slides.add_slide(p.slide_layouts[1]).shapes.title.text = t
    d.save(shared / "Offer.docx")
    p.save(shared / "Plan.pptx")
    steps = {w: {"op": "set_cell", "sheet": "Costs", "cell": "B5", "value": 2000}, shared / "Plan.pptx": {"op": "set_title", "slide": 2, "text": "Money"},
             shared / "Offer.docx": {"op": "set_table_cell", "table": 1, "row": 2, "column": 2, "text": "40"}}
    for f, step in steps.items():
        assert not S.read_document(str(f))[1]
        before = f.read_bytes()
        if saved == "LibreOffice":
            subprocess.run(["soffice", f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}", "--headless", "--convert-to", f.suffix[1:], "--outdir",
                            str(tmp_path), str(f)], capture_output=True, timeout=80, check=True)
            shutil.copy(tmp_path / f.name, f)
            os.utime(f, ns=(f.stat().st_mtime_ns + 10**7,) * 2)
        else:
            _rezipped(f, _as_another_program_saves)
        assert f.read_bytes() != before
        said, bad = S.edit_office_file(str(f), [step])
        assert not bad and said.startswith("Changed"), said


def test_a_changed_formula_a_moved_shared_one_and_a_new_picture_are_changes(shared):
    from meshpool_harness import seen_files as SF
    f = budget(shared)
    _rezipped(f, _as_another_program_saves)
    for change in (lambda n, x: x.replace('ref="E2:E5" si="0">SUM(B2:D2)', 'ref="E2:E5" si="0">SUM(B2:C2)'), lambda n, x: x.replace("<v>1900.0</v>", "<v>1900.5</v>", 1)):
        SF.note("ines", f)
        _rezipped(f, change)
        assert SF.changed("ines", f)
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    p.save(shared / "Plan.pptx")
    SF.note("ines", shared / "Plan.pptx")
    s.shapes.add_table(1, 1, 0, 0, 9, 9)
    p.save(shared / "Plan.pptx")
    assert SF.changed("ines", shared / "Plan.pptx")


def journal(shared: Path):
    from meshpool_harness import config as C
    from meshpool_harness.checkpoints import Checkpoints
    home = C.runs_dir() / "sessions" / "ines"
    home.mkdir(parents=True)
    cp = Checkpoints(shared, home / "checkpoints", mode="journal")
    cp.begin_turn("t", 0, 0)
    return cp


def test_a_reference_the_app_links_at_the_end_of_a_turn_does_not_stop_the_next_edit(shared, monkeypatch):
    from types import SimpleNamespace

    from meshpool_harness.ui.agent_api import Session
    monkeypatch.setenv("MH_CACHE_FORMULAS", "1")
    monkeypatch.setattr(XV, "fill", lambda *_a, **_k: 0)
    f, cp = budget(shared), journal(shared)

    def written(ref):
        with cp.tool("write_file", {"path": str(f)}):                # booked as written in this turn
            said, bad = S.edit_office_file(str(f), [{"op": "set_cell", "sheet": "Costs", "cell": ref, "value": "Costs!$B$5"}])
            assert not bad, said

    def finish():
        Session._finish_values(SimpleNamespace(cp=cp, emit=print))
    written("G2")
    finish()
    assert openpyxl.load_workbook(f)["Costs"]["G2"].value == "=Costs!$B$5"
    assert not S.edit_office_file(str(f), RENT)[1]
    written("G3")
    colleague(f)
    monkeypatch.setattr(cp, "left_so", lambda _p: True)              # saved between that look and the link
    finish()
    assert "Read it again" in S.edit_office_file(str(f), RENT)[0]
    cp.end_turn()


def test_what_is_saved_while_a_command_runs_that_does_not_name_the_file_is_not_the_chats(shared):
    f, cp = budget(shared), journal(shared)
    S.read_document(str(f))
    (shared / "all.py").write_text("for f in glob('*.xlsx'): widen(f)")
    for command in ("pip download something", "python all.py", "cat 'Old Budget 2027.xlsx.txt'"):
        with cp.tool("bash", {"command": command}):
            colleague(f)
        assert "Read it again" in S.edit_office_file(str(f), RENT)[0], command
        S.read_document(str(f))
    with cp.tool("bash", {"command": "python -c \"fix('Budget 2027.xlsx')\""}):
        colleague(f)
    assert not S.edit_office_file(str(f), RENT)[1]
    cp.end_turn()


def test_a_script_of_the_chat_itself_costs_nothing(shared):
    f, cp = budget(shared), journal(shared)
    S.read_document(str(f))
    for n in ("put_a_row_in.py", "widen.py"):
        (shared / n).write_text("wb = openpyxl.load_workbook('Budget 2027.xlsx')")
    with cp.tool("bash", {"command": "python put_a_row_in.py"}):
        colleague(f)
    assert not S.edit_office_file(str(f), [{"op": "set_cell", "sheet": "Costs", "cell": "B6", "value": 2000}])[1]
    assert rows(f)["Rent"][0] == 2000
    colleague(f)                                                     # a colleague, and then a command that writes the file too
    with cp.tool("bash", {"command": "python widen.py"}):
        colleague(f, drinks)
    assert "Read it again" in S.edit_office_file(str(f), [{"op": "set_cell", "sheet": "Costs", "cell": "B6", "value": 1}])[0]
    cp.end_turn()


def test_a_damaged_file_is_told_by_its_bytes(shared):
    from meshpool_harness import seen_files as SF
    f = budget(shared)
    raw = bytearray(f.read_bytes())
    at = raw.index(b"xl/worksheets/sheet1.xml") + 40
    raw[at:at + 60] = b"\xff" * 60
    f.write_bytes(raw)
    (shared / "b.docx").write_bytes(b"no zip")
    for p in (f, shared / "b.docx"):
        SF.note("ines", p)
        assert not SF.changed("ines", p) and SF.as_noted("ines")
        p.write_bytes(p.read_bytes() + b"x")
        assert SF.changed("ines", p)


def test_a_restarted_server_still_knows_and_the_note_goes_with_the_chat(shared):
    from meshpool_harness import config as C
    from meshpool_harness import seen_files as SF
    home = C.runs_dir() / "sessions" / "ines"
    home.mkdir(parents=True)
    f = budget(shared)
    S.read_document(str(f))
    assert (home / "seen.json").is_file() and not SF.changed("ines", f)
    colleague(f)
    code = "import sys; from meshpool_harness import seen_files as SF; print(SF.changed('ines', sys.argv[1]), SF.changed('x', sys.argv[1]))"
    got = subprocess.run([sys.executable, "-c", code, str(f)], capture_output=True, text=True, check=True)
    assert got.stdout.split() == ["True", "False"]
    (home / "seen.json").write_text("{broken")
    assert not SF.changed("ines", f)
    S.read_document(str(f))
    assert list(SF.seen("ines")) == [str(f)] and SF.seen("ines")[str(f)]["how"] == "read"


# ---- a save while the edit is being written ----------------------------------------------------------------------------------
def while_written(monkeypatch, name: str, save, times: int = 1) -> list:
    """The colleague saves at one fixed point: the change is worked out, and not yet in the file."""
    done, real = [], getattr(openpyxl.Workbook, name)

    def slow(self, to, *a, **k):
        real(self, to, *a, **k)
        if ".part" in str(to) and len(done) < times:
            done.append(to)
            monkeypatch.setattr(openpyxl.Workbook, name, real)
            save()
            monkeypatch.setattr(openpyxl.Workbook, name, slow)
    monkeypatch.setattr(openpyxl.Workbook, name, slow)
    return done


def drinks(wb):
    wb["Guests"]["B2"] = 99


@pytest.mark.parametrize("edit", [
    lambda f: S.edit_office_file(str(f), [{"op": "set_cell", "sheet": "Costs", "cell": "B2", "value": 1}]),
    lambda f: S.write_cells(str(f), "Costs", [{"ref": "B2", "value": 1}]),
])
def test_a_save_while_the_edit_is_written_keeps_both(shared, monkeypatch, edit):
    f = budget(shared)
    hit = while_written(monkeypatch, "save", lambda: colleague(f, drinks))
    said, bad = edit(f)
    wb = openpyxl.load_workbook(f)
    assert hit and not bad and "Changed" in said
    assert (wb["Costs"]["B2"].value, wb["Guests"]["B2"].value) == (1, 99)
    assert not list(shared.glob(".*part*"))


def test_a_row_put_in_meanwhile_or_a_second_save_leaves_his_file_alone(shared, monkeypatch):
    f = budget(shared)
    S.read_document(str(f))
    while_written(monkeypatch, "save", lambda: colleague(f))
    said, bad = S.edit_office_file(str(f), RENT)
    assert bad and "Read it again" in said and rows(f)["Van"] == [850, 850, 910]
    f = budget(shared, "Other.xlsx")
    while_written(monkeypatch, "save", lambda: colleague(f, drinks), times=2)
    said, bad = S.edit_office_file(str(f), RENT)
    assert bad and said.startswith("Did not change Other.xlsx") and "twice" in said
    assert rows(f)["Rent"] == [1900] * 3 and openpyxl.load_workbook(f)["Guests"]["B2"].value == 99


def test_the_stored_results_are_not_put_over_a_newer_save(shared, monkeypatch):
    f = budget(shared)

    def slow(*_a, **_k):
        colleague(f, drinks)
        return {("Costs", "E2"): 13450}
    monkeypatch.setattr(XV, "_DONE", {})
    monkeypatch.setattr(XV, "_compute", slow)
    assert XV.fill(f) == 0
    assert openpyxl.load_workbook(f)["Guests"]["B2"].value == 99
    assert not list(shared.glob("*meshpool-*"))


# ---- a file that is open in Excel is changed in one copy ---------------------------------------------------------------------
def cell(ref: str, v) -> list:
    return [{"op": "set_cell", "sheet": "Costs", "cell": ref, "value": v}]


def opened(w: Path) -> Path:
    f = budget(w)
    (w / f"~${f.name}").write_bytes(b"x")
    return f


def copies(w: Path) -> dict:
    return {p.name: (rows(p)["Staff"][0], rows(p)["Rent"][0]) for p in sorted(w.glob("Budget*")) if "edited" in p.name}


@pytest.mark.parametrize("second", [
    lambda f: S.edit_office_file(str(f), cell("B3", 900)),
    lambda f: S.edit_office_file(str(f), cell("B3", 900), in_place=True),
    lambda f: S.write_cells(str(f), "Costs", [{"ref": "B3", "value": 900}]),
    lambda f: S.edit_office_file(str(f.with_name("Budget 2027 (edited).xlsx")), cell("B3", 900)),
])
def test_two_edits_of_an_open_workbook_are_in_one_copy(shared, second):
    f = opened(shared)
    before = f.read_bytes()
    S.read_document(str(f))
    said, bad = S.edit_office_file(str(f), cell("B5", 2000))
    assert not bad and "further changes in the copy" in said
    said, bad = second(f)
    assert not bad and "Budget 2027 (edited).xlsx" in said
    assert copies(shared) == {"Budget 2027 (edited).xlsx": (900, 2000)} and f.read_bytes() == before


NO_CELL = [*cell("B3", 900), {"op": "set_cell", "sheet": "Costs", "value": 77}, "B4=1"]


def test_steps_left_out_are_named_also_in_the_copy_and_after_a_save_meanwhile(shared, monkeypatch):
    f = opened(shared)
    for _ in range(2):                                               # the first makes the copy, the second goes on in it
        said, bad = S.edit_office_file(str(f), NO_CELL)
        assert not bad and "step 2 (set_cell) not run: it needs `cell`" in said and "step 3 is not an object" in said
    assert copies(shared) == {"Budget 2027 (edited).xlsx": (900, 1900)}
    f = budget(shared, "Other.xlsx")
    n = while_written(monkeypatch, "save", lambda: colleague(f, drinks))
    said, bad = S.edit_office_file(str(f), NO_CELL)
    assert n and not bad and "step 2 (set_cell) not run: it needs `cell`" in said and "step 3 is not an object" in said
    assert openpyxl.load_workbook(f)["Guests"]["B2"].value == 99 and rows(f)["Staff"][0] == 900


def test_a_copy_the_person_changed_or_deleted_or_of_another_chat_is_not_taken(shared):
    f = opened(shared)
    S.edit_office_file(str(f), cell("B5", 2000))
    one = shared / "Budget 2027 (edited).xlsx"
    colleague(one, lambda wb: wb["Costs"].__setitem__("B3", 7))
    S.edit_office_file(str(f), cell("B3", 900))
    assert copies(shared) == {one.name: (7, 2000), "Budget 2027 (edited) (2).xlsx": (900, 1900)}
    chat("paul")
    S.edit_office_file(str(f), cell("B3", 800))
    assert copies(shared)["Budget 2027 (edited) (2).xlsx"] == (900, 1900)
    assert copies(shared)["Budget 2027 (edited) (3).xlsx"] == (800, 1900)
    (shared / "Budget 2027 (edited) (3).xlsx").unlink()
    S.edit_office_file(str(f), cell("B3", 700))
    assert copies(shared)["Budget 2027 (edited) (3).xlsx"] == (700, 1900)


def test_a_file_saved_in_excel_since_gets_a_new_copy_and_rows_of_the_original_are_not_taken_for_the_copys(shared):
    f = opened(shared)
    S.edit_office_file(str(f), [{"op": "insert_rows", "sheet": "Costs", "row": 2}])
    S.read_document(str(f))                                          # B5 is Rent here and Van in the copy
    said, bad = S.edit_office_file(str(f), cell("B5", 2000))
    assert bad and "Read that file" in said and "(edited).xlsx" in said
    colleague(f, drinks)
    S.read_document(str(f))
    assert not S.edit_office_file(str(f), cell("B5", 2000))[1]
    assert copies(shared) == {"Budget 2027 (edited).xlsx": (6100, 1900), "Budget 2027 (edited) (2).xlsx": (6100, 2000)}


# ---- the terminal and an outside agent ---------------------------------------------------------------------------------------
def test_a_message_to_an_outside_agent_waits_for_no_servers_of_meshpool(shared, monkeypatch):
    import io
    import time

    from meshpool_harness import chats
    from meshpool_harness.agent import core
    from meshpool_harness.agent import tui as T
    from meshpool_harness.ui import agent_api as A
    for holder in (core, A, chats):
        monkeypatch.setattr(holder, "SESSIONS", shared.parent / "home" / "runs" / "sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test-key-123456")
    monkeypatch.setenv("MH_MCP_START_S", "-3")                        # the wait ends after 2 seconds here, after 65 in use
    buddy = {"id": "buddy", "name": "Buddy", "type": "acp", "mode": "code", "command": sys.executable, "available": True, "ready": True}
    real, started = A.HR.get, []
    monkeypatch.setattr(A.HR, "get", lambda hid, *a, **k: dict(buddy) if hid == "buddy" else real(hid, *a, **k))

    def servers(self):
        time.sleep(0.5)
        started.append(self.harness["type"])
    monkeypatch.setattr(A.Session, "_start_mcp_servers", servers)
    s = A.Session(str(shared), harness="buddy")
    front = T.TermFrontend(s, T.Terminal(print_mode=False, out=io.StringIO(), interactive=False))

    def waited() -> float:
        t = time.monotonic()
        front.wait_ready()
        return time.monotonic() - t
    try:
        assert s.harness["type"] == "acp" and waited() < 0.3
        s.switch_harness(A.HR.own_for("code"))
        assert waited() < 1.9 and len(started) == 1                  # meshpool's own agent waits until its servers are there
        s.switch_harness("buddy")
        assert waited() < 0.3
        s.switch_harness(A.HR.own_for("code"))
        waited()
        assert len(started) == 2
    finally:
        s.close()
        A.LIVE.clear()


# ---- meshpool schedule -------------------------------------------------------------------------------------------------------
def schedule(capsys, *args) -> tuple[int, str]:
    from meshpool_harness import cli_app
    code = cli_app.main(["schedule", *args])
    got = capsys.readouterr()
    return code, got.out + got.err


@pytest.mark.parametrize("how,code,says", [("answers", 0, "run: ok"), ("fails", 1, "no credit left"), ("empty", 1, "no answer")])
def test_schedule_run_waits_for_the_task_and_says_how_it_ended(shared, monkeypatch, capsys, how, code, says):
    import time

    from meshpool_harness import assistant as AS
    from meshpool_harness import chats
    from meshpool_harness.agent import core
    from meshpool_harness.ui import agent_api as A
    for holder in (core, A, chats):
        monkeypatch.setattr(holder, "SESSIONS", shared.parent / "home" / "runs" / "sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test-key-123456")
    monkeypatch.setenv("MESHPOOL_HEADLESS", "")
    monkeypatch.setattr(A.Session, "_start_mcp_servers", lambda self: None)

    def send(self, text, *a, **k):
        def work():
            time.sleep(0.6)
            if how == "answers":
                (shared / "brief.md").write_text("Done.")
                self.emit({"type": "assistant", "text": "Done."})
            elif how == "fails":
                self.emit({"type": "error", "text": "There is no credit left."})
            self._set_state("idle")
        self.state = "working"
        import threading
        threading.Thread(target=work, daemon=True).start()
    monkeypatch.setattr(A.Session, "send", send)
    t = AS.add_task("Brief", "write the brief", "daily", folder=str(shared))
    got = schedule(capsys, "run", t["id"])
    assert got[0] == code and says in got[1] and "chat: " in got[1]
    assert (shared / "brief.md").exists() == (how == "answers")
    A.LIVE.clear()


def test_schedule_run_in_the_terminal_session_neither_waits_nor_makes_it_unattended(shared, monkeypatch):
    from meshpool_harness import assistant as AS
    from meshpool_harness import cli_app
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setattr(A, "run_scheduled", lambda t: "chat-1")
    monkeypatch.delenv("MESHPOOL_HEADLESS", raising=False)
    t = AS.add_task("Brief", "write the brief", "daily")
    assert cli_app.run_text(["schedule", "run", t["id"]]) == (0, "run: started\nchat: chat-1")
    assert "MESHPOOL_HEADLESS" not in os.environ


def test_schedule_add_sets_what_was_written_and_says_when_it_runs(shared, capsys):
    from meshpool_harness import assistant as AS
    code, said = schedule(capsys, "add", "--name", "Brief", "--prompt", "p", "--cron", "30 8 * * mon-fri")
    t = AS.tasks()[0]
    assert code == 0 and (t["when"], t["cron"]) == ("cron", "30 8 * * mon-fri")
    assert t["id"] in said and "30 8 * * mon-fri" in said and ":30" in said.split("next ")[1]
    for args, when in ((["--minutes", "30"], "every"), (["--at", "2099-11-20 09:00"], "once"), (["--day", "fri"], "weekly"), (["--time", "07:00"], "daily")):
        assert schedule(capsys, "add", "--name", when, "--prompt", "p", *args)[0] == 0
        assert AS.tasks()[-1]["when"] == when
    daily = AS.tasks()[-1]["id"]
    code, said = schedule(capsys, "update", daily, "--cron", "0 7 * * *")
    assert code == 0 and AS.tasks()[-1]["when"] == "cron" and "next " in said and "07:00" in said


@pytest.mark.parametrize("args", [["--cron", "tomorrow"], ["--cron", "0 7 * * *", "--when", "daily"], ["--when", "every", "--minutes", "5"],
                                  ["--minutes", "soon"], ["--minutes", "30", "--day", "fri"]])
def test_schedule_refuses_a_time_it_would_not_keep(shared, capsys, args):
    from meshpool_harness import assistant as AS
    assert schedule(capsys, "add", "--name", "X", "--prompt", "p", *args)[0] and not AS.tasks()
    t = AS.add_task("Brief", "p", "weekly")
    assert schedule(capsys, "update", t["id"], *args)[0] and AS.tasks()[0]["when"] == "weekly"


def test_schedule_keeps_the_whole_folder_and_refuses_one_or_an_agent_that_is_not_there(shared, capsys, monkeypatch):
    from meshpool_harness import assistant as AS
    monkeypatch.chdir(shared)
    (shared / "Reports").mkdir()
    (shared / "note.txt").write_text("x")
    assert schedule(capsys, "add", "--name", "X", "--prompt", "p", "--folder", ".")[0] == 0
    t = AS.tasks()[0]
    assert t["folder"] == str(shared.resolve())
    assert schedule(capsys, "update", t["id"], "--folder", "Reports", "--agent", "meshpool-work")[0] == 0
    for args in (["--folder", "nope"], ["--folder", "note.txt"], ["--agent", "nobody"]):
        code, said = schedule(capsys, "update", t["id"], *args)
        assert code and "There is no" in said
        assert schedule(capsys, "add", "--name", "Y", "--prompt", "p", *args)[0]
    assert [(x["folder"], x["harness"]) for x in AS.tasks()] == [(str((shared / "Reports").resolve()), "meshpool-work")]
    assert schedule(capsys, "update", t["id"], "--folder", "", "--agent", "")[0] == 0 and AS.tasks()[0]["folder"] == ""


# ---- meshpool -p with text on standard input ---------------------------------------------------------------------------------
@pytest.fixture
def piped(shared, monkeypatch):
    """run(bytes, prompt): (exit code, the request the agent got or None), as `meshpool -p prompt < file`."""
    from meshpool_harness import cli
    from meshpool_harness.agent import tui
    got = []
    monkeypatch.setattr(tui, "main", lambda _dir, prompt, *a, **k: got.append(prompt) or 0)

    def run(data: bytes, prompt: str = "sum this up", pipe: bool = False):
        got.clear()
        (shared / "in.txt").write_bytes(data)
        if pipe:
            at, to = os.pipe()
            os.write(to, data)
            os.close(to)
        with open(at if pipe else shared / "in.txt", encoding="utf-8") as f:
            monkeypatch.setattr(sys, "stdin", f)
            return cli._main(["-p", prompt]), (got or [None])[0]
    return run


ARABIC = "فاتورة رقم 12 إلى شركة النور\nالمبلغ المطلوب 4500 جنيه من العميل\n"


@pytest.mark.parametrize("data,text", [
    (ARABIC.encode(), ARABIC), (ARABIC.encode("cp1256"), ARABIC), (ARABIC.encode("utf-16"), ARABIC), (ARABIC.encode("utf-8-sig"), ARABIC),
    ("Total 12\r\nRent 1,900\r\n".encode("utf-16-le"), "Total 12\nRent 1,900\n"), ("Réunion à 9 h, 40 €\n".encode("cp1252"), "Réunion à 9 h, 40 €\n"),
    (b"\x1b[31mred\x1b[0m\r\n" * 9, "\x1b[31mred\x1b[0m\n" * 9), (b"ok\n" * 999 + b"\xd8\xff cut\n", "ok\n" * 999 + "\ufffd\ufffd cut\n"),
    (b"a.txt\0Report 2027.txt\0", "a.txt\nReport 2027.txt\n"), ("تقرير.txt\0b\0".encode(), "تقرير.txt\nb\n"),      # find -print0, git ls-files -z
    (b"start\n\0\0\0\0ok line\nerror: disk full\n" + b"\0" * 5000, "start\n\nok line\nerror: disk full\n\n"),    # a log after a crash
    (b"abc\x01Ann\x01Fix\n" * 5, "abc\x01Ann\x01Fix\n" * 5), (b"a\x1fb\x1ec\x1fd\x1e" * 9, "a\x1fb\x1ec\x1fd\x1e" * 9),
])
def test_piped_text_reaches_the_model_in_its_own_words(piped, data, text):
    assert piped(data) == (0, "sum this up\n\n" + text)
    assert piped(data, "-", pipe=True) == (0, text)


@pytest.mark.parametrize("data", [
    b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR\0\0\1\0" + bytes(range(256)) * 4, b"%PDF-1.7\n1 0 obj << /Type /Catalog >>\n", bytes(range(1, 256)) * 9,
    b"\x7fELF" + bytes(range(128)) * 2, b"notes.txt" + b"\0" * 248 + b"ustar\x0000" + b"\0" * 249 + b"Rent 1900\n" + b"\0" * 502,
    "Счёт за аренду офиса за январь, всего 12 тысяч рублей\n".encode("cp1251") * 9,
])
def test_a_binary_or_unknown_file_on_standard_input_is_refused(piped, capsys, data):
    code, request = piped(data)
    err = capsys.readouterr().err
    assert code and request is None and err.startswith("error: ") and err.count("\n") == 1


def test_what_standard_input_added_is_said_on_stderr_alone(piped, capsys):
    assert piped(b"april.txt\nmay.txt\n", "one line on march.txt") == (0, "one line on march.txt\n\napril.txt\nmay.txt\n")
    got = capsys.readouterr()                                         # while read -r f; do meshpool -p "one line on $f"; done < list
    assert got.out == "" and "added 2 lines from standard input" in got.err and got.err.count("\n") == 1
    assert piped(b"one note", pipe=True)[1].endswith("one note") and "added 1 line from" in capsys.readouterr().err
    for data, prompt in ((b"the request itself\n", "-"), (b"", "sum this up"), (b"\n", "sum this up")):
        assert piped(data, prompt)[0] == 0 and capsys.readouterr() == ("", "")
