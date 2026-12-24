"""Text on a Windows computer whose code page is not UTF-8. Simulated: no Windows here.

A program's output read as text without errors= stops the caller there: Windows' own tools (tasklist, certutil,
powershell) print in the old code page, and in the app Python reads as strict UTF-8 (PYTHONUTF8=1), so the first
Arabic letter raised UnicodeDecodeError in the reader thread and subprocess.run failed with an IndexError."""
import ast
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "meshpool_harness"


def _calls():
    for f in sorted(APP.rglob("*.py")):
        if "vendor" in f.parts:
            continue
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call):
                name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
                yield f"{f.relative_to(APP)}:{n.lineno}", name, n, {k.arg: k.value for k in n.keywords}


def test_every_program_output_read_as_text_names_its_encoding_and_survives_other_bytes():
    bad = [at for at, name, _n, k in _calls() if name in ("run", "Popen", "check_output") and None not in k
           and any(isinstance(k.get(x), ast.Constant) and k[x].value is True for x in ("text", "universal_newlines"))
           and not ("encoding" in k and "errors" in k)]
    assert bad == []


def test_every_text_file_is_opened_with_an_encoding():
    bad = []
    for at, name, n, k in _calls():
        if "encoding" in k or None in k:
            continue
        mode = n.args[1].value if len(n.args) > 1 and isinstance(n.args[1], ast.Constant) else "r" if len(n.args) == 1 else "b"
        if name == "read_text" and not n.args or name == "write_text" and len(n.args) == 1 or \
                isinstance(n.func, ast.Name) and name == "open" and "b" not in str(k["mode"].value if "mode" in k else mode):
            bad.append(at)
    assert bad == []


def test_a_running_sign_in_is_seen_when_tasklist_answers_in_the_old_code_page(monkeypatch):
    """Simulated: a fake tasklist that prints Arabic in code page 720, read by the real subprocess module."""
    from meshpool_harness import harnesses as H
    real = subprocess.run
    row = "'codex.exe  4321 خدمات  12 ك.ب'.encode('cp720')"

    def run(cmd, **kw):
        kw.pop("creationflags", None)
        return real([sys.executable, "-c", f"import sys; sys.stdout.buffer.write({row})"], **kw)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(H.os, "name", "nt")
    try:
        assert H._pid_alive(4321) is True
    finally:
        monkeypatch.undo()


def test_the_folder_picker_asks_powershell_for_utf8(monkeypatch):
    src = (APP / "ui" / "desktop.py").read_text(encoding="utf-8")
    at = src.index("FolderBrowserDialog")
    assert "[Console]::OutputEncoding=[Text.Encoding]::UTF8" in src[at - 300:at]
