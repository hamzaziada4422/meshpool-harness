"""Faults the standing hunt found, round 7, in `meshpool -p`: each test runs the command as a script does, with a scripted model."""
from __future__ import annotations

import io
import json
import sys

import pytest
from test_ws23_cli_session import home, proj, script  # noqa: F401

from meshpool_harness import cli
from meshpool_harness.agent import core


@pytest.fixture(autouse=True)
def quiet(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "own-mcp.json"))
    monkeypatch.setenv("MH_MCP_START_S", "8")
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    for k in ("MH_MCP_CONFIG", "MH_STRICT_MCP"):
        monkeypatch.setenv(k, "x")
        monkeypatch.delenv(k)
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setattr(A, "_RUN_MCP_SPEC", [])


# ---------- the servers of --mcp-config ----------
@pytest.mark.parametrize("text, why", [
    (None, "no file at"), ('{"mcpServers": {"a": {"command": "x"},}}', "could not read it"), ('{"x": 1}', "mcpServers"), ("[]", "mcpServers"),
    ('{"ledger": {"command": "x"}}', "mcpServers"), ('{"mcpServers": ["a"]}', "mcpServers")])
@pytest.mark.parametrize("how", ["file", "text"])
def test_a_config_that_cant_be_read_ends_the_run_before_the_model_is_asked(monkeypatch, proj, capfd, tmp_path, text, why, how):  # noqa: F811
    monkeypatch.setattr(core.Agent, "_chat", lambda *a, **k: pytest.fail("asked the model"))
    f = tmp_path / "my servers.json"
    if text is not None:
        f.write_text(text)
    if how == "text" and not (text or "").startswith("{"):
        pytest.skip("only an object is JSON text")
    rc = cli.main(["--dir", str(proj), "-p", "what does the ledger say", "--json", "--mcp-config", text if how == "text" else str(f)])
    cap = capfd.readouterr()
    assert rc == 2 and "--mcp-config: " in cap.err and why in cap.err and not cap.out


def test_right_configs_are_taken(monkeypatch, tmp_path):
    from meshpool_harness.agent.tui import _mcp_for_run
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "my servers.json").write_text('\ufeff{"servers": {"a": {"url": "https://x.invalid"}}, "inputs": []}', encoding="utf-8")
    assert _mcp_for_run("~/my servers.json") == {"a": {"url": "https://x.invalid"}}
    for text in (' {"mcpServers": {}}', "{}", '{"mcpServers": null}', '{"mcpServers": []}'):
        assert _mcp_for_run(text) == {}, text
    for text, odd in (('{"mcpServers": {"_comment": "our ledger", "a": {"command": "b"}}}', ["_comment"]),
                      ('{"mcpServers": {"a": {"command": "b"}, "old": null}}', ["old"]),
                      ('{"mcpServers": {"a": {"command": "b"}}, "servers": []}', []), ('{"mcpServers": {"a": {"command": "b"}}, "servers": ["x"]}', [])):
        named: list = []
        assert _mcp_for_run(text, named) == {"a": {"command": "b"}} and named == odd, text
    assert _mcp_for_run('{"mcpServers": {"a": {"command": "b"}}, "servers": {"a": {"command": "c"}, "d": {"command": "e"}}}') == {
        "a": {"command": "b"}, "d": {"command": "e"}}


@pytest.mark.parametrize("strict", [[], ["--strict-mcp-config"]])
def test_a_server_that_does_not_start_is_named_and_the_run_goes_on(monkeypatch, proj, capfd, tmp_path, strict):  # noqa: F811
    script(monkeypatch, "No ledger tool here.")
    (tmp_path / "own-mcp.json").write_text('{"mcpServers": {"saved": {"command": "no-such-program-b"}}}')
    spec = '{"mcpServers": {"ledger": {"command": "no-such-program-a"}, "off": {"command": "x", "disabled": true}}}'
    rc = cli.main(["--dir", str(proj), "-p", "what does the ledger say", "--json", "--mcp-config", spec, *strict])
    cap = capfd.readouterr()
    got = json.loads(cap.out)
    assert rc == 0 and got["ok"] and got["result"] == "No ledger tool here."
    assert [x["name"] for x in got["mcp_missing"]] == (["ledger"] if strict else ["saved", "ledger"])
    assert "in this run: ledger: " in cap.err and ("saved: " in cap.err) == (not strict)


@pytest.mark.parametrize("name, value", [("_comment", '"our ledger"'), ("old", "null"), ("a", '"npx a"')])
def test_an_entry_that_is_no_server_is_named_and_the_run_goes_on(monkeypatch, proj, capfd, name, value):  # noqa: F811
    script(monkeypatch, "It is 42.")
    assert cli.main(["--dir", str(proj), "-p", "how much", "--json", "--mcp-config", f'{{"mcpServers": {{"{name}": {value}}}}}']) == 0
    cap = capfd.readouterr()
    assert json.loads(cap.out)["result"] == "It is 42." and f"{name}: it is not" in cap.err


