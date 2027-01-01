"""A small MCP (stdio, JSON-RPC 2.0) server loop for Meshpool's built-in tool servers.

A tool is a function that returns a string, or a list of MCP content blocks (text and images). Raise ToolFailed
(or any exception) to report an error to the agent.
"""
from __future__ import annotations

import base64
import json
import sys
import threading
import time
from typing import Callable


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


class ToolFailed(Exception):
    pass


def text(t: str) -> dict:
    return {"type": "text", "text": t}


def image_kind(data) -> str:
    """"image/png" or "image/jpeg" when data is a whole, readable picture of that kind, else "". An empty or damaged
    image that reaches the conversation makes every later request to the model fail (HTTP 400), not just this one."""
    if not isinstance(data, (bytes, bytearray)) or len(data) < 32:
        return ""
    data = bytes(data)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        kind = "image/png"
        if data[12:16] != b"IHDR" or int.from_bytes(data[16:20], "big") == 0 or int.from_bytes(data[20:24], "big") == 0 \
                or b"IEND" not in data[-16:]:
            return ""
    elif data.startswith(b"\xff\xd8\xff"):
        kind = "image/jpeg"
        if not data.rstrip(b"\x00").endswith(b"\xff\xd9"):
            return ""
    else:
        return ""
    try:
        import io
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            im.verify()                         # every chunk and its checksum, without decoding the pixels
    except ImportError:
        pass
    except Exception:  # noqa: BLE001 - Pillow could not read it: it is not a picture a model can take
        return ""
    return kind


def image_png(data: bytes) -> dict:
    """An image block for a PNG (or JPEG) picture. One that is empty or damaged becomes a plain text note instead,
    so it never goes into the conversation."""
    kind = image_kind(data)
    if not kind:
        n = len(data) if isinstance(data, (bytes, bytearray)) else 0
        return text(f"[No picture: the screenshot came back {'empty' if not n else f'damaged ({n} bytes)'}, so it was "
                    "left out. Take it again, or read the page as text.]")
    return {"type": "image", "data": base64.b64encode(data).decode("ascii"), "mimeType": kind}


class Tool:
    def __init__(self, fn: Callable, description: str, props: dict | None = None, required: list | None = None,
                 words: str = ""):
        self.fn, self.description = fn, description
        self.words = words                     # the one text argument it needs: words sent under another name are meant for it
        self.schema = {"type": "object", "properties": props or {}, "required": required or []}
        self.annotations: dict = {}            # MCP hints (readOnlyHint, destructiveHint), sent when there are any


_CALL = threading.local()


def cancelled() -> bool:
    """Inside a tool call: whether the client sent notifications/cancelled for it (a harness's Stop)."""
    ev = getattr(_CALL, "cancel", None)
    return bool(ev and ev.is_set())


def private_args() -> dict:
    """Arguments Meshpool's own client adds to a call (_project: the chat's folder, _model: its model, _chat: its id),
    which are not part of any tool's schema."""
    return getattr(_CALL, "private", None) or {}


def cancel_check():
    """A function a tool can hand to its own threads: true once the client cancelled this call."""
    ev = getattr(_CALL, "cancel", None)
    return (lambda: bool(ev and ev.is_set()))


NOTIFY: dict = {}      # notification method -> fn(params): meshpool's own notifications a server handles


def stop_check():
    """Like cancel_check, but true only for a Stop: a client that cancels because it waited too long ("no reply
    within N s") has not asked for the work to end, so a background job it started keeps building."""
    ev = getattr(_CALL, "cancel", None)
    return (lambda: bool(ev and ev.is_set() and not _timed_out(str(getattr(ev, "reason", "")))))


class Stopped(Exception):
    """The person pressed Stop: work that looks for it (stop_check) ends with this, and leaves no file."""


_TIMEOUT = __import__("re").compile(r"(?i)\bno reply within|\btime[sd]?\s?-?out\b|\btimeout|\bdeadline|\btook too long")


