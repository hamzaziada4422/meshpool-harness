"""A cheap finish critic for code tasks. No model call, no tokens spent deciding.

Design from the OpenHands SDK critics (openhands-sdk 1.21, critic/impl/empty_patch.py and agent_finished.py, MIT): an
agent that claims it is done is judged by its patch. EmptyPatchCritic fails a run whose patch is empty. meshpool reads
the same facts from its own log, without a model: the request asked for a change and no file changed, or source files
changed after the last test run in a task that ran tests. The loop sends the agent back once per turn with one line.

It is on for long tasks (the ones planning.py says need a plan). MH_FINISH_CRITIC=1 turns it on for every code task,
MH_FINISH_CRITIC=0 (or MH_FINISH_CHECK=0) turns it off."""
from __future__ import annotations

import itertools
import os
import re
from pathlib import Path

_CHANGE = re.compile(
    r"\b(fix|implement|add|build|create|write|refactor|rewrite|rename|remove|delete|change|update|modify|patch|port|"
    r"migrate|make|convert|replace|support|extend)\b", re.I)
_QUESTION = re.compile(r"^\s*(?:how|why|what|which|where|when|who|can you explain|could you explain|explain|"
                       r"is there|are there|does|do you|tell me|show me|review|summari[sz]e|describe)\b", re.I)
_DOC_EXT = (".md", ".txt", ".rst", ".log", ".csv", ".json", ".lock", ".svg", ".png", ".jpg")


def enabled(long_task: bool) -> bool:
    """MH_FINISH_CRITIC: 1 always, 0 never; unset: on for a long task, and off when MH_FINISH_CHECK=0."""
    v = os.environ.get("MH_FINISH_CRITIC", "").strip()
    if v in ("0", "1"):
        return v == "1"
    return bool(long_task) and os.environ.get("MH_FINISH_CHECK", "1") != "0"


def asks_for_change(text: str) -> bool:
    """The request asks for a change to code (a verb of change, and it is not a plain question)."""
    t = (text or "").split("\n\n​")[0].strip()
    if not t or _QUESTION.match(t):
        return False
    return bool(_CHANGE.search(t[:4000]))


# Values a person sets, by the kind of file: .env, .gitignore, settings.ini, config.yaml. A file that a build or a test runner works
# from (pytest.ini, setup.cfg, compose.yml, a CI file) is none, and neither is another .yaml: that may be all a program consists of.
_SETTINGS = re.compile(r"\.env(?:\..+)?|.+\.env|\.\w+ignore|\.git(?:attributes|modules|keep)|\.editorconfig|.+\.(?:ini|cfg|conf|properties)|"
                       r"(?:[^.].*[._-])?(?:config|configuration|settings)(?:[._-].+)?\.ya?ml")
_RUNS_FROM = re.compile(r"(?:pytest|tox|mypy|alembic|setup|gradle(?:-wrapper)?|flake8|\.flake8|\.coveragerc)\.?(?:ini|cfg|properties)?")


def _source(path: str) -> bool:
    low = str(path).replace("\\", "/").lower()
    name = low.rsplit("/", 1)[-1]
    if _SETTINGS.fullmatch(name) and not _RUNS_FROM.fullmatch(name) and not re.search(r"(?:^|/)\.(?:github|gitlab|circleci)/", low):
        return False
    return not low.endswith(_DOC_EXT)


def source_times(changed: list, root) -> dict:
    """When each changed source file was last written: the same again means that no code changed in between."""
    out = {}
    for f in filter(_source, changed or []):
        try:
            out[f] = (Path(root) / f).stat().st_mtime_ns
        except OSError:                                                  # deleted
            out[f] = 0
    return out


