"""Tell a failure of the environment from a failure of the code. No model call, no network.

Reasoning: a check that fails because a package the project declares is not installed, a program is missing or the
interpreter is the wrong version needs an install or a note, not an edit. An agent that reads such a failure as a code
bug edits working code. classify() reads the failure output of a check and the project's dependency files; the note
rides on the tool result (no extra model round). Nothing is installed here: the note only suggests the command."""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path


def _toml_loads(text: str):
    """TOML as a dict, on every supported Python: tomllib (3.11+), else tomli, else importer's small parser (3.10 has
    no tomllib, and a plain scan there missed [project] dependencies and Poetry tables). None when it cannot parse."""
    try:
        from meshpool_harness.importer import toml_loads
        d = toml_loads(text)
    except Exception:  # noqa: BLE001 - not TOML this parser reads: the plain scan below takes over
        return None
    return d if isinstance(d, dict) else None

# Import names whose distribution has another name.
_DIST = {"yaml": "PyYAML", "PIL": "Pillow", "cv2": "opencv-python", "sklearn": "scikit-learn", "bs4": "beautifulsoup4",
         "dateutil": "python-dateutil", "docx": "python-docx", "pptx": "python-pptx", "fitz": "PyMuPDF",
         "magic": "python-magic"}
_SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "env", "__pycache__", "site-packages", "dist", "build"}

_PY_MISSING = re.compile(r"(?:ModuleNotFoundError|ImportError): No module named ['\"]?([A-Za-z_][\w.]*)['\"]?")
_PY_CANNOT = re.compile(r"ImportError: cannot import name ['\"]?\w+['\"]? from ['\"]([A-Za-z_][\w.]*)['\"]")
_NODE_MISSING = re.compile(r"Cannot find (?:module|package) ['\"]([^'\"]+)['\"]|ERR_MODULE_NOT_FOUND[^\n]*?['\"]([^'\"]+)['\"]")
_CMD_NOT_FOUND = re.compile(r"(?:^|[\s:])([\w./+-]+): (?:command not found|not found)\s*$", re.M)
_NOT_FOUND = re.compile(r"(?:^|[\s:])([\w./+-]+): (?:command not found|not found|No such file or directory)\s*$", re.M)
_SYNTAX = re.compile(r"SyntaxError")
# Syntax newer than the interpreter: (pattern for the offending source line, first Python version that has it)
_NEW_SYNTAX = ((re.compile(r"^\s*match\s+\S.*:\s*$", re.M), (3, 10)),
               (re.compile(r"\bexcept\s*\*\s*\w", re.M), (3, 11)),
               (re.compile(r"^\s*type\s+\w+(?:\[[^\]]*\])?\s*=", re.M), (3, 12)))


def enabled() -> bool:
    return os.environ.get("MH_ENV_FAIL", "1") != "0"


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _req_name(spec: str) -> str:
    """The distribution name of a requirement line: no specifier, extras, marker, URL fragment or comment."""
    egg = re.search(r"#egg=([\w.-]+)", spec)
    spec = spec.split("#", 1)[0].strip()
    if not spec or spec.startswith(("-", "git+", "http:", "https:")):
        return egg.group(1) if egg else ""
    m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
    return m.group(1) if m else ""


def _project_files(root: Path, pattern: str) -> list[Path]:
    """Files named by the pattern in the root and its immediate subdirectories (a project often keeps `app/`)."""
    found = sorted(root.glob(pattern))
    try:
        for d in sorted(root.iterdir())[:60]:
            if d.is_dir() and d.name not in _SKIP_DIRS and not d.name.startswith("."):
                found += sorted(d.glob(pattern))
    except OSError:
        pass
    return found


def _read(p: Path) -> str:
    try:
        return p.read_text(errors="replace", encoding="utf-8")[:400_000]
    except OSError:
        return ""


def _requirement_names(p: Path, depth: int = 0) -> set[str]:
    names = set()
    for line in _read(p).splitlines():
        line = line.strip()
        m = re.match(r"-r\s+(\S+)|--requirement[= ](\S+)", line)
        if m and depth < 2:
            names |= _requirement_names(p.parent / (m.group(1) or m.group(2)), depth + 1)
            continue
        n = _req_name(line)
        if n:
            names.add(_norm(n))
    return names


