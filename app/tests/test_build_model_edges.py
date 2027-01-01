"""The model for decks and financial models beyond the first example: which words ask for one, the company's policy, sub-agents, a
model that is not there, an outside agent, and the one notice. The names and prices of the models are made up."""
import json
import threading
import time

import pytest

from meshpool_harness import config as C
from meshpool_harness import policy as POL
from meshpool_harness.agent import delegate as D
from meshpool_harness.agent import office_jobs as OJ
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import build_model as BM
from meshpool_harness.core import gateway as GW
from meshpool_harness.core import usage as U
from meshpool_harness.ui import workbench as W
from test_step_effort import agent  # noqa: F401
from test_ws09_turns import A, mk, wait_for  # noqa: F401

PRICES = {"tin-lite": {"in": 0.05, "out": 0.2}, "tin-mini": {"in": 0.08, "out": 0.3}, "ash-plain": {"in": 1, "out": 4},
          "oak-large": {"in": 6, "out": 30}, "elm-large-1": {"in": 2, "out": 12}, "elm-large-2": {"in": 2, "out": 12}}
BASE = "http://127.0.0.1:9/v1"
DECK = "Make a deck on the water cycle, 6 slides"


@pytest.fixture(autouse=True)
def prices(tmp_path, monkeypatch):
    f = tmp_path / "prices.json"
    f.write_text(json.dumps({"models": PRICES, "hosts": {"gate.example": {"note": "x", "tin-gate": {"in": 0.1, "out": 0.9}}}}))
    monkeypatch.setattr(U, "_TABLE_FILE", f)


@pytest.fixture
def chat(A, monkeypatch):  # noqa: F811
    """chat(setting, model, reply) is a real chat; chat.sent has the model of every step, chat.say(s, text) runs one message."""
    def make(setting="", model="tin-lite", reply=None, picked=None):
        make.sent = []

        def post(self, base, key, body, stream, tok=None):
            if body.get("tools"):
                make.sent.append(body["model"])
            m = (reply(self, body) if reply else None) or {"role": "assistant", "content": "Done."}
            return {"choices": [{"message": m, "finish_reason": "tool_calls" if m.get("tool_calls") else "stop"}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 2}}, False
        monkeypatch.setattr(Agent, "_post", post)
        C.write({"MESHPOOL_API_KEY": "mk-123456789", "MESHPOOL_BASE_URL": BASE, "MH_MODEL": model, "MH_BUILD_MODEL": setting})
        C.load_into_env(override=True)                                         # as every turn does first
        s = mk(A)
        s.set_mode("bypass")
        if picked:
            s.set_model(picked)
        return s

    def say(s, text):
        n, make.sent = sum(e["type"] == "turn_end" for e in s.events), []
        s.send(text)
        wait_for(lambda: s.state == "idle" and sum(e["type"] == "turn_end" for e in s.events) > n, 40, "the turn")
        return list(dict.fromkeys(make.sent))
    make.say = say
    make.notices = lambda s: [e for e in s.events if e["type"] == "stronger_model"]
    return make


def listed(*ids):
    W._MODELS.update(t=time.time(), key=BASE + "|" + "mk-123456789"[-6:], rows=[{"id": i} for i in ids], error="")


@pytest.fixture(autouse=True)
def no_list(monkeypatch):
    monkeypatch.setattr(W, "_MODELS", {"t": 0, "key": "", "rows": [], "error": ""})


# ---- the words ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "Turn notes.docx into a presentation", "Add a slide on risks to board.pptx", "mke a prsentation about cofee", "do a deck like last time",
    "اعمل عرض تقديمي عن المياه", "Fais-moi une présentation sur le café", "Make a pitch deck about our Python API", "Make board.pptx on the water cycle",
    "value Falcon Foods", "a 3-year revenue forecast with scenarios in Excel", "DCF for Falcon Foods", "Make a three-statement model for Falcon Foods", "make a forecast of sales for 2026 in excel", "ابن نموذج مالي لشركة فالكون في اكسل",
    "Write a memo about costs and build a DCF for Falcon Foods", "Read data.xlsx and make a deck of it", "What-if model for a loan in a spreadsheet",
    "Construis un modèle financier pour Falcon", "Make a loan amortization schedule in Excel", "Prepare board slides and a financial model from data.xlsx"])
def test_a_deck_or_a_financial_model(text):
    assert BM.makes(text)


