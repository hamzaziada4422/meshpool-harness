"""Every model call as one JSON line, for tracing a run end to end (prompt, reply, stage, time, tokens).

Off unless MH_LLM_TRACE names a file. Local only: nothing is sent anywhere. The request's messages and the reply are
written as they went over the wire (no key or header is ever part of them). Used to find the stage where a deck or a
model loses quality before changing the stage, not after (deck bench, Dec 2026). The lines load as Langfuse-style
generations: name (the task id, which names the stage), model, input, output, usage, start and end time.
"""
from __future__ import annotations

import json
import os
import threading
import time

_LOCK = threading.Lock()


def path() -> str:
    return os.environ.get("MH_LLM_TRACE", "").strip()


def record(*, task_id: str, role: str, model: str, messages, reply: dict | None, started: float,
           extra: dict | None = None) -> None:
    p = path()
    if not p:
        return
    try:
        ch = ((reply or {}).get("choices") or [{}])[0]
        msg = ch.get("message") or {}
        line = {"name": task_id or "", "role": role, "model": model, "start": round(started, 3),
                "end": round(time.time(), 3), "input": messages,
                "output": {"content": msg.get("content"), "tool_calls": msg.get("tool_calls"),
                           "reasoning": msg.get("reasoning_content")},
                "finish": ch.get("finish_reason"), "usage": (reply or {}).get("usage"),
                "params": {k: v for k, v in (extra or {}).items() if k in ("response_format", "max_completion_tokens")}}
        with _LOCK, open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, default=str, ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001 - a trace that cannot be written never breaks the call
        try:
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "core.llm_trace.record")
        except ImportError:
            pass
