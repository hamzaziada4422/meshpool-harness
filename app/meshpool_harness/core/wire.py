"""Stand-alone model transport: any OpenAI-compatible endpoint (chat-completions or Responses API). No eval/ needed.
Env: MESHPOOL_BASE_URL and MESHPOOL_API_KEY (or OPENAI_BASE_URL with OPENAI_API_KEY: providers.key_base/key), MH_WIRE=chat|responses.
A model id's provider prefix (providers.py) sends the call to the ChatGPT sign-in."""
from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

from . import stream as ST
from meshpool_harness.core import http as _mhttp


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


def to_responses(body: dict) -> dict:
    """Chat-completions request -> Responses API request (same content, same order: the prefix stays byte-stable).
    Content parts (text and images) convert as for the ChatGPT sign-in (chatgpt._parts); unlike that endpoint, system
    messages stay in the input and the output limit and temperature are sent."""
    from .chatgpt import _parts
    items = []
    for m in body.get("messages", []):
        role = m.get("role")
        if role == "tool":
            items.append({"type": "function_call_output", "call_id": m.get("tool_call_id", ""),
                          "output": c if isinstance(c := (m.get("content") or ""), str) else json.dumps(c)})
            continue
        if m.get("content"):
            c = m["content"]
            items.append({"role": role, "content": c if isinstance(c, str) else
                          json.dumps(c) if role in ("assistant", "tool") else _parts(c)})
        for c in m.get("tool_calls") or []:
            f = c.get("function", {})
            items.append({"type": "function_call", "call_id": c.get("id", ""), "name": f.get("name", ""),
                          "arguments": f.get("arguments", "{}")})
    # a model that takes max_completion_tokens (the openai profile) was sent 8,192 here whatever it asked for
    out = {"model": body["model"], "input": items,
           "max_output_tokens": body.get("max_tokens") or body.get("max_completion_tokens") or 8192}
    if body.get("prompt_cache_key"):
        out["prompt_cache_key"] = body["prompt_cache_key"]
    if body.get("temperature") is not None:
        out["temperature"] = body["temperature"]
    if body.get("tools"):
        out["tools"] = [{"type": "function", "name": t["function"]["name"],
                         "description": t["function"].get("description", ""),
                         "parameters": t["function"].get("parameters", {})} for t in body["tools"]]
        out["tool_choice"] = body.get("tool_choice", "auto")
    if (body.get("response_format") or {}).get("type") == "json_object":
        out["text"] = {"format": {"type": "json_object"}}
    return out


def from_responses(p: dict) -> dict:
    """Responses API reply -> chat-completions shape the harness expects."""
    text, calls = [], []
    for it in p.get("output", []):
        if it.get("type") == "message":
            text += [c.get("text", "") for c in it.get("content", []) if c.get("type") in ("output_text", "text")]
        elif it.get("type") == "function_call":
            calls.append({"id": it.get("call_id") or it.get("id", ""), "type": "function",
                          "function": {"name": it.get("name", ""), "arguments": it.get("arguments", "{}")}})
    u = p.get("usage") or {}
    cached = (u.get("input_tokens_details") or {}).get("cached_tokens", 0)
    msg = {"role": "assistant", "content": "".join(text) or None}
    if calls:
        msg["tool_calls"] = calls
    # status "incomplete" (incomplete_details.reason max_output_tokens) is a reply cut at the limit: say "length", or the
    # chat ends on half an answer with nothing to tell the user or the continuation logic
    cut = p.get("status") == "incomplete" and (p.get("incomplete_details") or {}).get("reason") in (
        "max_output_tokens", "max_tokens")
    return normalize_reply({"id": p.get("id"), "choices": [{"index": 0, "message": msg,
                                                            "finish_reason": "length" if cut else (
                                                                "tool_calls" if calls else "stop")}],
                            "usage": {"prompt_tokens": u.get("input_tokens", 0),
                                      "completion_tokens": u.get("output_tokens", 0),
                                      "prompt_tokens_details": {"cached_tokens": cached},
                                      "prompt_cache_hit_tokens": cached}})


_THINK_RX = re.compile(r"<(think|thinking|reasoning)>(.*?)</\1>", re.S | re.I)
_CALL_BLOCK_RX = re.compile(r"<tool_call>(.*?)</tool_call>", re.S)
_KIMI_RX = re.compile(r"<\|tool_call_begin\|>\s*(?:functions\.)?([\w.\-]+?)(?::\d+)?\s*<\|tool_call_argument_begin\|>(.*?)<\|tool_call_end\|>", re.S)
_KIMI_SECTION_RX = re.compile(r"<\|tool_calls_section_begin\|>.*?(?:<\|tool_calls_section_end\|>|$)", re.S)
_GLM_ARG_RX = re.compile(r"<arg_key>(.*?)</arg_key>\s*<arg_value>(.*?)</arg_value>", re.S)


def split_think(text: str) -> tuple[str, str]:
    """(answer, reasoning): reasoning a model wrote into its content as <think>...</think> (also <thinking>, <reasoning>),
    a lone closing tag (the opening one was part of the prompt template) or a block that never closed (cut off)."""
    if not text or "<" not in text:
        return text or "", ""
    found = [m.group(2).strip() for m in _THINK_RX.finditer(text)]
    rest = _THINK_RX.sub("", text)
    m = re.search(r"</(?:think|thinking|reasoning)>", rest, re.I)
    if m:                                                # reasoning without an opening tag: everything before it
        found.append(rest[:m.start()].strip())
        rest = rest[m.end():]
    m = re.search(r"<(?:think|thinking|reasoning)>", rest, re.I)
    if m:                                                # never closed: the rest is thinking, the reply was cut off
        found.append(rest[m.end():].strip())
        rest = rest[:m.start()]
    return rest.strip(), "\n\n".join(f for f in found if f)


