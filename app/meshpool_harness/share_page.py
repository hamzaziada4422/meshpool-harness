"""A page the person made, for someone else: as one HTML file that works with no internet, or as a zip.

make(root, page, "html"|"zip", folder) -> (the file, what is not in it). Read only, and only inside the page's own folder:
a file reached by .. or by a link, or a hidden one, is never read, and is named as missing. Nothing is fetched. The page's
own scripts still run: it is the person's page."""
from __future__ import annotations

import base64
import html
import json
import mimetypes
import os
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote

from meshpool_harness import share_refs as R

ONE_MAX = 25_000_000                # a file larger than this stays outside the page (a long video)
ALL_MAX = 90_000_000                # and so does what comes after this much in all
_FAR = re.compile(r"(?i)(?:https?:)?//")
_SCHEME = re.compile(r"(?i)[a-z][a-z0-9+.-]*:")
_CSS_REF = re.compile(r"/\*.*?\*/|@import\s+(?:url\(\s*)?(?:\"([^\"]*)\"|'([^']*)'|([^\s\"');]+))\s*\)?([^;]*);?|url\(\s*(?:\"([^\"]*)\"|'([^']*)'|([^\"')]*?))\s*\)", re.S | re.I)
_ATTR = r"(\s{}\s*=\s*)(\"[^\"]*\"|'[^']*'|[^\s>]+)"
_TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".woff": "font/woff",
          ".ttf": "font/ttf", ".otf": "font/otf", ".webp": "image/webp", ".avif": "image/avif", ".ico": "image/x-icon", ".json": "application/json"}


class _Tags(HTMLParser):
    """Each start tag with its place in the text."""

    def __init__(self, text: str):
        super().__init__(convert_charrefs=True)
        self.tags, self.starts = [], [0]
        for m in re.finditer("\n", text):
            self.starts.append(m.end())
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        line, col = self.getpos()
        at, raw = self.starts[line - 1] + col, self.get_starttag_text() or ""
        self.tags.append((tag, {k: v or "" for k, v in reversed(attrs)}, at, raw))


