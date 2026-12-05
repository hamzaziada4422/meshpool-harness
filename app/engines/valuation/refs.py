"""Reference valuations: the user's own examples of the DCF quality they expect, kept on this computer.

A reference is a file the user says "our valuations must look like this": a DCF workbook (.xlsx), a valuation report or
broker note (.pdf, .docx), or a memo (.md, .txt). It is stored under <meshpool home>/valuation_refs/<id>/ with the
text read from it (what the reviewer is shown) and a small meta file. Nothing leaves the computer from here; the
reviewer (review.py) shows that text to the configured model on the same path as every other model call.

With no reference of the user's, the built-in exemplar is used (data/reference_default.md): a synthetic assumption
memo written for this engine, never anyone's document.

    add_reference("Broker DCF ORWE.pdf", label="EFG note style")   # -> id
    references()                                                    # [{id, label, file, chars}]
    texts(limit_chars=6000)                                         # [(label, text)] for the reviewer
    remove_reference(id)
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

EXTS = (".xlsx", ".xlsm", ".pdf", ".docx", ".md", ".txt")
MAX_BYTES = 80_000_000
MAX_CHARS = 60_000
DEFAULT = Path(__file__).with_name("data") / "reference_default.md"


def root() -> Path:
    from meshpool_harness import config as C
    return Path(C.home()) / "valuation_refs"


def _read(p: Path) -> str:
    if p.suffix.lower() in (".md", ".txt"):
        return p.read_text(encoding="utf-8", errors="replace")
    from meshpool_harness import docread
    t = docread.extract(str(p), max_chars=MAX_CHARS)
    return t if isinstance(t, str) else (t.get("text") if isinstance(t, dict) else str(t))


def add_reference(path: str | Path, label: str = "") -> str:
    p = Path(path)
    if p.suffix.lower() not in EXTS:
        raise ValueError(f"a reference must be one of {', '.join(EXTS)}")
    if p.stat().st_size > MAX_BYTES:
        raise ValueError("the reference is too large")
    rid = uuid.uuid4().hex[:12]
    d = root() / rid
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy2(p, d / p.name)
    text = _read(d / p.name)[:MAX_CHARS]
    (d / "text.md").write_text(text, encoding="utf-8")
    (d / "meta.json").write_text(json.dumps({"id": rid, "label": label or p.stem, "file": p.name, "chars": len(text)}),
                                 encoding="utf-8")
    return rid


def references() -> list:
    r = root()
    if not r.is_dir():
        return []
    out = []
    for d in sorted(r.iterdir()):
        m = d / "meta.json"
        if m.is_file():
            try:
                out.append(json.loads(m.read_text(encoding="utf-8")))
            except ValueError:
                continue
    return out


def remove_reference(rid: str) -> bool:
    d = root() / rid
    if d.is_dir() and (d / "meta.json").is_file():
        shutil.rmtree(d)
        return True
    return False


def texts(limit_chars: int = 6000, most: int = 2, model_type: str = "", fetch: bool = False) -> list:
    """[(label, text)] the reviewer studies, in this order: the user's own references (newest last); the model
    library's standard for the company's model type (the patterns mined from the benchmark workbooks and the type's
    specification) with an excerpt of the type's benchmark workbook (downloaded once when fetch, kept on this
    computer); and the synthetic exemplar when the user has added nothing."""
    out = []
    for m in references()[-most:]:
        t = (root() / m["id"] / "text.md")
        if t.is_file():
            out.append((f"user reference: {m['label']}", t.read_text(encoding="utf-8")[:limit_chars]))
    if model_type:
        from . import library as LIB
        out.append((f"model library: {LIB.describe(model_type)['name']}", LIB.standard_text(model_type)))
        title, bench = LIB.benchmark_excerpt(model_type, limit_chars, fetch=fetch)
        if bench:
            out.append((f"benchmark workbook: {title} (cells with their formulas; study the structure, never copy "
                        "its numbers)", bench))
    if not references() and DEFAULT.is_file():
        out.append(("built-in exemplar (synthetic)", DEFAULT.read_text(encoding="utf-8")[:limit_chars]))
    return out
