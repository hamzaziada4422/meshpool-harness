"""What the deck viewer needs besides the slide pictures (GET /api/deck-info):

- sigs: one short signature per slide, so a revised deck redraws only the slides that changed;
- alternatives: the other ways to show a slide (slides.json of the job that made the deck), at most two each;
- sources: for each slide, its figures and where each came from, read from the deck's provenance file and the job's
  fact sheet. Both files sit in the job's own folder (meshpool's data, never the user's folder) and are only believed
  when the engine signed them for this very deck (engines/forge/integrity.py). A deck the person changed by hand
  since, or one with no signed file, gets no sources rather than wrong ones.

Everything here is read-only and never raises: the viewer simply shows less."""
from __future__ import annotations

import hashlib
import json
import posixpath
import re
import sys
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from meshpool_harness.ui import previews as PV


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


MAX_FIGURES = 40                      # per slide


# ------------------------------------------------------------------ per-slide signatures
def slide_sigs(p: Path) -> tuple[list[str], float]:
    """(one signature per slide of a .pptx: its XML and the charts, pictures and tables it draws, in slide order;
    the slides' width over height)."""
    try:
        with zipfile.ZipFile(p) as z:
            names = set(z.namelist())
            rels = _rels(z, "ppt/_rels/presentation.xml.rels")
            pres = z.read("ppt/presentation.xml").decode("utf-8", "replace")
            order = re.findall(r'<p:sldId\b[^>]*\br:id="([^"]+)"', pres)
            sz = re.search(r'<p:sldSz\b[^>]*\bcx="(\d+)"[^>]*\bcy="(\d+)"', pres)
            ratio = round(int(sz.group(1)) / int(sz.group(2)), 4) if sz and int(sz.group(2)) else 0
            out = []
            for rid in order[:PV.MAX_PAGES]:
                target = rels.get(rid)
                if not target:
                    out.append("")
                    continue
                part = posixpath.normpath(posixpath.join("ppt", target))
                h = hashlib.sha1()
                for name in [part] + [posixpath.normpath(posixpath.join(posixpath.dirname(part), t))
                                      for t in _rels(z, f"{posixpath.dirname(part)}/_rels/{posixpath.basename(part)}.rels").values()
                                      if "notesSlide" not in t and "slideLayout" not in t]:
                    if name in names:
                        h.update(name.encode())
                        h.update(z.read(name))
                out.append(h.hexdigest()[:12])
            return out, ratio
    except (OSError, KeyError, ValueError, ZeroDivisionError, zipfile.BadZipFile):
        return [], 0


def _rels(z: zipfile.ZipFile, name: str) -> dict:
    try:
        xml = z.read(name).decode("utf-8", "replace")
    except KeyError:
        return {}
    out = {}
    for m in re.finditer(r"<Relationship\b([^>]*)/?>", xml):
        a = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        if a.get("Id") and a.get("Target") and a.get("TargetMode") != "External":
            out[a["Id"]] = a["Target"]
    return out


