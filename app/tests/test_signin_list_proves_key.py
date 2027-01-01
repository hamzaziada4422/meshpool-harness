"""Sign-in when the default model is refused or fails: a reply from another listed model proves the key, whatever the
words of the refusal. The list only says which models there are; it never proves a key."""
import http.client
import http.server
import io
import json
import threading
import urllib.error
import urllib.response

import pytest

from meshpool_harness import config as C
from meshpool_harness import provider_setup as PS
from meshpool_harness import providers as PV
from meshpool_harness.core import endpoint as EP
from meshpool_harness.core import meshpool_signin as MS
from meshpool_harness.ui import server as S
from tests.test_provider_setup import home  # noqa: F401


BASE = "https://llm.meshpool.ai/v1"
KEY = "zq7-Kd93mmAx81_tt04"
DEFAULT = PV.DEFAULT_MODEL
BALANCED, FAST, ECONOMY = "meshpool-balanced", "meshpool-fast", "deepseek-v4.1-flash-economy"
MAX = "meshpool-max"
UNKNOWN = "other-model"
REPLY = (200, {"choices": [{"message": {"content": "pong"}}]}, "")


def error(status, message):
    return status, {"error": {"message": message}}, ""


def models(*ids, status=200, **fields):
    return status, {"object": "list", "data": [{"id": m, "object": "model"} for m in ids], **fields}, ""


MISSING = error(404, f"The model `{DEFAULT}` does not exist")
OFF = error(403, "This model is not enabled for your team.")
FAULT = error(503, "Try again later.")
OFF_401 = (401, {"error": {"code": "model_not_enabled", "message": "Switch to another one."}}, "")
NO_LIST = [models(), models(status=503), models(DEFAULT, status=302), models(DEFAULT, status=401), models(DEFAULT, status=403),
           (200, None, ""), (0, None, "timeout"), (200, [{"id": DEFAULT}], ""), (200, {"models": [{"id": DEFAULT}, {"id": FAST}]}, ""),
           (200, {"object": "list", "data": [DEFAULT, FAST]}, ""), (200, {"object": "list", "data": [{"name": FAST}, {"id": None}]}, ""),
           TimeoutError("The answer stopped half way."), http.client.IncompleteRead(b"")]
ANY_LIST = [models(DEFAULT, BALANCED, FAST), (200, {"object": "list", "data": [{"id": FAST, "object": "route"}]}, ""),
            models(FAST, errors=[{"code": "invalid_api_key"}])]


@pytest.fixture
def sign_in(home, monkeypatch):  # noqa: F811
    C.write({"MH_PROVIDER": "meshpool", "MH_MODEL": "saved-model"})

    def run(chats, listed, *, provider="meshpool", model=""):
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

        def get(req, timeout=30, handlers=(), refuse_redirects=True):
            url = req.full_url
            assert url == base + "/models" and req.get_header("Authorization") == "Bearer " + KEY and req.data is None
            calls.append(("list", ""))
            if isinstance(listed, Exception):
                raise listed
            status, data, err = listed
            if err:
                raise TimeoutError(err)
            body = io.BytesIO(b"<html>" if data is None else json.dumps(data).encode())
            if status != 200:
                raise urllib.error.HTTPError(url, status, "", {}, body)
            return urllib.response.addinfourl(body, {}, url, status)

        monkeypatch.setattr(C, "write", write)
        monkeypatch.setattr(PS, "probe_chat", probe)
        monkeypatch.setattr(EP, "urlopen", get)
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


GOOD = {"ok": True, "base_url": BASE, "spend": {"spent": 1.25, "budget": 5.0}}


@pytest.mark.parametrize("chats, listed, asked, model", [
    ([REPLY], None, [], None),
    ([error(429, "Too many requests")], None, [], None),
    ([MISSING, REPLY], models(UNKNOWN), [UNKNOWN], UNKNOWN),
    ([MISSING, REPLY], (200, {"data": [{"id": UNKNOWN}]}, ""), [UNKNOWN], UNKNOWN),
    ([MISSING, REPLY], models(FAST, BALANCED), [BALANCED], BALANCED),
    ([OFF, REPLY], models(DEFAULT, FAST, BALANCED), [BALANCED], BALANCED),
    ([OFF, OFF, REPLY], models(DEFAULT, FAST, BALANCED), [BALANCED, FAST], FAST),            # Balanced is off as well
    ([error(400, "Invalid model name passed in model=x"), REPLY], models(FAST), [FAST], FAST),
    ([OFF, FAULT, REPLY], models(BALANCED, FAST), [BALANCED, FAST], FAST),
    ([MISSING, REPLY], (200, {"data": [{"id": 42}]}, ""), ["42"], "42"),
    ([OFF, OFF_401, REPLY], models(BALANCED, FAST), [BALANCED, FAST], FAST),                 # a 401 about the model, not the key
    ([OFF_401, REPLY], models(DEFAULT, FAST), [FAST], FAST),
    ([MISSING, REPLY], models(DEFAULT), [DEFAULT], DEFAULT),                                 # nothing else is listed: once more
])
def test_a_reply_from_a_listed_model_proves_the_key(chats, listed, asked, model, sign_in):
    reply, calls, writes = sign_in(chats, listed)
    assert reply == GOOD and writes == saved(model)
    assert calls == [("chat", DEFAULT)] + ([("list", "")] if listed else []) + [("chat", m) for m in asked]


