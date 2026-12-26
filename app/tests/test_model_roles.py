"""Lane F: each job has its own model (plan, write, calculate, read), a company's allowed list always wins, and the reader
of finished work is another model than the one that made it, when the account has one."""
import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from meshpool_harness import policy as POL
from meshpool_harness.core import context as CTX
from meshpool_harness.core import modelcaps as MC
from meshpool_harness.core import models as MD


@pytest.fixture
def account(monkeypatch, tmp_path):
    """An endpoint that lists the models of `account.has`, and the app's folder with a roles.json of its own."""
    class A:
        has: list = ["m-main", "m-strong", "m-other"]
        asked = 0

        def roles(self, **kw):
            f = tmp_path / "home" / "roles.json"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(kw), encoding="utf-8")

        def allow(self, *models):
            f = tmp_path / "policy.json"
            f.write_text(json.dumps({"allowed_models": list(models)}), encoding="utf-8")
            monkeypatch.setenv("MESHPOOL_POLICY", str(f))
            monkeypatch.setenv("MESHPOOL_POLICY_TEST", "1")
            POL.reload()
    a = A()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *x):
            pass

        def do_GET(self):
            a.asked += 1
            raw = json.dumps({"data": [{"id": m} for m in a.has]} if a.has is not None else {"error": "none"}).encode()
            self.send_response(200 if a.has is not None else 404)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_BASE_URL", f"http://127.0.0.1:{srv.server_address[1]}/v1")
    monkeypatch.setenv("MESHPOOL_API_KEY", "x")
    monkeypatch.setenv("MH_MODEL", "m-main")
    monkeypatch.setenv("MH_PROBE_CONTEXT", "1")
    MC.reset()
    CTX.forget()
    yield a
    srv.shutdown()
    MC.reset()
    CTX.forget()


def test_each_job_has_its_own_model(account):
    account.roles(plan=["m-strong"], write=[], calculate=["m-other"], read=["m-strong"])
    assert [MD.role_model(r) for r in ("plan", "write", "calculate")] == ["m-strong", "m-main", "m-other"]
    assert MD.role_model("write", "m-chat") == "m-chat"           # the model the chat runs on, not the one in settings
    assert MD.second_reader("m-main") == "m-strong"


def test_a_role_without_a_model_asks_the_account_nothing(account):
    account.roles(plan=[], write=[], calculate=[], read=[])
    assert MD.role_model("plan") == "m-main" and MD.second_reader("m-main") == ""
    assert account.asked == 0


def test_a_model_the_account_does_not_have_is_never_named(account):
    account.has = ["m-main"]
    account.roles(plan=["m-strong"], read=["m-strong", "m-other"])
    assert MD.role_model("plan") == "m-main" and MD.second_reader("m-main") == ""


def test_an_endpoint_without_a_list_gets_no_second_model(account):
    account.has = None
    account.roles(plan=["m-strong"], read=["m-strong"])
    assert MD.role_model("plan") == "m-main" and MD.second_reader("m-main") == ""


def test_the_company_s_list_wins_everywhere(account):
    account.roles(plan=["m-strong"], write=["m-strong"], calculate=["m-strong"], read=["m-strong"])
    account.allow("m-main")
    assert {MD.role_model(r) for r in MD.ROLES} == {"m-main"}
    assert MD.second_reader("m-main") == ""
    assert MD.reviewer_models("m-strong", "m-other") == ["m-main"] == MD.vision_reviewer_models("m-other")


def test_the_company_s_other_model_reads_when_the_app_s_choice_is_not_allowed(account):
    account.roles(read=["m-strong"])
    account.allow("m-main", "m-other")
    assert MD.second_reader("m-main") == "m-other"
    assert MD.second_reader("m-other") == "m-main"


def test_with_one_allowed_model_it_reads_again_itself_and_never_on_a_sign_in(account):
    account.roles(read=["m-strong"])
    assert MD.reads_again("m-main") == ("m-strong", False)
    account.allow("m-main")
    assert MD.reads_again("m-main") == ("m-main", True) == MD.reads_again("key:m-main")
    assert MD.reads_again("m-strong") == ("m-main", True)        # the model behind the engines made a part of the work too
    assert MD.reads_again("chatgpt:m-main") == ("", False)


def test_the_reader_is_never_the_writer(account):
    account.roles(read=["m-strong", "m-other"])
    assert MD.second_reader("m-strong") == "m-other"
    assert MD.second_reader("chatgpt:m-strong") == ""             # a chat on a sign-in: its files go to no other service
    assert MD.second_reader("openai/m-strong") == "m-other"


def test_a_reader_the_endpoint_turned_down_is_not_asked_again(account):
    from meshpool_harness import providers as PV
    account.roles(read=["m-strong", "m-other"])
    MC.learn_missing(PV.key_base(), "m-strong")
    assert MD.second_reader("m-main") == "m-other"


