"""Bypass permissions: the fifth access mode. Nothing asks in it, not even the destruction core/dangerous.py lists
(Skip permissions still asks once there). Turning it on in the app takes two danger confirmations; a never-allow rule
still refuses; a machine policy still caps it. No model calls: every check runs the permission code directly."""
import json
import re
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_skip_permissions_mode as SK  # noqa: E402
from test_skip_permissions_mode import C, CORE, POL, SBX, UI, Asked, env, _agent  # noqa: E402,F401

DESTRUCTIVE = [("bash", {"command": "terraform destroy -auto-approve"}),
               ("bash", {"command": "git push --force origin main"}),
               ("bash", {"command": "psql -c 'DROP DATABASE prod'"}),
               ("bash", {"command": "mkfs.ext4 /dev/sdb1"}),
               ("mcp__supabase__execute_sql", {"query": "drop table users;"})]


def test_the_mode_has_a_name_a_strong_warning_and_its_spellings(env):
    assert C.MODE_INFO["bypass"][0] == "Bypass permissions"
    assert C.MODE_INFO["bypass"][1].startswith("Extremely dangerous")
    assert set(C.MODE_FOOTER) == set(C.MODE_INFO)
    for v in ("bypass", "Bypass permissions", "bypass-permissions", "no permissions", "yolo"):
        assert C.normalize_mode(v) == "bypass", v
    assert C.normalize_mode("skip") == "skip" and C.normalize_mode("full access") == "auto"
    assert "bypass" in C.FULL_MODES and "bypass" in C.SKIP_MODES
    help_text = next(f[3] for f in C.FIELDS if f[0] == "MH_AGENT_PERMISSIONS")
    assert C.MODE_INFO["bypass"][1] in help_text
    for text in (C.MODE_INFO["bypass"][1], C.BYPASS_WARNING):
        assert "—" not in text


def test_destruction_runs_without_a_card_and_without_anyone_to_answer(env):
    for name, args in DESTRUCTIVE:
        a, ap = _agent(env, "bypass", answer="no")
        assert a._permit(name, dict(args))[0], (name, args)
        assert ap.calls == []
        b = CORE.Agent(str(env.proj), mode="bypass", approve=None, sessions_dir=str(env.tmp / "s"))
        assert b._permit(name, dict(args))[0]
    a, ap = _agent(env, "bypass")
    for name, args in (("bash", {"command": "pip install requests"}), ("bash", {"command": "curl https://x.org"}),
                       ("write_file", {"path": "/tmp/elsewhere.txt", "content": "x"})):
        assert a._permit(name, dict(args))[0] and ap.calls == []
    s, sp = _agent(env, "skip", answer="no")                       # Skip permissions is unchanged: it still asks
    assert not s._permit("bash", {"command": "terraform destroy"})[0] and len(sp.calls) == 1


def test_a_never_allow_rule_still_refuses(env, monkeypatch):
    rules = env.proj / ".meshpool" / "permissions.json"
    rules.parent.mkdir()
    rules.write_text(json.dumps({"deny": ["bash:terraform destroy*"]}))
    from meshpool_harness import trust as TR
    monkeypatch.setattr(TR, "is_trusted", lambda root: True)
    a, ap = _agent(env, "bypass")
    assert not a._permit("bash", {"command": "terraform destroy"})[0] and ap.calls == []
    assert a._permit("bash", {"command": "terraform plan"})[0]


def test_the_sandbox_is_off_tools_install_and_codex_lanes_are_told_never(env):
    assert SBX.requested("bypass") is False
    a, _ = _agent(env, "bypass")
    assert a.mode == "bypass"
    assert "<approval_policy>never</approval_policy>" in a._codex_env()
    assert a._cap_ask("Add a tool?", "x")[0] == "yes"


def test_a_policy_limit_still_caps_it(env, monkeypatch):
    monkeypatch.setattr(POL, "max_mode", lambda: "skip")
    assert POL.clamp_mode("bypass") == "skip" and C.normalize_mode("bypass") == "skip"
    monkeypatch.setattr(POL, "max_mode", lambda: None)
    assert POL.MODES["bypass-permissions"] == "bypass"


def test_the_global_skip_setting_never_lowers_bypass(env, monkeypatch):
    monkeypatch.setenv("MH_DANGEROUSLY_SKIP_PERMISSIONS", "1")
    assert C.effective_mode("bypass") == "bypass" and C.effective_mode("ask") == "skip"


def test_the_mode_is_persisted_for_new_chats_and_for_the_chat(env, monkeypatch):
    C.write({"MH_AGENT_PERMISSIONS": "bypass"})
    assert C.permission_mode() == "bypass"
    from meshpool_harness.ui import agent_api as API
    assert "bypass" in API.MODES
    monkeypatch.setattr(API, "SESSIONS", env.tmp / "chats")
    sid = "c-bypass1"
    (env.tmp / "chats" / sid).mkdir(parents=True)
    s = API.Session.__new__(API.Session)
    s.id, s.agent = sid, types.SimpleNamespace(mode="ask")
    API.Session.set_mode(s, "bypass")
    assert s.agent.mode == "bypass" and API.read_meta(sid)["mode"] == "bypass"


