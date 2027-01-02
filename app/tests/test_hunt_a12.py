"""The standing hunt, round 12, fixer A: dashes in files, a PDF made again, names with a curly apostrophe, @ and the lines of a long output."""
import os
import re
import time

import pytest


# ---- an en dash that says "to" ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("said,want", [
    ("Mon–Fri 9–5", "Mon-Fri 9-5"), ("January–March 2027", "January-March 2027"), ("Q1–Q3, A4–A15", "Q1-Q3, A4-A15"),
    ("الأحد–الخميس ١٠ ص – ٦ م", "الأحد-الخميس ١٠ ص-٦ م"), ("10 am – 6 pm – closed on Friday", "10 am-6 pm, closed on Friday"),
    ("5% – 7%, EGP 500 – EGP 700, 500 ج.م – 700 ج.م, $900k – $1.2m", "5%-7%, EGP 500-EGP 700, 500 ج.م-700 ج.م, $900k-$1.2m"),
    ("كتالوج متجر ريحان – يناير ٢٠٢٧", "كتالوج متجر ريحان، يناير ٢٠٢٧"),
    # as before
    ("The plan — a good one – holds", "The plan, a good one, holds"), ("2025 – 2029, 10—15", "2025-2029, 10-15"), ("The end –\nnext", "The end\nnext"),
    ("We hired 5 people – 10 people left", "We hired 5 people, 10 people left"), ("Sold 20 units – 25 units are left", "Sold 20 units, 25 units are left"),
    ("5 kg – 10 kg, 3 USD – 5 USD, 5 كم – 7 كم", "5 kg-10 kg, 3 USD-5 USD, 5 كم-7 كم"), ("من 500 ج.م – 700 ج.م.", "من 500 ج.م-700 ج.م."), ("بعنا ٥ صواني – ٧ صواني بقيت", "بعنا ٥ صواني، ٧ صواني بقيت"),
    ("12 trays – 3 trays were broken", "12 trays, 3 trays were broken"), ("Up in 2025 – in 2026 it fell", "Up in 2025, in 2026 it fell"),
    ("Box 5 kg – 10 cm high", "Box 5 kg, 10 cm high"), ("5% — 7%", "5%, 7%"), ("متجر — Lotus", "متجر, Lotus"),
])
def test_a_range_in_a_file_stays_a_range(said, want):
    from meshpool_harness.assistant import dashless
    assert dashless(said) == want


def test_opening_hours_in_a_word_file_made_from_markdown(tmp_path, monkeypatch):
    import docx
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.chdir(tmp_path)
    assert not OM.make_document("# Hours\n\nOpen Mon–Fri, 10 am – 6 pm.\n", "hours.docx")[1]
    assert "Open Mon-Fri, 10 am-6 pm." in [p.text for p in docx.Document(tmp_path / "hours.docx").paragraphs]


# ---- a lost file, and a folder of the same name that was removed -----------------------------------------------------------------------
@pytest.mark.parametrize("path, command, gone", [
    ("out/a.png", "rm -rf tmp/out", False), ("out/a.png", "rm tmp/out/*.png", False), ("out/a.png", "rm -rf /srv/other/out", False),
    ("out/a.png", "mv tmp/out old", False), ("out/a.png", "python -c \"import shutil; shutil.rmtree('tmp/out')\"", False),
    ("out/a.png", "rm -rf out", True), ("out/a.png", "rm -rf ./out/", True), ("out/a.png", "rm -rf /srv/chat/out", True), ("out/a.png", "rm -rf $PWD/out", True),
    ("out/a.png", "cd .. && rm -rf chat/out", True), ("a/out/a.png", "cd a && rm -rf out", True), ("tmp/out/a.png", "rm -rf tmp/out", True),
    ("tmp/out/a.png", "rm -rf tmp", True), ("/srv/x/out/a.png", "rm -rf /srv/x/out", True)])
def test_a_folder_that_was_removed_is_known_by_its_path(path, command, gone):
    from meshpool_harness.core import deliver as DL
    assert DL._removed(path, command, "/srv/chat") is gone


# ---- the same call again ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("tool, told", [
    ("mcp__meshpool-office__convert_document", False), ("mcp__meshpool-office__make_pdf", False), ("mcp__meshpool-office__edit_office_file", False),
    ("mcp__gmail__send_message", True), ("mcp__my-office__create_invoice", True), ("mcp__office__convert_document", True),
    ("mcp__meshpool-office-365__send_mail", True), ("mcp__calendar__get_event", False)])
