"""The model library (data/model_library.yaml): which valuation model fits a company, the patterns every model must
follow, and the best free worked example of each type, studied by the reviewer.

    t = model_type("Hotel/Gaming", flags=[])        # "reit"
    spec = describe(t)                              # the type's cash flow, rate, terminal value, drivers, benchmarks
    standard_text(t)                                # the patterns and the type's spec, for the reviewer
    benchmark_excerpt(t)                            # the first benchmark workbook read to text (downloaded once, cached
                                                    # on this computer under valuation_refs/benchmarks)
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

PATH = Path(__file__).with_name("data") / "model_library.yaml"


@lru_cache(maxsize=None)
def library() -> dict:
    return yaml.safe_load(PATH.read_text(encoding="utf-8")) or {}


def model_type(industry: str, flags: list | tuple = ()) -> str:
    """The model type for a company: by industry keywords, else high growth for a loss-maker, else corporate."""
    low = (industry or "").lower()
    for key, t in library()["types"].items():
        if any(k and k in low for k in t.get("keywords") or []):
            return key
    if "loss_making" in [f[0] if isinstance(f, (tuple, list)) else f for f in flags]:
        return "high_growth"
    return "corporate"


def describe(key: str) -> dict:
    return dict(library()["types"].get(key) or library()["types"]["corporate"], key=key)


def standard_text(key: str) -> str:
    t = describe(key)
    pats = "\n".join(f"- {p}" for p in library().get("patterns") or [])
    bm = "; ".join(f"{b['title']} ({b['url']})" for b in t.get("benchmarks") or [])
    return (f"Model type: {t['name']}. Cash flow: {t['cash_flow']}. Discount rate: {t['rate']}. Terminal value: "
            f"{t['terminal']}. Driver schedule: {t['drivers']}. Sensitivities a reviewer expects: "
            f"{', '.join(t.get('sensitivities') or [])}. Benchmarks: {bm}.\n"
            f"Patterns mined from the benchmark workbooks (the specification):\n{pats}")


def _cache_dir() -> Path:
    from . import refs
    return refs.root() / "benchmarks"


def benchmark_excerpt(key: str, limit_chars: int = 7000, fetch: bool = True) -> tuple:
    """(title, text) of the type's first downloadable benchmark, read cell by cell with formulas; ('', '') when it
    cannot be read. The download happens once, through the offline guard, and stays on this computer."""
    for b in describe(key).get("benchmarks") or []:
        if b.get("preview_only"):
            continue
        name = re.sub(r"[^\w.-]+", "_", b["url"].rsplit("/", 1)[-1])
        d = _cache_dir()
        txt = d / (name + ".md")
        if txt.is_file():
            return b["title"], txt.read_text(encoding="utf-8")[:limit_chars]
        if not fetch:
            continue
        try:
            from meshpool_harness import docread
            raw = _download(b["url"])
            d.mkdir(parents=True, exist_ok=True)
            f = d / name
            f.write_bytes(raw)
            t = docread.extract(str(f), max_chars=120_000)
            t = t if isinstance(t, str) else (t.get("text") if isinstance(t, dict) else str(t))
            txt.write_text(t, encoding="utf-8")
            return b["title"], t[:limit_chars]
        except Exception:  # noqa: BLE001 - the next benchmark, then the reviewer works from the spec alone
            continue
    return "", ""


def _download(url: str) -> bytes:
    from meshpool_harness import offline as _OFF
    from meshpool_harness import web as W
    _OFF.require()
    W.check_domain(url)
    st, hdr, body, final = W._get(url, timeout=90, limit=40_000_000, public_only=True)
    if st >= 400 or not body:
        raise RuntimeError(f"HTTP {st} from {url}")
    return body
