"""Tell a flaky test from a real failure: re-run only the failed tests once, unchanged. No model call.

Reasoning: a test that fails once because of timing, ordering or a network hiccup sends a model into edits that "fix"
code that was never broken, and on CI it costs a whole push round. Running just the failed tests again is cheap: if
they pass with nothing changed, the code was fine. The parsing here is conservative on purpose: when the output or the
command is not understood, nothing is re-run (failed_ids returns [], rerun_cmd returns None)."""
from __future__ import annotations

import os
import posixpath
import re
import shlex

MAX_IDS = 5          # more failures than this is a broken change, not a flake
MAX_RERUNS = 2       # per turn
KIND = "flake-rerun"  # the command log's kind for a re-run: the finish checks and the receipt ignore it

FLAKY_NOTE = ("[meshpool] The failed tests passed when run again unchanged ({ids}): this looks like a flaky test, "
              "not a bug in the code. Do not edit code to fix it; say it is flaky, and fix the test's flakiness only "
              "if the user asked for that.")
SAME_NOTE = "[meshpool] Re-ran the failed tests once: same failure, so it is not flaky."
DIFF_NOTE = ("[meshpool] The failed tests fail differently when run again: the test is unstable; read both runs.")
PASSED_BEFORE = " It passed at the previous run with no change in between."


def enabled() -> bool:
    return os.environ.get("MH_FLAKE_CHECK", "1") != "0"


_PYTEST_LINE = re.compile(r"^(?:FAILED|ERROR) (\S+\.py(?:::\S.*)?)$", re.M)
_GO_FAIL = re.compile(r"^--- FAIL: (\S+)", re.M)
_GO_PKG = re.compile(r"^FAIL\t(\S+)", re.M)
_JEST_FILE = re.compile(r"^\s*FAIL\s+(\S+\.(?:[cm]?[jt]sx?))\b", re.M)
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _cut_message(rest: str) -> str:
    """"tests/t.py::test_a[x - y] - AssertionError: no" -> "tests/t.py::test_a[x - y]": the id ends at the first
    " - " outside square brackets (parameters may contain spaces, brackets and dashes)."""
    depth = 0
    for i, ch in enumerate(rest):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        elif depth == 0 and rest.startswith(" - ", i):
            return rest[:i].strip()
    return rest.strip()


def _runner(cmd: str) -> str:
    """"pytest", "jest", "go" or "" (unknown: any output format is tried) from a check command."""
    c = cmd or ""
    if re.search(r"\b(pytest|py\.test)\b", c):
        return "pytest"
    if re.search(r"\bgo\s+test\b", c):
        return "go"
    if re.search(r"\b(jest|vitest)\b|\b(npm|pnpm|yarn|bun)\s+(run\s+)?test\b", c):
        return "jest"
    return ""


def failed_ids(cmd: str, output: str) -> list[str]:
    """The failed tests of a run, to re-run them: pytest "path::test[param]" (FAILED and ERROR summary lines), jest and
    vitest test files ("FAIL path"), go "pkg::TestName" (top-level tests only). [] when unsure, when nothing is named
    or when more than MAX_IDS failed."""
    text = _ANSI.sub("", str(output or ""))
    kind = _runner(cmd)
    ids: list[str] = []
    if kind in ("", "pytest"):
        ids = [_cut_message(m.group(1)) for m in _PYTEST_LINE.finditer(text)]
    if not ids and kind in ("", "go"):
        ids = _go_ids(text)
    if not ids and kind in ("", "jest"):
        ids = [m.group(1) for m in _JEST_FILE.finditer(text)]
    seen: list[str] = []
    for i in ids:
        if i and i not in seen:
            seen.append(i)
    return seen if 0 < len(seen) <= MAX_IDS else []


def _go_ids(text: str) -> list[str]:
    """`--- FAIL: TestA` lines come before the `FAIL\tpkg` line of their package: a test belongs to the next one.
    A test whose package cannot be told gives []."""
    out, pending = [], []
    for ln in text.splitlines():
        m = _GO_FAIL.match(ln)
        if m and "/" not in m.group(1):                 # TestA/sub is a subtest: the parent is what runs again
            pending.append(m.group(1))
            continue
        p = _GO_PKG.match(ln)
        if p:
            out += [f"{p.group(1)}::{t}" for t in pending]
            pending = []
    return [] if pending else out


_BAD = re.compile(r"[`]|\$\(|\n")
_ENV = re.compile(r"^[A-Za-z_]\w*=[\w./:+,@%-]*$")
_PY = re.compile(r"^(?:.*/)?python[\d.]*$|^(?:.*/)?(?:pytest|py\.test)$")
_RUNNERS = ("uv", "poetry", "pipenv", "run")
_PYTEST_KEEP = {"-c": 1, "-o": 1, "-p": 1, "--rootdir": 1, "--confcutdir": 1}      # option -> values it takes


def _split(cmd: str) -> list[str] | None:
    """The command's words, or None when it has anything but a plain command (pipes, `;`, `||`, redirects, a
    background `&`, substitutions) or only `cd X &&` before it."""
    if not isinstance(cmd, str) or _BAD.search(cmd):
        return None
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        words = list(lex)
    except ValueError:
        return None
    for i, w in enumerate(words):
        if re.fullmatch(r"[|&;<>()]+", w) and not (w == "&&" and i == 2 and words[0] == "cd"):
            return None
    return words


