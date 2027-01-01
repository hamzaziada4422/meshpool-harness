"""Faults the standing hunt found, round 7: what the check of a finished file says of one with a password and of a damaged one."""
from __future__ import annotations

import re
import sys
import time
import zipfile
from pathlib import Path

import docx
import openpyxl
import pptx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.forge import integrity, tools  # noqa: E402

from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.core import deliver as DL  # noqa: E402

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def locked(p: Path) -> Path:
    """A stand-in for what Office saves when a file gets a password: its own container with an encrypted package in it."""
    p.write_bytes(OLE + b"\0" * 1016 + "EncryptionInfo".encode("utf-16-le") + b"\0" * 64 + "EncryptedPackage".encode("utf-16-le") + b"\0" * 2048)
    return p


@pytest.mark.parametrize("name", ["rates.xlsx", "offer.docx", "pitch.pptx"])
def test_a_file_with_a_password_is_not_called_damaged(tmp_path, name):
    f = locked(tmp_path / name)
    got = DL.check_file(f)
    assert got["ok"] and got["why"] == "it has a password, so it could not be checked"
    good, bad = DL.verified([name], tmp_path)
    assert [g["name"] for g in good] == [name] and bad == []
    (tmp_path / "Downloads").mkdir()
    assert DL.save_to_downloads(f, tmp_path / "Downloads")["size"] == f.stat().st_size
    for check in (tools.check_document, tools.measure_office_file, {"xlsx": tools.check_workbook, "pptx": tools.check_deck}.get(
            name.rpartition(".")[2], tools.check_document)):
        said, bad = check(str(f))
        assert not bad and "has a password, so it could not be checked" in said and "put right" not in said.lower(), said
    assert integrity.final_gate(f) == {"file": name, "status": "not_run", "why": "it has a password, so it could not be checked"}


@pytest.mark.parametrize("light", [True, False])
@pytest.mark.parametrize("name", ["rates.xlsx", "offer.docx", "pitch.pptx"])
def test_the_end_of_the_turn_does_not_send_a_file_with_a_password_back(tmp_path, name, light):
    since = time.time() - 2
    locked(tmp_path / name)
    got = OF.check_file(tmp_path, name, render=False, light=light)
    assert got["fails"] == [] and "it has a password, so it could not be checked" in got["error"], got
    gate = OF.Gate(tmp_path, since, request=f"Save it with a password as {name}", before=set(), render=False)
    assert not gate.step("Here it is. The password is rose.")
    assert "may not open" not in getattr(gate, "note", "")


def test_an_old_file_under_a_new_name_and_a_torn_one_are_still_named(tmp_path):
    (tmp_path / "old.xlsx").write_bytes(OLE + b"\0" * 1016 + "Workbook".encode("utf-16-le") + b"\0" * 2048)
    (tmp_path / "torn.docx").write_bytes(b"PK\x03\x04 half a file")
    for n in ("old.xlsx", "torn.docx"):
        assert DL.check_file(tmp_path / n)["why"] == "it is not a valid Office file"
        assert "not a readable Office file" in tools.check_document(str(tmp_path / n))[0]
    docx.Document().save(tmp_path / "ok.docx")
    openpyxl.Workbook().save(tmp_path / "ok.xlsx")
    assert DL.check_file(tmp_path / "ok.docx") | {"size": 0} == DL.check_file(tmp_path / "ok.xlsx") | {"size": 0} == {"ok": True, "size": 0, "why": ""}


def torn(src: Path, part: str, how) -> Path:
    """A copy of src with one part changed."""
    out = src.with_name("torn-" + src.name)
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as o:
        for i in z.namelist():
            o.writestr(i, how(z.read(i)) if i == part else z.read(i))
    return out