_FENCE = re.compile(r"^```[\w-]*\s*\n?(.*?)\n?```\s*$", re.S)
_PY_WORDS = {"True": "true", "False": "false", "None": "null"}


def _lenient_text(raw: str) -> str:
    """Arguments text with the slips models make in otherwise complete JSON put right, outside strings only: a code
    fence around it, a comma before a closing bracket, Python's True/False/None, and closing brackets left over after
    the object ended. Nothing is added: text that stops part-way stays incomplete."""
    m = _FENCE.match(raw.strip())
    s = m.group(1) if m else raw
    out: list[str] = []
    depth, in_str, esc, i, n = 0, False, False, 0, len(s)
    while i < n:
        ch = s[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            if depth == 0:                       # a closer after the object ended: '{"a": 1}}'
                i += 1
                continue
            depth -= 1
            j = len(out) - 1                     # a comma before the closer: '{"a": 1,}'
            while j >= 0 and out[j] in " \t\r\n":
                j -= 1
            if j >= 0 and out[j] == ",":
                del out[j]
        elif ch.isalpha():
            j = i
            while j < n and (s[j].isalnum() or s[j] == "_"):
                j += 1
            word = s[i:j]
            out.append(_PY_WORDS.get(word, word))
            i = j
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def repair_arguments(raw: str) -> dict | None:
    """The object in tool-call arguments that are complete but not strict JSON: raw newlines or tabs inside strings
    (DeepSeek writes a multi-line brief that way), a trailing comma, a code fence, Python literals, a stray closing
    brace, or the same call twice. None when the text is not a complete object (a call cut off part-way is never
    completed by guessing)."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    for text in (raw, _lenient_text(raw)):
        vals = _json_objects(text, strict=False)
        if vals and all(isinstance(v, dict) for v in vals):
            merged: dict = {}
            for v in vals:
                merged.update(v)
            return merged
    return _closed_early(raw)


def _closed_early(raw: str, depth: int = 0) -> dict | None:
    """An object closed one brace too early, with the rest of its keys after it: '{"a": {"b": 1}}, "c": 2}'. Edita
    real-model run: two long DCF calls were refused for "Extra data" ('..."price_growth_bear": 0.07}}, "market_file":
    ...'), each costing a round. The keys after the early close are the same object's, so they are added to it; a
    key already there is not overwritten."""
    if depth > 3:
        return None
    for text in (raw, _lenient_text(raw)):
        try:
            obj, end = json.JSONDecoder(strict=False).raw_decode(text.strip())
        except ValueError:
            continue
        rest = text.strip()[end:].strip()
        if not isinstance(obj, dict) or not rest.startswith(","):
            continue
        more = repair_arguments("{" + rest[1:]) if depth == 0 else _closed_early("{" + rest[1:], depth + 1)
        if more is None:
            try:
                more = json.loads("{" + rest[1:].rstrip().rstrip("}") + "}", strict=False)
            except ValueError:
                more = None
        if isinstance(more, dict):
            for k, v in more.items():
                obj.setdefault(k, v)
            return obj
    return None


def arguments_problem(raw) -> tuple[str, str]:
    """(kind, detail) for tool-call arguments that are not a JSON object even after repair_arguments: kind "cut" when
    the text stops part-way (an unclosed string, object or list: the reply was cut off), else "invalid" with the
    parser's message and where it stopped. ("", "") when the arguments are fine."""
    if raw is None or isinstance(raw, dict):
        return "", ""
    s = str(raw)
    try:
        if isinstance(json.loads(s or "{}"), dict):
            return "", ""
        return "invalid", "the arguments are not a JSON object"
    except ValueError as e:
        err = e
    if repair_arguments(s) is not None:
        return "", ""
    depth, in_str, esc = 0, False, False
    for ch in _lenient_text(s):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
    if in_str or depth > 0:
        return "cut", "the text stops before its closing " + ("quote" if in_str else "bracket")
    pos = getattr(err, "pos", None)
    near = s[max(0, pos - 40): pos + 40].replace("\n", "\\n") if isinstance(pos, int) else ""
    return "invalid", f"{getattr(err, 'msg', str(err))} at character {pos}" + (f", near: {near}" if near else "")


def close_arguments(raw) -> dict | None:
    """The arguments of a call that was cut off, as far as they came: every open string, list and object is closed. None
    when nothing can be read. Never for running the call: what it says is only the first part."""
    s = str(raw or "")
    stack, in_str, start, last = [], False, 0, 0           # last: where the last whole member of the outer object ends
    i = 0
    while i < len(s):
        ch = s[i]
        if in_str:
            if ch == "\\":
                i += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str, start = True, i
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack:
            stack.pop()
        elif ch == "," and len(stack) == 1:
            last = i
        i += 1
    if not s.lstrip().startswith("{") or not stack:
        return None
    end = "".join(reversed(stack))
    tries = [s + end]
    if in_str:                                             # an escape cut in two goes: "\\", "\\u00"
        text = re.sub(r"(?<!\\)((?:\\\\)*)\\(?:u[0-9a-fA-F]{0,3})?$", r"\1", s[start + 1:])
        tries = [s[:start + 1] + text + '"' + end]
    if last:
        tries.append(s[:last] + "}")
    for t in tries:
        try:
            v = json.loads(t, strict=False)
        except ValueError:
            continue
        if isinstance(v, dict):
            return v
    return None


def _json_objects(raw: str, strict: bool = True) -> list:
    """Every JSON value in `raw`, one after another ('{"a":1}{"a":1}' is two); [] when it does not parse that way.
    strict=False also takes control characters (a raw newline) inside strings."""
    dec, out, i = json.JSONDecoder(strict=strict), [], 0
    raw = raw.strip()
    while i < len(raw):
        try:
            v, j = dec.raw_decode(raw, i)
        except ValueError:
            return []
        out.append(v)
        i = j
        while i < len(raw) and raw[i] in " \r\n\t,":
            i += 1
    return out


def fix_arguments(a) -> str:
    """Tool-call arguments as the JSON object string every consumer expects: a dict or list is dumped, None or blank
    is {}, a JSON string holding JSON (double encoded) is unwrapped, repeated objects ('{..}{..}', a model that emitted
    the call twice or a stream that restarted) are merged, the same one twice counting once. Text that is not JSON
    (a cut-off call) is returned unchanged: the caller says it was cut off."""
    if a is None:
        return "{}"
    if isinstance(a, (dict, list)):
        return json.dumps(a, ensure_ascii=False)
    if not isinstance(a, str):
        return json.dumps(a, ensure_ascii=False)
    raw = a.strip()
    if not raw or raw in ("null", "None"):
        return "{}"
    vals = _json_objects(raw)
    if not vals:
        fixed = repair_arguments(raw)              # complete but not strict JSON: the call still runs as sent
        return a if fixed is None else json.dumps(fixed, ensure_ascii=False)
    for _ in range(2):                                   # a JSON string that holds the object
        if len(vals) == 1 and isinstance(vals[0], str):
            inner = _json_objects(vals[0])
            if inner:
                vals = inner
    if len(vals) == 1:
        return a if isinstance(vals[0], dict) and _json_objects(a) == vals else json.dumps(vals[0], ensure_ascii=False)
    dicts = [v for v in vals if isinstance(v, dict)]
    if len(dicts) != len(vals):
        return a
    merged: dict = {}
    for d in dicts:
        merged.update(d)
    return json.dumps(merged, ensure_ascii=False)


def _calls_in_text(text: str) -> tuple[str, list]:
    """Tool calls a model wrote as text instead of in tool_calls: <tool_call>{"name":..,"arguments":..}</tool_call>
    (Hermes, Qwen), <tool_call>name<arg_key>k</arg_key><arg_value>v</arg_value></tool_call> (GLM) and Kimi's
    <|tool_call_begin|>functions.name:0<|tool_call_argument_begin|>{..}<|tool_call_end|>. Returns (text without them,
    calls); ([text, []]) when there are none."""
    calls: list = []
    if "<|tool_call_begin|>" in text:
        for m in _KIMI_RX.finditer(text):
            calls.append((m.group(1), m.group(2).strip()))
        text = _KIMI_SECTION_RX.sub("", text)
    if "<tool_call>" in text:
        for m in _CALL_BLOCK_RX.finditer(text):
            body = m.group(1).strip()
            vals = _json_objects(body)
            if vals and isinstance(vals[0], dict):
                d = vals[0]
                f = d.get("function") if isinstance(d.get("function"), dict) else d
                name = f.get("name")
                if name:
                    calls.append((str(name), f.get("arguments", f.get("parameters", {}))))
                continue
            name = re.split(r"[\s<]", body, maxsplit=1)[0]
            if name and _GLM_ARG_RX.search(body):
                calls.append((name, {k.strip(): _glm_value(v) for k, v in _GLM_ARG_RX.findall(body)}))
        text = _CALL_BLOCK_RX.sub("", text)
    out = [{"id": "", "type": "function", "function": {"name": n, "arguments": a}} for n, a in calls if n]
    return (text.strip() if out else text), out


def _glm_value(v: str):
    v = v.strip()
    try:
        return json.loads(v)
    except ValueError:
        return v


def normalize_reply(resp: dict) -> dict:
    """Make a chat-completions reply from any server the shape the harness reads, whatever the model did (in place).
      * <think> blocks in the content move to reasoning_content (they must not reach the user or the next request);
      * content that is a list of parts becomes text; tool calls written as text become tool_calls;
      * every tool call gets a unique id, a name and arguments that are a JSON string (see fix_arguments);
      * finish_reason says tool_calls when there are some (some servers say stop), and stop when a cut says nothing."""
    if not isinstance(resp, dict):
        return resp
    for ch in resp.get("choices") or []:
        m = ch.get("message") if isinstance(ch, dict) else None
        if not isinstance(m, dict):
            continue
        c = m.get("content")
        if isinstance(c, list):
            c = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in c
                        if not isinstance(p, dict) or p.get("type") in (None, "text", "output_text"))
        if isinstance(c, str):
            c, think = split_think(c)
            if think:
                m["reasoning_content"] = (m.get("reasoning_content") or "") + ("\n" if m.get("reasoning_content") else "") + think
            calls = list(m.get("tool_calls") or [])
            if not calls and ("<tool_call>" in c or "<|tool_call_begin|>" in c):
                c, calls = _calls_in_text(c)
            m["content"] = c or None
        else:
            calls = list(m.get("tool_calls") or [])
        seen: set = set()
        fixed = []
        for n, tc in enumerate(calls):
            if not isinstance(tc, dict):
                continue
            f = tc.get("function") if isinstance(tc.get("function"), dict) else {"name": tc.get("name", ""), "arguments": tc.get("arguments")}
            name = str(f.get("name") or "").strip()
            args = fix_arguments(f.get("arguments"))
            if not name and args in ("{}", ""):
                continue
            cid = str(tc.get("id") or "")
            if not cid or cid in seen:
                cid = "call_" + hashlib.md5(f"{n}:{name}:{args}".encode("utf-8", "replace")).hexdigest()[:12]
                while cid in seen:
                    cid += "x"
            seen.add(cid)
            fixed.append({"id": cid, "type": "function", "function": {"name": name, "arguments": args}})
        if fixed:
            m["tool_calls"] = fixed
            if ch.get("finish_reason") in (None, "stop", "end_turn", "function_call"):
                ch["finish_reason"] = "tool_calls"
        else:
            m.pop("tool_calls", None)
            if ch.get("finish_reason") == "tool_calls":
                ch["finish_reason"] = "stop"
    return resp


def is_gateway_blip(status: int, raw) -> bool:
    """The Meshpool gateway sometimes fails its own key lookup under load: 503 'authentication database is temporarily
    unreachable' (type no_db_connection) or a 401 'Authentication Error' for a key that works a second later. Both
    pass on a retry; a key that is really wrong fails the same way three times and the caller then reports it."""
    if status not in (401, 503):
        return False
    t = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw or "")
    return bool(re.search(r"no_db_connection|authentication database|temporarily unreachable|Authentication Error", t, re.I))