@pytest.mark.parametrize("text", [
    "make slide 3 lighter", "Fix the typo on slide 2 of board.pptx", "make the title of the deck bigger", "Summarize board.pptx", "Convert board.pptx to PDF",
    "Email me the deck", "What should go in a pitch deck?", "What is a DCF?", "Write a memo about our DCF assumptions", "Write the budget speech",
    "Make a price list in Excel for 12 bouquets", "Make me a tracker for my workouts in Excel", "Change the growth rate in model.xlsx to 5%",
    "Send the budget to Sara", "Tidy up the budget", "A question about the budget: is rent in it?", "Make a folder called budgets", "create a weather forecast page", "Make a 3D model of a chair",
    "Create a login form with a model for users", "Write a python script that builds a pptx deck", "make the presentation layer of the app faster",
    "write a unit test for the forecast function", "اكتب مذكرة عن السوق", "Thanks, that is great", ""])
def test_and_what_is_neither(text):
    assert not BM.makes(text)


def test_a_short_answer_goes_on_with_the_request_until_the_file_is_there():
    ask = [{"role": "user", "content": DECK}, {"role": "assistant", "content": "How many slides, and for whom?"}]
    assert BM.builds("8, for investors", ask) and BM.builds("Go ahead and implement the plan above.", ask)
    assert BM.builds("yes", [{"role": "user", "content": "[Plan mode] Investigate, then reply with a plan.\n\n" + DECK + "\n\n\u200bnotes"}, ask[1]])
    assert not BM.builds("What is the capital of France?", ask) and not BM.builds("Write a Word memo on it", ask)
    assert not BM.builds("shorter please", [*ask, {"role": "assistant", "content": "The deck is ready: water.pptx"}])
    assert not BM.builds("yes", [{"role": "user", "content": "Rename my files"}, {"role": "assistant", "content": "All of them?"}])
    assert not BM.builds("yes", [])


# ---- the rule for economy ----------------------------------------------------------------------------------------------------
def test_economy_is_the_output_price_in_the_table():
    assert BM.economy("tin-lite") and BM.economy("tin-gate")                   # the list price, or what a gateway there bills
    assert not any(BM.economy(m) for m in ("ash-plain", "oak-large", "ash-unknown", "", None))


# ---- the chat ----------------------------------------------------------------------------------------------------------------
def test_the_chat_keeps_its_own_model(chat):
    s = chat("oak-large", picked="ash-plain")
    from meshpool_harness.ui.agent_api import read_meta
    assert chat.say(s, "What is the capital of France?") == ["ash-plain"]
    assert chat.say(s, DECK) == ["oak-large"]
    assert s.agent.model == "ash-plain" == read_meta(s.id)["model"] and s.agent.current_model() == "ash-plain" == s.view(0)["model"]
    assert C.read()["MH_MODEL"] == "tin-lite"
    assert chat.say(s, "Thanks. What is evaporation?") == ["ash-plain"]


def test_an_answer_to_its_question_and_continue_stay_on_the_model(chat):
    s = chat("oak-large", reply=lambda a, b: {"role": "assistant", "content": "For whom is it?"})
    assert chat.say(s, DECK) == chat.say(s, "investors") == chat.say(s, "Continue where you left off.") == ["oak-large"]


def test_a_change_in_settings_counts_from_the_next_message_also_when_cleared(chat):
    s = chat("")
    assert chat.say(s, DECK) == ["tin-lite"]
    C.write({"MH_BUILD_MODEL": "oak-large"})
    assert chat.say(s, "Make another deck, on rain") == ["oak-large"]
    C.write({"MH_BUILD_MODEL": ""})
    assert chat.say(s, "Make another deck, on snow") == ["tin-lite"]


@pytest.mark.parametrize("status,why", [(404, "The model `oak-large` does not exist"), (403, '{"error": {"code": "model_not_enabled", "message": "This model is not enabled for you"}}')])
def test_a_model_that_is_not_there_does_not_cost_the_deck_or_the_chats_model(chat, status, why):
    def reply(agent, body):
        if body["model"] == "oak-large":
            raise RuntimeError(f"HTTP {status}: {why}")
    s = chat("oak-large", reply=reply, picked="ash-plain")
    assert chat.say(s, DECK)[-1] == "ash-plain" and not [e for e in s.events if e["type"] == "error"]
    said = [e["text"] for e in s.events if e["type"] == "status" and "decks and financial models" in e["text"]]
    assert len(said) == 1 and "oak-large" in said[0] and "ash-plain" in said[0]
    assert s.agent.model == "ash-plain" and C.read()["MH_MODEL"] == "tin-lite"


def test_a_model_picked_while_it_works_wins(chat):
    def reply(agent, body):
        if not any(m["role"] == "tool" for m in body["messages"]):
            agent.model = "ash-plain"
            return {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "glob", "arguments": '{"pattern": "*"}'}}]}
    s = chat("oak-large", reply=reply)
    assert chat.say(s, DECK) == ["oak-large", "ash-plain"]