def _pyproject(p: Path) -> tuple[set[str], str]:
    """(declared distribution names, requires-python) from a pyproject.toml."""
    text = _read(p)
    names, req = set(), ""
    d = _toml_loads(text)
    if d is not None:
        proj = d.get("project") or {}
        req = str(proj.get("requires-python") or "")
        for s in proj.get("dependencies") or []:
            names.add(_norm(_req_name(str(s))))
        for lst in (proj.get("optional-dependencies") or {}).values():
            for s in lst:
                names.add(_norm(_req_name(str(s))))
        for lst in (d.get("dependency-groups") or {}).values():
            for s in lst:
                if isinstance(s, str):
                    names.add(_norm(_req_name(s)))
        poetry = ((d.get("tool") or {}).get("poetry") or {})
        for key in ("dependencies", "dev-dependencies"):
            names |= {_norm(k) for k in (poetry.get(key) or {}) if k.lower() != "python"}
        for grp in (poetry.get("group") or {}).values():
            names |= {_norm(k) for k in (grp.get("dependencies") or {})}
        names.discard("")
        return names, req
    m = re.search(r"requires-python\s*=\s*[\"']([^\"']+)", text)       # old interpreter: scan quoted requirement lines
    req = m.group(1) if m else ""
    for q in re.findall(r"^\s*[\"']([A-Za-z0-9][A-Za-z0-9._-]*)[^\"']*[\"'],?\s*$", text, re.M):
        names.add(_norm(q))
    return names, req


def _declared_py(root: Path, dist: str) -> str | None:
    """The dependency file that declares the distribution, else None."""
    want = _norm(dist)
    for pat in ("requirements*.txt", "requirements/*.txt"):
        for p in _project_files(root, pat):
            if want in _requirement_names(p):
                return str(p.relative_to(root)).replace(os.sep, "/")
    for p in _project_files(root, "pyproject.toml"):
        if want in _pyproject(p)[0]:
            return str(p.relative_to(root)).replace(os.sep, "/")
    for p in _project_files(root, "setup.cfg"):
        m = re.search(r"install_requires\s*=\s*\n((?:[ \t]+.*\n?)+)", _read(p))
        if m and want in {_norm(_req_name(x)) for x in m.group(1).splitlines()}:
            return str(p.relative_to(root)).replace(os.sep, "/")
    for p in _project_files(root, "Pipfile"):
        if re.search(rf"^\s*[\"']?{re.escape(dist)}[\"']?\s*=", _read(p), re.M | re.I):
            return str(p.relative_to(root)).replace(os.sep, "/")
    return None


def _project_module(root: Path, top: str) -> bool:
    """A top-level package or module of the project itself (in the root, src/ or an immediate subdirectory): a missing
    one is a code failure, not an environment one."""
    bases = [root, root / "src"]
    try:
        bases += [d for d in sorted(root.iterdir())[:60] if d.is_dir() and d.name not in _SKIP_DIRS]
    except OSError:
        pass
    return any((b / top).is_dir() or (b / f"{top}.py").is_file() for b in bases)


def _py_install(root: Path, declared: str | None) -> str:
    where = Path(declared).parent.as_posix() if declared else ""
    pre = f"cd {where} && " if where and where != "." else ""
    if declared and Path(declared).name.startswith("requirements"):
        return f"{pre}pip install -r {Path(declared).name}"
    if (root / "uv.lock").is_file():
        return "uv sync"
    if (root / "poetry.lock").is_file():
        return "poetry install"
    if declared and declared.endswith(("pyproject.toml", "setup.cfg")):
        return f"{pre}pip install -e ."
    return ""


def _node_install(root: Path) -> str:
    if (root / "package-lock.json").is_file():
        return "npm ci"
    if (root / "pnpm-lock.yaml").is_file():
        return "pnpm install"
    if (root / "yarn.lock").is_file():
        return "yarn install"
    return "npm install"


def _node_declared(root: Path, name: str) -> bool:
    """Declared in package.json and absent from node_modules (a bare or scoped package name, not a relative path)."""
    if name.startswith((".", "/")) or name.startswith("node:"):
        return False
    parts = name.split("/")
    pkg = "/".join(parts[:2]) if name.startswith("@") else parts[0]
    try:
        d = json.loads(_read(root / "package.json") or "{}")
    except ValueError:
        return False
    deps = {**(d.get("dependencies") or {}), **(d.get("devDependencies") or {}), **(d.get("optionalDependencies") or {})}
    return pkg in deps and not (root / "node_modules" / pkg).exists()


def _first_word(cmd: str) -> str:
    try:
        w = shlex.split(cmd.split("\n", 1)[0].split("&&")[-1].split(";")[-1].split("|")[0])
    except ValueError:
        return ""
    while w and re.match(r"^[A-Za-z_]\w*=", w[0]):
        w = w[1:]
    return os.path.basename(w[0]) if w else ""