def test_a_pdf_made_again_is_no_duplicate_booking(tmp_path, tool, told):
    from meshpool_harness.agent import core
    from meshpool_harness.agent import mcp_assist as MA
    a = core.Agent(str(tmp_path), mode="auto")
    args = {"path": "Quote.docx", "to": "pdf"}
    assert a._repeat_note(tool, args, True) == "" and a._repeat_note(tool, args, True) == (MA.REPEAT if told else "")


@pytest.mark.parametrize("tool, steps, told", [
    ("edit_office_file", [{"op": "add_row", "table": 1, "values": ["Mug", "3"]}], True), ("edit_office_file", [{"op": "set_cell"}, {"op": "insert_rows", "row": 3}], True),
    ("edit_office_file", [{"op": "insert_after"}], True), ("edit_office_file", [{"op": "append_paragraph"}], True), ("edit_office_file", [{"op": "delete_rows"}], True),
    ("add_slides", None, True), ("edit_office_file", [{"op": "set_cell", "cell": "A1"}, {"op": "replace_text"}, {"op": "set_table_cell"}], False),
    ("make_document", None, False), ("edit_office_file", "[]", False)])
def test_a_row_or_a_slide_added_again_is_told(tmp_path, tool, steps, told):
    from meshpool_harness.agent import core
    from meshpool_harness.agent import mcp_assist as MA
    a, tool = core.Agent(str(tmp_path), mode="auto"), "mcp__meshpool-office__" + tool
    args = {"path": "q.docx", "operations": steps}
    assert a._repeat_note(tool, args, True) == "" and a._repeat_note(tool, args, True) == (MA.REPEAT if told else "")


# ---- commands: the counts of a long output ---------------------------------------------------------------------------------------------
@pytest.fixture
def ws(tmp_path, monkeypatch):
    from meshpool_harness.core import tools as T
    monkeypatch.setenv("MH_EXEC_MIN_S", "1")
    monkeypatch.setenv("MH_SANDBOX", "off")
    (tmp_path / "proj").mkdir()
    w = T.Workspace(str(tmp_path / "proj"), str(tmp_path / "run"))
    yield w
    T._kill_sessions(w._xs())


PRINT = "python3 -u -c \"import sys; [sys.{}.write('line %d ' % i + 'é' * {} + chr(10)) for i in range({})]\""


def _counts(out):
    lines = re.search(r"Total output lines: (\d+)", out)
    return int(re.search(r"Original token count: (\d+)", out)[1]), int(lines[1]) if lines else None, int(re.search(r"…(\d+) chars truncated…", out)[1])


@pytest.mark.parametrize("sessions", ["1", "0"])
@pytest.mark.parametrize("stream, wide, n", [("stdout", 80, 10002), ("stderr", 80, 10002), ("stdout", 80, 3000), ("stdout", 5, 100000)])
def test_the_lines_of_a_very_long_output_are_all_counted(ws, monkeypatch, sessions, stream, wide, n):
    monkeypatch.setenv("MH_EXEC_SESSIONS", sessions)
    monkeypatch.setenv("MH_EXEC_MIN_S", "60")
    body = "".join(f"line {i} " + "é" * wide + "\n" for i in range(n))
    tokens, lines, cut = _counts(ws.exec_command(PRINT.format(stream, wide, n)))
    assert abs(lines - n) <= 1 and abs(tokens - len(body.encode()) / 4) < 2 and abs(cut + 7500 - len(body)) < 3000     # stderr stands after a line end


def test_the_lines_a_running_command_printed_between_two_looks_are_all_counted(ws):
    ws.exec_command("sleep 1.5; " + PRINT.format("stdout", 80, 30000) + "; sleep 20", yield_time_ms=250)
    tokens, lines, _ = _counts(ws.write_stdin(1, yield_time_ms=6000))
    assert lines == 30000 and tokens > 1_200_000
    assert "Original token count: 0\n" in ws.write_stdin(1, yield_time_ms=1000)              # not counted twice


# ---- Ctrl+C in a running command -------------------------------------------------------------------------------------------------------
def _ready(ws, n):
    """Until the program itself says so: a shell that still reads its start files, or a Python that starts, loses the signal."""
    end = time.time() + 30
    while "ready" not in ws._xs()[n]["bufs"]["out"].text():
        assert time.time() < end, "it did not start"
        time.sleep(0.02)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
@pytest.mark.parametrize("tty", [True, False])
@pytest.mark.parametrize("cmd", [
    "python3 -u -c \"import time; print('ready')\nwhile 1: time.sleep(.2)\"",
    "sleep 300 & echo ready; sleep 301",                                                                # a child in the background doesn't hear it
    "python3 -u -c \"import signal, time; signal.signal(signal.SIGINT, signal.SIG_IGN); print('ready')\nwhile 1: time.sleep(.2)\""])
