"""swallowed(): a failure the app carries on after is noted in the debug log, only when debug logging is on, never raises and
never writes a secret. And hrouter packs: only the app's own check scripts are ever executed in process."""
from __future__ import annotations

import pytest

from meshpool_harness.core.swallowed import swallowed
from meshpool_harness.hrouter import packs as PK
from meshpool_harness.redact import redact


def test_logs_one_line_when_debug_is_on(monkeypatch, capsys):
    monkeypatch.setenv("MH_DEBUG", "1")
    swallowed(ValueError("bad chart"), "forge.render.chart")
    err = capsys.readouterr()
    assert err.out == ""
    assert err.err.count("\n") == 1
    assert "[swallowed] forge.render.chart: ValueError: bad chart" in err.err


@pytest.mark.parametrize("value", [None, "0", "", "true"])
def test_silent_when_debug_is_off(monkeypatch, capsys, value):
    if value is None:
        monkeypatch.delenv("MH_DEBUG", raising=False)
    else:
        monkeypatch.setenv("MH_DEBUG", value)
    swallowed(ValueError("bad chart"), "forge.render.chart")
    err = capsys.readouterr()
    assert err.out == "" and err.err == ""


def test_never_raises(monkeypatch):
    monkeypatch.setenv("MH_DEBUG", "1")

    class Bad(Exception):
        def __str__(self):
            raise RuntimeError("no text")
    swallowed(Bad(), "x.y")
    swallowed(None, "x.y")                      # not even an exception
    monkeypatch.setattr("sys.stderr", None)     # a closed or missing log
    swallowed(ValueError("a"), "x.y")


def test_never_logs_secrets(monkeypatch, capsys):
    monkeypatch.setenv("MH_DEBUG", "1")
    secret = "sk-abcdefghijklmnopqrstuvwxyz0123456789"
    text = f"call failed api_key={secret} Authorization: Bearer {secret}"
    assert secret in text and secret not in redact(text)       # the app's own remover knows these shapes
    swallowed(RuntimeError(text), "agent.core.model_call")
    err = capsys.readouterr().err
    assert secret not in err
    assert "RuntimeError" in err


def test_a_long_message_is_cut_to_one_short_line(monkeypatch, capsys):
    monkeypatch.setenv("MH_DEBUG", "1")
    swallowed(ValueError("line one\nline two " + "x" * 5000), "x.y")
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and len(err) < 500


# ---------- hrouter/packs.py: only bundled check scripts reach exec -----------------------------------------------------

def test_inline_runs_the_bundled_scripts(tmp_path):
    (tmp_path / "ok.py").write_text("x = 1\n")
    (tmp_path / "bad.py").write_text("def (:\n")
    assert PK._inline(PK.PY_SYNTAX, tmp_path, "ok.py").endswith("checked 1 file(s)")
    assert "bad.py" in PK._inline(PK.PY_SYNTAX, tmp_path, "bad.py")


def test_inline_refuses_text_that_is_not_a_bundled_script(tmp_path):
    marker = tmp_path / "ran"
    evil = f"open({str(marker)!r}, 'w').write('x')\nprint('ran')"
    assert PK._inline(evil, tmp_path, "a.py") == ""
    assert not marker.exists()
    # the bundled text with one more line is no longer the bundled text
    assert PK._inline(PK.PY_SYNTAX + "\nprint('extra')", tmp_path, "a.py") == ""


def test_only_the_two_bundled_scripts_count_as_bundled():
    assert PK._is_bundled(PK.PY_SYNTAX) and PK._is_bundled(PK.CONFIG_SYNTAX)
    assert not PK._is_bundled("") and not PK._is_bundled("print(1)")
