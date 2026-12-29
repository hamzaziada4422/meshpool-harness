"""The suite gives the same result on every computer: the memory of the computer does not change what a test sees, and
every package a test imports outright is in a requirements file and in each documented way of setting the suite up.

Seen in the audit of 0.0.52: on a computer with 8.5 GB or less two tests of test_browser_bundled_chromium.py failed,
because low-memory mode adds Chromium flags to every hidden launch, and test_crp_fade.py failed after following
CONTRIBUTING.md, because `formulas` was named only inside a workflow file.
"""
import ast
import re
import shlex
import sys
import warnings
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
APP = TESTS.parent
ROOT = APP.parent
GB = 1024 ** 3

# the import name where it is not the package's own name (lower case, - for _)
PACKAGE = {"pil": "pillow", "yaml": "pyyaml", "docx": "python-docx", "pptx": "python-pptx", "fitz": "pymupdf"}
SHIPPED = ("packaging/requirements-cli.txt", "packaging/requirements-ocr.txt", "packaging/requirements-runtime.txt",
           "packaging/requirements-pinned.txt")


# ---------- the computer's memory --------------------------------------------------------------------------------------

@pytest.mark.parametrize("ram", [4 * GB, 8 * GB, 32 * GB])
def test_the_memory_of_the_computer_does_not_change_what_a_test_sees(monkeypatch, ram):
    """Low-memory mode has its own tests (test_lowmem.py), which turn it on. Everywhere else it is off."""
    from meshpool_harness import browser_use as BU
    from meshpool_harness import lowmem
    monkeypatch.setattr(lowmem, "_CACHE", [])
    monkeypatch.setattr(lowmem, "_total_ram", lambda: ram)
    assert lowmem.level() == 0
    assert BU.lean_args(True) == []
    assert lowmem.idle("MH_NOT_A_SETTING_IDLE_S", 120) == 120


# ---------- the packages the tests import ------------------------------------------------------------------------------

def _norm(name: str) -> str:
    n = name.lower().replace("_", "-").replace(".", "-")
    return PACKAGE.get(n, n)


def _names(specs) -> set[str]:
    """Package names of requirement lines: `python-docx>=1.1  # why` is python-docx."""
    hits = (re.match(r"\s*([A-Za-z0-9][\w.-]*)", s.split("#")[0]) for s in specs)
    return {_norm(m.group(1)) for m in hits if m}


def _listed(path: Path) -> set[str]:
    """The packages of a requirements file, with those of the files it includes (-r)."""
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        inc = re.match(r"\s*(?:-r|--requirement)[ =]?\s*(\S+)", line)
        out |= _listed(path.parent / inc.group(1)) if inc else _names([line])
    return out


