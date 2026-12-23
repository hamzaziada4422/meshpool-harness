"""0.0.43 (owner: "our own working folder ... it can do whatever it wants in that folder ... not exceed a limit of 15 GB,
and it deletes the old temp files once they're no longer used. Only keeps the output files").

A chat's own folder (chats/<id>, made for a chat with no folder of the user's) is meshpool's: ordinary work, changes
and deletes in it run without a question even without the OS sandbox. The storage keeper deletes temp files there once
the chat stops using them, removes the temp folders a crashed process left behind, and keeps the data folder under the
storage limit without ever deleting outputs."""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness import nofolder as NF  # noqa: E402
from meshpool_harness import project_store as PS  # noqa: E402
from meshpool_harness import storage_keeper as SK  # noqa: E402
from meshpool_harness import tempdirs as TD  # noqa: E402
from meshpool_harness import trust as TR  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import permrules as PR  # noqa: E402
from meshpool_harness.core import sandbox as SB  # noqa: E402

pytestmark = pytest.mark.fast


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mhome"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MH_SANDBOX_AUTO", "1")
    monkeypatch.delenv("MH_SANDBOX", raising=False)
    monkeypatch.delenv("MH_STORAGE_LIMIT_GB", raising=False)
    monkeypatch.delenv("MH_TEMP_CLEAN", raising=False)
    monkeypatch.delenv("MH_TEMP_KEEP_HOURS", raising=False)
    monkeypatch.setattr(SK, "_busy_roots", lambda: set())
    monkeypatch.setattr(SB, "available", lambda *a, **k: False)        # no OS sandbox: the folder alone decides


def _agent(root, answer=("no", "")):
    asked = []

    def ap(kind, title, detail, scope=""):
        asked.append(title)
        return answer
    return Agent(str(root), mode="ask", approve=ap), asked


def _own():
    d = Path(PS.new_scratch())
    (d / "board_deck.pptx").write_bytes(b"deck")
    (d / "build_out").mkdir()
    (d / "build_out" / "a.csv").write_text("1")
    return d


# ---------- the chat's own folder: no questions for work inside it -------------------------------------------------
def test_own_folder_work_runs_without_a_question_with_no_sandbox():
    d = _own()
    a, asked = _agent(d)
    for c in ["python3 -c \"print(1)\"", "python3 analyze.py data.csv > summary.txt", "ls -la && wc -l notes.md",
              "rm board_deck.pptx", "rm -rf build_out", "mkdir -p tmp && mv board_deck.pptx tmp/old.pptx",
              "soffice --headless --convert-to pdf board_deck.pptx"]:
        assert a._permit("bash", {"command": c})[0], c
    assert a._permit("write_file", {"path": "board_deck.pptx", "content": "x"})[0]          # overwrite: fine
    assert a._permit("apply_patch", {"input": "*** Begin Patch\n*** Add File: tmp/a.txt\n+hi\n*** End Patch\n"})[0]
    assert asked == []


def test_own_folder_still_asks_for_the_network_installs_and_the_rest_of_the_computer(tmp_path):
    d = _own()
    a, asked = _agent(d)
    for c in ["pip install pandas", "curl https://example.com/x", "cat ~/.ssh/id_rsa", "sudo ls",
              f"rm -rf {tmp_path / 'home'}", "cp board_deck.pptx ~/Desktop/"]:
        assert not a._permit("bash", {"command": c})[0], c
    assert len(asked) == 6
    assert not a._permit("write_file", {"path": str(tmp_path / "home" / "x.txt"), "content": "x"})[0]


def test_a_users_folder_is_unchanged_and_the_setting_still_rules(tmp_path, monkeypatch):
    proj = tmp_path / "home" / "work"
    proj.mkdir(parents=True)
    (proj / "data.csv").write_text("1")
    a, asked = _agent(proj)
    assert not a._permit("bash", {"command": "python3 analyze.py"})[0] and len(asked) == 1   # its one yes, as before
    assert not PR.scratch_delete_ok("rm data.csv", proj)
    monkeypatch.setenv("MH_SANDBOX_AUTO", "0")                  # "Ask before every command and change"
    b, asked2 = _agent(_own())
    assert not b._permit("bash", {"command": "python3 analyze.py"})[0] and len(asked2) == 1


def test_own_folder_deletes_are_scratch_but_not_the_folder_itself():
    d = _own()
    assert PR.own_folder(d) and not PR.own_folder(d.parent)
    assert PR.scratch_delete_ok("rm -rf build_out board_deck.pptx", d)
    assert not PR.scratch_delete_ok(f"rm -rf {d}", d)
    assert not core._destructive({"command": "rm -rf build_out"}, d, set())


def test_own_folder_is_trusted_and_the_model_is_told_once():
    d = _own()
    assert TR.is_trusted(d)
    note = NF.own_note(d)
    assert "It is yours" in note and "tmp/" in note and str(d) in note
    assert NF.own_note(d.parent) == ""


# ---------- the storage keeper ------------------------------------------------------------------------------------
def _age(p: Path, seconds: float) -> None:
    t = time.time() - seconds
    for q in [p, *p.rglob("*")] if p.is_dir() else [p]:
        os.utime(q, (t, t))