@pytest.fixture()
def made(tmp_path):
    docx.Document().save(tmp_path / "memo.docx")
    openpyxl.Workbook().save(tmp_path / "plan.xlsx")
    deck = pptx.Presentation()
    deck.slides.add_slide(deck.slide_layouts[6])
    deck.save(tmp_path / "pitch.pptx")
    with zipfile.ZipFile(tmp_path / "list.ods", "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        z.writestr("content.xml", "<?xml version='1.0'?><office:document-content xmlns:office='o'/>")
        z.writestr("META-INF/manifest.xml", "<manifest/>")
    return tmp_path


PARTS = [("memo.docx", "word/document.xml"), ("plan.xlsx", "xl/workbook.xml"), ("plan.xlsx", "xl/worksheets/sheet1.xml"),
         ("pitch.pptx", "ppt/presentation.xml"), ("pitch.pptx", "ppt/slides/slide1.xml"), ("list.ods", "content.xml")]


@pytest.mark.parametrize("name,part", PARTS)
def test_a_file_whose_main_part_is_torn_is_not_handed_over_as_fine(made, name, part):
    assert DL.check_file(made / name)["ok"]
    for how in (lambda b: b[:-12], lambda b: b"", lambda b: b + b"<p>"):
        got = DL.check_file(torn(made / name, part, how))
        assert not got["ok"] and got["why"] == "a part of it is damaged, so it does not open"
        good, bad = DL.verified([name, "torn-" + name], made)
        assert [g["name"] for g in good] == [name] and [b["path"] for b in bad] == ["torn-" + name]


def test_what_cannot_be_looked_into_is_not_called_damaged(made):
    other = torn(made / "plan.xlsx", "xl/workbook.xml", lambda b: b"<?xml version='1.0' encoding='x-house'?><workbook/>")
    assert DL.check_file(other)["ok"]                                                   # an encoding the reader does not know
    assert DL.check_file(torn(made / "memo.docx", "word/document.xml", lambda b: b.decode().replace(
        "UTF-8", "UTF-16").encode("utf-16")))["ok"]
    kept = torn(made / "list.ods", "content.xml", lambda b: bytes(range(200)))          # an OpenDocument file with a password
    assert not DL.check_file(kept)["ok"]
    assert DL.check_file(torn(kept, "META-INF/manifest.xml", lambda b: b"<manifest><encryption-data/></manifest>"))["ok"]
    with zipfile.ZipFile(made / "parts.zip", "w") as z:
        z.writestr("content.xml", "no xml at all")                                      # a zip of the person's own things
    assert DL.check_file(made / "parts.zip")["ok"]


def test_a_very_large_sheet_is_not_read_through(made):
    big, rows = made / "big.xlsx", b"<sheetData>" + b"<row><c><v>1</v></c></row>" * 4_000_000 + b"</sheetData>"
    with zipfile.ZipFile(made / "plan.xlsx") as z, zipfile.ZipFile(big, "w", zipfile.ZIP_DEFLATED) as o:
        for i in z.namelist():
            o.writestr(i, re.sub(rb"<sheetData ?/>|<sheetData></sheetData>", rows, z.read(i)) if i.endswith("sheet1.xml") else z.read(i))
    assert zipfile.ZipFile(big).getinfo("xl/worksheets/sheet1.xml").file_size > 100_000_000
    t = time.time()
    assert DL.check_file(big)["ok"] and time.time() - t < 2
    big.write_bytes(torn(big, "xl/workbook.xml", lambda b: b[:-5]).read_bytes())       # saved again: looked at again
    assert not DL.check_file(big)["ok"]


# ---------- a folder that was only listed ----------
HEAD = "Chunk ID: 17a9c2\nWall time: 0.1 seconds\nProcess exited with code 0\nOriginal token count: 22\nOutput:\n"


@pytest.mark.parametrize("printed,cards", [
    ("ALD-2601 Linen.docx\nALD-2602 Linen.docx\n", []), ("\n  ALD-2601 Linen.docx\n", []), ("budget.xlsx\n", []),
    ("Saved ALD-2601 Linen.docx\n", ["ALD-2601 Linen.docx"]), ("Output: budget.xlsx\n", ["budget.xlsx"]),
    ("checked\nWrote budget.xlsx\n", ["budget.xlsx"]), ("Saved to:\nbudget.xlsx\n", ["budget.xlsx"])])
def test_the_heading_over_what_a_command_printed_makes_no_card(tmp_path, printed, cards):
    for n in ("ALD-2601 Linen.docx", "ALD-2602 Linen.docx", "budget.xlsx"):
        (tmp_path / n).write_bytes(b"x")
    for head in (HEAD, HEAD.replace("\n", "\r\n")):
        ev = [{"type": "tool_start", "name": "exec_command", "summary": "ls"}, {"type": "tool_end", "ok": True, "output": head + printed}]
        assert DL.paths_in_events(ev, tmp_path) == cards


def test_one_line_still_makes_a_card(tmp_path):
    (tmp_path / "budget.xlsx").write_bytes(b"x")
    for said in ("Output: budget.xlsx", "output = budget.xlsx", "Done.\nOutput file: budget.xlsx"):
        assert DL.paths_in_events([{"type": "tool_end", "ok": True, "output": said}], tmp_path) == ["budget.xlsx"]