# ---- the company's policy ----------------------------------------------------------------------------------------------------
def test_a_model_the_policy_forbids_is_never_used_or_offered(chat, monkeypatch):
    real = POL.get
    monkeypatch.setattr(POL, "get", lambda k, *a: ["tin-lite", "elm-large-1"] if k == "allowed_models" else real(k, *a))
    listed("tin-lite", "elm-large-1", "elm-large-2", "oak-large")
    s = chat("oak-large")
    assert chat.say(s, DECK) == ["tin-lite"] and BM.for_job("slides", DECK, "tin-lite") == "tin-lite"
    assert BM.offer("tin-lite") == "elm-large-1"
    with pytest.raises(ValueError, match="organization"):
        s.set_build_model("oak-large")
    assert C.read()["MH_BUILD_MODEL"] == "oak-large"
    s.set_build_model("elm-large-1")
    assert chat.say(s, "Make another deck, on rain") == ["elm-large-1"]


# ---- sub-agents --------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,own,parent,child", [("Look into the market with a sub-agent", "", "tin-lite", "tin-lite"), (DECK, "", "oak-large", "oak-large"),
                                                   (DECK, "ash-plain", "oak-large", "ash-plain")])
def test_a_sub_agent_has_the_model_of_the_turn_or_the_one_of_its_own_setting(chat, text, own, parent, child):
    seen = []

    def reply(agent, body):
        kid = "You are a focused sub-agent" in str(body["messages"][0]["content"])
        seen.append((kid, body["model"]))
        if not kid and len(seen) == 1:
            D.run_tool(agent, {"tasks": [{"goal": "Make a deck on the prices of coffee beans"}]})      # whatever its own task says
    s = chat("oak-large", reply=reply)
    C.write({"MH_SUBAGENT_MODEL": own})
    chat.say(s, text)
    assert {m for kid, m in seen if kid} == {child} and {m for kid, m in seen if not kid} == {parent}


# ---- the engine's jobs -------------------------------------------------------------------------------------------------------
@pytest.fixture
def jobs(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "home" / "meshpool.config"))
    C.write({"MESHPOOL_API_KEY": "mk-123456789", "MESHPOOL_BASE_URL": BASE})
    monkeypatch.setattr(OJ, "JOBS", {})
    monkeypatch.setattr(O, "JOBS", OJ.JOBS)
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    monkeypatch.setattr(O, "_scope", lambda: "chat-m")
    monkeypatch.setattr(OJ, "run", lambda jid, *a, **k: (OJ.JOBS[jid].update(done=1.0), OJ.JOBS[jid]["event"].set()))
    monkeypatch.setattr(O._CALL, "model", "tin-lite", raising=False)

    def model(engine, request):
        had = set(OJ.JOBS)
        try:
            O._engine(engine, request, [])
        except Exception as e:  # noqa: BLE001 - nothing was built, so its report has nothing to report on
            assert set(OJ.JOBS) - had, e
        cmd = OJ.JOBS[(set(OJ.JOBS) - had).pop()]["cmd"]
        return cmd[cmd.index("--model") + 1]
    return model


def test_the_office_server_reads_the_setting_as_it_is_now(jobs, monkeypatch):
    monkeypatch.setenv("MH_BUILD_MODEL", "oak-large")                          # its own copy, from the day it started
    assert jobs("slides", "A deck on the water cycle") == "oak-large"
    C.write({"MH_BUILD_MODEL": ""})                                            # cleared since
    assert jobs("slides", "A deck on the rain") == "tin-lite"
    C.write({"MH_BUILD_MODEL": "elm-large-1"})
    assert jobs("slides", "A deck on the snow") == "elm-large-1"


@pytest.mark.parametrize("request_,used", [("Build a DCF model for Falcon Foods", "oak-large"), ("a 3-year revenue forecast with scenarios", "oak-large"),
                                           ("Which month sold most?", "tin-lite"), ("List the ten largest customers", "tin-lite")])
def test_a_data_job_only_when_it_is_a_financial_model(jobs, request_, used):
    C.write({"MH_BUILD_MODEL": "oak-large"})
    assert jobs("data", request_) == used


