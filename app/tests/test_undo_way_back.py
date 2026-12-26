"""What Undo takes away can be had again in one step, what it leaves can be had as it was before, a file that was open in
Office while a command ran stays, and an Undo of very many files says how far it is and can be stopped. Invented names."""
from __future__ import annotations

import os
import time

import pytest
from test_undo_next_day import Desk, desk, write  # noqa: F401 - desk is a fixture

from meshpool_harness import fsio
from meshpool_harness.ui.agent_api import undo_message


def _names(d):
    return sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file())


def test_what_undo_replaced_comes_back_in_one_step(desk):
    n = desk.turn(write("Budget 1.csv", "Revenue,111\n"), write("New report.csv", "made\n"))
    r = desk.cp.revert_to_before(n)
    assert sorted(r["kept_before"]["replaced"]) == ["Budget 1.csv", "New report.csv"]
    b = desk.cp.put_kept(r["kept_before"]["id"], "Budget 1.csv")
    assert b["restored"] == ["Budget 1.csv"] and not b["beside"]
    assert (desk.d / "Budget 1.csv").read_text() == "Revenue,111\n" and not (desk.d / "New report.csv").exists()
    b = desk.cp.put_kept(r["kept_before"]["id"])                            # all the rest; the first is there already
    assert b["restored"] == ["New report.csv"] and (desk.d / "New report.csv").read_text() == "made\n"


def test_and_putting_it_back_can_be_taken_back_too(desk):
    n = desk.turn(write("Budget 1.csv", "Revenue,111\n"))
    b = desk.cp.put_kept(desk.cp.revert_to_before(n)["kept_before"]["id"])
    desk.cp.put_kept(b["kept_before"]["id"])
    assert (desk.d / "Budget 1.csv").read_text() == "Revenue,100\n"


def test_it_does_not_write_over_what_was_saved_after_undo(desk):
    n = desk.turn(write("Budget 1.csv", "Revenue,111\n"))
    k = desk.cp.revert_to_before(n)["kept_before"]
    (desk.d / "Budget 1.csv").write_text("Revenue,the person's\n")
    b = desk.cp.put_kept(k["id"], "Budget 1.csv")
    assert (desk.d / "Budget 1.csv").read_text() == "Revenue,the person's\n"
    assert b["beside"] == {"Budget 1.csv": "Budget 1 (before Undo).csv"} and not b["restored"]
    assert (desk.d / "Budget 1 (before Undo).csv").read_text() == "Revenue,111\n"


def test_nor_over_what_is_saved_while_it_is_put_back(desk, monkeypatch):
    n = desk.turn(write("Budget 1.csv", "Revenue,111\n"))
    k = desk.cp.revert_to_before(n)["kept_before"]
    write_it = fsio.atomic_write_bytes

    def saves(f, *a, **kw):
        if str(f).endswith("Budget 1.csv"):
            (desk.d / "Budget 1.csv").write_text("Revenue,the person's\n")
        return write_it(f, *a, **kw)
    monkeypatch.setattr(fsio, "atomic_write_bytes", saves)
    b = desk.cp.put_kept(k["id"])
    assert (desk.d / "Budget 1.csv").read_text() == "Revenue,the person's\n" and "saved again" in b["failed"]["Budget 1.csv"]
    assert not b["restored"] and "kept_before" not in b


def test_the_older_version_of_a_file_changed_since_is_had_under_another_name(desk):
    n = desk.turn(write("Budget 1.csv", "Revenue,111\n"), write("Budget 2.csv", "Revenue,222\n"))
    (desk.d / "Budget 1.csv").write_text("Revenue,the person's\n")
    r = desk.cp.revert_to_before(n)
    assert r["kept"] == ["Budget 1.csv"] and r["kept_before"]["older"] == ["Budget 1.csv"]
    desk.later(24 * 40)
    desk.open()
    desk.cp.gc(force=True)
    for name in ("Budget 1 (older version).csv", "Budget 1 (older version 2).csv"):
        assert desk.cp.put_kept(r["kept_before"]["id"], "Budget 1.csv", copy=True)["beside"] == {"Budget 1.csv": name}
        assert (desk.d / name).read_text() == "Revenue,100\n"
    assert (desk.d / "Budget 1.csv").read_text() == "Revenue,the person's\n"


def test_a_name_from_elsewhere_reaches_no_other_file(desk):
    n = desk.turn(write("Budget 1.csv", "Revenue,111\n"))
    k = desk.cp.revert_to_before(n)["kept_before"]["id"]
    before = _names(desk.tmp)
    for ident, path in ((k, "../../chat/turns.json"), ("../../shared", "gc"), ("..", None), (k, "Budget 2.csv"), ("", None)):
        with pytest.raises(ValueError):
            desk.cp.put_kept(ident, path)
    assert _names(desk.tmp) == before


