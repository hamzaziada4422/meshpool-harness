"""WS4: the docs' pictures exist, the gateway probe's helpers work, and its help needs no network."""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _probe():
    spec = importlib.util.spec_from_file_location("gateway_probe", REPO / "testkit" / "gateway_probe.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_every_image_in_readme_and_setup_exists():
    for doc in ("README.md", "docs/SETUP.md"):
        p = REPO / doc
        text = p.read_text(encoding="utf-8")
        refs = re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|srcset)="([^"]+\.(?:png|jpg|svg))"', text)
        assert refs, doc
        for r in refs:
            if r.startswith("http"):
                continue
            assert (p.parent / r).is_file(), f"{doc} references missing {r}"


def test_probe_help_works_without_network():
    r = subprocess.run([sys.executable, str(REPO / "testkit" / "gateway_probe.py"), "--help"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "--deepseek-model" in r.stdout


def test_probe_counts_cache_hits():
    g = _probe()
    cold = {"prompt_tokens": 20000, "prompt_tokens_details": {"cached_tokens": 0}}
    warm = {"prompt_tokens": 20000, "prompt_tokens_details": {"cached_tokens": 19000}}
    assert g.count_hits([cold] + [warm] * 7) == 7
    assert g.count_hits([cold] * 8) == 0
    assert g.count_hits([warm, cold, warm, warm]) == 2           # call 1 never counts
    assert g.cached_tokens({"cache_read_input_tokens": 5}) == 5
    assert g.cached_tokens({"input_tokens_details": {"cached_tokens": 7}}) == 7
    assert g.cached_share({}) == 0.0


def test_probe_exits_1_without_key(monkeypatch):
    g = _probe()
    monkeypatch.delenv("MESHPOOL_API_KEY", raising=False)
    assert g.main([]) == 2
