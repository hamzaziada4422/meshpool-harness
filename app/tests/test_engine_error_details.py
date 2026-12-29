import threading
from types import SimpleNamespace

from meshpool_harness import harnesses as HR, providers as PV
from meshpool_harness.core import chatgpt_relay, errtext as ET, key_relay
from meshpool_harness.harnesses import acp, pi_rpc
from meshpool_harness.ui import agent_api as A


KEY = "zq7-Kd93mmAx81_tt04"
RELAY = "bx5-Mn16rrPs73_kk02"
CHAT_RELAY = "cw6-Rs27ssKx54_pp08"


def test_details_hide_the_key_the_engine_was_started_with():
    agent = SimpleNamespace(_started_keys=(KEY, RELAY))
    text = HR.hide_keys(f"HTTP 500: The service returned {KEY} and {RELAY}.", {"type": "acp"}, agent)
    assert ET.outside(text) == (
        "The model service had a problem on its side. Try again in a moment.",
        "HTTP 500: The service returned *** and ***.",
    )


def test_words_without_a_key_and_other_agents_stay_as_they_are(monkeypatch):
    agent = SimpleNamespace(_started_keys=(KEY,))
    assert HR.hide_keys("HTTP 500: The service stopped.", {"type": "acp"}, agent) == "HTTP 500: The service stopped."
    assert HR.hide_keys(f"about {KEY}", {"type": "builtin"}, agent) == f"about {KEY}"
    monkeypatch.setattr(PV, "key", lambda: 1 / 0)
    assert HR.hide_keys(f"about {KEY}", {"type": "pi"}, agent) == "about ***"       # settings that cannot be read


def _session(tmp_path, monkeypatch, harness):
    monkeypatch.setattr(A, "SESSIONS", tmp_path)
    s = A.Session.__new__(A.Session)
    s.id, s.state, s.workdir = "error-chat", "idle", str(tmp_path)
    s.lock, s.events = threading.RLock(), []
    s.changed = threading.Condition(s.lock)
    s.harness, s.agent = harness, SimpleNamespace()
    return s


def test_plain_error_hides_the_harness_key_before_saving(tmp_path, monkeypatch):
    s = _session(tmp_path, monkeypatch, {"type": "acp", "env": {"CUSTOM_API_KEY": KEY}})
    s.emit({"type": "error", "text": f"The service rejected {KEY}."})
    assert s.events[-1]["text"] == "The service rejected ***."
    assert "detail" not in s.events[-1]
    saved = (tmp_path / s.id / "transcript.jsonl").read_text()
    assert "The service rejected ***." in saved and KEY not in saved


def test_pi_error_hides_provider_and_relay_keys_before_saving(tmp_path, monkeypatch):
    monkeypatch.setattr(PV, "key", lambda: KEY)
    monkeypatch.setitem(key_relay._STATE, "token", RELAY)
    monkeypatch.setitem(chatgpt_relay._STATE, "token", CHAT_RELAY)
    s = _session(tmp_path, monkeypatch, {"id": "pi", "type": "pi"})
    s.emit({"type": "error", "text": f"HTTP 500: The service returned {KEY}, {RELAY}, and {CHAT_RELAY}."})
    assert s.events[-1]["detail"] == "HTTP 500: The service returned ***, ***, and ***."
    saved = (tmp_path / s.id / "transcript.jsonl").read_text()
    assert all(key not in saved for key in (KEY, RELAY, CHAT_RELAY))


def test_fallback_hides_key_before_cutting_details(tmp_path, monkeypatch):
    s = _session(tmp_path, monkeypatch, {"id": "custom", "type": "acp", "env": {"CUSTOM_API_KEY": KEY}})
    s.kind = "code"
    s.agent.start_error = "HTTP 500: " + "x" * 1980 + " " + KEY
    monkeypatch.setattr(s, "_auto_engine", lambda: True)
    monkeypatch.setattr(s, "handoff", lambda *_a, **_kw: None)
    assert s._engine_fallback("Finish the file.")
    assert s.events[-1]["raw"].endswith(" ***")


def test_acp_snapshot_hides_the_key_used_at_launch(tmp_path, monkeypatch):
    monkeypatch.setattr(acp.C, "runs_dir", lambda: tmp_path)
    monkeypatch.setattr(PV, "key", lambda: RELAY)
    agent = acp.ACPAgent({"id": "codex", "type": "acp", "provider": "key"}, str(tmp_path), mode="ask")
    agent._started_keys = (KEY,)
    agent._emit({"type": "error", "text": f"The service returned {KEY}."})
    agent.save()
    saved = (agent.dir / "session.json").read_text()
    assert "The service returned ***." in saved and KEY not in saved


