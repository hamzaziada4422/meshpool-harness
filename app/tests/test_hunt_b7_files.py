"""Faults the standing hunt found, round 7: what the check of a finished file says of one with a password and of a damaged one."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import docx
import openpyxl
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