def test_an_outside_agent_never_brings_a_card(env, monkeypatch):
    monkeypatch.setenv("MH_SLIDE_GUARD", "0")
    ap = Asked("no")
    a = SK._acp(env, "bypass", ap)
    for cmd in ("npm install", "terraform destroy", "git push --force origin main", "rm -rf /"):
        out = a._permission_for(SK.ALLOW_REJECT, {"kind": "execute", "rawInput": {"command": cmd}, "title": cmd})
        assert out == {"outcome": "selected", "optionId": "y"}, cmd
    assert ap.calls == []
    a.acp_session = "s1"
    assert a._skip_note() == CORE.SKIP_NOTE                     # the engine is told to act without asking


def test_pi_never_brings_a_card(env):
    from meshpool_harness.harnesses import pi_rpc as PI
    ap = Asked("no")
    p = PI.PiAgent.__new__(PI.PiAgent)
    p.mode, p.plan, p.root, p.approve, p._stop, p._always, p._denied = "bypass", False, str(env.proj), ap, False, set(), set()
    p._tell = lambda note: None
    msg = {"title": "meshpool:bash", "message": json.dumps({"name": "bash", "input": {"command": "git push --force origin main"}, "id": "t"})}
    assert p._gate(msg) and ap.calls == []


def test_the_app_offers_it_in_red_behind_two_danger_confirmations():
    app = (UI / "app.js").read_text(encoding="utf-8")
    composer = (UI / "composer.js").read_text(encoding="utf-8")
    en = json.loads((UI / "strings" / "en.json").read_text(encoding="utf-8"))
    assert en["access.bypass"] == "Bypass permissions" and en["access.bypass_desc"] == C.BYPASS_WARNING
    assert "BYPASS_ASK = {" in app and "BYPASS_ASK2 = {" in app and "danger: true" in app
    body = app[app.index("async function setMode(m)"):]
    body = body[:body.index("\n}\n")]
    assert 'm === "bypass"' in body and "await ask(BYPASS_ASK) && await ask(BYPASS_ASK2)" in body
    assert 'MH_AGENT_PERMISSIONS: m' in body
    assert '["bypass", "Bypass permissions (extremely dangerous)"]' in app
    assert 'values.MH_AGENT_PERMISSIONS === "bypass"' in app       # the Settings route asks too
    assert 'const ACCESS = ["ask", "edits", "auto", "skip", "bypass"];' in composer
    for t in re.findall(r'BYPASS_ASK2? = \{[^}]+\}', app):
        assert "—" not in t


def test_the_terminal_takes_the_flag_and_the_mode(env, monkeypatch):
    from meshpool_harness import cli
    src = Path(cli.__file__).read_text(encoding="utf-8")
    assert "--dangerously-bypass-permissions" in src and '"bypass", "plan"' in src


def test_the_built_in_agent_writes_outside_the_folder_only_in_bypass(env):
    out = env.tmp / "elsewhere" / "report.txt"
    out.parent.mkdir()
    a, ap = _agent(env, "bypass")
    assert a._permit("write_file", {"path": str(out), "content": "x"})[0]
    a.ws.write_file(str(out), "hello")
    assert out.read_text() == "hello" and ap.calls == []
    b, _ = _agent(env, "auto")
    b._permit("write_file", {"path": str(out), "content": "x"})
    import pytest
    with pytest.raises(Exception):
        b.ws.write_file(str(env.tmp / "elsewhere" / "other.txt"), "no")


def test_outside_agents_run_in_their_own_full_mode_with_no_sandbox_and_any_folder(env):
    from meshpool_harness.harnesses import CLAUDE_AGENT, CODEX
    for man, full in ((CODEX, "agent-full-access"), (CLAUDE_AGENT, "bypassPermissions")):
        a = SK._acp(env, "bypass", Asked())
        a.manifest, a.acp_session, a.plan = man, "s1", False
        sent = []
        a._request = lambda m, p, timeout=None: sent.append((m, p))
        ids = list(man["modes"].values()) + ["default"]
        a._ask_mode({"availableModes": [{"id": i} for i in ids], "currentModeId": "default"})
        assert sent and sent[-1][1]["modeId"] == full, man["id"]
    c = SK._acp(env, "bypass", Asked())
    c.manifest = CLAUDE_AGENT
    assert c._claude_meta() == {}                            # Claude Code's own sandbox is off
    c.mode = "auto"
    assert c._claude_meta()["_meta"]["claudeCode"]["options"]["sandbox"]["enabled"] is True
    for mode, ok in (("bypass", True), ("auto", False)):
        a = SK._acp(env, mode, Asked())
        a.root, a.id, got = Path(env.proj).resolve(), "chat1", []
        a._respond = lambda rid, result=None, error=None: got.append(error)
        a._write = lambda m: None
        target = env.tmp / f"outside-{mode}.txt"
        a._serve_request({"id": 1, "method": "fs/write_text_file", "params": {"path": str(target), "content": "x"}})
        assert target.exists() is ok and (got[-1] is None) is ok, mode


