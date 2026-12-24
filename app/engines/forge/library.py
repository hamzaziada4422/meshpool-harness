"""The slide libraries: the one that ships with meshpool, and the user's own, which a user adds to from the app
(Settings, Slide library) or with `meshpool library add PATH`. Forge reads both while it builds slides.

The built-in library is a read-only folder in the app (engines/forge/data/slide-library, think-cell material
included with its permission; see its NOTICE.md). Nothing here writes to it: imports, removals and caches go to the
user's library or the data folder. The user's own library is a folder in the user's data folder
(kb.default_root(): <config.home()>/slide-library), or the folder MESHPOOL_KB names (then the only library). It holds
the user's own templates, possibly copyrighted by their vendors, for the user's own decks, and is never shipped.

    <library>/library/components.db        the items table the reader expects (empty for a user library)
    <library>/library/labels.sqlite        ingested slides (kb_ingest), scores, and this module's tables:
                                           sources (one row per imported file, by content), icons, charts
    <library>/library/ingested/...         one .pptx per slide item
    <library>/thumbs/<id>.webp             slide thumbnails (LibreOffice)
    <library>/icons/<sha>.<ext>            icons (SVG preferred; PNG and EMF are kept and counted, not drawn)
    <library>/.meshpool-library            marks a folder this module made (remove() deletes only such a folder)

What an import takes, from a folder or a .zip:
- .pptx and .potx: every slide becomes an item (kb_ingest; a template is split into its slides), deduplicated by its
  structure; native chart parts in them become chart presets.
- .svg, .png, .emf: icons, indexed by name (an SVG's own id or title, else the file name), with tags from the file
  name and the folder it sits in.
- .json: chart presets, when it is a list of chart descriptions (type, grouping, direction, series and their
  colours, number format, data labels).
Files already imported (same bytes) are skipped, so adding a folder again adds only what is new.

Forge uses it while building: library_pick.py draws a slide from a fitting library layout, style_chart() styles a
native chart after a preset (the deck's numbers are always the deck's own), style_table() styles a native table after
the look of a library table (header, bands, first column, rules, margins; the deck's text is always its own; off with
MH_LIBRARY_TABLES=0), icon_svg() gives a library icon for a meaning. Shape names, alt text and notes never carry a library file, item or icon name.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import time
import uuid
import zipfile
from pathlib import Path

from lxml import etree

from . import kb
from meshpool_harness.core.swallowed import swallowed

MARKER = ".meshpool-library"
SLIDE_EXT = (".pptx", ".potx")
ICON_EXT = (".svg", ".png", ".emf")
DATA_EXT = (".json",)
ZIP_MAX_BYTES = 4 << 30                 # a zip that unpacks to more than this is refused
ZIP_MAX_FILES = 50000
CN = "http://schemas.openxmlformats.org/drawingml/2006/chart"
AN = "http://schemas.openxmlformats.org/drawingml/2006/main"
_NOISE = {"icon", "icons", "image", "img", "picture", "graphic", "template", "templates", "slide", "slides", "the",
          "and", "of", "with", "for", "a", "an", "to", "in", "m", "ltr", "rtl", "layer", "group", "svg", "png", "emf"}


# ------------------------------------------------------------------ where, and the tables
def root() -> Path:
    return kb.location()


def exists() -> bool:
    """True when the user's own library exists (the built-in one is not counted)."""
    return (root() / "library" / "components.db").is_file()


def has_icons() -> bool:
    """True when any library can give icons: the user's own or the built-in one (read-only)."""
    return bool(kb.roots())


def _rdb(r: Path) -> sqlite3.Connection | None:
    """labels.sqlite of a library, read-only (works for the built-in library, which is never written), or None."""
    lab = r / "library" / "labels.sqlite"
    if not lab.is_file():
        return None
    con = sqlite3.connect(f"file:{lab}?mode=ro", uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def ensure() -> Path:
    """The library folder, made when missing (an empty items table, the marker, this module's tables). Never inside
    the app's own folder (ValueError)."""
    r = root()
    app = Path(__file__).resolve().parents[2]
    if r.resolve() == app or app in r.resolve().parents:
        raise ValueError("The slide library cannot be inside the app's folder. Set MESHPOOL_KB to another folder.")
    if not exists():
        kb.create(r)
        (r / MARKER).write_text("A slide library made by meshpool. Remove it from Settings, Slide library.\n")
    with _db(r) as con:
        con.commit()
    return r


class _ClosingCon(sqlite3.Connection):
    """`with _db() as con:` commits (or rolls back) and then closes. sqlite3's own `with` leaves the file open, and on
    Windows an open file cannot be deleted, so removing the library afterwards failed."""

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def _db(r: Path | None = None) -> sqlite3.Connection:
    """labels.sqlite of the library with this module's tables."""
    r = r or root()
    kb.guard_write(r)                                  # the shared and the built-in library are never written
    (r / "library").mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(r / "library" / "labels.sqlite", timeout=30, factory=_ClosingCon)
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE IF NOT EXISTS sources(sha TEXT PRIMARY KEY, name TEXT, kind TEXT, added REAL, items INT);
        CREATE TABLE IF NOT EXISTS icons(id TEXT PRIMARY KEY, name TEXT, words TEXT, tags TEXT, category TEXT,
            kind TEXT, file TEXT, sha TEXT, sig TEXT, drawable INT);
        CREATE TABLE IF NOT EXISTS charts(id TEXT PRIMARY KEY, sig TEXT UNIQUE, type TEXT, grouping TEXT,
            direction TEXT, n_series INT, data TEXT, source TEXT);
        CREATE TABLE IF NOT EXISTS unused(sha TEXT PRIMARY KEY, name TEXT, why TEXT);
    """)
    return con


def _counts_of(r: Path) -> dict:
    """{"slides", "templates", "decks", "files", "icons", "icons_drawn", "charts"} of the library in folder r."""
    out = {"slides": 0, "templates": 0, "decks": 0, "files": 0, "icons": 0, "icons_drawn": 0, "charts": 0}
    try:
        con = sqlite3.connect(f"file:{r / 'library' / 'components.db'}?mode=ro", uri=True, timeout=10)
        try:
            out["slides"] += con.execute("SELECT count(*) FROM items WHERE scope = 'full_slide'").fetchone()[0]
        finally:
            con.close()
    except sqlite3.Error:
        pass
    con = _rdb(r)
    if con is not None:
        try:
            for key, sql in (("slides", "SELECT count(*) FROM ingested WHERE scope = 'full_slide'"),
                             ("templates", "SELECT count(*) FROM sources WHERE kind = 'template'"),
                             ("decks", "SELECT count(*) FROM sources WHERE kind = 'deck'"),
                             ("files", "SELECT count(*) FROM sources"), ("icons", "SELECT count(*) FROM icons"),
                             ("icons_drawn", "SELECT count(*) FROM icons WHERE drawable = 1"),
                             ("charts", "SELECT count(*) FROM charts")):
                try:
                    out[key] += con.execute(sql).fetchone()[0]
                except sqlite3.Error:
                    pass
        finally:
            con.close()
    return out


def counts() -> dict:
    """What the user's own library holds ("slides", "templates", "decks", "files", "icons", "icons_drawn", "charts",
    "path", "exists", "own", "env"), "builtin": the same counts for the built-in library (None when it is off), and
    "on": True when any library is in use."""
    r = root()
    out = {"path": str(r), "on": False, "slides": 0, "templates": 0, "decks": 0, "files": 0, "icons": 0,
           "icons_drawn": 0, "charts": 0, "exists": exists(), "own": (r / MARKER).is_file(),
           "env": bool(os.environ.get("MESHPOOL_KB", "").strip()), "builtin": None}
    if out["exists"]:
        out.update(_counts_of(r))
    b = kb.builtin_root()
    if b is not None:
        out["builtin"] = dict(_counts_of(b), path=str(b))
    out["on"] = kb.available()
    return out


def sources() -> list[dict]:
    """Every imported file of every library: {"name", "kind", "origin", "items"}; the built-in library's first."""
    out = []
    for origin, r in reversed(kb.roots()):
        con = _rdb(r)
        if con is None:
            continue
        try:
            for x in con.execute("SELECT name, kind, items FROM sources ORDER BY name"):
                out.append({"name": x["name"], "kind": x["kind"], "origin": origin, "items": x["items"]})
        except sqlite3.Error:
            pass
        finally:
            con.close()
    return out


BUILTIN_WHY = ("That is part of the built-in slide library that comes with meshpool, so it cannot be removed. "
               "What you added yourself can be.")


SHARED_WHY = ("That is part of your company's shared slide library, which is read-only here. "
              "What you added yourself can be removed.")


def _forget() -> None:
    kb._EMPTY.clear()
    _ICON_CACHE.clear()
    _PRESET_CACHE.clear()


def _in(r: Path | None, t: str) -> bool:
    """True when the library in folder r has an imported file named t, or a slide with id t (or from file t)."""
    con = _rdb(r) if r is not None else None
    if con is None:
        return False
    try:
        return bool(con.execute("SELECT 1 FROM sources WHERE name = ?", (t,)).fetchone()
                    or con.execute("SELECT 1 FROM ingested WHERE id = ? OR source_file = ?", (t, t)).fetchone())
    except sqlite3.Error:
        return False
    finally:
        con.close()


def remove(target: str | None = None) -> dict:
    """Without a target: delete the user's library folder, only when meshpool made it (the marker is there) and
    MESHPOOL_KB does not point at it. With a target (an imported file's name, or a slide's id): take that one out of
    the user's library. Built-in items are never removed; the message says so. Returns {"removed": bool, "why"}."""
    if target:
        return remove_item(target)
    r = root()
    if os.environ.get("MESHPOOL_KB", "").strip():
        return {"removed": False, "why": "The library is set by MESHPOOL_KB. Unset it to use the library in the "
                                         "data folder."}
    if not r.exists():
        return {"removed": False, "why": "You have not added a library of your own. The built-in slide library comes "
                                         "with meshpool and cannot be removed."
                if kb.builtin_root() is not None else "There is no slide library."}
    if not (r / MARKER).is_file():
        return {"removed": False, "why": "This folder was not made by meshpool, so it is left as it is."}
    _forget()
    for wait in (0, 0.2, 0.5, 1.0):                    # Windows can hold a file for a moment after it is closed
        shutil.rmtree(r, ignore_errors=True)
        if not r.exists():
            break
        time.sleep(wait)
    return {"removed": not r.exists(), "why": "" if not r.exists() else
            "Some files are still in use. Close anything that has the library open and try again."}