def _dev_extra() -> set[str]:
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib
    p = tomllib.loads((APP / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    return _names(p["dependencies"]) | _names(p["optional-dependencies"]["dev"])


def _own_modules() -> set[str]:
    """Names a test can import from this repository: some tests put a skill's or an engine's own folder on the path."""
    out = {"testkit", "packaging", "eval"}
    for base in (APP, ROOT / "testkit", ROOT / "packaging"):
        for p in base.rglob("*.py"):
            if not {"vendor", "node_modules"} & set(p.relative_to(base).parts):
                out |= {p.stem, p.parent.name}
    return out


def _may_be_missing(node: ast.Try) -> bool:
    caught = {getattr(n, "id", getattr(n, "attr", "")) for h in node.handlers if h.type for n in ast.walk(h.type)}
    return any(h.type is None for h in node.handlers) or bool(
        caught & {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"})


def _imported_outright() -> dict[str, set[str]]:
    """{package: files} for each outside package a test cannot do without: not under a try that allows for its absence,
    and not after pytest.importorskip of it in the same file."""
    ours = (_own_modules() | set(sys.stdlib_module_names)) - set(PACKAGE)       # engines has a docx.py of its own
    found: dict[str, set[str]] = {}
    for f in TESTS.rglob("*.py"):
        hard, optional = set(), set()

        def walk(node, guarded=False):
            if isinstance(node, ast.Import):
                (optional if guarded else hard).update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                (optional if guarded else hard).add(node.module.split(".")[0])
            elif isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "importorskip" and node.args \
                    and isinstance(node.args[0], ast.Constant):
                optional.add(str(node.args[0].value).split(".")[0])
            inside = guarded or (isinstance(node, ast.Try) and _may_be_missing(node))
            for child in ast.iter_child_nodes(node):
                walk(child, inside)
        src = f.read_text(encoding="utf-8")
        if "import" in src:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                walk(ast.parse(src))
        for mod in hard - optional - ours:
            found.setdefault(_norm(mod), set()).add(f.relative_to(TESTS).as_posix())
    return found


NEEDED = _imported_outright()


def _missing(have: set[str], only: set[str] | None = None) -> dict[str, list[str]]:
    return {p: sorted(fs)[:3] for p, fs in sorted(NEEDED.items())
            if p not in have and (only is None or {Path(x).name for x in fs} & only)}


def _pip_installs(text: str, where: Path) -> list[set[str]]:
    """What each `pip install` line of a document or workflow installs, -r files read (relative to `where`)."""
    out = []
    for line in re.findall(r"pip install ([^\n`]*)", text):
        words, have, i = shlex.split(line.split(" #")[0]), set(), 0
        while i < len(words):
            if words[i] in ("-r", "--requirement"):
                have |= _listed((where / words[i + 1]).resolve())
                i += 1
            elif not words[i].startswith("-"):
                have |= _names([words[i]])
            i += 1
        out.append(have)
    return out


def test_the_reader_of_the_tests_imports_finds_them():
    assert {"pytest", "openpyxl", "pillow", "formulas", "jsonschema"} <= set(NEEDED), NEEDED


def test_every_package_a_test_imports_is_in_a_requirements_file():
    files = [*(ROOT / "packaging").glob("requirements*.txt"), *APP.glob("requirements*.txt")]
    have = set().union(*(_listed(f) for f in files)) | _dev_extra()
    assert _missing(have) == {}


def test_the_setup_in_contributing_can_run_the_whole_suite():
    """CONTRIBUTING.md installs with one command, run from app/, and then says to run every test."""
    installs = _pip_installs((ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8"), APP)
    assert installs, "CONTRIBUTING.md no longer says how to install"
    assert _missing(set().union(*installs)) == {}


def _workflow_jobs() -> dict[str, str]:
    import yaml
    jobs = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))["jobs"]
    return {name: "\n".join(str(s.get("run") or "") for s in job.get("steps") or []) for name, job in jobs.items()}


@pytest.mark.parametrize("job", ["pr-fast", "pytest", "windows", "windows-full"])
def test_each_workflow_job_installs_what_its_tests_import(job):
    script = _workflow_jobs()[job]
    assert "pytest" in script
    only = set(re.findall(r"tests/(test_\w+\.py)", script))            # the job names its files, else it runs them all
    if "-m fast" in script:
        fast = (TESTS / "fast_tests.txt").read_text(encoding="utf-8").splitlines()
        only = {ln.split("#")[0].strip() for ln in fast} - {""}
    have = set().union(*_pip_installs(script, ROOT))
    assert _missing(have, only | {"conftest.py"} if only else None) == {}


def test_a_failed_test_makes_the_run_red():
    """The whole suite on Windows had 85 failed tests and the run was green (29 Dec 2026)."""
    import yaml
    text = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    for name, job in yaml.safe_load(text)["jobs"].items():
        assert not job.get("continue-on-error"), name
        assert not [s for s in job.get("steps") or [] if s.get("continue-on-error")], name


def test_test_only_packages_with_a_copyleft_licence_are_never_shipped():
    """pymupdf (AGPL) and formulas (EUPL) are for the tests only."""
    for rel in SHIPPED:
        assert not {"pymupdf", "formulas"} & _listed(ROOT / rel), rel
