"""Lane F: each job has its own model (plan, write, calculate, read), a company's allowed list always wins, and the reader
of finished work is another model than the one that made it, when the account has one."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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


def test_the_reader_is_never_the_writer(account):
    account.roles(read=["m-strong", "m-other"])
    assert MD.second_reader("m-strong") == "m-other"
    assert MD.second_reader("chatgpt:m-strong") == "m-other"      # the same model by another way in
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