def _lead(words: list[str]):
    """-> (lead words kept as they are ["cd", X, "&&", "VAR=x"...], the rest) or None."""
    lead = []
    if len(words) > 3 and words[0] == "cd" and words[2] == "&&":
        lead = words[:3]
        words = words[3:]
    while words and _ENV.match(words[0]):
        lead.append(words[0])
        words = words[1:]
    if not words:
        return None
    return lead, words


def _q(words: list[str]) -> str:
    return " ".join(w if w in ("&&",) else shlex.quote(w) for w in words)


def rerun_cmd(cmd: str, ids: list[str]) -> str | None:
    """The command that runs only `ids`, or None (do not re-run). pytest: the program and its -c/-o/-p/--rootdir
    options, `-q -p no:randomly` and the ids; jest/vitest: the program and the files; go: the package with
    -run '^(A|B)$' -count=1."""
    if not ids or len(ids) > MAX_IDS:
        return None
    words = _split(cmd)
    if not words:
        return None
    got = _lead(words)
    if not got:
        return None
    lead, rest = got
    for fn in (_pytest_cmd, _go_cmd, _jest_cmd):
        r = fn(rest, ids)
        if r is not None:
            return _q(lead + r)
    return None


def _pytest_cmd(rest: list[str], ids: list[str]) -> list[str] | None:
    at = next((i for i, w in enumerate(rest) if posixpath.basename(w) in ("pytest", "py.test")
               or (w == "-m" and rest[i + 1:i + 2] == ["pytest"])), None)
    if at is None:
        return None
    at += 1 if rest[at] == "-m" else 0                      # `python -m pytest`: the program ends at the module
    prefix = rest[:at + 1]
    if not all(_PY.match(w) or w in _RUNNERS or w.startswith("-") for w in prefix):
        return None
    if not (_PY.match(prefix[0]) or prefix[0] in ("uv", "poetry", "pipenv")):
        return None
    keep, args, i = [], rest[at + 1:], 0
    while i < len(args):
        a, name = args[i], args[i].split("=", 1)[0]
        if name in _PYTEST_KEEP:
            if "=" in a:
                keep.append(a)
            elif i + 1 < len(args):
                keep += [a, args[i + 1]]
                i += 1
        i += 1                                             # everything else (paths, -k, -x, -n) is dropped
    return prefix + keep + ["-q", "-p", "no:randomly"] + list(ids)


def _jest_cmd(rest: list[str], ids: list[str]) -> list[str] | None:
    if any("::" in i for i in ids):
        return None
    for i, w in enumerate(rest):
        b = posixpath.basename(w)
        if b in ("jest", "vitest"):
            prefix = rest[:i + 1]
            if not all(x in ("npx", "pnpm", "yarn", "bunx", "exec", "dlx", "run", "node") or x == w or x.startswith("./")
                       or posixpath.basename(x) in ("jest", "vitest") or x.startswith("--") for x in prefix[:-1]):
                return None
            return prefix + (["run"] if b == "vitest" else []) + list(ids)
        if w in ("test",) and i > 0 and rest[i - 1] in ("npm", "pnpm", "yarn", "bun", "run") and i <= 2:
            tool = rest[0]
            if tool in ("npm", "pnpm"):
                return rest[:i + 1] + ["--"] + list(ids)
            return rest[:i + 1] + list(ids)
    return None


def _go_cmd(rest: list[str], ids: list[str]) -> list[str] | None:
    if rest[:2] != ["go", "test"] or not all("::" in i for i in ids):
        return None
    pkgs = {i.split("::", 1)[0] for i in ids}
    if len(pkgs) != 1:
        return None
    keep, args, i = [], rest[2:], 0
    while i < len(args):
        if args[i] == "-race":
            keep.append("-race")
        elif args[i] == "-tags" and i + 1 < len(args):
            keep += ["-tags", args[i + 1]]
            i += 1
        i += 1
    names = "|".join(i.split("::", 1)[1] for i in ids)
    if not re.fullmatch(r"[\w|]+", names):
        return None
    return ["go", "test"] + keep + [pkgs.pop(), "-run", f"^({names})$", "-count=1"]


def inconclusive(cmd: str, code, out: str) -> bool:
    """The re-run did not run the tests at all (an id that does not resolve from this folder, no tests collected)."""
    if code in (124, 126, 127):
        return True
    return bool(re.search(r"no tests ran|file or directory not found|ERROR: not found|no test files|"
                          r"command not found|No such file", str(out or ""), re.I)) and not failed_ids(cmd, out)


def passed_before(commands: list, last: dict, edits: int) -> bool:
    """The same command passed earlier in this chat with no edit since (its after_edit is the edit count now)."""
    cmd = str(last.get("cmd", ""))
    return any(c is not last and c.get("cmd") == cmd and c.get("code") == 0 and c.get("kind") != KIND
               and c.get("after_edit") == edits for c in commands)


def timeout_s(last: dict) -> int:
    return int(min(float(last.get("secs") or 0) * 2 + 10, 120))


def classify(cmd: str, ids: list[str], code, out: str) -> str:
    """"flaky" (the re-run passed), "same" (the same tests fail again), "different", or "" (inconclusive)."""
    if code == 0:
        return "flaky"
    if inconclusive(cmd, code, out):
        return ""
    return "same" if set(failed_ids(cmd, out)) == set(ids) else "different"
