"""PR 6, B1: the terminal shows every figure of a table under its own head (found.md c2), a line the app adds at the end of an
answer (c11), and sends the files of --attach with the first message (c8). Scripted events and a scripted model; no network."""
import base64
import io
import re
import sys
import unicodedata
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from testkit import cli_v2_shots as S, vt  # noqa: E402

from meshpool_harness.agent import acp_server as ACP  # noqa: E402
from meshpool_harness.agent import tui as T  # noqa: E402
from meshpool_harness.agent import tui_render as R  # noqa: E402
from meshpool_harness.agent.tui_input import FakeKeys  # noqa: E402
from tests.test_ws23_cli_session import _full_cowork_lane, home, proj, script  # noqa: E402,F401

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


# ---------- tables --------------------------------------------------------------------------------------------------------------
def table(heads, rows, rule="---"):
    return "\n".join("| " + " | ".join(r) + " |" for r in [heads, [rule] * len(heads), *rows])


BRANCHES = table(["Branch", "September", "October", "Change"], [
    ["Maadi", "1,250", "1,310", "+4.8%"], ["Smouha", "", "940", "-4.2%"], ["Zamalek", "700", "", ""], ["Total", "1,950", "2,250", "+15.4%"]])
MONTHS = table(["Line", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Total"], [
    ["Rent"] + [f"{104 + i},{200 + i}" for i in range(7)] + ["751,421"], ["Wages"] + [f"{318 + i},{500 + i}" for i in range(7)] + ["2,250,521"],
    ["Power", "9,870", "", "9,872", "", "9,874", "", "9,876", "39,492"]])
ARABIC = table(["الفرع", "سبتمبر", "أكتوبر", "التغير"], [["المعادي", "1,250", "1,310", "+4.8%"], ["سموحة", "", "940", "-4.2%"],
                                                         ["مُدير الزمالك", "٧٠٠", "٦٥٠", "٪٧٫١-"]])
BOLD = table(["Branch", "**Sales**", "Share"], [["**Maadi**", "1,310", "58%"], ["Smouha", "**940**", "*42%*"], ["[Site](https://example.com/a/very/long/address)", "`12`", ""]])
ONE = table(["Branch"], [["Maadi"], ["Smouha"], ["Zamalek"]])
NUMBERS = table(["Kind", "Written"], [["decimal comma", "1.234,56"], ["lakh", "12,34,567"], ["billions", "4.2bn"], ["spaces", "1 234 567"], ["Arabic", "١٢٬٣٤٥"]])
WORDS = table(["Item", "What it means for the board", "EGP"], [
    ["Rent", "The landlord asks for a rise of ten percent from January and wants an answer before the holidays", "104,200"],
    ["Wages", "", "318,500"], ["Repairs", "The lift in the second building has to be replaced this year", "61,730"]])


def shown(text, width=80, depth=0, step=0, before="", after=""):
    """The lines a person reads after the reply was streamed, whole or in pieces of `step` letters."""
    out = S.FakeTTY()
    t = T.Terminal(out=out, width=width, depth=depth, interactive=True, clock=lambda: 0.0)
    whole = before + text + after
    t.turn_begin()
    for i in range(0, len(whole), step or len(whole)):
        t.emit({"type": "text_delta", "text": whole[i:i + (step or len(whole))]})
    t.emit({"type": "assistant", "text": whole, "streamed": True})
    t.emit({"type": "turn_end"})
    return vt.render(out.getvalue(), width).lines()