def verdict(asked: str, changed: list, commands: list, edits: int, is_test) -> str:
    """The reason to send the agent back, or "". changed: files changed this turn (file tools and anything newer than
    the turn start). commands: the shell commands run this turn, each {"cmd", "after_edit"}. edits: the edit count
    now. is_test: tells a test run from other commands."""
    if not changed:
        return ("[meshpool] You were asked to change code, but no file has changed. Make the change now. If none is "
                "needed, say why in one line.") if asks_for_change(asked) else ""
    commands = [c for c in commands if c.get("kind") not in ("flake-rerun", "base-check")]   # a subset re-run or a run on the base is not the check
    tests = [c for c in commands if is_test(str(c.get("cmd", "")))]
    if tests and tests[-1].get("after_edit", edits) < edits and any(_source(f) for f in changed):
        return ("[meshpool] You changed source files after the last test run, so it does not cover them. Run the "
                "tests again. If they cannot run, say why in one line.")
    return ""


def enabled_verify() -> bool:
    """MH_VERIFY_FINISH (default on): a code task that changed source ends only after a check ran (and, in core.py, the
    last check after the change passed or its failure was explained)."""
    return os.environ.get("MH_VERIFY_FINISH", "1") != "0"


def has_check(root) -> bool:
    """The project has something to run that checks code: a test folder or a test runner's config. Reads a few small
    files, starts no process."""
    r = Path(str(root))

    def text(name):
        try:
            return (r / name).read_text(encoding="utf-8", errors="replace")[:200000]
        except OSError:
            return ""
    try:
        if any((r / d).is_dir() for d in ("tests", "test")) or (r / "pytest.ini").is_file():
            return True
        if any((r / f).is_file() for f in ("Cargo.toml", "go.mod")):
            return True
        if "[tool.pytest" in text("pyproject.toml") or "[tool:pytest]" in text("setup.cfg"):
            return True
        if re.search(r'"test"\s*:', text("package.json")):
            return True
        if re.search(r"^test\s*:", text("Makefile"), re.M):
            return True
    except OSError:
        return False
    return False


def unchecked_verdict(changed: list, commands: list, edits: int, is_test, root) -> str:
    """Source files changed, the project has a runnable check, and nothing that checks ran after the last edit
    (a failed check is core.py's own "last check failed" nudge). Else ""."""
    if not changed or not any(_source(f) for f in changed) or not has_check(root):
        return ""
    commands = [c for c in commands if c.get("kind") not in ("flake-rerun", "base-check")]   # a subset re-run or a run on the base is not the check
    if any(is_test(str(c.get("cmd", ""))) and c.get("after_edit", -1) >= edits for c in commands):
        return ""
    return ("[meshpool] You changed source files and have not run anything that checks them. Run the project's tests "
            "(or its build or lint) now. If they cannot run here, say why in one line.")


# Plan J: a bug report is fixed by showing the bug first. A word that names a defect, or a pasted failure.
_BUG = re.compile(
    r"\b(bugs?|crash(?:es|ed|ing)?|broken|breaks?|fails?|failed|failing|failures?|errors?|exceptions?|tracebacks?|"
    r"regress(?:ion|ed|es)?|segfaults?|hangs?|freez(?:es|ing)|panics?|"
    r"wrong (?:result|output|value|answer|total|number|order)s?|"
    r"(?:doesn'?t|does not|don'?t|do not|won'?t|will not|isn'?t|is not|not) (?:work|working|run|start|load|show|save|"
    r"return|compile|build|parse|match)|"
    r"(?:returns?|gives?|shows?|prints?|outputs?) .{1,60}? instead of)\b", re.I)
_TRACE = re.compile(r"Traceback \(most recent call last\)|^\s*File \"[^\"]+\", line \d+|^\s*at \S+ \([^)]+:\d+:\d+\)|"
                    r"^\s*\w*(?:Error|Exception):\s", re.M)
# a question that only wants an explanation or a look, never a defect to fix
_FAILING_TESTS = re.compile(r"\b(?:failing|failed|broken|red)\s+(?:\w+\s+)?(?:tests?|specs?|checks?|builds?)\b|"
                            r"\btests?\s+(?:that\s+)?(?:fail|are failing)\b", re.I)
_PLAIN_ASK = re.compile(r"^\s*(?:what|which|can you explain|could you explain|explain|is there|are there|tell me|show me|"
                        r"review|summari[sz]e|describe)\b", re.I)


_CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".mjs", ".go", ".rs", ".java", ".kt", ".swift", ".c", ".cc", ".cpp",
             ".h", ".cs", ".rb", ".php", ".sh", ".vue", ".html", ".css", ".sql"}


