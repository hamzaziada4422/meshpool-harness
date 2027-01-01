"""Faults the standing hunt found, round 7: a command in a shell of its own over a file that is open in Office asks."""
from __future__ import annotations

import pytest
from test_hunt_b6 import budget, shared  # noqa: F401

from meshpool_harness.core import permrules as PR


def _open_plan(shared) -> None:  # noqa: F811
    for n in ("Plan.xlsx", "~$Plan.xlsx", "Budget 2027.xlsx", "~$Budget 2027.xlsx", "new.xlsx", "Old.xlsx"):
        (shared / n).write_bytes(b"x")


@pytest.mark.parametrize("cmd", [
    'sh -c "cp new.xlsx Plan.xlsx"', "bash -lc 'cp new.xlsx Plan.xlsx'", "/bin/cp new.xlsx Plan.xlsx", "\\cp new.xlsx Plan.xlsx",
    'bash -c "/usr/bin/cp new.xlsx Plan.xlsx"', 'env X=1 sh -c "mv new.xlsx Plan.xlsx"', "sudo -u me timeout 5 bash -c 'cp new.xlsx Plan.xlsx'",
    "bash -c \"bash -c 'cp new.xlsx Plan.xlsx'\"", 'bash -c "bash -c \\"cp new.xlsx Plan.xlsx\\""', "sh -c '\ncp new.xlsx Plan.xlsx\n'",
    "echo Plan.xlsx | xargs cp new.xlsx", "echo new.xlsx | xargs -I{} sh -c 'cp {} Plan.xlsx'", "cd . && (sh -c 'cp new.xlsx Plan.xlsx')",
    "find . -name new.xlsx -exec sh -c 'cp \"$1\" Plan.xlsx' _ {} \\;", "eval 'cp new.xlsx Plan.xlsx'", "sh -c 'cat new.xlsx > Plan.xlsx'",
    'cmd /c "copy /y new.xlsx Plan.xlsx"', "cmd.exe /c copy new.xlsx Plan.xlsx", 'powershell -Command "Copy-Item new.xlsx Plan.xlsx"',
    "pwsh -NoProfile -c \"Get-Date; Move-Item new.xlsx Plan.xlsx -Force\"", "powershell -Command \"$wb.SaveAs('Plan.xlsx')\"",
    "bash -lc 'cp backup/Plan.xlsx .'", "bash -lc 'cp -t . backup/Plan.xlsx'", "bash -lc 'F=\"Plan.xlsx\"; cp new.xlsx \"$F\"'", "sh -c 'cp new.xlsx \"$1\"' _ Plan.xlsx",
    "bash -lc \"python3 - <<'PY'\np = 'Plan.xlsx'\nwb.save(p)\nPY\"", "bash -lc 'mv Plan.xlsx gone.xlsx'", "bash -lc 'dd if=new.xlsx of=Plan.xlsx'",
    "bash -lc 'soffice --headless --convert-to xlsx --outdir . Plan.xlsx'", "powershell -Command \"Copy-Item -Destination Plan.xlsx -Path new.xlsx\"",
    "cmd /c \"copy new.xlsx Plan.xlsx & echo ok\"", "bash -lc 'if true; then cp new.xlsx Plan.xlsx; fi'"])
def test_a_command_in_a_shell_of_its_own_over_an_open_file_asks(shared, cmd):  # noqa: F811
    _open_plan(shared)
    assert PR.open_office_write(cmd, shared) == "Plan.xlsx"
    assert PR.open_office_write(cmd.replace("Plan.xlsx", "Old.xlsx"), shared) == ""


def test_a_name_with_a_space_in_a_shell_of_its_own_asks_too(shared):  # noqa: F811
    _open_plan(shared)
    for cmd in ("sh -c 'cp new.xlsx \"Budget 2027.xlsx\"'", 'bash -c "cp new.xlsx \\"Budget 2027.xlsx\\""', "bash -lc 'cp new.xlsx Budget\\ 2027.xlsx'"):
        assert PR.open_office_write(cmd, shared) == "Budget 2027.xlsx", cmd


@pytest.mark.parametrize("cmd", [
    'sh -c "cat Plan.xlsx | wc -c"', "bash -lc 'unzip -l Plan.xlsx'", "bash -c 'ls -l Plan.xlsx && echo \"cp\"'", 'echo "cp"; cat Plan.xlsx',
    "grep 'mv ' Plan.xlsx", "sh -c \"grep 'mv ' Plan.xlsx\"", 'echo "cp new.xlsx Plan.xlsx"', "echo sh -c 'cp new.xlsx Plan.xlsx'",
    'cmd /c "type Plan.xlsx"', 'powershell -Command "Get-Content Plan.xlsx"', "powershell -Command \"Get-Item Plan.xlsx | Select-Object name\"",
    "bash -lc 'cp Plan.xlsx /tmp/copy.xlsx'", "bash -lc 'cp -p Plan.xlsx backup/ 2>/dev/null'", "bash -lc 'md5sum Plan.xlsx > sums.txt'",
    "bash -lc \"python3 - <<'PY'\nimport openpyxl\nprint(openpyxl.load_workbook('Plan.xlsx').sheetnames)\nPY\"", "bash -lc 'cp new.xlsx Out.xlsx && ls Plan.xlsx'",
    "sh -c 'cp \"Budget 2027.xlsx\" \"Old Budget 2027.xlsx\"'", "bash -lc 'soffice --headless --convert-to pdf Plan.xlsx'", "bash -lc 'dd if=Plan.xlsx of=b.xlsx'",
    'powershell -Command "Import-Excel Plan.xlsx | Out-File rows.txt"', "powershell -Command \"Copy-Item -Path Plan.xlsx -Destination p.xlsx -Force\"",
    'cmd /c "dir Plan.xlsx & ren a.txt b.txt"', 'cmd /c "copy /y Plan.xlsx old.xlsx"',
    "sh -c 'python3 read.py Plan.xlsx 2>/dev/null'", "sh run.sh Plan.xlsx", "bash -c 'cp a.csv b.csv'", "ls /bin/cpio Plan.xlsx"])
def test_a_shell_of_its_own_that_only_reads_asks_nothing(shared, cmd):  # noqa: F811
    _open_plan(shared)
    assert PR.open_office_write(cmd, shared) == ""
