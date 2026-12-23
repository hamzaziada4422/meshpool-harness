"""Starts the OpenHands CLI's ACP server (`openhands acp`) for meshpool. It runs on OpenHands' own Python, the one
uvx installs for the pinned version, as `python -I openhands_launch.py acp`, and imports nothing from meshpool.

Three things differ from running `openhands acp` directly:

  PATH       uvx puts OpenHands' own environment first on PATH, so the agent's terminal ran `python`, `pip` and
             `pytest` from OpenHands' environment instead of the user's. The PATH meshpool gave
             (MESHPOOL_AGENT_PATH) is put back before OpenHands starts.
  terminal   OpenHands uses tmux when it is installed, and the tmux server it starts leaves the process tree: it
             outlived the agent (seen with tmux 3.4). The plain terminal is a child of this process, so ending the
             agent ends it too.
  parent     `openhands acp` keeps running after its client is gone. When meshpool (MESHPOOL_PARENT_PID) exits
             without closing it, this process ends itself and the commands it started.
  "kind"     OpenHands builds a model class for every MCP tool, and a tool argument named "kind" clashes with the
             field OpenHands keeps for itself: the whole turn failed ("Field 'kind' ... overrides symbol of same
             name"; meshpool's slide_layouts tool has one). Such an argument is shown to the model as "kind_" and
             sent to the tool as "kind" again.
"""
from __future__ import annotations

import os
import sys
import threading
import time


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


def restore_path(env: dict, exe: str) -> str:
    """The PATH for OpenHands and its terminal: meshpool's own (MESHPOOL_AGENT_PATH) when given, else the current
    PATH without the folder of this Python (the uvx environment)."""
    given = env.get("MESHPOOL_AGENT_PATH")
    if given:
        return given
    own = os.path.normcase(os.path.abspath(os.path.dirname(exe)))
    parts = [p for p in env.get("PATH", "").split(os.pathsep)
             if p and os.path.normcase(os.path.abspath(p)) != own]
    return os.pathsep.join(parts)


def alive(pid: int) -> bool:
    """Whether a process runs. Never signals it (os.kill on Windows would end it)."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x00100000 | 0x1000, False, pid)        # SYNCHRONIZE | QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            return k.WaitForSingleObject(h, 0) == 0x102            # WAIT_TIMEOUT: still running
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def descendants(pid: int) -> list[int]:
    """Every process below pid (POSIX, through ps), deepest first."""
    import subprocess
    try:
        out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    kids: dict[int, list[int]] = {}
    for line in out.splitlines():
        try:
            c, p = (int(x) for x in line.split())
        except ValueError:
            continue
        kids.setdefault(p, []).append(c)
    found, todo = [], [pid]
    while todo:
        for c in kids.get(todo.pop(), []):
            found.append(c)
            todo.append(c)
    return found[::-1]


def end_all() -> None:
    """End this process and every command it started."""
    if os.name == "nt":
        import subprocess
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(os.getpid())], capture_output=True)
    else:
        import signal
        for c in descendants(os.getpid()):
            try:
                os.kill(c, signal.SIGKILL)
            except OSError:
                pass
    os._exit(0)


def watch_parent(pid: int, every: float = 2.0) -> None:
    while alive(pid):
        time.sleep(every)
    end_all()


def no_tmux() -> None:
    """The plain terminal, never tmux (both places that ask whether tmux is there)."""
    for mod in ("openhands.tools.terminal.terminal.factory", "openhands.tools.terminal.impl"):
        try:
            m = __import__(mod, fromlist=["_is_tmux_available"])
            if hasattr(m, "_is_tmux_available"):
                m._is_tmux_available = lambda: False
        except Exception as _e:  # noqa: BLE001 - a later OpenHands without this module: its own default
            swallowed(_e, "harnesses.openhands_launch.no_tmux")


RENAMED = {"kind": "kind_"}      # MCP tool arguments OpenHands cannot hold under their own name


def rename_schema(schema: dict) -> dict:
    """An MCP input schema with the RENAMED arguments under their stand-in names."""
    props = schema.get("properties") or {}
    if not isinstance(props, dict) or not any(k in props for k in RENAMED):
        return schema
    return dict(schema, properties={RENAMED.get(k, k): v for k, v in props.items()},
                required=[RENAMED.get(k, k) for k in schema.get("required") or []])


def to_stand_in(args: dict, schema: dict) -> dict:
    """The model's arguments for validation: a renamed argument sent under its own name moves to the stand-in."""
    props = (schema or {}).get("properties") or {}
    out = dict(args or {})
    for a, b in RENAMED.items():
        if a in out and b not in out and a in props:
            out[b] = out.pop(a)
    return out


def to_tool(data: dict) -> dict:
    """The arguments as the MCP tool takes them: stand-in names back to the real ones."""
    back = {b: a for a, b in RENAMED.items()}
    return {back.get(k, k): v for k, v in (data or {}).items()}


def patch_mcp_arguments() -> None:
    from openhands.sdk.mcp import tool as T
    from openhands.sdk.mcp.definition import MCPToolAction
    make, parse = T._create_mcp_action_type, T.MCPToolDefinition.action_from_arguments

    def create(action_type):
        src = action_type.inputSchema or {}
        fixed = rename_schema(src)
        if fixed is not src:
            field = "input_schema" if "input_schema" in type(action_type).model_fields else "inputSchema"
            action_type = action_type.model_copy(update={field: fixed})
        return make(action_type)

    def from_arguments(self, arguments):
        act = parse(self, to_stand_in(arguments, self.mcp_tool.inputSchema or {}))
        return MCPToolAction(data=to_tool(act.data))
    T._create_mcp_action_type = create
    T.MCPToolDefinition.action_from_arguments = from_arguments


def main() -> None:
    os.environ["PATH"] = restore_path(dict(os.environ), sys.executable)
    os.environ.pop("MESHPOOL_AGENT_PATH", None)
    try:
        parent = int(os.environ.pop("MESHPOOL_PARENT_PID", "0") or 0)
    except ValueError:
        parent = 0
    if parent:
        threading.Thread(target=watch_parent, args=(parent,), daemon=True, name="meshpool-parent").start()
    no_tmux()
    try:
        patch_mcp_arguments()
    except Exception as _e:  # noqa: BLE001 - a later OpenHands that changed these: as it is
        swallowed(_e, "harnesses.openhands_launch.main")
    from openhands_cli.entrypoint import main as openhands_main
    sys.argv = ["openhands", *sys.argv[1:]]
    openhands_main()


if __name__ == "__main__":
    main()