def test_ctrl_c_ends_the_command_and_nothing_else(ws, monkeypatch, tty, cmd):
    from meshpool_harness import proctree
    monkeypatch.setattr(type(ws)._interrupt, "__defaults__", (1.0,))
    ws.exec_command("sleep 300", yield_time_ms=250, tty=True)
    ws.exec_command(cmd, yield_time_ms=250, tty=tty)
    _ready(ws, 2)
    first, second = ws._xs()[1]["p"], ws._xs()[2]["p"]
    out = ws.write_stdin(2, "\x03")
    assert "Process exited with code" in out and "running with session ID" not in out
    assert not proctree.group_members(second.pid) and first.poll() is None and list(ws._xs()) == [1]


@pytest.mark.skipif(os.name == "nt", reason="POSIX signals")
def test_ctrl_c_lets_a_server_close_and_shows_what_it_said(ws):
    ws.exec_command("python3 -u -c \"import time\ntry:\n  print('ready')\n  while 1: time.sleep(.2)\nexcept KeyboardInterrupt: time.sleep(1); print('saved and closed')\"", yield_time_ms=250)
    _ready(ws, 1)
    assert "saved and closed" in ws.write_stdin(1, "\x03")


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_ctrl_c_is_answered_when_all_of_it_has_ended(ws, monkeypatch):
    import threading

    from meshpool_harness import proctree
    from meshpool_harness.core import tools as T
    monkeypatch.setattr(type(ws)._interrupt, "__defaults__", (0.3,))
    ws.exec_command("sleep 300 & echo ready; sleep 301", yield_time_ms=250)
    _ready(ws, 1)
    p, end_it = ws._xs()[1]["p"], T._kill_tree
    monkeypatch.setattr(T, "_kill_tree", lambda p: threading.Timer(0.5, end_it, [p]).start())      # the system takes its time over it
    assert "Process exited with code" in ws.write_stdin(1, "\x03")
    assert not proctree.group_members(p.pid)


def test_other_text_is_typed_as_it_is(ws):
    from meshpool_harness.core.tools import ToolError
    ws.exec_command("read a; echo got ${#a}; sleep 30", yield_time_ms=250, tty=True)
    out = ws.write_stdin(1, "ab\x03c\n", yield_time_ms=1500)
    assert "got 4" in out and "running with session ID 1" in out
    ws.exec_command("sleep 30", yield_time_ms=250)
    with pytest.raises(ToolError, match="tty: true"):
        ws.write_stdin(2, "yes\n")
    assert "running with session ID 2" in ws.write_stdin(2, "", yield_time_ms=1000)


def test_ctrl_c_on_windows_ends_the_tree(ws, monkeypatch):
    from meshpool_harness.core import tools as T
    ws.exec_command("sleep 30", yield_time_ms=250)
    x, ended = ws._xs()[1], []
    monkeypatch.setattr(T, "_kill_tree", lambda p: (ended.append(p), p.kill()))
    monkeypatch.setattr(T, "os", type("nt", (), {"name": "nt", "environ": os.environ}))      # no killpg there
    ws._interrupt(x)
    assert ended == [x["p"]] and not x["th"].is_alive()


# ---- a cut result names only a tool there is ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("profile, plan, there", [("c171", False, False), ("c171", True, True), (None, False, True)])
def test_a_cut_result_names_read_file_only_when_the_chat_has_it(tmp_path, monkeypatch, profile, plan, there):
    from meshpool_harness.agent import core
    from meshpool_harness.hrouter import profiles as PROF
    from meshpool_harness.hrouter.route import Route
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    for v in ("MH_ENGINE_STYLE", "MH_HARNESS_PROFILE", "MH_PROFILE"):
        monkeypatch.delenv(v, raising=False)
    (tmp_path / "proj").mkdir()
    a = core.Agent(str(tmp_path / "proj"), mode="auto", emit=lambda e: None)
    for _ in range(2):                                                                       # and after the chat was cleared
        if profile:
            a.set_route(Route(spec="code.debug", family="code", sub="debug", base="code", profile=profile, settings=PROF.settings(profile)), "fix it")
        a.plan = plan
        names = [t["function"]["name"] for t in a._tool_schemas()]
        note = a.ws._cap("x" * 100_000, "mcp")
        assert ("read_file" in names) is there and ("read_file path=out_001_mcp.txt" in note) is there
        full = re.search(r"full output in (\S+?)\]", note)[1]
        assert open(full).read() == "x" * 100_000
        a.reset()