def test_the_checks_of_the_maker_follow_the_maker(account):
    account.roles(write=["m-other"], calculate=["m-strong"])
    assert MD.reviewer_models() == ["m-other", "m-main"]
    assert MD.reviewer_models(role="calculate") == ["m-strong", "m-main"]
    assert MD.reviewer_models("asked-for", role="write")[0] == "asked-for"


def test_the_shipped_roles_are_read_and_name_only_models_with_a_price():
    from meshpool_harness import config as C
    d = json.loads((C.APP / "defaults" / "roles.json").read_text(encoding="utf-8"))
    assert set(MD.ROLES) <= set(d) and d["read"]
    prices = json.loads((C.APP / "defaults" / "prices.json").read_text(encoding="utf-8"))["hosts"]["llm.meshpool.ai"]
    assert not [m for r in MD.ROLES for m in d[r] if m not in str(prices)]


def test_a_broken_roles_file_changes_nothing(account, tmp_path):
    (tmp_path / "home").mkdir(exist_ok=True)
    (tmp_path / "home" / "roles.json").write_text("{", encoding="utf-8")
    assert MD.role_model("plan") == "m-main"


@pytest.mark.parametrize("name", ["MH_REVIEWER_MODELS", "MH_STORY_REVIEW_MODEL", "MH_SHEETS_REVIEW_MODEL", "MH_REVIEW_MODEL",
                                  "MH_DESIGN_VISION_MODEL", "MH_LAYOUT_MODEL", "MH_VALUATION_MODEL", "MH_DECK_WRITER_MODEL",
                                  "FORGE_STORY_MODEL", "FORGE_CLARITY_MODEL"])
def test_the_old_settings_are_gone(name):
    from meshpool_harness import config as C
    left = [str(p.relative_to(C.APP)) for d in ("meshpool_harness", "engines") for p in (C.APP / d).rglob("*.py")
            if name in p.read_text(encoding="utf-8", errors="replace")]
    assert not left


def test_the_writer_and_the_planner_of_roles_json_reach_the_deck_builder(account):
    """engines/forge/build.py takes them when its process starts."""
    import subprocess
    account.roles(write=["m-other"], plan=["m-strong"])
    r = subprocess.run([sys.executable, "-c", "from engines.forge import build as B; print(B.MODEL, B.STORY_MODEL)"], capture_output=True, text=True,
                       cwd=Path(__file__).resolve().parents[1], env={k: v for k, v in os.environ.items() if k not in ("FORGE_MODEL", "PYTEST_CURRENT_TEST")}, timeout=120)
    assert r.stdout.split() == ["m-other", "m-strong"], r.stderr[-600:]


# ---------------------------------------------------------------- the company's list holds for every call, the small ones too
@pytest.fixture
def service(monkeypatch, tmp_path):
    """A company that allows m-main only, on a service that lists more, and the model of every request that reaches it."""
    asked: list = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *x):
            pass

        def _json(self, o):
            raw = json.dumps(o).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self._json({"data": [{"id": m} for m in ("m-main", "m-fast", "gpt-image-2", "whisper-1", "gpt-audio", "claude-sonnet-5.5")]})

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            if not self.path.endswith("/show"):                    # a question about a model, not a call to it
                m = re.search(rb'"model": *"([^"]+)"|name="model"\r\n\r\n([^\r]+)', raw)
                asked.append((m[1] or m[2]).decode())
            self._json({"choices": [{"message": {"role": "assistant", "content": '{"title": "Costs", "rows": [], "columns": []}'}, "finish_reason": "stop"}],
                        "data": [{"b64_json": "iVBORw0KGgo="}], "text": "hello", "usage": {"prompt_tokens": 5, "completion_tokens": 5}})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    f = tmp_path / "policy.json"
    f.write_text(json.dumps({"allowed_models": ["m-main"]}), encoding="utf-8")
    for k, v in {"MESHPOOL_HOME": str(tmp_path / "home"), "MESHPOOL_BASE_URL": f"http://127.0.0.1:{srv.server_address[1]}/v1", "MESHPOOL_API_KEY": "x",
                 "MESHPOOL_POLICY": str(f), "MESHPOOL_POLICY_TEST": "1", "MH_MODEL": "m-main"}.items():
        monkeypatch.setenv(k, v)
    # everything somebody can set by hand names a model the company does not allow
    for k in ("MH_MODEL_FAST", "MH_CONTEXT_MODEL", "MH_SCAN_MODEL", "MH_GRADER_MODEL"):
        monkeypatch.setenv(k, "m-fast")
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    POL.reload()
    MC.reset()
    CTX.forget()
    yield asked
    srv.shutdown()
    MC.reset()
    CTX.forget()


def _title():
    from meshpool_harness import summaries as S
    from meshpool_harness.core.client import LiveClient
    S._json_call(LiveClient("summary"), "s", "u", "t")


