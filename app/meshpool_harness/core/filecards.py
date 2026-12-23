"""Which cards a turn's files get. One file, one card; the parts of one thing (a website, an app, a package, a big
folder) get one card together, with its main file to open and "Download all" (the page: ui/preview.js).

A row of the "files" event for several files has, beside the usual fields, `files` (every file it stands for, as paths
in the chat's folder), `main` (the one a click opens, "" for none) and `folder` (what the saved copy is called)."""
from __future__ import annotations

import html
import os
import re
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

# Files a person opens on their own: they keep a card of their own beside a page that links to them.
DOCUMENTS = {".pptx", ".potx", ".ppsx", ".pptm", ".ppt", ".docx", ".dotx", ".docm", ".doc", ".xlsx", ".xlsm", ".xls",
             ".pdf", ".odt", ".ods", ".odp", ".zip"}
# Files that belong to something built out of several: a folder with any of these is one thing.
PARTS = {".html", ".htm", ".css", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte", ".py", ".sh", ".rb", ".go",
         ".rs", ".java", ".kt", ".swift", ".c", ".h", ".cpp", ".cs", ".php", ".sql", ".tex", ".toml"}
BUNCH = 6                       # more new files than this in one new folder: one card, whatever they are
MOST = 1000                     # files one card lists
_READS = {".html", ".htm", ".css", ".js", ".mjs", ".json", ".webmanifest", ".svg", ".jsx", ".tsx", ".ts"}
_LINK = re.compile(r"""(?:["'(]|=)\s*((?!https?:|data:|mailto:|//)[^"'()<>\s?#][^"'()<>?#\n]{0,300}?\.[A-Za-z0-9]{1,8})(?=["')?#\s>])""")
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)


def _text(p: Path) -> str:
    try:
        if p.suffix.lower() in _READS and p.stat().st_size < 2_000_000:
            return p.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        pass
    return ""


def loaded_by(page: str, root: Path) -> list[str]:
    """The page and every file in the chat's folder it loads or links to, and what those load, as paths in it."""
    out, todo = [page], [page]
    base = root.resolve()
    while todo and len(out) < MOST:
        rel = todo.pop()
        for m in _LINK.finditer(_text(root / rel)):
            to = unquote(html.unescape(m.group(1))).strip()
            for start in dict.fromkeys(((root / rel).parent, (root / page).parent)):     # a script's paths start at its page
                try:
                    q = (start / to.lstrip("/")).resolve()
                    hit = q.relative_to(base).as_posix()
                    if not q.is_file() or any(x.startswith(".") for x in PurePosixPath(hit).parts):
                        continue
                except (OSError, ValueError):
                    continue
                if hit not in out:
                    out.append(hit)
                    todo.append(hit)
                break
    return out


def folders(paths) -> set[str]:
    """Every folder these files are in, at any depth."""
    out: set[str] = set()
    for p in paths:
        d = p.replace("\\", "/").rpartition("/")[0]
        while d and d not in out:
            out.add(d)
            d = d.rpartition("/")[0]
    return out


def new_folder(path: str, held: set[str]) -> str:
    """The outermost folder of this path that held no file before the turn (`held`: the ones that did), or ""."""
    parts = path.replace("\\", "/").split("/")[:-1]
    return next((d for i in range(1, len(parts) + 1) if (d := "/".join(parts[:i])) not in held), "")


def _main(files: list[str]) -> str:
    """The file to open first: the page, the read-me, the program's start; none among many of a kind."""
    def rank(p: str):
        n = PurePosixPath(p)
        name = n.name.lower()
        k = (0 if name in ("index.html", "index.htm") else 1 if n.suffix.lower() in (".html", ".htm") else
             2 if name.startswith("readme") else 3 if n.stem.lower() in ("main", "app", "index", "__main__") else
             4 if name in ("manifest.json", "package.json", "pyproject.toml") else 9)
        return k, len(n.parts), p
    best = min(files, key=rank)
    return best if rank(best)[0] < 9 else ""


def _called(root: Path, main: str, fallback: str) -> str:
    """What a saved copy of a page and its parts is called: the page's own title, else its name."""
    m = _TITLE.search(_text(root / main)) if main else None
    t = re.sub(r"[^\w &()+,-]+", " ", html.unescape(m.group(1))).strip() if m else ""
    return re.sub(r"\s+", " ", t)[:60].strip() or fallback


def _row(root: Path, path: str, files: list[str], main: str, folder: str) -> dict:
    size = 0
    for f in files:
        try:
            size += (root / f).stat().st_size
        except OSError:
            pass
    return {"path": path, "abs": str((root / path).resolve()), "name": PurePosixPath(path).name, "size": size, "inside": True,
            "new": True, "main": main, "files": files[:MOST], "folder": folder}


def grouped(rows: list[dict], before, root) -> list[dict]:
    """The rows as cards. `before`: the paths the folder held when the turn began (None when it is too big to list:
    then only a page and what it loads are put together)."""
    root = Path(root)
    left = {r["path"]: r for r in rows if r.get("inside") and r.get("new")}
    where: dict[str, dict] = {}                              # the first file of a group -> its row
    if before is not None:
        dirs: dict[str, list[str]] = {}
        held = folders(before)
        for p in left:
            d = new_folder(p, held)
            if d and "meshpool outputs" not in d.lower():
                dirs.setdefault(d, []).append(p)
        for d, files in dirs.items():
            docs = [f for f in files if PurePosixPath(f).suffix.lower() in DOCUMENTS]
            parts = files if len(docs) > BUNCH else [f for f in files if f not in docs]      # a deck beside them has its own card
            if len(parts) > 1 and (len(parts) > BUNCH or any(PurePosixPath(f).suffix.lower() in PARTS for f in parts)):
                where[parts[0]] = _row(root, d, sorted(files), _main(parts), PurePosixPath(d).name)
                for f in parts:
                    left.pop(f)
    starts = [p for p in left if p.lower().endswith((".html", ".htm")) or PurePosixPath(p).name.lower() == "manifest.json"]
    for p in sorted(starts, key=lambda x: (PurePosixPath(x).name.lower() != "index.html", x)):
        if p not in left:
            continue
        files = loaded_by(p, root)
        if len(files) < 2:
            continue
        where[p] = _row(root, p, files, p, _called(root, p, PurePosixPath(p).stem))
        for f in files:
            if f == p or PurePosixPath(f).suffix.lower() not in DOCUMENTS:
                left.pop(f, None)
    out = []
    for r in rows:
        if r["path"] in where:
            out.append(where[r["path"]])
        elif not (r.get("inside") and r.get("new")) or r["path"] in left:
            out.append(r)
    return out


def each(rows) -> list[dict]:
    """The files the rows stand for, one row each: a card for several files is taken apart."""
    out = []
    for r in rows or []:
        if not r.get("files"):
            out.append(r)
            continue
        base = str(r.get("abs") or "")[: -len(str(r.get("path") or ""))] if r.get("path") else ""
        out += [{"path": f, "abs": os.path.normpath(base + f) if base else "", "name": PurePosixPath(f).name, "inside": True,
                 "new": r.get("new", True)} for f in r["files"]]
    return out
