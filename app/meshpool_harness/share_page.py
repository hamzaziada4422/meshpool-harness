"""A page the person made, for someone else: as one HTML file that works with no internet, or as a zip.

make(root, page, "html"|"zip", folder) -> (the file, what is not in it). Read only, and only inside the page's own folder:
a file reached by .. or by a link, or a hidden one, is never read, and is named as missing. Nothing is fetched. The page's
own scripts still run: it is the person's page."""
from __future__ import annotations

import base64
import html
import mimetypes
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote

ONE_MAX = 25_000_000                # a file larger than this stays outside the page (a long video)
ALL_MAX = 90_000_000                # and so does what comes after this much in all
_FAR = re.compile(r"(?i)(?:https?:)?//")
_SCHEME = re.compile(r"(?i)[a-z][a-z0-9+.-]*:")
_CSS_REF = re.compile(r"/\*.*?\*/|@import\s+(?:url\(\s*)?(?:\"([^\"]*)\"|'([^']*)'|([^\s\"');]+))\s*\)?([^;]*);?|url\(\s*(?:\"([^\"]*)\"|'([^']*)'|([^\"')]*?))\s*\)", re.S | re.I)
_JS_REF = re.compile(r"(?:\bfrom\s*|\bimport\s*\(?\s*|\bfetch\(\s*|\bnew\s+(?:Worker|Audio|URL)\(\s*|\bimportScripts\(\s*|\.(?:src|href)\s*=\s*|\.(?:json|csv|tsv|getJSON|get|load)\(\s*)"
                     r"[\"'`]([^\"'`\n$<>]{1,300})[\"'`]")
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
        self.total = 0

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
        """What a script loads by itself cannot be put into one file: it is named. Names that only look like files are not."""
        for m in _JS_REF.finditer(text):
            ref = m.group(1)
            if _FAR.match(ref) and re.match(r"\s*(?:from|import)", m.group(0)):
                self.miss(ref)
            elif not _SCHEME.match(ref) and (p := self.find(ref, base)) and p != self.page:
                self.miss(ref)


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
    out, at = [], 0
    for tag, a, pos, raw in _Tags(text).tags:
        if pos < at or not raw:
            continue
        new, end = raw, pos + len(raw)
        rel = a.get("rel", "").lower().split()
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
                site.script(text[end:close.start() if close else len(text)], base)
            elif p := site.find(src, base) if not _FAR.match(src) else None:
                site.use(p)
                js = _read(p)
                site.script(js, p.parent if a.get("type", "").lower() == "module" else base)
                # an address and not text in the tag: `defer` still waits for the page, and "</script>" in a string ends nothing
                new = _set(new, "src", "data:text/javascript;charset=utf-8," + quote(js, safe=" !*'();:@&=+$,/?[]~.-_{}|^`"))
                new = _set(_set(new, "integrity", None), "crossorigin", None)
            elif not src.lower().startswith("data:"):
                site.miss(src)
        elif tag == "a" or tag == "area":
            href = a.get("href", "")
            if href and not href.startswith("#") and (not _SCHEME.match(href) or href.lower().startswith("file:")) and not _FAR.match(href):
                if site.find(href, base) != site.page:
                    site.miss(href)                                  # another page: the zip has it
        else:
            for k in ("src", "poster", "data", "href", "xlink:href", "background"):
                v = a.get(k, "").strip()
                if not v or v.startswith("#") or tag == "base" or k in ("href", "xlink:href") and tag not in ("image", "use", "feimage") \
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
    return _utf8(text)


def _srcset(site: _Site, value: str, base: Path) -> str:
    out = []
    for part in re.split(r",\s+|,(?=\S+\s)", value):
        x = part.split()
        if x and (got := x[0] if x[0].startswith("data:") else site.data(x[0], base)):
            out.append(" ".join([got, *x[1:]]))
    return ", ".join(out)


def _utf8(text: str) -> str:
    """The file says how it is written: opened from a disk there is no server to say it."""
    head = text[:4096]
    if re.search(r"(?i)<meta[^>]+charset", head):
        return re.sub(r"(?i)(<meta[^>]+charset\s*=\s*[\"']?)[\w-]+", r"\1utf-8", text, count=1)
    m = re.search(r"(?i)<head[^>]*>", head) or re.search(r"(?i)<html[^>]*>", head) or re.search(r"(?i)<!doctype[^>]*>", head)
    at = m.end() if m else 0
    return text[:at] + '<meta charset="utf-8">' + text[at:]


def _pages(site: _Site) -> None:
    """The pages this page links to, and theirs: all of what a zip needs."""
    todo, seen = [site.page], set()
    first = site.page
    while todo and len(seen) < 300:
        p = todo.pop(0)
        if p in seen:
            continue
        seen.add(p)
        site.page, site.total = p, 0
        site.use(p)
        gone = site.missing
        site.missing = []
        one_file(site)
        here, site.missing = site.missing, gone
        for ref in here:                                             # not in the one file, but it is on the disk: the zip has it
            q = site.find(ref, p.parent)
            if q is None:
                site.miss(ref)
                continue
            site.use(q)
            if q.suffix.lower() in (".html", ".htm"):
                todo.append(q)
            elif q.suffix.lower() in (".js", ".mjs"):
                _scripts(site, q, set())
    site.page = first


def _scripts(site: _Site, js: Path, seen: set) -> None:
    if js in seen or len(seen) > 300:
        return
    seen.add(js)
    for m in _JS_REF.finditer(_read(js)):
        if not _SCHEME.match(m.group(1)) and (q := site.find(m.group(1), js.parent) or site.find(m.group(1), site.page.parent)):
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