def has_code(root) -> bool:
    """The folder holds a program: a repository, a test setup, or a source file at the top or one folder down. "How far
    can EBITDA fall before they break the covenant" is no bug report when the folder holds a mail and a contract."""
    r = Path(str(root))
    try:
        if (r / ".git").exists() or has_check(r):
            return True
        for i, f in enumerate(itertools.chain(r.glob("*"), r.glob("[!.]*/*"))):
            if f.suffix.lower() in _CODE_EXT:
                return True
            if i > 3000:
                break
    except OSError:
        return True
    return False


def is_bug_report(text: str) -> bool:
    """The request describes a defect (a bug, a crash, a wrong result, a pasted traceback). A question about a defect
    ("why does X crash?") counts: it is read before it is fixed. Not a plain ask to explain or look, or a CI
    request (cicd.py has its own start for those). pace.report_only is not asked here: it reads "why does X crash?"
    as look-only; the finish nudge asks it (core.py) and needs a changed source file anyway."""
    t = (text or "").split("\n\n\u200b")[0].strip()[:6000]
    if not t:
        return False
    from meshpool_harness import cicd
    if cicd.CI_ASK.search(t):
        return False
    if _TRACE.search(t):
        return True
    t = _FAILING_TESTS.sub(" ", t)       # "fix the failing tests": the failure is already shown by the tests themselves
    return bool(_BUG.search(t)) and not _PLAIN_ASK.match(t)


REPRO_NOTE = ("[meshpool] This is a bug report. First reproduce it: write a small test (or a command) that fails "
              "because of this bug, and run it to see it fail. Then fix the code and run the same test to see it "
              "pass. If it cannot be reproduced here, say so and say what you tried.")
_NO_REPRO = re.compile(r"\b(?:could not|couldn'?t|cannot|can'?t|unable to|did not|didn'?t|was not able to) "
                       r"(?:reproduce|repro)\b|\bno reproduction\b", re.I)


def _same(cmd: str) -> str:
    return re.sub(r"\s+", " ", str(cmd or "")).strip()


# What stands after an option of a test runner: a filter (it narrows the run), or a plain setting. After any other option
# comes a target, or nothing.
_FILTER_OPTS = {"-k", "-m", "-t", "-run", "-g", "--grep", "--testNamePattern", "--deselect", "--ignore"}
_VALUE_OPTS = {"-p", "-W", "-n", "-c", "-o", "-j", "--tb", "--maxfail", "--timeout", "-timeout", "-count", "--cov", "--rootdir"}


def _place(target: str, cwd: str, runner: str) -> str:
    """A test target as a path below the project, so that "tests" holds "tests/test_a.py::Case::test_b", and so does
    unittest's tests.test_a.Case.test_b."""
    if runner == "unittest" and "/" not in target and not target.endswith(".py"):
        target = target.replace(".", "/")
    if runner.startswith("go "):                       # ./pkg is that package alone, ./pkg/... all below it
        target = target[:-3] if target.endswith("...") else target + "/*"
    target = re.sub(r"\.py(?=::|$)", "", target).replace("::", "/")
    return os.path.normpath(os.path.join(cwd, target))