def remove_item(target: str) -> dict:
    """Take one imported file (by its name) or one slide (by its id) out of the user's library, with the slides,
    icons and files that came from it. A built-in item is refused with a plain message."""
    t = str(target).strip()
    own = root() if exists() else None
    if not _in(own, t):
        if _in(kb.builtin_root(), t):
            return {"removed": False, "why": BUILTIN_WHY}
        if _in(kb.shared_root(), t):
            return {"removed": False, "why": SHARED_WHY}
        return {"removed": False, "why": f"Nothing named {t} is in your own library."}
    r = own
    with _db(r) as con:
        rows = list(con.execute("SELECT id, file, thumb FROM ingested WHERE id = ? OR source_file = ?", (t, t)))
        shas = [x[0] for x in con.execute("SELECT sha FROM sources WHERE name = ?", (t,))]
        icons = list(con.execute("SELECT id, file FROM icons WHERE sha IN (%s)" % ",".join("?" * len(shas)),
                                 shas)) if shas else []
        for x in rows:
            con.execute("DELETE FROM ingested WHERE id = ?", (x["id"],))
            for f in (x["file"], x["thumb"] or f"thumbs/{x['id']}.webp"):
                if f:
                    (r / f).unlink(missing_ok=True)
        for x in icons:
            con.execute("DELETE FROM icons WHERE id = ?", (x["id"],))
            (r / x["file"]).unlink(missing_ok=True)
        con.execute("DELETE FROM sources WHERE name = ?", (t,))
        con.commit()
    _forget()
    return {"removed": True, "why": "", "slides": len(rows), "icons": len(icons)}


# ------------------------------------------------------------------ import
def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_extract(zpath: Path, dest: Path) -> None:
    """Unzip into dest: no absolute paths, no "..", no links, bounded size and count."""
    with zipfile.ZipFile(zpath) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > ZIP_MAX_FILES:
            raise ValueError(f"The zip holds more than {ZIP_MAX_FILES} files.")
        if sum(i.file_size for i in infos) > ZIP_MAX_BYTES:
            raise ValueError("The zip unpacks to more than 4 GB.")
        base = dest.resolve()
        for i in infos:
            name = i.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/") or re.match(r"^[A-Za-z]:", name):
                continue
            if (i.external_attr >> 16) & 0o170000 == 0o120000:          # a symbolic link
                continue
            out = (dest / name).resolve()
            if base not in out.parents:
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(out, "wb") as f:
                shutil.copyfileobj(src, f)


def _wanted(p: Path) -> bool:
    parts = p.parts
    return p.is_file() and not p.name.startswith(("~$", "._", ".")) and "__MACOSX" not in parts \
        and p.suffix.lower() in SLIDE_EXT + ICON_EXT + DATA_EXT


def import_path(path, progress=None, cancel=None, thumbs: bool = True) -> dict:
    """Add a folder, a .zip or one file to the library. progress(fraction 0..1, words) is called as it goes; cancel()
    returning True stops it (what was added stays). Files whose bytes were imported before are skipped. Never writes
    outside the library folder and the system's temporary folder. Returns {"added": {...}, "skipped", "errors",
    "counts"}."""
    p = Path(str(path)).expanduser()
    if not p.exists():
        raise ValueError("That file or folder does not exist.")
    thumbs = thumbs and os.environ.get("MH_LIBRARY_THUMBS", "1") != "0"
    r = ensure()
    say = progress or (lambda f, w: None)
    stop = cancel or (lambda: False)
    staging = None
    try:
        if p.is_file() and p.suffix.lower() == ".zip":
            staging = r / ".staging" / uuid.uuid4().hex[:12]
            staging.mkdir(parents=True)
            say(0.01, "Unpacking the zip")
            _safe_extract(p, staging)
            files = sorted(f for f in staging.rglob("*") if _wanted(f))
        elif p.is_dir():
            files = sorted(f for f in p.rglob("*") if _wanted(f))
        elif _wanted(p):
            files = [p]
        else:
            raise ValueError("Add a folder or a .zip of .pptx, .potx, .svg, .png, .emf or .json files.")
        with _db(r) as con:
            known = {row[0] for row in con.execute("SELECT sha FROM sources")}
        todo, skipped, seen = [], 0, set()
        for f in files:
            try:
                h = _sha(f.read_bytes())
            except OSError:
                continue
            if h in known or h in seen:
                skipped += 1
                continue
            seen.add(h)
            todo.append((f, h))
        todo.sort(key=lambda t: (t[0].suffix.lower() != ".potx", t[0].suffix.lower() != ".pptx", str(t[0])))
        decks = [(f, h) for f, h in todo if f.suffix.lower() in SLIDE_EXT]
        icons = [(f, h) for f, h in todo if f.suffix.lower() in ICON_EXT]
        datas = [(f, h) for f, h in todo if f.suffix.lower() in DATA_EXT]
        added = {"slides": 0, "templates": 0, "icons": 0, "charts": 0, "duplicates": 0}
        errors, broken = 0, {}
        n_all = max(1, len(todo))
        # slides first: the long part (thumbnails); one ingest run so duplicates across files are found
        if decks:
            def prog(done, total, phase):
                frac = 0.05 + 0.75 * (done / max(1, total)) if phase == "slides" else 0.8
                say(frac, "Reading slides" if phase == "slides" else "Making thumbnails")
            from .kb_ingest import ingest_files
            st = ingest_files([f for f, _ in decks], thumbs=thumbs, with_components=False, grp="library",
                              progress=prog, cancel=stop)
            added["slides"] = st.get("items", 0)
            added["duplicates"] += st.get("duplicates", 0)
            errors += st.get("errors", 0)
            broken.update(st.get("broken_why") or {})
            unused = set(st.get("broken_files") or [])
            why_of = st.get("broken_reason") or {}
            for f, h in decks:
                try:
                    for pr in presets_from_deck(f.read_bytes()):
                        if _add_preset(pr, "chart part"):
                            added["charts"] += 1
                except Exception as _swx:                          # noqa: BLE001 - a chart that cannot be read is skipped
                    swallowed(_swx, "forge.library.import_path")
            with _db(r) as con:
                for f, h in decks:
                    kind = "unused" if str(f) in unused else ("template" if f.suffix.lower() == ".potx" else "deck")
                    con.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?)", (h, f.name, kind, time.time(), 0))
                    if kind == "unused":
                        con.execute("INSERT OR REPLACE INTO unused VALUES (?,?,?)", (h, f.name, why_of.get(str(f), "")))
                    added["templates"] += kind == "template"
                con.commit()
        done0 = len(decks)
        for i, (f, h) in enumerate(icons):
            if stop():
                break
            if i % 25 == 0:
                say(0.85 + 0.1 * (done0 + i) / n_all, "Adding icons")
            try:
                ok = add_icon(f, f.read_bytes(), h, rel=(f.relative_to(staging or (p if p.is_dir() else p.parent))))
                added["icons"] += ok
                added["duplicates"] += not ok
            except Exception:                              # noqa: BLE001
                errors += 1
        for f, h in datas:
            if stop():
                break
            try:
                n = 0
                for pr in presets_from_json(json.loads(f.read_text(encoding="utf-8", errors="replace"))):
                    n += _add_preset(pr, "charts file")
                added["charts"] += n
                with _db(r) as con:
                    con.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?)", (h, f.name, "data", time.time(), n))
                    con.commit()
            except (ValueError, TypeError):
                errors += 1
                with _db(r) as con:
                    con.execute("INSERT OR REPLACE INTO unused VALUES (?,?,?)",
                                (h, f.name, "a .json file that is not a list of chart descriptions"))
                    con.commit()
        kb._EMPTY.clear()
        _ICON_CACHE.clear()
        _PRESET_CACHE.clear()
        try:
            write_readme(r)
        except Exception:                                  # noqa: BLE001, S110 - the index never fails an import
            pass
        say(1.0, "Done")
        return {"added": added, "skipped": skipped, "errors": errors, "cancelled": bool(stop()), "counts": counts(),
                "not_used": [{"files": k, "why": w} for w, k in broken.items()]}
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
            try:
                (r / ".staging").rmdir()
            except OSError:
                pass


# ------------------------------------------------------------------ icons
def _words(text: str) -> list[str]:
    """Words of a name: CamelCase and separators split, lower case, noise and numbers dropped."""
    t = re.sub(r"([a-z])([A-Z])", r"\1 \2", text or "")
    t = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", t)
    return [w for w in re.findall(r"[a-z]+", t.lower()) if w not in _NOISE and len(w) > 1]


def _stem(w: str) -> str:
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith(("sses", "xes", "ches", "shes")):
        return w[:-2]
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _svg_name(svg: str) -> str:
    """An SVG's own name: <title>, else the root id ("Icons_Home_M" -> "Home")."""
    try:
        root_ = etree.fromstring(re.sub(r"<\?xml[^>]*>", "", svg).strip().encode())
    except etree.XMLSyntaxError:
        return ""
    for el in root_.iter():
        if isinstance(el.tag, str) and el.tag.endswith("title") and (el.text or "").strip():
            return el.text.strip()
    i = root_.get("id") or ""
    if re.match(r"(?i)^(layer|svg|group|g)?_?\d*$", i):
        return ""
    i = re.sub(r"(?i)^icons?_", "", i)
    i = re.sub(r"(?i)(_(ltr|rtl))?(_m)?$", "", i)
    return i.replace("_", " ")