@pytest.mark.parametrize("chats", [[error(429, "Budget has been exceeded")], [MISSING, error(429, "No credit")]])
def test_an_account_without_credit_gets_in(chats, sign_in):
    reply, _, writes = sign_in(chats, models(FAST))
    assert reply == {**GOOD, "no_credit": True} and writes == saved(FAST if len(chats) == 2 else None)


@pytest.mark.parametrize("refusal", [
    OFF, MISSING, error(403, "Forbidden"), error(403, "API keys are not enabled for your team."),
    (403, {"error": {"code": "invalid_api_key", "message": "This key is not enabled for your team."}, "model": DEFAULT}, ""),
    error(400, "Bad JSON for this model")])
@pytest.mark.parametrize("second", [error(401, "Invalid API key"), error(402, "Out of credit"), error(403, "Forbidden")])
def test_the_list_never_outweighs_a_refused_key(refusal, second, sign_in):
    reply, calls, writes = sign_in([refusal, second, second], models(DEFAULT, BALANCED, FAST))
    assert not reply["ok"] and reply["status"] == (second[0] if second[0] in (401, 402) else refusal[0]) and not writes
    assert reply["no_credit"] == (second[0] == 402)
    assert len(calls) == (4 if second[0] == 403 else 3)


@pytest.mark.parametrize("listed, asked, model", [
    (models(BALANCED, DEFAULT), BALANCED, DEFAULT),                # it fails now and not for good; the saved one is not listed
    (models(ECONOMY, FAST), FAST, FAST), (models(MAX), MAX, MAX),
])
def test_another_model_proves_the_key_while_the_default_fails(listed, asked, model, sign_in):
    reply, calls, writes = sign_in([FAULT, REPLY], listed)
    assert reply == GOOD and calls == [("chat", DEFAULT), ("list", ""), ("chat", asked)] and writes == saved(model)


@pytest.mark.parametrize("listed", ANY_LIST)
def test_a_list_alone_proves_nothing(listed, sign_in):
    reply, _, writes = sign_in([FAULT] * 4, listed)
    assert not reply["ok"] and reply["status"] == 503 and not writes


@pytest.mark.parametrize("chats, listed, model", [
    ([FAULT, REPLY], models(DEFAULT, BALANCED, FAST), FAST),
    ([FAULT, REPLY], models(BALANCED, FAST), FAST),
    ([MISSING, REPLY], models(BALANCED, FAST), FAST),
    ([MISSING, REPLY], models(MAX, FAST, UNKNOWN), FAST),
    ([OFF, REPLY], models(DEFAULT, BALANCED), BALANCED),           # the saved one is not on the list
])
@pytest.mark.parametrize("prefix", ["", "key:"])
def test_a_saved_choice_stays_when_the_list_has_it(chats, listed, model, prefix, sign_in):
    C.write({"MH_MODEL": prefix + FAST})
    reply, _, writes = sign_in(chats, listed)
    assert reply["ok"] and writes == saved(prefix + FAST if model == FAST else model)


def test_the_model_main_would_try_is_tried_first(sign_in):
    """A saved choice that is refused or does not answer never keeps out a person main lets in."""
    C.write({"MH_MODEL": UNKNOWN})
    reply, calls, writes = sign_in([MISSING, REPLY], models(MAX, UNKNOWN))
    assert reply["ok"] and calls[2:] == [("chat", MAX)] and writes == saved(UNKNOWN)
    reply, calls, writes = sign_in([OFF, OFF, REPLY], models(MAX, UNKNOWN))
    assert reply["ok"] and calls[2:] == [("chat", MAX), ("chat", UNKNOWN)] and writes == saved(UNKNOWN)


def test_a_name_with_an_old_provider_in_front_is_asked_as_it_is(sign_in):
    name = "anthropic:claude-sonnet-4-5"
    C.write({"MH_MODEL": "key:" + name})
    reply, calls, writes = sign_in([OFF, OFF, REPLY], models(BALANCED, name))
    assert reply["ok"] and calls[2:] == [("chat", BALANCED), ("chat", name)] and writes == saved("key:" + name)
    C.write({"MH_MODEL": ""})
    reply, calls, writes = sign_in([OFF, REPLY], models(name))
    assert reply["ok"] and calls[2:] == [("chat", name)] and writes == saved("key:" + name)