def test_office_task_starts_its_deck_on_it_too(chat, monkeypatch, tmp_path):
    s, got = chat("oak-large", picked="ash-plain"), []
    monkeypatch.setattr(s.agent, "_deck_brief", lambda args: args["request"], raising=False)
    monkeypatch.setattr(OJ, "start", lambda engine, *a, model=None, **k: (got.append((engine, model)), ("j1", "refused"))[1])
    monkeypatch.setattr(OJ, "refusal_text", lambda *a, **k: "no")
    for engine, words in (("slides", "A deck on the water cycle for the board, six slides"), ("data", "Which month of sales.csv sold the most units, and why?")):
        s.agent._office({"engine": engine, "request": words})
    assert got == [("slides", "oak-large"), ("data", "ash-plain")]


def test_the_same_deck_again_is_made_on_the_new_model_and_not_handed_back(tmp_path, monkeypatch, jobs):
    monkeypatch.setattr(OJ, "_made", lambda j: True)
    monkeypatch.setattr(OJ, "_hollow_made", lambda j: False)

    def start(model):
        jid, how = OJ.start("slides", "A deck on the water cycle", [], tmp_path, scope="c", model=model)
        OJ.JOBS[jid].update(done=time.time(), result={"ok": True})
        return jid, how
    first, _ = start("tin-lite")
    assert start("tin-lite") == (first, "done") == start("ash-plain")            # nothing chosen: as it always was
    C.write({"MH_BUILD_MODEL": "oak-large"})
    again, how = start("oak-large")
    assert again != first and how == "" and start("oak-large") == (again, "done")


# ---- an agent outside ---------------------------------------------------------------------------------------------------------
def test_an_outside_agent_goes_there_for_the_turn_and_back(monkeypatch):
    from meshpool_harness.harnesses.acp import ACPAgent
    a = ACPAgent.__new__(ACPAgent)
    a.manifest, a.available_models, a.model, a.acp_session = {"id": "h", "models": "meshpool"}, [], None, "s1"
    a._p, told = type("P", (), {"poll": lambda self: None})(), []
    a._request = lambda what, p, timeout=0: told.append(p["modelId"])
    monkeypatch.setenv("MH_MODEL", "tin-lite")
    monkeypatch.setattr("meshpool_harness.providers.configured_model", lambda *x: "tin-lite")
    a.use_for_turn("")
    assert told == [] and a._model_wanted() is None                            # nothing chosen: not one request more
    a.use_for_turn("oak-large")
    assert a.current_model() == "tin-lite" and a.model is None
    a.use_for_turn("oak-large")
    a.use_for_turn("")
    assert told == ["oak-large", "tin-lite"]
    a.model = "ash-plain"
    a.use_for_turn("oak-large")
    a.use_for_turn("")
    assert told[2:] == ["oak-large", "ash-plain"]


@pytest.mark.parametrize("harness,used", [({"type": "acp", "models": "meshpool"}, "oak-large"), ({"type": "acp", "models": "harness"}, ""),
                                          ({"type": "acp", "models": "meshpool", "providers": ["chatgpt"]}, "")])
def test_the_chat_tells_an_outside_agent_only_what_it_can_run(chat, harness, used):
    s, told = chat("oak-large"), []
    s.harness, s.agent = {"id": "h", "name": "H", **harness}, type("Out", (), {"use_for_turn": lambda self, m: told.append(m), "current_model": lambda self: "tin-lite"})()
    s._build_turn(DECK)
    s._build_turn("What is the capital of France?")
    assert told == [used, ""]


# ---- the notice --------------------------------------------------------------------------------------------------------------
def test_it_stands_under_the_message_and_is_kept_with_the_chat(chat):
    listed("tin-lite", "oak-large")
    s = chat()
    chat.say(s, DECK)
    kinds = [e["type"] for e in s.events]
    assert kinds.index("stronger_model") == kinds.index("user") + 1
    n, = chat.notices(s)
    assert (n["have"], n["offer"]) == ("tin-lite", "oak-large")
    from meshpool_harness.ui.agent_api import _KEEP
    assert "stronger_model" in _KEEP


@pytest.mark.parametrize("rows,fav,offer", [((), "", ""), (("tin-lite", "tin-mini", "ash-plain", "ash-unknown"), "", ""),
                                            (("oak-large", "elm-large-1", "elm-large-2"), "", "elm-large-2"), (("oak-large", "elm-large-2"), "oak-large", "oak-large")])
def test_a_name_only_from_the_accounts_own_list_and_without_a_request(chat, monkeypatch, rows, fav, offer):
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("the notice asked the network"))
    monkeypatch.setattr(W, "models", lambda *a, **k: pytest.fail("the notice asked for the list"))
    if rows:
        listed(*rows)
    s = chat()
    C.write({"MH_FAVORITE_MODELS": fav})
    assert BM.offer("tin-lite") == offer
    n, = [s._stronger_model()]
    assert n == {"type": "stronger_model", "have": "tin-lite", "offer": offer}