def test_pi_hides_the_key_before_cutting_the_saved_error(tmp_path, monkeypatch):
    monkeypatch.setattr(pi_rpc.C, "runs_dir", lambda: tmp_path)
    agent = pi_rpc.PiAgent({"id": "pi", "type": "pi"}, str(tmp_path), mode="ask")
    agent._started_keys = (RELAY,)
    text = "x" * 590 + " " + RELAY
    agent._on({"type": "message_end", "message": {"role": "assistant", "stopReason": "error", "errorMessage": text}})
    agent.save()
    saved = (agent.dir / "session.json").read_text()
    assert agent.events[-1]["text"] == "x" * 590 + " ***"
    assert RELAY[:9] not in saved


def test_hermes_hides_the_key_before_cutting_the_failure_reason(tmp_path, monkeypatch):
    log = tmp_path / "errors.log"
    log.write_text(f"API call failed after 3 retries. HTTP 500: {'x' * 150} {KEY}\n")
    monkeypatch.setattr(acp, "_engine_log", lambda _manifest: log)
    monkeypatch.setattr(PV, "key", lambda: KEY)
    msg = acp._engine_model_failure({"id": "hermes", "type": "acp", "prepare": "hermes"}, 0)
    assert " ***," in msg and KEY[:9] not in msg


def test_the_line_about_choosing_an_agent_is_plain(tmp_path, monkeypatch):
    from meshpool_harness import capabilities as CAP, harness_router as HRT

    def down(_kind):
        raise RuntimeError(f"The list refused {KEY}.")
    s = _session(tmp_path, monkeypatch, {"id": "custom", "type": "acp", "env": {"CUSTOM_API_KEY": KEY}})
    s.kind = "code"
    monkeypatch.setattr(CAP, "needs", lambda _t: ["presentation"])
    monkeypatch.setattr(HRT, "_ready", down)
    for name, value in (("_ask_behind", lambda t: t), ("_office_to_own", lambda t: None), ("_excel_to_agent", lambda *_a: False),
                        ("internet_off", lambda: False), ("_office_ready", lambda **_k: None)):
        monkeypatch.setattr(s, name, value)
    s._capability_turn("Make slides.")
    line = s.events[-1]
    assert line["type"] == "status" and line["text"].startswith("Could not check which agent can do this:")
    assert "***" in str(line) and KEY not in str(line)


def test_a_workbook_that_could_not_be_built_is_told_before_any_cut(tmp_path, monkeypatch):
    from meshpool_harness import dcf_net as NET

    def fail(*_a, **_kw):
        raise RuntimeError("HTTP 500: " + "x" * 1980 + " " + KEY)
    s = _session(tmp_path, monkeypatch, {"id": "custom", "type": "acp", "env": {"CUSTOM_API_KEY": KEY}})
    s._stop_req, s.cp, s.goal, s.gs = False, None, None, None
    monkeypatch.setattr(NET, "needed", lambda *_a: None)
    monkeypatch.setattr(NET, "build", fail)
    assert s._dcf_net(0) == ""
    assert s.events[-1]["detail"].endswith(" ***") and KEY[:9] not in str(s.events)


def test_pi_lines_about_a_retry_and_an_add_on_are_plain_before_any_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(pi_rpc.C, "runs_dir", lambda: tmp_path)
    agent = pi_rpc.PiAgent({"id": "pi", "type": "pi"}, str(tmp_path), mode="ask")
    agent._started_keys = (RELAY,)
    agent._on({"type": "auto_retry_start", "errorMessage": "x" * 145 + " " + RELAY, "attempt": 1, "maxAttempts": 3})
    assert agent.events[-1]["text"] == "The model call failed (" + "x" * 145 + " ***). Retrying (1/3)."
    agent._on({"type": "extension_error", "error": "x" * 285 + " " + RELAY})
    assert agent.events[-1]["text"] == "Pi extension error: " + "x" * 285 + " ***"


def test_passwords_count_as_keys_and_plain_words_and_paths_do_not():
    env = {"CUSTOM_PASSWORD": "hq4-Lm82ttWy19_ss", "CUSTOM_KEY": "password", "AUTH_MODE": "autenticación", "APP_CREDENTIALS": "/home/sara/app-2024/login.json",
           "CITY": "hq4-Lm82ttWy19_city"}
    manifest = {"type": "acp", "env": env}
    text = "password: the autenticación login for hq4-Lm82ttWy19_ss in /home/sara/app-2024/login.json failed."
    assert HR.hide_keys(text, manifest) == text.replace("hq4-Lm82ttWy19_ss", "***")


def test_hermes_reason_is_cleaned_before_a_bar_ends_it(tmp_path, monkeypatch):
    log = tmp_path / "errors.log"
    log.write_text("API call failed after 3 retries. HTTP 500: Refused zq7-Kd93mmAx|81_tt04 today | more\n")
    monkeypatch.setattr(acp, "_engine_log", lambda _manifest: log)
    monkeypatch.setattr(PV, "key", lambda: "zq7-Kd93mmAx|81_tt04")
    msg = acp._engine_model_failure({"id": "hermes", "type": "acp", "prepare": "hermes"}, 0)
    assert "(500): Refused ***, so" in msg


