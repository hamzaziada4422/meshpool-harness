"""A company's logo from its own website, for a company the icon libraries do not carry (CI Capital, a regional bank,
a private client): the request asks for the logo and nobody has to supply the file.

    find("CI Capital") -> Path(".../cache/logos-site/cicapital.png") or None

1. The website: the domain a web search gives for "<name> official website" whose name matches the company (never a
   social network, a directory or a news site), else <slug>.com.
2. The logo on its home page, scored: an <img>, an inline <svg> or the og:image whose file name, alt text, class or id
   says logo, or names the company; an SVG over a picture; never a white or inverted variant (it vanishes on a white
   slide), never a partner, client, award or sponsor logo, and the favicon only when nothing better is there.
3. The file is checked (an SVG that parses, a picture that opens, at least 64 px wide, not all white) and cached in
   the Meshpool home folder; a company with none is remembered for a week so a deck never waits on it again.

Off when MH_FETCH_LOGOS=0 or MH_SITE_LOGOS=0, or when the internet is off for the work; never raises. The marks are their
owners' trademarks, used only to identify the company.
"""
from __future__ import annotations

import html as _html
import io
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

from meshpool_harness import fsio

TIMEOUT_S = 8
MAX_PAGE = 2_500_000
MAX_IMG = 3_000_000
MISS_DAYS = 7
# A miss remembered before the fetcher followed missing intermediate certificates (0.0.36) may have been that fault, so
# it is not trusted: the site is asked again once.
MISS_AFTER = 1797292800          # 15 Dec 2026 00:00 UTC
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"

# hosts that are about a company, never its own site
_NOT_OWN = re.compile(r"(?:^|\.)(?:linkedin|facebook|instagram|twitter|x|youtube|wikipedia|wikidata|bloomberg|reuters|"
                      r"crunchbase|zawya|marketscreener|investing|yahoo|google|glassdoor|indeed|pitchbook|cbinsights|"
                      r"dnb|zoominfo|owler|tracxn|medarion|gritt|craft|apollo|rocketreach|signalhire|tiktok|wsj|ft|"
                      r"cnbc|forbes|bing|duckduckgo|mubasher|argaam|tradingview|simplywall|macrotrends|"
                      r"companieshouse|opencorporates|sec)\.[a-z.]+$", re.I)
_STOP = {"inc", "corp", "corporation", "ltd", "limited", "plc", "ag", "sa", "nv", "group", "holding", "holdings", "co",
         "company", "llc", "gmbh", "the", "for", "financial", "investments", "and", "of", "sae", "spa", "bv"}
_BAD = re.compile(r"(?i)(?:white|wht|light|negative|inverse|inverted|reverse|knockout|mono-?w|footer|"
                  r"partner|client|award|sponsor|certif|member|badge|payment|visa|mastercard|app-?store|google-?play|"
                  r"social|facebook|twitter|linkedin|instagram|youtube|whatsapp|loader|spinner|banner|hero|slide)")


def enabled() -> bool:
    if os.environ.get("MH_FETCH_LOGOS", "1") == "0" or os.environ.get("MH_SITE_LOGOS", "1") == "0":
        return False
    try:
        from meshpool_harness import offline as _OFF
        return not _OFF.blocked()
    except Exception:  # noqa: BLE001
        return True


def cache_dir() -> Path:
    home = os.environ.get("MESHPOOL_HOME") or str(Path.home() / ".meshpool")
    p = Path(home) / "cache" / "logos-site"
    p.mkdir(parents=True, exist_ok=True)
    return p


def slug(name: str) -> str:
    from .logos import slugs
    s = slugs(name)
    return s[0][:64] if s else ""


def _words(name: str) -> list[str]:
    t = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower().replace("&", " and "))
    return [w for w in t.split() if w not in _STOP]


def _get(url: str, limit: int) -> tuple[bytes | None, str]:
    """(body, content type) of a GET, or (None, ""). Through the app's web fetcher (meshpool_harness/web.py), which
    does what a browser does for a site that sends its certificate without the intermediate: cicapital.com (Dec 2026)
    did, so a plain download failed verification and the company had "no logo" (0.0.36 client run)."""
    try:
        from meshpool_harness import web as _W
        st, hdr, body, _final = _W._get(url, headers={"User-Agent": UA, "Accept": "text/html,image/*,*/*;q=0.8"},
                                        timeout=TIMEOUT_S, limit=limit + 1)
        if st != 200 or len(body) > limit:
            return None, ""
        return body, str(hdr.get("content-type") or "").lower()
    except Exception:  # noqa: BLE001 - offline, refused, slow, 404: no logo
        return None, ""