# ------------------------------------------------------------------ the job that made a deck
def _job_for(chat: str, name: str) -> tuple[Path, Path] | None:
    """(job folder, the deck in it) of the newest slides job of this chat that made a deck called `name`."""
    from meshpool_harness.agent import office_jobs as OJ
    base = OJ.scratch_root(chat)
    if not chat or not base.is_dir():
        return None
    for d in sorted((x for x in base.iterdir() if x.is_dir() and "-slides-" in x.name), key=lambda x: x.name, reverse=True):
        try:
            idx = json.loads((d / "preview" / "index.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        deck = Path(str(idx.get("deck") or ""))
        names = {deck.name}
        try:
            names |= {Path(str(f)).name for f in json.loads((d / "delivered.json").read_text(encoding="utf-8")).get("files") or []}
        except (OSError, ValueError):
            pass
        if name in names:
            if not deck.is_file():
                deck = next((f for f in d.glob("*.pptx")), deck)
            return d, deck
    return None


# ------------------------------------------------------------------ what a fact says about where it came from
_FILE = re.compile(r"[^\s,;()]+\.(?:xlsx|xlsm|xls|csv|tsv|pdf|docx?|pptx?|txt|md|json|html?)\b", re.I)


def _plain(s) -> str:
    return " ".join(str(s or "").split())


def _where(fact: dict) -> str:
    bits = []
    for k, lab in (("sheet", "sheet"), ("page", "page"), ("cell", "cell"), ("where", "")):
        v = _plain(fact.get(k))
        if v:
            bits.append(f"{lab} {v}".strip() if lab and not re.match(r"(?i)(sheet|page|p\.|cell)", v) else v)
    return ", ".join(bits)


def source_of(fact: dict | None, prov_id: str = "") -> dict:
    """{"kind": "file"|"web"|"calc"|"unknown", "name", "where", "url", "label"}: plain words for the viewer."""
    if not isinstance(fact, dict):
        if prov_id == "calc":
            return {"kind": "calc", "name": "Worked out by meshpool from the other figures", "where": "", "url": "", "label": ""}
        return {"kind": "unknown", "name": "", "where": "", "url": "", "label": ""}
    text = _plain(fact.get("text"))
    label = re.sub(r"\s*\([^()]*\)\s*$", "", text)[:160]
    link = next((str(fact.get(k)) for k in ("url", "source", "link") if str(fact.get(k) or "").lower().startswith(("http://", "https://"))), "")
    if link:
        host = urlparse(link).netloc.removeprefix("www.")
        return {"kind": "web", "name": host or link[:80], "where": _plain(fact.get("title") or fact.get("company")), "url": link[:300], "label": label}
    name = _plain(fact.get("source_file") or fact.get("file"))
    if not name and isinstance(fact.get("source"), str) and _FILE.search(fact["source"]):
        name = _FILE.search(fact["source"]).group(0)
    where = _where(fact)
    tail = re.search(r"\(([^()]*)\)\s*$", text)
    if tail and not name:
        parts = [x.strip() for x in re.split(r"[,;]", tail.group(1)) if x.strip()]
        first = next((x for x in parts if re.search(r"\.(?:xlsx|xlsm|xls|csv|tsv|pdf|docx?|pptx?|txt|md|json|html?)$", x, re.I)), "")
        if first:
            name = first
            where = where or ", ".join(x for x in parts if x != first)
    if not name and tail and re.match(r"(?i)\s*(?:p\.|pp\.|page|sheet|table|note|section|row|cell)", tail.group(1)):
        where = where or _plain(tail.group(1))
    if name:
        return {"kind": "file", "name": name[:120], "where": where[:120], "url": "", "label": label}
    if fact.get("agent_asserted"):
        return {"kind": "unknown", "name": "", "where": "", "url": "", "label": label}
    if isinstance(fact.get("source"), str) and fact["source"].strip() and not re.match(r"(?i)^\s*[a-z][a-z0-9+.-]*:", fact["source"]):
        return {"kind": "file", "name": _plain(fact["source"])[:120], "where": where[:120], "url": "", "label": label}
    return {"kind": "unknown", "name": "", "where": where[:120], "url": "", "label": label}


def _facts(job: Path, deck: Path) -> dict:
    """The job's fact sheet by id, only when an engine signed it for this deck (else {}: the sources say so)."""
    from engines.forge import integrity as IG
    f = IG.sidecar_path(deck, "facts") or (job / "facts.json" if (job / "facts.json").is_file() else None)
    if f is None:
        return {}
    ok = IG.trusted(f, deck)
    try:
        data = json.loads(Path(f).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    data = data.get("facts", data) if isinstance(data, dict) else data
    out = {str(x.get("id")): x for x in data if isinstance(x, dict) and x.get("id")} if isinstance(data, list) else {}
    return out if ok else {"_untrusted": True}


def _sources(job: Path, deck: Path) -> tuple[dict, str]:
    """({"3": [{"figure", "label", "kind", "name", "where", "url"}]}, state): state is "ok", "none" (no provenance
    file) or "unsigned" (not signed for this deck)."""
    from engines.forge import integrity as IG
    pf = IG.sidecar_path(deck, "provenance")
    if pf is None:
        return {}, "none"
    if not IG.trusted(pf, deck):
        return {}, "unsigned"
    try:
        slides = (json.loads(Path(pf).read_text(encoding="utf-8")) or {}).get("slides") or {}
    except (OSError, ValueError, AttributeError):
        return {}, "none"
    facts = _facts(job, deck)
    trusted_facts = not facts.get("_untrusted")
    out: dict = {}
    for n, items in (slides.items() if isinstance(slides, dict) else []):
        rows, seen = [], set()
        for it in items if isinstance(items, list) else []:
            if not isinstance(it, dict):
                continue
            fig, pid = _plain(it.get("text"))[:60], _plain(it.get("prov"))[:20]
            if not fig or (fig, pid) in seen:
                continue
            seen.add((fig, pid))
            src = source_of(facts.get(pid) if trusted_facts else None, pid)
            rows.append({"figure": fig, **src})
            if len(rows) >= MAX_FIGURES:
                break
        if rows:
            out[str(n)] = rows
    return out, "ok"


# ------------------------------------------------------------------ the one answer
def info(chat: str, root: str, rel: str) -> dict:
    """{"sigs": [...], "alternatives": {...}, "sources": {...}, "sources_state": "ok"|"none"|"unsigned"|"changed"|"no_job"}."""
    p = PV.resolve(root, rel)
    sigs, ratio = slide_sigs(p) if p.suffix.lower() in (".pptx", ".pptm", ".ppsx", ".potx") else ([], 0)
    out: dict = {"sigs": sigs, "ratio": ratio, "alternatives": {}, "sources": {}, "sources_state": "no_job"}
    try:
        if str(Path(__file__).resolve().parents[2]) not in sys.path:
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        job = _job_for(chat, p.name)
        if not job:
            return out
        from engines.forge import integrity as IG
        from meshpool_harness.agent import office_jobs as OJ
        d, deck = job
        out["alternatives"] = OJ.slide_alternatives(chat, d.name)
        if not deck.is_file() or IG._sha(deck) != IG._sha(p):
            out["sources_state"] = "changed"                 # the file is not the one the job made: never wrong sources
            return out
        out["sources"], out["sources_state"] = _sources(d, deck)
    except Exception as _e:  # noqa: BLE001 - the viewer shows less, never an error
        swallowed(_e, "ui.deck_info.info")
    return out