def cells(text):
    """[(row, head, value as shown)] of every cell that holds something, heads left out."""
    def plain(c):
        c = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", c).replace("*", "").replace("`", "").strip()
        return "".join(ch for ch in c if not unicodedata.combining(ch))       # the test's screen leaves vowel signs out
    rows = [[plain(c) for c in ln.strip().strip("|").split("|")] for ln in text.splitlines()]
    return rows[0], [(i, h, c) for i, r in enumerate(rows[2:]) for h, c in zip(rows[0], r) if c]


def places(line, word):
    """Columns [from, to) of each place `word` stands alone in the line."""
    return [(R.vlen(line[:m.start()]), R.vlen(line[:m.end()])) for m in re.finditer(r"(?<![\w.,])" + re.escape(word) + r"(?![\w])", line)]


def check(text, lines, width):
    """Nothing is cut or lost, and each figure reads under its own head: in its column, or behind "head: "."""
    heads, body = cells(text)
    assert not any("…" in ln for ln in lines) and all(R.vlen(ln) <= width for ln in lines), "\n".join(lines)
    flat = " ".join(" ".join(lines).split())
    single = [h for h in heads if " " not in h]
    at = {h: next((p for ln in lines for p in places(ln, h)), None) for h in heads}
    assert all(at[h] for h in single), (at, "\n".join(lines))
    col = {}
    for _, h, c in body:
        if " " in c or (re.search(r"[^\W\d_]", c) and not re.search(r"\d", c)):
            assert all(w in flat for w in c.split()), (c, "\n".join(lines))
            if " " in c:
                continue
        named = [ln for ln in lines if re.search(re.escape(h) + r"\W*[:：]\s*" + re.escape(c) + r"(?!\w)", ln)]
        spots = [p for ln in lines for p in places(ln, c)]
        assert spots, f"{c} is not on the screen:\n" + "\n".join(lines)
        if not named:
            col.setdefault(h, []).extend(spots if sum(x[2] == c for x in body) == 1 else [])
    if col:
        ranges = {h: (min([at[h][0]] + [p[0] for p in ps]), max([at[h][1]] + [p[1] for p in ps])) for h, ps in col.items() if at.get(h)}
        order = [h for h in heads if h in ranges]
        for a, b in zip(order, order[1:]):
            assert ranges[a][1] <= ranges[b][0], f"{a} {ranges[a]} runs into {b} {ranges[b]}:\n" + "\n".join(lines)


TABLES = {"empty cells": BRANCHES, "nine columns": MONTHS, "arabic": ARABIC, "bold, code and a link": BOLD, "one column": ONE,
          "ways to write a number": NUMBERS, "long words": WORDS}


@pytest.mark.parametrize("width", [120, 80, 40])
@pytest.mark.parametrize("name", TABLES)
def test_every_figure_stands_under_its_head_and_none_is_cut(name, width):
    check(TABLES[name], shown(TABLES[name], width), width)


@pytest.mark.parametrize("name", ["empty cells", "nine columns", "arabic"])
def test_in_colour_too(name):
    check(TABLES[name], shown(TABLES[name], 80, depth=24), 80)


@pytest.mark.parametrize("name", ["empty cells", "nine columns", "arabic", "long words"])
@pytest.mark.parametrize("step", [1, 7])
def test_streamed_in_pieces_it_ends_as_the_whole_and_is_shown_once(name, step):
    whole = shown(TABLES[name], 80, before="Here it is:\n\n", after="\n\nThat is all.\n")
    assert shown(TABLES[name], 80, step=step, before="Here it is:\n\n", after="\n\nThat is all.\n") == whole
    text = "\n".join(whole)
    assert text.index("Here it is:") < text.index(cells(TABLES[name])[0][0]) < text.index("That is all.")
    check(TABLES[name], whole, 80)


def test_a_table_that_ends_the_reply_without_a_line_end_is_shown():
    assert shown(BRANCHES) == shown(BRANCHES + "\n")
    check(BRANCHES, shown(BRANCHES, step=5), 80)


@pytest.mark.parametrize("end", [{"type": "interrupted", "text": "Stopped."}, {"type": "error", "text": "The model stopped answering."},
                                 {"type": "tool_start", "id": "c1", "name": "read_file", "summary": "a.csv"}])
def test_a_table_cut_short_shows_the_rows_that_came(end):
    out = S.FakeTTY()
    t = T.Terminal(out=out, width=80, depth=0, interactive=True, clock=lambda: 0.0)
    t.turn_begin()
    t.emit({"type": "text_delta", "text": "\n".join(BRANCHES.splitlines()[:3]) + "\n| Smouha | "})
    t.emit(end)
    t.emit({"type": "turn_end"})
    text = vt.render(out.getvalue(), 80).text()
    assert "Maadi" in text and "1,310" in text and "Smouha" in text and text.count("1,310") == 1


def test_two_tables_do_not_run_together():
    lines = shown(BRANCHES + "\n\n" + ONE + "\n")
    text = "\n".join(lines)
    assert text.count("Branch") == 2 and text.index("+15.4%") < text.rindex("Branch")


MORE = {"no word in the first head": "|| Q1 | Q2 |\n|---|---|---|\n|| 1,250 | 7 |\n| Rent || 180 |",
        "a row with one cell too many": "| Item | EGP |\n|---|---|\n| Rent | 1,250 | 9,875 |",
        "an account number": table(["Bank", "IBAN", "Fee", "Held", "Rate"], [["CIB", "EG380019000500000000263180002", "-", "(1,250)", "4%"]]),
        "sides given": "| Name | Mid | Sum |\n|:--|:-:|--:|\n| Rent | b2 | 1 |\n| Longer | c3 | -1,000.50 |",
        "wide letters": table(["\u9879\u76ee", "\u4e5d\u6708"], [["\u79df\u91d1", "1,250"], ["\u5de5\u8d44", ""]])}


@pytest.mark.parametrize("width", [80, 40, 24])
@pytest.mark.parametrize("name", MORE)
def test_other_tables_keep_every_figure_too(name, width):
    lines = shown(MORE[name], width)
    text = "".join("".join(lines).split())
    assert not any("\u2026" in ln for ln in lines) and all(R.vlen(ln) <= width for ln in lines)
    for figure in re.findall(r"(?<![\w.,])[(+-]?[A-Z]{0,2}\d[\d.,]*[%)]?", MORE[name]):
        assert figure in text and (len(figure) > 20 or any(figure in ln for ln in lines)), (figure, "\n".join(lines))


def test_an_empty_cell_at_either_end_keeps_its_place():
    lines = [ln[2:] for ln in shown(MORE["no word in the first head"]) if ln.strip()]
    q1, q2 = lines[0].index("Q1"), lines[0].index("Q2")
    assert lines[2].index("1,250") + 5 == q1 + 2 and lines[3].index("180") + 3 == q2 + 2 and lines[3].startswith("Rent")


def test_a_cell_may_hold_a_bar_two_lines_or_only_a_dash():
    text = "\n".join(shown("| Do | Note |\n|---|---|\n| a \\| b | one<br>two |\n| - | - |\n| -- | 5 |"))
    assert "a | b" in text and "<br>" not in text and re.search(r"one *\n +\u2502 two", text) and re.search(r"-- +\u2502 +5", text)
    assert re.search(r"(?m)^ +- +\u2502 +-$", text), "a row of dashes is a row"


def test_a_line_that_only_starts_with_a_bar_is_no_table():
    assert "|x| is the size of x" in "\n".join(shown("|x| is the size of x\n")) and "|x|" in "\n".join(shown("|x|"))


def test_while_a_table_comes_its_last_lines_stand_above_the_working_line():
    out = S.FakeTTY()
    t = T.Terminal(out=out, width=60, depth=0, interactive=True, clock=lambda: 0.0)
    t.turn_begin()
    t.emit({"type": "text_delta", "text": BRANCHES.rsplit("\n", 1)[0] + "\n| Tot"})
    text = vt.render(out.getvalue(), 60).text()
    assert "Zamalek" in text and "| Tot" in text and text.index("Tot") < text.index("Thinking")
    t.emit({"type": "stream_reset"})
    t.emit({"type": "text_delta", "text": BRANCHES})
    t.emit({"type": "turn_end"})
    text = vt.render(out.getvalue(), 60).text()
    assert text.count("Zamalek") == 1 and text.count("1,250") == 1, "a reply that starts again leaves no half table"


def test_an_old_console_gets_plain_lines(monkeypatch):
    monkeypatch.setattr(R, "ASCII", [True])
    out = S.FakeTTY()
    t = T.Terminal(out=out, width=80, depth=0, interactive=True, clock=lambda: 0.0)
    t.emit({"type": "assistant", "text": BRANCHES, "streamed": False})
    text = out.getvalue()
    assert not re.search("[\u2500-\u257f]", text) and re.search(r"Smouha +\| +\| +940 \|", text)


def test_what_is_no_table_reads_as_before():
    lines = [x.rstrip() for x in shown("```\n| a | b |\n|---|---|\n| 1 |   |\n```\nUse a | b here.\n- one\n- two\n")]
    assert any("| a | b |" in x for x in lines) and any("| 1 |   |" in x for x in lines), "code stays as written"
    assert any("Use a | b here." in x for x in lines) and any(x.strip() == "- two" for x in lines)


def test_piped_output_and_p_keep_the_table_as_the_model_wrote_it():
    out = io.StringIO()
    t = T.Terminal(print_mode=True, out=out, err=io.StringIO(), interactive=False)
    for e in ({"type": "text_delta", "text": BRANCHES}, {"type": "assistant", "text": BRANCHES, "streamed": True}, {"type": "turn_end"}):
        t.emit(e)
    t.flush_held()
    assert BRANCHES in out.getvalue()


# ---------- a line added at the end of the answer ---------------------------------------------------------------------------------------
SAID = "Costs rose by 4% to EGP 1,250.\n\nParts are the main reason."
LINE = "I could not find 1,250 in your files. Check it before you use it."


def after_trim(*trims, said=SAID, interactive=True, checks="", print_mode=False):
    out, err = S.FakeTTY() if interactive else io.StringIO(), io.StringIO()
    t = T.Terminal(print_mode=print_mode, out=out, err=err if print_mode else None, width=100, depth=0, interactive=interactive, clock=lambda: 0.0)
    if interactive:
        t.turn_begin()
    t.emit({"type": "text_delta", "text": said})
    t.emit({"type": "assistant", "text": said, "streamed": True})
    for x in trims:
        t.emit({"type": "reply_trim", **({"text": x} if isinstance(x, str) else x)})
    if checks:
        t.emit({"type": "checks_line", "text": checks})
    t.emit({"type": "turn_end"})
    if print_mode:
        t.flush_held()
        return out.getvalue()
    return " ".join((vt.render(out.getvalue(), 100).text() if interactive else out.getvalue()).split())


@pytest.mark.parametrize("interactive", [True, False], ids=["terminal", "pipe"])
def test_a_line_added_at_the_end_is_shown_once(interactive):
    text = after_trim(SAID + "\n\n" + LINE, interactive=interactive)
    assert text.count(LINE) == 1 and text.index("main reason") < text.index(LINE)
    assert text.count("Costs rose by 4%") == 1 and text.count("Parts are the main reason") == 1, "the answer is not printed again"


def test_two_added_lines_are_each_shown_once():
    more = "One slide still has a cut title."
    text = after_trim(SAID + "\n\n" + LINE, SAID + "\n\n" + LINE + "\n\n" + more)
    assert text.count(LINE) == 1 and text.count(more) == 1 and text.count("Costs rose") == 1


def test_a_sentence_that_was_changed_is_shown_whole_and_the_rest_is_not_repeated():
    said = "I checked every figure against the budget. Costs rose by 4%.\n\nParts are the main reason."
    now = "I did not check the figures against the budget. Costs rose by 4%.\n\nParts are the main reason."
    text = after_trim(now, said=said)
    assert text.count("I did not check the figures against the budget.") == 1 and text.count("Parts are the main reason.") == 1


def test_a_promise_taken_out_prints_nothing():
    said = SAID + "\n\nI'll now also check the totals."
    assert after_trim(SAID, said=said) == after_trim(said=said)


@pytest.mark.parametrize("same", [SAID, SAID + "\n", "  " + SAID + "  "])
def test_the_same_answer_prints_nothing(same):
    assert after_trim(same) == after_trim()


def test_a_dash_the_terminal_wrote_as_a_comma_is_no_change():
    said = "Costs rose \u2014 parts are the main reason."
    assert after_trim(said, said=said) == after_trim(said=said)


def test_a_promise_replaced_by_a_line_shows_the_line_only():
    text = after_trim(SAID + "\n\n" + LINE, said=SAID + "\n\nI'll now also check the totals.")
    assert text.count(LINE) == 1 and text.count("Costs rose") == 1


def test_a_line_that_comes_as_a_note_is_shown_once_as_before():
    assert after_trim({"text": SAID + "\n\n" + LINE, "note": "\n\n" + LINE}).count(LINE) == 1


def test_each_answer_is_compared_with_itself():
    """The answer of the turn before is not what the next one is compared with."""
    out = S.FakeTTY()
    t = T.Terminal(out=out, width=100, depth=0, interactive=True, clock=lambda: 0.0)
    for said, trim in ((SAID, None), ("Yes, it is ready.", "Yes, it is ready.\n\n" + LINE)):
        t.turn_begin()
        t.emit({"type": "text_delta", "text": said})
        t.emit({"type": "assistant", "text": said, "streamed": True})
        if trim:
            t.emit({"type": "reply_trim", "text": trim})
        t.emit({"type": "turn_end"})
    text = " ".join(vt.render(out.getvalue(), 100).text().split())
    assert text.count(LINE) == 1 and text.count("Costs rose") == 1 and text.count("Yes, it is ready.") == 1


def test_no_all_good_under_an_answer_with_such_a_line():
    text = after_trim(SAID + "\n\n" + LINE, checks="Checked · all good")
    assert LINE in text and "all good" not in text


def test_all_good_stays_when_only_a_promise_was_taken_out():
    assert "Checked · all good" in after_trim(SAID, said=SAID + "\n\nI'll now also check the totals.", checks="Checked · all good")
    assert "Checked · all good" in after_trim(checks="Checked · all good")


def test_p_writes_the_whole_answer_once():
    assert after_trim(SAID + "\n\n" + LINE, interactive=False, print_mode=True).strip() == SAID + "\n\n" + LINE
    assert after_trim(SAID, said=SAID + "\n\nI'll now also check the totals.", interactive=False, print_mode=True).strip() == SAID


def over_acp(*events):
    """What an editor gets as the answer."""
    s = ACP.ACPServer.__new__(ACP.ACPServer) if hasattr(ACP, "ACPServer") else ACP.Server.__new__(ACP.Server)
    got = []
    s.sessions, s.notify_update = {"s1": {}}, lambda sid, up: got.append(up)
    for e in events:
        s.on_event("s1", e)
    return "".join(u["content"]["text"] for u in got if u.get("sessionUpdate") == "agent_message_chunk")


@pytest.mark.parametrize("streamed", [True, False])
def test_an_editor_gets_the_added_line_once(streamed):
    start = [{"type": "text_delta", "text": SAID[:9]}, {"type": "text_delta", "text": SAID[9:]}] if streamed else []
    got = over_acp(*start, {"type": "assistant", "text": SAID, "streamed": streamed}, {"type": "reply_trim", "text": SAID + "\n\n" + LINE})
    assert got.startswith(SAID) and got.count(LINE) == 1 and got.count("Costs rose") == 1
    assert re.search(r"reason\.\s*\n\s*\n" + re.escape(LINE), got), "in a paragraph of its own"


def test_an_editor_gets_nothing_for_a_promise_taken_out_and_a_note_as_before():
    said = SAID + "\n\nI'll now also check the totals."
    assert over_acp({"type": "text_delta", "text": said}, {"type": "assistant", "text": said, "streamed": True},
                    {"type": "reply_trim", "text": SAID}) == said
    assert over_acp({"type": "text_delta", "text": SAID}, {"type": "assistant", "text": SAID, "streamed": True},
                    {"type": "reply_trim", "text": SAID + "\n\n" + LINE, "note": "\n\n" + LINE}) == SAID + "\n\n" + LINE


@pytest.mark.parametrize("said, now, want", [
    ("The file is ready. I'll check it next.", "The file is ready.", ""),                       # a promise inside a paragraph
    ("- Rent 5\n- Wages 7\n- Power 9", "- Rent 5\n- Wages 8\n- Power 9", "- Wages 8"),
    (f"Here:\n\n{BRANCHES}\n\nDone.", f"Here:\n\n{BRANCHES.replace('2,250', '2,350')}\n\nDone.", BRANCHES.replace("2,250", "2,350")),
    ("```\na = 1\n\nb = 2\n```", "```\na = 1\n\nb = 3\n```\n\nRun it.", "```\na = 1\n\nb = 3\n```\n\nRun it."),
    ("1. Open it.\n2. Save it.", "1. Open it.\n2. Save it as a copy.", "2. Save it as a copy."),
    ("Costs fell by 4%.", "Costs fell by -4%.", "Costs fell by -4%."),
    ("\u0627\u0644\u062a\u0643\u0644\u0641\u0629 \u0665\u0660. \u062a\u0645.", "\u0627\u0644\u062a\u0643\u0644\u0641\u0629 \u0665\u0660. \u062a\u0645. \u0631\u0627\u062c\u0639 \u0627\u0644\u0631\u0642\u0645.", "\u0631\u0627\u062c\u0639 \u0627\u0644\u0631\u0642\u0645."),
    ("Ask Dr. Hana first. Then send it.", "Ask Dr. Mona first. Then send it.", "Ask Dr. Mona first."),
    ("Yes.", "Yes.\n\nYes.", "Yes."),
    # nothing of these is new to the person
    ("One. Two.\n\nThree.", "Three.\n\nOne.\nTwo.", ""), ("It is done \u2014 The file is saved.", "It is done. The file is saved.", ""),
    ("- a\n- b", "- a\n\n- b\n", ""), ("Total: 5.\n", "Total: 5", ""), ("", "", "")])
def test_what_is_new_in_a_corrected_answer(said, now, want):
    assert R.added_to_answer(said, now) == want


CHECKED = "Checked: report.docx was made and opens."


def test_the_checked_line_of_the_turn_is_not_taken_for_an_added_one():
    """The app's own agent puts it under the answer in the event; the screen has it already, and -p sends it to stderr."""
    for mode in ({}, {"interactive": False}, {"interactive": False, "print_mode": True}):
        out, err = (S.FakeTTY() if not mode else io.StringIO()), io.StringIO()
        t = T.Terminal(out=out, err=err if "print_mode" in mode else None, width=100, depth=0, clock=lambda: 0.0, **{"interactive": True, **mode})
        if not mode:
            t.turn_begin()
        for e in ({"type": "text_delta", "text": SAID}, {"type": "assistant", "text": SAID, "streamed": True},
                  {"type": "look_line", "text": CHECKED, "look": True}, {"type": "reply_trim", "text": f"{SAID}\n\n{LINE}"},
                  {"type": "reply_trim", "text": f"{SAID}\n\n{CHECKED}\n\n{LINE}"} if "print_mode" not in mode else {"type": "usage"},
                  {"type": "turn_end"}):
            t.emit(e)
        t.flush_held()
        text = " ".join((vt.render(out.getvalue(), 100).text() if not mode else out.getvalue()).split())
        assert (text.count(LINE), text.count("Costs rose")) == (1, 1), mode
        assert text.count(CHECKED) == (0 if "print_mode" in mode else 1), mode
    assert over_acp({"type": "assistant", "text": SAID, "streamed": False}, {"type": "look_line", "text": CHECKED},
                    {"type": "reply_trim", "text": f"{SAID}\n\n{CHECKED}"}) == SAID


def test_p_adds_the_line_when_the_answer_is_written_already():
    out = io.StringIO()
    t = T.Terminal(print_mode=True, out=out, err=io.StringIO(), interactive=False)
    for e in ({"type": "assistant", "text": SAID, "streamed": False}, {"type": "plan", "entries": []},
              {"type": "reply_trim", "text": SAID + "\n\n" + LINE}, {"type": "turn_end"}):
        t.emit(e)
    t.flush_held()
    assert out.getvalue().strip() == SAID + "\n\n" + LINE


def whole_run(monkeypatch, proj, capfd, said, line, **kw):  # noqa: F811
    """A turn through the app's own agent and its own check at the end; only the reader of the files is scripted."""
    from meshpool_harness.agent import honesty as CL
    monkeypatch.setattr(CL, "verify_turn", lambda *a, **k: {"line": line, "result": {}})
    script(monkeypatch, said)
    rc = T.main(str(proj), no_mcp=True, prompt="how are costs?", **kw)
    return rc, capfd.readouterr().out


def test_the_line_of_the_last_check_is_in_the_answer_of_p_and_in_its_json(monkeypatch, proj, capfd):  # noqa: F811
    import json
    _, out = whole_run(monkeypatch, proj, capfd, SAID, LINE)
    assert out.strip() == SAID + "\n\n" + LINE
    _, out = whole_run(monkeypatch, proj, capfd, SAID, LINE, json_out="json")
    assert json.loads(out.strip().splitlines()[-1])["result"] == SAID + "\n\n" + LINE


def test_a_line_the_history_did_not_get_is_in_the_json_result_too(monkeypatch, proj, capfd):  # noqa: F811
    """With a "Checked:" line under the answer the check does not find the reply in the history and leaves it as it was."""
    import json

    from meshpool_harness.agent import core
    was = core.Agent._claims_gate

    def looked(self, g, final):
        self.last_look = {"turn": getattr(self, "_turn_no", 0), "line": CHECKED}
        self.emit({"type": "look_line", "text": CHECKED, "look": True})
        return was(self, g, final + "\n\n" + CHECKED)
    monkeypatch.setattr(core.Agent, "_claims_gate", looked)
    _, out = whole_run(monkeypatch, proj, capfd, SAID, LINE, json_out="json")
    r = json.loads(out.strip().splitlines()[-1])
    assert r["result"] == SAID + "\n\n" + LINE and r["checked"] == CHECKED
    _, out = whole_run(monkeypatch, proj, capfd, SAID, LINE)
    assert out.strip() == SAID + "\n\n" + LINE
    _, out = whole_run(monkeypatch, proj, capfd, SAID, "", json_out="json")
    assert json.loads(out.strip().splitlines()[-1])["result"] == SAID


# ---------- --attach without -p ------------------------------------------------------------------------------------------------------------
def start(monkeypatch, proj, typed=(), **kw):  # noqa: F811
    """`meshpool --attach ...` at a terminal: (exit code, what the screen showed, the messages the model got)."""
    seen = script(monkeypatch, *["Fine."] * 4)
    out, lines, real = S.FakeTTY(), list(typed), T.Terminal

    class Screen(real):
        def __init__(self, print_mode=False, **k):
            super().__init__(print_mode=print_mode, out=out, width=100, depth=0, interactive=not print_mode)
            self.keys_factory = lambda: FakeKeys(*(list(lines.pop(0)) + ["\r"] if lines else ["\x04"]))
    monkeypatch.setattr(T, "Terminal", Screen)
    monkeypatch.setattr(T.K, "RawKeys", lambda *a, **k: FakeKeys())
    rc = T.main(str(proj), no_mcp=True, auto=True, **kw)
    users = [m for m in (seen[-1] if seen else []) if m["role"] == "user"]
    return rc, " ".join(vt.render(out.getvalue(), 100).text().split()), users


def parts(m):
    c = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
    return " ".join(p.get("text", "") for p in c), sum(p.get("type") == "image_url" for p in c)


@pytest.fixture()
def two(tmp_path):
    out = []
    for n in ("shop front.png", "till.png"):
        (tmp_path / n).write_bytes(base64.b64decode(PNG))
        out.append(str(tmp_path / n))
    return out


@pytest.mark.parametrize("how", ["given", "typed"])
def test_attached_files_go_with_the_first_message(monkeypatch, proj, two, how):  # noqa: F811
    (proj / "sales.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    kw = {"first": "what do these show?"} if how == "given" else {"typed": ["what do these show?"]}
    rc, _, users = start(monkeypatch, proj, attach=[*two, str(proj / "sales.csv")], **kw)
    text, pictures = parts(users[0])
    assert rc == 0 and "what do these show?" in text and pictures == 2 and "sales.csv" in text


def test_only_the_first_message_gets_them(monkeypatch, proj, two):  # noqa: F811
    _, _, users = start(monkeypatch, proj, attach=two, typed=["what do these show?", "and which is better?"])
    assert len(users) == 2 and "which is better" in parts(users[1])[0]
    assert (parts(users[0])[1], parts(users[1])[1]) == (2, 0)


def test_a_command_first_does_not_use_them_up(monkeypatch, proj, two):  # noqa: F811
    _, _, users = start(monkeypatch, proj, attach=two, typed=["/help", "what do these show?"])
    assert len(users) == 1 and parts(users[0])[1] == 2


def test_a_file_that_is_not_there_gives_the_sentence_p_gives(monkeypatch, proj, tmp_path):  # noqa: F811
    gone = str(tmp_path / "not there.png")

    def said(**kw):
        with pytest.MonkeyPatch.context() as mp:
            try:
                rc, screen, users = start(mp, proj, attach=[gone], **kw)
            except (ValueError, SystemExit) as e:
                return str(e), []
            assert rc == 1, "the start ends"
            return screen, users
    p, _ = said(prompt="what does it show?")
    assert f"Attachment not found: {gone}" in p
    for kw in ({"first": "what does it show?"}, {"typed": ["what does it show?"]}):
        text, users = said(**kw)
        assert f"Attachment not found: {gone}" in text and users == []


def test_without_attach_nothing_changes(monkeypatch, proj):  # noqa: F811
    rc, _, users = start(monkeypatch, proj, typed=["hello there"])
    assert rc == 0 and len(users) == 1 and parts(users[0])[1] == 0 and "Attached:" not in parts(users[0])[0]
