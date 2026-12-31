"""PR 6, review round 4: the figure check (row K35 of scenarios-pr6.md). In a file of its own, because it stands on helpers of the rebuilt check.
A stand-in for the checking model; no network."""
import pytest

from tests import test_found_a1 as A1
from tests.test_found_fix2 import _env  # noqa: F401
from tests.test_found_fix3 import CSV, MISSING, bash, told


@pytest.mark.parametrize("find", ["sorted(glob.glob('/home/u/Downloads/*.xlsx'))[-1]", "max(pathlib.Path('/home/u/Downloads').glob('*.xlsx'), key=os.path.getmtime)"], ids=["glob", "Path.glob"])
def test_their_newest_download_turned_into_a_table_is_theirs(tmp_path, find):
    """New on this branch: right figures "are not in your files", because the script that converts the person's file names it by a pattern."""
    (tmp_path / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    code = f"import glob, os, pathlib, pandas as pd\nf = {find}\npd.read_excel(f).to_csv('bank.csv', index=False)"
    line = told(tmp_path, [bash(f"python3 - <<'E'\n{code}\nE", "saved")], lambda r: (r / "bank.csv").write_text(CSV), made=["bank.csv"], lines=A1.BOOK)
    assert MISSING not in line, line
