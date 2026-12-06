"""The launch-counting tools behind docs/dev/office-audit-dec-2026.md (testkit/office_launches) parse and carry no
paths from the machine they were written on, so the before/after measurements can be rerun anywhere on Linux."""
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[2] / "testkit" / "office_launches"


def test_scripts_parse():
    if not shutil.which("bash"):
        pytest.skip("no bash")
    for f in ("measure.sh", "mon.sh", "scenarios.sh", "shim/soffice"):
        assert subprocess.run(["bash", "-n", str(HERE / f)]).returncode == 0, f
    for f in ("count.py", "mcp_client.py"):
        compile((HERE / f).read_text(encoding="utf-8"), f, "exec")


def test_no_machine_paths():
    for f in HERE.rglob("*"):
        if f.is_file():
            text = f.read_text(encoding="utf-8", errors="replace")
            assert "scratchpad" not in text and "/home/user" not in text, f