def log_usage_line(tag: str, model: str, usage: dict) -> None:
    """The spend guard cannot read Responses usage; write the per-call token line it would have written."""
    path = os.environ.get("MH_USAGE_LOG", "")       # opt-in; never a fixed machine path
    if not path or not os.path.exists(path):
        return
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())},{tag},{model},{usage.get('prompt_tokens', 0)},"
                f"{(usage.get('prompt_tokens_details') or {}).get('cached_tokens', 0)},{usage.get('completion_tokens', 0)}\n")




# ---------------------------------------------------------------- a wall-clock limit for one model call
# The socket timeout bounds each read, not the call: a reply that trickles in keeps a call alive for as long as the
# server likes. A caller that gave up on a call (a reviewer past its limit) left it running in an abandoned thread,
# and paid for it, while the next model was tried. Inside `with deadline(s):` every model call made on this thread
# ends when the time is up: its connection is closed and it raises like a timed-out call, and no retry starts after.
_DL = threading.local()


@contextlib.contextmanager
def deadline(seconds: float):
    prev = getattr(_DL, "at", None)
    at = time.monotonic() + max(0.0, float(seconds))
    _DL.at = at if prev is None else min(prev, at)
    try:
        yield
    finally:
        _DL.at = prev


def time_left() -> float | None:
    """Seconds this thread's deadline leaves, or None when no deadline is set."""
    at = getattr(_DL, "at", None)
    return None if at is None else at - time.monotonic()


