"""Found in use, 1 January 2027, ninth round: what is a source file when a turn ends, and a reason that was asked for and given. The
model is a script: no network."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_verify_finish import NUDGE, PASS, _bash, _env, _repo, _scripted, _users  # noqa: E402,F401

from meshpool_harness.agent import critic as CR  # noqa: E402

REASON = {"content": "Nothing here can run: the tests need the company's server."}


@pytest.mark.parametrize("name, source", [
    (".env", False), (".env.local", False), ("prod.env", False), (".gitignore", False), ("web/.dockerignore", False),
    ("settings.ini", False), ("config.yaml", False), ("app-config.yml", False), ("config.prod.yaml", False), ("nginx.conf", False),
    ("a.py", True), ("environment.py", True), ("config.py", True), ("settings.ts", True), ("Dockerfile", True), ("Makefile", True),
    ("pyproject.toml", True), ("setup.cfg", True), ("pytest.ini", True), ("tox.ini", True), ("docker-compose.yml", True),
    ("openapi.yaml", True), (".github/workflows/config.yml", True), (".circleci/config.yml", True), (".pre-commit-config.yaml", True)])
def test_a_settings_file_is_no_source_file(name, source):
    assert CR._source(name) is source
    assert CR._source("sub/" + name) is source


@pytest.mark.parametrize("cmd, times", [("echo PORT=8081 >> .env", 0), ("echo PORT=8081 >> .env; echo '# x' >> a.py", 1)])
def test_a_line_in_env_is_not_sent_back_and_code_beside_it_is(tmp_path, cmd, times):
    r = _repo(tmp_path)
    for f in ("a.py", "tests/test_a.py"):                # written long ago: a turn counts what is as new as itself
        os.utime(r / f, (1_700_000_000, 1_700_000_000))
    a = _scripted(r, lambda n, body: _bash(0, cmd) if n == 0 else REASON if n > 1 or not times else {"content": "Done."})
    a.send("change the port to 8081")
    assert sum(NUDGE in u for u in _users(a)) == times and len(a.bodies) == 2 + times


def test_a_reason_that_was_given_ends_it_and_another_change_is_asked_about_again(tmp_path):
    r = _repo(tmp_path)
    said = {0: _bash(0, "echo '# one' >> a.py"), 1: {"content": "Done."}, 2: _bash(2, "which pytest"), 3: REASON}
    a = _scripted(r, lambda n, body: said[n])
    assert a.send("add a comment to a.py").endswith("server.")
    assert len(a.bodies) == 4 and sum(NUDGE in u for u in _users(a)) == 1
    more = {0: _bash(0, "echo '# two' >> a.py"), 1: {"content": "Done."}, 2: _bash(2, "echo '# three' >> a.py"), 3: {"content": "Done."},
            4: _bash(4, PASS), 5: {"content": "Done, tests pass."}}
    b = _scripted(r, lambda n, body: more[n])
    b.send("add two comments to a.py")
    assert sum(NUDGE in u for u in _users(b)) == 2


@pytest.mark.parametrize("answers, notes", [
    (["Done. All tests pass."] * 4, 2),                                                     # the note was passed over: once more, then it ends
    (["Done.\n", "Done.", "Done."], 2),
    (["Done. All tests pass.", "Done. I ran nothing: there is no Python here."], 1),        # a reason
    (["Done.", _bash(1, PASS), "Done."], 1)])                                               # the check ran; the same word is true now
def test_the_same_answer_again_is_no_reason(tmp_path, answers, notes):
    r = _repo(tmp_path)
    a = _scripted(r, lambda n, body: _bash(0, "echo '# one' >> a.py") if n == 0 else
                  answers[n - 1] if isinstance(answers[n - 1], dict) else {"content": answers[n - 1]})
    a.send("add a comment to a.py")
    assert sum(NUDGE in u for u in _users(a)) == notes and len(a.bodies) == 2 + notes + sum(isinstance(x, dict) for x in answers)