class _Site:
    def __init__(self, root: Path, page: Path):
        self.root, self.page = root, page
        self.used: list = [page]            # every file the page needs, in the order they are met
        self.missing: list = []
        self.apart: set = set()             # documents and tables a script only names: said, never sent along by themselves
        self.start(page)

    def start(self, page: Path) -> None:
        self.page, self.total = page, 0
        self.held: dict = {}                # what the page's scripts name, by that name: the file as an address
        self.parts: list = []               # names a script puts together: (before, after, is it surely one)
        self.said: list = []                # every text of the page and its scripts, to know which of those are meant
        self.drawn: set = set()
        self.near = {".", ".."}
        for d in {page.parent, self.root}:
            try:
                self.near.update(os.listdir(d))
            except OSError:
                continue

    def miss(self, ref: str) -> None:
        ref = re.sub(r"(?i)^file:.*[\\/]", "", ref.strip())      # never a folder of this computer
        if ref and ref not in self.missing:
            self.missing.append(ref[:300])

    def find(self, ref: str, base: Path) -> Path | None:
        """The file a name means, read from the folder `base`; None when it is not one of this page's own folder."""
        name = unquote(re.split(r"[?#]", ref.strip())[0]).replace("\\", "/")
        if not name or "\0" in name or _SCHEME.match(name) or name.startswith("//"):
            return None
        tries = [self.root / name.lstrip("/"), self.page.parent / name.lstrip("/")] if name.startswith("/") else [base / name]
        for p in tries:
            try:
                p = p.resolve()
                if self.root in p.parents and p.is_file() and not any(x.startswith(".") for x in p.relative_to(self.root).parts):
                    return p
            except (OSError, ValueError, RuntimeError):
                continue
        return None

    def use(self, p: Path) -> None:
        if p not in self.used:
            self.used.append(p)

    def data(self, ref: str, base: Path) -> str | None:
        """The file as an address that holds it, or None (then it is in `missing`)."""
        p = self.find(ref, base)
        if p is None:
            self.miss(ref)
            return None
        size = p.stat().st_size
        if size > ONE_MAX or self.total + size > ALL_MAX:
            self.miss(ref)
            return None
        self.total += size
        self.use(p)
        kind = _TYPES.get(p.suffix.lower()) or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        frag = "#" + ref.split("#", 1)[1] if "#" in ref and kind == "image/svg+xml" else ""
        return f"data:{kind};base64,{base64.b64encode(p.read_bytes()).decode()}{frag}"

    def css(self, text: str, base: Path, seen=()) -> str:
        """A style sheet with what it names inside it, read from its own place."""
        def put(m):
            if m.group(0).startswith("/*"):
                return m.group(0)
            imp = next((g for g in m.groups()[:3] if g is not None), None)
            if imp is not None:
                p = self.find(imp, base)
                if p is None or len(seen) > 20:
                    self.miss(imp)
                    return m.group(0) if _FAR.match(imp) else ""
                if p in seen:
                    return ""
                self.use(p)
                inner, when = self.css(_read(p), p.parent, (*seen, p)), (m.group(4) or "").strip()
                inner = re.sub(r"(?i)^\s*@charset[^;]*;", "", inner)
                return f"@media {when}{{{inner}}}" if when and not re.match(r"(?i)layer|supports", when) else inner
            ref = next((g for g in m.groups()[4:] if g is not None), "")
            if not ref.strip() or ref.startswith("#") or re.match(r"(?i)(?:data|blob|about):", ref.strip()):
                return m.group(0)
            got = self.data(ref, base)
            return f'url("{got}")' if got else m.group(0) if not re.match(r"(?i)file:", ref) else 'url("")'
        return _CSS_REF.sub(put, text)

    def script(self, text: str, base: Path) -> None:
        """What a script names. A picture, a sound, a style or data it loads is held for it (share_refs.INSIDE gives it to
        the page); another script it loads by itself, a page and a document cannot be: they are named."""
        self.said.append(text)
        n = R.names(text)
        for ref in n.code:
            if _FAR.match(ref) or not _SCHEME.match(ref) and (p := self.find(ref, base)) and p != self.page:
                self.miss(ref)
        for ref in n.plain:
            kind = R.ext(ref)
            if _FAR.match(ref):
                if kind in R.MEDIA or ref in n.loads:
                    self.miss(ref)
                continue
            if unquote(ref).replace("\\", "/").lstrip("/").split("/")[0].split("?")[0].split("#")[0] not in self.near or ref in n.code:
                continue
            p = self.find(ref, self.page.parent)
            if p is None:
                if ref.strip("./") and self.folder(ref):
                    self.parts.append((ref.rstrip("/") + "/", "", ref.endswith("/")))
            elif p == self.page:
                continue
            elif kind in R.MEDIA or ref in n.loads and kind not in ("html", "htm"):
                self.hold(ref, p)
            else:
                self.miss(ref)
                if kind not in ("html", "htm", "js", "mjs"):
                    self.apart.add(ref)
        self.parts += [(a, b, True) for a, b in n.parts]

    def hold(self, ref: str, p: Path) -> None:
        if ref in self.held:
            return
        same = next((n for n in self.held if self.find(n, self.page.parent) == p), None)
        if same:
            self.held[ref] = self.held[same]
        elif p.suffix.lower() == ".css":
            self.use(p)
            self.held[ref] = "data:text/css;charset=utf-8," + quote(self.css(_read(p), p.parent, (p,)))
        elif got := self.data(ref, self.page.parent):
            self.held[ref] = got
            if p.suffix.lower() in (".json", ".js"):
                self.script(_read(p), self.page.parent)

    def folder(self, ref: str) -> Path | None:
        try:
            d = ((self.root if ref.startswith("/") else self.page.parent) / unquote(ref).lstrip("/")).resolve()
            return d if (d == self.root or self.root in d.parents) and d.is_dir() and not any(x.startswith(".") for x in d.relative_to(self.root).parts) else None
        except (OSError, ValueError, RuntimeError):
            return None

    def sprite(self, ref: str, base: Path) -> str:
        """The drawings a <use> takes its shape from, put before it: a browser does not take them from an address."""
        p = self.find(ref, base)
        if p is None:
            self.miss(ref)
        if p is None or p in self.drawn:
            return ""
        self.drawn.add(p)
        self.use(p)
        svg = re.sub(r"(?s)^.*?(?=<svg[\s>])", "", _read(p), count=1)
        return f'<svg style="display:none">{svg}</svg>'

    def joined(self) -> None:
        """The files whose names a script puts together: of the folder it names, those that the page speaks of."""
        said = R.words("\n".join(self.said))
        for before, after, sure in list(dict.fromkeys(self.parts)):
            at, start = posixpath.split(before)
            after = re.split(r"[?#]", after)[0]
            d = self.folder(at or ".") if not _SCHEME.match(before) and not before.startswith("//") else None
            if d is None:
                continue
            there = held = False
            for name in _under(d, deep=not after and bool(at.strip("./"))):
                if not name.startswith(start) or not name.endswith(after) or len(name) < len(start) + len(after) \
                        or R.ext(name) not in R.MEDIA and R.ext(after) != "json":
                    continue
                there = True
                middle = name[len(start):len(name) - len(after)]
                if R.is_said(posixpath.basename(middle), said):
                    ref = posixpath.join(at, name)
                    if p := self.find(quote(ref), self.page.parent):
                        held = True
                        self.hold(quote(ref), p)
            if there and not held and sure and at.strip("./"):
                self.miss(at + "/")

    def modules(self, text: str, base: Path) -> str:
        """An import map with the scripts it names inside it."""
        try:
            tree = json.loads(text)
            maps = [tree.get("imports") or {}, *(tree.get("scopes") or {}).values()]
        except (ValueError, AttributeError):
            return text
        for m in maps:
            for k, v in m.items() if isinstance(m, dict) else ():
                p = self.find(v, base) if isinstance(v, str) and not _FAR.match(v) else None
                if p is None:
                    self.miss(str(v))
                    continue
                self.use(p)
                js = _read(p)
                self.script(js, p.parent)
                m[k] = _js(js)
        return json.dumps(tree, ensure_ascii=False).replace("<", "\\u003c")


