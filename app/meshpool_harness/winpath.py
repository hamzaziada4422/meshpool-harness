"""The user's Path on Windows, so that `meshpool` (any capitalisation) always runs bin\\meshpool.cmd, the terminal app.

Windows looks for a command folder by folder along Path, and in each folder tries the PATHEXT endings in order (.COM
and .EXE before .BAT and .CMD), ignoring case. Any folder before bin that holds Meshpool.exe (the install folder of
this or an older Meshpool, put on Path by an older installer or by hand) answered `meshpool` or `MeshPool` with the
desktop app. The installer only removed the entry that matched the install folder exactly, as stored, so
"%LOCALAPPDATA%\\Programs\\Meshpool", a trailing backslash or an older install elsewhere stayed in front.

fix() puts bin first and drops every entry that would answer `meshpool` before it, comparing folders as Windows does
(variables expanded, case and trailing separators ignored). packaging/nsis/winsetup.ps1 does the same at install time.
Pure functions: the folder checks are passed in, so the rules are tested on any system."""
from __future__ import annotations

import os
import re

# PATHEXT endings Windows tries before .CMD (the default PATHEXT order is .COM;.EXE;.BAT;.CMD;...)
BEFORE_CMD = (".com", ".exe", ".bat")


def expand(p: str, env: dict | None = None) -> str:
    """%VAR% expanded from env (names ignore case, as on Windows); an unknown variable stays as written."""
    env = {k.upper(): v for k, v in (os.environ if env is None else env).items()}
    return re.sub(r"%([^%;]+)%", lambda m: env.get(m.group(1).upper(), m.group(0)), str(p or ""))


def norm(p: str, env: dict | None = None) -> str:
    """A Path entry as a folder to compare: expanded, without quotes or a trailing separator, in lower case."""
    q = expand(p, env).strip().strip('"').replace("/", "\\").rstrip("\\")
    return q.lower()


def answers_meshpool(folder: str, exists, env: dict | None = None) -> bool:
    """True when this folder holds a meshpool program Windows runs before a .cmd (Meshpool.exe, meshpool.com/.bat)."""
    f = expand(folder, env).strip().strip('"').replace("/", "\\").rstrip("\\")
    return bool(f) and any(exists(f + "\\meshpool" + ext) for ext in BEFORE_CMD)


def fix(cur: str, bin_dir: str, exists, remove=(), env: dict | None = None) -> str:
    """The user Path with bin_dir first and no entry that would answer `meshpool` before it: an entry with a
    Meshpool.exe (this install folder or an older one), any folder in remove, and bin_dir's own other spellings.
    Every other entry keeps its place and its spelling (%VARIABLES% stay unexpanded)."""
    b = norm(bin_dir, env)
    drop = {norm(r, env) for r in remove if str(r or "").strip()}
    keep = []
    for x in str(cur or "").split(";"):
        if not x.strip():
            continue
        n = norm(x, env)
        if n == b or n in drop or answers_meshpool(x, exists, env):
            continue
        keep.append(x)
    return ";".join([bin_dir] + keep)


def clashes(cur: str, bin_dir: str, exists, env: dict | None = None) -> list[str]:
    """The user Path entries that answer `meshpool` before bin_dir (all of them when bin_dir is not on it)."""
    b = norm(bin_dir, env)
    out = []
    for x in str(cur or "").split(";"):
        if not x.strip():
            continue
        if norm(x, env) == b:
            return out
        if answers_meshpool(x, exists, env):
            out.append(x)
    return out + ["(bin is not on Path)"]


# ---------------------------------------------------------------- file and folder names
RESERVED = frozenset({"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))})
_WINDOWS = os.name == "nt"


def usable_name(name: str) -> str:
    """A file or folder name with "_" in front when Windows keeps it for a device ("Aux.docx", a skill named "con"):
    those cannot be made there, and a project made on a Mac with one cannot be copied to Windows."""
    return "_" + name if str(name).split(".")[0].strip().lower() in RESERVED else name


def name_problem(path: str, windows: bool | None = None) -> str:
    """Why Windows cannot make this file or folder, in plain words, or "" (always "" elsewhere). A ":" matters most:
    Windows takes "Q3: report.md" as a hidden part of a file named "Q3", so the text goes in and the file looks empty."""
    if not (_WINDOWS if windows is None else windows):
        return ""
    p = re.sub(r"^(?:[\\/]{2}[?.][\\/])?(?:[A-Za-z]:)?", "", str(path or ""))
    for part in re.split(r"[\\/]+", p):
        bad = sorted(set(re.findall(r'[<>:"|?*\x00-\x1f]', part)))
        if bad:
            return f"'{part}' cannot be a file name on Windows: it has {' '.join(c if c.isprintable() else 'a control character' for c in bad)} in it"
        if part not in ("", ".", "..") and part[-1] in ". ":
            return f"'{part}' cannot be a file name on Windows: it ends with a {'dot' if part[-1] == '.' else 'space'}"
    return ""
