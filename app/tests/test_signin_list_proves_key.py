"""The model list can prove a key after the usual sign-in checks refuse it."""
import http.client
import io
import json
import urllib.error
import urllib.request

import pytest

from meshpool_harness import config as C
from meshpool_harness import provider_setup as PS
from meshpool_harness import providers as PV
from meshpool_harness.ui import server as S
from tests.test_provider_setup import home  # noqa: F401


BASE = "https://llm.meshpool.ai/v1"
KEY = "zq7-Kd93mmAx81_tt04"
DEFAULT = PV.DEFAULT_MODEL
BALANCED, FAST, ECONOMY = "meshpool-balanced", "meshpool-fast", "deepseek-v4.1-flash-economy"
UNKNOWN = "other-model"
REPLY = (200, {"choices": [{"message": {"content": "pong"}}]}, "")


def error(status, message):
    return status, {"error": {"message": message}}, ""


def models(*ids, status=200, **fields):
    return status, {"data": [{"id": m} for m in ids], **fields}, ""


MISSING = error(404, f"The model `{DEFAULT}` does not exist")
OFF = error(403, "This model is not enabled for your team.")
FAULT = error(503, "Try again later.")
LISTS = [models(DEFAULT, FAST), models(FAST, BALANCED), models(), models(UNKNOWN), models(DEFAULT, status=302),
         models(DEFAULT, status=401), models(DEFAULT, status=403), models(DEFAULT, error={"message": "Access denied"}),
         (200, None, ""), (0, None, "timeout"), (200, [{"id": DEFAULT}], ""), (200, {"models": [{"id": DEFAULT}, {"id": FAST}]}, ""),
         TimeoutError("The answer stopped half way.")]


@pytest.fixture
def sign_in(home, monkeypatch):  # noqa: F811
    C.write({"MH_PROVIDER": "meshpool", "MH_MODEL": "saved-model"})

    def run(chats, listed, *, legacy=None, provider="meshpool", model=""):
        calls, writes = [], []
        base = BASE if provider == "meshpool" else "https://api.example.test/v1"
        original_write, had = C.write, C.read().get("MH_MODEL", "")
        answers = iter(chats)
        monkeypatch.setattr(PS, "seen_spend", lambda: {"spent": 1.25, "budget": 5.0})

        def write(values):
            writes.append(dict(values))
            return original_write(values)

        def probe(base_url, key, selected, *args):
            assert base_url == base and key == KEY
            calls.append(("chat", selected))
            return next(answers)

        def get(url, headers, timeout=15, body=None):
            assert url == base + "/models" and headers["Authorization"] == "Bearer " + KEY and body is None
            calls.append(("list", ""))
            if isinstance(listed, Exception):
                raise listed
            return listed

        def legacy_get(req, timeout):
            assert legacy is not None and req.full_url == base + "/models"
            assert req.get_header("Authorization") == "Bearer " + KEY
            calls.append(("legacy list", ""))
            status, data, _ = legacy
            if status != 200:
                raise urllib.error.HTTPError(req.full_url, status, "", {}, None)
            return io.BytesIO(json.dumps(data).encode())

        monkeypatch.setattr(C, "write", write)
        monkeypatch.setattr(PS, "probe_chat", probe)
        monkeypatch.setattr(PS, "_get", get)
        monkeypatch.setattr(urllib.request, "urlopen", legacy_get)
        reply = S.onboard({"provider": provider, "key": KEY, "base_url": base, "model": model})
        assert KEY not in json.dumps(reply)
        if writes:
            assert C.read().get("MH_MODEL", "") == writes[0].get("MH_MODEL", had)
        return reply, calls, writes

    return run


def saved(model=None):
    return [{"MESHPOOL_API_KEY": KEY, "MESHPOOL_BASE_URL": "", "MH_PROVIDER": "meshpool", "MH_HARNESS_CODE": "",
             "MH_HARNESS_COWORK": "", "MH_API_WIRE": "openai", "MH_AUTH_HEADER": "", "MH_AUTH_SCHEME": "", "MH_API_KIND": "",
             "MH_API_VERSION": "", **({"MH_MODEL": model} if model is not None else {})}]