def test_a_list_of_another_account_names_nothing(chat):
    listed("oak-large")
    W._MODELS["key"] = "https://other.example/v1|567890"
    chat()
    assert BM.offer("tin-lite") == ""


def test_once_in_all_chats_after_a_restart_and_from_two_at_once(chat):
    s = chat()
    out = []
    ts = [threading.Thread(target=lambda: out.append(BM.tell_once("tin-lite"))) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(out) == [False] * 5 + [True]
    assert s._stronger_model() is None and BM.tell_once("key:TIN-lite") is False and BM.tell_once("tin-mini")
    (C.home() / "cache" / "stronger_model_told.json").write_text("{ broken")
    assert BM.tell_once("tin-lite") and not BM.tell_once("tin-lite")


def test_a_scheduled_run_does_not_use_the_one_notice_up(chat):
    s = chat()
    s.scheduled = {"id": "t1"}
    assert s._stronger_model() is None
    s.scheduled = None
    assert s._stronger_model()


@pytest.mark.parametrize("name", ["make_deck", "mcp__meshpool-office__make_deck", "meshpool_office_add_slides"])
def test_a_deck_the_words_did_not_give_away_is_told_at_its_first_step(chat, name):
    s = chat()
    s.emit({"type": "tool_start", "id": "c0", "name": "check_deck"})
    assert not chat.notices(s)
    s.emit({"type": "tool_start", "id": "c1", "name": name})
    s.emit({"type": "tool_start", "id": "c2", "name": name})
    assert len(chat.notices(s)) == 1


def test_the_button_saves_it_and_only_a_name_the_account_has(chat):
    from meshpool_harness.ui import agent_api as api
    listed("tin-lite", "oak-large")
    s = chat()
    with pytest.raises(ValueError, match="does not offer"):
        s.set_build_model("ash-unknown")
    with pytest.raises(ValueError):
        s.set_build_model("")
    api.session_action(s.id, "build_model", {"model": "oak-large", "since": 0})
    assert C.read()["MH_BUILD_MODEL"] == "oak-large" and s.agent.model is None
    assert chat.say(s, DECK) == ["oak-large"] and not chat.notices(s)


def test_the_terminal_has_a_line_of_its_own():
    a, b = BM.line({"have": "tin-lite", "offer": "oak-large"}), BM.line({"have": "tin-lite", "offer": ""})
    assert "tin-lite" in a and "such as oak-large," in a and "such as" not in b and all("next build" in x and "—" not in x for x in (a, b))


# ---- the lower thinking level on routine steps (MH_STEP_EFFORT) has a second try of its own -----------------------------------
@pytest.fixture
def routine(agent, monkeypatch):  # noqa: F811
    """routine(answer): one request of a routine step, on oak-large for this deck; the (model, level) of all that were sent."""
    monkeypatch.setattr(Agent, "_sleep", lambda self, s: None)
    agent.model = "tin-lite"

    def run(answer):
        agent.turn_model, sent = ("oak-large", agent.model), []

        def post(base, key, body, stream):
            sent.append((body["model"], body.get("reasoning_effort")))
            if why := answer(*sent[-1]):
                raise RuntimeError(why)
            return {"choices": [{"message": {"role": "assistant", "content": "Done."}, "finish_reason": "stop"}]}, False
        monkeypatch.setattr(agent, "_post", post)
        try:
            agent._chat_call({"in": 0, "out": 0, "cached": 0, "calls": 0})
        except RuntimeError as e:
            sent.append(str(e)[:8])
        return sent
    return run


LEVEL = "HTTP 422: reasoning_effort: Input should be high or max"


def test_a_refused_level_and_a_refused_model_cost_one_more_request_each(routine):
    gone = 'HTTP 403: {"error": {"code": "model_not_enabled", "message": "This model is not enabled for you"}}'
    sent = routine(lambda model, level: LEVEL if level else gone if model == "oak-large" else "")
    assert sent == [("oak-large", "low"), ("oak-large", None), ("tin-lite", "low"), ("tin-lite", None)]


def test_a_refused_level_gives_no_further_tries_to_a_service_that_fails(routine, monkeypatch):
    monkeypatch.setattr(GW.Health, "check", lambda *a, **k: "up")      # it answers, and only this request fails
    down = "HTTP 500: internal error"
    plain = routine(lambda model, level: down)
    first = routine(lambda model, level: LEVEL if level else down)
    assert len(plain) > 2 and first[1:] == [(m, None) for m, _ in plain[:-1]] + plain[-1:]
