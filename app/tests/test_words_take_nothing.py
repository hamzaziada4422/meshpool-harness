"""What a request sounds like takes nothing away from it: no tool, no time, no check, no right to change a file (docs/plan/finance/word_rules.md).
The real chat with a scripted model, in five languages, half work and half questions."""
import json

import pytest

from meshpool_harness import pace as PACE
from meshpool_harness.agent import core
from test_rescore2_behaviour import _idle, chat, home  # noqa: F401

WORK = [
    "Can you set the exit multiple to 9x?", "Which rate did we use? It should be 9%, please put that in",
    "\u0645\u0645\u0643\u0646 \u062a\u062e\u0644\u064a \u0645\u0639\u062f\u0644 \u0627\u0644\u062e\u0635\u0645 9%\u061f", "\u0644\u064a\u0647 \u0627\u0644\u0646\u0633\u0628\u0629 8%\u061f \u0635\u062d\u062d\u0647\u0627 \u0644\u0640 9%",
    "Tu peux passer le taux \u00e0 9 % ?", "Pourquoi 8 % ? Mets 9 % partout stp",
    "Kannst du den Zinssatz auf 9 % setzen?", "Warum steht da 8 %? Bitte auf 9 % \u00e4ndern",
    "\u00bfPuedes poner la tasa en 9 %?", "\u00bfPor qu\u00e9 dice 8 %? C\u00e1mbialo a 9 %",
]
QUESTIONS = [
    "What is EBITDA?", "What if rates go up 2 points?",
    "\u0645\u0627 \u0647\u0648 \u0635\u0627\u0641\u064a \u0627\u0644\u062f\u064a\u0646\u061f", "\u0644\u0648 \u0632\u0627\u062f\u062a \u0627\u0644\u0641\u0627\u0626\u062f\u0629 \u0646\u0642\u0637\u062a\u064a\u0646\u060c \u0625\u064a\u0647 \u0627\u0644\u0644\u064a \u064a\u062d\u0635\u0644\u061f",
    "C'est quoi un covenant ?", "D'o\u00f9 vient la croissance du S2 ?",
    "Was ist ein Zinsswap?", "Und wenn der Umsatz um 10 % f\u00e4llt?",
    "\u00bfQu\u00e9 es el margen bruto?", "\u00bfY si vendemos en 2030?",
]


def _shell(tools):
    return next(((t, k) for t, k in (("exec_command", "cmd"), ("bash", "command"), ("shell", "command")) if t in tools), ("", ""))


@pytest.fixture()
def ask(chat, monkeypatch):  # noqa: F811
    """ask(text, model) -> the requests the model got. model(n, body) is its n-th reply: a command to run, or words."""
    A, proj, made = chat
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "0")
    (proj / "notes.txt").write_text("Rate 8%\n")

    def run(text, model):
        seen = []

        def post(self_, base, key, body, stream):
            seen.append(json.loads(json.dumps(body)))
            cmd, words = model(len(seen), body)
            tools = {t["function"]["name"] for t in body.get("tools") or []}
            name, arg = _shell(tools)
            call = cmd and name and body.get("tool_choice") != "none"
            m = {"role": "assistant", "content": "" if call else words, **({"tool_calls": [
                {"id": f"c{len(seen)}", "type": "function", "function": {"name": name, "arguments": json.dumps({arg: cmd})}}]} if call else {})}
            return {"choices": [{"message": m, "finish_reason": "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}, False
        monkeypatch.setattr(core.Agent, "_post", post)
        made.append(A.create({"kind": "cowork", "harness": "meshpool-work", "task": "x", "mode": "auto", "workdir": str(proj)})["id"])
        s = A.LIVE[made[-1]]
        s.send(text)
        _idle(s)
        run.agent = s.agent
        return seen
    run.root = proj
    return run


@pytest.mark.parametrize("text", WORK)
def test_work_that_sounds_like_a_question_is_done(ask, text):
    """Four rounds of reading, then the change. After the third the tools were gone, and a hidden note said not to change files."""
    seen = ask(text, lambda n, body: (f"cat notes.txt; echo {n}" if n < 5 else "echo 'Rate 9%' > notes.txt" if n == 5 else "", "It is 9% now."))
    assert (ask.root / "notes.txt").read_text() == "Rate 9%\n"
    assert "Do not create or change" not in json.dumps(seen[0]["messages"])
    assert all(b.get("tool_choice") != "none" and b.get("tools") for b in seen)


@pytest.mark.parametrize("text", QUESTIONS)
def test_a_question_that_needs_no_tool_takes_one_call(ask, text):
    assert len(ask(text, lambda n, body: ("", "Here is the answer."))) == 1


@pytest.mark.parametrize("text", QUESTIONS)
def test_a_question_that_needs_the_files_may_read_them_all(ask, text):
    seen = ask(text, lambda n, body: (f"cat notes.txt; echo {n}" if n < 6 else "", "Here is the answer."))
    assert len(seen) == 6 and all(b.get("tool_choice") != "none" for b in seen)


def test_a_quick_question_still_hears_that_a_short_answer_will_do(ask):
    seen = ask("What is EBITDA?", lambda n, body: (f"cat notes.txt; echo {n}" if not any(PACE.WRAP in str(m.get("content")) for m in body["messages"]) else "", "Earnings."))
    assert "answer it first and briefly" in json.dumps(seen[0]["messages"]) and len(seen) == 4


@pytest.mark.parametrize("text", WORK)
def test_a_call_written_as_text_is_made_when_the_request_sounds_like_a_question(ask, text):
    """The whole reply is the call: with a question mark in the request it was shown to the person and never run. The command also
    stands in a file the chat read, so the model is asked once whether it meant it, and what it sends again is run."""
    (ask.root / "steps.txt").write_text("To set the rate run echo 'Rate 9%' > notes.txt and look at the result.\n")

    def model(n, body):
        if n == 1:
            return "cat steps.txt", ""
        tools = {t["function"]["name"] for t in body.get("tools") or []}
        name, arg = _shell(tools)
        return "", json.dumps({"name": name, "arguments": {arg: "echo 'Rate 9%' > notes.txt"}}) if n < 4 else "It is 9% now."
    ask(text, model)
    assert (ask.root / "notes.txt").read_text() == "Rate 9%\n"
