"""Room to finish (docs/plan/finance/brief-0.0.55.md, task 2). meshpool's gateway gives 16,384 tokens for thinking and answer
together, whatever is asked for. A long script then stopped in the middle, the call was thrown away and written again."""
import json
import os
import re
import threading
import time

import pytest

from meshpool_harness.agent import core, room
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import modelcaps as MC
from meshpool_harness.core.wire import close_arguments
from room_kit import Gateway

MODEL = "deepseek-v4.1-flash"
LONG = "The limit of the bank is tested on the last twelve months, so the second quarter matters more than the year. "


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test-key-123456")
    monkeypatch.setenv("MH_MODEL", MODEL)
    monkeypatch.setenv("MESHPOOL_CONTEXT_WINDOW", "1000000")        # the default model's; an address on this computer reads as small
    monkeypatch.setattr(MC, "_LEARNED", {})
    monkeypatch.setattr(MC, "_CACHE", {})
    monkeypatch.setattr(MC, "_DISK", {"path": None, "mtime": None})


def chat(tmp_path, monkeypatch, gw, known=False):
    monkeypatch.setenv("MESHPOOL_BASE_URL", gw.base)
    if known:                                      # the address is meshpool's: the profile says what it gives
        monkeypatch.setattr(MC, "_host", lambda base: "llm.meshpool.ai")
        monkeypatch.setattr(MC, "_local", lambda base: False)
    p = tmp_path / "work"
    p.mkdir(exist_ok=True)
    a = Agent(str(p), mode="auto", profile="work")
    a.events = []
    a.emit = a.events.append
    return a, p


def deck_script() -> str:
    """Twelve pages, with speaker notes, longer than one reply holds."""
    out = ["import os, sys", "sys.path.insert(0, os.environ['TMPDIR'])", "from deck import Deck",
           "d = Deck(colors={'main': '1F6F68', 'dark': '183A37', 'mark': 'C8553D'}, font='Calibri')",
           "d.cover('Harbour Foods can carry the loan at 3.4 times', 'Credit committee, June')"]
    for i in range(1, 12):
        out += [f"p = d.page('Point {i}: volume holds at {90 + i}% of budget', source='June accounts, page {i}', notes=(",
                *[f"    'Page {i}, note {j}. {LONG}'" for j in range(60)], "))",
                f"a, b = p.body.cols(3, 2)  # page {i}",
                f"p.bars(a, ['Q1', 'Q2', 'Q3'], {{'Budget': [10, 11, {12 + i}], 'Actual': [9, 10, {11 + i}]}}, title='Revenue, EUR million')",
                f"p.bullets(b, 'Price fell in month {i}', 'Volume held in month {i}')"]
    return "\n".join([*out, "d.save('Harbour credit.pptx')"])


def lbo_script() -> str:
    """Five tabs of live formulas, longer than one reply holds."""
    out = ["from openpyxl import Workbook", "wb = Workbook()", "wb.remove(wb.active)"]
    for tab in ("Assumptions", "Sources and uses", "Operating model", "Debt", "Returns"):
        out.append(f"ws = wb.create_sheet('{tab}')  # tab {tab}")
        for r in range(1, 160):
            row = [f"{tab} line {r}", r * 10, f"=B{r}*1.05", f"=C{r}*1.05", f"=SUM(B{r}:D{r})"]
            out.append(f"ws.append({row!r})  # {tab} {r}: grows five per cent a year")
    return "\n".join([*out, "wb.save('Harbour LBO.xlsx')"])


def check(kind, p):
    if kind == "deck":
        from pptx import Presentation
        slides = Presentation(p / "Harbour credit.pptx").slides
        assert len(slides) == 12 and "note 59" in slides[11].notes_slide.notes_text_frame.text
    else:
        from openpyxl import load_workbook
        wb = load_workbook(p / "Harbour LBO.xlsx")
        assert len(wb.sheetnames) == 5 and all(ws.max_row == 159 and ws["E159"].value == "=SUM(B159:D159)" for ws in wb)


ASK = {"deck": "Make a 12-page deck for the credit committee on Harbour Foods.", "lbo": "Build a five-tab LBO workbook for Harbour Foods."}
SCRIPT = {"deck": deck_script, "lbo": lbo_script}


@pytest.mark.parametrize("kind", ["deck", "lbo"])
def test_told_its_room_the_model_writes_in_parts_from_the_first_try(tmp_path, monkeypatch, kind):
    gw = Gateway(SCRIPT[kind](), f"The {kind} is ready.", says="length")
    a, p = chat(tmp_path, monkeypatch, gw, known=True)
    out = a.send(ASK[kind])
    gw.close()
    assert len("\n".join(gw.lines)) > 16384 * 4
    assert gw.cut == 0 and max(gw.used) < 16384                     # not one call was too long
    assert "ready" in out
    check(kind, p)