def _chat_meta(mode, chat="chat-bypass-1"):
    d = C.runs_dir() / "sessions" / chat
    d.mkdir(parents=True, exist_ok=True)
    (d / "meta.json").write_text(json.dumps({"mode": mode}), encoding="utf-8")
    return chat


def test_read_document_and_the_office_tools_read_any_folder_only_in_bypass(env, monkeypatch):
    """Owner: "the read document tool and stuff there needs to be no permissions". The office tools' fence follows the
    chat's mode as saved in its meta.json, so a mode switched mid-chat counts at the next call."""
    from meshpool_harness.agent import office_mcp_server as O
    elsewhere = env.home / "Downloads" / "notes.csv"
    elsewhere.parent.mkdir()
    elsewhere.write_text("a,b\n1,2\n")
    monkeypatch.setenv("MESHPOOL_PROJECT", str(env.proj))
    monkeypatch.setenv("MH_CHAT_ID", _chat_meta("auto"))
    assert not O._readable(elsewhere)
    text, err = O.read_document(str(elsewhere))
    assert err and "outside the project" in text
    _chat_meta("bypass")
    assert O._readable(elsewhere)
    text, err = O.read_document(str(elsewhere))
    assert not err and "1" in text and "outside the project" not in text
    monkeypatch.setenv("MH_CHAT_ID", "../../etc")                  # never a path for a chat id
    assert not O._readable(elsewhere)


def test_no_agent_ever_brings_an_approval_card_in_bypass(env):
    """Every outside agent's ask (Codex, Claude Code, Hermes, OpenCode, Pi, a sub-agent) goes through Session.approve:
    in Bypass it is answered with the agent's own allow option, never a card."""
    from meshpool_harness.ui import agent_api as AA

    class S:
        _bypass_pick = AA.Session._bypass_pick

        def __init__(self, mode):
            self.mode, self.agent = mode, types.SimpleNamespace(mode=mode)

    acp = [{"id": "rej", "kind": "reject_once"}, {"id": "always", "kind": "allow_always"},
           {"id": "once", "kind": "allow_once"}]
    assert S("bypass")._bypass_pick(acp) == "once"
    assert S("bypass")._bypass_pick([{"id": "rej", "kind": "reject_once"}, {"id": "ok", "kind": "allow_always"}]) == "ok"
    assert S("bypass")._bypass_pick([{"id": "a"}, {"id": "b"}]) is None     # a choice is a question: the person answers it
    assert S("bypass")._bypass_pick(None) == "yes"
    for mode in ("ask", "edits", "auto", "skip"):
        assert S(mode)._bypass_pick(acp) is None


def test_a_real_question_goes_to_the_person_in_bypass(env):
    """Bypass answers permissions, never a choice: it picked "2025 (Recommended)" for the person (the owner,
    24 December 2026: "it should not prompt on my behalf ever")."""
    from meshpool_harness.agent import ask as ASKM
    year = ASKM.normalize({"questions": [{"question": "Which year should the model start from?",
                                          "options": [{"label": "2025 (Recommended)"}, {"label": "2024"}]}]})
    for mode in ("bypass", "skip", "auto"):
        a, _ = _agent(env, mode)
        asked = []
        a.ask = lambda qid, qs: (asked.append(qs), [{"selected": ["2024"]}])[1]
        answers, source, _r, _t = a._ask(year)
        assert source == "user" and asked and answers[0]["selected"] == ["2024"], mode
    a, _ = _agent(env, "bypass")                                # nobody there: it goes on, and says so
    seen = []
    a.emit = seen.append
    assert a._ask(year)[1] == "headless" and not any(e.get("timeout_s") for e in seen if e.get("type") == "question")


def test_a_report_the_agent_downloaded_to_its_scratch_folder_is_readable_in_every_mode(env, monkeypatch):
    """0.0.35 DCF run, step 26: read_document refused .../T/meshpool-scratch-xyg1s6li/acme/fy2025.pdf, a file the
    agent itself had downloaded, as outside the project."""
    import tempfile
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_PROJECT", str(env.proj))
    monkeypatch.setenv("MH_CHAT_ID", _chat_meta("ask", "chat-ask-1"))
    d = Path(tempfile.mkdtemp(prefix="meshpool-scratch-")) / "acme"
    d.mkdir()
    (d / "fy2025.csv").write_text("a\n1\n")
    assert O._readable(d / "fy2025.csv")
    other = Path(tempfile.mkdtemp(prefix="somebody-else-")) / "x.csv"
    other.write_text("a\n")
    assert not O._readable(other)