@pytest.mark.parametrize("answers, at", [([REPLY], 1), ([OFF], 1), ([OFF, REPLY], 2), ([OFF, OFF, REPLY], 2)])
def test_stop_during_the_check_saves_nothing(answers, at, home, monkeypatch):  # noqa: F811
    """Stop pressed while a model is asked: no other one is asked, and a reply that still comes changes nothing."""
    C.write({"MH_PROVIDER": "meshpool", "MH_MODEL": "saved-model"})
    before, asked, lists, left = C.read(), [], [], iter(answers)

    def probe(*args):
        asked.append(args[2])
        if len(asked) == at:
            MS.cancel()
        return next(left)

    monkeypatch.setattr(PS, "probe_chat", probe)
    def read(req, *a, **k):
        lists.append(req.full_url)
        return io.BytesIO(json.dumps(models(BALANCED, FAST)[1]).encode())

    monkeypatch.setattr(EP, "urlopen", read)
    monkeypatch.setattr(MS, "_require_on", lambda: None)
    monkeypatch.setattr(MS, "endpoints", lambda *names: {"token": "", "client_id": ""})
    monkeypatch.setattr(MS, "_post_form", lambda *a: (200, {MS.KEY_FIELD: KEY}))
    monkeypatch.setitem(MS._FLOWS, "one", {"verifier": "", "redirect": "", "t": MS.time.time()})
    with pytest.raises(MS.SigninError, match="Sign-in was cancelled"):
        MS.finish("one", "code")
    assert len(asked) == at and len(lists) == (at > 1) and C.read() == before and MS.status()["status"] == "idle"


def test_only_the_code_tells_a_model_from_a_key(sign_in):
    reply, calls, writes = sign_in([(401, {"error": {"type": "model_not_enabled", "message": "Unauthorized"}}, "")], models(BALANCED))
    assert not reply["ok"] and calls == [("chat", DEFAULT)] and not writes
    for beside in ({}, {"error": {"message": "Disabled"}}, {"error": "Disabled"}):
        reply, _, writes = sign_in([(401, {"code": "model_not_enabled", **beside}, ""), REPLY], models(BALANCED))
        assert reply["ok"] and writes == saved(BALANCED)


def test_a_model_that_hangs_up_is_followed_by_the_next(sign_in):
    reply, calls, _ = sign_in([MISSING, (0, None, "Connection reset"), REPLY], models(BALANCED, FAST))
    assert reply["ok"] and calls[2:] == [("chat", BALANCED), ("chat", FAST)]


def test_the_key_stays_out_of_the_log_when_the_list_fails(sign_in, monkeypatch, capsys):
    monkeypatch.setenv("MH_DEBUG", "1")
    sign_in([OFF], RuntimeError("No list for " + KEY))
    log = capsys.readouterr().err
    assert "No list for ***" in log and KEY not in log


def test_a_model_of_another_provider_does_not_stay(sign_in):
    C.write({"MH_PROVIDER": "custom", "MH_MODEL": FAST, "MESHPOOL_BASE_URL": "https://api.example.test/v1"})
    reply, _, writes = sign_in([FAULT, REPLY], models(DEFAULT, FAST))
    assert reply["ok"] and writes[0]["MH_MODEL"] == ""


@pytest.mark.parametrize("chat, listed", [(chat, x) for chat in (FAULT, OFF) for x in NO_LIST])
def test_without_a_list_the_first_answer_stands(chat, listed, sign_in):
    reply, calls, writes = sign_in([chat], listed)
    assert reply == {"ok": False, "status": chat[0], "detail": PS.explain(chat[0], chat[1], base=BASE, model=DEFAULT),
                     "endpoint": BASE, "no_credit": False}
    assert calls == [("chat", DEFAULT), ("list", "")] and not writes


@pytest.mark.parametrize("chat, provider, model", [
    (error(401, "Invalid API key"), "meshpool", ""), (error(402, "Out of credit"), "meshpool", ""),
    ((0, None, "refused"), "meshpool", ""), (FAULT, "meshpool", FAST), (FAULT, "custom", FAST), (OFF, "custom", FAST)])
def test_other_refusals_do_not_read_the_list(chat, provider, model, sign_in):
    reply, calls, writes = sign_in([chat], models(BALANCED), provider=provider, model=model)
    assert not reply["ok"] and reply["status"] == chat[0]
    assert calls == [("chat", model or DEFAULT)] and not writes


