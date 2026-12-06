"""Only meshpool_harness/office_runtime starts LibreOffice. A new place that runs soffice on its own brings back what the
Dec 2026 office audit measured (docs/dev/office-audit-dec-2026.md): one job opening LibreOffice 10 to 20 times, a fresh
profile each time, values left stale on a Mac, LibreOffices piling up until the machine runs out of memory.

What counts as starting LibreOffice, outside the owner:
- a call of the runtime's process helpers (run_soffice, _run_once) or of a module's own _run_soffice / _run_tree;
- a subprocess call (run, Popen, call, check_output, check_call, os.system...) whose text names soffice, libreoffice
  or --convert-to;
- a command list with "--convert-to" in it.

PENDING lists the places that still do it at the start of the migration (phase 1). Each is moved to
office_runtime.convert / render_pdf / recalc in phase 2 and taken off the list; the test fails if a listed place no
longer does it (take it off) and when anything not listed does. The list is empty now (phase 3). INDEPENDENT names
the one place outside the app that keeps its own LibreOffice, and why.
"""
import ast
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
REPO = APP.parent
OWNER = ("app/meshpool_harness/office_runtime/",)
ROOTS = (APP / "meshpool_harness", APP / "engines", REPO / "testkit")
LAUNCH_FUNCS = {"run_soffice", "_run_once", "_run_tree", "_run_soffice"}
SUB = {"run", "Popen", "call", "check_output", "check_call", "system", "spawnv", "spawnl", "spawnlp", "spawnvp",
       "execv", "execvp", "execl", "execlp", "create_subprocess_exec", "create_subprocess_shell"}
WORD = re.compile(r"soffice|libreoffice|--convert-to", re.I)

PENDING: set = set()

# Outside the app on purpose. The independent grader checks the app's files with its own LibreOffice run and profile,
# so a bug in office_runtime (a profile that lost its recalc setting, a stale cache entry) cannot pass its own output.
# It runs only in the test kits, never inside the app.
INDEPENDENT = {
    "testkit/gradekit.py",
}


def launches() -> dict:
    found: dict = {}
    for root in ROOTS:
        if not root.is_dir():
            continue
        for f in sorted(root.rglob("*.py")):
            rel = f.relative_to(REPO).as_posix()
            if rel.startswith(OWNER) or "/__pycache__/" in rel:
                continue
            src = f.read_text(encoding="utf-8", errors="replace")
            if not WORD.search(src) and not any(k in src for k in LAUNCH_FUNCS):
                continue
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                hit = ""
                if isinstance(node, ast.Call):
                    fn = node.func
                    name = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else ""
                    if name in LAUNCH_FUNCS:
                        hit = f"calls {name}"
                    elif name in SUB and WORD.search(ast.get_source_segment(src, node) or ""):
                        hit = f"runs LibreOffice with {name}"
                elif isinstance(node, ast.List) and any(isinstance(e, ast.Constant) and e.value == "--convert-to"
                                                        for e in node.elts):
                    hit = "builds a --convert-to command"
                if hit:
                    found.setdefault(rel, []).append(f"line {node.lineno}: {hit}")
    return found


def test_only_the_office_runtime_starts_libreoffice():
    found = launches()
    new = {k: v for k, v in found.items() if k not in PENDING | INDEPENDENT}
    assert not new, ("these start LibreOffice outside meshpool_harness/office_runtime; use office_runtime.convert, "
                     f"render_pdf or recalc: {new}")


def test_the_pending_list_only_holds_places_that_still_need_moving():
    gone = sorted((PENDING | INDEPENDENT) - set(launches()))
    assert not gone, f"no longer start LibreOffice: take them off PENDING / INDEPENDENT in this test: {gone}"


def test_the_migration_is_finished():
    assert not PENDING, f"still to move to office_runtime: {sorted(PENDING)}"


def test_the_guard_sees_the_ways_a_launch_is_written(tmp_path, monkeypatch):
    pkg = tmp_path / "app" / "engines"
    pkg.mkdir(parents=True)
    (pkg / "a.py").write_text('import subprocess\nsubprocess.run(["soffice", "--headless", "x"])\n')
    (pkg / "b.py").write_text('cmd = [exe, "--convert-to", "pdf", src]\n')
    (pkg / "c.py").write_text('from x import lo_run\nlo_run.run_soffice(cmd, 30)\n')
    (pkg / "d.py").write_text('import os\nos.system("libreoffice --cat a.docx")\n')
    (pkg / "fine.py").write_text('KEYS = {"--convert-to", "--outdir"}\nDOC = "soffice --convert-to is not used"\n')
    global ROOTS, REPO
    old = ROOTS, REPO
    ROOTS, REPO = (pkg,), tmp_path
    try:
        found = launches()
    finally:
        ROOTS, REPO = old
    assert set(found) == {"app/engines/a.py", "app/engines/b.py", "app/engines/c.py", "app/engines/d.py"}


# ---------------------------------------------------------------- agent-facing text points to convert_document
SHELL_SOFFICE = re.compile(r"\b(?:soffice|libreoffice)(?:\.exe)?\s+-{1,2}(?:headless|convert-to|cat)\b|"
                           r"LibreOffice headless", re.I)


def _agent_text():
    """Prompts, tool descriptions and tool results (string constants outside docstrings) and the skills the agents
    read."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_rescore3_behaviour import _strings_sent_to_the_model
    for p, s in _strings_sent_to_the_model():
        rel = p.relative_to(REPO).as_posix()
        if rel.startswith(OWNER) or rel.endswith("soffice_cli.py"):
            continue                       # the runtime and the agents' soffice describe their own command line
        yield rel, s
    for md in sorted((APP / "defaults").rglob("*.md")):
        yield md.relative_to(REPO).as_posix(), md.read_text(encoding="utf-8", errors="replace")


def test_agent_facing_text_never_sends_the_agent_to_soffice_in_a_shell():
    bad = [(rel, SHELL_SOFFICE.search(s).group(0)) for rel, s in _agent_text() if SHELL_SOFFICE.search(s)]
    assert not bad, f"point agents to the convert_document tool instead: {bad}"


def test_an_unedited_convert_files_skill_that_named_soffice_is_replaced_on_update():
    """The installed skills are copies: one the user never edited, holding the text that sent the agent to `soffice
    --convert-to`, is refreshed to the shipped one (skills.REFRESHED_DEFAULTS)."""
    import hashlib
    from meshpool_harness import skills as SK
    shipped = (APP / "defaults" / "skills" / "convert-files" / "SKILL.md").read_bytes()
    old = SK.REFRESHED_DEFAULTS["convert-files"]
    assert "ba7330fc12e26f273fc704f4be16a1e6acaf182212de2819f9652514549310c2" in old
    assert hashlib.sha256(shipped).hexdigest() not in old


def test_an_old_binary_office_file_is_sent_to_convert_document(tmp_path):
    from meshpool_harness import docread
    f = tmp_path / "old.ppt"
    f.write_bytes(b"\xd0\xcf\x11\xe0" + b"\0" * 600)
    out = docread.extract(f)
    assert "convert_document" in out and '"pptx"' in out and "soffice" not in out