def _under(d: Path, deep: bool) -> list:
    """The names of the files in a folder, and with `deep` of those in its folders: "teas/green.png"."""
    out = []
    for at, dirs, names in os.walk(d):
        dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x != "node_modules") if deep else []
        out += [(Path(at) / n).relative_to(d).as_posix() for n in sorted(names) if not n.startswith(".")]
        if len(out) > 5000:
            break
    return out


def _js(text: str) -> str:
    return "data:text/javascript;charset=utf-8," + quote(text, safe=" !*'();:@&=+$,/?[]~.-_{}|^`")


def _read(p: Path) -> str:
    raw = p.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        m = re.search(rb"charset\s*=\s*[\"']?([\w-]+)", raw[:4096], re.I)
        try:
            return raw.decode(m.group(1).decode() if m else "cp1252", "replace")
        except LookupError:
            return raw.decode("cp1252", "replace")


def _set(raw: str, name: str, value: str | None) -> str:
    """The tag with another value for one attribute, or without it (None)."""
    rx = re.compile(_ATTR.format(re.escape(name)), re.I)
    return rx.sub(lambda m: "" if value is None else m.group(1) + '"' + html.escape(value, quote=True) + '"', raw, count=1)


def one_file(site: _Site) -> str:
    text, base = _read(site.page), site.page.parent
    site.start(site.page)
    site.said.append(text)
    out, at = [], 0
    for tag, a, pos, raw in _Tags(text).tags:
        if pos < at or not raw:
            continue
        new, end = raw, pos + len(raw)
        rel = a.get("rel", "").lower().split()
        for k, v in a.items():
            if v and k.startswith("data-"):
                site.script(f'"{v}"', base)
            elif v and k.startswith("on"):
                site.script(v, base)
        if a.get("style") and "url(" in a["style"].lower():
            new = _set(new, "style", site.css(a["style"], base))
        if tag == "link" and a.get("href"):
            href = a["href"]
            local = not _FAR.match(href) and not _SCHEME.match(href)
            if "stylesheet" in rel:
                p = site.find(href, base) if local else None
                if p is None:
                    site.miss(href)
                elif "alternate" not in rel:
                    site.use(p)
                    css = site.css(_read(p), p.parent, (p,)).replace("</", "<\\/")
                    keep = "".join(f' {k}="{html.escape(a[k])}"' for k in ("id", "media", "title") if a.get(k))
                    new = f"<style{keep}>{css}</style>"
            elif {"icon", "apple-touch-icon", "mask-icon"} & set(rel):
                if local and (got := site.data(href, base)):
                    new = _set(new, "href", got)
            elif {"preload", "prefetch", "modulepreload", "manifest"} & set(rel) and local:
                new = ""                                             # it only hurried or described what is inside now
        elif tag == "style":
            close = re.compile(r"</style", re.I).search(text, end)
            stop = close.start() if close else len(text)
            new, end = new + site.css(text[end:stop], base).replace("</", "<\\/"), stop
        elif tag == "script":
            src = a.get("src")
            if not src:
                close = re.compile(r"</script", re.I).search(text, end)
                stop, kind = close.start() if close else len(text), a.get("type", "").lower()
                if kind == "importmap":
                    new, end = new + site.modules(text[end:stop], base), stop
                elif kind != "application/ld+json":                  # that one is for search engines
                    site.script(text[end:stop], base)
            elif p := site.find(src, base) if not _FAR.match(src) else None:
                site.use(p)
                js = _read(p)
                site.script(js, p.parent if a.get("type", "").lower() == "module" else base)
                # an address and not text in the tag: `defer` still waits for the page, and "</script>" in a string ends nothing
                new = _set(new, "src", _js(js))
                new = _set(_set(new, "integrity", None), "crossorigin", None)
            elif not src.lower().startswith("data:"):
                site.miss(src)
        elif tag == "a" or tag == "area":
            href = a.get("href", "")
            if href and not href.startswith("#") and (not _SCHEME.match(href) or href.lower().startswith("file:")) and not _FAR.match(href):
                if site.find(href, base) != site.page:
                    site.miss(href)                                  # another page: the zip has it
        elif tag == "use":
            k = "href" if a.get("href") else "xlink:href"
            if (v := a.get(k, "").strip()) and not v.startswith("#"):
                new = site.sprite(v, base) + _set(new, k, "#" + v.partition("#")[2])
        else:
            for k in ("src", "poster", "data", "href", "xlink:href", "background"):
                v = a.get(k, "").strip()
                if not v or v.startswith("#") or tag == "base" or k in ("href", "xlink:href") and tag not in ("image", "feimage") \
                        or k == "data" and tag != "object" or k == "background" and tag not in ("body", "table", "td", "th"):
                    continue
                if re.match(r"(?i)(?:data|blob|about|javascript|mailto):", v):
                    continue
                if tag in ("iframe", "frame"):
                    site.miss(v)
                    continue
                if got := site.data(v, base):
                    new = _set(new, k, got)
                elif v.lower().startswith("file:"):
                    new = _set(new, k, re.split(r"[\\/]", v)[-1])
            if a.get("srcset"):
                new = _set(new, "srcset", None if a.get("src") else _srcset(site, a["srcset"], base))
        if new != raw or end != pos + len(raw):
            out += [text[at:pos], new]
            at = end
    text = "".join([*out, text[at:]])
    site.joined()
    return _utf8(text, R.inside(site.held) if site.held else "")


