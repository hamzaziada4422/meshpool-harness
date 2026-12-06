"""docs/dev/FLAGS.md lists every MH_ setting the code reads (polish brief, Phase 3). A new setting means rerunning
`python3 testkit/flags_doc.py` and, if the code has no comment for it, adding a line to testkit/flag_notes.json."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_flags_page_is_current():
    r = subprocess.run([sys.executable, str(ROOT / "testkit" / "flags_doc.py"), "--check"], capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Not described yet" not in (ROOT / "docs" / "dev" / "FLAGS.md").read_text(encoding="utf-8")