def _cut_at_deadline(r, left: float):
    """A timer that closes r's connection when the deadline passes (the blocked read then raises). None: no deadline."""
    def cut():
        t.fired = True                    # what the read raises next is the deadline, whatever its type
        try:
            import socket
            r.fp.raw._sock.shutdown(socket.SHUT_RDWR)
        except Exception:  # noqa: BLE001, S110 - best effort; close() below still ends it
            pass
        try:
            r.close()
        except Exception:  # noqa: BLE001, S110
            pass
    t = threading.Timer(max(0.0, left), cut)
    t.fired = False
    t.daemon = True
    t.start()
    return t


def _first_then_idle(r, idle):
    """Yield SSE lines; after the first one, cut the socket timeout to the idle cutoff."""
    first = True
    for line in r:
        yield line
        if first:
            first = False
            try:
                r.fp.raw._sock.settimeout(idle)
            except Exception as _e:                            # noqa: BLE001 - best effort
                swallowed(_e, "core.wire._first_then_idle")


def _decode_sse_data(data: str) -> list:
    """The JSON values (or the string "[DONE]") one SSE event's data text holds. A server that forgets the blank line
    between events delivers several JSON lines as one event: when the joined text does not decode, try each line."""
    data = data.strip()
    if data == "[DONE]":
        return [data]
    try:
        return [json.loads(data)]
    except ValueError:
        if "\n" not in data:
            return []
    out = []
    for ln in data.split("\n"):
        ln = ln.strip()
        if ln == "[DONE]":
            out.append(ln)
            continue
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def _count_thinking(usage: dict, shown: str) -> dict:
    """A streamed reply's usage with the thinking inside completion_tokens, where every other reply has it. Some gateways
    leave it out of a stream (0 completion tokens for 6,000 of thinking) and bill it all the same, so the cost shown was
    under half of the bill. Which of the two a reply does is read from its own size: more thinking than output says it
    outright, else the count nearer to what the shown text and tool calls take (four bytes a token) is the right one."""
    det = usage.get("completion_tokens_details") if isinstance(usage, dict) else None
    try:
        think, out = int((det or {}).get("reasoning_tokens") or 0), int(usage.get("completion_tokens") or 0)
        total = int(usage.get("total_tokens") or 0)
    except (TypeError, ValueError, AttributeError):
        return usage
    text = len(shown.encode("utf-8", "replace")) / 4
    if think <= 0 or (think <= out and abs(out - text) >= abs(out - think - text)):
        return usage
    return {**usage, "completion_tokens": out + think, **({"total_tokens": total + think} if total else {})}


