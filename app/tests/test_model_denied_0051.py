"""0.0.51: meshpool's 403 model_not_enabled ("This model (Balanced) is not enabled for you. Switch to another model.")
is about the model, not the sign-in: it was shown as "Your meshpool sign-in on this computer has ended". And no
setting, a shell variable or a policy file included, sends chats to the staging gateway. No network, no model."""
import pytest

from meshpool_harness import config as C
from meshpool_harness import providers as PV
from meshpool_harness.agent import core as K
from meshpool_harness.core import endpoint as EP
from meshpool_harness.core import errtext as ET
from meshpool_harness.core.client import classify_error

SAID = "This model (Balanced) is not enabled for you. Switch to another model."
RAW = 'meshpool HTTP 403: {"error":{"message":"' + SAID + '","code":"model_not_enabled"}}'


@pytest.fixture()
def agent(tmp_path, monkeypatch):
    monkeypatch.setattr(K, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "meshpool.config"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_MODEL", "meshpool-balanced")
    monkeypatch.setattr(K.Agent, "_sleep", lambda self, s: None)
    return K.Agent(str(tmp_path), mode="auto")


def _ok():
    return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {}}, False


def test_a_model_the_account_lacks_is_not_a_refused_key():
    assert classify_error("HTTP 403 forbidden: model_not_enabled: " + SAID) == "model_denied"
    assert classify_error('HTTP 403: {"code": "key_model_access_denied"}') == "model_denied"
    assert classify_error("HTTP 403 forbidden") == "auth"                 # a plain refusal is still the key
    assert classify_error("HTTP 401: invalid api key") == "auth"


def test_the_words_say_pick_another_model_never_sign_in_again(monkeypatch):
    monkeypatch.setattr(ET, "signed_in", lambda host="": True)          # signed in with meshpool, as in the report
    for text in (ET.explain(RAW, host="llm.meshpool.ai", model="meshpool-balanced"), ET.outside(RAW)[0],
                 EP.explain(403, {"error": {"message": SAID, "code": "model_not_enabled"}}, host="llm.meshpool.ai")):
        assert "model" in text.lower() and "another model" in text.lower(), text
        assert "sign-in on this computer has ended" not in text and "API key" not in text, text


def test_the_chat_continues_on_a_model_the_account_has(agent, monkeypatch):
    monkeypatch.setattr(K, "_enabled_model", lambda prov, denied: next(
        m for m in ("meshpool-balanced", "meshpool-fast") if m not in denied))
    sent, events = [], []
    agent.emit = events.append

    def post(base, key, body, stream):
        sent.append(body["model"])
        if body["model"] == "meshpool-balanced":
            raise RuntimeError(RAW)
        return _ok()
    agent._post = post
    C.write({"MH_MODEL": "meshpool-balanced"})
    agent._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})
    assert sent == ["meshpool-balanced", "meshpool-fast"] and agent.model == "meshpool-fast"
    assert C.read()["MH_MODEL"] == "meshpool-fast"                      # new chats start on a model that works
    note = " ".join(e.get("text") or "" for e in events if e.get("type") == "status")
    assert "not enabled on your account" in note and "continues on" in note


def test_with_no_other_model_it_says_which_model_and_what_to_do(agent, monkeypatch):
    monkeypatch.setattr(K, "_enabled_model", lambda prov, denied: "")
    agent._post = lambda b, k, body, stream: (_ for _ in ()).throw(RuntimeError(RAW))
    with pytest.raises(RuntimeError) as e:
        agent._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})
    text = str(e.value)
    assert "is not enabled on your meshpool account" in text and "Pick another model" in text
    assert not text.startswith("Your meshpool sign-in")


def test_the_fallback_skips_refused_models_and_prefers_the_saved_one(monkeypatch):
    from meshpool_harness.ui import workbench as W
    monkeypatch.setattr(W, "models", lambda refresh=False: {"models": [
        {"id": "meshpool-balanced"}, {"id": "deepseek-v4.1-flash"}, {"id": "meshpool-fast"}]})
    monkeypatch.setenv("MH_MODEL", "meshpool-balanced")
    assert K._enabled_model("key", {"meshpool-balanced"}) == "meshpool-fast"
    assert K._enabled_model("key", {"meshpool-balanced", "meshpool-fast"}) == "deepseek-v4.1-flash"
    assert K._enabled_model("chatgpt", set()) == ""


@pytest.mark.parametrize("where", ["shell", "file", "policy"])
def test_no_setting_sends_chats_to_staging(tmp_path, monkeypatch, where):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "meshpool.config"))
    monkeypatch.delenv("MESHPOOL_BASE_URL", raising=False)
    stg = "https://llm.stg.meshpool.ai/v1"
    if where == "shell":
        monkeypatch.setenv("MESHPOOL_API_KEY", "k")
        monkeypatch.setenv("MESHPOOL_BASE_URL", stg)
    elif where == "file":
        monkeypatch.delenv("MESHPOOL_API_KEY", raising=False)
        C.write({"MESHPOOL_API_KEY": "k", "MESHPOOL_BASE_URL": stg})
    else:
        from meshpool_harness import policy as POL
        monkeypatch.setenv("MESHPOOL_API_KEY", "k")
        real = POL.get
        monkeypatch.setattr(POL, "get", lambda name, *a, **kw: stg if name == "base_url" else real(name, *a, **kw))
    assert PV.host(PV.key_base()) == "llm.meshpool.ai"