@pytest.mark.parametrize("listed", LISTS)
@pytest.mark.parametrize("chats, legacy, model, no_credit", [
    ([REPLY], None, None, False),
    ([error(429, "Too many requests")], None, None, False),
    ([error(429, "Budget has been exceeded")], None, None, True),
    ([MISSING, REPLY], models(UNKNOWN), UNKNOWN, False),
    ([MISSING, REPLY], models(FAST, BALANCED), BALANCED, False),
    ([MISSING, error(429, "No credit")], models(FAST), FAST, True),
])
def test_sign_in_keeps_every_success(chats, legacy, model, no_credit, listed, sign_in):
    reply, calls, writes = sign_in(chats, listed, legacy=legacy)
    assert reply == {"ok": True, "base_url": BASE, "spend": {"spent": 1.25, "budget": 5.0},
                     **({"no_credit": True} if no_credit else {})}
    assert calls == [("chat", DEFAULT)] + ([("legacy list", ""), ("chat", model)] if legacy else [])
    assert writes == saved(model)


@pytest.mark.parametrize("chats, legacy, listed, model", [
    ([FAULT], None, models(BALANCED, DEFAULT), DEFAULT),            # the saved one is not on this account's list
    ([error(500, "Failed")], None, models(ECONOMY, FAST), FAST),
    ([OFF], None, models(DEFAULT, FAST, BALANCED), BALANCED),
    ([error(401, "model_not_enabled")], None, models(ECONOMY), ECONOMY),
    ([error(403, "A" * 205 + ". This model is not enabled for you.")], None, models(FAST), FAST),
    ([MISSING, FAULT], models(FAST, BALANCED), models(FAST, BALANCED), BALANCED),
    ([MISSING], models(status=503), models(FAST), FAST),
])
def test_list_proves_the_key_after_the_chat_refuses(chats, legacy, listed, model, sign_in):
    reply, calls, writes = sign_in(chats, listed, legacy=legacy)
    assert reply == {"ok": True, "base_url": BASE, "spend": {"spent": 1.25, "budget": 5.0}}
    prior = [("legacy list", "")] if legacy else []
    if len(chats) == 2:
        prior.append(("chat", BALANCED))
    assert calls == [("chat", DEFAULT), *prior, ("list", "")]
    assert writes == saved(model)


@pytest.mark.parametrize("chat, listed, model", [
    (FAULT, models(DEFAULT, BALANCED, FAST), None),            # nothing written: the saved choice stays
    (FAULT, models(BALANCED, FAST), FAST),
    (OFF, models(DEFAULT, BALANCED, FAST), FAST),
    (OFF, models(DEFAULT, BALANCED), BALANCED),                # the saved one is not on the list
])
def test_a_saved_choice_stays_when_the_list_has_it(chat, listed, model, sign_in):
    C.write({"MH_MODEL": FAST})
    reply, _, writes = sign_in([chat], listed)
    assert reply["ok"] and writes == saved(model)
    assert C.read()["MH_MODEL"] == (model or FAST)


def test_a_choice_with_its_provider_stays_when_the_default_is_off(sign_in):
    C.write({"MH_MODEL": "key:" + FAST})
    reply, _, writes = sign_in([OFF], models(BALANCED, FAST))
    assert reply["ok"] and writes == saved("key:" + FAST)


def test_the_gateways_other_words_for_a_missing_model_count_too(sign_in):
    gone = error(400, f"Invalid model name passed in model={DEFAULT}. Call `/v1/models` to view available models for your key.")
    reply, calls, writes = sign_in([gone, REPLY], models(), legacy=models(FAST))
    assert reply["ok"] and writes == saved(FAST) and calls == [("chat", DEFAULT), ("legacy list", ""), ("chat", FAST)]


