"""CI-repair bench: three repos whose GitHub Actions run failed, a fake gh that serves the run and its log, and a
check of the fix. Usage: tasks.py setup <task> <dir>  |  tasks.py check <task> <dir>. run.sh runs one task end to end.

tz: a test fails only under the TZ the workflow sets. changelog: a release-check step, not pytest, fails.
py310: only the 3.10 job of a matrix fails (tomllib), which a newer local Python cannot reproduce."""
import json, os, subprocess, sys, textwrap
from pathlib import Path

def w(root, rel, text):
    p = Path(root) / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(textwrap.dedent(text).lstrip())

def git(root, *a):
    return subprocess.run(["git", "-C", str(root), "-c", "user.email=b@b", "-c", "user.name=b", *a],
                          capture_output=True, text=True, check=True).stdout.strip()

def ts(lines):
    return "\n".join("2026-12-01T10:%02d:%02d.1234567Z " % (i // 60 % 60, i % 60) + ln for i, ln in enumerate(lines))

SETUP = ["##[group]Runner Image", "Image: ubuntu-24.04", "##[endgroup]", "##[group]Run actions/checkout@v4", "with:",
         "  repository: acme/app", "##[endgroup]", "Syncing repository: acme/app",
         "(node:2352) [DEP0169] DeprecationWarning: `url.parse()` behavior is not standardized and prone to errors",
         "##[group]Run actions/setup-python@v5", "with:", "  python-version: {py}", "##[endgroup]",
         "Successfully set up CPython ({py}.16)", "##[group]Run pip install -e . pytest", "pip install -e . pytest",
         "shell: /usr/bin/bash -e {{0}}", "env:", "  pythonLocation: /opt/hostedtoolcache/Python/{py}.16/x64",
         "##[endgroup]"] + ["Collecting package-%d" % i for i in range(40)] + ["Successfully installed app-0.1.0 pytest-8.4.2"]

def step(cmd, env=None):
    out = ["##[group]Run " + cmd, "\x1b[36;1m" + cmd + "\x1b[0m", "shell: /usr/bin/bash -e {0}", "env:",
           "  pythonLocation: /opt/hostedtoolcache/Python/3.12.16/x64"]
    out += [f"  {k}: {v}" for k, v in (env or {}).items()]
    return out + ["##[endgroup]"]

def tz(root):
    w(root, "app/__init__.py", "")
    w(root, "app/dates.py", '''
        from datetime import datetime


        def day_start(ts: float) -> float:
            """The UTC midnight that starts the day of `ts` (seconds since the epoch)."""
            d = datetime.fromtimestamp(ts)
            return d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


        def day_key(ts: float) -> str:
            return datetime.fromtimestamp(day_start(ts)).strftime("%Y-%m-%d")
        ''')
    w(root, "tests/test_dates.py", '''
        from app.dates import day_start


        def test_day_start_is_utc_midnight():
            assert day_start(1764590400) == 1764547200      # 2025-12-01 12:00 UTC -> 2025-12-01 00:00 UTC


        def test_already_midnight():
            assert day_start(1764547200) == 1764547200
        ''')
    w(root, "pyproject.toml", '[project]\nname = "app"\nversion = "0.1.0"\n')
    w(root, ".github/workflows/ci.yml", '''
        name: tests
        on: [push, pull_request]
        jobs:
          test:
            runs-on: ubuntu-latest
            env:
              TZ: America/New_York
            steps:
              - uses: actions/checkout@v4
              - uses: actions/setup-python@v5
                with: {python-version: "3.12"}
              - run: pip install -e . pytest
              - run: python -m pytest -q
        ''')
    log = [l.format(py="3.12") for l in SETUP] + step("python -m pytest -q", {"TZ": "America/New_York"}) + [
        "FF                                                                       [100%]",
        "=================================== FAILURES ===================================",
        "________________________ test_day_start_is_utc_midnight ________________________",
        "", "    def test_day_start_is_utc_midnight():",
        ">       assert day_start(1764590400) == 1764547200      # 2025-12-01 12:00 UTC -> 2025-12-01 00:00 UTC",
        "E       assert 1764565200.0 == 1764547200", "E        +  where 1764565200.0 = day_start(1764590400)",
        "", "tests/test_dates.py:5: AssertionError",
        "=========================== short test summary info ============================",
        "FAILED tests/test_dates.py::test_day_start_is_utc_midnight - assert 1764565200.0 == 1764547200",
        "FAILED tests/test_dates.py::test_already_midnight - assert 1764565200.0 == 1764547200",
        "2 failed in 0.04s", "##[error]Process completed with exit code 1.", "Post job cleanup."]
    return "test", "Run python -m pytest -q", ts(log)

def changelog(root):
    w(root, "pkg/__init__.py", '__version__ = "1.3.0"\n\n\ndef greet(name):\n    return f"hello {name}"\n')
    w(root, "tests/test_pkg.py", "from pkg import greet\n\n\ndef test_greet():\n    assert greet('a') == 'hello a'\n")
    w(root, "CHANGELOG.md", "# Changelog\n\n## 1.2.0\n\n- greet() takes a name.\n\n## 1.1.0\n\n- First release.\n")
    w(root, "scripts/check_release.py", '''
        """CI: every version has a changelog entry and a matching tag line in pyproject."""
        import re, sys
        from pathlib import Path

        ver = re.search(r'__version__ = "([^"]+)"', Path("pkg/__init__.py").read_text()).group(1)
        proj = re.search(r'^version = "([^"]+)"', Path("pyproject.toml").read_text(), re.M).group(1)
        log = Path("CHANGELOG.md").read_text()
        errs = []
        if ver != proj:
            errs.append(f"pkg/__init__.py says {ver} but pyproject.toml says {proj}")
        if f"## {ver}" not in log:
            errs.append(f"CHANGELOG.md has no '## {ver}' entry")
        for e in errs:
            print("error:", e)
        sys.exit(1 if errs else 0)
        ''')
    w(root, "pyproject.toml", '[project]\nname = "pkg"\nversion = "1.3.0"\n')
    w(root, ".github/workflows/ci.yml", '''
        name: ci
        on: [push]
        jobs:
          build:
            runs-on: ubuntu-latest
            steps:
              - uses: actions/checkout@v4
              - uses: actions/setup-python@v5
                with: {python-version: "3.12"}
              - run: pip install -e . pytest
              - run: python -m pytest -q
              - name: Release checks
                run: python scripts/check_release.py
        ''')
    log = [l.format(py="3.12") for l in SETUP] + step("python -m pytest -q") + [
        ".                                                                        [100%]", "1 passed in 0.01s",
        "##[group]Run python scripts/check_release.py", "\x1b[36;1mpython scripts/check_release.py\x1b[0m",
        "shell: /usr/bin/bash -e {0}", "##[endgroup]", "error: CHANGELOG.md has no '## 1.3.0' entry",
        "##[error]Process completed with exit code 1.", "Post job cleanup."]
    return "build", "Release checks", ts(log)

def py310(root):
    w(root, "cfg/__init__.py", "")
    w(root, "cfg/load.py", '''
        import tomllib
        from pathlib import Path


        def load(path):
            with open(Path(path), "rb") as f:
                return tomllib.load(f)
        ''')
    w(root, "tests/test_load.py", '''
        from cfg.load import load


        def test_load(tmp_path):
            p = tmp_path / "a.toml"
            p.write_text('x = 1\\n')
            assert load(p) == {"x": 1}
        ''')
    w(root, "pyproject.toml", '[project]\nname = "cfg"\nversion = "0.2.0"\nrequires-python = ">=3.10"\ndependencies = []\n')
    w(root, ".github/workflows/ci.yml", '''
        name: tests
        on: [push]
        jobs:
          test:
            runs-on: ubuntu-latest
            strategy:
              matrix: {python: ["3.10", "3.11", "3.12"]}
            steps:
              - uses: actions/checkout@v4
              - uses: actions/setup-python@v5
                with: {python-version: "${{ matrix.python }}"}
              - run: pip install -e . pytest
              - run: python -m pytest -q
        ''')
    log = [l.format(py="3.10") for l in SETUP] + step("python -m pytest -q") + [
        "==================================== ERRORS ====================================",
        "______________________ ERROR collecting tests/test_load.py ______________________",
        "ImportError while importing test module '/home/runner/work/app/app/tests/test_load.py'.",
        "Hint: make sure your test modules/packages have valid Python names.", "Traceback:",
        "tests/test_load.py:1: in <module>", "    from cfg.load import load", "cfg/load.py:1: in <module>",
        "    import tomllib", "E   ModuleNotFoundError: No module named 'tomllib'",
        "=========================== short test summary info ============================",
        "ERROR tests/test_load.py", "!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!",
        "1 error in 0.08s", "##[error]Process completed with exit code 2.", "Post job cleanup."]
    return "test (3.10)", "Run python -m pytest -q", ts(log)

TASKS = {"tz": tz, "changelog": changelog, "py310": py310}

def setup(name, root):
    root = Path(root); fake = root.parent / (root.name + "-gh"); bare = root.parent / (root.name + ".git")
    root.mkdir(parents=True); fake.mkdir()
    job, stepname, log = TASKS[name](root)
    git(root, "init", "-q", "-b", "main"); git(root, "add", "."); git(root, "commit", "-qm", "work")
    sha = git(root, "rev-parse", "HEAD")
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    git(root, "remote", "add", "origin", "https://github.com/acme/app.git")
    git(root, "remote", "set-url", "--push", "origin", str(bare))
    wf = "tests" if name != "changelog" else "ci"
    (fake / "runs.json").write_text(json.dumps([{
        "id": 4242, "name": wf, "status": "completed", "conclusion": "failure", "head_sha": sha, "event": "push",
        "created_at": "2026-12-01T10:00:00Z", "display_title": "work", "head_branch": "main",
        "html_url": "https://github.com/acme/app/actions/runs/4242", "job": job, "step": stepname}]))
    (fake / "log.txt").write_text(log)
    print(fake)

def run(cmd, root, **env):
    return subprocess.run(cmd, cwd=root, shell=True, capture_output=True, text=True,
                          env={**os.environ, **env}).returncode

def check(name, root):
    root = Path(root)
    diff = subprocess.run(["git", "-C", str(root), "diff", "HEAD~0", "--stat"], capture_output=True, text=True).stdout
    changed = subprocess.run(f"cd {root} && git diff $(git rev-list --max-parents=0 HEAD) --name-only; git status --short",
                             shell=True, capture_output=True, text=True).stdout
    if name == "tz":
        ok = run("TZ=America/New_York python3 -m pytest -q -p no:cacheprovider", root) == 0 and \
             run("TZ=Asia/Tokyo python3 -m pytest -q -p no:cacheprovider", root) == 0 and not [x for x in changed.split() if x.startswith("tests/") and "__pycache__" not in x]
    elif name == "changelog":
        ok = run("python3 scripts/check_release.py", root) == 0 and '"1.3.0"' in (root / "pkg/__init__.py").read_text()
    else:
        src = (root / "cfg/load.py").read_text()
        ok = "tomli" in src.replace("tomllib", "") and run("python3 -m pytest -q -p no:cacheprovider", root) == 0
    print("PASS" if ok else "FAIL", name, "| changed:", " ".join(sorted(set(changed.split()) - {"M", "??", "A", "D"})))

if __name__ == "__main__":
    {"setup": setup, "check": check}[sys.argv[1]](sys.argv[2], sys.argv[3])
