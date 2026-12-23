"""Send a chat, a reply or a page to someone else: as a file in Downloads (share_read.py says what is in it).

    POST /api/share/save {chat, format: "pdf"|"docx"|"html", reply?, steps?, rich?}   -> {ok, path, name, size, not_inside}
         reply: the event number of the question whose answer is meant; without it the whole chat. steps: the plain names of
         the steps too. rich: {"math": {tex: "<math>"}, "diagrams": {source: {"svg", "png"}}, "formulas": [{tex, display, png, w}]
         (for a PDF; w: its width with letters of 12 points)}, drawn by the page; not trusted.
    POST /api/share/page {root, path, format: "html"|"zip"}   -> {ok, path, name, size, missing: [addresses]}
"""
from __future__ import annotations

import base64
import re
import tempfile
from pathlib import Path

FORMATS = ("pdf", "docx", "html")
NO_PDF = "The PDF could not be made on this computer. Choose Word or web page instead."


def handle_post(path: str, body: dict):
    if not isinstance(body, dict):
        return 400, {"error": "The request could not be read. Try again."}
    if path == "/api/share/save":
        return _save(body)
    if path == "/api/share/page":
        return _page(body)
    return 404, {"error": "not found"}


def file_name(title: str, ext: str) -> str:
    """The title as a file name that every computer takes."""
    s = re.sub("[\\\\/:*?\"<>|\x00-\x1f\u200e\u200f\u202a-\u202e\u2066-\u2069]+", "", str(title or ""))
    s = " ".join(s.split())[:80].strip(" .~")
    if not s or re.fullmatch(r"(?i)(?:con|prn|aux|nul|com\d|lpt\d)", s):
        s = "chat"
    return f"{s}.{ext}"


def _png(url):
    """A picture the page drew, read as a picture, or None."""
    from meshpool_harness.share_read import picture
    m = re.match(r"data:image/png;base64,([A-Za-z0-9+/=]+)$", url if isinstance(url, str) else "")
    try:
        return picture(base64.b64decode(m.group(1))) if m else None
    except ValueError:
        return None


def _rich(raw) -> dict:
    """What the page drew, by its source. Every piece is taken apart later (share_svg.py); a picture is read here."""
    raw = raw if isinstance(raw, dict) else {}
    maths, drawn = raw.get("math"), raw.get("diagrams")
    out = {"math": {str(k).strip(): v for k, v in maths.items() if isinstance(v, str)} if isinstance(maths, dict) else {}, "diagrams": {}, "formulas": {}}
    for f in raw["formulas"] if isinstance(raw.get("formulas"), list) else ():
        try:
            wide = max(1.0, min(float(f["w"]), 4000.0))
            if pic := _png(f.get("png")):
                out["formulas"][str(f["tex"]).strip(), bool(f.get("display"))] = (pic, wide)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    for src, d in drawn.items() if isinstance(drawn, dict) else ():
        if not isinstance(d, dict):
            continue
        out["diagrams"][str(src).strip()] = {"svg": d.get("svg") if isinstance(d.get("svg"), str) else "", "picture": _png(d.get("png"))}
    return out


def _deliver(made: Path) -> dict:
    from meshpool_harness.core import deliver as DL
    r = DL.save_to_downloads(made)
    DL.register([{"abs": str(Path(r["path"]).resolve())}])           # so "Show" can reveal it
    return {"ok": True, **r}


def _save(b: dict):
    from meshpool_harness import share_docx, share_html, share_read
    from meshpool_harness.core.deliver import SaveError
    fmt = b.get("format")
    if fmt not in FORMATS:
        return 400, {"error": "Choose PDF, Word or web page."}
    try:
        doc = share_read.read(b.get("chat"), b.get("reply"), b.get("steps") is True)
        if doc is None:
            return 404, {"error": "That chat is no longer here, so it could not be exported."}
        rich = _rich(b.get("rich"))
        with tempfile.TemporaryDirectory(prefix="share-", ignore_cleanup_errors=True) as tmp:
            made = Path(tmp) / file_name(doc["title"], fmt)
            if fmt == "html":
                made.write_text(share_html.write(doc, rich), encoding="utf-8", errors="replace", newline="\n")
            elif fmt == "docx":
                share_docx.write(doc, rich, made)
            else:
                share_docx.write_pdf(doc, rich, made)
            return 200, {**_deliver(made), "not_inside": doc["not_inside"]}
    except share_docx.NoPdf:
        return 400, {"error": NO_PDF}
    except (share_read.Nothing, SaveError) as e:
        return 400, {"error": str(e)}
    except OSError as e:
        full = getattr(e, "errno", None) in (28, 122)
        return 400, {"error": "Your disk is full, so the file could not be saved. Free some space and try again." if full else
                     "The file could not be written. Try again, or choose another kind of file."}


def _page(b: dict):
    from meshpool_harness import share_page
    from meshpool_harness.core.deliver import SaveError
    if b.get("format") not in ("html", "zip"):
        return 400, {"error": "Choose one file or a zip."}
    try:
        with tempfile.TemporaryDirectory(prefix="share-", ignore_cleanup_errors=True) as tmp:
            made, missing = share_page.make(str(b.get("root") or ""), str(b.get("path") or ""), b["format"], Path(tmp))
            return 200, {**_deliver(made), "missing": missing}
    except (ValueError, SaveError) as e:
        return 400, {"error": str(e)}
    except OSError:
        return 400, {"error": "The page could not be read. Close it in other apps and try again."}