@pytest.mark.parametrize("says", ["length", "nothing", "closes"])
@pytest.mark.parametrize("kind", ["deck", "lbo"])
def test_a_limit_nobody_knew_of_costs_no_work(tmp_path, monkeypatch, kind, says):
    """An endpoint of the person's own, or a limit lower than we think: the first call is cut, and goes on from its last line."""
    gw = Gateway(SCRIPT[kind](), f"The {kind} is ready.", says=says)
    a, p = chat(tmp_path, monkeypatch, gw)
    if says == "closes":                                            # without a word at all it takes one earlier reply to know
        MC.learn(gw.base, MODEL, reply_room=(16384, round(time.time()), True))
        monkeypatch.setattr(room, "SMALL", 0)                       # and the model was not told
    out = a.send(ASK[kind])
    gw.close()
    assert gw.cut >= 1 and "ready" in out
    check(kind, p)
    assert gw.sent_lines <= len(gw.lines) + 2 * gw.cut              # only the line it stopped in was written twice
    if says != "closes":
        assert gw.cut == 1                                          # told once, it never tried that size again
        assert MC.reply_room(gw.base, MODEL) == 16384
    assert not [e for e in a.events if e.get("type") == "error"]


def test_a_raised_limit_is_used_without_a_restart(tmp_path, monkeypatch):
    gw = Gateway(lbo_script(), "Ready.", says="nothing")
    a, p = chat(tmp_path, monkeypatch, gw, known=True)
    a.send(ASK["lbo"])
    assert "in parts, one call each" in json.dumps(gw.reqs[-1]["tools"]) and MC.reply_room(gw.base, MODEL) == 16384
    assert {r["max_tokens"] for r in gw.reqs if r.get("tools")} == {64000}       # what is asked for never shrinks
    gw.limit, gw.thinks = 64000, 18000                              # raised: the next long thought goes past the old limit
    (p / "Harbour LBO.xlsx").unlink()
    n = len(gw.reqs)
    a.send("Build it once more, please.")
    assert MC.reply_room(gw.base, MODEL) == 0
    b, p = chat(tmp_path, monkeypatch, gw, known=True)
    gw.thinks, n = 4000, len(gw.reqs)
    b.send(ASK["lbo"])
    gw.close()
    calls = [r for r in gw.reqs[n:] if r.get("tools")]
    assert "in parts, one call each" not in json.dumps(calls[0]["tools"]) and gw.cut == 0
    assert max(gw.used[n:]) > 16384                                 # the whole script in one call
    check("lbo", p)


def test_a_limit_the_endpoint_named_is_asked_about_again(monkeypatch):
    base = "https://llm.example.com/v1"
    MC.learn(base, MODEL, max_output=16384)
    assert MC.resolve(base, MODEL).max_output == 16384 and MC.reply_room(base, MODEL) == 16384
    now = time.time()
    monkeypatch.setattr(MC.time, "time", lambda: now + 2 * 3600)
    full = {"choices": [{"message": {"content": "x"}, "finish_reason": "length"}], "usage": {"completion_tokens": 16384}}
    assert MC.reply_end(base, MODEL, 16384, full) == "length"       # full again after an hour: more is asked for
    assert MC.resolve(base, MODEL).max_output == 64000
    MC.learn(base, MODEL, max_output=16384)
    monkeypatch.setattr(MC.time, "time", lambda: now + 30 * 3600)
    assert MC.resolve(base, MODEL).max_output == 64000 and MC.reply_room(base, MODEL) == 0


def test_the_room_is_kept_for_each_address_and_model():
    MC.learn("https://a.example.com/v1", MODEL, reply_room=(8192, round(time.time()), True))
    assert MC.reply_room("https://a.example.com/v1", MODEL) == 8192
    assert MC.reply_room("https://a.example.com/v1", "glm-5.3") == MC.reply_room("https://b.example.com/v1", MODEL) == 0
    assert MC.reply_room("https://llm.meshpool.ai/v1", MODEL) == MC.reply_room("https://llm.stg.meshpool.ai/v1", MODEL) == 16384
    assert MC.reply_room("https://notmeshpool.ai/v1", MODEL) == 0


