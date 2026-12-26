"""The picture cascade: the cheapest picture that meets a picture anchor.

    step 0  none        the caller decided the slide is native and needs no picture
    step 1  cache       a picture found before for the same query, or one whose text vector is close (cosine >= 0.9)
    step 2  library     the user's or the shared library pictures, chosen by file name and alt text words
    step 3  stock       Pexels, then Unsplash; only when PEXELS_API_KEY or UNSPLASH_ACCESS_KEY is set
    step 4  generated   an image model through design.ImageClient, priced from config and held to a Budget

get() returns {"path", "source", "step", "license", "cost_usd", "credit"} or None. For cache, stock and generated
pictures `path` is finished to the frame (finish()); a library picture is returned where it lies, never copied, and
the renderer embeds its bytes only when its licence allows ("library-internal" when it is not known).

Models, prices and the budget come from rules.yaml `pictures` (PRICES and DEFAULTS below when it is missing). Every
downloaded or generated file lives under kb.cache_dir()/pictures, never in the repo or the deliverable folder.
Network calls go through _http_get and _image_client, so tests replace them and stay offline.
"""
from __future__ import annotations

import io
import json
import logging
import math
import os
import re
import sqlite3
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

from .. import kb
from . import ids as I

log = logging.getLogger("forge.assets.pictures")

PRICES = {"gpt-image-2": 0.25, "gpt-image-1": 0.25, "gpt-image-1-mini": 0.05, "dall-e-3": 0.12, "default": 0.25}
DEFAULTS = {"cap_usd": 0.0, "per_image_usd": 0.0, "models": ["gpt-image-2"], "prices": PRICES,
            "stock": ["pexels", "unsplash"], "cache_cosine": 0.9, "max_px": 2400, "timeout_s": 60,
            "image_timeout_s": 180}
NO_TEXT = "no text, no letters, no logos"
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
MAX_BYTES = 30 * 1024 * 1024
DPI = 96
STOP = {"the", "and", "for", "with", "from", "into", "that", "this", "our", "your", "image", "photo", "picture", "img",
        "pic", "jpg", "jpeg", "png", "stock", "final", "copy", "new", "old", "of", "in", "on", "at", "to", "a", "an"}
_LOCK = threading.RLock()


# ------------------------------------------------------------------ settings
def settings() -> dict:
    """DEFAULTS merged with rules.yaml `pictures`; prices merged key by key."""
    cfg = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    try:
        from .. import common
        over = (common._base_rules() or {}).get("pictures") or {}
    except Exception:                                  # noqa: BLE001 - the engine runs without rules.yaml too
        over = {}
    for k, v in over.items():
        if k == "prices" and isinstance(v, dict):
            cfg["prices"] = {**cfg["prices"], **v}
        else:
            cfg[k] = v
    if os.environ.get("MH_PICTURE_MODEL"):
        cfg["models"] = [os.environ["MH_PICTURE_MODEL"]] + [m for m in cfg["models"]
                                                           if m != os.environ["MH_PICTURE_MODEL"]]
    from meshpool_harness.policy import model_allowed
    cfg["models"] = [m for m in cfg["models"] if model_allowed(m)]
    return cfg


def price_of(model: str, cfg: dict | None = None) -> float:
    prices = (cfg or settings())["prices"]
    return float(prices.get(model, prices.get("default", PRICES["default"])))


# ------------------------------------------------------------------ budget
class Budget:
    """What a deck may spend on pictures: cap_usd in all, per_image_usd for one; 0 (the default) means no limit.
    can() before a call, add() after. The spend is still counted and logged."""

    def __init__(self, cap_usd: float = 0.0, per_image_usd: float = 0.0):
        self.cap_usd = float(cap_usd)
        self.per_image_usd = float(per_image_usd)
        self.spent = 0.0
        self.log: list[dict] = []

    def can(self, cost: float) -> bool:
        cost = float(cost)
        if cost < 0:
            return False
        if self.per_image_usd > 0 and cost > self.per_image_usd + 1e-9:
            return False
        return self.cap_usd <= 0 or self.spent + cost <= self.cap_usd + 1e-9

    def add(self, cost: float, what: str) -> None:
        cost = float(cost)
        self.spent = round(self.spent + cost, 6)
        self.log.append({"what": what, "cost_usd": cost, "spent_usd": self.spent, "t": time.time()})
        log.info("picture cost %.4f USD (%s); deck total %.4f USD%s", cost, what, self.spent,
                 f" of {self.cap_usd:.2f}" if self.cap_usd > 0 else "")

    def __repr__(self) -> str:
        return f"Budget(spent={self.spent}, cap_usd={self.cap_usd}, per_image_usd={self.per_image_usd})"