@pytest.mark.parametrize("status, prefix", [(200, "A" * 190 + " "), (400, "B" * 190 + " ")])
def test_refusal_hides_the_key_before_shortening(status, prefix, sign_in):
    reply, _, writes = sign_in([error(status, prefix + KEY)], models())
    assert not reply["ok"] and "***" in reply["detail"] and KEY[:10] not in reply["detail"] and not writes


def test_refusal_without_the_key_keeps_its_words(sign_in):
    reply, _, _ = sign_in([error(200, "No  reply is available.")], models(BALANCED))
    assert reply["detail"] == ("llm.meshpool.ai answered, but not with a model reply. The service said: No  reply is available. "
                               "Check the model name and the key, then test again.")


def test_connection_hides_the_key_before_shortening_a_reply(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(PS, "probe_chat", lambda *args: (200, {"choices": [{"message": {"content": "A" * 34 + " " + KEY}}]}, ""))
    reply = S.test_connection({"MESHPOOL_API_KEY": KEY, "MESHPOOL_BASE_URL": BASE}, fresh=True)
    assert reply["ok"] and reply["detail"] == "model replied: '" + "A" * 34 + " ***'"


@pytest.mark.parametrize("prefix", ["", "key:"])
def test_a_saved_default_that_was_refused_takes_no_place_of_another_model(prefix, sign_in):
    """It is not saved again either: the next message would go to the model that was just refused."""
    C.write({"MH_MODEL": prefix + DEFAULT})
    reply, calls, writes = sign_in([MISSING, OFF, OFF, REPLY], models(DEFAULT, BALANCED, FAST, ECONOMY))
    assert reply["ok"] and calls[2:] == [("chat", BALANCED), ("chat", FAST), ("chat", ECONOMY)] and writes == saved(ECONOMY)
    for refusal, model in ((OFF, BALANCED), (FAULT, prefix + DEFAULT)):              # it stays when it only fails now
        C.write({"MH_MODEL": prefix + DEFAULT})
        reply, _, writes = sign_in([refusal, REPLY], models(DEFAULT, BALANCED))
        assert reply["ok"] and writes == saved(model)


@pytest.mark.parametrize("answer, model", [(OFF, FAST), (OFF_401, FAST), (MISSING, FAST), (FAULT, UNKNOWN), ((0, None, "timeout"), UNKNOWN)])
def test_a_saved_choice_that_was_refused_itself_is_not_saved_again(answer, model, sign_in):
    C.write({"MH_MODEL": UNKNOWN})
    reply, calls, writes = sign_in([MISSING, OFF, answer, REPLY], models(BALANCED, FAST, UNKNOWN))
    assert reply["ok"] and calls[2:] == [("chat", BALANCED), ("chat", UNKNOWN), ("chat", FAST)] and writes == saved(model)


@pytest.mark.parametrize("status, seen", [(503, (503, None, "")), (429, (0, None, "not_http")), (401, (0, None, "not_http"))])
def test_a_fault_that_is_cut_short_keeps_its_status(status, seen, monkeypatch):
    """The words of a refusal say what was refused, so a refusal without its words is no answer."""
    class Cut(io.BytesIO):
        def read(self, *a):
            raise http.client.IncompleteRead(b"")

    def refuse(req, *a, **k):
        raise urllib.error.HTTPError(req.full_url, status, "", {}, Cut())

    monkeypatch.setattr(EP, "urlopen", refuse)
    assert PS.probe_chat(BASE, KEY, BALANCED) == seen


def test_slow_refusals_do_not_add_up(sign_in, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(S.time, "monotonic", lambda: now[0])

    def slow():
        yield MISSING
        while True:
            now[0] += 29
            yield OFF

    reply, calls, writes = sign_in(slow(), models(BALANCED, FAST, ECONOMY))
    assert not reply["ok"] and reply["status"] == 404 and calls[2:] == [("chat", BALANCED)] and not writes


def test_a_list_that_moved_on_the_same_host_is_read(home, monkeypatch):  # noqa: F811
    class Gateway(http.server.BaseHTTPRequestHandler):
        def answer(self, status, body=b"", **headers):
            self.send_response(status)
            for k, v in {"Content-Length": str(len(body)), **headers}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/v1/models":
                return self.answer(307, Location="/v1/models/")
            self.answer(200, b"\xef\xbb\xbf" + json.dumps(models(DEFAULT, BALANCED)[1]).encode())

        def do_POST(self):
            asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["model"]
            status, data, _ = REPLY if asked == BALANCED else MISSING
            self.answer(status, json.dumps(data).encode())

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("MESHPOOL_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
        reply = S.onboard({"provider": "meshpool", "key": KEY})
    finally:
        server.shutdown()
        server.server_close()
    assert reply["ok"] and C.read()["MH_MODEL"] == BALANCED
