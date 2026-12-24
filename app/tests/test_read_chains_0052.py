"""Reads in a chain need no question (0.0.52, UXALLOW 8): "ls; head a.csv" and "cat a.csv | wc -l" asked although each
part alone does not. Every part is judged alone; anything that writes, leaves the folder, goes online or cannot be read
for certain still asks. And the time a person takes over a card is not taken from a quick answer (UXALLOW 9)."""
from __future__ import annotations

import os
import time

import pytest

from meshpool_harness.agent import core
from meshpool_harness.core import permrules as PR


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_SANDBOX_AUTO", "0")
    for k in ("MH_ALLOW", "MH_DENY", "MH_ASK"):
        monkeypatch.delenv(k, raising=False)
    d = tmp_path / "Work docs"
    (d / "sub").mkdir(parents=True)
    for n in ("a.csv", "sales 2026.csv", "sub/b.csv"):
        (d / n).write_text("1\n")
    if os.name != "nt":
        (d / "away").symlink_to("/etc")
    return d


READS = ["ls; head a.csv", "ls && head 'sales 2026.csv'", "cat a.csv | wc -l", "ls -la\nhead -5 a.csv", "cat a.csv 2>/dev/null | head -3",
         "cd sub && ls; cat ../a.csv | sort | uniq -c", "sed -n '1,5p' a.csv; wc -l < a.csv", "cat a.csv || ls", "echo Files; ls"]
ASKS = ["ls; rm a.csv", "ls && echo x > a.csv", "cat a.csv | tee b", "cat a.csv > b.csv", "ls; tail a.csv >> b", "ls; cat a.csv &> b", "ls; echo x >| a.csv",
        "ls; cat /etc/passwd", "ls; cat ../x", "ls; cat away/passwd", "ls; cat ~/.ssh/id_rsa", "ls; cat $HOME/x", "ls; cat ~-/x", "ls; cat .*/x",
        "ls; cat {/etc/passwd,a.csv}", "ls; cat </etc/passwd", "ls; cat a.csv</etc/passwd", "ls; cd /etc; cat passwd", "ls; cd ..; cat x",
        "cat a.csv | sh", "ls | xargs rm", "ls & rm a.csv", "ls; (rm a.csv)", "ls; { rm a.csv; }", "ls; echo `rm a.csv`", 'ls; echo "$(rm a.csv)"',
        "ls; cat <(rm a.csv)", "ls \\\n; rm a.csv", "ls #\nrm a.csv", "ls;\rrm a.csv", "ls; cat 'a", "ls; curl https://website.invalid/x", "ls; python3 x.py", "ls; ./ls",
        "ls; find . -delete", "ls; find . -exec rm {} +", "ls; sort -oa.csv a.csv", "ls; sed -i s/a/b/ a.csv", "ls; sed '1e id' a.csv", "ls; sed -ne '1e id' a.csv",
        "ls; sed -n '1r /etc/passwd' a.csv", "ls; sed '1w out' a.csv", "ls; sed 's/a/b/e' a.csv", "cat a.csv | file -f -", "ls | sort --files0-from=-",
        "ls; git log --output=x", "ls; X=1 cat a.csv"]


def _asks(folder, tool, args) -> bool:
    asked = []
    a = core.Agent(str(folder), mode="ask", approve=lambda *x, **k: asked.append(x) or ("no", ""))
    ok = a._permit(tool, args)[0]
    assert ok is not bool(asked)
    return bool(asked)


@pytest.mark.parametrize("cmd", READS)
def test_a_chain_of_reads_needs_no_question(folder, cmd):
    assert not _asks(folder, "exec_command", {"cmd": cmd}) and not _asks(folder, "bash", {"command": cmd})


@pytest.mark.parametrize("cmd", ASKS)
def test_a_chain_that_hides_anything_else_still_asks(folder, cmd):
    assert _asks(folder, "exec_command", {"cmd": cmd})


@pytest.mark.parametrize("cmd", ["cat {/etc/passwd,a.csv}", "cat </etc/passwd", "sed '1e id' a.csv", "sed -n '1r /etc/passwd' a.csv", "./cat a.csv", "file -f a.csv"])
def test_one_command_that_reads_elsewhere_or_runs_something_asks_too(folder, cmd):
    """Each of these ran without a question before: the shell opens or runs more than the words that were checked."""
    assert _asks(folder, "bash", {"command": cmd})


def test_a_chain_run_in_a_folder_outside_asks(folder):
    assert _asks(folder, "exec_command", {"cmd": "ls; head passwd", "workdir": "/etc"})
    assert not PR.safe_read_chain("ls; head passwd", folder, "/etc")


@pytest.mark.parametrize("tool,args,way", [("bash", {"command": "make all"}, "_permit"), ("bash", {"command": "rm -rf /"}, "_permit_skip"),
                                           ("write_file", {"path": ".meshpool/hooks.json", "content": "{}"}, "_permit")])
def test_the_time_on_a_card_is_given_back_to_a_quick_answer(folder, tool, args, way):
    def slow(*a, **k):
        time.sleep(0.6)
        return "yes", ""
    a = core.Agent(str(folder), mode="ask", approve=slow)
    end = a.pace_deadline = time.time() + 25
    getattr(a, way)(tool, args)
    assert 0.5 < a.pace_deadline - end < 5
    a.pace_deadline = 0.0
    getattr(a, way)(tool, args)
    assert a.pace_deadline == 0.0                            # no quick limit: none is made up