# ------------------------------------------------------------------ files and the cache index
def root() -> Path:
    return kb.cache_dir() / "pictures"


def _write(p: Path, data: bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=p.stem[:16] + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, p)
    finally:
        Path(tmp).unlink(missing_ok=True)


def normalize_query(q: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (q or "").lower()))


def query_key(q: str) -> str:
    """The cache key: content id (BLAKE3) of the normalised query."""
    return I.content_id(normalize_query(q).encode())


def _vec(q: str) -> list[float]:
    from . import registry as RG
    return RG.text_vec(normalize_query(q))


def _db() -> sqlite3.Connection:
    p = root() / "index.sqlite"
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=10)
    con.execute("CREATE TABLE IF NOT EXISTS pictures(key TEXT PRIMARY KEY, query TEXT, vec TEXT, file TEXT, "
                "source TEXT, license TEXT, credit TEXT, cost_usd REAL, model TEXT, created REAL)")
    return con


def _remember(query: str, file: Path, source: str, lic: str, credit: str, cost: float, model: str = "") -> None:
    with _LOCK:
        con = _db()
        try:
            con.execute("INSERT OR REPLACE INTO pictures VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (query_key(query), normalize_query(query), json.dumps(_vec(query)),
                         str(file.relative_to(root())), source, lic, credit, float(cost), model, time.time()))
            con.commit()
        finally:
            con.close()


def _cache_find(query: str, min_cos: float) -> dict | None:
    """The stored picture for this query: the exact key, else the stored query with the highest cosine >= min_cos."""
    if not (root() / "index.sqlite").is_file():
        return None
    import numpy as np
    with _LOCK:
        con = _db()
        try:
            rows = con.execute("SELECT key, query, vec, file, source, license, credit FROM pictures").fetchall()
        finally:
            con.close()
    rows = [r for r in rows if (root() / r[3]).is_file()]
    if not rows:
        return None
    k = query_key(query)
    best = next((r for r in rows if r[0] == k), None)
    cos = 1.0
    if best is None:
        q = np.asarray(_vec(query), dtype=np.float32)
        if not q.any():
            return None
        m = np.asarray([json.loads(r[2]) for r in rows], dtype=np.float32)
        norms = np.linalg.norm(m, axis=1) * float(np.linalg.norm(q))
        sims = (m @ q) / np.where(norms > 0, norms, 1.0)
        i = int(np.argmax(sims))
        cos = float(sims[i])
        if cos < min_cos:
            return None
        best = rows[i]
    return {"file": root() / best[3], "query": best[1], "origin": best[4], "license": best[5], "credit": best[6],
            "cosine": round(cos, 4)}


def _store(data: bytes) -> Path:
    """Downloaded or generated bytes, checked to be a picture, filed by content id under pictures/orig."""
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        fmt = (im.format or "png").lower()
        im.verify()
    ext = {"jpeg": "jpg", "png": "png", "webp": "webp", "gif": "gif", "bmp": "bmp", "tiff": "tif"}.get(fmt, "png")
    cid = I.content_id(data)
    p = root() / "orig" / cid[:2] / f"{cid}.{ext}"
    if not p.is_file():
        _write(p, data)
    return p


