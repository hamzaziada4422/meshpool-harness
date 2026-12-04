"""The no-internet switch (offline.py): the tool list has no web tool, a call to one is refused, online servers are not
offered or called, outside agents are refused, and the model maker table behind the Settings "Where your messages go"
line. No network, no model."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness import offline as OFF  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import mcp as M  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import modelcaps as MC  # noqa: E402

WEB = ("web_search", "web_research", "fetch_url")


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_INTERNET", "1")
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)


def _names(a):
    return [x["function"]["name"] for x in a.tool_schemas()]


class FakeServer:
    def __init__(self, name, spec, tools):
        self.name, self.spec, self.tools, self.status = name, spec, [{"name": t, "inputSchema": {}} for t in tools], "connected"
        self.calls = []

    def call_with_images(self, tool, args, project=None):
        self.calls.append(tool)
        return ("ran " + tool, False), []


def _manager():
    m = M.Manager(roots=["."])
    web = FakeServer("meshpool-web", {"command": "python", "args": ["-m", "meshpool_harness.agent.web_mcp_server"]},
                     ["web_search", "web_fetch"])
    office = FakeServer("meshpool-office", {"command": "python", "args": ["-m", "meshpool_harness.agent.office_mcp_server"]},
                        ["read_document"])
    app = FakeServer("github", {"url": "https://example.com/mcp"}, ["list_issues"])
    for s in (web, office, app):
        m.servers[s.name] = s
    m._rebuild()
    return m, web, office, app


@pytest.mark.parametrize("profile", ["code", "work"])
def test_tool_list_without_internet(tmp_path, profile):
    a = Agent(str(tmp_path), profile=profile)
    assert any(n in _names(a) for n in WEB)            # on by default
    a.no_internet = True
    for n in WEB:
        assert n not in _names(a) and n not in a._tool_names()
    assert any(n in _names(a) for n in ("read_file", "shell"))     # local tools stay


def test_global_switch_turns_it_off_for_every_chat(tmp_path, monkeypatch):
    a = Agent(str(tmp_path), profile="code")
    monkeypatch.setenv("MH_INTERNET", "0")
    assert a._net_off() and not any(n in _names(a) for n in WEB)


def test_plan_mode_drops_web_tools(tmp_path):
    a = Agent(str(tmp_path), profile="code")
    a.plan, a.no_internet = True, True
    assert not any(n in _names(a) for n in WEB)


def test_call_to_a_web_tool_is_refused(tmp_path):
    a = Agent(str(tmp_path), profile="code")
    a.no_internet = True
    for name, args in (("web_search", {"query": "Project Falcon"}), ("fetch_url", {"url": "https://example.com"}),
                       ("web_research", {"question": "x"})):
        out = a._run_tool({"id": "c1", "function": {"name": name, "arguments": json.dumps(args)}})
        assert OFF.MESSAGE in out


def test_online_servers_are_hidden_and_refused(tmp_path):
    m, web, office, app = _manager()
    a = Agent(str(tmp_path), profile="code", mcp=m)
    a.office_on = True
    m.no_internet = a._net_off
    on = _names(a)
    assert any("web_search" in n for n in on) or any("list_issues" in n for n in on)
    a.no_internet = True
    off = _names(a)
    assert not any("web_search" in n or "web_fetch" in n or "list_issues" in n for n in off)
    assert any("read_document" in n for n in off)       # built-in local servers stay
    out = m.call("mcp__github__list_issues", {})
    assert out == (OFF.MESSAGE, True) and not app.calls
    assert not any(srv.calls for srv in (web, app))
    r = a._run_tool({"id": "c2", "function": {"name": "mcp__github__list_issues", "arguments": "{}"}})
    assert OFF.MESSAGE in r and not app.calls


def test_online_servers_are_not_started_while_off(tmp_path, monkeypatch):
    cfg = tmp_path / "mcp.json"
    cfg.write_text(json.dumps({"mcpServers": {"github": {"url": "https://example.com/mcp"}}}))
    m = M.Manager(roots=[str(tmp_path)], path=cfg)
    m.no_internet = True
    m.start(timeout=2, use_health=False)
    assert "github" not in m.servers and "github" in m.held


def test_spec_classes():
    assert OFF.online_spec({"url": "https://x"})
    assert OFF.online_spec({"command": "python", "args": ["-m", "meshpool_harness.agent.browser_mcp_server"]})
    assert OFF.online_spec({"command": "npx", "args": ["some-server"]})
    assert not OFF.online_spec({"command": "npx", "args": ["some-server"], "local": True})
    assert not OFF.online_spec({"command": "python", "args": ["-m", "meshpool_harness.agent.office_mcp_server"]})


def test_outside_agents_are_refused():
    assert "cannot be kept offline" in OFF.harness_refusal({"type": "acp", "name": "Codex"})
    assert OFF.harness_refusal({"type": "builtin", "name": "meshpool"}) == ""


def test_web_helpers_refuse(monkeypatch):
    from meshpool_harness import web as WEB_
    monkeypatch.setenv("MH_INTERNET", "0")
    with pytest.raises(OFF.NoInternet):
        WEB_._get("https://example.com")
    from engines.forge import research as RS
    assert RS.allowed(None, None)[0] is False


def test_chat_flag_in_meta(tmp_path):
    d = tmp_path / "home"
    from meshpool_harness import config as C
    sess = C.runs_dir() / "sessions" / "abc-1"
    sess.mkdir(parents=True)
    (sess / "meta.json").write_text(json.dumps({"no_internet": True}))
    assert OFF.chat_flag("abc-1") and OFF.blocked_for("abc-1") and not OFF.chat_flag("zzz")
    assert d is not None


def test_maker_table():
    for model, who in (("deepseek-v4.1-flash", "DeepSeek"), ("claude-haiku-4.5", "Anthropic"), ("anthropic/claude-x", "Anthropic"),
                       ("gpt-6.1-terra", "OpenAI"), ("o3-mini", "OpenAI"), ("o4", "OpenAI"), ("kimi-k2", "Moonshot AI"),
                       ("glm-5", "Zhipu AI"), ("grok-4", "xAI"), ("gemini-3", "Google"), ("qwen3-max", "Alibaba"),
                       ("llama-4", "Meta"), ("mistral-large", "Mistral AI"),
                       ("meshpool-fast", "meshpool chooses the model"), ("meshpool-balanced", "meshpool chooses the model"),
                       ("meshpool-max", "meshpool chooses the model"), ("something-else", ""), ("", "")):
        assert MC.maker(model) == who, model
    assert MC.maker_line("deepseek-v4.1-flash") == "Your model: DeepSeek V4.1 Flash, made by DeepSeek"
    assert MC.maker_line("something-else") == "Your model: something-else"
    assert MC.maker_line("meshpool-fast").endswith("meshpool chooses the model.")


def test_settings_data_info_and_capability(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "mcp.json"))
    monkeypatch.delenv("MH_INTERNET", raising=False)
    from meshpool_harness.ui import settings_v2 as SV
    rows = SV.capabilities()
    assert rows[0]["id"] == "internet" and rows[0]["on"] is True and not rows[0]["advanced"]
    SV.set_capability("internet", False)
    assert OFF.global_off() and SV.data_info()["internet_off"] is True
    SV.set_capability("internet", True)
    assert not OFF.global_off()
    assert "made by" in SV.data_info()["model_line"] or SV.data_info()["model_line"].startswith("Your model")
