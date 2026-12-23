"""ENCSHELL: the changes view read every file as UTF-8, so a healthy file in an old encoding showed as question marks."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness.checkpoints import Checkpoints  # noqa: E402

ARABIC = "Draft: تقرير المبيعات الشهري\nزار المدير مدينة القاهرة يوم الأحد ثم كتب الملاحظات.\nالمجموع 1250 جنيه\n"
FRENCH = "Draft: Rapport des ventes\nLe café du théâtre a coûté 35 €, très élevé.\n"


@pytest.fixture
def turn(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MH_RUNS_DIR", raising=False)
    root = tmp_path / "proj"
    root.mkdir()

    def go(name: str, before: bytes | None, after: bytes | None) -> dict:
        f = root / name
        if before is not None:
            f.write_bytes(before)
        cp = Checkpoints(str(root), tmp_path / "chat", mode="journal", shared=tmp_path / "shared")
        cp.begin_turn("change a word")
        with cp.tool("shell", {}):
            f.unlink(missing_ok=True) if after is None else f.write_bytes(after)
        cp.end_turn()
        assert cp.diff()["patch"] == cp.diff(cp.turns()[-1]["n"])["patch"]
        return cp.diff()
    return go


@pytest.mark.parametrize("enc,mark,text", [("cp1256", b"", ARABIC), ("cp1252", b"", FRENCH), ("utf-16-le", b"\xff\xfe", ARABIC),
                                           ("utf-16-be", b"\xfe\xff", ARABIC), ("utf-16-le", b"", FRENCH), ("utf-8", b"\xef\xbb\xbf", ARABIC)])
def test_the_words_show_on_both_sides(turn, enc, mark, text):
    new = text.replace("Draft", "Final")
    d = turn("report.txt", mark + text.encode(enc), mark + new.encode(enc))
    first, rest = text.split("\n")[0], text.split("\n")[1]
    assert f"-{first}\n+{first.replace('Draft', 'Final')}\n {rest}\n" in d["patch"] and "\ufffd" not in d["patch"]
    assert [(f["add"], f["del"]) for f in d["files"]] == [(1, 1)]


def test_a_healthy_before_beside_a_damaged_after(turn):
    raw = ARABIC.encode("cp1256")
    p = turn("report.txt", raw, raw.decode("utf-8", "replace").encode())["patch"]
    assert "-" + ARABIC.split("\n")[1] in p and "+\ufffd" in p


@pytest.mark.parametrize("after,said", [(ARABIC.encode(), "UTF-8 now"), (b"\xef\xbb\xbf" + ARABIC.encode(), "UTF-8 with a byte-order mark now"),
                                        (b"\xff\xfe" + ARABIC.encode("utf-16-le"), "UTF-16 now")])
def test_only_the_encoding_changed(turn, after, said):
    d = turn("report.txt", ARABIC.encode("cp1256"), after)
    assert f"Same text, saved as {said}. It was Windows-1256." in d["patch"]
    assert d["files"] == [{"path": "report.txt", "status": "modified", "add": 0, "del": 0}]


def test_a_new_old_file(turn):
    assert "+" + ARABIC.split("\n")[0] in turn("a.txt", None, ARABIC.encode("cp1256"))["patch"]


def test_a_deleted_old_file(turn):
    assert "-" + FRENCH.split("\n")[1] in turn("b.txt", FRENCH.encode("cp1252"), None)["patch"]


@pytest.mark.parametrize("raw", [b"PK\x03\x04\x00\x00" + bytes(range(256)) * 4, b"\xff\xfe\x00\xd8\x00\xd8" + os.urandom(3000), b"\0" * 500,
                                 b"\x00\x01\x00\x00" + os.urandom(3000)])
def test_a_binary_file_is_still_named_and_not_shown(turn, raw):
    d = turn("a.bin", raw, raw[:-7] + b"\0\0\0changed")
    assert d["files"][0]["binary"] and "Binary file modified" in d["patch"]


def test_utf8_is_shown_as_before(turn):
    assert "-one\n+two\n" in turn("a.txt", b"one\n", b"two\n")["patch"]