# ------------------------------------------------------------------ network (replaced in tests)
def _http_get(url: str, headers: dict | None = None, timeout: float = 60) -> tuple[int, bytes]:
    """GET a URL: (status, body). Status 0 when it cannot be reached. Never raises."""
    if not url.startswith("https://"):
        return 0, b""
    req = urllib.request.Request(url, headers={"User-Agent": "meshpool-forge", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 - https only, checked above
            return r.status, r.read(MAX_BYTES + 1)[:MAX_BYTES]
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception as e:                             # noqa: BLE001
        log.info("picture fetch failed: %s", e)
        return 0, b""


def _image_client(model: str, timeout: float):
    """The image model client (design.ImageClient); tests replace this."""
    from .. import design as D
    return D.ImageClient(model=model, timeout=timeout)


# ------------------------------------------------------------------ steps
def _words(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if len(w) < 3 or w in STOP or w.isdigit():
            continue
        out.add(w[:-1] if len(w) > 4 and w.endswith("s") else w)
    return out


def _library(query: str, library_paths: list | None) -> dict | None:
    """The library picture whose file name and alt text share the most words with the query. Items are paths or
    dicts {"path", "alt", "license", "credit"}."""
    want = _words(query)
    if not want or not library_paths:
        return None
    best, best_score = None, 0.0
    for it in library_paths:
        d = it if isinstance(it, dict) else {"path": it}
        p = Path(str(d.get("path") or ""))
        if p.suffix.lower() not in IMAGE_EXT or not p.is_file():
            continue
        have = _words(re.sub(r"[_\-.]+", " ", p.stem)) | _words(str(d.get("alt") or ""))
        hit = len(want & have)
        if not hit:
            continue
        score = hit / len(want) + 0.1 * hit / max(1, len(have))
        if score > best_score:
            best, best_score = d, score
    if best is None:
        return None
    return {"path": Path(str(best["path"])), "source": "library", "step": 2,
            "license": best.get("license") or "library-internal", "cost_usd": 0.0, "credit": best.get("credit") or ""}


def _orientation(w_in: float, h_in: float) -> str:
    a = w_in / max(h_in, 1e-6)
    return "landscape" if a > 1.15 else "portrait" if a < 0.87 else "square"


def _pick(cands: list[dict], aspect: float) -> dict | None:
    """The candidate closest to the frame aspect, earlier ranks preferred a little."""
    def cost(ic):
        i, c = ic
        a = c["w"] / max(1, c["h"])
        return abs(math.log(a / aspect)) + 0.05 * i
    ok = [c for c in cands if c.get("url") and c.get("w") and c.get("h")]
    return min(enumerate(ok), key=cost)[1] if ok else None


def _pexels(query: str, w_in: float, h_in: float, timeout: float) -> dict | None:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return None
    url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
        {"query": query, "per_page": 8, "orientation": _orientation(w_in, h_in)})
    st, body = _http_get(url, {"Authorization": key}, timeout)
    if st != 200:
        log.info("pexels search answered %s", st)
        return None
    try:
        photos = json.loads(body).get("photos") or []
    except ValueError:
        return None
    cands = [{"url": (p.get("src") or {}).get("large2x") or (p.get("src") or {}).get("original"),
              "w": p.get("width"), "h": p.get("height"),
              "credit": f"Photo by {p.get('photographer') or 'unknown'} on Pexels",
              "page": p.get("url") or ""} for p in photos]
    c = _pick(cands, w_in / h_in)
    if not c:
        return None
    st, data = _http_get(c["url"], None, timeout)
    if st != 200 or not data:
        return None
    return {"data": data, "source": "pexels", "license": "Pexels license (https://www.pexels.com/license/)",
            "credit": c["credit"]}


def _unsplash(query: str, w_in: float, h_in: float, timeout: float) -> dict | None:
    key = os.environ.get("UNSPLASH_ACCESS_KEY")
    if not key:
        return None
    orient = {"square": "squarish"}.get(_orientation(w_in, h_in), _orientation(w_in, h_in))
    auth = {"Authorization": f"Client-ID {key}", "Accept-Version": "v1"}
    url = "https://api.unsplash.com/search/photos?" + urllib.parse.urlencode(
        {"query": query, "per_page": 8, "orientation": orient, "content_filter": "high"})
    st, body = _http_get(url, auth, timeout)
    if st != 200:
        log.info("unsplash search answered %s", st)
        return None
    try:
        res = json.loads(body).get("results") or []
    except ValueError:
        return None
    cands = [{"url": (r.get("urls") or {}).get("full") or (r.get("urls") or {}).get("regular"),
              "w": r.get("width"), "h": r.get("height"),
              "credit": f"Photo by {(r.get('user') or {}).get('name') or 'unknown'} on Unsplash",
              "track": (r.get("links") or {}).get("download_location") or ""} for r in res]
    c = _pick(cands, w_in / h_in)
    if not c:
        return None
    st, data = _http_get(c["url"], None, timeout)
    if st != 200 or not data:
        return None
    if c["track"]:                                     # Unsplash asks apps to report each download
        _http_get(c["track"], auth, timeout)
    return {"data": data, "source": "unsplash", "license": "Unsplash license (https://unsplash.com/license)",
            "credit": c["credit"]}


def prompt_for(query: str, w_in: float, h_in: float) -> str:
    return (f"{query.strip()}. A clean, high quality photograph for a business presentation slide, "
            f"{_orientation(w_in, h_in)} frame, natural light, one clear subject; {NO_TEXT}.")


def _generated(query: str, w_in: float, h_in: float, budget: Budget, cfg: dict) -> dict | None:
    prompt = prompt_for(query, w_in, h_in)
    for model in cfg.get("models") or []:
        cost = price_of(model, cfg)
        if not budget.can(cost):
            log.info("picture not generated: %s costs %.4f USD and the budget has %.4f of %.2f USD left",
                     model, cost, budget.cap_usd - budget.spent, budget.cap_usd)
            budget.log.append({"what": f"skipped {model}: over budget", "cost_usd": 0.0, "spent_usd": budget.spent,
                               "t": time.time()})
            continue
        try:
            res = _image_client(model, float(cfg.get("image_timeout_s") or 180)).generate(prompt)
        except Exception as e:                         # noqa: BLE001 - one model failing tries the next
            res = {"status": "not_run", "why": str(e)}
        if res.get("status") == "ok" and res.get("png"):
            budget.add(cost, f"generated {model}: {query[:80]}")
            return {"data": res["png"], "source": "generated", "license": f"generated ({model})",
                    "credit": "", "cost_usd": cost, "model": model}
        log.info("picture model %s did not answer: %s", model, str(res.get("why") or "")[:200])
    return None


# ------------------------------------------------------------------ the cascade
def get(query: str, w_in: float, h_in: float, budget: Budget | None = None, steps=(1, 2, 3, 4),
        library_paths: list | None = None) -> dict | None:
    """The cheapest picture for `query` in a frame of w_in x h_in inches, trying `steps` cheapest first.
    Step 0 in `steps` means the caller chose no picture: None. Without a budget, a fresh one from config holds
    this call (pass the deck's own Budget so the deck cap holds across slides)."""
    q = (query or "").strip()
    if not q or w_in <= 0 or h_in <= 0:
        return None
    cfg = settings()
    budget = budget if budget is not None else Budget(cfg["cap_usd"], cfg["per_image_usd"])
    for step in sorted({int(s) for s in steps or ()}):
        if step == 0:
            return None
        if step == 1:
            hit = _cache_find(q, float(cfg.get("cache_cosine") or 0.9))
            if hit:
                return {"path": finish(hit["file"], w_in, h_in), "source": "cache", "step": 1,
                        "license": hit["license"], "cost_usd": 0.0, "credit": hit["credit"],
                        "origin": hit["origin"], "cosine": hit["cosine"]}
        elif step == 2:
            got = _library(q, library_paths)
            if got:
                return got
        elif step == 3:
            names = [s for s in cfg.get("stock") or [] if s in ("pexels", "unsplash")]
            for name in names:
                got = (_pexels if name == "pexels" else _unsplash)(q, w_in, h_in, float(cfg.get("timeout_s") or 60))
                res = _keep(q, got, w_in, h_in, 3)
                if res:
                    return res
        elif step == 4:
            res = _keep(q, _generated(q, w_in, h_in, budget, cfg), w_in, h_in, 4)
            if res:
                return res
    return None


def _keep(query: str, got: dict | None, w_in: float, h_in: float, step: int) -> dict | None:
    """File new bytes in the cache, index them under the query, and finish them to the frame."""
    if not got:
        return None
    try:
        orig = _store(got["data"])
    except Exception as e:                             # noqa: BLE001 - not a picture: the next step runs
        log.info("picture from %s is not readable: %s", got.get("source"), e)
        return None
    cost = float(got.get("cost_usd") or 0.0)
    _remember(query, orig, got["source"], got["license"], got.get("credit") or "", cost, got.get("model") or "")
    return {"path": finish(orig, w_in, h_in), "source": got["source"], "step": step, "license": got["license"],
            "cost_usd": cost, "credit": got.get("credit") or ""}


# ------------------------------------------------------------------ finishing
def _saliency(gray) -> "object":
    """Edge energy: absolute gradients of a small grey copy, lightly blurred, with a weak pull to the centre."""
    import numpy as np
    a = np.asarray(gray, dtype=np.float32)
    e = np.zeros_like(a)
    e[:, 1:] += np.abs(np.diff(a, axis=1))
    e[1:, :] += np.abs(np.diff(a, axis=0))
    k = 3                                              # box blur so one hard edge does not decide the crop
    c = np.cumsum(np.cumsum(np.pad(e, ((k + 1, k), (k + 1, k)), mode="edge"), axis=0), axis=1)
    e = (c[2 * k + 1:, 2 * k + 1:] - c[:-2 * k - 1, 2 * k + 1:] - c[2 * k + 1:, :-2 * k - 1]
         + c[:-2 * k - 1, :-2 * k - 1]) / float((2 * k + 1) ** 2)
    h, w = e.shape
    yy, xx = np.mgrid[0:h, 0:w]
    prior = 1.0 - 0.3 * (((xx - w / 2) / max(1, w / 2)) ** 2 + ((yy - h / 2) / max(1, h / 2)) ** 2) / 2
    return e * prior


def crop_box(im, aspect: float) -> tuple[int, int, int, int]:
    """The largest box of `aspect` (width / height) inside the picture that holds the most edge energy."""
    import numpy as np
    W, H = im.size
    if abs(W / H - aspect) < 1e-3:
        return 0, 0, W, H
    small = im.convert("L")
    s = 256 / max(W, H)
    sw, sh = max(1, round(W * s)), max(1, round(H * s))
    sal = _saliency(small.resize((sw, sh)))
    if W / H > aspect:                                 # too wide: slide a full height window along x
        cw = max(1, min(W, round(H * aspect)))
        prof = sal.sum(axis=0)
        win = max(1, round(cw * s))
        cs = np.concatenate([[0.0], np.cumsum(prof)])
        sums = cs[win:] - cs[:-win] if win < len(cs) else np.array([cs[-1]])
        x = int(round(int(np.argmax(sums)) / s))
        x = min(max(0, x), W - cw)
        return x, 0, x + cw, H
    ch = max(1, min(H, round(W / aspect)))             # too tall: slide a full width window along y
    prof = sal.sum(axis=1)
    win = max(1, round(ch * s))
    cs = np.concatenate([[0.0], np.cumsum(prof)])
    sums = cs[win:] - cs[:-win] if win < len(cs) else np.array([cs[-1]])
    y = int(round(int(np.argmax(sums)) / s))
    y = min(max(0, y), H - ch)
    return 0, y, W, y + ch


def target_px(w_in: float, h_in: float, max_px: int = 2400) -> tuple[int, int]:
    """Twice the frame at 96 dpi, the longest side capped at max_px."""
    w, h = 2 * w_in * DPI, 2 * h_in * DPI
    k = min(1.0, max_px / max(w, h))
    return max(1, round(w * k)), max(1, round(h * k))


def finish(path, w_in: float, h_in: float) -> Path:
    """The picture fitted to its frame: cropped to the frame's aspect where the edge energy is (saliency), resized
    to twice the frame at 96 dpi (longest side at most 2400 px), saved as JPEG quality 85, or PNG when it has
    transparency, with EXIF and every other metadata block removed. Written once under kb.cache_dir()/pictures."""
    from PIL import Image, ImageOps
    src = Path(path)
    data = src.read_bytes()
    max_px = int(settings().get("max_px") or 2400)
    tw, th = target_px(w_in, h_in, max_px)
    key = I.content_id(data + f"|{tw}x{th}|v1".encode())
    out_dir = root() / "finished" / key[:2]
    for ext in (".jpg", ".png"):
        if (out_dir / f"{key}{ext}").is_file():
            return out_dir / f"{key}{ext}"
    with Image.open(io.BytesIO(data)) as im0:
        im0.load()
        icc = im0.info.get("icc_profile")
        im = ImageOps.exif_transpose(im0)
    alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
    im = im.convert("RGBA" if alpha else "RGB")
    if alpha and im.getchannel("A").getextrema()[0] >= 255:
        alpha = False
        im = im.convert("RGB")
    if icc:                                            # colours to sRGB before the profile is dropped
        try:
            from PIL import ImageCms
            prof = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            im = ImageCms.profileToProfile(im, prof, ImageCms.createProfile("sRGB"),
                                           outputMode=im.mode) or im
        except Exception as _swx:                              # noqa: BLE001 - an unreadable profile is dropped as is
            swallowed(_swx, "forge.assets.pictures.icc")
    im = im.crop(crop_box(im, tw / th)).resize((tw, th), Image.LANCZOS)
    clean = Image.new(im.mode, im.size)                # fresh image: no EXIF, XMP, ICC or text chunks carried over
    clean.paste(im)
    buf = io.BytesIO()
    if alpha:
        clean.save(buf, "PNG", optimize=True)
        ext = ".png"
    else:
        clean.save(buf, "JPEG", quality=85, optimize=True)
        ext = ".jpg"
    out = out_dir / f"{key}{ext}"
    _write(out, buf.getvalue())
    return out