# ------------------------------------------------------------------ 1. the website
def _host_matches(host: str, name: str) -> bool:
    host = host.lower().removeprefix("www.")
    if _NOT_OWN.search(host):
        return False
    label = host.split(".")[0].replace("-", "")
    ws = _words(name)
    if not ws or len(label) < 3:
        return False
    joined = "".join(ws)
    initials = "".join(w[0] for w in ws)
    return (label == joined or joined.startswith(label) and len(label) >= 4 or label.startswith(joined)
            or (len(ws) > 1 and label in (ws[0], initials + ws[-1], ws[0] + ws[-1])))


def domain(name: str, search=None) -> str | None:
    """The company's own website host, from a web search (search(query, n) -> [{"url": ...}]); else a guess."""
    if search is None:
        try:
            from meshpool_harness import web as _W
            search = _W.search
        except Exception:  # noqa: BLE001
            search = None
    if search is not None:
        for q in (f"{name} official website", f"{name} company"):
            try:
                rows = search(q, 8) or []
            except Exception:  # noqa: BLE001 - no search engine answered: guess below
                rows = []
            for r in rows:
                host = urlparse(str(r.get("url") or "")).hostname or ""
                if host and _host_matches(host, name):
                    return host.lower().removeprefix("www.")
    ws = _words(name)
    return ("".join(ws) + ".com") if ws else None


# ------------------------------------------------------------------ 2. the logo on the home page
_TAG = re.compile(r"<(img|link|meta|source)\b([^>]*)>", re.I)
_ATTR = re.compile(r"""([\w:-]+)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""")
_SVG = re.compile(r"<svg\b[^>]*>.*?</svg>", re.I | re.S)


def _attrs(s: str) -> dict:
    return {k.lower(): _html.unescape(v.strip("'\"")) for k, v in _ATTR.findall(s)}


def candidates(page: str, base: str, name: str) -> list[tuple[float, str, str]]:
    """[(score, kind, url or inline svg)] best first. kind: "url" or "inline"."""
    ws = _words(name)
    joined = "".join(ws)
    out: dict[str, tuple[float, str]] = {}

    def add(url: str, score: float):
        if not url or url.strip().startswith("data:"):
            return
        u = urljoin(base, url.strip())
        if u not in out or out[u][0] < score:
            out[u] = (score, "url")

    def named(text: str) -> bool:
        t = re.sub(r"[^a-z0-9]", "", text.lower())
        return bool(joined) and joined in t

    for tag, raw in _TAG.findall(page):
        a = _attrs(raw)
        tag = tag.lower()
        if tag == "img" or tag == "source":
            src = a.get("src") or a.get("data-src") or a.get("data-lazy-src") or (a.get("srcset") or "").split(" ")[0]
            if not src:
                continue
            fn = urlparse(src).path.rsplit("/", 1)[-1]
            meta = " ".join(a.get(k, "") for k in ("alt", "class", "id", "title"))
            s = 0.0
            if re.search(r"(?i)logo", fn + " " + meta):
                s += 5
            if named(fn) or named(a.get("alt", "")):
                s += 3
            if not s:
                continue
            if fn.lower().endswith(".svg"):
                s += 2
            if re.search(r"(?i)[-_](?:en|eng|english)\b", fn):
                s += 1
            if re.search(r"(?i)[-_](?:ar|arabic)\b", fn):
                s -= 1
            if _BAD.search(fn) or _BAD.search(meta):
                s -= 8
            add(src, s)
        elif tag == "meta" and (a.get("property") or a.get("name") or "").lower() in ("og:image", "twitter:image"):
            src = a.get("content") or ""
            fn = urlparse(src).path.rsplit("/", 1)[-1]
            if re.search(r"(?i)logo", fn) or named(fn):
                add(src, 4 - (8 if _BAD.search(fn) else 0))
        elif tag == "link":
            rel = (a.get("rel") or "").lower()
            href = a.get("href") or ""
            if "apple-touch-icon" in rel:
                add(href, 1.5)
            elif "icon" in rel:
                add(href, 1.0 + (0.5 if href.lower().endswith(".svg") else 0))
    ranked = [(s, k, u) for u, (s, k) in out.items() if s > 0]
    for m in _SVG.finditer(page[:MAX_PAGE]):                # an inline SVG inside the site's logo link or header
        lead = page[max(0, m.start() - 300):m.start()] + m.group(0)[:300]
        if re.search(r"(?i)logo", lead) and not _BAD.search(m.group(0)[:200]) and 200 < len(m.group(0)) < 200_000:
            ranked.append((6.5 if named(lead) else 5.5, "inline", m.group(0)))
            break
    ranked.sort(key=lambda r: -r[0])
    return ranked