def _timed_out(reason: str) -> bool:
    """A cancel that says the client gave up waiting, not that the user stopped the work: other clients word it
    "Request timed out" or "timeout" (CLI and ACP harnesses), and their builds were killed as if Stop were pressed
    (0.0.32 audit)."""
    return bool(_TIMEOUT.search(reason or ""))


def _protocol_streams():
    """(reader, writer) on private, non-inheritable copies of the request and reply pipes; fd 0 then reads NUL and
    fd 1 writes to stderr (the server's log), on Windows for the std handles too. Nothing a tool starts (a job's
    engine, the git it runs, LibreOffice) gets the request pipe, and a stray print() lands in the log instead of the
    replies. Windows, 0.0.20 release build: a child that inherited the pipe this loop is blocked reading stalled
    (the data engine's git status never returned) and requests went unanswered (edit_office_file: no reply in 330 s).
    None when stdin and stdout are not this process's own fd 0 and 1 (a test's StringIO): nothing is changed."""
    import io
    import os
    try:
        if sys.stdin.fileno() != 0 or sys.stdout.fileno() != 1:
            return None
    except (AttributeError, OSError, ValueError, io.UnsupportedOperation):
        return None
    try:
        rfd, wfd = os.dup(0), os.dup(1)                  # not inheritable (PEP 446)
    except OSError:
        return None
    reader = open(rfd, "r", encoding="utf-8", errors="replace")
    writer = open(wfd, "w", encoding="utf-8", errors="replace", newline="\n")
    try:
        null = os.open(os.devnull, os.O_RDONLY)
        os.dup2(null, 0)
        os.close(null)
        sys.stdin = open(os.devnull, encoding="utf-8")
    except OSError:
        pass
    try:
        os.dup2(2, 1)                                    # stderr is the server's log (agent/mcp.py PipedLog)
    except OSError:
        try:
            null = os.open(os.devnull, os.O_WRONLY)
            os.dup2(null, 1)
            os.close(null)
        except OSError:
            pass
    sys.stdout = sys.stderr if sys.stderr is not None else open(os.devnull, "w", encoding="utf-8")
    if os.name == "nt":                                  # a child started with stdin/stdout=None gets these
        try:
            import ctypes
            import msvcrt
            k32 = ctypes.windll.kernel32
            k32.SetStdHandle(-10, msvcrt.get_osfhandle(0))    # STD_INPUT_HANDLE
            k32.SetStdHandle(-11, msvcrt.get_osfhandle(1))    # STD_OUTPUT_HANDLE
        except Exception as _e:  # noqa: BLE001 - fd 0 and 1 are already moved
            swallowed(_e, "agent.mcp_stdio._protocol_streams")
    return reader, writer


def _describe(e: BaseException) -> str:
    from meshpool_harness.core.toolerr import describe
    return describe(e, "mcp")


def _binds(fn, args: dict) -> bool:
    """True when `args` fit fn's signature (a TypeError from the call then came from inside the tool)."""
    try:
        import inspect
        inspect.signature(fn).bind(**args)
        return True
    except TypeError:
        return False
    except (ValueError, Exception):  # noqa: BLE001 - no signature to check: treat as the model's mistake, as before
        return False


LAST_REPLIES_S = 0.5            # how long the end waits for calls already running; a long job never holds up a quit