@pytest.mark.parametrize("lock", ["~$Forecast.xlsx", ".~lock.Forecast.xlsx#"])
def test_a_file_open_in_office_while_a_command_ran_stays_and_is_named(desk, lock):
    (desk.d / lock).write_text("someone")
    n = desk.turn(write("Forecast.xlsx", "saved while the command ran"), write("Budget 1.csv", "Revenue,111\n"))
    (desk.d / lock).unlink()
    r = desk.cp.revert_to_before(n)
    assert (desk.d / "Forecast.xlsx").read_text() == "saved while the command ran"
    assert r["restored"] == ["Budget 1.csv"] and r["kept"] == ["Forecast.xlsx"]
    assert r["kept_before"]["older"] == ["Forecast.xlsx"]
    msg, detail = undo_message(r)
    assert "Forecast.xlsx" in msg and "was open in Office" in detail


def test_the_office_tools_own_change_goes_back_all_the_same(tmp_path):
    d = Desk(tmp_path, "journal")
    before = d.all()
    (d.d / "~$Forecast.xlsx").write_text("someone")
    d.cp.begin_turn("a reply")
    with d.cp.tool("mcp__office__edit_office_file", {"path": "Forecast.xlsx"}):
        write("Forecast.xlsx", "what the tool wrote")(d.d)
    d.cp.end_turn()
    n = d.cp.turns()[-1]["n"]
    assert d.all()["Forecast.xlsx"] != before["Forecast.xlsx"]
    r = d.cp.revert_to_before(n)
    (d.d / "~$Forecast.xlsx").unlink()
    assert not r["kept"] and d.all() == before


def _many(desk, n):
    (desk.d / "Scans").mkdir()
    for i in range(n):
        (desk.d / "Scans" / f"{i}.txt").write_text(f"page {i}\n")
    desk.settle()
    desk.open()


def test_a_moved_folder_moves_back_and_is_not_written_again(desk, monkeypatch):
    _many(desk, 300)
    was = {p.name: p.stat().st_ino for p in (desk.d / "Scans").iterdir()}

    def move(d):
        (d / "Archive").mkdir()
        for p in list((d / "Scans").iterdir()):
            os.rename(p, d / "Archive" / p.name)
    before = desk.all()
    n = desk.turn(move)
    r = desk.cp.revert_to_before(n)
    assert desk.all() == before and not (desk.d / "Archive").exists() and not r["kept"]
    assert {p.name: p.stat().st_ino for p in (desk.d / "Scans").iterdir()} == was
    assert len(r["restored"]) == len(r["deleted"]) == 300


def test_a_moved_file_saved_while_undo_runs_stays_and_the_earlier_one_comes_back(desk, monkeypatch):
    n = desk.turn(lambda d: os.rename(d / "Budget 1.csv", d / "Renamed.csv"), write("Budget 0.csv", "x\n"))
    real, once = desk.cp._inside, []

    def saves(p):
        if not once:
            once.append(1)
            (desk.d / "Renamed.csv").write_text("the person's\n")
        return real(p)
    monkeypatch.setattr(desk.cp, "_inside", saves)
    r = desk.cp.revert_to_before(n)
    assert (desk.d / "Renamed.csv").read_text() == "the person's\n" and "Renamed.csv" in r["kept"]
    assert (desk.d / "Budget 1.csv").read_text() == "Revenue,100\n"


@pytest.mark.parametrize("act", ["edited", "moved"])
def test_undo_says_how_far_it_is_and_stops_without_losing_anything(desk, act):
    _many(desk, 60)
    before = desk.all()

    def work(d):
        for i in range(60):
            if act == "edited":
                (d / "Scans" / f"{i}.txt").write_text("agent\n" * (i + 1))
            else:
                os.rename(d / "Scans" / f"{i}.txt", d / f"moved {i}.txt")
    n = desk.turn(work)
    seen = []

    def halt():
        seen.append(dict(desk.cp.undoing))
        return len(seen) > 20
    desk.cp.halt = halt
    with pytest.raises(ValueError) as e:
        desk.cp.revert_to_before(n)
    assert "stopped" in str(e.value) and "Undo again" in str(e.value)
    assert [s["done"] for s in seen] == sorted(s["done"] for s in seen) and seen[-1]["done"] > 5
    assert seen[-1]["total"] == 60 and desk.cp.undoing is None
    assert desk.cp.turns()[-1]["n"] == n
    desk.open()                                                             # also after a restart
    r = desk.cp.revert_to_before(n)
    assert desk.all() == before and not r["kept"] and len(r["restored"]) == 60 - seen[-1]["done"]


def test_many_files_do_not_take_longer_each(tmp_path):
    """10,000 moved files took more than half an hour: each file looked at all the others."""
    took = []
    for k in (400, 1600):
        base = tmp_path / str(k)
        base.mkdir()
        d = Desk(base, "scan")
        _many(d, k)
        n = d.turn(lambda x: os.rename(x / "Scans", x / "Archive"))
        t = time.process_time()
        d.cp.revert_to_before(n)
        took.append(time.process_time() - t)
    assert took[1] < took[0] * 4 * 2.2, took
