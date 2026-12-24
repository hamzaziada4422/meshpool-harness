"""0.0.36 routing and log fixes: file requests that a "no files" or a named input wiped out, the named-file scan made
linear and exact, DCF intent (a pasted rule block is no request; a DCF asked for by its parts is), and log requests
(wider wording, no quick note, the note on outside agents too, an exported log without placeholders)."""
import json
import random
import re
import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import capabilities as CAP  # noqa: E402
from meshpool_harness import dcf_agent as DCFA  # noqa: E402
from meshpool_harness import pace as PACE  # noqa: E402
from meshpool_harness.core import runtrace as RT  # noqa: E402

from test_ws17_acp import fake_acp, home  # noqa: E402,F401 - the fake ACP agent fixtures


# ---------------------------------------------------------------- capabilities.needs
def test_no_files_counts_only_as_a_no_on_a_making_verb():
    assert CAP.needs("Build me a PowerPoint deck on Acme. No files attached, use the web.") == ["presentation"]
    assert CAP.needs("I have no files yet - create a 5-slide pitch deck") == ["presentation"]
    assert CAP.needs("Make a Word report on sales; there is no file for it") == ["document"]
    assert CAP.needs("Make a PowerPoint on Acme, don't make any other files") == ["presentation"]
    assert CAP.needs("don't make a file, just tell me") == []
    assert CAP.needs("no need to create a file, what is our margin") == []
    assert CAP.needs("do not write a word file, answer in the chat") == []
    assert CAP.needs("Which region in orders.xlsx has the highest revenue? Just tell me, don't make a file.") == []


def test_a_named_input_keeps_a_request_for_a_file_of_its_kind():
    assert CAP.needs("Make an updated version of budget.xlsx for 2026") == ["spreadsheet"]
    assert CAP.needs("Make a copy of template.docx for each of our 5 clients") == ["document"]
    assert CAP.needs("Create versions of deck.pptx for each region") == ["presentation"]
    assert CAP.needs("Make me a Spanish translation of brochure.pdf") == ["pdf"]
    assert CAP.needs("Build a new model based on old_model.xlsx") == ["spreadsheet"]
    # the input is still not a file to make when something else is asked for, or nothing is
    assert CAP.needs("Write a short Word report on orders.xlsx: which regions sell best.") == ["document"]
    assert CAP.needs("Write a memo based on data.xlsx") == ["document"]
    assert CAP.needs("Make a summary of report.pdf") == []


_OLD_NAMED = re.compile(r"\w[\w()-]*\.(?:xlsx?|xlsm|docx?|pptx?|pdf|csv)(?![\w])", re.I)


def test_the_named_file_scan_finds_what_the_old_pattern_found_in_linear_time():
    for s in ("a.xlsx-b.pdf", "(a.xlsx)(b.xlsx)", "a.txt(b.pdf", "x(a.pdf", "a.xlsx.pdf", "(Q3 report).docx ok"):
        assert CAP._strip_named(s) == _OLD_NAMED.sub(" ", s), s
    assert CAP._strip_named("a.xlsx-b.pdf") == " - " and CAP._strip_named("(a.xlsx)(b.xlsx)") == "( )( )"
    rnd = random.Random(36)
    alpha = list("abxlspdfcvm1XS_é") + [".", ".", "(", ")", "-", " "]
    toks = ["xlsx", "pdf", "csv", "docx", "pptx", "xls", "xlsm", ".xlsx", ".pdf"]
    for _ in range(20000):
        s = "".join(rnd.choice(toks) if rnd.random() < .3 else "".join(rnd.choice(alpha) for _ in range(rnd.randint(1, 4)))
                    for _ in range(rnd.randint(1, 8)))
        assert CAP._strip_named(s) == _OLD_NAMED.sub(" ", s), s
    for blob in ("a" * 300_000, "a." * 150_000, "(" + "a-" * 150_000, "a.txt" * 60_000, "a.pdf" * 60_000):
        t0 = time.process_time()
        CAP._strip_named(blob)
        CAP.needs(blob)
        assert time.process_time() - t0 < 1.0


def test_the_work_rules_allow_research_pack_for_comps_too():
    assert "research_pack is for a DCF or comps workbook only." in CAP.WORK_RULES
    assert "research_pack is for a DCF only" not in CAP.WORK_RULES


def test_a_chat_with_only_the_command_tool_is_not_told_to_stop_for_missing_tools():
    """Its tools are exec_command (and write_stdin): make_deck and read_document are never there, on purpose. Since the
    Chat tab has instructions of its own (chat_text.py) such a chat gets those and never the working rules."""
    from meshpool_harness import chat_text as CHAT
    stop = "is missing, say so in one line and stop"
    assert stop in CAP.work_rules(chat=False) == CAP.WORK_RULES and stop not in CAP.work_rules(chat=True)
    assert "and stop" not in (Path(CAP.__file__).parents[1] / "defaults/chat/instructions.md").read_text(encoding="utf-8")
    assert stop not in "".join(CHAT.file_note([c]) for c in (*CAP.CAPS, "edit"))