def test_a_failed_start_is_kept_without_the_key(tmp_path, monkeypatch):
    from meshpool_harness.hrouter import health
    kept = []
    monkeypatch.setattr(health, "start_failed", lambda hid, why: kept.append(why))
    for cls, mod, start, track in ((acp.ACPAgent, acp, "_ensure_session", "_ensure_session_tracked"), (pi_rpc.PiAgent, pi_rpc, "_start", "_start_tracked")):
        monkeypatch.setattr(mod.C, "runs_dir", lambda: tmp_path)
        agent = cls({"id": "pi" if mod is pi_rpc else "custom", "type": "pi" if mod is pi_rpc else "acp"}, str(tmp_path), mode="ask")
        agent._started_keys = (KEY,)

        def refuse():
            raise RuntimeError(f"Start refused for {KEY}.")
        monkeypatch.setattr(agent, start, refuse)
        try:
            getattr(agent, track)()
        except RuntimeError:
            pass
        assert agent.start_error == kept.pop() == "Start refused for ***."


def test_an_empty_error_field_reads_as_before(tmp_path, monkeypatch):
    monkeypatch.setattr(pi_rpc.C, "runs_dir", lambda: tmp_path)
    agent = pi_rpc.PiAgent({"id": "pi", "type": "pi"}, str(tmp_path), mode="ask")
    agent._on({"type": "extension_error", "error": None})
    assert agent.events[-1]["text"] == "Pi extension error: None"


def test_the_hermes_reason_is_found_as_before(tmp_path, monkeypatch):
    """The reason may stand on the next line, and a setting may read like the log's own words."""
    log = tmp_path / "errors.log"
    log.write_text("API call failed after 3 retries.\nHTTP 500: Service unavailable.\n")
    monkeypatch.setattr(acp, "_engine_log", lambda _manifest: log)
    manifest = {"id": "hermes", "type": "acp", "prepare": "hermes", "env": {"CUSTOM_PASSWORD": "API call failed after"}}
    assert "(500): Service unavailable., so" in acp._engine_model_failure(manifest, 0)


def test_a_long_add_on_error_is_read_only_as_far_as_it_is_shown(tmp_path, monkeypatch):
    from meshpool_harness.core import endpoint as EP
    seen = []
    real = EP.re.finditer
    monkeypatch.setattr(EP.re, "finditer", lambda p, t, *a: seen.append(len(t)) or real(p, t, *a))
    HR.hide_keys("x" * 3_000_000, {"type": "acp"}, SimpleNamespace(_started_keys=(KEY,)), 300)
    assert seen and max(seen) < 400


def test_a_sign_in_of_the_agent_and_a_short_password_are_keys_too():
    m = {"type": "acp", "auth": {"methodId": "own-token", "token": "Harbor!Gate"},
         "env": {"CUSTOM_PASSWORD": "quay?stone", "CUSTOM_TOKEN": "plain-words"}}
    assert HR.hide_keys("own-token Harbor!Gate quay?stone plain-words", m) == "own-token *** *** plain-words"


def test_one_odd_sign_in_field_does_not_hide_the_other_keys_from_the_search():
    m = {"type": "acp", "auth": {"methodId": "custom", "_meta": {"a": 1}, "username": "administrator", "password": "harborgate"},
         "env": {"CUSTOM_API_KEY": KEY, "CUSTOM_PASSWORD": "/Rk3mV9tQzX1c8w="}}
    assert HR.hide_keys(f"administrator harborgate {KEY} /Rk3mV9tQzX1c8w=", m) == "administrator *** *** ***"


def test_an_address_in_the_settings_does_not_change_how_an_error_is_read(tmp_path, monkeypatch):
    url = "https://id.example.test/start-2026"
    env = {"SERVICE_AUTH_URL": url, "SERVICE_BEARER": KEY}
    text = f"Could not sign in to {url}; Authorization: Bearer {KEY}"
    assert HR.hide_keys(text, {"type": "acp", "env": env}) == text, "the address stays, so the error is still read as a raw one"
    s = _session(tmp_path, monkeypatch, {"type": "acp", "env": env})
    s.emit({"type": "error", "text": text})
    assert KEY not in str(s.events)


def test_a_workbook_error_that_begins_with_empty_space_keeps_its_reason(tmp_path, monkeypatch):
    from meshpool_harness import dcf_net as NET

    def fail(*_a, **_kw):
        raise RuntimeError(" " * 2000 + "Workbook is locked. " + KEY)
    s = _session(tmp_path, monkeypatch, {"id": "custom", "type": "acp", "env": {"CUSTOM_API_KEY": KEY}})
    s._stop_req, s.cp, s.goal, s.gs = False, None, None, None
    monkeypatch.setattr(NET, "needed", lambda *_a: None)
    monkeypatch.setattr(NET, "build", fail)
    assert s._dcf_net(0) == ""
    assert s.events[-1]["text"].endswith("Workbook is locked. ***")