@pytest.mark.parametrize("message,used,finish,want", [
    ({"content": "Yes."}, 12, "stop", "stop"),
    ({"content": "A long answer that sto"}, 16384, None, "length"),
    ({"content": "A long answer."}, 15999, None, None),
    ({"tool_calls": [{"function": {"name": "shell", "arguments": '{"command": ["bash", "-lc", "cat > a'}}]}, 16384, "tool_calls", "length"),
    ({"tool_calls": [{"function": {"name": "edit", "arguments": '{"path": "a'}}]}, 60, "tool_calls", "tool_calls"),       # a slip, not a limit
    ({"tool_calls": [{"function": {"name": "shell", "arguments": '{"command": ["ls"]}'}}]}, 16384, "tool_calls", "tool_calls")])
def test_a_cut_that_is_not_announced_is_seen(message, used, finish, want):
    got = MC.reply_end("https://llm.example.com/v1", MODEL, 64000, {
        "choices": [{"message": message, "finish_reason": finish}], "usage": {"completion_tokens": used}})
    assert got == want


@pytest.mark.parametrize("raw,want", [
    ('{"path": "a.py", "content": "x = 1\\ny', {"path": "a.py", "content": "x = 1\ny"}),
    ('{"path": "a.py", "content": "tab\\', {"path": "a.py", "content": "tab"}),
    ('{"path": "a.py", "content": "caf\\u00', {"path": "a.py", "content": "caf"}),
    ('{"path": "a.py", "content": "C:\\\\', {"path": "a.py", "content": "C:\\"}),
    ('{"command": ["bash", "-lc", "cat > a <<\'EOF\'\\nhi', {"command": ["bash", "-lc", "cat > a <<'EOF'\nhi"]}),
    ('{"path": "a.py", "cont', {"path": "a.py"}), ('{"a": 1}', None), ("", None), ("nonsense", None)])
def test_what_a_cut_call_had_written_can_be_read(raw, want):
    assert close_arguments(raw) == want


BODY = "\n".join(f"line {i} of the script, long enough to be worth keeping" for i in range(40))


@pytest.mark.parametrize("name,args,where,whole", [
    ("shell", {"command": ["bash", "-lc", f"cd $TMPDIR && cat > a.py <<'EOF'\n{BODY}"]}, "a.py", False),
    ("shell", {"command": f"python3 - <<'PY'\n{BODY}"}, "step.py", False),
    ("shell", {"command": ["bash", "-lc", f"cat > $TMPDIR/one.py <<'EOF'\n{BODY}\nEOF\ncat > $TMPDIR/a.py <<'EOF'\n{BODY}"]}, "a.py", True),
    ("apply_patch", {"input": "*** Begin Patch\n*** Add File: build.py\n" + "\n".join("+" + x for x in BODY.split("\n"))}, "build.py", False),
    ("write_file", {"path": "deck.py", "content": BODY}, "my_deck.py", False)])
def test_the_text_of_a_cut_call_is_kept_whatever_tool_wrote_it(tmp_path, name, args, where, whole):
    a = Agent(str(tmp_path), mode="auto", profile="code" if name == "write_file" else "work")
    raw = json.dumps(args)
    raw = raw[:raw.rindex('"')]                                     # stopped in the text
    call = {"id": "c1", "type": "function", "function": {"name": name, "arguments": raw}}
    said = room.keep(a, call, raw)
    folder = a.ws._scratch({})["TMPDIR"]
    kept = open(f"{folder}/{where}", encoding="utf-8").read()
    assert kept == BODY[:BODY.rindex("\n") + 1] and where in said and "line 38 of the script" in said
    assert ("append=true" if name == "write_file" else "cat >> ") in said
    assert isinstance(json.loads(call["function"]["arguments"]), dict)
    assert not [x for x in tmp_path.iterdir() if x.suffix == ".py"]           # nothing half made in the person's folder
    assert "from deck" not in kept and (not whole or open(f"{folder}/one.py", encoding="utf-8").read() == BODY + "\n")


def test_a_kept_text_goes_on_in_its_own_folder(tmp_path):
    a = Agent(str(tmp_path), mode="auto", profile="work")
    folder = a.ws._scratch({})["TMPDIR"]
    os.makedirs(folder + "/parts")
    for path in ("$TMPDIR/parts/a.py", folder + "/parts/b.py", "${TMPDIR}/../../../c.py"):
        for op in (">", ">>"):
            raw = json.dumps({"command": ["bash", "-lc", f"cat {op} \"{path}\" <<'EOF'\n{BODY}"]})[:-3]
            said = room.keep(a, {"id": "c1", "function": {"name": "shell", "arguments": raw}}, raw)
        assert "now has 78 lines" in said
    assert sorted(os.listdir(folder + "/parts")) == ["a.py", "b.py"] and os.path.exists(folder + "/c.py")


