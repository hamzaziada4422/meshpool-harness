"""meshpool's own service says which limit is reached in a few fixed sentences: one model's month, a person's budget, the
company's. Each stops the work with a sentence that says what helps. Every other answer is read as before."""
import json
import re
from pathlib import Path

import pytest

from meshpool_harness.agent import goal as G
from meshpool_harness.agent import make_image as MI
from meshpool_harness.core import client as CL
from meshpool_harness.core import errtext as ET
from meshpool_harness.core import wire
from meshpool_harness.harnesses import acp as A

STRINGS = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui" / "strings"
MODEL = "This month's allowance for this model is used. Switch to another model to go on, or wait until next month."
PERSON = "The spending limit set for you is reached. Ask your workspace admin to raise it."
COMPANY = "Your company has used its credit or budget. Ask your workspace admin to add more."
OWN = [
    (MODEL, "You have used this month's allowance for Balanced."),
    (MODEL, "You have used this month's allowance for Nemotron 3.5 Super VL."),
    (PERSON, "Budget has been exceeded! Key=seat. You have used $12.00 of your $12.00 monthly budget. Ask your workspace admin to raise it."),
    (PERSON, "Budget has been exceeded! Key=seat. You have used your monthly budget. Ask your workspace admin to raise it."),
    (PERSON, "Budget has been exceeded! Key=seat. You have used your monthly budget. Ask your workspace admin to raise it. (reference: 0a1b2c3d4e5f)"),
    (PERSON, "Budget has been exceeded! Key=some-name (sk-...AB1C) Current cost: 5.66e-05, Max budget: 5e-05"),
    (PERSON, "Budget has been exceeded! User=mem_1 in Team=t Current cost: 1, Max budget: 1"),
    (PERSON, "Budget has been exceeded! TeamMember=mem_1 Team=t Current cost: 1, Max budget: 1"),
    (COMPANY, "Budget has been exceeded! Team=workspace. Your company has used its available credit or budget. Ask your workspace admin to add more."),
    (COMPANY, "Budget has been exceeded! Team=workspace. Your company has used its available credit or budget. Ask your workspace admin to add more. (reference: 0a1b2c3d4e5f)"),
    (COMPANY, "Budget has been exceeded! Team=team-acme Current cost: 9.5, Max budget: 0.0"),
]
NOT_OWN = [     # near misses: words of the list inside another sentence, another status, or a limit that clears by itself
    (429, "Rate limit reached. This month's allowance is not affected.", "rate_limit", "net"),
    (429, "You have used this month's allowance for Balanced. Retrying in 5 seconds.", "rate_limit", "net"),
    (429, "If you have used this month's allowance for Balanced, ask your admin.", "rate_limit", "net"),
    (429, "Your monthly allowance for Balanced is used.", "rate_limit", "net"),
    (429, "Your team has reached its budget of 60 requests per minute.", "rate_limit", "net"),
    (503, "You have used this month's allowance for Balanced.", "transient", "net"),
    (400, "You have used this month's allowance for Balanced.", "bad_request", "other"),
    (429, "Budget has been exceeded! Organization=o Current cost: 1, Max budget: 1", "quota", "net"),
    (503, "You have used this month's allowance for Balanced. (an error event in the reply stream)", "transient", "net"),
    (400, "messages[0]: 'You have used this month's allowance for Balanced.' is not valid", "bad_request", "other"),
]
SHAPES = {"bare": str, "429 first": lambda m: f"429: {m}", "error": lambda m: json.dumps({"error": {"message": m, "type": "None", "code": "429"}}),
          "detail": lambda m: json.dumps({"detail": m}), "python": lambda m: str({"error": {"message": m}}),
          "tails": lambda m: json.dumps({"detail": m}) + " [retry-after: 5] [request id: abc]"}