def _svg_sig(svg: str) -> str:
    """The drawing without its colours, ids and styles: two copies of one icon in other colours are one icon."""
    t = re.sub(r"<style[^>]*>.*?</style>", "", svg, flags=re.S)
    t = re.sub(r'\s(?:id|class|fill|stroke|style|overflow|xmlns(?::\w+)?)="[^"]*"', "", t)
    return hashlib.sha1(re.sub(r"\s+", " ", t).encode()).hexdigest()[:20]


def add_icon(path: Path, data: bytes, sha: str | None = None, rel: Path | None = None) -> bool:
    """Index one icon file; False when it is already in the library (same bytes, or the same SVG drawing)."""
    r = root()
    sha = sha or _sha(data)
    ext = path.suffix.lower()
    stem_words = _words(path.stem)
    folder_words = [w for part in (rel.parent.parts if rel is not None else ()) for w in _words(part)]
    name, sig, drawable = "", None, 0
    if ext == ".svg":
        svg = data.decode("utf-8", errors="replace")
        name = _svg_name(svg)
        sig = _svg_sig(svg)
        try:
            from .vector import parse_svg
            drawable = int(any(p_["fill"] or p_["stroke"] for p_ in parse_svg(svg)["paths"]))
        except Exception:                                  # noqa: BLE001 - an SVG the shape drawer cannot read
            drawable = 0
    if not name:
        name = " ".join(w for w in stem_words if not re.fullmatch(r"\d+", w))[-60:]
    words = sorted({_stem(w) for w in _words(name)})
    tags = sorted({_stem(w) for w in stem_words + folder_words} - set(words))[:30]
    order = [w for w in folder_words + stem_words if not re.fullmatch(r"\d+", w)]
    category = " ".join(dict.fromkeys(_stem(w) for w in order))[:120]     # the file's words in order, for the index
    with _db(r) as con:
        if con.execute("SELECT 1 FROM icons WHERE sha = ? OR (sig IS NOT NULL AND sig = ?)", (sha, sig)).fetchone():
            con.execute("INSERT OR IGNORE INTO sources VALUES (?,?,?,?,?)", (sha, path.name, "icon", time.time(), 0))
            con.commit()
            return False
        (r / "icons").mkdir(exist_ok=True)
        rel_file = f"icons/{sha[:20]}{ext}"
        (r / rel_file).write_bytes(data)
        con.execute("INSERT OR REPLACE INTO icons VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (sha[:20], name.strip()[:80], " ".join(words), " ".join(tags),
                     category, ext.lstrip("."), rel_file, sha, sig, drawable))
        con.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?)", (sha, path.name, "icon", time.time(), 1))
        con.commit()
    return True


_ICON_CACHE: dict = {}


def _with_computed_tags(row) -> str:
    """The row's stored tags plus the ones computed from its name (forge/icon_tags.py), so an icon is also found by
    its meaning ("target" for a bullseye) in a library whose tags were never updated."""
    try:
        from .icon_tags import tags_for
        stored = (row["tags"] or "").split()
        return " ".join(dict.fromkeys(stored + tags_for(row["name"] or "", row["words"] or "", row["category"] or "")))
    except Exception:                                      # noqa: BLE001 - tags only help; search works without them
        return row["tags"] or ""


def _icon_rows() -> list[dict]:
    """The drawable SVG icons of every library (the user's first), each with the folder it is in ("root")."""
    layers = kb.roots()
    try:
        key = tuple((str(r), (r / "library" / "labels.sqlite").stat().st_mtime_ns) for _, r in layers)
    except OSError:
        return []
    if key not in _ICON_CACHE:
        _ICON_CACHE.clear()
        rows = []
        for _, r in layers:
            con = _rdb(r)
            if con is None:
                continue
            try:
                rows += [dict(x, root=str(r), tags=_with_computed_tags(x)) for x in con.execute(
                    "SELECT id, name, words, tags, category, file FROM icons WHERE drawable = 1 AND kind = 'svg' "
                    "ORDER BY id")]
            except sqlite3.Error:
                pass
            finally:
                con.close()
        _ICON_CACHE[key] = rows
    return _ICON_CACHE[key]


def icon_search(key: str, extra: list[str] | None = None) -> dict | None:
    """The library icon for a meaning, or None. An icon matches when every word of its name is among the meaning's
    words (and those of the built-in icon it maps to, in `extra`); the most words matched wins. When no name matches,
    an icon whose name words and tags carry the meaning's own words matches, most words in common first (a tag word
    that many icons share, such as a folder name, does not count). An exact name match always comes first."""
    if os.environ.get("MH_LIBRARY_ICONS", "1") == "0" or not kb.roots():
        return None
    q = {_stem(w) for w in _words(str(key or "").replace("-", " ")) + [w for e in extra or [] for w in _words(e)]}
    if not q:
        return None
    core = {_stem(w) for w in _words(str(key or "").replace("-", " ")) + (_words(extra[0]) if extra else [])}
    best, best_k = None, 0
    for row in _icon_rows():                           # 0.0.33: the name shares a word with the meaning or its
        ws = row["words"].split()                      # Lucide icon, not only with that icon's tags ("sun" drew
        if ws and set(ws) <= q and set(ws) & core and len(ws) > best_k:     # brightness-auto, a sun with an A)
            best, best_k = row, len(ws)
    if best is not None:
        return best
    own = {_stem(w) for w in _words(str(key or "").replace("-", " "))}
    if not own:
        return None
    rows = _icon_rows()
    tagw = [{_stem(w) for t in (r["tags"] or "").split() for w in _words(t)} for r in rows]
    freq: dict = {}
    for tw in tagw:
        for w in tw:
            freq[w] = freq.get(w, 0) + 1
    top, top_k = None, 0
    for row, tw in zip(rows, tagw):
        name_w = {_stem(w) for w in row["words"].split()}
        have = name_w | {w for w in tw if freq[w] <= 5}
        k = len(own & have)
        if k > top_k:
            top, top_k = row, k
    return top


def icon_svg(key: str, extra: list[str] | None = None) -> str | None:
    """The SVG text of the library icon for this meaning, or None."""
    row = icon_search(key, extra)
    if not row:
        return None
    p = Path(row["root"]) / row["file"]
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


# ------------------------------------------------------------------ chart presets
TYPES = {"barChart": "bar", "bar3DChart": "bar", "lineChart": "line", "line3DChart": "line", "areaChart": "area",
         "area3DChart": "area", "pieChart": "pie", "pie3DChart": "pie", "doughnutChart": "doughnut",
         "scatterChart": "scatter", "radarChart": "radar", "bubbleChart": "bubble", "ofPieChart": "pie"}
# Forge chart kinds -> (type, grouping, direction) of a preset that can style it
KIND_SPEC = {"column": ("bar", "clustered", "col"), "bar": ("bar", "clustered", "bar"),
             "stacked_column": ("bar", "stacked", "col"), "stacked_bar": ("bar", "stacked", "bar"),
             "line": ("line", "standard", None), "stacked_area": ("area", "stacked", None)}
# Every chart kind Forge draws (chartforms.CHART_KINDS, chartextra.EXTRA_KINDS, render's INTERNAL_KINDS) has an entry in
# STYLE_BORROW: the library style type whose colour slots and gap it borrows, how much it borrows, or "native" (why).
#   mode "full"  colour slots and gap (and stacked overlap)      mode "gap"  gap only, the kind keeps its own colours
#   kind                borrows              mode    why
#   column              itself               full    clustered column styles (4 in the built-in library)
#   bar                 column               full    the library has no clustered bar style: colours and gap carry over
#   stacked_column/bar  itself               full    stacked bar styles (20 and 14 in the built-in library)
#   line                itself               full    line styles
#   stacked_area        itself               full    stacked area styles
#   pct_stacked_column  stacked_column       full    100% stacked is the stacked style
#   pct_stacked_bar     stacked_bar          full    100% stacked is the stacked style
#   area                stacked_area         full    one series fills like a stacked area
#   pct_stacked_area    stacked_area         full    100% stacked is the stacked style
#   diverging_bar       column               gap     gains and losses keep their two meaning colours
#   combo               column               gap     the line series and the bar series keep their roles
#   waterfall           stacked_column       gap     the invisible base series and up/down colours are fixed
#   histogram, tornado, marimekko, scatter, bubble, pie, doughnut, dot_plot, box_summary, range, stats: native only
# Native only on purpose (checked in Dec 2026 against chartforms.py): pie and doughnut slices are coloured one by one
# around a focus slice with a label colour chosen per slice, and the presets only carry a colour order; scatter and
# bubble are one series whose points are focus, muted or plain by meaning, not by series; a histogram's bars touch
# (gap 8) and a tornado's two halves must share one gap; marimekko, dot plot, box summary, range and stats are drawn
# shapes with no chart part to style; and Forge draws no radar chart.
STYLE_BORROW = {
    "column": ("column", "full"), "bar": ("column", "full"),
    "stacked_column": ("stacked_column", "full"), "stacked_bar": ("stacked_bar", "full"),
    "line": ("line", "full"), "stacked_area": ("stacked_area", "full"),
    "pct_stacked_column": ("stacked_column", "full"), "pct_stacked_bar": ("stacked_bar", "full"),
    "area": ("stacked_area", "full"), "pct_stacked_area": ("stacked_area", "full"),
    "diverging_bar": ("column", "gap"), "combo": ("column", "gap"), "waterfall": ("stacked_column", "gap"),
    "histogram": (None, "native"), "tornado": (None, "native"), "marimekko": (None, "native"),
    "scatter": (None, "native"), "bubble": (None, "native"), "pie": (None, "native"),
    "doughnut": (None, "native"), "dot_plot": (None, "native"), "box_summary": (None, "native"),
    "range": (None, "native"), "stats": (None, "native"),
}