def sse_to_chat(lines, *, on_text=None, on_reasoning=None, data_idle=None, check=None, room=0, live_calls=None, key="") -> dict:
    """Assemble a streamed chat-completions reply (SSE lines) into the non-streamed response shape: content,
    tool calls (deltas merged by index), reasoning text and the final usage chunk.
    on_text gets the answer text as it arrives (without <think> blocks), on_reasoning the reasoning deltas and the
    think text. data_idle: end the read when only keep-alives arrive for that many seconds. check(): once per line.
    room: the tokens a reply holds here (modelcaps.reply_room): a stream that just closes there was cut at the limit.
    live_calls: a dict that holds the tool calls as they arrive, for a reply that is stopped half-way.
    key: the key of the call, left out of an error's words."""
    from .endpoint import shown
    from .stream import ThinkSplitter, iter_sse
    content, reasoning, usage, finish, rid = [], [], {}, None, None
    calls: dict = live_calls if live_calls is not None else {}
    declined: list = []
    done, plain, events = False, [], 0
    by_index: dict = {}                                  # provider index -> key of the call slot currently using it
    splitter = ThinkSplitter() if (on_text or on_reasoning) else None

    secret = (key, json.dumps(key or "")[1:-1])          # a key with a quote in it reads otherwise in JSON

    def live(c, r):
        if c and on_text:
            on_text(c)
        if r and on_reasoning:
            on_reasoning(r)

    def tee(src):                                        # iter_sse drops non-field lines: keep them for the JSON fallback
        for raw in src:
            line = raw.decode("utf-8", "replace").strip() if isinstance(raw, bytes) else str(raw).strip()
            if len(plain) < 400 and line and not line.startswith(("data", ":", "event:", "id:", "retry:")):
                plain.append(line)                       # a server that ignored stream:true answers with plain JSON
            yield raw

    for _name, data in iter_sse(tee(lines), data_idle=data_idle, check=check):
        events += 1
        for ev in _decode_sse_data(data):
            if ev == "[DONE]":
                done = True
                break
            if not isinstance(ev, dict):
                continue
            if ev.get("error"):                          # an error event after HTTP 200 (overload, rejected request)
                err = ev["error"]
                msg = err.get("message") if isinstance(err, dict) else None
                text = str(msg or (json.dumps(err) if isinstance(err, dict) else err))
                msg = shown(text, len(text) if msg else 300, *secret)
                code = err.get("code") or err.get("status") if isinstance(err, dict) else None
                stated = str(code).isdigit() and 400 <= int(code) < 600
                code = int(code) if stated else 502          # no status given: retried like a server error
                raise RuntimeError(f"meshpool HTTP {code}: {msg}" + ("" if stated else " (an error event in the reply stream)"))
            rid = ev.get("id") or rid
            if ev.get("usage"):
                usage = ev["usage"]
            for ch in ev.get("choices") or []:
                if not isinstance(ch, dict):
                    continue
                if isinstance(ch.get("usage"), dict) and ch["usage"] and not usage:
                    usage = ch["usage"]                  # Moonshot puts the usage inside the choice
                d = ch.get("delta") or {}
                if d.get("content"):
                    content.append(d["content"])
                    if splitter is not None and isinstance(d["content"], str):
                        live(*splitter.feed(d["content"]))
                if isinstance(d.get("refusal"), str):
                    declined.append(d["refusal"])
                rc = d.get("reasoning_content") or (d.get("reasoning") if isinstance(d.get("reasoning"), str) else "")
                if rc:
                    reasoning.append(rc)
                    live("", rc)
                for tc in d.get("tool_calls") or []:
                    if not isinstance(tc, dict):
                        continue
                    f = tc.get("function") or {}
                    tid = tc.get("id")
                    idx = tc.get("index")
                    if idx is None:                      # no index: a new call id starts a new call
                        key = max(calls) if calls else None
                        if key is not None and tid and calls[key]["id"] and calls[key]["id"] != tid:
                            key = None
                    else:
                        key = by_index.get(idx)
                        cur = calls.get(key)
                        if cur is not None and (
                                (tid and cur["id"] and tid != cur["id"])            # another id: another call (W-07)
                                or (f.get("name") and not tid and cur["function"]["name"]
                                    and cur["function"]["arguments"])):             # a name without id after its arguments
                            key = None
                    if key is None:
                        key = max(calls) + 1 if calls else 0
                        calls[key] = {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                    if idx is not None:
                        by_index[idx] = key
                    slot = calls[key]
                    if tid:
                        slot["id"] = tid
                    slot["function"]["name"] += f.get("name") or ""
                    a = f.get("arguments")
                    if a is not None and not isinstance(a, str):         # a server that sends the object, not its text
                        a = json.dumps(a, ensure_ascii=False)
                    slot["function"]["arguments"] += a or ""
                finish = ch.get("finish_reason") or finish
        if done:
            break
    if splitter is not None:
        live(*splitter.flush())
    if not events and plain:                             # not SSE at all: a whole JSON reply (or an error body)
        try:
            whole = json.loads("\n".join(plain))
        except ValueError:
            whole = None
        if isinstance(whole, dict) and whole.get("choices"):
            return normalize_reply(whole)
        if isinstance(whole, dict) and whole.get("error"):
            err = whole["error"]
            msg = (err.get("message") if isinstance(err, dict) else str(err)) or json.dumps(err)
            raise RuntimeError(f"meshpool HTTP 200 but not a model reply: {shown(str(msg), 200, *secret)}")   # a 200: not transient
        raise RuntimeError("meshpool HTTP 200 but not a model reply: " + shown("\n".join(plain), 200, *secret))
    if finish is None and not done and room:             # closed where the room ends: cut there, not a lost connection
        from .modelcaps import _reply_size
        size = _reply_size(usage) or sum(len(str(x)) for x in content + reasoning + [c["function"]["arguments"] for c in calls.values()]) / 4
        finish = "length" if size >= room * 0.7 else None
    if finish is None and not done:                      # closed cleanly mid-reply: do not pass a cut-off reply on
        raise RuntimeError("HTTP 0: the stream ended before the reply was complete"
                           + ("" if events or plain else " (the reply was empty)"))
    msg = {"role": "assistant", "content": "".join(content) or None}
    if "".join(declined).strip():
        msg["refusal"] = "".join(declined)               # why the model declined, in its own words
    if reasoning:
        msg["reasoning_content"] = "".join(reasoning)
    if calls:
        msg["tool_calls"] = [calls[i] for i in sorted(calls)]
    shown = "".join(str(c) for c in content) + "".join(c["function"]["name"] + c["function"]["arguments"] for c in calls.values())
    return normalize_reply({"id": rid, "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                            "usage": _count_thinking(usage, shown)})


class _Attempt(RuntimeError):
    """One HTTP attempt that did not answer 200; carries what the retry loop needs."""
    def __init__(self, status: int, raw: bytes, retry_after: str = ""):
        super().__init__(f"meshpool HTTP {status}: {raw[:300].decode('utf-8', 'replace')}")
        self.status, self.raw, self.retry_after = status, raw, retry_after


def _cut_json(raw: bytes) -> bool:
    """Whether a reply body starts as JSON but does not parse: cut off on the way."""
    if raw[:1] not in (b"{", b"["):
        return False
    try:
        json.loads(raw.decode("utf-8", "replace"))
        return False
    except ValueError:
        return True


class SimpleLedger:
    """Minimal drop-in for eval.ledger.Ledger when the harness is installed on its own."""
    kind = ""                # class defaults: an instance made without __init__ still reads the address itself
    api_version = ""

    def __init__(self, phase: str = "run"):
        from meshpool_harness import providers as PV    # an OpenAI key only ever goes with OPENAI_BASE_URL
        self.base_url, self.api_key = PV.key_base(), PV.key()
        self.kind, self.api_version = "", ""            # "": read from the base address (or the saved setting)

    def chat(self, *, max_tokens=8192, extra=None, **kw):
        """One call; a reasoning model that spends the whole output limit thinking and answers nothing (empty
        content, no tool call, finish_reason length) is asked once more: with a limit three times as large, or, where the
        endpoint gives no more than that, with little thinking. That it does so is remembered, so its next calls start
        with the room (modelcaps.output_room)."""
        from meshpool_harness import providers as PV
        from meshpool_harness.core import modelcaps as MC
        base, model = getattr(self, "base_url", ""), kw.get("model", "")
        max_tokens = MC.output_room(base, model, max_tokens)
        out = self._chat(max_tokens=max_tokens, extra=extra, **kw)
        try:
            ch = out["choices"][0]
            m = ch["message"]
            if PV.split(model)[0] != "chatgpt":
                ch["finish_reason"] = MC.reply_end(base, PV.split(model)[1], max_tokens, out)     # cut, and does not say so
            empty = ch.get("finish_reason") == "length" and not (m.get("content") or "").strip() and not m.get("tool_calls")
        except (KeyError, IndexError, TypeError, AttributeError):
            empty = False
        full = MC.reply_room(base, model)
        if empty and (max_tokens >= 24000 or 0 < full <= max_tokens):
            caps = MC.resolve(base, model)
            if caps.reasoning == "effort" and caps.efforts:      # no larger reply to be had: the same call with little thinking
                from meshpool_harness.core import usage
                usage.record(model, out.get("usage"), base=base, extra={"retry": "empty_reply"})
                return self._chat(max_tokens=max_tokens, extra={**(extra or {}), "reasoning_effort": caps.efforts[0]}, **kw)
        elif empty and 0 < max_tokens < 24000:
            from meshpool_harness.core import usage   # the caller records the reply it gets; this one is billed too
            usage.record(model, out.get("usage"), base=base, extra={"retry": "empty_reply"})
            if max_tokens >= 100:
                MC.learn(base, model, thinks_long=True)
            ex = dict(extra or {})
            for k in ("max_completion_tokens",):
                if ex.get(k):
                    ex[k] = min(32000, int(ex[k]) * 3)
            return self._chat(max_tokens=min(32000, max_tokens * 3), extra=ex, **kw)
        return out

    def _chat(self, *, model, messages, profile="deepseek", task_id="", role="worker", job_id="", max_tokens=8192,
               temperature=None, extra=None, timeout=600, retries=2, key_only=False, side=False, **_):
        body = {"model": model, "messages": messages, "max_tokens": max_tokens}
        if temperature is not None:
            body["temperature"] = temperature
        body.update(extra or {})
        mode = os.environ.get("MH_SCRUB_PERSONAL", "").strip()
        if mode != "0" and isinstance(body.get("messages"), list):
            from meshpool_harness.redact import scrub_messages     # default and "1": all personal data; "2": SSNs and card numbers only; "0": off
            body["messages"] = scrub_messages(body["messages"], "sensitive" if mode == "2" else "all")
        if body.get("max_completion_tokens"):            # the profile asked for the newer parameter name
            body.pop("max_tokens", None)
        if os.environ.get("MH_CACHE_KEY") == "1" and task_id:
            root = task_id.split("-esc")[0]
            from meshpool_harness.core import modelcaps as _MC   # fields this endpoint refused for this model before
            gone = _MC.refused(self.base_url, model)
            for k in ("prompt_cache_key", "user"):
                if k not in gone:
                    body[k] = root
        wire = os.environ.get("MH_WIRE", "chat")
        from meshpool_harness import providers as PV
        prov, body["model"] = PV.split(body["model"])    # the model's provider decides where the call goes
        if prov == "chatgpt" and not key_only:           # the user's ChatGPT sign-in (core/chatgpt.py); key_only: the check
            #                                                tests the key endpoint, whatever the settings say
            from meshpool_harness.core import chatgpt as CG
            out = from_responses(CG.chat(body, task_id=task_id, idle=int(os.environ.get("MH_STREAM_IDLE_S", "120"))))
            log_usage_line(task_id, body["model"], out["usage"])
            return out
        base_url, api_key = self.base_url, self.api_key
        from meshpool_harness.core import modelcaps as _MCR
        room = _MCR.reply_room(base_url, body["model"])
        # Streaming by default: a long generation keeps flowing and only a stall is cut off. A non-streamed call
        # waits up to 600 s per attempt, and a stalled upstream can sink a 20-minute engine run (seen live).
        anthropic = PV.wire_for(base_url) == "anthropic"           # an Anthropic-style key endpoint: Messages API
        stream = os.environ.get("MH_STREAM", "1") == "1" and (wire == "chat" or anthropic)
        if wire == "chat":
            from meshpool_harness.core import modelcaps as _MR
            body["messages"] = ST.prepare_messages(body.get("messages") or [],
                                                   _MR.resolve(self.base_url, body["model"]).keep_reasoning == "all")
        if stream:
            body["stream"] = True
            if not anthropic:
                body["stream_options"] = {"include_usage": True}
            # a Claude model may think for minutes while the wire carries only keep-alives (the deck storyline timed out at
            # 120 s, 8 Dec 2026), so its defaults are longer on every path: chat, sheets, docs, decks. The env still wins.
            _claude = str(body.get("model") or "").lower().startswith(("claude", "anthropic"))
            idle = int(os.environ.get("MH_STREAM_IDLE_S", "180" if _claude else "60"))
            timeout = int(os.environ.get("MH_STREAM_FIRST_S", "300" if _claude else "120"))   # longer wait for the first token
        from meshpool_harness.core import endpoint as EP
        extra_h = {"X-Harness-Task-Id": task_id,
                   **({"session_id": task_id.split("-esc")[0]}
                      if os.environ.get("MH_SESSION_HEADERS") == "1" and task_id else {})}
        if anthropic:
            from meshpool_harness.core import anthropic_wire as AW
            url, hdrs = f"{base_url}/messages", AW.headers(api_key)
            body = AW.to_request(body)
            if stream:
                body["stream"] = True
        else:                                              # every other provider: core/endpoint.py decides URL and key header
            if wire == "responses":
                body = to_responses(body)
            url, body, hdrs = EP.chat_request(base_url, api_key, body, kind=self.kind, api_version=self.api_version,
                                              path="responses" if wire == "responses" else "chat")
            hdrs = PV.custom_auth(hdrs, base_url, api_key)  # a header and scheme the user set for this endpoint
        req = urllib.request.Request(url, data=ST.encode_body(body), method="POST",
                                     headers={**hdrs, "Content-Type": "application/json",
                                              **({"Accept": "text/event-stream"} if stream else {}), **extra_h})
        status, raw, retry_after, sse_reply = 0, b"", "", False
        gw_tries = 0
        attempt = 0
        from meshpool_harness.core import gateway as GW
        model = body.get("model", "")

        def probe():
            from meshpool_harness.agent.core import _probe_once
            return _probe_once(base_url, api_key, model, timeout=timeout)

        def send_once():
            """One HTTP attempt. A reply other than 200 raises _Attempt, so the gate counts it as a failed call and
            the retry loop below reads the status from it."""
            nonlocal sse_reply
            st, rw, ra = 0, b"", ""
            left = time_left()
            if left is not None and left <= 0:
                raise _Attempt(0, b"timed out: the call's time limit passed", "")
            cutter = None
            try:
                with EP.urlopen(req, timeout if left is None else max(1.0, min(timeout, left))) as r:
                    if left is not None:
                        cutter = _cut_at_deadline(r, time_left() or 0.0)
                    st = r.status
                    sse_reply = stream and st == 200 and (
                        not anthropic or "event-stream" in (r.headers.get("Content-Type") or "").lower())
                    if sse_reply:
                        lines = _first_then_idle(r, idle)
                        if anthropic:
                            asm = AW.StreamAssembler()
                            for ev_name, ev_data in ST.iter_sse(lines, data_idle=timeout):
                                asm.feed(ev_name, ev_data)
                            rw = json.dumps(asm.result()).encode()
                        else:
                            rw = json.dumps(sse_to_chat(lines, data_idle=timeout, key=api_key, **({"room": room} if room else {}))).encode()
                    else:
                        rw = ST.read_body(r, timeout)
            except urllib.error.HTTPError as e:
                rw, st = e.read(), e.code
                ra_s = ST.retry_after_seconds(getattr(e, "headers", None))
                ra = f" [retry-after: {ra_s:g}]" if ra_s is not None else ""
            except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException, OSError,
                    ValueError, AttributeError) as e:   # ValueError/AttributeError: read on a response the deadline closed
                late = time_left() is not None and (time_left() or 0) <= 0
                rw = (b"timed out: the call's time limit passed" if late
                      else f"timed out or connection lost: {_mhttp.explain(e, url)}".encode())
                st = 0   # HTTPException: IncompleteRead
            except Exception:  # noqa: BLE001 - only when the deadline cut the stream; anything else propagates
                if not (cutter is not None and cutter.fired):
                    raise
                rw, st = b"timed out: the call's time limit passed", 0   # the stream parser saw its socket closed
            finally:
                if cutter is not None:
                    cutter.cancel()
            if st != 200:
                raise _Attempt(st, rw, ra)
            return st, rw, ra

        while True:
            try:
                status, raw, retry_after = GW.call(base_url, api_key, model, send_once, probe=probe,
                                                   recover_s=0 if side else None)   # a side call never waits out an outage
            except _Attempt as a:
                status, raw, retry_after = a.status, a.raw, a.retry_after
            if status == 200 and _cut_json(raw) and attempt < retries:
                attempt += 1                             # a reply cut off mid-JSON: the next try is a new reply
                time.sleep(1.5 * attempt)
                continue
            if status in (200, 429):
                break
            if time_left() is not None and (time_left() or 0) <= 1.0:
                break                                    # the caller's time limit: no retry after it
            if gw_tries < 3 and is_gateway_blip(status, raw):
                gw_tries += 1                            # the gateway's own auth lookup failed for a moment: retry
                time.sleep(1.0 * gw_tries)
                continue
            if attempt >= retries:
                break
            if 400 <= status < 500 and status not in (408, 425) and b"rejected as invalid" not in raw:
                break                                    # a refused key or a request the server will not take:
            #                                              sending it again cannot help (the gateway's random 400 can)
            attempt += 1
            time.sleep(1.5 * attempt)
        if status == 200 and _cut_json(raw):
            # QA report (OpenAI Responses): a truncated JSON reply failed the turn without a retry, as a parse error
            # no caller handles. It is a dropped connection: said as one, so the agent's retry sends it again.
            raise RuntimeError(f"meshpool HTTP 0: the reply was cut off before it ended ({len(raw)} bytes of JSON "
                               "that does not parse); the connection dropped mid-reply")
        words = raw[:300].decode("utf-8", "replace") if raw[:1] not in (b"{", b"[") else None
        whole = words + raw[300:301 + len(api_key or "")].decode("utf-8", "replace") if words else ""      # with what the cut went through
        payload = {"raw": words} if words is not None else json.loads(raw.decode("utf-8", "replace"))
        if status == 0 and isinstance(payload, dict) and payload.get("raw"):             # no reply at all: the cause (a TLS certificate, a timeout) is the text
            txt = str(payload["raw"])
            raise RuntimeError(f"meshpool HTTP 0: {EP.shown(whole or txt, len(txt), api_key)}")
        if status != 200:
            if words:
                payload = {"raw": EP.shown(whole, len(words), api_key)}
            err = RuntimeError(f"meshpool HTTP {status}: " + EP.explain(
                status, payload, kind=self.kind or EP.resolve(base_url)[0], host=PV.host(base_url),
                model=body.get("model", ""), key=api_key, api_version=self.api_version or EP.resolve(base_url)[1])
                + retry_after)
            err.body = payload           # the service's own error (param, code): callers learn refused fields from it
            raise err
        from meshpool_harness import provider_setup as _PS
        shape = ("openai" if anthropic and sse_reply                  # a streamed Anthropic reply is assembled as chat
                 else "anthropic" if anthropic else "responses" if wire == "responses" else "openai")
        if not _PS._is_reply(shape, payload):
            if words:
                txt = EP.shown(whole, min(200, len(words)), api_key)
            elif isinstance(payload, dict) and ("raw" in payload or not payload.get("error")):
                txt = str(payload["raw"]) if "raw" in payload else json.dumps(payload)
                txt = EP.shown(txt, 200, api_key, json.dumps(api_key or "")[1:-1])     # a key with a quote in it reads otherwise in JSON
            else:
                txt = _PS._not_reply_msg(payload, api_key)
            raise RuntimeError(f"meshpool HTTP 200 but not a model reply: {txt}")
        if anthropic:
            return normalize_reply(payload) if sse_reply else AW.from_response(payload)
        return from_responses(payload) if wire == "responses" else normalize_reply(payload)