@pytest.mark.parametrize("mine", ["", "key:" + FAST])
def test_a_choice_that_works_there_is_left_alone(mine, sign_in):
    C.write({"MH_MODEL": mine})
    reply, _, writes = sign_in([FAULT], models(DEFAULT, FAST))
    assert reply["ok"] and writes == saved()


def test_a_model_of_another_provider_does_not_stay(sign_in):
    C.write({"MH_PROVIDER": "custom", "MH_MODEL": FAST, "MESHPOOL_BASE_URL": "https://api.example.test/v1"})
    reply, _, writes = sign_in([FAULT], models(DEFAULT, FAST))
    assert reply["ok"] and writes[0]["MH_MODEL"] == ""


@pytest.mark.parametrize("chat, listed", [(FAULT, listed) for listed in LISTS[2:]] + [
    (OFF, models(DEFAULT)), (MISSING, models(DEFAULT)), (OFF, models(UNKNOWN, "saved-model")),
    (FAULT, (200, {"data": [DEFAULT, FAST]}, "")), (FAULT, (200, {"data": [{"name": DEFAULT}, {"id": None}, {"id": 5}]}, "")),
    (FAULT, http.client.IncompleteRead(b"")),
])
def test_unusable_list_keeps_the_chat_refusal(chat, listed, sign_in):
    legacy = models() if chat == MISSING else None
    reply, calls, writes = sign_in([chat], listed, legacy=legacy)
    assert reply == {"ok": False, "status": chat[0], "detail": PS.explain(chat[0], chat[1], base=BASE, model=DEFAULT),
                     "endpoint": BASE, "no_credit": False}
    assert calls == [("chat", DEFAULT)] + ([("legacy list", "")] if legacy else []) + [("list", "")]
    assert not writes


@pytest.mark.parametrize("chat, provider, model", [
    (error(401, "Invalid API key"), "meshpool", ""), (error(403, "Forbidden"), "meshpool", ""),
    (error(403, "API keys are disabled for this workspace."), "meshpool", ""),
    (error(403, "API keys are not enabled for your team."), "meshpool", ""),
    (error(403, "API keys are not enabled for your organization. No model was called."), "meshpool", ""),
    ((403, {"error": {"code": "api_keys_disabled", "message": "Not enabled for your team."}}, ""), "meshpool", ""),
    (error(400, "Bad JSON for this model"), "meshpool", ""),
    (error(402, "Out of credit"), "meshpool", ""), ((0, None, "refused"), "meshpool", ""),
    (FAULT, "meshpool", FAST), (FAULT, "custom", FAST),
])
def test_other_refusals_do_not_read_the_list(chat, provider, model, sign_in):
    reply, calls, writes = sign_in([chat], models(BALANCED), provider=provider, model=model)
    assert not reply["ok"] and reply["status"] == chat[0]
    assert calls == [("chat", model or DEFAULT)] and not writes


@pytest.mark.parametrize("status, prefix", [(200, "A" * 190 + " "), (400, "B" * 190 + " ")])
def test_refusal_hides_the_key_before_shortening(status, prefix, sign_in):
    reply, calls, writes = sign_in([error(status, prefix + KEY)], models(BALANCED))
    assert not reply["ok"] and "***" in reply["detail"] and KEY[:10] not in reply["detail"]
    assert calls == [("chat", DEFAULT)] and not writes


def test_refusal_without_the_key_keeps_its_words(sign_in):
    reply, _, _ = sign_in([error(200, "No  reply is available.")], models(BALANCED))
    assert reply["detail"] == ("llm.meshpool.ai answered, but not with a model reply. The service said: No  reply is available. "
                               "Check the model name and the key, then test again.")


def test_connection_hides_the_key_before_shortening_a_reply(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(PS, "probe_chat", lambda *args: (200, {"choices": [{"message": {"content": "A" * 34 + " " + KEY}}]}, ""))
    reply = S.test_connection({"MESHPOOL_API_KEY": KEY, "MESHPOOL_BASE_URL": BASE}, fresh=True)
    assert reply["ok"] and reply["detail"] == "model replied: '" + "A" * 34 + " ***'"
