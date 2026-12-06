"""Deleting the agent's own scratch runs without a question, the way Claude Code's auto mode treats routine clean-up:
temp files and folders, the files and folders this chat made, caches and build output. The user's own files ask."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from meshpool_harness.agent import core as CORE  # noqa: E402
from meshpool_harness.core import permrules as PR  # noqa: E402


@pytest.fixture()
def proj(tmp_path):
    p = tmp_path / "proj"
    (p / "out").mkdir(parents=True)
    (p / "data.parquet").write_text("user data")
    made_dir = p / "scratch_run"
    made_dir.mkdir()
    made = set()
    for n in ("a.json", "b.json"):
        (made_dir / n).write_text("{}")
        made.add(os.path.realpath(made_dir / n))
    (p / "debug_tmp.py").write_text("print(1)")
    made.add(os.path.realpath(p / "debug_tmp.py"))
    tmp = Path(tempfile.mkdtemp(prefix="mh_scratch_test_"))
    (tmp / "x_1.csv").write_text("1")
    (tmp / "x_2.csv").write_text("2")
    (tmp / "nested").mkdir()
    yield p, made, tmp
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)


def test_scratch_deletes_run_unasked(proj):
    p, made, tmp = proj
    for cmd in ["rm -rf scratch_run", "rm -f debug_tmp.py", f"rm -f {tmp}/x_*.csv", f"rm -rf {tmp}/nested",
                f"find {tmp} -name '*.csv' -delete", f"rmdir {tmp}/nested",
                f"python3 -c \"import shutil; shutil.rmtree('{tmp}/nested')\"",
                f"python3 -c \"import os; os.remove('{tmp}/x_1.csv')\""]:
        assert PR.scratch_delete_ok(cmd, p, made=made), cmd
        assert PR.sandbox_auto_ok(cmd, p, made=made), cmd
    assert not CORE._destructive({"command": "rm -rf scratch_run"}, p, made)


def test_the_users_files_and_unclear_deletes_still_ask(proj):
    p, made, tmp = proj
    for cmd in ["rm data.parquet", "rm -rf out", "rm -rf .", "rm -rf /tmp/*",
                "find . -name '*.parquet' -delete", "python3 -c \"import shutil; shutil.rmtree(d)\"",
                "rm -rf $TMPDIR/x", "rm -rf ~/scratch", "sudo rm -rf scratch_run", "rm -rf scratch_run .git",
                "rm -f nothing_*.zzz"]:
        assert not PR.scratch_delete_ok(cmd, p, made=made), cmd
    assert CORE._destructive({"command": "rm -rf out"}, p, made)
    assert CORE._destructive({"command": "rm -rf scratch_run"}, p, set())   # without this chat's record: asks