# ---------------------------------------------------------------- DCF intent
def test_a_pasted_rule_block_that_mentions_a_dcf_is_not_a_dcf_request():
    rules = "Please keep to these working rules from now on.\n" + CAP.WORK_RULES.split("​", 1)[1]
    assert "DCF" in rules and not DCFA.asks(rules)
    assert DCFA.kind(rules, CAP.needs(rules)) != "dcf"
    assert not DCFA.asks("Latest message:\nthanks\n\nEarlier messages:\n" + rules)
    assert DCFA.asks("Latest message:\nBuild a DCF of Acme\n\nEarlier messages:\n" + rules)
    long_ask = ("We met Harbor Biscuit Co last week and went through their plans for the next five years. " * 4
                + "Could you please put together a discounted cash flow valuation of the company for the board?")
    assert len(long_ask) > 300 and DCFA.asks(long_ask)
    for s in ("Build a DCF of Acme Foods in Excel", "make a discounted cash flow model for them", "I need a valuation model",
              "DCF for Bayview Mills"):
        assert DCFA.asks(s), s
    assert not DCFA.asks("fix slide 3 of the deck") and not DCFA.asks("what does cash flow mean")


def test_a_dcf_asked_for_by_its_parts_is_routed_as_a_dcf():
    s = "make an acme def with historical financial statements, projections and debt schedules"
    assert DCFA.asks(s) and DCFA.kind(s, CAP.needs(s)) == "dcf"
    assert DCFA.asks("build a three-statement model with projections, WACC and a valuation for Acme")
    assert DCFA.kind("make a deck on Acme's valuation and projections", ["presentation"]) == "deck"
    assert DCFA.kind("build an LBO with projections and a debt schedule", []) == "excel"
    assert not DCFA.asks("make me a budget with projections")
    assert not DCFA.asks("historical financial statements and projections are in the folder")   # no making verb


# ---------------------------------------------------------------- log requests
def test_more_ways_of_asking_for_the_log_are_heard():
    for s in ("full logs", "send the full logs please", "I need the logs to debug this", "what took so long?",
              "why was it so slow", "send me the debug log", "export the log",
              "I want to mark down with all of the logs for this entire chat please"):
        assert RT.asks_for_log(s), s
    for s in ("Check the log file of the server", "show me the log file of the server", "the build logs show an error",
              "fix the logger", "what is a log scale", "the full logs of the server"):
        assert not RT.asks_for_log(s), s


def test_a_log_ask_never_gets_the_quick_note():
    for s in ("what took so long?", "why was it so slow", "can you give me the full logs?", "export the log"):
        assert PACE.classify(s) != "quick", s
    assert PACE.classify("what is the capital of France") == "quick"


def test_an_acp_turn_that_asks_for_the_log_gets_the_note_and_a_log_of_its_messages(fake_acp):
    make, calls, _ = fake_acp
    a = make(mode="auto", events=[])
    a.send("hello there")
    a.send("send me the full logs please")
    sent = calls("session/prompt")[-1]["params"]["prompt"][0]["text"]
    assert "full readable log of this chat" in sent and str(a.dir / RT.LOG_NAME) in sent
    log = (a.dir / RT.LOG_NAME).read_text()
    assert "hello there" in log and "send me the full logs please" in log and "not recorded" not in log
    a.send("hello again")                               # other messages go as they are
    assert "full readable log" not in calls("session/prompt")[-1]["params"]["prompt"][0]["text"]


def _fake(tmp_path):
    a = types.SimpleNamespace(dir=tmp_path / "sess", root=tmp_path, persist=True, mode="auto", messages=[])
    a.current_model = lambda: "m"
    return a


def _reply(text, calls=()):
    msg = {"content": text}
    if calls:
        msg["tool_calls"] = [{"function": {"name": c, "arguments": "{}"}} for c in calls]
    return {"choices": [{"message": msg, "finish_reason": "tool_calls" if calls else "stop"}]}


def test_the_exported_log_lists_each_message_s_steps_in_order_and_leaves_out_what_was_not_recorded(tmp_path):
    a = _fake(tmp_path)
    RT.run_start(a, "Build it")
    RT.llm(a, True, time.time(), _reply("Starting.", ["read_file"]))
    RT.observe(a, {"type": "assistant", "text": "Starting."})
    RT.tool(a, "read_file", {"path": "x"}, "ok", time.time())
    RT.tool(a, "write_file", {"path": "y"}, "ok", time.time())
    RT.llm(a, True, time.time(), _reply("Checking.", ["check"]))
    RT.tool(a, "check", {}, "ok", time.time())
    RT.llm(a, True, time.time(), _reply("Done."))
    RT.observe(a, {"type": "assistant", "text": "Done."})
    RT.run_end(a, "Done.")
    RT.run_start(a, "Again")                            # a turn that never ended: no stop reason on record
    RT.llm(a, True, time.time(), _reply("Hi"))
    # a hand-written row with no duration, and a turn row whose step lists are out of order
    with open(a.dir / RT.NAME, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "ev": "tool", "step_id": 9, "turn_id": 2, "kind": "tool", "tool": "ls",
                            "status": "ok"}) + "\n")
    log = RT.render_log(a.dir)
    assert "not recorded" not in log
    assert "## Turn 1: started by user · completed" in log and "## Turn 2: started by user\n" in log
    assert "Steps after each message:\n\n- Message 1 (from step 1): steps 2 to 5\n- Message 2 (from step 6): no steps " \
           "after it" in log
    step9 = next(ln for ln in log.splitlines() if ln.startswith("- **Step 9**"))
    assert step9.endswith("tool ls · ok")                # no "0.0 s" made up for a time that was not recorded
    assert "| 2 | user |  |" in log                       # the table leaves the missing stop reason empty
    turn = next(r for r in RT.rows(a.dir) if r.get("ev") == "turn")
    turn["messages"] = [{"step_id": 1, "follow": [4, 2, 3]}]
    assert RT._after_each(turn["messages"]) == ["- Message 1 (from step 1): steps 2 to 4"]
    assert RT._ranges([7, 2, 3, 9, 10]) == "2, 3, 7, 9, 10" and RT._ranges([1, 2, 3, 5]) == "1 to 3, 5"
