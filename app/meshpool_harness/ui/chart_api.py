"""Keeping a chart of a reply (G4). The page draws it (ui/charts.js) and sends the finished picture or page here.

    POST /api/chart/save      {name, png} -> {ok, path, name, size}: the picture, in Downloads
    POST /api/chart/artifact  {chat, name, html} -> {ok, root, path}: a page without script in the chat's folder; it
                              opens in the preview and is listed under Artifacts (made(), read by hub and workbench)
"""
from __future__ import annotations

import base64
import binascii
import json
import re
import tempfile
from pathlib import Path

from meshpool_harness.core import deliver as DL

PNG_MAX, HTML_MAX = 20_000_000, 4_000_000
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)", re.I)


def file_name(name: str, ext: str) -> str:
    """The chart's title as a file name every system takes; never a path."""
    s = re.sub(r"[\x00-\x1f\x7f<>:\"/\\|?*\u200e\u200f\u202a-\u202e\u2066-\u2069]+", " ", str(name or ""))
    s = re.sub(r"\s+", " ", s).strip(" .")
    while len(s.encode("utf-8")) > 150:
        s = s[:-1].rstrip(" .")
    if not s or _RESERVED.fullmatch(s):
        s = "Chart"
    return s + ext


def save(body: dict) -> dict:
    m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]+)", str(body.get("png") or ""))
    if not m or len(m.group(1)) > PNG_MAX * 4 // 3:
        raise ValueError("The picture of the chart could not be made.")
    try:
        data = base64.b64decode(m.group(1), validate=True)
    except (binascii.Error, ValueError):
        data = b""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("The picture of the chart could not be made.")
    with tempfile.TemporaryDirectory(prefix="mh-chart-") as d:
        p = Path(d) / file_name(body.get("name"), ".png")
        p.write_bytes(data)
        try:
            r = DL.save_to_downloads(p)
        except DL.SaveError as e:
            raise ValueError(str(e)) from e
    DL.register([{"abs": str(Path(r["path"]).resolve())}])         # so "Show" can reveal it
    return {"ok": True, **r}


def _list_file(sid: str) -> Path:
    from meshpool_harness.ui import agent_api as A
    return A.SESSIONS / sid / "charts.json"


def made(sid: str) -> list[dict]:
    """The pages made from this chat's charts, as one more turn's changes: [] or [{"changed": [{path, status}]}]."""
    try:
        rows = json.loads(_list_file(sid).read_text(encoding="utf-8"))
        rows = [{"path": str(x), "status": "saved"} for x in rows if isinstance(x, str)]
    except (OSError, ValueError, TypeError):
        return []
    return [{"changed": rows}] if rows else []


def artifact(body: dict) -> dict:
    from meshpool_harness.ui import agent_api as A
    html = str(body.get("html") or "")
    if not html.lstrip().lower().startswith("<!doctype html>") or len(html) > HTML_MAX or re.search(r"<script\b", html, re.I):
        raise ValueError("The page of the chart could not be made.")
    try:
        s = A.get(str(body.get("chat") or ""))
        root = Path(s.workdir).resolve()
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError("Open this chat again, then try once more.") from e
    if not root.is_dir():
        raise ValueError("The folder of this chat is not there any more.")
    data, p = html.encode("utf-8"), root / file_name(body.get("name"), ".html")
    try:
        if not (p.is_file() and not p.is_symlink() and p.read_bytes() == data):         # the same chart again is the same page
            p = DL._unique(root, p.name)
            for q in (root / n for n in _names(str(body.get("chat")))):
                if q.is_file() and not q.is_symlink() and q.parent == root and q.stat().st_size == len(data) and q.read_bytes() == data:
                    p = q
                    break
            else:
                with open(p, "xb") as f:
                    f.write(data)
    except (OSError, DL.SaveError) as e:
        raise ValueError(f"The page could not be saved in this chat's folder: {getattr(e, 'strerror', None) or e}.") from e
    names = _names(str(body["chat"]))
    if p.name not in names:
        _list_file(str(body["chat"])).write_text(json.dumps([*names, p.name][-200:], ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "root": str(root), "path": p.name}


def _names(sid: str) -> list[str]:
    return [c["path"] for t in made(sid) for c in t["changed"]]


def handle_get(path: str, q: dict):
    return 405, {"error": f"{path} takes POST, not GET."}


def handle_post(path: str, body: dict):
    fn = {"/api/chart/save": save, "/api/chart/artifact": artifact}.get(path)
    return (200, fn(body)) if fn and isinstance(body, dict) else (404, {"error": "not found"})