def _ver(req: str) -> tuple[bool, str]:
    """(does requires-python exclude the running Python, the requirement). Handles simple >=, >, <=, <, ==, !=."""
    run = sys.version_info[:2]
    for op, a, b in re.findall(r"(>=|<=|==|!=|>|<)(\d+)(?:\.(\d+))?", req.replace(" ", "")):
        want = (int(a), int(b or 0))
        cur = run if b else run[:1] + (0,)
        bad = {">=": cur < want, ">": cur <= want, "<=": cur > want, "<": cur >= want,
               "==": cur != want, "!=": cur == want}[op]
        if bad:
            return True, req
    return False, req


def _requires_python(root: Path) -> str:
    for p in _project_files(root, "pyproject.toml")[:3]:
        req = _pyproject(p)[1]
        if req:
            return req
    for p in _project_files(root, "setup.cfg")[:3]:
        m = re.search(r"python_requires\s*=\s*(\S+)", _read(p))
        if m:
            return m.group(1)
    return ""


def classify(cmd: str, output: str, root, code: int | None = None) -> dict | None:
    """The environment reason a check failed, or None (a code failure, or no reason found).
    -> {"kind", "name", "declared_in", "install"}. kinds: missing_package, missing_node_package, missing_program,
    python_version."""
    out = output or ""
    try:
        root = Path(root)
        m = _PY_MISSING.search(out)
        c = None if m else _PY_CANNOT.search(out)
        if c:                                   # the module imports, so it is installed: only a missing one counts
            import importlib.util
            try:
                if importlib.util.find_spec(c.group(1).split(".")[0]) is not None:
                    c = None
            except (ImportError, ValueError):
                pass
        m = m or c
        if m:
            top = m.group(1).split(".")[0]
            if _project_module(root, top):
                return None
            dist = _DIST.get(top, top)
            decl = _declared_py(root, dist)
            if decl is None and dist != top:
                decl = _declared_py(root, top)
            return {"kind": "missing_package", "name": dist, "declared_in": decl,
                    "install": _py_install(root, decl) or f"pip install {dist}"}
        m = _NODE_MISSING.search(out)
        if m:
            name = m.group(1) or m.group(2) or ""
            if _node_declared(root, name):
                return {"kind": "missing_node_package", "name": name, "declared_in": "package.json",
                        "install": _node_install(root)}
            return None
        word = _first_word(cmd)
        nf = [x for x in _NOT_FOUND.findall(out) if os.path.basename(x) == word]
        # the program the shell said it could not find. A script's first word is not always it: "cat > f <<EOF ...
        # python test.py" on a Mac with only python3 was reported as "cat is not installed" and the model was told
        # not to touch the code for a missing cat
        cnf = [os.path.basename(x) for x in _CMD_NOT_FOUND.findall(out)]
        if cnf and code == 127 and word not in cnf:
            return {"kind": "missing_program", "name": cnf[-1], "declared_in": None, "install": ""}
        if word and (code == 127 or nf):
            return {"kind": "missing_program", "name": word, "declared_in": None, "install": ""}
        if _SYNTAX.search(out):
            run = sys.version_info[:2]
            for pat, need in _NEW_SYNTAX:
                if run < need and pat.search(out):
                    return {"kind": "python_version", "name": ".".join(map(str, need)) + "+",
                            "declared_in": None, "install": ""}
            req = _requires_python(root)
            if req and _ver(req)[0]:
                return {"kind": "python_version", "name": req, "declared_in": None, "install": ""}
    except Exception:  # noqa: BLE001 - a hint must never break a tool call
        return None
    return None


def note(info: dict) -> str:
    """The model-facing note for a classified failure."""
    kind, name, decl, inst = info["kind"], info["name"], info.get("declared_in"), info.get("install") or ""
    if kind in ("missing_package", "missing_node_package"):
        if decl:
            return (f"[meshpool] This failed because {name} is not installed here, and the project declares it in "
                    f"{decl}. That is the environment, not the code: install the project's dependencies ({inst}) and "
                    "run the check again. Do not change code to work around a missing package.")
        return (f"[meshpool] This failed because the module {name} is not installed and the project does not declare "
                f"it. If the code needs it, add it to the project's dependency file and install it ({inst}); if it "
                "is a typo or a removed import, fix the import.")
    if kind == "missing_program":
        return (f"[meshpool] {name} is not installed here. Install it or say the check cannot run here; do not edit "
                "code for this.")
    running = ".".join(map(str, sys.version_info[:3]))
    return (f"[meshpool] This needs Python {name} and this is {running}: the failure is the interpreter, not the "
            "code. Run it with a matching Python (look for pyenv, uv, or python3.X on PATH) or say it cannot run here.")