def _srcset(site: _Site, value: str, base: Path) -> str:
    out = []
    for part in re.split(r",\s+|,(?=\S+\s)", value):
        x = part.split()
        if x and (got := x[0] if x[0].startswith("data:") else site.data(x[0], base)):
            out.append(" ".join([got, *x[1:]]))
    return ", ".join(out)


def _utf8(text: str, first: str = "") -> str:
    """The file says how it is written: opened from a disk there is no server to say it. `first` runs before all of the page."""
    head = text[:4096]
    if re.search(r"(?i)<meta[^>]+charset", head):
        text = re.sub(r"(?i)(<meta[^>]+charset\s*=\s*[\"']?)[\w-]+", r"\1utf-8", text, count=1)
        if not first:
            return text
        head = text[:4096]
    m = re.search(r"(?i)<head(?:\s[^>]*)?>", head) or re.search(r"(?i)<html[^>]*>", head) or re.search(r"(?i)<!doctype[^>]*>", head)
    at = m.end() if m else 0
    return text[:at] + '<meta charset="utf-8">' + first + text[at:]


def _pages(site: _Site) -> None:
    """The pages this page links to, and theirs: all of what a zip needs."""
    todo, seen, first, met = [site.page], set(), site.page, set()
    while todo and len(seen) < 300:
        p = todo.pop(0)
        if p in seen:
            continue
        seen.add(p)
        site.page = p
        site.use(p)
        gone, site.missing = site.missing, []
        one_file(site)
        here, site.missing = site.missing, gone
        for ref in here:                                             # not in the one file, but it is on the disk: the zip has it
            q = site.find(ref, p.parent)
            if q is None and (d := site.folder(ref)) and ref.endswith("/"):      # "lib/": "./lib/" in an import map
                scripts = [d / n for n in _under(d, True) if R.ext(n) in ("js", "mjs")]
                for q in scripts:
                    site.use(q)
                if scripts:
                    continue
            if q is None or ref in site.apart:
                site.miss(ref)
                continue
            site.use(q)
            if q.suffix.lower() in (".html", ".htm"):
                todo.append(q)
        for q in list(site.used):
            if q.suffix.lower() in (".js", ".mjs"):
                _scripts(site, q, met)
    site.page = first


