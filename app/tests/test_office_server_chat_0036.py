"""0.0.36 release gate (Autodesk deck on Hermes): the office server meshpool starts for an outside agent was not told
which chat it serves, so it never read the user's own words (asked.txt), never saw Stop, and could not read the chat's
mode for Bypass permissions. office_server, lean_mcp and Pi now pass the chat."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.harnesses import acp as A  # noqa: E402


def _env(spec):
    return {e["name"]: e["value"] for e in spec["env"]}


def test_the_office_server_knows_its_chat(tmp_path):
    env = _env(A.office_server([str(tmp_path)], chat="20261215-104723-d617"))
    assert env["MH_CHAT_ID"] == "20261215-104723-d617"
    assert env["MESHPOOL_ASKED_FILE"] == str(A.asked_file("20261215-104723-d617"))
    assert env["MESHPOOL_STOP_FILE"] == str(A.stop_file("20261215-104723-d617"))


def test_without_a_chat_nothing_is_invented(tmp_path, monkeypatch):
    for k in ("MH_CHAT_ID", "MESHPOOL_ASKED_FILE", "MESHPOOL_STOP_FILE"):
        monkeypatch.delenv(k, raising=False)
    env = _env(A.office_server([str(tmp_path)]))
    assert not {"MH_CHAT_ID", "MESHPOOL_ASKED_FILE", "MESHPOOL_STOP_FILE"} & set(env)


def test_lean_mcp_passes_the_chat_on(tmp_path):
    out = A.lean_mcp([], True, str(tmp_path), True, False, chat="c-1")
    assert _env(out[-1])["MH_CHAT_ID"] == "c-1"


def test_the_session_attaches_the_office_server_with_its_own_chat():
    src = Path(A.__file__).read_text(encoding="utf-8")
    assert "office_server([str(self.root)], chat=self.id)" in src
    assert "chat=self.id)" in src.split("lean_mcp(mcp, office")[1].split("\n")[0]