def serve(name: str, tools: dict[str, Tool], serial: bool = False, instructions: str = "") -> None:
    """Read requests from stdin until it closes. serial=True runs tool calls one at a time, in arrival order
    (needed when the tools drive one shared browser or one mouse)."""
    try:
        from meshpool_harness.core import http as _mhttp
        _mhttp.use_system_trust()                        # the system's certificates (a company proxy's) for all HTTPS
    except Exception as _e:  # noqa: BLE001 - never stop a server from starting
        swallowed(_e, "agent.mcp_stdio.serve")
    from meshpool_harness.core.toolargs import fit_arguments   # here, not in the first call: that reply came late
    out_lock, call_lock = threading.Lock(), threading.Lock()
    running: dict = {}                                   # request id -> Event, set on notifications/cancelled
    rin, wout = _protocol_streams() or (None, None)

    gone = threading.Event()                             # the client closed its end: nothing more can be sent

    def reply(obj):
        if gone.is_set():
            return
        with out_lock:
            out = wout or sys.stdout
            try:
                out.write(json.dumps(obj) + "\n")
                out.flush()
            except (BrokenPipeError, ConnectionResetError, ValueError, OSError):
                gone.set()                               # the app closed the pipe (chat closed, app quit)

    def handle(msg: dict):
        m, rid = msg.get("method"), msg.get("id")
        if rid is None:
            if m == "notifications/cancelled":           # the client gave up on a call (Stop): tell the tool
                ev = running.get((msg.get("params") or {}).get("requestId"))
                if ev:
                    ev.reason = str((msg.get("params") or {}).get("reason") or "")
                    ev.set()
            elif m in NOTIFY:                            # meshpool's own notifications (meshpool/stop_chat)
                try:
                    NOTIFY[m](msg.get("params") or {})
                except Exception as _e:  # noqa: BLE001 - a notification never stops the server
                    swallowed(_e, "agent.mcp_stdio.notify")
            return
        try:
            if m == "initialize":
                ver = (msg.get("params") or {}).get("protocolVersion") or "2025-06-18"
                res = {"protocolVersion": ver, "capabilities": {"tools": {}},
                       "serverInfo": {"name": name, "version": "1.0.0"}}
                if instructions:
                    res["instructions"] = instructions
            elif m == "ping":
                res = {}
            elif m == "tools/list":
                res = {"tools": [{"name": k, "description": t.description, "inputSchema": t.schema,
                                  **({"annotations": t.annotations} if t.annotations else {})}
                                 for k, t in tools.items()]}
            elif m == "tools/call":
                p = msg.get("params") or {}
                t = tools.get(p.get("name"))
                if not t:
                    return reply({"jsonrpc": "2.0", "id": rid,
                                  "error": {"code": -32602, "message": f"unknown tool {p.get('name')}"}})
                args = p.get("arguments") or {}
                if not isinstance(args, dict):
                    args = {}
                _CALL.private = {k: args[k] for k in ("_project", "_model", "_chat", "_asked", "_sent", "_gate", "_made", "_theirs", "_unknown", "_ours") if k in args}
                props = t.schema.get("properties") or {}
                if t.words:
                    from meshpool_harness.core.toolargs import only_words
                    args = only_words(args, t.words, props)
                extra = sorted(k for k in args if k not in props and k not in _CALL.private) if props else []
                args = {k: v for k, v in args.items() if k not in _CALL.private or k in props}
                args = {k: v for k, v in args.items() if k not in extra}   # a made-up argument costs a turn
                args, misfit = fit_arguments(p.get("name") or "", args, t.schema)
                _CALL.cancel = running[rid] = threading.Event()
                try:
                    if misfit:                              # an argument of the wrong type: said by name, never run
                        raise ToolFailed(misfit)
                    if serial:
                        with call_lock:
                            if _CALL.cancel.is_set():       # cancelled while it waited its turn: do not run it now
                                raise ToolFailed("cancelled before it ran")
                            r = t.fn(**args)
                    else:
                        r = t.fn(**args)
                    content, err = ([text(r)] if isinstance(r, str) else list(r)), False
                except TypeError as e:
                    # Bad arguments only when the call itself did not fit the tool; a TypeError raised inside the
                    # tool's own code is a bug to report with its place, not the model's mistake.
                    if _binds(t.fn, args):
                        from meshpool_harness.core.toolerr import describe
                        content, err = [text(describe(e, p.get("name") or ""))], True
                    else:
                        content, err = [text(f"Bad arguments: {e}")], True
                except ToolFailed as e:
                    # raised inside an `except`: the original is logged, unless the tool said `from None` (the model's
                    # mistake, such as a call with no path, already worded for it: not a fault to report)
                    cause = e.__cause__ or (None if e.__suppress_context__ else e.__context__)
                    if cause is not None:
                        from meshpool_harness.core.toolerr import log
                        log(cause, p.get("name") or "")
                    content, err = [text(str(e))], True
                except Exception as e:  # noqa: BLE001  report every failure to the agent, never crash
                    from meshpool_harness.core.toolerr import describe
                    content, err = [text(describe(e, p.get("name") or ""))], True
                if extra:
                    note = f"(Ignored unknown argument(s): {', '.join(extra)}.)"
                    if content and content[0].get("type") == "text":
                        content[0] = text(f"{note}\n{content[0].get('text', '')}")
                    else:
                        content.insert(0, text(note))
                running.pop(rid, None)
                res = {"content": content, "isError": err}
            else:
                return reply({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"method not found: {m}"}})
        except Exception as e:  # noqa: BLE001
            return reply({"jsonrpc": "2.0", "id": rid, "error": {"code": -32603, "message": _describe(e)}})
        reply({"jsonrpc": "2.0", "id": rid, "result": res})

    _sigint_here(gone)
    started: list[threading.Thread] = []
    try:
        for line in (rin or sys.stdin):
            if gone.is_set():
                break
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                reply({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
                continue
            if not isinstance(msg, dict):
                reply({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}})
                continue
            started = [t for t in started if t.is_alive()]
            started.append(threading.Thread(target=handle, args=(msg,), daemon=True))
            started[-1].start()
        until = time.monotonic() + LAST_REPLIES_S
        for t in started:                                # no more requests: a reply about to be written still goes out
            if not gone.is_set():
                t.join(max(0.0, until - time.monotonic()))
    except (KeyboardInterrupt, BrokenPipeError, ConnectionResetError):
        pass                                             # stopped (Ctrl+C, app quit) or the app closed the pipe
    except RuntimeError as e:
        # Ctrl+C inside Thread.start(): a handler can reply before start() returns, so the interrupt can land in
        # threading's own lock code, which then raises "release unlocked lock" while handling it. Still a Ctrl+C.
        if not isinstance(e.__context__, KeyboardInterrupt):
            raise
    _quiet_exit(wout)


def _sigint_here(gone) -> None:
    """Ctrl+C stops the read loop where it waits. A Ctrl+C that lands inside the interpreter's own bookkeeping (a weak
    reference callback while a handler thread starts or ends) cannot be caught there and is printed as "Exception
    ignored ... Traceback" (CI, 0.0.35): it marks the server as stopping instead, and the loop ends at its next line
    or at the end of input."""
    import signal
    if threading.current_thread() is not threading.main_thread() or \
            signal.getsignal(signal.SIGINT) is not signal.default_int_handler:
        return

    def on_int(signum, frame):
        if frame is not None and frame.f_code.co_filename.replace("\\", "/").rsplit("/", 1)[-1].startswith("mcp_stdio."):   # .py or a shipped .pyc
            raise KeyboardInterrupt
        gone.set()
    try:
        signal.signal(signal.SIGINT, on_int)
    except (ValueError, OSError):
        pass


def _quiet_exit(wout) -> None:
    """Close the reply pipe without a "BrokenPipeError" or "Exception ignored" message when the app already closed
    its end: the server's log then ends with its last real line, not a traceback."""
    import os
    for f in (wout, sys.stdout):
        if f is None:
            continue
        try:
            f.flush()
        except (BrokenPipeError, ValueError, OSError):
            try:
                os.dup2(os.open(os.devnull, os.O_WRONLY), f.fileno())
            except (OSError, ValueError, AttributeError):
                pass
