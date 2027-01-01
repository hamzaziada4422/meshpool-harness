"""Faults the standing hunt found, round 7: a command in a shell of its own over a file that is open in Office asks."""
from __future__ import annotations

import shlex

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
    "sh -c 'mv new.xlsx \"Budget 2027.xlsx\"'", "bash -lc 'pandoc a.md -o \"Budget 2027.xlsx\" -t docx'", "bash -lc 'tee Old.xlsx \"Budget 2027.xlsx\" < new.xlsx'",
    "powershell -Command \"Move-Item new.xlsx 'Budget 2027.xlsx' -Force\"", 'cmd /c move /y new.xlsx "Budget 2027.xlsx"', "sh -c 'mv \"Budget 2027.xlsx\" gone.xlsx'"])
def test_an_open_name_with_a_space_after_another_name_asks(shared, cmd):  # noqa: F811
    """What a command writes is looked at one name a line: the line before is no beginning of a longer name."""
    _open_plan(shared)
    assert PR.open_office_write(cmd, shared) == "Budget 2027.xlsx"
    assert PR.open_office_write(cmd.replace("Budget 2027.xlsx", "Old Budget 2027.xlsx"), shared) == ""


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


# ---------- Python over a workbook that is open in Office: only what it writes asks ------------------------------------------------------------
NAMES = ["Open 2027.xlsx", "Plan (v2).xlsx", "ميزانية 2027.xlsx", "Paul's offer.xlsx"]


@pytest.fixture
def opened(tmp_path):
    (tmp_path / "To do").mkdir()
    for n in (*NAMES, "Plan.xlsx", "To do/Open 2028.xlsx"):
        (tmp_path / n).write_bytes(b"x")
        (tmp_path / n).with_name("~$" + n.split("/")[-1]).write_bytes(b"x")
    return tmp_path


def _fed(code, args="", more=""):
    return f"python3 - {args}<<'PY'{more}\nimport sys, os, shutil, openpyxl\nimport pandas as pd\n{code}\nPY"


READS = [
    lambda n: "python3 -c " + shlex.quote(f'import pandas as pd; pd.read_excel("{n}").to_excel("out.xlsx")'),
    lambda n: _fed(f'df = pd.read_excel("{n}", sheet_name="A")\ndf.to_excel("out.xlsx", index=False)\nprint(f"{{len(df)}} rows")', more=" > log.txt"),
    lambda n: _fed(f'src = "{n}"\npd.read_excel(src).to_csv("out.csv")\nprint("read", src)'),
    lambda n: _fed(f'wb = openpyxl.load_workbook("{n}")\nwb.save("out.xlsx")'),
    lambda n: _fed(f'with pd.ExcelWriter("out.xlsx") as w:\n    pd.read_excel("{n}").to_excel(w, sheet_name="A")'),
    lambda n: _fed(f'd = open("{n}", "rb").read()\nopen("out.xlsx", "wb").write(d)\nshutil.copy("{n}", "copy.xlsx")'),
    lambda n: _fed('pd.read_excel(sys.argv[1]).to_excel("out.xlsx")', shlex.quote(n) + " "),
    lambda n: f'cat > s.py <<\'PY\'\nimport pandas as pd\npd.read_excel("{n}").to_excel("out.xlsx")\nPY\npython3 s.py',
    lambda n: f"ls -l {shlex.quote(n)}; cd . && " + _fed(f'pd.read_excel("{n}").to_excel("out.xlsx")'),
    lambda n: "bash -lc " + shlex.quote(_fed(f'pd.read_excel("{n}").to_excel("out.xlsx")')),
]
WRITES = [
    lambda n: _fed(f'pd.read_excel("{n}").to_excel("{n}")'),
    lambda n: _fed(f'p = "{n}"\nwb = openpyxl.load_workbook(p)\nwb.save(p)'),
    lambda n: _fed(f'pd.read_excel("{n}").to_excel("t.xlsx")\nos.replace("t.xlsx", "{n}")'),
    lambda n: _fed(f'pd.read_excel("{n}").to_excel("t.xlsx")\nshutil.move("t.xlsx", dst="{n}")'),
    lambda n: _fed(f'with pd.ExcelWriter("{n}", mode="a") as w:\n    pd.read_excel("new.xlsx").to_excel(w)'),
    lambda n: _fed(f'pd.read_excel("{n}").to_excel("out.xlsx")\nopen("{n}", "wb").write(b"")'),
    lambda n: _fed(f'pd.read_excel("{n}").to_excel("out.xlsx")\nfix("{n}")'),
    lambda n: _fed(f'pd.read_excel("{n}").to_excel("out.xlsx")') + f"\nmv out.xlsx {shlex.quote(n)}",
    lambda n: _fed(f'pd.read_excel("{n}").to_excel("out.xlsx")', more=f" > {shlex.quote(n)}"),
    lambda n: "bash -lc " + shlex.quote(_fed(f'pd.read_excel("{n}").to_excel("t.xlsx")') + f"\ncp t.xlsx {shlex.quote(n)}"),
    lambda n: f"sh -c 'python3 -c \"print(1)\"; cp new.xlsx \"$1\"' _ {shlex.quote(n)}",
    # the target is not spelled out
    lambda n: _fed(f'pd.read_excel("{n}").to_excel(sys.argv[1])'),
    lambda n: _fed(f'x = "a"\npd.read_excel("{n}").to_excel(f"{{x}}.xlsx")'),
    lambda n: _fed(f'import glob\nwb = openpyxl.load_workbook("{n}")\nfor f in glob.glob("*.xlsx"): wb.save(f)'),
    lambda n: _fed(f'pd.read_excel("{n}").to_excel("out.xlsx")\nshutil.copy("{n}", "To do")'),
    lambda n: _fed(f'import shutil as sh\npd.read_excel("{n}").to_excel("t.xlsx")\nsh.copy("t.xlsx", sys.stdin.readline())'),
    lambda n: _fed(f'import subprocess\npd.read_excel("{n}").to_excel("out.xlsx")\nsubprocess.run(["make"])'),
    lambda n: _fed(f'pd.read_excel("{n}").to_excel("out.xlsx"'),
]


@pytest.mark.parametrize("name", NAMES)
def test_python_that_reads_an_open_workbook_and_writes_another_asks_nothing(opened, name):
    for make in READS:
        assert PR.open_office_write(make(name), opened) == "", make(name)


@pytest.mark.parametrize("name", NAMES)
def test_python_that_writes_the_open_workbook_or_does_not_say_what_it_writes_asks(opened, name):
    for make in WRITES:
        assert PR.open_office_write(make(name), opened) == name, make(name)


def test_python_over_an_open_workbook_without_a_space_asks_as_before(opened):
    for make in [*READS[:6], *READS[7:], *WRITES]:
        assert PR.open_office_write(make("Plan.xlsx"), opened) == "Plan.xlsx", make("Plan.xlsx")


def test_python_that_reads_from_a_folder_and_writes_the_same_name_here_asks_nothing(opened):
    read = 'wb = openpyxl.load_workbook("To do/Open 2028.xlsx")\nwb.save("%s")'
    assert PR.open_office_write(_fed(read % "Open 2028.xlsx"), opened) == ""
    assert PR.open_office_write(_fed(read % "To do/Open 2028.xlsx"), opened) == "Open 2028.xlsx"
    assert PR.open_office_write("cd 'To do' && " + _fed(read.replace("To do/", "") % "Open 2028.xlsx"), opened) == "Open 2028.xlsx"