# ------------------------------------------------------------------ 3. the file
def _visible(img) -> bool:
    """The picture shows something on a white slide: not all white or transparent."""
    try:
        im = img.convert("RGBA")
        im.thumbnail((96, 96))
        px = [p for p in im.getdata() if p[3] > 40]
        if len(px) < 30:
            return False
        dark = sum(1 for r, g, b, _ in px if (r * 299 + g * 587 + b * 114) / 1000 < 215)
        return dark / len(px) > 0.04
    except Exception:  # noqa: BLE001
        return False


def _save_raster(data: bytes, dest: Path) -> Path | None:
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        im.load()
        if getattr(im, "n_frames", 1) > 1:
            im.seek(0)
        im = im.convert("RGBA")
        bb = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
        if bb:
            im = im.crop(bb)                               # the mark's own bounds, not its canvas
        if im.width < 64 or im.height < 16 or not _visible(im):
            return None
        buf = io.BytesIO()
        im.save(buf, "PNG")
        fsio.atomic_write_bytes(dest, buf.getvalue())
        return dest
    except Exception:  # noqa: BLE001 - not a picture (an HTML error page, a broken file)
        return None


def _save(kind: str, ref: str, dest_stem: Path) -> Path | None:
    from .logos import valid_svg
    if kind == "inline":
        data = ref.encode("utf-8")
        if "xmlns" not in ref[:300]:
            data = data.replace(b"<svg", b'<svg xmlns="http://www.w3.org/2000/svg"', 1)
        if valid_svg(data):
            p = dest_stem.with_suffix(".svg")
            fsio.atomic_write_bytes(p, data)
            return p
        return None
    data, ctype = _get(ref, MAX_IMG)
    if not data:
        return None
    if "svg" in ctype or ref.lower().split("?")[0].endswith(".svg") or data.lstrip()[:5] in (b"<?xml", b"<svg "):
        if valid_svg(data):
            p = dest_stem.with_suffix(".svg")
            fsio.atomic_write_bytes(p, data)
            return p
        return None
    return _save_raster(data, dest_stem.with_suffix(".png"))


def _missed(stem: Path) -> bool:
    m = stem.with_suffix(".none")
    try:
        t = m.stat().st_mtime if m.is_file() else 0
        return t >= MISS_AFTER and time.time() - t < MISS_DAYS * 86400
    except OSError:
        return False


def find(name: str, site: str | None = None, search=None) -> Path | None:
    """The company's logo from its own website (cached), or None. site: its host when known."""
    name = (name or "").strip()
    s = slug(name)
    if not s or len(name) > 80 or not enabled():
        return None
    stem = cache_dir() / s
    for ext in (".svg", ".png"):
        if stem.with_suffix(ext).is_file():
            return stem.with_suffix(ext)
    if _missed(stem):
        return None
    host = (site or "").strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0] or \
        domain(name, search)
    tried = []
    for base in ([f"https://www.{host.removeprefix('www.')}", f"https://{host.removeprefix('www.')}"] if host else []):
        page, _ = _get(base, MAX_PAGE)
        if not page:
            continue
        text = page.decode("utf-8", "replace")
        for score, kind, ref in candidates(text, base + "/", name)[:6]:
            if ref in tried:
                continue
            tried.append(ref)
            p = _save(kind, ref, stem)
            if p:
                try:
                    fsio.atomic_write_bytes(stem.with_suffix(".json"), json.dumps(
                        {"name": name, "site": host, "from": ref if kind == "url" else "inline svg",
                         "at": int(time.time())}).encode())
                except OSError:
                    pass
                return p
        break
    try:
        fsio.atomic_write_bytes(stem.with_suffix(".none"), b"")
    except OSError:
        pass
    return None


def source(path) -> dict:
    """Where a fetched logo came from ({"name", "site", "from"}), or {}."""
    try:
        return json.loads(Path(path).with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