def style_source(kind: str) -> tuple[str | None, str]:
    """(the library style kind a chart kind borrows, the mode): ("column", "full"), ("stacked_column", "gap"),
    or (None, "native"). An unknown kind is native only."""
    return STYLE_BORROW.get(kind, (None, "native"))


def _c(t):
    return f"{{{CN}}}{t}"


def _colour_of(sppr) -> str | None:
    """'scheme:accent1' or 'srgb:1E5BD8' of a c:spPr's fill (or its line, for lines)."""
    if sppr is None:
        return None
    for path in (f"{{{AN}}}solidFill", f"{{{AN}}}ln/{{{AN}}}solidFill"):
        f = sppr.find(path)
        if f is not None and len(f):
            c = f[0]
            t = etree.QName(c).localname
            if t == "schemeClr":
                return "scheme:" + (c.get("val") or "")
            if t == "srgbClr":
                return "srgb:" + (c.get("val") or "").upper()
            if t == "sysClr":
                return "srgb:" + (c.get("lastClr") or "000000").upper()
    return None


def preset_from_chart_xml(xml: bytes) -> dict | None:
    """A chart preset from one chart part: type, grouping, direction, series count, series colours, the first series'
    point colours, number format, data labels, label position, legend, gap width and overlap."""
    try:
        root_ = etree.fromstring(xml)
    except etree.XMLSyntaxError:
        return None
    pa = root_.find(f"{_c('chart')}/{_c('plotArea')}")
    if pa is None:
        return None
    plot = next((el for el in pa if etree.QName(el).localname in TYPES), None)
    if plot is None:
        return None
    val = lambda el, t: (el.find(_c(t)).get("val") if el is not None and el.find(_c(t)) is not None else None)  # noqa
    sers = plot.findall(_c("ser"))
    colours = [_colour_of(s.find(_c("spPr"))) for s in sers]
    points = [_colour_of(d.find(_c("spPr"))) for d in (sers[0].findall(_c("dPt")) if sers else [])]
    fmt = None
    for path in (f"{_c('dLbls')}/{_c('numFmt')}", f".//{_c('val')}//{_c('formatCode')}"):
        el = plot.find(path) if path.startswith("{") else (sers[0].find(path) if sers else None)
        if el is not None:
            fmt = el.get("formatCode") if el.get("formatCode") is not None else (el.text or None)
            break
    shows = [d.find(_c("showVal")) for d in plot.iter(_c("dLbls"))]
    labels = any(s_ is not None and s_.get("val") in ("1", "true") for s_ in shows)
    pos = next((d.find(_c("dLblPos")).get("val") for d in plot.iter(_c("dLbls")) if d.find(_c("dLblPos")) is not None),
               None)
    leg = root_.find(f"{_c('chart')}/{_c('legend')}")
    t = TYPES[etree.QName(plot).localname]
    gap, ov = val(plot, "gapWidth"), val(plot, "overlap")
    return {"type": t, "grouping": val(plot, "grouping") or ("clustered" if t == "bar" else None),
            "direction": val(plot, "barDir"), "n_series": len(sers), "colors": colours, "point_colors": points,
            "number_format": fmt, "data_labels": labels, "label_pos": pos,
            "legend": val(leg, "legendPos") if leg is not None else None,
            "gap": int(gap) if gap and gap.lstrip("-").isdigit() else None,
            "overlap": int(ov) if ov and ov.lstrip("-").isdigit() else None}


def presets_from_deck(data: bytes) -> list[dict]:
    """Presets from every chart part of a .pptx/.potx."""
    out = []
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return out
    for n in sorted(z.namelist()):
        if re.fullmatch(r"ppt/charts/chart\d+\.xml", n):
            pr = preset_from_chart_xml(z.read(n))
            if pr:
                out.append(pr)
    return out


def presets_from_json(doc) -> list[dict]:
    """Presets from a charts file: a list (or {"charts": [...]}) of {"chart_type", "grouping", "bar_direction",
    "series": [{"colors": [...]}], "number_format", "has_data_labels", "legend_position", ...}. Raises ValueError
    when it is not such a file."""
    rows = doc.get("charts") if isinstance(doc, dict) else doc
    if not isinstance(rows, list) or not rows or not all(isinstance(x, dict) and x.get("chart_type") for x in rows):
        raise ValueError("not a charts file")
    out = []
    for x in rows:
        t = TYPES.get(str(x.get("chart_type")))
        if not t:
            continue
        sers = [s for s in x.get("series") or [] if isinstance(s, dict)]

        def col(v):
            v = str(v or "")
            m = re.match(r"(?i)(?:schemeclr|scheme):(\w+)", v)
            if m:
                return "scheme:" + m.group(1)
            m = re.match(r"(?i)(?:srgbclr|srgb)?:?#?([0-9a-f]{6})$", v)
            return "srgb:" + m.group(1).upper() if m else None
        cols = [s.get("colors") or [] for s in sers]
        out.append({"type": t, "grouping": x.get("grouping") or ("clustered" if t == "bar" else None),
                    "direction": x.get("bar_direction"), "n_series": len(sers),
                    "colors": [col(c[0]) if c else None for c in cols],
                    "point_colors": [col(v) for v in (cols[0][1:] if cols and len(sers) == 1 else [])],
                    "number_format": x.get("number_format"), "data_labels": bool(x.get("has_data_labels")),
                    "label_pos": None, "legend": x.get("legend_position"), "gap": x.get("gap_width"),
                    "overlap": x.get("overlap")})
    return out


def _add_preset(pr: dict, source: str) -> bool:
    keep = {k: pr.get(k) for k in ("type", "grouping", "direction", "n_series", "colors", "point_colors",
                                   "number_format", "data_labels", "label_pos", "legend", "gap", "overlap")}
    sig = hashlib.sha1(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:20]
    with _db() as con:
        cur = con.execute("INSERT OR IGNORE INTO charts VALUES (?,?,?,?,?,?,?,?)",
                          (sig, sig, keep["type"], keep["grouping"], keep["direction"], keep["n_series"],
                           json.dumps(keep), source))
        con.commit()
        return cur.rowcount > 0


_PRESET_CACHE: dict = {}


def chart_presets(kind: str, n_series: int) -> list[dict]:
    """The library presets that can style a Forge chart of this kind and series count, best first: same type,
    grouping and direction, colours for at least as many series (the closest count first)."""
    if os.environ.get("MH_LIBRARY_CHARTS", "1") == "0" or kind not in KIND_SPEC or not kb.available():
        return []
    t, g, d = KIND_SPEC[kind]
    layers = kb.roots()
    try:
        key = (tuple((str(r), (r / "library" / "labels.sqlite").stat().st_mtime_ns) for _, r in layers), kind, n_series)
    except OSError:
        return []
    if key in _PRESET_CACHE:
        return _PRESET_CACHE[key]
    rows = []
    for _, r in layers:
        con = _rdb(r)
        if con is None:
            continue
        try:
            rows += [json.loads(x["data"]) for x in con.execute(
                "SELECT data FROM charts WHERE type = ? AND COALESCE(grouping, '') = ? AND COALESCE(direction, '') = ? "
                "ORDER BY id", (t, g or "", d or ""))]
        except sqlite3.Error:
            pass
        finally:
            con.close()
    usable = [x for x in rows if sum(1 for c in (x.get("colors") or [])[:max(1, n_series)] if c) >= max(1, n_series)]
    usable.sort(key=lambda x: (abs(x["n_series"] - n_series), json.dumps(x, sort_keys=True)))
    if len(_PRESET_CACHE) > 64:
        _PRESET_CACHE.clear()
    _PRESET_CACHE[key] = usable
    return usable


def chart_preset(kind: str, n_series: int) -> dict | None:
    """The first of chart_presets(), or None."""
    got = chart_presets(kind, n_series)
    return got[0] if got else None


SLOT_ROLES = ("bg1", "bg2", "tx1", "tx2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6")
SCHEME_ALIAS = {"dk1": "tx1", "lt1": "bg1", "dk2": "tx2", "lt2": "bg2", "phClr": None, "hlink": "accent1",
                "folHlink": "accent2"}


def colour_role(c: str | None) -> str | None:
    """A preset colour as a theme slot of the deck: a scheme colour keeps its slot, an RGB colour maps by role
    (component.Mapper: white, light grey, text, dark, accents by hue)."""
    if not c:
        return None
    kind, _, v = c.partition(":")
    if kind == "scheme":
        v = SCHEME_ALIAS.get(v, v)
        return v if v in SLOT_ROLES else None
    if kind == "srgb" and re.fullmatch(r"[0-9A-F]{6}", v):
        from .component import Mapper
        return Mapper().role(v)
    return None