def test_servers_that_start_or_were_not_asked_for_are_not_named(monkeypatch, proj, capfd):  # noqa: F811
    script(monkeypatch, "Fine.")
    assert cli.main(["--dir", str(proj), "-p", "hello", "--json", "--mcp-config", '{"mcpServers": {}}']) == 0
    cap = capfd.readouterr()
    assert "mcp_missing" not in json.loads(cap.out) and "MCP" not in cap.err


def test_no_mcp_with_a_config_says_that_its_servers_are_not_there(monkeypatch, proj, capfd):  # noqa: F811
    script(monkeypatch, "Fine.")
    assert cli.main(["--dir", str(proj), "-p", "hello", "--no-mcp", "--mcp-config", '{"mcpServers": {"ledger": {"command": "x"}}}']) == 0
    assert "ledger: it was not started" in capfd.readouterr().err


def test_the_terminal_shows_a_failed_server_first(monkeypatch):
    from types import SimpleNamespace as N

    from meshpool_harness.agent import tui as T
    mcp = N(status=lambda: [{"name": "ledger", "status": "error"}])
    assert T._notices(N(messages=[]), mcp)[0].startswith("MCP server ledger failed to start")


# ---------- the file of --output-last-message ----------
@pytest.mark.parametrize("where,why", [("", "is a folder"), ("kept.txt/answer.txt", "kept.txt is not a folder"), ("kept.txt/a/answer.txt", "kept.txt is not a folder")])
def test_an_answer_that_cant_be_written_is_said_before_the_model_is_asked(monkeypatch, proj, capfd, tmp_path, where, why):  # noqa: F811
    monkeypatch.setattr(core.Agent, "_chat", lambda *a, **k: pytest.fail("asked the model"))
    (tmp_path / "kept.txt").write_text("x")
    rc = cli.main(["--dir", str(proj), "-p", "hello", "--json", "--output-last-message", str(tmp_path / where)])
    cap = capfd.readouterr()
    assert rc == 2 and "--output-last-message: " in cap.err and why in cap.err and not cap.out


def test_a_file_without_write_rights_is_said_too(monkeypatch, tmp_path):
    from meshpool_harness.agent import tui
    (tmp_path / "answer.txt").write_text("old")
    assert tui.cannot_write(str(tmp_path / "answer.txt")) == tui.cannot_write(str(tmp_path / "new.txt")) == ""
    monkeypatch.setenv("HOME", str(tmp_path))
    assert tui.cannot_write("~/answer.txt") == tui.cannot_write("~/no/such/answer.txt") == ""
    monkeypatch.chdir(tmp_path)
    assert tui.cannot_write("answer.txt") == tui.cannot_write("new.txt") == ""
    monkeypatch.setattr(tui.os, "access", lambda p, how: False)              # root may write everywhere
    assert tui.cannot_write("answer.txt") == "answer.txt may not be written" and tui.cannot_write("new.txt") and tui.cannot_write("no/new.txt")


@pytest.mark.parametrize("by_the_run", [True, False])
def test_a_folder_that_isnt_there_yet_is_no_reason_to_refuse(monkeypatch, proj, capfd, tmp_path, by_the_run):  # noqa: F811
    script(monkeypatch, "It is 42.")
    real, out = core.Agent._chat, tmp_path / "report" / "july"

    def chat(self, *a, **k):
        if by_the_run:
            out.mkdir(parents=True, exist_ok=True)
        return real(self, *a, **k)
    monkeypatch.setattr(core.Agent, "_chat", chat)
    assert cli.main(["--dir", str(proj), "-p", "make the report", "--json", "--output-last-message", str(out / "answer.txt")]) == 0
    assert (out / "answer.txt").read_text() == "It is 42." and json.loads(capfd.readouterr().out)["ok"]


@pytest.mark.parametrize("fmt", [["--json"], ["--output-format", "stream-json"], []])
def test_the_answer_is_on_stdout_when_the_disk_is_full(monkeypatch, proj, capfd, tmp_path, fmt):  # noqa: F811
    import pathlib
    script(monkeypatch, "It is 42.")
    real = pathlib.Path.write_text

    def full(self, *a, **k):
        if self.name == "answer.txt":
            raise OSError(28, "No space left on device")
        return real(self, *a, **k)
    monkeypatch.setattr(pathlib.Path, "write_text", full)
    rc = cli.main(["--dir", str(proj), "-p", "how much", *fmt, "--output-last-message", str(tmp_path / "answer.txt")])
    cap = capfd.readouterr()
    assert rc == 1 and "No space left on device" in cap.err and "It is 42." in cap.out
    if fmt:
        assert json.loads(cap.out.strip().splitlines()[-1])["result"] == "It is 42."


def test_the_answer_is_written_as_before(monkeypatch, proj, capfd, tmp_path):  # noqa: F811
    script(monkeypatch, "It is 42.")
    (tmp_path / "answer.txt").write_text("the answer of last time, and longer")
    assert cli.main(["--dir", str(proj), "-p", "how much", "--json", "--output-last-message", str(tmp_path / "answer.txt")]) == 0
    assert (tmp_path / "answer.txt").read_text() == "It is 42." and json.loads(capfd.readouterr().out)["ok"]