@pytest.mark.parametrize("rel,temp", [
    ("tmp/x.py", True), ("scratch/data.parquet", True), ("render/__pycache__/a.pyc", True), ("node_modules/a/b.js", True),
    (".meshpool/work/copy.xlsx", True), (".meshpool/work/20261223-101500/dump.csv", False), (".meshpool/work/20261223-101500-2/tmp/a.py", False),
    (".meshpool/work/w1/dump.csv", True), (".meshpool/reads/r.json", True), ("~$Budget.xlsx", True),
    (".~lock.deck.pptx#", True), ("tmp_chart.png", True), ("out.tmp", True), ("report_tmp.csv", True),
    ("Board deck.pptx", False), ("model.xlsx", False), ("analysis.py", False), ("charts/revenue.png", False),
    ("knowledge/tmp_notes.pdf", False), (".meshpool/downloads/10-K.pdf", False), ("template.potx", False)])
def test_what_counts_as_temp(rel, temp):
    assert SK.is_temp(rel) is temp


def test_idle_temp_goes_outputs_stay_and_linked_folders_are_never_touched(tmp_path, monkeypatch):
    d = _own()
    (d / "tmp").mkdir()
    (d / "tmp" / "step1.py").write_text("x" * 100)
    (d / "tmp_chart.png").write_bytes(b"p" * 50)
    (d / "final.xlsx").write_bytes(b"x")
    _age(d, 8 * 3600)
    busy = _own()                                          # a recent chat: its temp is still in use
    (busy / "tmp").mkdir()
    (busy / "tmp" / "live.py").write_text("x")
    linked = tmp_path / "home" / "work"
    (linked / "tmp").mkdir(parents=True)
    (linked / "tmp" / "user.txt").write_text("mine")
    _age(linked, 30 * 86400)
    r = SK.sweep()
    assert r["temp_files"] == 2 and r["freed"] >= 150
    assert not (d / "tmp").exists() and not (d / "tmp_chart.png").exists()
    assert (d / "final.xlsx").exists() and (d / "board_deck.pptx").exists() and (d / "build_out" / "a.csv").exists()
    assert (busy / "tmp" / "live.py").exists()
    assert (linked / "tmp" / "user.txt").exists()
    assert SK.status()["last"]["temp_files"] == 2


def test_a_running_chats_temp_is_kept_and_the_switch_turns_cleaning_off(monkeypatch):
    d = _own()
    (d / "tmp").mkdir()
    (d / "tmp" / "x.py").write_text("x")
    _age(d, 2 * 86400)
    monkeypatch.setattr(SK, "_busy_roots", lambda: {os.path.realpath(str(d))})
    SK.sweep()
    assert (d / "tmp" / "x.py").exists()
    monkeypatch.setattr(SK, "_busy_roots", lambda: set())
    monkeypatch.setenv("MH_TEMP_CLEAN", "0")
    SK.sweep()
    assert (d / "tmp" / "x.py").exists()
    monkeypatch.setenv("MH_TEMP_CLEAN", "1")
    SK.sweep()
    assert not (d / "tmp").exists()


def test_over_the_limit_frees_temp_then_undo_and_never_outputs(monkeypatch):
    d = _own()
    (d / "tmp").mkdir()
    (d / "tmp" / "big.bin").write_bytes(b"0" * 200_000)
    (d / "result.pdf").write_bytes(b"1" * 50_000)
    _age(d, 20 * 60)                                       # 20 minutes: under the idle time, over IDLE_OVER
    calls = []
    monkeypatch.setattr(SK, "_trim_undo", lambda need: calls.append(("undo", need)) or 0)
    monkeypatch.setattr(SK, "_trim_window_cache", lambda need: calls.append(("cache", need)) or 0)
    monkeypatch.setenv("MH_STORAGE_LIMIT_GB", str(100_000 / 1024 ** 3))   # about 100 KB
    r = SK.sweep()
    assert not (d / "tmp" / "big.bin").exists()
    assert (d / "result.pdf").exists() and (d / "board_deck.pptx").exists()
    assert r["temp_files"] == 1
    monkeypatch.setenv("MH_STORAGE_LIMIT_GB", str(1_000 / 1024 ** 3))      # 1 KB: only outputs are left to delete
    r = SK.sweep()
    assert [c[0] for c in calls] == ["undo", "cache"] and r["over"] is True
    assert (d / "result.pdf").exists()


def test_no_limit_and_the_default_is_15_gb(monkeypatch):
    assert SK.limit_bytes() == 15 * 1024 ** 3
    monkeypatch.setenv("MH_STORAGE_LIMIT_GB", "0")
    assert SK.limit_bytes() == 0
    r = SK.sweep()
    assert r["over"] is False and r.get("total", 0) == 0          # no limit: the folder is not even measured


def test_temp_folders_a_dead_process_left_are_removed(tmp_path):
    live = TD.until_exit("mh_keeper_live_")
    dead = TD.until_exit("mh_keeper_dead_")
    outside = tmp_path / "not_temp"
    outside.mkdir()
    recs = TD.ledger()
    for r in recs:
        if r["d"] == dead:
            r["pid"] = 999_999_999                        # no such process
    recs.append({"d": str(outside), "pid": 999_999_999, "t": 0, "short": False})
    TD.ledger_rewrite(recs)
    r = SK.clean_stale_tempdirs()
    assert not os.path.isdir(dead) and os.path.isdir(live) and outside.is_dir()
    assert r["folders"] == 1
    assert {x["d"] for x in TD.ledger()} >= {live}
    assert dead not in {x["d"] for x in TD.ledger()}


def test_settings_actions(monkeypatch):
    from meshpool_harness.ui import account_api as SV
    with pytest.raises(ValueError):
        SV.set_storage_limit(0.5)
    r = SV.set_storage_limit(25)
    assert r["keeper"]["limit_gb"] == 25 and "swept" in r
    r = SV.set_temp_clean(False)
    assert r["keeper"]["auto"] is False
    assert "keeper" in SV.data_info() and "swept" in SV.clean_now()
