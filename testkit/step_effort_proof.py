"""Replay the request before each recorded assistant reply, with step effort off and on.

    python3 testkit/step_effort_proof.py chat.json --base https://llm.meshpool.ai/v1 --key-env MESHPOOL_API_KEY

The JSON is a messages array or an object with messages and optional model and tools. Use --model if the file
does not name it. Both runs use the recorded history, so new replies never change the next request.
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from meshpool_harness.agent.compaction import _least_effort  # noqa: E402
from meshpool_harness.core import http, modelcaps as MC  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recording", type=Path)
    parser.add_argument("--base", help="OpenAI-compatible base URL or chat completions URL")
    parser.add_argument("--key-env", help="Name of the environment variable holding the API key")
    parser.add_argument("--model", help="Model to ask")
    args = parser.parse_args(argv)
    record = json.loads(args.recording.read_text(encoding="utf-8"))
    if isinstance(record, list):
        record = {"messages": record}
    messages = record.get("messages") if isinstance(record, dict) else None
    if not isinstance(messages, list) or any(not isinstance(m, dict) or "role" not in m for m in messages):
        parser.error("The recording must contain a messages array.")
    steps = [i for i, m in enumerate(messages) if i and m["role"] == "assistant"]
    if not steps:
        parser.error("The recording must contain at least one assistant reply with a preceding message.")

    ready = bool(args.base and args.key_env)
    key = os.environ.get(args.key_env or "", "").strip() if ready else ""
    calls = 2 * len(steps) if key else 0
    print(f"Replay {len(steps)} recorded steps with step effort off and on. {calls} calls planned.", flush=True)
    if not ready:
        print("Supply --base and --key-env to send requests.")
        return 0
    if not key:
        parser.error("The key environment variable is empty or unset.")
    model = args.model or record.get("model")
    if not model:
        parser.error("Use --model or include a model in the recording.")
    base = args.base.rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None or parsed.query or parsed.fragment:
        parser.error("Use an HTTP or HTTPS address without credentials, a query, or a fragment.")
    url = base if base.endswith("/chat/completions") else base + "/chat/completions"
    common = {"model": model, "stream": False}
    if record.get("tools"):
        common["tools"] = record["tools"]
    low = "low" if _least_effort(SimpleNamespace(base_url=base), model) else ""
    for enabled in (False, True):
        mode = "on" if enabled else "off"
        for step, end in enumerate(steps, 1):
            prefix = messages[:end]
            body = {**common, "messages": prefix}
            effort = MC.step_effort(prefix, low) if enabled else ""
            if effort:
                body["reasoning_effort"] = effort
            req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                         headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
            start = time.perf_counter()
            try:
                with http.open(req, timeout=120) as response:
                    data = json.load(response)
                tokens = (data.get("usage") or {}).get("completion_tokens")
                finish = data["choices"][0].get("finish_reason") or "unknown"
            except HTTPError as e:
                e.close()
                print(f"HTTP {e.code}", file=sys.stderr)
                return 1
            except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
                print("Request failed.", file=sys.stderr)
                return 1
            if type(tokens) is not int or tokens < 0:
                tokens = "unknown"
            if finish not in ("stop", "length", "tool_calls", "function_call", "content_filter"):
                finish = "unknown"
            print(f"{mode} step {step}: {time.perf_counter() - start:.3f} seconds, {tokens} output tokens, finish {finish}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