def test_a_kept_text_never_replaces_another_file(tmp_path):
    a = Agent(str(tmp_path), mode="auto", profile="work")
    folder = a.ws._scratch({})["TMPDIR"]
    for f in (tmp_path / "build.py", folder + "/build.py"):
        open(f, "w").write("mine")
    raw = json.dumps({"command": ["bash", "-lc", f"cat > build.py <<'EOF'\n{BODY}"]})[:-3]
    said = room.keep(a, {"id": "c1", "function": {"name": "shell", "arguments": raw}}, raw)
    assert (tmp_path / "build.py").read_text() == open(folder + "/build.py").read() == "mine"
    assert "$TMPDIR/build2.py" in said and 'mv "$TMPDIR/build2.py" "build.py"' in said


@pytest.mark.parametrize("thinks", [20000, 16383])                  # nothing but thinking; and one word of the call
def test_a_reply_that_is_all_thinking_gets_less_of_it_next(tmp_path, monkeypatch, thinks):
    gw = Gateway("open('a.txt', 'w').write('4.3')", "It breaches at 4.3 times.", thinks=thinks)
    a, p = chat(tmp_path, monkeypatch, gw, known=True)
    out = a.send("Does Harbour breach its limit? Put the figure in a.txt.")
    gw.close()
    assert "It breaches at 4.3 times." in out and (p / "a.txt").read_text() == "4.3"
    efforts = [r.get("reasoning_effort") for r in gw.reqs]
    assert efforts[:4] == [None, "low", None, "low"]                # only for the reply after one that ran out
    assert not [e for e in a.events if e.get("type") == "error"]


def test_a_model_that_only_thinks_ends_with_a_plain_sentence(tmp_path, monkeypatch):
    gw = Gateway("print(1)", "Done.", thinks=20000, listens=False)
    a, p = chat(tmp_path, monkeypatch, gw, known=True)
    out = a.send("Does Harbour breach its limit?")
    gw.close()
    assert "ran out of room" in out and len(gw.reqs) <= 4
    assert [e["text"] for e in a.events if e.get("type") == "assistant"] == [out]


# ---- "Look here for trouble" 4: Stop pressed halfway, then "go on"
def wait_for(what, secs=30):
    end = time.time() + secs
    while not what() and time.time() < end:
        time.sleep(0.02)
    assert what()


@pytest.mark.parametrize("when", ["while writing", "while running"])
def test_stop_halfway_then_go_on_loses_nothing_and_doubles_nothing(tmp_path, monkeypatch, when):
    gate, at = threading.Event(), threading.Event()

    def hold(i):                                                    # the third part is on its way
        if when == "while writing" and not gate.is_set() and len(gw.reqs) == 3 and i >= 8000:
            at.set()
            gate.wait(20)
    script = lbo_script()
    if when == "while running":
        script = "import time, pathlib\n" + script.replace("wb.save(", "pathlib.Path('started').touch()\ntime.sleep(0 if pathlib.Path('go').exists() else 30)\nwb.save(")
    gw = Gateway(script, "The lbo is ready.", before_line=hold)
    a, p = chat(tmp_path, monkeypatch, gw, known=True)
    t = threading.Thread(target=lambda: a.send(ASK["lbo"]), daemon=True)
    t.start()
    wait_for(at.is_set if when == "while writing" else (p / "started").exists)
    time.sleep(0.3)
    a.stop()
    t.join(15)
    gate.set()
    assert not t.is_alive()
    n, lines = len(gw.reqs), gw.sent_lines
    (p / "go").touch()
    out = a.send("go on")
    gw.close()
    assert "ready" in out
    check("lbo", p)
    assert [x.name for x in p.iterdir() if x.suffix == ".xlsx"] == ["Harbour LBO.xlsx"]
    build = open(a.ws._scratch({})["TMPDIR"] + "/build.py", encoding="utf-8").read().splitlines()
    assert build == gw.lines                                        # every line once
    said = [str(c["function"]["arguments"]) for m in gw.reqs[-1]["messages"] for c in m.get("tool_calls") or []]
    assert sum(len(re.findall(r"cat >>? ", x)) for x in said) == len([x for x in said if "<<" in x])
    if when == "while running":
        assert len([r for r in gw.reqs[n:] if r.get("tools")]) >= 2 and gw.sent_lines == lines       # only run again, not written again
