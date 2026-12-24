"""The model may send any type for a command: it is told what was wrong and the job goes on. {"command": 5} ended the
whole job with "'int' object is not iterable"."""
import json

import pytest

from meshpool_harness.agent.core import Agent
from meshpool_harness.core import tools as T


@pytest.mark.parametrize("bad", [5, 1.5, True, False, None, {"a": 1}, {}])
def test_shell_script_takes_any_type(bad):
    assert T.shell_script(bad) == ""


def test_a_script_and_a_list_read_as_before():
    assert T.shell_script("ls -la") == "ls -la"
    assert T.shell_script(["bash", "-lc", "ls | wc"]) == "ls | wc"
    assert T.shell_script(["echo", "a b"]) == "echo 'a b'"
    assert T.shell_script(("ls", 5)) == "ls 5" and T.shell_script([]) == ""


@pytest.mark.parametrize("mode", ["ask", "auto", "bypass"])
@pytest.mark.parametrize("bad", [5, True, {"a": 1}])
def test_the_model_is_told_and_the_job_goes_on(tmp_path, monkeypatch, bad, mode):
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    a = Agent(str(tmp_path), mode=mode, profile="work", approve=lambda *x, **k: ("yes", ""))
    seen = []

    def chat(turn):
        seen.append(list(a.messages))
        if len(seen) == 1:
            return {"content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": "shell", "arguments": json.dumps({"command": bad})}}]}, False
        return {"content": "Finished the job."}, False
    a._chat = chat
    assert a.send("do the job") == "Finished the job."
    told = [m["content"] for m in seen[1] if m["role"] == "tool"]
    assert told and told[0].startswith("ERROR: shell: `command` must be a list"), told