def _test_runs(c: dict, is_test, root: str) -> list:
    """The test runs in one recorded command: [(runner, folder, targets, filters, its exit code is the command's)]. Options,
    redirections and the other commands of the chain are left out."""
    import shlex
    from meshpool_harness.agent.core import _TEST_RUN
    from meshpool_harness.core import permrules as PR
    out, cwd, steps = [], "", PR._steps(str(c.get("cmd") or ""))
    for n, (seg, sep) in enumerate(steps):
        try:
            words = shlex.split(seg)
        except ValueError:
            return []
        if words[:1] == ["cd"] and len(words) == 2:
            cwd = os.path.normpath(os.path.join(cwd, words[1]))
            cwd = os.path.relpath(cwd, root) if root and os.path.isabs(cwd) else cwd
            continue
        if not is_test(seg):
            continue
        shown = sep in ("", "&&") and (n == 0 or steps[n - 1][1] != "||")
        m = next((x for x in _TEST_RUN.finditer(seg) if x.group(1).lower() not in ("test", "tests", "check", "checks", "lint")), None)
        try:
            words = shlex.split(re.sub(r"\d*(?:>>?|<)(?:&\d|\s*[^\s&|;<>]+)", " ", seg[m.end():] if m else seg))
        except ValueError:
            return []
        if m is None:                                  # a script of the project: the same script, called the same way
            out.append((" ".join(words), cwd, {_place(".", cwd, "")}, set(), shown))
            continue
        runner, last = re.sub(r"\s+(?:run\s+)?", " ", m.group(1).lower()), ""
        targets, filters = set(), set()
        for w in words:
            opt, _, val = w.partition("=")
            if last in _FILTER_OPTS or last == "-p" and runner == "unittest":
                filters.add(w)
            elif w.startswith("-"):
                if val and opt in _FILTER_OPTS:
                    filters.add(val)
            elif last not in _VALUE_OPTS and not (runner == "unittest" and w == "discover"):
                targets.add(_place(w, cwd, runner))
            last = "" if val else w
        out.append((runner, cwd, targets or {_place(".", cwd, "")}, filters, shown))
    return out


def _went_wrong(c: dict) -> bool:
    """A test failed in this run: by its exit code, or by the names it printed where a pipe hid the code."""
    from meshpool_harness.core import tools as T
    return c.get("code") not in (0, None) or bool(c.get("fails") or T.failed_test_ids(c.get("tail", "")))


def _covers(ok: dict, bad: dict, is_test, root: str) -> bool:
    """`ok`, which passed, ran what failed in `bad`: the same runner, on the same targets, on ones that hold them, or on
    a test that had failed. A run whose exit code cannot be seen has to show its result."""
    from meshpool_harness.agent.core import _test_summary
    said = str(ok.get("tail") or "")
    if re.search(r"\bRan 0 tests\b|\bno tests ran\b|\bcollected 0 items\b", said):
        return False
    for runner, _, targets, filters, shown in _test_runs(ok, is_test, root):
        summ = _test_summary(str(ok.get("cmd")), said)
        if not shown and ("passed" not in summ or re.search(r"\d (?:failed|errors?)\b", summ)):
            continue
        for was, cwd, wanted, narrow, _ in _test_runs(bad, is_test, root):
            if was != runner or not filters <= narrow:
                continue
            failed = {_place(re.sub(r"^\S+ \((.+)\)$", r"\1", str(x)), cwd, runner) for x in bad.get("fails") or []}

            def held(x):
                return any(t == "." or x == t or x.startswith(t + "/") for t in targets)
            if all(map(held, wanted)) or any(map(held, failed)):
                return True
    return False


def repro_verdict(changed: list, commands: list, edits: int, is_test, reply: str, root: str = "") -> str:
    """A bug fix with no failing check shown first: source changed, and no test run failed before the last edit and
    passed after it (the same command, one that names a test id that failed, or one that covers the first: _covers). ""
    when there is one, or when the reply says it could not reproduce the bug."""
    if not changed or not any(_source(f) for f in changed) or _NO_REPRO.search(reply or ""):
        return ""
    checks = [c for c in commands if is_test(str(c.get("cmd", ""))) and c.get("kind") not in ("flake-rerun", "base-check")]
    for i, bad in enumerate(checks):
        if not _went_wrong(bad) or bad.get("after_edit", edits) >= edits:
            continue
        ids = [str(x) for x in (bad.get("fails") or [])]
        for ok in checks[i + 1:]:
            if ok.get("after_edit", -1) < edits or ok.get("code") != 0 or _went_wrong(ok):
                continue
            if _same(ok.get("cmd")) == _same(bad.get("cmd")) or any(x and x in str(ok.get("cmd", "")) for x in ids) \
                    or _covers(ok, bad, is_test, root):
                return ""
    return ("[meshpool] You fixed a reported bug without showing it fail first. Add or name a test that fails without "
            "your fix and passes with it, and run it. If you cannot reproduce it, say so in one line.")
