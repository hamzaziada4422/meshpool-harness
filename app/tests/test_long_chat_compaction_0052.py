"""A chat used for a week keeps what the person said: through many compactions, failing summaries, pictures, Arabic,
one message larger than the model's window and models of several sizes. Scripted model, no network."""
from __future__ import annotations

import json
import re

import pytest

from meshpool_harness.agent import compaction as K
from meshpool_harness.agent import core
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import context as CTX
from meshpool_harness.core.loop import fact_lines


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MH_PROBE_CONTEXT", "0")
    monkeypatch.setenv("MH_COMPACT_MODEL", "0")


def _u(t):
    return {"role": "user", "content": t}


def _a(t="ok"):
    return {"role": "assistant", "content": t}


def _wrote(i, path):
    return [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {
        "name": "write_file", "arguments": json.dumps({"path": path, "content": "x"})}}]},
        {"role": "tool", "tool_call_id": f"c{i}", "content": "ok"}]


def _picture(kb=1400):
    return {"role": "user", "content": [{"type": "text", "text": "use this logo"}, {
        "type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * kb * 1000}}]}


# ---------- pictures ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("win", [32_768, 128_000, 1_000_000])
def test_a_picture_does_not_push_the_chat_out_of_the_request(win):
    msgs = [{"role": "system", "content": "s"}, _u("The budget is 4,200 EUR")]
    for i in range(20):
        msgs += [_u(f"note {i}"), _a()]
    msgs += [_picture(), _a(), _picture(), _a(), _picture()]
    sent, _, _ = CTX.fit(msgs, [], win)
    assert sent == msgs                                      # three pictures are about 5,000 tokens, not 4 million letters
    assert CTX.estimate(msgs) < 7000                         # what a local server's reported usage is compared with


def test_the_place_of_a_picture_and_a_file_sent_earlier_survives():
    from meshpool_harness import attach_notes as AN
    hidden = "\n\n".join([AN.note("logo (1).png", "/data/a b/logo (1).png", b"\x89PNG\r\n\x1a\n", shown=True),
                          AN.note("rates.pdf", "/data/rates.pdf", b"%PDF-1.4")])
    said = K.user_words([_u("Put my logo on every slide\n\n\u200b" + hidden)])
    assert "Put my logo on every slide" in said and "/data/a b/logo (1).png" in said and "/data/rates.pdf" in said


# ---------- the person's own words -------------------------------------------------------------------------------------
def test_one_pasted_document_does_not_push_out_the_instructions():
    said = K.user_words([_u("Always use EUR"), _a(), _u("The contract:\n" + "clause text " * 2000), _a(), _u("go on")])
    assert "Always use EUR" in said and "The contract:" in said and "go on" in said and len(said) < 8200


def test_a_repeated_word_takes_the_place_of_one():
    said = K.user_words([_u("Always use EUR"), *[_u("continue with the next one please")] * 400])
    assert "Always use EUR" in said and said.count("continue with") == 1


# ---------- files and figures ------------------------------------------------------------------------------------------
def test_the_note_names_the_latest_files_and_counts_the_rest():
    msgs = [{"role": "system", "content": "s"}, _u("task")]
    for i in range(70):
        msgs += _wrote(i, f"f{i}.md")
    msgs += [_a("x")] * 12
    assert K.compact_history(msgs)
    line = next(x for x in msgs[2]["content"].splitlines() if x.startswith("Files changed: "))
    assert "f69.md" in line and line.endswith("(+10 earlier)")
    msgs += _wrote(100, "g.md") + [_a("x")] * 12
    assert K.compact_history(msgs)
    line = next(x for x in msgs[2]["content"].splitlines() if x.startswith("Files changed: "))
    assert "f69.md" in line and "g.md" in line and line.endswith("(+11 earlier)")


def test_arabic_figures_are_facts():
    text = "الإجمالي ٤٢٠٠ جنيه مصري\nسعر المتر 12500 جنيه\nصافي الربح ١٢٪\nفي عام ٢٠٢٥ زاد البيع\nمرحبا بكم هنا"
    assert fact_lines(text).splitlines() == text.splitlines()[:4]


def test_a_failing_summary_keeps_the_last_one_and_says_so_once():
    msgs = [{"role": "system", "content": "s"}, _u("task"), _u(
        "[Earlier steps of this task were summarized to save space. x]\nDone: the cover page.\nFiles changed: see below\n"
        "Decision: the client chose blue.\n\n" + K.FACTS_MARK + "\nFiles changed: a.md\n[End of summary. x]")]
    for k in range(4):
        msgs += _wrote(k, f"b{k}.md") + [_a("x")] * 12
        assert K.compact_history(msgs)
    note = msgs[2]["content"]
    assert note.count("Done: the cover page.") == 1 and note.count("Decision: the client chose blue.") == 1
    assert note.count(K.FAILED_LINE) == 1
    assert "Files changed: a.md, b0.md, b1.md, b2.md, b3.md" in note


# ---------- a long chat, at several window sizes -----------------------------------------------------------------------
def _tokens(messages, tools):
    """A server's count: an Arabic letter costs about half a token, others a quarter."""
    n = 0.0
    for m in messages:
        t = K._text(m.get("content")) + json.dumps(m.get("tool_calls") or "", ensure_ascii=False)
        ar = len(re.findall(r"[\u0600-\u06ff]", t))
        n += ar / 2 + (len(t) - ar) / 4 + 4
    return int(n + len(json.dumps(tools or [])) / 4)


def _paired(messages):
    want: set = set()
    for m in messages:
        if m["role"] == "tool":
            if m["tool_call_id"] not in want:
                return False
            want.discard(m["tool_call_id"])
        elif want:
            return False
        else:
            want = {c["id"] for c in m.get("tool_calls") or []}
    return not want


@pytest.mark.parametrize("win,ar", [(16_384, True), (32_768, False), (128_000, False)])
def test_every_request_of_a_long_chat_carries_what_the_person_asked_for(tmp_path, monkeypatch, win, ar):
    """40 turns with two steps each. Turn 3 sets the rules; turn 6 pastes a text far larger than the window. After it
    compaction never ran again (its size was the bar), so each request silently dropped the older messages."""
    monkeypatch.setenv("MESHPOOL_CONTEXT_WINDOW", str(win))
    fill = "نص طويل من التقرير يشرح الخطوة التالية. " if ar else "A long paragraph that explains the next step. "
    rule = "استخدم اليورو دائما والميزانية ٤٨٧٥٠" if ar else "Always use EUR, the budget is 48,750"
    evs, sizes, turn, script, wrong = [], [], [0], [], []
    a = Agent(str(tmp_path), mode="auto", emit=evs.append)

    def post(base, key, body, stream):
        ms = body["messages"]
        if not _paired(ms):
            wrong.append(f"turn {turn[0]}: a tool call was split from its result")
        need = _tokens(ms, body.get("tools")) + int(body.get("max_tokens") or 0)
        if need > win:
            raise RuntimeError(f"HTTP 400: This model's maximum context length is {win} tokens. However, you requested "
                               f"{need} tokens.")
        if turn[0] >= 3 and rule not in "\n".join(K._text(m.get("content")) for m in ms):
            wrong.append(f"turn {turn[0]}: the rule was gone")
        return {"choices": [{"message": script.pop(0), "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    per = max(8, win // 2000)
    for k in range(40):
        turn[0] = k
        text = rule if k == 3 else f"{k}: go on with part {k}"
        if k == 6:
            text += "\n" + fill * (win * 5 // len(fill))
        call = lambda n: {"content": "", "tool_calls": [{"id": f"c{k}{n}", "type": "function", "function": {   # noqa: E731
            "name": "exec_command", "arguments": json.dumps({"cmd": f"echo {k} {n}"})}}]}
        script[:] = [call("a"), call("b"), {"content": f"Part {k} done. " + fill * per}]
        a.send(text)
        sizes.append(core._context_size(a.messages))
    assert not wrong, f"{len(wrong)} requests, first {wrong[0]}"
    assert sizes[-1] < max(60_000, win * 3.5)                 # it does not grow for ever
    said = [e["text"] for e in evs if e.get("type") == "status" and "longer than" in e["text"]]
    assert sum("Your message is longer" in t for t in said) == 1        # about the one long message, once