def _scripts(site: _Site, js: Path, seen: set) -> None:
    if js in seen or len(seen) > 1000:
        return
    seen.add(js)
    for ref in R.names(_read(js)).code:
        if not _SCHEME.match(ref) and (q := site.find(ref, js.parent) or site.find(ref, site.page.parent)):
            site.use(q)
            if q.suffix.lower() in (".js", ".mjs"):
                _scripts(site, q, seen)


def _label(root: Path, page: Path, text: str) -> str:
    """What the file is called: the page's own name; "index" says nothing, so its folder's or its title does."""
    from meshpool_harness.ui.share_api import file_name
    name = page.stem
    if name.lower() in ("index", "default", "main"):
        from meshpool_harness import project_store as PS
        name = page.parent.name if not PS.is_scratch(str(page.parent)) else ""
        if not name:
            m = re.search(r"(?is)<title[^>]*>(.*?)</title>", text)
            name = html.unescape(m.group(1)).strip() if m else "page"
    return file_name(name, "x")[:-2]


def make(root: str, rel: str, fmt: str, folder: Path) -> tuple[Path, list]:
    from meshpool_harness.ui import files_api as FA
    top, page = FA.safe(root, rel)
    if page.suffix.lower() not in (".html", ".htm"):
        raise ValueError("Only a web page can be saved this way. Use Download for this file.")
    if not page.is_file():
        raise ValueError("That page is no longer there. Ask for it again, then save it.")
    site = _Site(top, page)
    name = _label(top, page, _read(page))
    if fmt == "html":
        made = folder / f"{name}.html"
        made.write_text(one_file(site), encoding="utf-8", errors="replace", newline="")
        return made, site.missing[:50]
    _pages(site)
    files = [p.relative_to(top).as_posix() for p in site.used]
    try:                                                             # a script's own files too, by the rules of "Download all"
        from meshpool_harness.ui.bundle_pages import page_files
        files += [f for f in page_files(top, page.relative_to(top).as_posix()) if f not in files]
    except ImportError:
        pass
    common = posixpath.commonpath([posixpath.dirname(f) for f in files]) if all("/" in f for f in files) else ""
    rows = [(top / f, f"{name}/" + (posixpath.relpath(f, common) if common else f)) for f in sorted(files, key=lambda f: f != files[0])]
    made = folder / f"{name}.zip"
    try:
        from meshpool_harness.bundle import write_zip
    except ImportError:
        with zipfile.ZipFile(made, "w", zipfile.ZIP_DEFLATED) as z:
            for src, inside in rows:
                z.write(src, inside)
    else:
        got = write_zip(made, rows, top)
        site.missing += [x["name"] for x in got.get("left_out") or [] if x["name"] not in site.missing]
    return made, site.missing[:50]