@pytest.fixture(autouse=True)
def ours(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MH_PROVIDER", raising=False)
    monkeypatch.setattr("meshpool_harness.providers._read", dict)


def _engine_says(tmp_path, monkeypatch, line):
    (tmp_path / "logs").mkdir(exist_ok=True)
    (tmp_path / "logs" / "errors.log").write_text(f"x ERROR [s1] a: API call failed after 3 retries. {line} | provider=custom\n")
    monkeypatch.setattr("meshpool_harness.harnesses.hermes_home", lambda: tmp_path)
    return A._engine_model_failure({"id": "hermes"}, 0, "s1")


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("words, sent", OWN)
def test_an_own_limit_stops_and_says_what_helps(words, sent, shape, tmp_path, monkeypatch):
    body = SHAPES[shape](sent)
    raw = f"meshpool HTTP 429: {body}"
    assert CL.classify_error(raw) == "quota"
    assert ET.outside(raw)[0] == ET.outside("QUOTA: " + raw)[0] == words
    assert G.error_kind(raw) == G.error_kind(words) == "other"      # a goal pauses, and its own limits still count
    for line in (f"HTTP 429: {body}", f"Error code: 429 - {body}"):
        said = _engine_says(tmp_path, monkeypatch, line)
        assert said.startswith(words) and "files made so far are kept" in said and G.error_kind(said) == "other", said


@pytest.mark.parametrize("words, sent", OWN)
def test_a_picture_that_meets_an_own_limit(words, sent):
    kind = {MODEL: "pic.limit_model", PERSON: "pic.limit_person", COMPANY: "pic.limit_company"}[words]
    for d in ({"error": {"message": sent}}, {"detail": sent}, {"message": sent}):
        assert MI._why_key(429, d) == kind
        said = MI._why(429, d, "https://llm.meshpool.ai/v1")
        assert said == (words if words != MODEL else MI.MONTH_USED) and "Balanced" not in said
    assert MI._why_key(429, {"error": {"message": "Rate limit reached"}}) == "pic.no_busy"


@pytest.mark.parametrize("code", ["429", 429, None])
def test_an_own_limit_told_inside_a_stream(code):
    err = {"message": OWN[0][1], **({"code": code} if code else {})}
    with pytest.raises(RuntimeError) as e:
        wire.sse_to_chat([f"data: {json.dumps({'error': err})}\n".encode(), b"\n"])
    assert CL.classify_error(str(e.value)) == "quota" and ET.outside(str(e.value))[0] == MODEL


@pytest.mark.parametrize("status, sent, chat, goal", NOT_OWN)
@pytest.mark.parametrize("shape", ["bare", "error", "detail"])
def test_any_other_answer_is_read_as_before(status, sent, chat, goal, shape):
    raw = f"meshpool HTTP {status}: " + SHAPES[shape](sent).replace('"429"', f'"{status}"')
    assert (CL.classify_error(raw), G.error_kind(raw)) == (chat, goal)
    assert ET.outside(raw)[0] not in (MODEL, PERSON, COMPANY)


def test_only_the_message_of_an_answer_counts():
    raw = "HTTP 429: " + json.dumps({"error": {"message": "Rate limit reached; retry in 5 seconds.", "param": OWN[0][1]}})
    assert CL.classify_error(raw) == "rate_limit" and "limiting requests" in ET.outside(raw)[0]


def test_an_error_that_only_begins_with_the_apps_words_is_read_as_before():
    for raw in (f"Error: {PERSON} HTTP 503: upstream timed out", f"RuntimeError: {PERSON} (HTTP 503: upstream timed out)"):
        assert "problem on its side" in ET.outside(raw)[0]


def test_a_sentence_quoted_after_another_one_is_read_as_before():
    raw = "HTTP 429: Rate limit reached; retry in 1 second. Previous response: " + OWN[0][1]
    assert CL.classify_error(raw) == "rate_limit" and MI._why_key(429, {"error": {"message": raw[10:]}}) == "pic.no_busy"


@pytest.mark.parametrize("words", [MODEL, PERSON, COMPANY])
def test_a_goal_at_its_last_turn_ends_there(words):
    st = {"status": "active", "turns": 5, "budgets": {"turns": 5}}
    assert G.exhausted(st) and G.decide(st, {"error": G.error_kind(words)})["action"] == "stopped"
    st["turns"] = 1
    assert G.decide(st, {"error": G.error_kind(words)})["action"] == "paused"


def test_a_service_set_by_its_address_alone_is_not_ours(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://models.example.com/v1")
    monkeypatch.delenv("MESHPOOL_API_KEY", raising=False)
    monkeypatch.delenv("MESHPOOL_BASE_URL", raising=False)
    said = MI._why(429, {"error": {"message": OWN[-1][1]}}, "https://models.example.com/v1")
    assert "models.example.com" in said and CL.classify_error("HTTP 429: " + OWN[0][1]) == "rate_limit"


def test_a_team_whose_name_holds_a_key_is_still_the_company():
    assert ET.outside("HTTP 429: Budget has been exceeded! Team=east-Key=ops Current cost: 2, Max budget: 1")[0] == COMPANY


def test_a_long_answer_is_told_quickly():
    import time
    t = time.time()
    assert ET.outside("HTTP 429: " + json.dumps({"detail": OWN[0][1], "note": " " * 20000 + "end"}))[0] == MODEL
    assert time.time() - t < 3


def test_a_model_changed_while_the_old_one_answers_goes_on(tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    ev, asked = [], []
    a = core.Agent(str(tmp_path), mode="ask", emit=ev.append)
    a.interactive, a._sleep = (lambda: True), (lambda s: None)

    def post(base, key, body, stream):
        asked.append(body["model"])
        if len(asked) == 1:
            a.model = "another-model"                      # the person picks another model while this call runs
            raise RuntimeError("HTTP 429: " + json.dumps({"error": {"message": OWN[0][1]}}))
        return {"choices": [{"message": {"role": "assistant", "content": "All done."}, "finish_reason": "stop"}]}, True
    a._post = post
    a.send("say hello")
    assert "another-model" in asked and not [e for e in ev if e["type"] == "error"], (asked, ev)


@pytest.mark.parametrize("words, sent", OWN)
def test_another_provider_with_the_same_words_is_read_as_before(words, sent, monkeypatch):
    monkeypatch.setenv("MH_PROVIDER", "custom")
    raw = f"meshpool HTTP 429: {sent}"
    assert CL.classify_error(raw) == ("rate_limit" if words == MODEL else "quota")
    assert ET.outside(raw)[0] not in (MODEL, PERSON, COMPANY)
    assert MI._why_key(429, {"error": {"message": sent}}) == ("pic.no_busy" if words == MODEL else "pic.no_account")


@pytest.mark.parametrize("words, sent", OWN)
def test_the_chat_stops_at_once_with_the_sentence(words, sent, tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    from meshpool_harness.ui.agent_api import _turn_outcome
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    ev, tries = [], []
    a = core.Agent(str(tmp_path), mode="ask", emit=ev.append)
    a.interactive, a._sleep = (lambda: True), (lambda s: None)

    def post(*_):
        tries.append(1)
        raise RuntimeError("HTTP 429: " + json.dumps({"error": {"message": sent}}))
    a._post = post
    a.send("build the report")
    end = [e for e in ev if e["type"] == "error"][-1]
    assert (end["text"], end["quota"], end["settings"], end["again"], len(tries)) == (words, True, "billing", True, 1)
    assert not _turn_outcome(ev)["net"]                    # a goal or a scheduled run does not wait it out


@pytest.mark.parametrize("words, sent", OWN)
def test_a_helper_call_stops_at_once_and_an_engine_passes_the_sentence_on(words, sent, monkeypatch):
    c, tries = CL.LiveClient("compact"), []

    class Refuses:
        base_url, api_key = "https://llm.meshpool.ai/v1", "k"

        def chat(self, **_):
            tries.append(1)
            e = RuntimeError("meshpool HTTP 429: meshpool is limiting requests or your quota is used up (429). Wait a minute and "
                             "try again, and check your plan's limits and balance.")
            e.body = {"error": {"message": sent}}
            raise e
    c.ledger = Refuses()
    with pytest.raises(CL.OutOfCredit) as e:
        c.chat(model="m", messages=[{"role": "user", "content": "x"}], max_tokens=10)
    said = str(e.value)
    assert said.startswith(words) and len(tries) == 1
    for text in (said, "OutOfCredit: " + said):            # an engine hands it on as text, sometimes with the error's name
        assert CL.classify_error(text) == "quota" and ET.outside(text)[0] == words


def test_each_sentence_is_in_both_languages():
    en, ar = (json.loads((STRINGS / f"{x}.json").read_text(encoding="utf-8")) for x in ("en", "ar"))
    assert [en[f"err.limit_{k}"] for k in ("model", "person", "company")] == [MODEL, PERSON, COMPANY]
    for k in [f"{a}.limit_{b}" for a in ("err", "pic") for b in ("model", "person", "company")]:
        assert en[k] and re.search(r"[\u0600-\u06ff]", ar[k]), k