def _import():
    from meshpool_harness import importer as I
    from meshpool_harness.core.client import LiveClient
    LiveClient("context_import").chat(model=I.context_model(), messages=[{"role": "user", "content": "x"}], max_tokens=10)


def _transcription():
    from meshpool_harness import transcribe as TR
    how, model = TR.route()
    if how in ("stt", "chat"):
        (TR._post_stt if how == "stt" else TR._post_chat)(model, b"ID3")


def _scan():
    from meshpool_harness import visionread as VR
    VR.ask_json(b"\xff\xd8", "read", cache=False, need_rows=False)


def _picture():
    from engines.forge.assets import pictures as P
    from meshpool_harness import transcribe as TR
    from meshpool_harness.agent import make_image as MI
    assert MI.models(TR.endpoint_models(*TR._endpoint())) == [] and MI.models([]) == [] and P.settings()["models"] == []


def _design():
    from engines.forge.design import ImageClient
    assert ImageClient().generate("a harbour")["status"] == "not_run"


def _figures():
    from meshpool_harness.agent import honesty as H
    H._chat("s", "u")


def _any_engine():
    from meshpool_harness.core.client import LiveClient
    LiveClient("x").chat(model="claude-sonnet-5.5", messages=[{"role": "user", "content": "x"}], max_tokens=10)


@pytest.mark.parametrize("call, reaches", [(_title, True), (_import, True), (_transcription, False), (_scan, True), (_picture, False), (_design, False),
                                          (_figures, True), (_any_engine, True)])
@pytest.mark.parametrize("forced", ["", "whisper-1", "gpt-audio"])
def test_no_call_names_a_model_outside_the_companys_list(service, monkeypatch, call, reaches, forced):
    monkeypatch.setenv("MH_TRANSCRIBE_MODEL", forced)
    call()
    assert set(service) == ({"m-main"} if reaches else set())


def test_a_model_the_company_allows_still_hears_and_draws(service, monkeypatch, tmp_path):
    from meshpool_harness import transcribe as TR
    from meshpool_harness.agent import make_image as MI
    (tmp_path / "policy.json").write_text(json.dumps({"allowed_models": ["m-main", "whisper-1", "gpt-image-2"]}), encoding="utf-8")
    POL.reload()
    ids = TR.endpoint_models(*TR._endpoint())
    assert TR.route() == ("stt", "whisper-1") and MI.models(ids) == ["gpt-image-2"]


# ---------------------------------------------------------------- small jobs nobody waits for
PRICES = {"m-main": (2.0, 8.0), "m-strong": (5.0, 25.0), "m-other": (0.2, 0.8), "m-nano": (0.05, 0.2)}


@pytest.fixture
def prices(monkeypatch):
    from meshpool_harness.core import usage as U
    monkeypatch.setattr(U, "price_for", lambda m, base="": dict(zip(("in", "out"), PRICES.get(m, (None, None)))))


@pytest.mark.parametrize("allowed, chat, fast, want", [
    ((), "m-main", "", "m-other"),                         # the cheapest of the app's own list that the account has
    (("m-main", "m-strong", "m-other"), "m-main", "", "m-other"),
    (("m-main", "m-strong"), "m-strong", "", "m-main"),    # the company's list holds
    (("m-strong",), "m-strong", "", "m-strong"),
    (("m-main", "m-nano"), "m-main", "", "m-main"),        # allowed, but the account does not have it
    ((), "m-main", "m-strong", "m-strong"),                # the person named a model for small jobs
    ((), "m-unpriced", "", "m-unpriced"),                  # nobody knows what is cheaper
    ((), "chatgpt:gpt-6.1", "", "chatgpt:gpt-6.1"),        # what is said there stays there
])
def test_a_small_job_takes_the_cheapest_model_that_may_see_the_chat(account, prices, monkeypatch, allowed, chat, fast, want):
    account.roles(read=["m-strong", "m-other"])
    if allowed:
        account.allow(*allowed)
    if fast:
        monkeypatch.setenv("MH_MODEL_FAST", fast)
    else:
        monkeypatch.delenv("MH_MODEL_FAST", raising=False)
    assert MD.smallest_model(chat) == want


def test_the_look_back_runs_on_it(account, prices, monkeypatch):
    from meshpool_harness import providers as PV
    from meshpool_harness import skill_learn as SL
    from meshpool_harness.core.client import MockClient
    account.roles(read=["m-other"])
    for k in ("MH_MODEL_FAST", "MH_LEARN", "MH_SELF_LEARN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(PV, "helper_model", lambda chat_id="", chat_model="": "m-main")
    c = MockClient([{"role": "assistant", "content": '{"facts": [], "skills": []}'}])
    SL.review("c1", [{"role": "user", "content": "Build me a budget."}], client=c)
    assert [r["model"] for r in c.requests] == ["m-other"]