def style_chart(sl, gf, kind: str, n_series: int, only: str | None = None) -> bool:
    """Style a native chart Forge drew with the deck's numbers after the library's preset for its kind: series
    colours (as theme slots, never the same slot twice, never the page colour), gap width and overlap. The values,
    number format and labels stay the deck's own. Segment labels inside stacked bars take the text colour that reads
    on their fill. True when a preset was applied.

    A kind without its own style type borrows the closest one (STYLE_BORROW): 100% stacked takes the stacked style,
    an area the stacked area style, a combo, bridge or diverging bar only the gap. Native-only kinds return False.
    `only="gap"` limits any kind to the gap (a chart whose colours mean something)."""
    base, mode = style_source(kind)
    if base is None:
        return False
    kind = base                                            # from here on: the library style kind
    gap_only = mode == "gap" or only == "gap"
    if gap_only:
        n_series = 1                                       # no colours are borrowed: any preset's gap will do
    from pptx.enum.dml import MSO_THEME_COLOR as TC
    from .component import _lum, _ratio, target_theme
    theme = target_theme(sl)
    tc = {"bg1": TC.BACKGROUND_1, "bg2": TC.BACKGROUND_2, "tx1": TC.TEXT_1, "tx2": TC.TEXT_2,
          "accent1": TC.ACCENT_1, "accent2": TC.ACCENT_2, "accent3": TC.ACCENT_3, "accent4": TC.ACCENT_4,
          "accent5": TC.ACCENT_5, "accent6": TC.ACCENT_6}
    hexof = {"bg1": "lt1", "bg2": "lt2", "tx1": "dk1", "tx2": "dk2"}
    page = theme.get("lt1", "FFFFFF")

    def readable(pr):
        """The preset's series roles when every one reads in this deck's theme: a fill that stands off the page
        (1.5:1), and each series apart from the one next to it (1.25:1, or another hue). None otherwise."""
        roles = [colour_role(c) for c in (pr.get("colors") or [])[:max(1, n_series)]]
        if len(roles) < n_series or any(r_ in (None, "bg1", "bg2") for r_ in roles) or len(set(roles)) < len(roles):
            return None
        hx = [theme.get(hexof.get(r_, r_), "808080") for r_ in roles]
        def apart(a_, b_):                                 # lighter or darker, or another hue
            d = sum((int(a_[i:i + 2], 16) - int(b_[i:i + 2], 16)) ** 2 for i in (0, 2, 4)) ** 0.5
            return _ratio(a_, b_) >= 1.25 or d >= 100
        if any(_ratio(h, page) < 1.5 for h in hx) or not all(apart(a_, b_) for a_, b_ in zip(hx, hx[1:])):
            return None
        return roles
    cands = chart_presets(kind, n_series)
    if not cands:
        return False
    pr, roles = cands[0], None
    if n_series >= 2:
        pr, roles = next(((p_, rl) for p_ in cands for rl in [readable(p_)] if rl), (cands[0], None))
    plot = gf.chart.plots[0]
    try:
        if pr.get("gap") is not None and kind != "line" and "area" not in kind:
            g, own = max(30, min(300, int(pr["gap"]))), plot.gap_width
            # A few wide bars: the engine already set a sparse-chart gap (150 or more, as the library's own sparse
            # charts use). A preset gap from a dense chart would leave fat bars and empty space (P20), so it may widen
            # the gap but never narrow it there.
            plot.gap_width = max(g, own) if own and own >= 150 else g
        if kind.startswith("stacked") and "area" not in kind and not gap_only:
            plot.overlap = 100
    except Exception as _swx:                                      # noqa: BLE001
        swallowed(_swx, "forge.library.style_chart")
    if gap_only or n_series < 2 or not roles:              # one series: the engine's focus colours stay; a preset
        return True                                        # whose colours do not read in this theme: the engine's
    for i, s in enumerate(plot.series):
        if i >= len(roles):
            break
        role = roles[i]
        h = theme.get(hexof.get(role, role), "808080")
        if kind == "line":
            s.format.line.color.theme_color = tc[role]
            continue
        s.format.fill.solid()
        s.format.fill.fore_color.theme_color = tc[role]
        if kind.startswith("stacked") and "area" not in kind:     # (an area has no segment labels to recolour)
            try:
                s.data_labels.font.color.theme_color = TC.TEXT_1 if _lum(h) > 0.33 else TC.BACKGROUND_1
            except Exception as _swx:                              # noqa: BLE001
                swallowed(_swx, "forge.library.style_chart")
    return True


# ------------------------------------------------------------------ table presets
# A table preset is the look of one native table (a:tbl) in a library slide, read once and kept per process:
#   header     fill role, text role, bold, and the rule under it (role, weight in EMU)
#   bands      banded body rows, the band fill role, and whether the first body row carries the band
#   first_col  first-column emphasis: bold, and a fill role
#   borders    "none", "horizontal" (rules between rows) or "all" (a grid), with a colour role and weight in EMU
#   margins    cell margins in EMU (left, right, top, bottom)
# Every colour is a theme slot (colour_role), never the source's RGB, and no text, logo or name of the source is kept.
TABLE_MARGINS = (91440, 91440, 45720, 45720)          # the OOXML defaults when a cell names none
TEXT_ROLES = ("tx1", "bg1", "accent1", "accent2", "accent3", "accent4")   # accent5 and accent6 are the grey slots
_TABLE_CACHE: dict = {}


def _a(t):
    return f"{{{AN}}}{t}"


def _mode(vals, default=None):
    """The most common value (the first seen wins a tie), or default when there is none."""
    vals = list(vals)
    if not vals:
        return default
    return max(dict.fromkeys(vals), key=vals.count)


def _cell_line(tcpr, side: str):
    """(colour, weight EMU) of one side of a cell when it draws a line, else None."""
    ln = tcpr.find(_a(side)) if tcpr is not None else None
    if ln is None or ln.find(_a("noFill")) is not None:
        return None
    col = _colour_of(ln)
    w = int(ln.get("w") or 12700) if (ln.get("w") or "12700").isdigit() else 12700
    return (col, w) if col and w > 0 else None


def _cell_info(tc) -> dict:
    """What a cell of a library table shows: fill, text colour and boldness of its runs, lines, margins."""
    pr = tc.find(_a("tcPr"))
    runs = [r for r in tc.iter(_a("r")) if "".join(t_.text or "" for t_ in r.iter(_a("t"))).strip()]
    rprs = [r.find(_a("rPr")) for r in runs]
    cols = [_colour_of(p) for p in rprs if p is not None]
    bold = [p is not None and p.get("b") in ("1", "true") for p in rprs]
    mar = tuple(int(pr.get(k)) if pr is not None and (pr.get(k) or "").isdigit() else d
                for k, d in zip(("marL", "marR", "marT", "marB"), TABLE_MARGINS))
    lead = rprs[0] if rprs else None                       # a heading's colour is its first run's
    return {"fill": _colour_of(pr) if pr is not None and pr.find(_a("solidFill")) is not None else None,
            "text": _mode([c for c in cols if c]), "bold": bool(bold) and sum(bold) * 2 > len(bold),
            "lead_text": _colour_of(lead), "any_bold": any(bold),
            "has_text": bool(runs), "lines": {s: _cell_line(pr, s) for s in ("lnL", "lnR", "lnT", "lnB")},
            "margins": mar}


def preset_from_table(tbl) -> dict | None:
    """A table preset from one a:tbl element, colours as theme slots, or None when it is no table to learn from
    (under 2 rows or 2 columns, or no text in its header row and body: a grid of coloured cells)."""
    trs = tbl.findall(_a("tr"))
    grid = tbl.find(_a("tblGrid"))
    n_cols = len(grid) if grid is not None else 0
    if len(trs) < 2 or n_cols < 2:
        return None
    rows = [[_cell_info(tc) for tc in tr.findall(_a("tc")) if tc.get("hMerge") not in ("1", "true")
             and tc.get("vMerge") not in ("1", "true")] for tr in trs]
    head, body = rows[0], [r for r in rows[1:] if r]
    if not head or not body or not any(c["has_text"] for c in head) or not any(c["has_text"] for r in body for c in r):
        return None
    role = colour_role
    h_text = [c for c in head if c["has_text"]]
    h_rule = _mode([c["lines"]["lnB"] for c in head if c["lines"]["lnB"]])
    rest = [c for r in body for c in r[1:]]
    first = [r[0] for r in body]
    row_fill = [_mode([c["fill"] for c in r[1:]] or [r[0]["fill"]]) for r in body]
    banded, band, band_first = False, None, False
    if len(body) >= 3:
        even, odd = set(row_fill[0::2]), set(row_fill[1::2])
        if len(even) == 1 and len(odd) == 1 and even != odd:
            e, o = next(iter(even)), next(iter(odd))
            pick = o if role(e) in (None, "bg1") else e    # the band is the row that is not the page
            banded, band, band_first = role(pick) not in (None, "bg1"), role(pick), pick == e
    rest_fill = _mode([c["fill"] for c in rest])
    f_fill = _mode([c["fill"] for c in first])
    f_bold = sum(c["bold"] for c in first if c["has_text"]) * 2 > max(1, sum(c["has_text"] for c in first))
    r_bold = sum(c["bold"] for c in rest if c["has_text"]) * 2 > max(1, sum(c["has_text"] for c in rest))
    body_cells = [c for r in body for c in r]
    horiz = [c["lines"][s] for c in body_cells for s in ("lnT", "lnB")]
    vert = [c["lines"][s] for c in body_cells for s in ("lnL", "lnR")]
    h_on = sum(1 for x in horiz if x) * 3 >= len(horiz)     # a third of the sides or more: the table draws them
    v_on = sum(1 for x in vert if x) * 3 >= len(vert)
    # Vertical rules alone (a plan's time grid) are not a way to read a table across: they count as none.
    kind = "all" if h_on and v_on else "horizontal" if h_on else "none"
    line = _mode([x for x in (horiz + vert if kind == "all" else horiz) if x]) if kind != "none" else None
    return {"n_rows": len(trs), "n_cols": n_cols,
            "header": {"fill": role(_mode([c["fill"] for c in head])),
                       "text": role(_mode([c["lead_text"] for c in h_text if c["lead_text"]])),
                       "bold": sum(c["any_bold"] for c in h_text) * 2 > len(h_text),
                       "rule": [role(h_rule[0]), h_rule[1]] if h_rule and role(h_rule[0]) else None},
            "bands": {"on": banded, "fill": band if banded else None, "first": band_first if banded else False},
            "first_col": {"bold": bool(f_bold and not r_bold),
                          "fill": role(f_fill) if f_fill != rest_fill and role(f_fill) not in (None, "bg1") else None},
            "borders": {"kind": kind, "role": role(line[0]) if line else None, "w": line[1] if line else 0},
            "margins": list(_mode([c["margins"] for c in body_cells + head], TABLE_MARGINS))}


def presets_from_table_deck(data: bytes) -> list[dict]:
    """Table presets from every a:tbl in the slides of a .pptx/.potx."""
    out = []
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return out
    for n in sorted(z.namelist()):
        if not re.fullmatch(r"ppt/slides/slide\d+\.xml", n):
            continue
        xml = z.read(n)
        if b"<a:tbl>" not in xml and b"<a:tbl " not in xml:
            continue
        try:
            root_ = etree.fromstring(xml)
        except etree.XMLSyntaxError:
            continue
        out += [p for p in (preset_from_table(t) for t in root_.iter(_a("tbl"))) if p]
    return out


