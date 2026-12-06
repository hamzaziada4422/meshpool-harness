"""Check the meshpool gateway's caching and billing, with a real key. Run it yourself; the tests never do.

  MESHPOOL_API_KEY=... MESHPOOL_BASE_URL=https://llm.meshpool.ai/v1 python testkit/gateway_probe.py \\
      --deepseek-model deepseek-v4.1-flash --other-model <model id>

Part 1: the same ~20K-token prompt 8 times, a few seconds apart; prints the cached share of each reply. Exits 1 when
fewer than 6 of calls 2 to 8 hit the cache.
Part 2: billed cost (change in the x-litellm-key-spend header) divided by list cost (prices in
app/meshpool_harness/core/usage.py) for a DeepSeek model and one other model.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEED_HITS = 6


def cached_tokens(usage: dict | None) -> int:
    """Cached prompt tokens from a usage block, in any of the shapes the gateway may use."""
    u = usage or {}
    for path in (("prompt_tokens_details", "cached_tokens"), ("input_tokens_details", "cached_tokens")):
        d = u.get(path[0])
        if isinstance(d, dict) and d.get(path[1]) is not None:
            return int(d[path[1]] or 0)
    for k in ("cache_read_input_tokens", "cached_tokens"):
        if u.get(k) is not None:
            return int(u[k] or 0)
    return 0


def prompt_tokens(usage: dict | None) -> int:
    u = usage or {}
    return int(u.get("prompt_tokens") or u.get("input_tokens") or 0)


def cached_share(usage: dict | None) -> float:
    p = prompt_tokens(usage)
    return cached_tokens(usage) / p if p else 0.0


def count_hits(usages: list, threshold: float = 0.5) -> int:
    """How many of calls 2..N hit the cache (cached share at or above threshold). Call 1 only fills it."""
    return sum(1 for u in usages[1:] if cached_share(u) >= threshold)


def make_prompt(words: int = 15000, seed: str = "probe") -> str:
    """About 20K tokens of stable filler text. The seed keeps one run's prefix apart from another's."""
    return f"[{seed}] " + " ".join(f"item{i % 997} of the quarterly register." for i in range(words // 6 * 2))


def call(base: str, key: str, model: str, prompt: str, timeout: int = 180):
    body = json.dumps({"model": model, "max_tokens": 8, "messages": [{"role": "user", "content": prompt + "\n\nReply with the word ok."}]}).encode()
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=body,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        hdr = {k.lower(): v for k, v in r.headers.items()}
        return json.loads(r.read()), hdr


def spend(hdr: dict):
    try:
        return float(hdr.get("x-litellm-key-spend"))
    except (TypeError, ValueError):
        return None


def list_cost(model: str, usage: dict, base: str) -> float | None:
    sys.path.insert(0, str(ROOT / "app"))
    from meshpool_harness.core import usage as U
    cost, _src = U.cost_of(model, U.normalize(usage), base)
    return cost


def cache_part(base, key, model, n, gap, out=print) -> tuple[list, int]:
    prompt = make_prompt(seed=str(int(time.time())))
    usages = []
    for i in range(n):
        data, _ = call(base, key, model, prompt)
        u = data.get("usage") or {}
        usages.append(u)
        out(f"call {i + 1}: prompt {prompt_tokens(u)} tokens, cached {cached_tokens(u)} ({cached_share(u):.0%})")
        if i < n - 1:
            time.sleep(gap)
    return usages, count_hits(usages)


def cost_part(base, key, model, out=print):
    prompt = make_prompt(3000, seed=model + str(time.time()))
    _, h0 = call(base, key, model, "warm up")
    before = spend(h0)
    data, h1 = call(base, key, model, prompt)
    after = spend(h1)
    lc = list_cost(model, data.get("usage") or {}, base)
    if before is None or after is None or not lc:
        out(f"{model}: no ratio (spend header {before} -> {after}, list cost {lc})")
        return None
    billed = after - before
    out(f"{model}: billed {billed:.6f} / list {lc:.6f} = {billed / lc:.2f}")
    return billed / lc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Probe the meshpool gateway: cache hits and billed versus list cost. "
                                 "Reads MESHPOOL_API_KEY and MESHPOOL_BASE_URL.")
    ap.add_argument("--deepseek-model", default="deepseek-v4.1-flash", help="a DeepSeek model id")
    ap.add_argument("--other-model", default="", help="a second model id for the cost ratio")
    ap.add_argument("--calls", type=int, default=8, help="calls in the cache test (default 8)")
    ap.add_argument("--gap", type=float, default=3.0, help="seconds between calls (default 3)")
    ap.add_argument("--skip-cost", action="store_true", help="only run the cache test")
    a = ap.parse_args(argv)
    key, base = os.environ.get("MESHPOOL_API_KEY", ""), os.environ.get("MESHPOOL_BASE_URL", "")
    if not key or not base:
        print("Set MESHPOOL_API_KEY and MESHPOOL_BASE_URL first.", file=sys.stderr)
        return 2
    _, hits = cache_part(base, key, a.deepseek_model, a.calls, a.gap)
    print(f"cache hits in calls 2 to {a.calls}: {hits} (need {NEED_HITS})")
    if not a.skip_cost:
        for m in [a.deepseek_model] + ([a.other_model] if a.other_model else []):
            cost_part(base, key, m)
    return 0 if hits >= NEED_HITS else 1


if __name__ == "__main__":
    sys.exit(main())
