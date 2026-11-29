"""The Windows installer's folder swap tries a rename again before it gives up (packaging/nsis/installer.nsi).

0.0.20 release build: the install test listed the install folder while the installer renamed it, the rename failed
and a fresh install rolled back (exit code 2). An antivirus scan of the files just unpacked holds them open the same
way on a user's computer."""
from __future__ import annotations

import re
from pathlib import Path

NSI = (Path(__file__).resolve().parents[2] / "packaging" / "nsis" / "installer.nsi").read_text(encoding="utf-8")


def _block(start: str, end: str) -> str:
    i = NSI.index(start)
    return NSI[i:NSI.index(end, i)]


def test_the_rename_function_retries_a_bounded_number_of_times_and_reports_failure():
    fn = _block("Function MpRename", "FunctionEnd")
    assert re.search(r"Rename \$0 \$1", fn)
    assert re.search(r"IntCmp \$2 (\d+) mp_rename_failed", fn)
    assert int(re.search(r"IntCmp \$2 (\d+)", fn).group(1)) * 500 <= 30_000      # no more than 30 s per folder
    assert "Sleep 500" in fn and "SetErrors" in fn
    assert fn.index("Pop $2", fn.index("mp_rename_failed:")) < fn.index("SetErrors")   # Pop does not clear it


def test_every_folder_swap_goes_through_the_retrying_rename():
    swap = _block("!macro MP_SWAP N", "!macroend")
    assert swap.count("Call MpRename") == 2
    assert not re.search(r"^\s*Rename ", swap, re.M)
    assert '${If} $R9 != "1"' in swap.splitlines()[1]          # after one failure the rest are not tried