def _table_layer_presets(r: Path) -> list[dict]:
    """Every table preset of one library: each ingested slide that holds a native table, whatever its category."""
    con = _rdb(r)
    if con is None:
        return []
    try:
        items = [(x["id"], x["category"], x["file"]) for x in con.execute(
            "SELECT id, category, file FROM ingested ORDER BY id")]
    except sqlite3.Error:
        items = []
    finally:
        con.close()
    out = []
    for iid, cat, f in items:
        p = r / f if f else r / "library" / "ingested" / str(cat or "") / f"{iid}.pptx"
        try:
            data = p.read_bytes()
        except OSError:
            continue
        out += presets_from_table_deck(data)
    return out


def table_presets(n_rows: int | None = None, n_cols: int | None = None) -> list[dict]:
    """The library's table presets, one per distinct look, best first for a table of n_rows by n_cols: the closest
    rows and columns, then a stable order. Read once per process, again when a library's labels.sqlite changes."""
    if os.environ.get("MH_LIBRARY_TABLES", "1") == "0" or not kb.available():
        return []
    layers = kb.roots()
    try:
        key = tuple((str(r), (r / "library" / "labels.sqlite").stat().st_mtime_ns) for _, r in layers)
    except OSError:
        return []
    if key not in _TABLE_CACHE:
        seen, got = set(), []
        for _, r in layers:
            for pr in _table_layer_presets(r):
                sig = json.dumps(pr, sort_keys=True)
                if sig not in seen:
                    seen.add(sig)
                    got.append(pr)
        _TABLE_CACHE.clear()
        _TABLE_CACHE[key] = got
    got = list(_TABLE_CACHE[key])
    nr, nc = n_rows or 0, n_cols or 0
    got.sort(key=lambda x: ((abs(x["n_rows"] - nr) + abs(x["n_cols"] - nc)) if nr and nc else 0,
                            json.dumps(x, sort_keys=True)))
    return got


def table_preset(n_rows: int, n_cols: int) -> dict | None:
    """The first of table_presets(), or None."""
    got = table_presets(n_rows, n_cols)
    return got[0] if got else None


def _grey_hex(h: str) -> bool:
    """A grey a reader would call grey text: low chroma and a middle tone (the release rule: text is never grey)."""
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return max(r, g, b) - min(r, g, b) <= 24 and 0x30 <= (r + g + b) / 3 <= 0xA8


def _table_plan(pr: dict, theme: dict) -> dict | None:
    """The preset as it reads in this deck's theme: every text on its fill at 4.5:1 or more and never grey, a fill
    the text cannot read on dropped, rules that stand off the page. None when its rules cannot be seen here."""
    from .component import _ratio
    hexof = {"bg1": "lt1", "bg2": "lt2", "tx1": "dk1", "tx2": "dk2"}
    hx = lambda r_: theme.get(hexof.get(r_, r_), "808080")    # noqa: E731
    page = theme.get("lt1", "FFFFFF")

    def text_on(fill, want=None):
        """The text role that reads on a fill (None: the page): the preset's own when it reads, else tx1, else bg1."""
        under = hx(fill) if fill else page
        for t_ in [want, "tx1", "bg1"]:
            if t_ in TEXT_ROLES and not (t_ != "tx1" and _grey_hex(hx(t_))) and _ratio(hx(t_), under) >= 4.5:
                return t_
        return None

    def fill_ok(fill):
        return fill if fill in SLOT_ROLES and fill != "bg1" else None
    h = pr.get("header") or {}
    hf = fill_ok(h.get("fill"))
    ht = text_on(hf, h.get("text"))
    if ht is None:                                         # no text reads on the header fill: the header is open
        hf, ht = None, text_on(None, h.get("text"))
    b = pr.get("borders") or {}
    kind = b.get("kind") if b.get("kind") in ("none", "horizontal", "all") else "none"
    line = None
    if kind != "none":
        lr = b.get("role")
        if lr not in SLOT_ROLES or _ratio(hx(lr), page) < 1.3:
            return None                                    # rules the page swallows: this preset does not fit here
        line = (lr, max(3175, min(25400, int(b.get("w") or 9525))))
    rule = h.get("rule")
    rule = ((rule[0], max(6350, min(25400, int(rule[1] or 9525))))
            if rule and rule[0] in SLOT_ROLES and _ratio(hx(rule[0]), page) >= 1.3 else None)
    bd = pr.get("bands") or {}
    band = fill_ok(bd.get("fill")) if bd.get("on") else None
    if band and (band == hf or text_on(band, "tx1") != "tx1" or _ratio(hx(band), page) < 1.05):
        band = None                                        # body text stays tx1: a band it cannot read on is dropped
    fc = pr.get("first_col") or {}
    ff = fill_ok(fc.get("fill"))
    ft = text_on(ff, "tx1") if ff else "tx1"
    if ft is None:
        ff, ft = None, "tx1"
    if os.environ.get("MH_PANEL_BOXES", "0") != "1":     # the open look: white space, never a light grey block
        hf = None if hf in ("bg1", "bg2") else hf          # (a dark header stays: it is not a grey box)
        band = None if band in ("bg1", "bg2") else band
        if ff in ("bg1", "bg2"):
            ff, ft = None, "tx1"
        if ht in ("bg1", "bg2") and hf is None:
            ht = "tx1"
    m = [int(v) for v in (pr.get("margins") or TABLE_MARGINS)][:4]
    return {"header_fill": hf, "header_text": ht or "tx1", "header_bold": bool(h.get("bold", True)),
            "header_rule": rule, "kind": kind, "line": line, "band": band, "band_first": bool(bd.get("first")),
            "first_fill": ff, "first_text": ft, "first_bold": bool(fc.get("bold")), "margins": m}


def _tcpr(tc):
    """A cell's a:tcPr, made after its text body when missing (the schema's order: txBody, tcPr, extLst)."""
    pr = tc.find(_a("tcPr"))
    if pr is None:
        pr = tc.makeelement(_a("tcPr"), {})
        body = tc.find(_a("txBody"))
        if body is not None:
            body.addnext(pr)
        else:
            tc.insert(0, pr)
    return pr


def _set_fill(tcpr, role: str | None) -> None:
    """A cell's fill: a theme slot, or none. Kept after the lines, where the schema puts it."""
    for t_ in ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"):
        for el in tcpr.findall(_a(t_)):
            tcpr.remove(el)
    if role:
        f = tcpr.makeelement(_a("solidFill"), {})
        f.append(f.makeelement(_a("schemeClr"), {"val": role}))
    else:
        f = tcpr.makeelement(_a("noFill"), {})
    after = [el for el in tcpr if etree.QName(el).localname in ("lnL", "lnR", "lnT", "lnB", "lnTlToBr", "lnBlToTr",
                                                                "cell3D")]
    if after:
        after[-1].addnext(f)
    else:
        tcpr.insert(0, f)


def _set_line(tcpr, side: str, spec) -> None:
    """One side of a cell: (role, weight EMU), or no line. The four sides lead tcPr in schema order."""
    old = tcpr.find(_a(side))
    ln = tcpr.makeelement(_a(side), {"w": str(int(spec[1])) if spec else "0"})
    if spec:
        sf = ln.makeelement(_a("solidFill"), {})
        sf.append(sf.makeelement(_a("schemeClr"), {"val": spec[0]}))
        ln.append(sf)
    else:
        ln.append(ln.makeelement(_a("noFill"), {}))
    if old is not None:
        old.addprevious(ln)
        tcpr.remove(old)
        return
    order = ("lnL", "lnR", "lnT", "lnB")
    i = sum(1 for el in tcpr if etree.QName(el).localname in order[:order.index(side)])
    tcpr.insert(i, ln)


def _line_role(tcpr, side: str) -> str | None:
    ln = tcpr.find(_a(side))
    if ln is None or ln.find(_a("noFill")) is not None:
        return None
    c = ln.find(f"{_a('solidFill')}/{_a('schemeClr')}")
    return c.get("val") if c is not None else "other"


def _set_text(tc, role: str | None = None, bold: bool | None = None) -> None:
    """The colour (a theme slot) and boldness of every run of a cell; the words stay as they are."""
    for rp in list(tc.iter(_a("rPr"))) + list(tc.iter(_a("endParaRPr"))):
        if bold is not None and etree.QName(rp).localname == "rPr":
            rp.set("b", "1" if bold else "0")
        if role is None:
            continue
        for t_ in ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"):
            for el in rp.findall(_a(t_)):
                rp.remove(el)
        f = rp.makeelement(_a("solidFill"), {})
        f.append(f.makeelement(_a("schemeClr"), {"val": role}))
        ln = rp.find(_a("ln"))
        rp.insert(list(rp).index(ln) + 1 if ln is not None else 0, f)


def _bold_fits(tcs, width_emu: int) -> bool:
    """Every cell of the first column wraps to as many lines bold as it does now: bold never grows a row."""
    from .common import wrap_lines
    from .render import _font
    reg, bold = _font("body"), _font("body", True)
    for tc in tcs:
        pr = tc.find(_a("tcPr"))
        mar = sum(int(pr.get(k)) if pr is not None and (pr.get(k) or "").isdigit() else d
                  for k, d in (("marL", 91440), ("marR", 91440)))
        room = max(0.3, (width_emu - mar) / 914400)
        for p in tc.iter(_a("p")):
            text = "".join(t_.text or "" for t_ in p.iter(_a("t")))
            if not text.strip():
                continue
            rp = p.find(f"{_a('r')}/{_a('rPr')}")
            sz = int(rp.get("sz")) / 100 if rp is not None and (rp.get("sz") or "").isdigit() else 12.0
            if wrap_lines(text, room, sz, bold, 0.97) > wrap_lines(text, room, sz, reg, 0.97):
                return False
    return True


