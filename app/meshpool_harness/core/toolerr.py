"""What a tool says when it breaks, and where the full traceback goes.

A tool boundary (an MCP tool, a built-in tool, an engine call wrapped in "Could not build ...") used to turn an
unexpected exception into `f"...: {e}"`. For an IndexError that is "list index out of range" with no place, no step and
no log: the model could not act on it and nobody could find the bug (a DCF stopped on exactly this).

describe(exc, tool) is the one way to do it:
- writes the full traceback to the incident log (component "tool", code "error") and to stderr when MH_DEBUG=1;
- returns the text for the model: the exception type and message, and for an unexpected type the innermost meshpool
  line it came from, so the model (and the person reading the chat) can say what broke.
A ValueError, OSError or the like is the user's input or the machine: its message stands alone, and its trace is still
logged. Never raises."""
from __future__ import annotations

import errno
import sys
import traceback

from meshpool_harness.core.swallowed import swallowed

# Exceptions whose own message is the whole story (a value the model got wrong); everything else names its type, and an
# unexpected one its place.
_PLAIN = (ValueError,)
_EXPECTED = (OSError, TimeoutError)             # the machine, not a bug: the type and message, no code location
# stands in a failure only the person can clear; agent/mcp_assist.py then leaves out "call it again, up to 3 times"
STUCK = "The same call fails again until the person has changed that: tell them, and don't repeat it."
_FULL = (errno.ENOSPC, getattr(errno, "EDQUOT", -1))


def location(exc: BaseException) -> str:
    """'engines/sheets/scanned.py:120 in build_dcf' for the innermost meshpool frame, else ''."""
    try:
        from meshpool_harness import incidents as IN
        fr = IN.trace(exc, depth=1)
        if not fr:
            return ""
        mod, func, line = fr[-1].rsplit(":", 2)
        return f"{mod.replace('.', '/')}.py:{line} in {func}"
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "core.toolerr.location")
        return ""


def log(exc: BaseException, tool: str = "") -> None:
    """Record the exception behind a failure the tool already worded itself (raise ToolFailed(...) in an except)."""
    try:
        from meshpool_harness import incidents as IN
        IN.record("tool", "error", step=tool, exc=exc, recovered=False)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "core.toolerr.log")


def describe(exc: BaseException, tool: str = "", prefix: str = "") -> str:
    """The failure as text for the model; logs the whole traceback. `prefix` leads ("Could not build the DCF: ")."""
    try:
        from meshpool_harness import incidents as IN
        IN.record("tool", "error", step=tool, exc=exc, recovered=False)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "core.toolerr.describe")
    try:
        from meshpool_harness.core.swallowed import enabled
        if enabled():
            sys.stderr.write("[tool error] " + (tool or "?") + "\n" + "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__))[-3000:] + "\n")
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "core.toolerr.describe")
    msg = str(exc).strip()
    name = type(exc).__name__
    body = msg if (isinstance(exc, _PLAIN) and msg) else (f"{name}: {msg}" if msg else name)
    pdf = _pdf_reason(name, msg)
    if isinstance(exc, OSError) and exc.errno in _FULL:
        return f"{prefix}the disk is full. {STUCK}"
    if pdf:                                  # a file problem the user can fix, not a fault to retry (0.0.30 Mac)
        return f"{prefix}{pdf}"
    if not isinstance(exc, _PLAIN + _EXPECTED):
        loc = location(exc)
        if loc:
            body += f" (at {loc})"
    return f"{prefix}{body}"


def _pdf_reason(name: str, msg: str) -> str:
    """PDFium's errors in plain words. read_financials met "Failed to load document (PDFium: Data format error)" on a
    user's file and the agent could only report the library's words."""
    if name != "PdfiumError":
        return ""
    m = msg.lower()
    if "password" in m:
        return ("the PDF is password-protected, so it cannot be read. Ask the user for an unlocked copy (or the "
                "password, to open and re-save it without one).")
    if "data format" in m or "file not in pdf format" in m or "format error" in m:
        return ("the file is damaged or is not really a PDF (for example a web page saved with a .pdf name), so it "
                "cannot be read. Ask the user for the original PDF; do not try the same file again.")
    if "file" in m and ("access" in m or "not found" in m):
        return "the PDF could not be opened (missing, moved or in use by another app). Ask the user to check it."
    return ""
