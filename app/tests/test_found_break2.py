"""PR 6, breaker, round 2: cases the scenario table did not have (rows K14 to K22 of scenarios-pr6.md). What fails here is a finding of
the review, not a broken test. Rules, stand-ins, a scripted checking model and Chromium only; no network, no model."""
import json
import os
import random
import threading
from types import SimpleNamespace

import pytest

from meshpool_harness.agent import honesty as H, look as LK
from tests import test_found_a1 as A1
from tests.test_found_a1 import BOOK, honest, memo
from tests.test_found_b3 import LAST, drawn, pg, reply  # noqa: F401

SAID = "\n".join(BOOK)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(A1.ocr, "available", lambda: False)
    H.new_turn()


def told(root, calls=(), made=(), lines=BOOK):
    """What the reply says about Club accounts.docx, made in a turn that ran `calls`: (tool, arguments, output)."""
    (root / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    msgs = [{"role": "user", "content": "Make the accounts from it"}]
    for i, (tool, args, out) in enumerate(calls):
        msgs += [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {
            "name": tool, "arguments": json.dumps(args, ensure_ascii=False)}}]}, {"role": "tool", "tool_call_id": f"c{i}", "content": out}]
    doc = memo(root / "Club accounts.docx", lines)
    H.new_turn()
    return H.verify_turn(root, [str(doc), *(str(root / m) for m in made)], msgs, "Here.", chat=honest)["line"]


# ---------- K14: their file, turned into another kind by a command ----------------------------------------------------------------
@pytest.mark.parametrize("cmd, made", [("iconv -f cp1256 -t utf-8 ~/Downloads/old.csv > bank.csv", "bank.csv"), ("pdftotext ~/Downloads/statement.pdf - > bank.txt", "bank.txt"),
                                       ("cat ~/Downloads/bank.csv > bank.csv", "bank.csv")])
def test_their_file_saved_again_with_a_redirect_is_still_theirs(tmp_path, cmd, made):
    """Main says nothing: a table in the folder is a source, whoever saved it there."""
    rows = "\n".join(f'"{x}"' for x in BOOK) if made.endswith(".csv") else SAID      # a comma in a cell is quoted, as every program writes it
    (tmp_path / made).write_text(rows, encoding="utf-8")
    assert told(tmp_path, [("bash", {"command": cmd}, "")], [made]) == ""


# ---------- K16: the agent's own output is no source --------------------------------------------------------------------------------
@pytest.mark.parametrize("calls", [
    [("bash", {"command": "python3 -c \"from pathlib import Path; Path('/tmp/sums.txt').write_text('...')\""}, ""), ("bash", {"command": "cat /tmp/sums.txt"}, SAID)],
    [("bash", {"command": "python3 - <<'E'\nout = '/tmp/sums.txt'\nf = open(out, 'w')\nE"}, ""), ("bash", {"command": "cat /tmp/sums.txt"}, SAID)],
    [("mcp__excel__read_data_from_excel", {"filepath": "/x/Club accounts.docx"}, SAID)],
    [("mcp__files__read_multiple_files", {"paths": ["/x/Club accounts.docx"]}, SAID)]],
    ids=["write_text", "a name in a variable", "a connector reads the file itself", "a list of paths"])
def test_an_invented_figure_the_agent_reads_back_is_still_named(tmp_path, calls):
    """What a tool printed is no source, as on main."""
    assert "are not in your files" in told(tmp_path, calls)


@pytest.mark.parametrize("name", ["map.geojson", "package-lock.json"])
def test_thousands_of_numbers_of_a_program_acquit_nothing(tmp_path, name):
    """Main names the figure: a JSON file was no source there. Among 2,400 coordinates or version numbers any small figure is found."""
    r = random.Random(5)
    x = [[round(r.uniform(-9, 60), 4), round(r.uniform(-9, 60), 4)] for _ in range(1200)] if name == "map.geojson" else \
        {f"m{i}": f"{r.randint(0, 99)}.{r.randint(0, 99)}.{r.randint(0, 99)}" for i in range(3000)}
    (tmp_path / name).write_text(json.dumps(x), encoding="utf-8")
    assert "not in your files" in told(tmp_path, lines=["Nice had a margin of 31.6% and 47.3 staff hours"])


# ---------- K18: looking for sources ---------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes here")
def test_a_named_pipe_in_the_folder_does_not_hang_the_turn(tmp_path):
    """_is_source opens every file with an ending it does not know, and an open() of a pipe nobody writes to never comes back."""
    os.mkfifo(tmp_path / "control.pipe")
    t = threading.Thread(target=H._candidates, args=(tmp_path,), daemon=True)
    t.start()
    t.join(5)
    hangs = t.is_alive()
    if hangs:                                                # let the thread go
        os.close(os.open(tmp_path / "control.pipe", os.O_WRONLY | os.O_NONBLOCK))
    assert not hangs


def test_a_folder_of_scans_or_measurements_is_not_opened_file_by_file(tmp_path, monkeypatch):
    from meshpool_harness import docread_more as MORE
    for i in range(1500):
        (tmp_path / f"{i}.dcm").write_bytes(b"\0\1\2\3" * 10)
    opened, head = [], MORE.head_of
    monkeypatch.setattr(MORE, "head_of", lambda p, *a: opened.append(p) or head(p, *a))
    H._candidates(tmp_path)
    assert len(opened) <= 5 * H.MAX_CANDIDATES, len(opened)


# ---------- K20: two files of one name --------------------------------------------------------------------------------------------------
def test_a_look_at_one_report_is_no_look_at_the_other_of_the_same_name(tmp_path):
    a, b = tmp_path / "Lille/Report.docx", tmp_path / "Lyon/Report.docx"
    for p in (a, b):
        p.parent.mkdir()
        p.write_bytes(b"x")
    trace = [{"tool": "write_file", "ok": True}, {"tool": "mcp__meshpool_office__view_output", "ok": True, "path": "Lille/Report.docx"}]
    assert LK._unseen(SimpleNamespace(root=str(tmp_path), trace=trace), {"trace0": 0}, [a, b]) == [b]