def _table_rank(pr: dict) -> int:
    """0 for a consulting table (rules between rows only, no filled first column, no grey header band), up to 3."""
    rank = 0 if (pr.get("borders") or {}).get("kind") == "horizontal" else 1
    rank += 1 if (pr.get("first_col") or {}).get("fill") else 0
    rank += 1 if (pr.get("header") or {}).get("fill") in ("accent5", "accent6", "bg2") else 0
    return rank


def style_table(table_shape, n_rows: int, n_cols: int, header_rows: int = 1, plain_names: bool = False) -> bool:
    """Style a native table Forge drew after the library's table preset that fits it best (table_presets): header
    fill, text colour and weight, banded rows, first-column emphasis, rules and cell margins. Colours are theme slots
    only, every text reads on its fill (4.5:1) and is never grey, and nothing casts a shadow. The deck's text, numbers,
    alignment and column widths are never changed, margins never grow (the rows were sized to the text), and cells
    Forge filled to mean something (the recommended row or column, a heat scale, a bar) keep their fill, text and rules.
    plain_names: the table has totals or headings among its rows, so the other names are not bold and those stand out.
    True when a preset was applied."""
    if os.environ.get("MH_LIBRARY_TABLES", "1") == "0":
        return False
    cands = table_presets(n_rows, n_cols)
    if not cands:
        return False
    from .component import target_theme
    theme = target_theme(table_shape.part.slide)
    # 0.0.40: one look for every table in a deck, and a consulting one: the nearest preset by shape gave a deck a
    # grey band on one table, a filled first column on the next and blue heads on a third. The first table styled
    # pins its preset; it is chosen from the presets with horizontal rules and no filled first column first.
    pkg = getattr(table_shape.part, "package", None)
    pinned = getattr(pkg, "_mh_table_preset", None)
    cands = sorted(cands, key=_table_rank)
    if pinned is not None:
        cands = [pinned] + [c for c in cands if c is not pinned]
    plan, chosen = next(((pl, p_) for pl, p_ in ((_table_plan(p_, theme), p_) for p_ in cands) if pl), (None, None))
    if plan is None:
        return False
    if pkg is not None and pinned is None:
        try:
            pkg._mh_table_preset = chosen
        except AttributeError:
            pass
    live = table_shape.table._tbl
    tbl = copy.deepcopy(live)                              # styled on a copy that replaces the table only when
    trs = tbl.findall(_a("tr"))                            # done: a failure part way leaves the table as drawn
    hdr = max(1, min(int(header_rows or 1), len(trs) - 1))
    if len(trs) <= hdr:
        return False
    widths = [int(g.get("w") or 0) for g in tbl.find(_a("tblGrid"))]

    def marked(tc):                                        # a cell Forge filled: its fill means something
        pr = tc.find(_a("tcPr"))
        return pr is not None and (pr.find(_a("solidFill")) is not None or pr.find(_a("gradFill")) is not None)

    ncol = len(widths)
    edge = {0, ncol - 1}                                   # an outer column with a filled cell keeps its margin: the
    edge &= {c for tr in trs for c, tc in enumerate(tr.findall(_a("tc"))) if marked(tc)}   # words stand off the colour

    def margins(tc):
        pr = _tcpr(tc)
        row = list(tc.getparent().findall(_a("tc")))
        ci = row.index(tc) if tc in row else 0
        for k, v, d in zip(("marL", "marR", "marT", "marB"), plan["margins"], TABLE_MARGINS):
            cur = int(pr.get(k)) if (pr.get(k) or "").isdigit() else d
            new = max(0, min(int(v), cur))
            # a preset with no side margins set a right-aligned figure against the next column's words ("5.3%U.S.
            # Treasury", Dec 2026): between two columns the gutter stays as drawn (0.2 in or more, S15); the outer
            inner = (k == "marL" and (ci > 0 or 0 in edge)) or (k == "marR" and (ci < ncol - 1 or ci in edge))   # edges may
            pr.set(k, str(cur if inner else new))                                                              # be flush
    line, kind = plan["line"], plan["kind"]
    body = trs[hdr:]
    any_marked = any(marked(tc) for tr in body for tc in tr.findall(_a("tc")))
    for tc in trs[hdr - 1].findall(_a("tc")):              # the column-header row
        margins(tc)
        if marked(tc):
            continue
        pr = _tcpr(tc)
        if plan["header_fill"]:
            _set_fill(pr, plan["header_fill"])
        _set_text(tc, plan["header_text"], plan["header_bold"])
        if plan["header_rule"]:
            _set_line(pr, "lnB", plan["header_rule"])
        if kind == "all":
            _set_line(pr, "lnL", line)
            _set_line(pr, "lnR", line)
    for tr in trs[:hdr - 1]:                                # a group row over the headings: margins only
        for tc in tr.findall(_a("tc")):
            margins(tc)
    first_bold = plan["first_bold"] and not plain_names and _bold_fits(
        [tr.findall(_a("tc"))[0] for tr in body if tr.findall(_a("tc")) and not marked(tr.findall(_a("tc"))[0])],
        widths[0] if widths else 0)
    for r_i, tr in enumerate(body):
        banded = plan["band"] and not any_marked and (r_i % 2 == 0) == plan["band_first"]
        for ci, tc in enumerate(tr.findall(_a("tc"))):
            margins(tc)
            if marked(tc):
                continue
            pr = _tcpr(tc)
            for side in ("lnT", "lnB"):                    # the row rules: Forge's hairlines become the preset's;
                rl = _line_role(pr, side)                  # a dark rule (the table's end, a statistics block) stays
                if rl in ("tx1", "dk1", "accent1", "other", "bg1"):
                    continue
                if rl is not None or (side == "lnB" and kind != "none"):
                    _set_line(pr, side, line if kind != "none" else None)
            if kind == "all":
                _set_line(pr, "lnL", line)
                _set_line(pr, "lnR", line)
            if ci == 0 and plan["first_fill"] and not any_marked:
                _set_fill(pr, plan["first_fill"])
                _set_text(tc, plan["first_text"], True if first_bold else None)
            elif banded:
                _set_fill(pr, plan["band"])
            if ci == 0 and first_bold and not (plan["first_fill"] and not any_marked):
                _set_text(tc, None, True)
    for el in list(tbl.iter(_a("effectLst"))) + list(tbl.iter(_a("effectRef"))):   # no shadows
        el.getparent().remove(el)
    live.getparent().replace(live, tbl)
    return True


# ------------------------------------------------------------------ the agent's index (READ-ME-FIRST)
README = "00-READ-ME-FIRST.md"
CATEGORY_WORDS = {"pyramid_funnel": "funnels and pyramids", "process_flow": "processes", "cycle": "cycles",
                  "timeline_roadmap": "timelines", "gantt": "plans", "agenda_toc": "agendas", "chart": "charts",
                  "table": "tables", "matrix_framework": "matrices", "venn_overlap": "Venn diagrams",
                  "hierarchy_org": "org charts", "text_layout": "text layouts", "kpi_metrics": "KPI pages",
                  "shape_basic": "single shapes", "other": "other"}


def _summary(r: Path) -> dict:
    """What the library holds, from its tables: slides by category, chart presets by type, icons by theme, and
    the files that were not used with why."""
    out = {"cats": {}, "charts": {}, "icon_themes": {}, "icon_names": [], "unused": {}, "c": _counts_of(r)}
    con = _rdb(r)
    if con is None:
        return out
    try:
        try:
            for cat, n in con.execute("SELECT category, count(*) FROM ingested WHERE scope = 'full_slide' "
                                      "GROUP BY category ORDER BY count(*) DESC, category"):
                out["cats"][cat] = n
        except sqlite3.Error:
            pass
        for t, g, d, n in con.execute("SELECT type, grouping, direction, count(*) FROM charts GROUP BY type, "
                                      "grouping, direction ORDER BY count(*) DESC, type"):
            name = {"col": "column", "bar": "bar"}.get(d or "", t) if t == "bar" else t
            out["charts"][" ".join(x for x in ((g if g not in (None, "standard", "clustered") else ""), name) if x)] = n
        rows = [dict(x) for x in con.execute("SELECT name, category, drawable, kind FROM icons")]
        for why, n in con.execute("SELECT why, count(*) FROM unused GROUP BY why ORDER BY count(*) DESC"):
            out["unused"][why or "not readable"] = n
    finally:
        con.close()
    if rows:                                               # a theme: the first words of an icon's file that most
        common = {}                                        # icons do not share (a vendor or folder prefix)
        for x in rows:
            for w in set((x["category"] or "").split()):
                common[w] = common.get(w, 0) + 1
        shared = {w for w, k in common.items() if k > 0.6 * len(rows)}
        for x in rows:
            ws = [w for w in (x["category"] or "").split() if w not in shared][:2]
            theme = " ".join(ws) or "other"
            out["icon_themes"][theme] = out["icon_themes"].get(theme, 0) + 1
        out["icon_names"] = sorted({" ".join(_words(x["name"])) for x in rows if x["drawable"] and _words(x["name"])})
    return out


def _kind_counts(cats: dict) -> dict:
    """Layouts per picker kind (library_pick.KINDS: funnel, pyramid, cycle, process, ...), from the category counts."""
    from .library_pick import KINDS
    return {k: sum(cats.get(c, 0) for c in cs) for k, (cs, _rx) in KINDS.items()}


def _all_summary() -> dict:
    """The summaries of every library in use, added together."""
    sums = [_summary(r) for _, r in kb.roots()] or [_summary(root())]
    out = sums[0]
    for x in sums[1:]:
        for k in ("cats", "charts", "icon_themes", "unused"):
            for name, n in x[k].items():
                out[k][name] = out[k].get(name, 0) + n
        out["icon_names"] = sorted(set(out["icon_names"]) | set(x["icon_names"]))
        out["c"] = {k: out["c"][k] + x["c"][k] for k in out["c"]}
    return out


def readme_text(r: Path | None = None, compact: bool = False) -> str:
    """The agent's index of a library, from what is in it (under 4 KB; compact: a few lines for a prompt, for every
    library in use when r is not given)."""
    sm = _summary(r) if r is not None else _all_summary() if compact else _summary(root())
    c = sm["c"]
    cats = ", ".join(f"{CATEGORY_WORDS.get(k, k.replace('_', ' '))} {n}" for k, n in list(sm["cats"].items())[:10])
    charts = ", ".join(f"{k} {n}" for k, n in list(sm["charts"].items())[:8])
    if compact:
        names = {kb.USER: "the user's own", kb.SHARED: "the company's shared one", kb.BUILTIN: "meshpool's built-in",
                 kb.ONLINE: "the online one"}
        got = [names[o] for o, _ in kb.roots() if o in names]
        who = {(kb.USER,): "The user's slide library is", (kb.BUILTIN,): "meshpool's built-in slide library is",
               (kb.USER, kb.BUILTIN): "meshpool's built-in slide library and the user's own are",
               (kb.SHARED, kb.BUILTIN): "meshpool's built-in slide library and the company's shared one are",
               (kb.USER, kb.SHARED, kb.BUILTIN): "meshpool's built-in slide library, the company's shared one and "
                                                 "the user's own are"}.get(
            tuple(o for o, _ in kb.roots()), ("The slide libraries (" + ", ".join(got) + ") are") if len(got) > 1
            else "The slide library is")
        return (f"{who} in use: {c['slides']} slide layouts ({cats or 'none'}), "
                f"{c['charts']} chart styles ({charts or 'none'}), {c['icons_drawn']} icons drawn as shapes. Write "
                "funnel, pyramid, cycle and process slides as usual: the engine draws one from a fitting library "
                "layout in the deck's theme, with the slide's own words; charts take a library style of the same "
                "kind, with the deck's numbers only. Never copy a library sample number or text.")
    by_cat = "\n".join(f"- {CATEGORY_WORDS.get(k, k.replace('_', ' '))}: {n}" for k, n in sm["cats"].items()) \
        or "- none yet"
    by_kind = "\n".join(f"- {k}: {n}" for k, n in _kind_counts(sm["cats"]).items())
    themes = ", ".join(f"{k} {n}" for k, n in sorted(sm["icon_themes"].items(), key=lambda kv: -kv[1])[:8])
    names = ", ".join(sm["icon_names"][:24])
    unused = "".join(f"\n  - {n} file{'s' if n != 1 else ''}: {w}." for w, n in sm["unused"].items()) or " none."
    return f"""# Slide library - READ ME FIRST

meshpool writes this index on every import. Read it before you build. Nothing here is client data.

## What is here

| Kind | How many | Use it for |
|---|---|---|
| Slide layouts | {c['slides']} | {cats or 'none yet'} |
| Templates | {c['templates']} | split into the layouts above (and {c['decks']} other presentation{'' if c['decks'] == 1 else 's'}) |
| Chart styles | {c['charts']} | {charts or 'none yet'} |
| Icons | {c['icons']} ({c['icons_drawn']} drawn as shapes) | {themes or 'none yet'} |

## Layouts by category

{by_cat}

## Layouts by picker kind

A slide is drawn from a layout of its kind with the same number of items, or one the registry can re-count.

{by_kind}

## Read these first, in this order

1. This file.
2. `slide_layouts` with the slide's action title: the layouts that prove it, library ones included.
3. The chat's own style rules and the brief.

## How to use each kind

- Layouts: call `make_deck` (or `add_slides`) as usual. A slide whose structure a library layout shows is drawn
  from it natively in the deck's theme, with the slide's own words; the slide as written is the fallback.
- Charts: give real numbers. A library style of the same kind sets colours as theme slots and the gap; values,
  labels and number format are the deck's own.
- Icons: one set per deck. A library icon whose name matches is drawn as a shape in a theme colour; otherwise a
  built-in icon (`find_icon` searches those). Library icons: {names or 'none'}.
- Pictures: a picture slot is filled by the picture cascade, cheapest source first, with no spending cap.
- Checks: `check_deck(path)` runs meshpool's deck rules on any .pptx.

## Registry

One index over every layout, part, chart style and icon finds each slide's best match. It lives in the cache
folder, never here. Rebuild it after a big import: `cd app && python -m engines.forge.assets.registry build --force`.
The `deck-library` skill says how to look up, adapt and fill.

## When you write the slide request

- Say the structure and the item count, for example "a 5-step process".
- Give real numbers from the user's files, never a library sample.

## Review before you hand it over

- Look at the rendered slide. A slide you have not looked at is not finished.
- The title is the takeaway: one sentence with a verb.
- Nothing clipped, cut off or overlapping; no empty block of a third of the page.
- Every number traces to a source fact; the source line names it.
- Charts and icons carry alt text that says what they show.
- The chat's style rules win over any layout's look.

## Limits

- Numbers and text in library charts and layouts are samples. They are never client data and never go on a slide.
- Licensed templates and icons stay on this computer. Never copy them into a deliverable as files.
- Only SVG icons are drawn; PNG and EMF icons are kept and counted.
- Not imported:{unused}
"""


def write_readme(r: Path | None = None) -> Path:
    """Write the index into the library folder (never the repo or the app). Returns its path."""
    r = r or root()
    b = kb.builtin_root()
    if b is not None and r.resolve() == b.resolve():
        raise ValueError("The built-in slide library is read-only.")
    kb.guard_write(r)
    p = r / README
    p.write_text(readme_text(r), encoding="utf-8")
    return p


def agent_note() -> str:
    """The compact index for a prompt, or '' when the library is off."""
    try:
        return readme_text(compact=True) if kb.available() else ""
    except Exception:                                      # noqa: BLE001 - a prompt never fails on the library
        return ""


# ------------------------------------------------------------------ CLI (meshpool library ..., python -m)
def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="meshpool library")
    sub = ap.add_subparsers(dest="cmd")
    a_ = sub.add_parser("add")
    a_.add_argument("path")
    a_.add_argument("--no-thumbs", action="store_true")
    sub.add_parser("status")
    sub.add_parser("list")
    rm = sub.add_parser("remove")
    rm.add_argument("name", nargs="?", help="a file or slide of your own library; without it, your whole library")
    ex = sub.add_parser("export")
    ex.add_argument("path", help="the archive to write (.zip, or .tar.gz)")
    im = sub.add_parser("import")
    im.add_argument("path", help="an archive made by `meshpool library export`")
    sub.add_parser("sync", help="fetch the online library now, and the shared library set in MH_SHARED_LIBRARY")
    a = ap.parse_args(argv)
    if a.cmd in ("export", "import", "sync"):
        from . import library_share as SH
        try:
            if a.cmd == "export":
                res = SH.export_library(a.path)
                print(f"Exported {res['files']} files to {res['path']}. Your own library only: the built-in "
                      "library is never included.")
            elif a.cmd == "import":
                res = SH.import_archive(a.path)
                print(f"Imported {res['files']} files into {res['path']}.")
            else:
                from . import library_online as LO
                if LO.on():
                    res = LO.sync()
                    print(("Fetched the online library to " + res["path"] + ".") if res["synced"] else res["why"])
                if os.environ.get("MH_SHARED_LIBRARY", "").strip() or not LO.on():
                    res = SH.sync_shared(force=True)
                    print(("Downloaded the shared library to " + res["path"] + ".") if res["synced"] else res["why"])
        except (ValueError, PermissionError, OSError) as e:
            print(str(e))
            return 1
        return 0
    if a.cmd == "add":
        last = [-1]

        def prog(f, words):
            pct = int(f * 100)
            if pct >= last[0] + 5 or f >= 1:
                last[0] = pct
                print(f"{pct:3d}%  {words}", flush=True)
        res = import_path(a.path, progress=prog, thumbs=not a.no_thumbs)
        ad = res["added"]
        print(f"Added {ad['slides']} slides, {ad['icons']} icons and {ad['charts']} chart styles"
              f" ({res['skipped']} files were already in the library).")
        for nu in res.get("not_used") or []:
            print(f"Not used: {nu['files']} file{'s' if nu['files'] != 1 else ''}, because {nu['why']}.")
        a.cmd = "status"
    if a.cmd == "remove":
        r = remove(a.name)
        print(("Removed " + (a.name if a.name else "the slide library") + ".") if r["removed"] else r["why"])
        return 0 if r["removed"] else 1
    if a.cmd == "list":
        rows = sources()
        for x in rows:
            print(f"{x['origin']:<9} {x['kind']:<9} {x['name']}")
        print(f"{len(rows)} imported file{'' if len(rows) == 1 else 's'}. Built-in ones cannot be removed.")
        return 0
    c = counts()
    b = c.get("builtin")
    sh = kb.shared_root()
    if sh is not None:
        x = _counts_of(sh)
        print(f"Shared slide library (your company's, read-only):\n  {x['slides']} slides from {x['templates']} "
              f"templates\n  {x['icons']} icons, {x['charts']} chart styles")
    if b:
        print(f"Built-in slide library (comes with meshpool, read-only):\n  {b['slides']} slides from "
              f"{b['templates']} templates\n  {b['icons']} icons ({b['icons_drawn']} can be drawn as shapes)\n"
              f"  {b['charts']} chart styles")
    if not c["exists"]:
        print(("You have not added slide templates of your own yet. Add them with: meshpool library add PATH"
               if b else "No slide library yet. Add one with: meshpool library add PATH") + f"\n({c['path']})")
        return 0
    print("Your own slide library:" if b else "Slide library:", end=" ")
    print(f"Slide library: {c['path']}\n  {c['slides']} slides from {c['templates']} templates and "
          f"{c['decks']} presentation{'' if c['decks'] == 1 else 's'}\n  {c['icons']} icons ({c['icons_drawn']} can be drawn as "
          f"shapes)\n  {c['charts']} chart styles\n  {'In use when meshpool builds slides.' if c['on'] else 'Empty.'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
