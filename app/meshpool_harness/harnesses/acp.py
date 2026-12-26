"""ACP client: runs any Agent Client Protocol agent (Hermes, Goose, the Codex adapter, ...)
as a Meshpool harness. Standard library only.

The agent is a child process speaking newline-delimited JSON-RPC 2.0 on stdin/stdout. This class presents the same
surface as the built-in Agent (send / stop / reset / save / usage / title / mode), and turns ACP session updates into
Meshpool UI events:

  agent_message_chunk -> text_delta, then one assistant event per turn
  agent_thought_chunk -> thought
  tool_call / tool_call_update -> tool_start / tool_end
  plan -> plan
  usage_update -> context
  session/request_permission -> approval (the agent's own options become the buttons)
"""
from __future__ import annotations

import contextlib
import json
import re
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from meshpool_harness import __version__ as _VERSION
from meshpool_harness import chat_titles as CT
from meshpool_harness import config as C
from meshpool_harness import leftovers, office_finish, proctree
from meshpool_harness import session_store as SS
from meshpool_harness.core import usage as USAGE


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


PROTOCOL_VERSION = 1


def _kill_group(proc) -> None:
    """End the process and its whole process group (POSIX, started with start_new_session) or tree (Windows)."""
    proctree.kill_tree(proc)


# ---------- an idle outside agent gives its helpers back (audit 0.0.23, B4) -------------------------------------------
# Pi and Hermes start their own MCP servers (the office, assistant, web and browser servers, and the user's own): 4 or 5
# processes per chat, kept while the chat stays open, so 8 chats meant 16 more helpers. A chat whose agent has been
# idle for MH_HARNESS_PARK_S (default 120 s; 0 = never) ends the agent and its helpers; the next message starts it
# again on the same session (Pi --continue, ACP session/load), as after a crash. An agent that still runs a command
# of its own (anything that is not one of its MCP servers) is left alone.
import weakref  # noqa: E402

_IDLE: "weakref.WeakSet" = weakref.WeakSet()
_IDLE_THREAD: list = []
_HELPER_RX = re.compile(r"_mcp_server\b|connector_bridge|mcp[-_]server|server-[\w-]+@|/mcp\b|\bmcp\b", re.I)


def park_after_s() -> float:
    from meshpool_harness import lowmem
    return lowmem.idle("MH_HARNESS_PARK_S", 120.0, floor=30.0)


def watch_idle(agent) -> None:
    """Park this agent's process when it has been idle long enough (see park_idle)."""
    if park_after_s() <= 0:
        return
    _IDLE.add(agent)
    if not _IDLE_THREAD:
        th = threading.Thread(target=_idle_loop, daemon=True, name="meshpool-harness-park")
        _IDLE_THREAD.append(th)
        th.start()


def _idle_loop():
    while True:
        time.sleep(min(30.0, max(1.0, park_after_s() / 4)))
        park_idle()


def park_idle(now: float | None = None) -> int:
    """End the process (and helpers) of every watched agent idle for park_after_s(). Returns how many were parked."""
    limit = park_after_s()
    if limit <= 0:
        return 0
    n = 0
    for a in list(_IDLE):
        try:
            if a.park_if_idle(now or time.time(), limit):
                n += 1
        except Exception as _e:  # noqa: BLE001 - one chat's agent must never stop the others being parked
            swallowed(_e, "harnesses.acp.park_idle")
    return n


_LAUNCHER_RX = re.compile(r"openhands_launch\.py")
_SHELLS = {"bash", "sh", "zsh", "dash", "pwsh", "powershell", "pwsh.exe", "powershell.exe", "bash.exe"}


def only_helpers(proc) -> bool:
    """Every process the agent started is one of its MCP servers (or their children): nothing of the user's runs.
    OpenHands runs under uvx (uvx, then its launcher) and keeps one shell open for its terminal: the launcher is
    looked into, and its shell counts as idle while nothing runs in it."""
    try:
        import psutil
        return _only_helpers(psutil.Process(proc.pid), False)
    except ImportError:
        return False
    except Exception:  # noqa: BLE001 - it is gone already
        return True


def _only_helpers(p, launcher: bool) -> bool:
    import psutil
    for k in p.children():
        try:
            if k.status() == psutil.STATUS_ZOMBIE:
                continue
            cl = " ".join(k.cmdline())
            if _HELPER_RX.search(cl):
                continue
            if _LAUNCHER_RX.search(cl):
                if not _only_helpers(k, True):
                    return False
                continue
            if launcher and k.name().lower() in _SHELLS and not [c for c in k.children()
                                                                 if c.status() != psutil.STATUS_ZOMBIE]:
                continue                       # OpenHands' terminal, with no command running in it
            return False
        except psutil.Error:
            continue
    return True


def _kill_tree(proc) -> None:
    """End a harness process and everything it started (commands, MCP servers): its descendants (psutil), its
    process group (killpg, which also reaches children of a leader that already exited) or tree (Windows)."""
    if not proc:
        return
    proctree.kill_tree(proc)


def stop_file(chat: str) -> Path:
    """A chat's Stop stamp: Meshpool's MCP servers started for an outside harness read it (MESHPOOL_STOP_FILE), so Stop
    reaches their sub-agents even when the harness does not forward notifications/cancelled."""
    return C.runs_dir() / "sessions" / chat / "stop"


def asked_file(chat: str) -> Path:
    """The user's latest messages in a chat, for meshpool's office server started for an outside agent: a slides call
    from Hermes, Pi or Codex carries no _asked argument, so the slides engine saw only the agent's wording of the request
    (owner, Dec 2026: "it did nothing I told it to do"). Written at the start of every turn."""
    return C.runs_dir() / "sessions" / chat / "asked.txt"


def stamp_stop(chat: str) -> None:
    if not chat:
        return
    try:
        from meshpool_harness import fsio
        fsio.atomic_write_text(stop_file(chat), repr(time.time()), fsync=False)
    except OSError:
        pass


def office_end(agent, final: str, ask, gone: bool = False) -> str:
    """The end of an outside agent's turn, whatever way it ended: the .pptx/.xlsx/.docx files it wrote are checked with meshpool's validators
    and read, the points go back to it once (ask(message) -> its reply, None when it can't be reached), and the result is recorded in the
    session's qa.json. Returns the answer as the person gets it, with a real problem that is left; the page shows it in the place of the one
    before. Only lines are asked for, so what the agent writes meanwhile is not shown."""
    from meshpool_harness import providers as PV
    OF = office_finish
    if not OF.enabled():
        return final
    root, since, request = agent.root, getattr(agent, "_turn_t0", 0) or time.time(), getattr(agent, "_turn_text", "") or ""
    lost, drafts, undone, beside, answer, added = [True] if gone else [], [], [], [], {}, []

    def sent(msg: str) -> str:
        drafts.append(OF.draft(final, root, since))
        agent._emit({"type": "reply_superseded", "kind": "again"})
        agent._emit({"type": "status", "text": "Putting a few things right in the file."})
        at, agent._quiet = len(agent.events), True
        try:
            said = ask(msg)
        finally:
            agent._quiet = False
        if said is None:
            lost.append(True)
        added.extend(e for e in agent.events[at:] if e.get("type") == "user")      # the person wrote meanwhile: that reply is for them
        return said or ""

    try:
        note = OF.run(root, since, sent, getattr(agent, "dir", None), request=request, scope=str(getattr(agent, "id", "") or ""), writer=str(agent.model or ""),
                      service=PV.price_base(agent.manifest, agent.model), stopped=lambda: bool(agent._stop), gone=lambda: bool(lost), undone=undone, reply=final,
                      drafts=drafts, beside=beside, answer=answer)
    except Exception as e:  # noqa: BLE001 - a gate never breaks the turn
        swallowed(e, "harnesses.acp.office_end")
        return final
    out = str(answer.get("reply", final) or "")
    whole = out != final and not answer.get("mended")      # a whole new answer instead of lines
    if whole and added:
        drafts.clear()
    if agent._stop or gone and not out.strip():            # nothing more is worked out; without an answer the footer says it
        out = "\n\n".join(x for x in (out.rstrip(), note) if x) if out.strip() else out
    else:
        out = OF.closing(out, drafts, root, since, request, note, undone, chat="" if getattr(agent, "plan", False) else str(getattr(agent, "id", "") or ""),
                         mended=bool(answer.get("mended")))
    if out != final:
        agent._emit({"type": "assistant", "text": out, "streamed": False, "has_tools": False} if whole else {"type": "reply_trim", "text": out})
    for line in beside:                                    # what no model could say in the answer's own voice: meshpool's note after it
        agent._emit({"type": "status", "about_reply": True, "text": line})
    return out


class ACPError(Exception):
    pass


class ACPStopped(ACPError):
    pass


# Sara, round 3: "Codex sent nothing for 300 seconds, so this turn was ended. It restarts with your next message
# (MH_ACP_IDLE_S sets the limit)." Codex was waiting on model calls that never answered. The chat says it in plain
# words and offers Try again (the error event's "again").
STALL_TEXT = "The model stopped answering. Your files are as the last step left them."


class ACPStall(ACPError):
    """The harness sent nothing for MH_ACP_IDLE_S during a turn (it is usually waiting on a model call that never
    answers). The turn was ended and the process restarted."""


def _text_of(content) -> str:
    """Flatten ACP tool-call content into text for the UI."""
    out = []
    for c in content or []:
        t = c.get("type")
        if t == "content":
            inner = c.get("content") or {}
            if inner.get("type") == "text":
                out.append(inner.get("text", ""))
            elif inner.get("type") == "resource":
                out.append((inner.get("resource") or {}).get("text", ""))
            elif inner.get("type") == "resource_link":
                out.append(f"[{inner.get('name', '')}] {inner.get('uri', '')}")
        elif t == "diff":
            path = c.get("path", "")
            old = (c.get("oldText") or "").splitlines()
            new = (c.get("newText") or "").splitlines()
            import difflib
            d = list(difflib.unified_diff(old, new, f"a/{path}", f"b/{path}", n=2, lineterm=""))
            out.append("\n".join(d[:200]) if d else f"(no change to {path})")
        elif t == "terminal":
            out.append(f"[terminal {c.get('terminalId', '')}]")
    return "\n".join(x for x in out if x)


_OH_RESULT = re.compile(r"Tool: [\w.-]+\nResult:\n")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
PLAN_BLOCKED = {"edit", "execute", "delete", "move"}      # ACP tool kinds that change something
# Claude Code refuses to start a chat when its command sandbox cannot run here (ACPAgent._claude_meta asks for that).
CLAUDE_SANDBOX_NOTE = ("Claude Code could not start its command sandbox on this computer, and meshpool does not run it "
                       "without one. On Linux it needs bubblewrap and socat; see Anthropic's Claude Code sandboxing "
                       "page. Use another agent for this chat in the meantime.")
ACP_KIND = {"execute": "bash", "read": "read_file", "edit": "edit", "search": "grep", "fetch": "fetch_url",
            "delete": "delete", "move": "move"}


def _raw_text(raw) -> str:
    """Command output an agent reports outside the content list (Codex sends it here)."""
    if isinstance(raw, dict):
        for k in ("formatted_output", "aggregated_output", "output", "stdout", "result", "text"):
            if raw.get(k):
                return str(raw[k])
        return ""
    return str(raw or "")


def _command_of(raw) -> str:
    """The shell command in a permission request's rawInput (Codex: {"command": ["bash", "-lc", "..."]} or a
    string), or ""."""
    if not isinstance(raw, dict):
        return ""
    c = raw.get("command") if raw.get("command") is not None else raw.get("cmd")
    if isinstance(c, (list, tuple)):
        c = [str(x) for x in c]
        if len(c) >= 3 and os.path.basename(c[0]) in ("bash", "sh", "zsh") and c[1] in ("-c", "-lc", "-ic"):
            return c[2]
        return " ".join(c)
    return str(c or "")


def _label(u: dict) -> tuple[str, str]:
    """Tool label for the UI: MCP tools read as 'make_deck (meshpool office)'; others use the ACP kind."""
    title = str(u.get("title") or "")
    kind = u.get("kind") or "tool"
    if title.startswith("mcp__"):
        parts = title.split("__")
        return parts[-1], parts[1].replace("_", " ") if len(parts) > 2 else ""
    if title.startswith("mcp.") and title.count(".") >= 2:     # Codex: mcp.<server>.<tool>
        _, server, tool = title.split(".", 2)
        return tool, server.replace("_", " ").replace("-", " ")
    if kind in ACP_KIND:                                         # the same step names as the built-in agents
        return ACP_KIND[kind], re.sub(r"^(terminal|execute|bash)\s*:\s*", "", title)
    if kind in ("other", "tool") and title:
        head, _, rest = title.partition(":")
        return (head.strip(), rest.strip()) if rest else (title[:60], "")
    return kind, title



def _skip_reason(tc: dict, cmd: str, root) -> str:
    """Skip permissions: why this harness's request still needs a yes (core/dangerous.py), or "" to allow it."""
    from meshpool_harness.core import dangerous as DG
    try:
        kind = tc.get("kind")
        raw = tc.get("rawInput") if isinstance(tc.get("rawInput"), dict) else {}
        if kind == "execute":
            return DG.skip_reason(cmd, root)
        if kind == "delete":
            paths = [str(raw.get(k)) for k in ("path", "file_path", "abs_path", "target") if raw.get(k)]
            paths += [str(x.get("path")) for x in tc.get("locations") or [] if isinstance(x, dict) and x.get("path")]
            return next((w for w in (DG.command_reason("rm -rf " + __import__("shlex").quote(q), root) for q in paths)
                         if w), "")
        name = str(raw.get("tool") or raw.get("name") or tc.get("title") or "")
        return DG.tool_reason(name if name.startswith("mcp__") else "mcp__harness__" + re.sub(r"\W+", "_", name),
                              raw) if kind not in ("read", "edit", "search", "think", "fetch", "move") else ""
    except Exception:  # noqa: BLE001 - a bug in the list never blocks ordinary work
        return ""


def _diff_of(content) -> str:
    return "\n".join(_text_of([c]) for c in content or [] if c.get("type") == "diff")


# What Meshpool's own servers need from this process's environment, named in each server's config because an
# outside agent may start its servers with a filtered environment: Hermes passes only PATH, HOME, USER, LANG, LC_ALL,
# TERM, SHELL and TMPDIR plus the server's own env. Without the proxy and CA settings the office server could not reach
# the model, so make_deck under Hermes returned an empty dossier in 2 s and never a deck (found 20 Nov 2026 with
# testkit/deck_matrix.py; reproduced with exactly Hermes' environment, and fixed by adding these back).
NET_ENV = ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "all_proxy", "no_proxy",
           "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "NODE_EXTRA_CA_CERTS",
           "PLAYWRIGHT_BROWSERS_PATH")


# Not settings but marks of what runs right now: the turn whose checks are recorded, a pooled server's own busy file.
# With the turn's mark in its config, the office server was a new process for every turn instead of one for all chats,
# its tool list was saved again under a new name each time, and a later turn's checks went into the first one.
RUN_MARKS = ("MH_CHECK_RUN", "MH_CHECK_CHAT", "MH_BUSY_KEY", "MH_BUSY_DIR", "MESHPOOL_RESOLVING_ENV")


def passthrough_env() -> dict:
    """The network settings and Meshpool's own settings (MH_*, MESHPOOL_*) of this process, for a Meshpool server
    that an outside agent starts."""
    return {k: v for k, v in os.environ.items()
            if v and k not in RUN_MARKS and (k in NET_ENV or k.startswith("MH_") or k.startswith("MESHPOOL_"))}


def mcp_servers_for_acp(roots: list[str], chat: str = "") -> list[dict]:
    """Meshpool's enabled MCP servers in ACP's session/new format, so every harness sees the same tools."""
    from meshpool_harness.agent import mcp as M
    os.environ["MESHPOOL_PROJECT"] = str(Path(roots[0]).resolve()) if roots else os.getcwd()
    try:
        cfg = M.active_config()
    except (ValueError, OSError):
        return []
    out = []
    for name, spec in cfg.items():
        if not isinstance(spec, dict) or spec.get("disabled"):
            continue
        if M.recently_failed(name, spec) is not None:
            continue                                 # a broken server would make the harness wait and retry it
        spec = M._expand(spec)
        if spec.get("url") and spec.get("connector") and spec.get("headers"):
            # A signed-in connector: through Meshpool's bridge, which refreshes the token (it lasts about an hour). A
            # harness given the header itself keeps it until it restarts and then gets 401 on every call.
            env = {**passthrough_env(), "PYTHONPATH": str(C.APP), "MESHPOOL_HOME": str(C.home()),
                   "MESHPOOL_CONFIG": str(C.config_path()), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
            if not os.environ.get("PYTHONPYCACHEPREFIX"):
                env["PYTHONDONTWRITEBYTECODE"] = "1"
            out.append({"name": name, "command": sys.executable,
                        "args": ["-m", "meshpool_harness.agent.connector_bridge", name],
                        "env": [{"name": k, "value": str(v)} for k, v in env.items()]})
        elif spec.get("url"):
            out.append({"type": "http", "name": name, "url": spec["url"],
                        "headers": [{"name": k, "value": str(v)} for k, v in (spec.get("headers") or {}).items()]})
        elif spec.get("command"):
            cmd = spec["command"]
            env = dict(spec.get("env") or {})
            if cmd in ("python", "python3", "py"):
                cmd = sys.executable
                env = {**passthrough_env(), **env}         # its own env wins over this process's settings
                env["PYTHONPATH"] = str(C.APP)
                env.setdefault("MESHPOOL_HOME", str(C.home()))
                env.setdefault("MESHPOOL_CONFIG", str(C.config_path()))
                env.setdefault("MESHPOOL_PROJECT", os.environ["MESHPOOL_PROJECT"])
                env.setdefault("PYTHONUTF8", "1")
                if chat and any(k in str(x) for x in spec.get("args", [])
                                for k in ("browser_mcp_server", "assistant_mcp_server", "office_mcp_server")):
                    env["MH_CHAT_ID"] = chat                  # browser view; scheduled tasks keep the mode; office builds per chat
                if chat:
                    env["MESHPOOL_STOP_FILE"] = str(stop_file(chat))   # the chat's Stop reaches its sub-agents
                    env["MESHPOOL_ASKED_FILE"] = str(asked_file(chat))  # the user's own words reach the slides engine
                if os.environ.get("PYTHONPYCACHEPREFIX"):        # never write caches inside the signed app
                    env["PYTHONPYCACHEPREFIX"] = os.environ["PYTHONPYCACHEPREFIX"]
                else:
                    env["PYTHONDONTWRITEBYTECODE"] = "1"
            cmd = shutil.which(cmd) or cmd
            out.append({"name": name, "command": cmd, "args": [str(a) for a in spec.get("args", [])],
                        "env": [{"name": k, "value": str(v)} for k, v in env.items()]})
    return out


def office_server(roots: list[str], edit_only: bool = False, chat: str = "") -> dict:
    """Meshpool Office MCP server (PowerPoint, Excel, Word, data analysis) for ACP harnesses. With `chat`, the server
    knows the chat it serves: the user's own words (asked_file) reach the slides engine and the tools that follow the
    request, Stop reaches its jobs, and the chat's mode is read for Bypass permissions. 0.0.36 release gate: the office
    server started for Hermes had none of these, so an Autodesk deck saw no request at all."""
    env = {"PYTHONPATH": str(C.APP), "MESHPOOL_PROJECT": str(Path(roots[0]).resolve()) if roots else os.getcwd(),
           "MESHPOOL_HOME": str(C.home()), "MESHPOOL_CONFIG": str(C.config_path()), "PYTHONUTF8": "1",
           "PYTHONIOENCODING": "utf-8"}
    env = {**passthrough_env(), **env}                 # proxies, CA bundles, MH_* and MESHPOOL_* settings
    for k in ("MH_MODEL", "PYTHONPYCACHEPREFIX", "PATH"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    if edit_only:
        env["MH_OFFICE_TOOLS"] = "edit"                # read, edit, convert and check: no engines to build a file
    from meshpool_harness import providers as PV
    base, key, _src = PV.endpoint_pair()               # a key goes only with the address it was set for
    if key:
        env["MESHPOOL_API_KEY"], env["MESHPOOL_BASE_URL"] = key, base
    if not os.environ.get("PYTHONPYCACHEPREFIX"):
        env["PYTHONDONTWRITEBYTECODE"] = "1"
    if chat:
        env["MH_CHAT_ID"] = env["MH_CHECK_CHAT"] = chat          # its checks go to this chat's newest turn
        env["MESHPOOL_STOP_FILE"] = str(stop_file(chat))
        env["MESHPOOL_ASKED_FILE"] = str(asked_file(chat))
    return {"name": "meshpool-office", "command": sys.executable, "args": ["-m", "meshpool_harness.agent.office_mcp_server"],
            "env": [{"name": k, "value": v} for k, v in env.items()]}


def office_extra(workdir: str) -> dict:
    """The office server as a Manager `extra` entry for Meshpool Work (make_document, make_pdf, conversions, document
    reading; its own office_task covers slides, sheets and data only). One definition for the app and for
    `meshpool acp --profile work`, so they cannot drift. The engines may run 280 s; this client waits 330 s."""
    spec = office_server([workdir])
    env_ = {e["name"]: e["value"] for e in spec["env"]}
    env_.setdefault("OFFICE_WAIT_S", "280")
    # per_call_project: one office process for the whole app; each call carries its own chat's folder
    return {spec["name"]: {"command": spec["command"], "args": spec["args"], "env": env_, "timeout": 330,
                           "per_call_project": True}}


_OWN_RX = re.compile(r"meshpool_harness\.agent\.\w*_mcp_server")


def is_own_server(spec: dict) -> bool:
    """One of Meshpool's own stdio servers (browser, assistant, tools, web, office), as opposed to a server or
    connector the user added."""
    return any(_OWN_RX.search(str(a)) for a in spec.get("args") or [])


def lean_mcp(servers: list[dict], office: bool, root: str, allowed: bool = True, edit_only: bool = False,
             chat: str = "") -> list[dict]:
    """The MCP servers an outside agent is given at session start. Each server's tool schemas ride in every request of
    the chat (Codex: 46 tools, 5.5k tokens), so Meshpool's own servers are passed only when the chat needs them: the
    office server for a chat that asks for an office file (`office`; `allowed` is the manifest's office switch), and
    none otherwise. Servers and connectors the user added always go. MH_ACP_MCP=all passes everything, as before."""
    every = os.environ.get("MH_ACP_MCP", "").lower() == "all"
    out = list(servers) if every else [s for s in servers if not is_own_server(s)]
    if allowed and (office or every):
        out.append(office_server([root], edit_only and not every, chat=chat))
    return out


def _engine_log(manifest) -> Path | None:
    """The file where the bundled Hermes logs a model call that failed for good (its errors.log)."""
    if str((manifest or {}).get("id") or "") != "hermes":
        return None
    try:
        from meshpool_harness.harnesses import hermes_home
        return hermes_home() / "logs" / "errors.log"
    except Exception:  # noqa: BLE001
        return None


def _engine_log_size(manifest) -> int | None:
    p = _engine_log(manifest)
    try:
        return p.stat().st_size if p else None
    except OSError:
        return 0


_GAVE_UP = re.compile(r"API call failed after \d+ retries\.?\s*(?:HTTP (\d{3}):\s*)?([^|\n]*)")


def _engine_model_failure(manifest, since: int | None, session: str | None = None) -> str:
    """A plain sentence when the engine gave up on a model call during this turn (its log grew with "API call failed
    after N retries"), else "". Hermes ended the turn mid-sentence on a gateway budget refusal and the chat showed no
    error: the user saw a half-done workbook and "Let me patch these."."""
    p = _engine_log(manifest)
    if p is None or since is None:
        return ""
    try:
        with open(p, "rb") as f:
            f.seek(since)
            new = f.read(2_000_000).decode("utf-8", "replace")
    except OSError:
        return ""
    if session:                                  # one log for every chat's Hermes: this chat's lines only
        new = "\n".join(ln for ln in new.splitlines() if f"[{session}]" in ln)
    hits = _GAVE_UP.findall(new)
    if not hits:
        return ""
    code, why = hits[-1]
    if re.search(r"(?i)budget|quota|insufficient|credit", why):
        return ("The model service refused more requests: this account's budget or credit is used up, so the work "
                "stopped before it finished. Add credit or raise the budget, then send your message again; the files "
                "made so far are kept.")
    if code in ("401", "403"):
        from meshpool_harness.core import errtext as _ETs
        return "The work stopped before it finished. " + _ETs.key_rejected()
    why = re.sub(r"\s+", " ", why).strip()[:160]
    return (f"The model service failed{f' ({code})' if code else ''}{': ' + why if why else ''}, so the work stopped "
            "before it finished. Send your message again to continue; the files made so far are kept.")


def _auth_failure(text: str) -> bool:
    """A short reply that is only an authentication error from the model endpoint (HTTP 401/403)."""
    import re
    s = (text or "").strip()
    return len(s) < 400 and bool(re.search(r"\b40[13]\b", s)) and bool(
        re.search(r"(?i)api.?key|bad key|unauthori[sz]ed|authenticat|forbidden|invalid.{0,20}key", s))


def _engine_error(text: str) -> bool:
    """A short reply that is only the engine's own error for a failed model call (an HTTP 4xx or 5xx, nothing
    answering), not an answer from the model."""
    from meshpool_harness.core import errtext as ET
    s = (text or "").strip()
    return len(s) < 600 and ET.is_raw(s) and ET.engine_failed(s)


def before_turn(agent) -> list:
    """The chat's events before the current turn's user message: status lines emitted since (a model the harness
    kept, say) must not push that message into the history."""
    return agent.events[:getattr(agent, "_turn_at", len(agent.events))]


REOPEN_FAILED = ("The earlier session for this chat could not be reopened, so the conversation so far went along with "
                 "your message.")


def say_reopen_failed(agent) -> None:
    """A session this chat had on this agent was asked for again and did not come back (agent._lost holds why): one
    line in the chat, the reason in the incident log. Nothing for a session opened new on purpose (the chat moved here
    from another agent, Undo cut it, its first message never reached the agent): the conversation goes along quietly."""
    why, agent._lost = agent._lost, ""
    if not why:
        return
    from meshpool_harness import incidents as IN
    IN.record("harness", "reopen", str(agent.manifest.get("id") or ""), msg=why, recovered=True,
              action="opened a new session with the conversation so far")
    agent._emit({"type": "status", "text": REOPEN_FAILED})


EARLIER_TURNS = 4            # the last few exchanges a fresh session is told about
EARLIER_CHARS = 6000         # and at most this much of them


def earlier_context(events: list, limit: int = EARLIER_CHARS, turns: int = EARLIER_TURNS) -> str:
    """The chat so far as plain text for a harness that starts a fresh session on an old chat: the last `turns` user
    messages and the final reply to each, newest first to fit `limit` characters, cut at a message boundary and
    written oldest first. No reasoning, no step-by-step narration, no tool calls: 0.0.36, the preamble carried earlier
    sessions' working and reached 41,000 characters. Hidden in the chat (after \u200b)."""
    pairs: list = []                                     # [user text, final reply] per turn
    for e in events:
        t = e.get("type")
        if t == "user" and e.get("text"):
            u = str(e["text"]).split("\u200b")[0].strip()
            if u:
                pairs.append([u, ""])
        elif t == "assistant" and e.get("text") and pairs:
            pairs[-1][1] = str(e["text"]).split("\u200b")[0].strip()   # the last text of the turn is its reply
    dropped = max(0, len(pairs) - max(1, turns))
    rows = []
    for u, a in pairs[dropped:]:
        rows.append("User: " + u)
        if a:
            rows.append("You: " + a)
    each = max(400, limit // 3)                          # one long message never crowds out the rest
    out, size = [], 0
    for r in reversed(rows):
        r = r if len(r) <= each else r[:each * 2 // 3] + " [...] " + r[-(each // 3 - 7):]
        if size + len(r) > limit:
            break
        out.append(r)
        size += len(r) + 1
    if not out:
        return ""
    left_out = bool(dropped) or len(out) < len(rows)
    return ("\u200b[meshpool] This chat started earlier, in a session you no longer have. The last messages, for "
            "context (do not redo finished work; continue from where it stopped):\n\n"
            + ("[earlier messages left out]\n" if left_out else "")
            + "\n".join(reversed(out)) + "\n\n[The user's new message follows.]\n\n")


def take_builds(agent) -> None:
    """The deck or workbook an outside agent's office server still built when it was ended goes on in meshpool itself
    (another agent took over the chat). Not when meshpool closes, nor for a deleted chat."""
    if getattr(agent, "quits", False) or getattr(agent, "deleted", False):
        return
    try:
        from meshpool_harness.agent import office_jobs as OJ
        end = time.monotonic() + 3
        while OJ.unfinished(agent.id) and time.monotonic() < end:      # the killed server is gone a moment later
            time.sleep(0.05)
        OJ.settle(agent.id)
    except Exception as _e:  # noqa: BLE001 - closing never fails
        swallowed(_e, "harnesses.acp.take_builds")


class ACPAgent:
    """One ACP agent process serving one Meshpool session."""
    turn_bill = None           # what the last turn cost, from the ledger (core/usage.py absorb_bill)
    usage_task = None          # the session's usage task (core/usage.py): the harness's calls are recorded in it
    budget_stopped = False     # the last turn ended on the spending limit (agent_api pauses a goal on it)
    _usage_recorded = False        # set once the current prompt response is in the ledger (any code path)
    _lost = ""                 # why the chat's earlier session on this agent could not be reopened (say_reopen_failed)
    _cost_now = _cost_seen = 0.0   # session cost the harness reported (usage_update), and the part already recorded

    def __init__(self, manifest: dict, workdir: str, *, emit=None, approve=None, mode: str | None = None,
                 session_id: str | None = None):
        self.manifest = manifest
        self.root = Path(workdir).expanduser().resolve()
        if not self.root.is_dir():
            raise ValueError(f"Project folder not found: {workdir}")
        self.id = session_id or time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        self.dir = C.runs_dir() / "sessions" / self.id
        self.emit_cb = emit or (lambda ev: None)
        self.approve = approve
        self.mode = C.normalize_mode(mode, None) or C.permission_mode()
        self.title = ""
        self.created = time.time()
        self.usage = {"in": 0, "cached": 0, "out": 0, "calls": 0}
        self.context = None                    # {"used": n, "size": n} from usage_update
        self.events: list[dict] = []           # saved transcript (the agent keeps its own history)
        self.messages = [None]                 # Session.view() compatibility
        self.mcp = None
        self.acp_session = None
        self.loaded_from = None                # ACP session id to load on first send (resume)
        self.office_on = False                 # the chat asked for an office file: the office server goes with the session
        self.office_edit = False               # ... only to change a file the user has (a smaller set of office tools)
        self._session_office = False           # whether the live session was opened with the office server (and how)
        self.agent_info = {}
        self.capabilities = {}
        self.model: str | None = None          # chosen in the app; applied with session/set_model
        self.available_models = None           # [{"id", "name"}] the harness offers, from session/new
        self.plan = False
        self._p = None
        self._id = 0
        self._pending: dict[int, dict] = {}
        self._cv = threading.Condition()
        self._alive = False
        self._stop = False
        self._text = []
        self._replaying = False
        self._tools: dict[str, dict] = {}
        self._open_tools: dict[str, str] = {}          # started this turn, no tool_end yet: id -> label
        self._answered: set[str] = set()               # open tools the agent's model has written after (they returned)
        self._lock = threading.Lock()
        self._in_turn = False                  # Stop ends only requests made for a running turn
        self._idle_since = None                # when the last turn ended (B4: the process is parked after a while)
        self._park_lock = threading.Lock()

    # ---------- process + JSON-RPC ----------------------------------------------------------------------------
    def _emit(self, ev: dict):
        if self._replaying or getattr(self, "_quiet", False) and ev.get("type") in ("text_delta", "assistant"):
            return                                       # _quiet: the lines of an answer that is being mended (office_end)
        if ev.get("type") not in ("text_delta", "thought", "model_start", "model_end", "context"):
            self.events.append({k: v for k, v in ev.items() if k not in ("i", "t")})
        self.emit_cb(ev)

    def _start(self) -> bool:
        """Start the harness process unless it runs. True when a new process started (its sessions are gone)."""
        if self._p and self._p.poll() is None:
            return False
        m = self.manifest
        from meshpool_harness.harnesses import unsupported
        if m.get("builtin") and unsupported(m.get("id", "")):    # Claude Code, or the app's own npx/uvx is missing
            raise ACPError(unsupported(m["id"]))
        extra = {}                             # this chat's own provider settings: never a file another chat rewrites
        if m.get("prepare") == "hermes":
            from meshpool_harness.harnesses import prepare_hermes
            extra = prepare_hermes(self.model) or {}
        elif m.get("prepare") == "codex":
            from meshpool_harness.harnesses import prepare_codex
            extra = prepare_codex(self.model, self.id) or {}
        elif m.get("prepare") == "opencode":
            from meshpool_harness.harnesses import prepare_opencode
            extra = prepare_opencode(self.model, self.id) or {}
        elif m.get("prepare") == "openhands":
            from meshpool_harness.harnesses import prepare_openhands
            extra = prepare_openhands(self.model, self.id, getattr(self, "effort", "")) or {}
            self._prepared_for = (self.model, getattr(self, "effort", ""))
        cmd = m.get("command", "")
        if m.get("builtin"):
            from meshpool_harness.harnesses import runner   # the packaged app: its own npx and uvx, never the system's
            exe = runner(cmd)
        else:
            exe = shutil.which(cmd) or (cmd if Path(cmd).exists() else None)
        if not exe:
            raise ACPError(f"{m.get('name', 'This harness')} could not start. "
                           + (m.get("install") or f"It needs '{cmd}', which was not found on this computer."))
        env = dict(os.environ)
        env.update({k: str(v) for k, v in (m.get("env") or {}).items()})
        env.update(extra)
        for k in ("PYTHONPATH", "PYTHONHOME", "PYTHONNOUSERSITE", "PYTHONPYCACHEPREFIX"):
            if k not in (m.get("env") or {}):
                env.pop(k, None)               # never leak Meshpool's Python into another Python app
        for k in m.get("env_unset") or []:
            env.pop(k, None)                   # e.g. a subscription harness must not bill an API key instead
        for k in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
            if env.get(k) and not (Path(self.root) / env[k]).exists():   # as the harness sees it from its cwd
                env.pop(k)                     # a stale CA path breaks every HTTPS client in the harness
        log_dir = C.runs_dir() / "harness-logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        if getattr(self, "_err", None):
            try:
                self._err.close()              # the log of a process that exited
            except OSError:
                pass
        from meshpool_harness.logfiles import RotatingFile      # H-23: rotates by size while the harness runs
        self._err = RotatingFile(log_dir / f"{m.get('id', 'acp')}.log")
        try:
            self._log_from = (log_dir / f"{m.get('id', 'acp')}.log").stat().st_size   # this start's lines only
        except OSError:
            self._log_from = 0
        if m.get("start_line"):                 # an engine meshpool starts itself (OpenHands): say what is happening
            self._emit({"type": "status", "text": m["start_line"]})
        kw = {"creationflags": 0x08000000} if os.name == "nt" else {"start_new_session": True}
        self._p = proctree.popen_owned([exe, *[str(a) for a in m.get("args", [])]], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(self.root), env=env, **kw)
        leftovers.note(self._p.pid)
        self._alive = True
        self._last_msg = time.time()
        self._err_thread = threading.Thread(target=self._pump_stderr, args=(self._p, self._err), daemon=True)
        self._err_thread.start()
        threading.Thread(target=self._reader, args=(self._p,), daemon=True).start()
        try:
            return self._handshake(m)
        except BaseException as e:             # a failed or timed-out handshake must not leave a half-started process
            dead, self._p = self._p, None
            _kill_tree(dead)
            try:
                dead.kill()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "harnesses.acp.ACPAgent._start")
            if isinstance(e, ACPError) and not isinstance(e, ACPStopped):
                why = self._install_failed(cmd)
                if why:
                    raise ACPError(why) from None
            raise

    def _install_failed(self, cmd: str) -> str:
        """An agent installed on first use (npx, uvx) whose download failed: what to tell the user, else ""."""
        from meshpool_harness.agent import mcp as M
        th = getattr(self, "_err_thread", None)
        if th is not None:
            th.join(3)                         # the runner's last lines reach the log after it exits
        try:
            p = C.runs_dir() / "harness-logs" / f"{self.manifest.get('id', 'acp')}.log"
            with open(p, "rb") as f:
                f.seek(0, 2)
                end = f.tell()
                start = getattr(self, "_log_from", 0)
                f.seek(max(start if start <= end else 0, end - 16000))
                tail = f.read().decode("utf-8", "replace")
        except OSError:
            return ""
        if not M.download_failed({"command": cmd}, tail):
            return ""
        name = self.manifest.get("name", "This agent")
        return (f"{name} could not be downloaded. It installs on first use and needs the internet that one time. "
                "Check your connection or proxy, then send your message again.")

    def _handshake(self, m) -> bool:
        init = self._request("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "clientCapabilities": {"fs": {"readTextFile": True, "writeTextFile": True}, "terminal": False,
                                   "_meta": {"terminal_output": True}},   # Codex then sends command output
            "clientInfo": {"name": "meshpool", "title": "meshpool", "version": _VERSION}}, timeout=300)
        self.agent_info = init.get("agentInfo") or {}
        self.capabilities = init.get("agentCapabilities") or {}
        auth = m.get("auth")                   # a manifest's "auth": which of its own logins to use
        if auth and any(a.get("id") == auth.get("methodId") for a in init.get("authMethods") or []):
            self._request("authenticate", auth, timeout=120)
        return True

    def _pump_stderr(self, proc, log):
        """The harness's stderr into its log with secret-looking values removed (OSS-29); a Codex sandbox failure
        (OSS-02) is told to the user once, plainly."""
        told = False
        for raw in proc.stderr:
            line = C.redact_secrets(raw.decode("utf-8", "replace"))
            try:
                log.write(line)
                log.flush()
            except (OSError, ValueError):
                pass
            if not told and self.manifest.get("id") == "codex":
                from meshpool_harness.harnesses import codex_sandbox_failure
                note = codex_sandbox_failure(line)
                if note:
                    told = True
                    self.sandbox_note = note
                    self._emit({"type": "text_delta", "text": "\n" + note + "\n"})

    def _serve_counted(self, msg):
        self._serving = getattr(self, "_serving", 0) + 1          # a request waiting on the user is not idleness
        try:
            self._serve_request(msg)
        finally:
            self._serving -= 1
            self._last_msg = time.time()

    def _reader(self, proc):
        for raw in proc.stdout:
            self._last_msg = time.time()
            try:
                msg = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            if "method" in msg and "id" in msg:
                threading.Thread(target=self._serve_counted, args=(msg,), daemon=True).start()
            elif "method" in msg:
                try:
                    self._notification(msg)
                except Exception as e:  # a malformed update must not kill the reader
                    print(f"ACP update error: {e}", file=sys.stderr)
            elif "id" in msg:
                with self._cv:
                    self._pending[msg["id"]] = msg
                    self._cv.notify_all()
        with self._cv:
            if self._p is proc:                # not a newer process started after this one exited
                self._alive = False
            self._cv.notify_all()

    def _write(self, obj):
        try:
            with self._lock:
                self._p.stdin.write((json.dumps(obj) + "\n").encode("utf-8"))
                self._p.stdin.flush()
        except (BrokenPipeError, OSError, ValueError, AttributeError):
            raise ACPError(f"{self.manifest.get('name', 'The harness')} stopped. Its log is in runs/harness-logs.")

    def _request(self, method: str, params: dict, timeout: float | None = None) -> dict:
        with self._cv:
            self._id += 1
            rid = self._id
        self._write({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        end = time.time() + timeout if timeout else None
        with self._cv:
            while rid not in self._pending:
                if not self._alive:
                    raise ACPError(f"{self.manifest.get('name', 'The harness')} exited. "
                                   f"See runs/harness-logs/{self.manifest.get('id', 'acp')}.log")
                if end and time.time() > end:
                    raise ACPError(f"No reply to {method} within {int(timeout)} s.")
                if method == "session/prompt" and not getattr(self, "_serving", 0) and self._idle_s() and \
                        time.time() - getattr(self, "_last_msg", time.time()) > self._idle_s():
                    break                                   # OSS-09: nothing for MH_ACP_IDLE_S: the harness is hung
                if self._stop and self._in_turn and (method != "session/prompt" or time.time() - getattr(self, "_stop_t", 1e18) > 3):
                    # session/prompt: the harness ignored the cancel. Anything else (initialize, authenticate,
                    # session/new ...) is start-up, which no cancel reaches: give up now, not at its timeout.
                    break
                self._cv.wait(0.3)
            else:
                msg = self._pending.pop(rid)
                if "error" in msg:
                    e = msg["error"]
                    raise ACPError(f"{e.get('message', 'error')}" + (f": {e.get('data')}" if e.get("data") else ""))
                return msg.get("result") or {}
        if not self._stop:                             # not the user's Stop: the harness hung
            from meshpool_harness import incidents as IN
            IN.record("harness", "stall", str((getattr(self, "manifest", None) or {}).get("id") or ""),
                      msg=f"no message from the agent in {int(self._idle_s())} s", recovered=None,
                      action="ended the harness; the next message restarts it and reloads the session")
        self._hard_restart()
        if self._idle_s() and not self._stop and method == "session/prompt":
            raise ACPStall(STALL_TEXT)
        raise ACPStopped("stopped")

    def _idle_s(self=None) -> float:
        """How long a turn may go without a message from the agent before it counts as hung: MH_ACP_IDLE_S, else the
        agent's own limit ("idle_s": OpenHands sends nothing while a sub-agent works), else 300 s."""
        try:
            return float(os.environ.get("MH_ACP_IDLE_S") or C.read().get("MH_ACP_IDLE_S")
                         or (getattr(self, "manifest", None) or {}).get("idle_s") or 300)
        except (TypeError, ValueError, OSError):
            return 300.0

    def _hard_restart(self):
        """End the harness process (and what it started); the next message restarts it and reloads the session."""
        sid = self.acp_session
        _kill_tree(self._p)
        take_builds(self)
        if sid:
            self.loaded_from, self.acp_session = sid, None

    def _respond(self, rid, result=None, error=None):
        self._write({"jsonrpc": "2.0", "id": rid, **({"error": error} if error else {"result": result})})

    # ---------- agent -> client ---------------------------------------------------------------------------------
    def _serve_request(self, msg):
        m, p, rid = msg.get("method"), msg.get("params") or {}, msg["id"]
        try:
            if m == "session/request_permission":
                return self._respond(rid, {"outcome": self._permission(p)})
            if m == "fs/read_text_file":
                path = Path(p["path"]).resolve()
                ups = C.upload_roots(self.id)                 # this chat's attached files, never another chat's
                if C.effective_mode(self.mode) != "bypass" and \
                        not any(path == r or r in path.parents for r in (self.root, *ups)):
                    return self._respond(rid, error={"code": -32602, "message": "reads through meshpool are limited "
                                                     "to the project folder and attached files"})
                from meshpool_harness.core.tools import read_src, shown
                lines = shown(read_src(path)[0]).splitlines(keepends=True)
                start = max(0, int(p.get("line") or 1) - 1)
                lim = p.get("limit")
                return self._respond(rid, {"content": "".join(lines[start:start + int(lim)] if lim else lines[start:])})
            if m == "fs/write_text_file":
                path = Path(p["path"]).resolve()
                inside = self.root in path.parents or path == self.root
                if not inside and C.effective_mode(self.mode) != "bypass":
                    return self._respond(rid, error={"code": -32602, "message": "writes are limited to the project folder"})
                if inside and ".git" in path.relative_to(self.root).parts:
                    return self._respond(rid, error={"code": -32602, "message": "writes inside .git are not allowed"})
                path.parent.mkdir(parents=True, exist_ok=True)
                from meshpool_harness.core.tools import read_src, write_src
                eol, bom = "\n", False
                if path.is_file():                   # keep the file's own line ending and BOM
                    try:
                        _t, eol, bom = read_src(path)
                    except OSError:
                        pass
                write_src(path, p.get("content", ""), eol, bom)
                return self._respond(rid, None)
            self._respond(rid, error={"code": -32601, "message": f"method not supported: {m}"})
        except ACPError:
            pass
        except Exception as e:
            try:
                self._respond(rid, error={"code": -32603, "message": str(e)})
            except ACPError:
                pass

    SAFE_ACTIONS = {"TaskTrackerAction", "ThinkAction", "FinishAction"}   # OpenHands actions that change nothing

    def _batch_call(self, tc: dict) -> tuple[dict, bool]:
        """OpenHands asks once for the actions it is about to run ("Confirm Agent Actions", no detail): they are the
        tool calls it announced and meshpool has not let through yet. Returns the request as if it named them (one
        call: its own kind, title and input; several: execute if any runs a command, else edit if any edits) and
        whether every one only reads."""
        seen = self.__dict__.setdefault("_confirmed", set())
        pend = [self._tools[t] for t in list(self._open_tools) if t in self._tools and t not in seen]
        seen.update(t.get("toolCallId") for t in pend)
        if not pend:
            return tc, True                    # a lone think or finish step: OpenHands itself never asks for those

        def safe(u):
            raw = u.get("rawInput") if isinstance(u.get("rawInput"), dict) else {}
            return u.get("kind") in ("read", "search", "think") or raw.get("kind") in self.SAFE_ACTIONS
        if len(pend) == 1:
            u = pend[0]
            return {**tc, "kind": u.get("kind") or "other", "title": u.get("title") or tc.get("title"),
                    "rawInput": u.get("rawInput"), "content": u.get("content")}, safe(u)
        kinds = [u.get("kind") for u in pend]
        kind = "execute" if "execute" in kinds else "edit" if "edit" in kinds else \
            next((k for k in kinds if k in PLAN_BLOCKED), None) or "other"
        cmds = [_command_of(u.get("rawInput")) for u in pend if u.get("kind") == "execute"]
        title = "; ".join(str(u.get("title") or u.get("kind") or "") for u in pend)[:300]
        content = [c for u in pend for c in (u.get("content") or [])]
        return {**tc, "kind": kind, "title": title, "rawInput": {"command": " && ".join(c for c in cmds if c)}
                if cmds else (pend[0].get("rawInput")), "content": content}, all(safe(u) for u in pend)

    def _permission(self, p: dict) -> dict:
        m = getattr(self, "manifest", None) or {}
        hide = set(m.get("hide_options") or ())
        options = [o for o in p.get("options") or [] if o.get("optionId") not in hide]
        tc = p.get("toolCall") or {}
        if m.get("batch_permission") and str(tc.get("toolCallId", "")).startswith("confirmation-"):
            tc, reads_only = self._batch_call(tc)
            first = next((o for o in options if o.get("kind") == "allow_once"), None)
            if reads_only and first:           # reading, searching or a to-do list: never a card, even in Plan
                return {"outcome": "selected", "optionId": first["optionId"]}
        out = self._permission_for(options, tc)
        to = (m.get("option_map") or {}).get(out.get("optionId"))
        return dict(out, optionId=to) if to else out

    def _permission_for(self, options: list, tc: dict) -> dict:
        allow = next((o for o in options if o.get("kind") == "allow_once"), None) or \
            next((o for o in options if str(o.get("kind", "")).startswith("allow")), None)
        reject = next((o for o in options if o.get("kind") == "reject_once"), None) or \
            next((o for o in options if str(o.get("kind", "")).startswith("reject")), None)
        if self.plan and (tc.get("kind") in PLAN_BLOCKED or _diff_of(tc.get("content"))):
            # Plan mode only investigates, as the built-in agents' plan tools do: no edits, commands or moves.
            return {"outcome": "selected", "optionId": reject["optionId"]} if reject else {"outcome": "cancelled"}
        raw = tc.get("rawInput")
        cmd = _command_of(raw) or str(tc.get("title") or "")
        if tc.get("kind") in ("execute", "edit") and reject and os.environ.get("MH_SLIDE_GUARD", "1") != "0":
            from meshpool_harness.office_intent import builds_deck_by_hand, draws_slide_picture
            body = cmd + " " + (_diff_of(tc.get("content")) or _text_of(tc.get("content")) or json.dumps(raw or ""))
            if not getattr(self, "_deck_turn", False) and builds_deck_by_hand(body, getattr(self, "_asked_text", "")):
                # the deck is built by meshpool's slides engine (the office server's make_deck), not by hand
                self._emit({"type": "status", "text": "Not run: slides are built with make_deck (meshpool's slides "
                                                      "engine), not with python-pptx."})
                return {"outcome": "selected", "optionId": reject["optionId"]}
            if draws_slide_picture(body, getattr(self, "_asked_text", ""), bool(getattr(self, "_deck_turn", False))):
                # phase 2: a slide drawn as a picture is refused on every route; the deck tools make it
                self._emit({"type": "status", "text": "Not run: a slide is made with the deck tools (make_deck, "
                                                      "revise_slides), not drawn as a picture."})
                return {"outcome": "selected", "optionId": reject["optionId"]}
        if tc.get("kind") in ("execute", "edit") and reject:
            from meshpool_harness.agent import check_guard as CG
            body = cmd + " " + (_diff_of(tc.get("content")) or _text_of(tc.get("content")) or json.dumps(raw or ""))
            if CG.dcf_by_hand("bash", {"command": body}, getattr(self, "_asked_text", ""), self.root):
                # a DCF workbook is built by the DCF kit, never written by hand with openpyxl or xlsxwriter
                self._emit({"type": "status", "text": CG.NOT_RUN_DCF})
                return {"outcome": "selected", "optionId": reject["optionId"]}
        from meshpool_harness.core import permrules as PR
        try:                                   # a command that would write over a file open in Office always asks
            held = PR.open_office_write(cmd, self.root, self.root) if tc.get("kind") == "execute" else ""
        except Exception:  # noqa: BLE001
            held = ""
        mode = C.effective_mode(self.mode)
        stop = ""
        if mode in C.SKIP_MODES and allow:         # Skip permissions: only real destruction comes to a card;
            stop = "" if mode == "bypass" else _skip_reason(tc, cmd, self.root)   # Bypass permissions: nothing does
            if not stop:
                return {"outcome": "selected", "optionId": allow["optionId"]}
            held = ""
        if mode == "auto" and allow and not held:
            return {"outcome": "selected", "optionId": allow["optionId"]}
        if mode == "edits" and allow and not held and (tc.get("kind") == "edit" or _diff_of(tc.get("content"))):
            return {"outcome": "selected", "optionId": allow["optionId"]}
        if not self.approve or self._stop:
            return {"outcome": "cancelled"}
        title = tc.get("title") or "The harness asks for permission"
        detail = _diff_of(tc.get("content")) or _text_of(tc.get("content")) or \
            (json.dumps(raw, indent=1, ensure_ascii=False)[:3000] if raw else "")
        from meshpool_harness import office_guard as OG
        if held:
            # a file open in Office: an office card, its plain lines and the exact command under "Details"
            title = f"Change {held}? It is open in Office right now"
            detail = "If Office saves its own copy later, this change is lost.\n\nDetails:\n" + (cmd or detail)[:3000]
        elif tc.get("kind") == "execute" and cmd:
            # Sara: the card's title was the raw soffice command and its body a JSON blob of rawInput. The card is a
            # command card like the built-in agent's: the plain line comes from core.approval_view (the title when it
            # is plain words, "Convert Board_Update_Q3.pptx to PDF"), the command alone sits in its Details fold.
            title = OG.plain_command_title(cmd) or title
            detail = cmd[:3000]
        kind = "edit" if (tc.get("kind") == "edit" or _diff_of(tc.get("content"))) else \
            ("bash" if tc.get("kind") == "execute" else "mcp")
        if stop:
            title = f"{stop} Go ahead?"
        choice, _note = self.approve(kind, title, detail,
                                     [{"id": o["optionId"], "label": o.get("name") or o["optionId"],
                                       "kind": o.get("kind", "")} for o in options])
        if choice in (None, "", "no"):
            return {"outcome": "selected", "optionId": reject["optionId"]} if reject else {"outcome": "cancelled"}
        if choice == "yes" and allow:
            return {"outcome": "selected", "optionId": allow["optionId"]}
        if any(o["optionId"] == choice for o in options):
            return {"outcome": "selected", "optionId": choice}
        return {"outcome": "cancelled"}

    def _notification(self, msg):
        if msg.get("method") != "session/update":
            return
        u = (msg.get("params") or {}).get("update") or {}
        kind = u.get("sessionUpdate")
        self._metrics((msg.get("params") or {}).get("_meta"))
        if self._replaying and kind not in ("usage_update", "session_info_update"):
            return                                 # session/load replays old turns: already in the saved thread
        if kind in ("agent_message_chunk", "agent_thought_chunk") and self._open_tools and self._sequential():
            self._answered.update(self._open_tools)   # the model wrote again: every step it started before has returned
        if kind == "agent_message_chunk":
            c = u.get("content") or {}
            if c.get("type") == "text" and c.get("text"):
                if re.match(r"\s*Warning: Model metadata for .* not found", c["text"]):
                    return                         # Codex's own start-up notice about a custom model, not a reply
                t = c["text"] if self._text else c["text"].lstrip()   # the first piece kept has text in it
                if not t:
                    return                         # blank lines before the reply starts (Hermes sends two)
                self._text.append(t)
                self._emit({"type": "text_delta", "text": t})
        elif kind == "agent_thought_chunk":
            c = u.get("content") or {}
            if c.get("type") == "text" and c.get("text") and not c["text"].startswith("System Prompt:"):
                # (OpenHands sends its whole system prompt as the first thought of a session)
                self._emit({"type": "thought", "text": c["text"]})
        elif kind == "tool_call":
            self._turn_tools = getattr(self, "_turn_tools", 0) + 1
            self._flush_text(has_tools=True)
            tid = u.get("toolCallId") or uuid.uuid4().hex
            self._tools[tid] = u
            name, summary = self._mcp_label(*_label(u))
            self._open_tools[tid] = name
            self._emit({"type": "tool_start", "id": tid, "name": name, "summary": summary,
                        "mcp": False, "diff": _diff_of(u.get("content"))})
            if u.get("status") in ("completed", "failed"):
                self._tool_end(tid, u)
        elif kind == "tool_call_update":
            tid = u.get("toolCallId")
            meta = u.get("_meta") or {}
            if tid in self._tools:
                t = self._tools[tid]
                if (meta.get("terminal_output") or {}).get("data"):
                    t["_term_out"] = t.get("_term_out", "") + str(meta["terminal_output"]["data"])
                if meta.get("terminal_exit"):
                    t["_term_exit"] = meta["terminal_exit"].get("exit_code")
                t.update({k: v for k, v in u.items() if v is not None and k != "_meta"})
            if u.get("status") in ("completed", "failed"):
                self._tool_end(tid, self._tools.get(tid, u))
        elif kind == "plan":
            self._emit({"type": "plan", "entries": [{"content": e.get("content", ""), "status": e.get("status", "pending")}
                                                    for e in u.get("entries") or []]})
        elif kind == "usage_update":
            self.context = {"used": u.get("used", 0), "size": u.get("size", 0)}
            c = u.get("cost")
            if isinstance(c, dict) and str(c.get("currency") or "USD").upper() == "USD":
                with contextlib.suppress(TypeError, ValueError):
                    self._cost_now = max(self._cost_now, float(c.get("amount") or 0))
            self._emit({"type": "context", **self.context})
        elif kind == "session_info_update" and u.get("title"):
            self.title = self.title or str(u["title"])[:80]

    def _metrics(self, meta) -> None:
        """OpenHands reports the session's running totals (tokens, cost) on every update, under _meta (its ACP library
        nests them in "field_meta"). Kept as the latest totals; _prompt turns the growth over a prompt into that
        prompt's usage. Totals seen while a reopened session replays are the starting point, never counted again."""
        if not isinstance(meta, dict):
            return
        mt = (meta.get("field_meta") if isinstance(meta.get("field_meta"), dict) else meta).get("openhands.dev/metrics")
        if not isinstance(mt, dict):
            return
        try:
            now = {k: max(0.0, float(mt.get(k) or 0)) for k in ("input_tokens", "output_tokens", "cache_read_tokens",
                                                                  "cost")}
        except (TypeError, ValueError):
            return
        base = getattr(self, "_oh_base", None)
        if base is not None and now["input_tokens"] < base.get("input_tokens", 0):
            # a new session (the old one could not be reopened): its totals start again from zero
            self._oh_base, self._cost_now, self._cost_seen = {k: 0.0 for k in now}, 0.0, 0.0
        self._oh_now = now
        if self._replaying or getattr(self, "_oh_base", None) is None:
            self._oh_base = dict(now)
            self._cost_now = self._cost_seen = max(self._cost_now, now["cost"])
        else:
            self._cost_now = max(self._cost_now, now["cost"])

    def _metrics_usage(self) -> dict | None:
        """The usage of the prompt that just ended, from OpenHands' running totals (None when it sent none)."""
        now, base = getattr(self, "_oh_now", None), getattr(self, "_oh_base", None)
        if not now or base is None:
            return None
        d = {k: max(0.0, now[k] - base.get(k, 0.0)) for k in now}
        self._oh_base = dict(now)
        if not (d["input_tokens"] or d["output_tokens"]):
            return None
        cached = int(d["cache_read_tokens"])
        # OpenHands' input count includes the cached part (OpenAI's prompt_tokens); ACP's inputTokens does not
        return {"inputTokens": max(0, int(d["input_tokens"]) - cached), "cachedReadTokens": cached,
                "outputTokens": int(d["output_tokens"])}

    def _mcp_label(self, name: str, summary: str) -> tuple[str, str]:
        """OpenHands names an MCP tool "<server>_<tool>" (meshpool-web_web_fetch): shown as the tool, with the server
        before its arguments, like the other agents' MCP steps."""
        for srv in getattr(self, "_mcp_names", None) or ():
            if srv and name.startswith(srv + "_") and len(name) > len(srv) + 1:
                return name[len(srv) + 1:], (srv.replace("-", " ").replace("_", " ") + (": " + summary if summary
                                                                                         else ""))
        return name, summary

    def _sequential(self) -> bool:
        """Hermes runs a model call only after every tool of the round before it has returned, so model output after a
        step proves the step ran. (Other harnesses may stream text while a command still runs.)"""
        return self.manifest.get("id") == "hermes" or self.manifest.get("prepare") == "hermes"

    def _close_open_tools(self):
        """The turn is over: a tool card that never got a final status must not stay 'running'. A Hermes step the model
        went on after did run: Hermes matched its completion by tool name and missed some, and a DCF chat listed 14
        read_file, patch and read_document steps as "Not finished" (shown as failed) although every one had run and
        its file was on disk (0.0.36). Those close as done; only a step the turn really ended in is unfinished."""
        for tid, name in list(self._open_tools.items()):
            self._open_tools.pop(tid, None)
            if tid in self._answered:
                self._emit({"type": "tool_end", "id": tid, "name": name, "ok": True, "denied": False, "output": ""})
            else:
                self._emit({"type": "tool_end", "id": tid, "name": name, "ok": False, "denied": False,
                            "output": "Not finished: the turn ended."})
        self._answered.clear()

    def _tool_end(self, tid, u):
        self._open_tools.pop(tid, None)
        self._answered.discard(tid)
        out = _text_of(u.get("content"))
        if not out.strip() or re.fullmatch(r"\s*\[terminal [^\]]*\]\s*", out):
            out = u.get("_term_out") or _raw_text(u.get("rawOutput")) or ""
        m = _OH_RESULT.match(out)
        if m:                                  # OpenHands: "Tool: terminal\nResult:\n" and the shell's colour codes
            out = _ANSI.sub("", out[m.end():])
            obs = (u.get("rawOutput") or {}).get("observation") if isinstance(u.get("rawOutput"), dict) else None
            if isinstance(obs, dict) and isinstance(obs.get("exit_code"), int) and obs["exit_code"] > 0:
                u = dict(u, _term_exit=obs["exit_code"])         # a command that failed is not shown as done
        if u.get("_term_exit") not in (None, 0):
            u = dict(u, status="failed")
        self._emit({"type": "tool_end", "id": tid, "name": self._mcp_label(*_label(u))[0], "ok": u.get("status") != "failed",
                    "denied": False, "output": out[:6000]})

    def _flush_text(self, has_tools=False):
        if self._text:
            txt = re.sub(r"^\s*Warning: Model metadata for [^\n]*not found[^\n]*\n*", "", "".join(self._text))
            self._text = []
            self._emit({"type": "assistant", "text": txt, "streamed": True, "has_tools": has_tools})

    # ---------- office work meshpool does or guards itself (office_guard.py) -----------------------------------
    def _office_direct(self, text: str) -> str | None:
        """A message that only asks for a PDF of one office file in the folder: meshpool's own converter makes it, in
        one step (Codex's sandbox cannot run LibreOffice: it took 9 steps and a raw approval card for Sara). In Ask
        mode the card says "Convert Board_Update_Q3.pptx to PDF". Returns the reply, or None to let the engine work."""
        if self.plan or os.environ.get("MH_OFFICE_DIRECT_CONVERT", "1") == "0":
            return None
        from meshpool_harness import office_guard as OG
        try:
            req = OG.conversion_request(text, self.root)
        except Exception:  # noqa: BLE001 - never blocks a message
            req = None
        if req is None or not OG.can_convert():
            return None
        src, fmt = req
        title = OG.convert_title(src, fmt)
        dst_name = src.with_suffix("." + fmt).name
        if C.effective_mode(self.mode) not in ("auto", "edits", "skip", "bypass"):
            if not self.approve:
                return None
            body = (f"Makes {dst_name} from {src.name}, in the same folder.\n"
                    + (f"It replaces the {dst_name} that is there now. Undo can bring it back.\n"
                       if src.with_suffix("." + fmt).exists() else "")
                    + f"\nDetails:\nmeshpool's own office converter (LibreOffice), outside the command sandbox.\n"
                    f"Source: {src}")
            from meshpool_harness.core import permrules as PR
            choice, _note = PR.approve_with_scope(self.approve, "edit", title, body, "once")
            if choice in (None, "", "no") or self._stop:
                if self._stop:
                    raise ACPStopped("stopped")
                reply = f"I did not make {dst_name}: you chose not to convert {src.name}."
                self._text = [reply]
                self._flush_text()
                return reply
        tid = "convert-" + uuid.uuid4().hex[:8]
        self._turn_tools = getattr(self, "_turn_tools", 0) + 1
        self._emit({"type": "tool_start", "id": tid, "name": "convert_document", "summary": title, "mcp": False,
                    "diff": ""})
        dst, why = OG.convert(src, fmt)
        if dst is None:
            self._emit({"type": "tool_end", "id": tid, "name": "convert_document", "ok": False, "denied": False,
                        "output": why})
            self._turn_tools -= 1                        # the engine tries instead, told what happened
            self._convert_failed = (f"\n\n\u200b[meshpool] meshpool tried to make {dst_name} from {src.name} with its "
                                    f"own LibreOffice, and it failed: {str(why)[:300]}. Try the meshpool-office tool "
                                    "convert_document once more. If it fails again, tell the user plainly that "
                                    f"{dst_name} was not made and why.")
            return None
        n = OG.page_count(dst) if fmt == "pdf" else 0
        self._emit({"type": "tool_end", "id": tid, "name": "convert_document", "ok": True, "denied": False,
                    "output": f"Saved: {dst}" + (f" ({n} page{'s' if n != 1 else ''})" if n else "")})
        reply = (f"{dst.name} is ready, made from {src.name}" + (f", {n} page{'s' if n != 1 else ''}" if n else "")
                 + ". It is in the same folder, next to the original.")
        self._text = [reply]
        self._flush_text()
        return reply

    SANDBOX_NOTE = ("\n\n​LibreOffice (soffice) cannot run inside your command sandbox here: it needs a local "
                    "socket the sandbox blocks, so it exits 1 even on a text file. Do not try it or work around it. To "
                    "make a PDF of an office file, or pictures of its pages to check the layout, call the meshpool-office "
                    "tool convert_document (to \"pdf\", or \"png\" for page pictures); it runs outside the sandbox. "
                    "Then look at the pictures with view_image.")

    def _sandbox_note(self) -> str:
        """Daniel and Sara, round 3: in Codex's sandbox (Ask and Accept edits) `soffice --convert-to` always failed, so
        the model said "LibreOffice would not convert in this environment" and asked the user to check the layout, or
        spent 9 steps and asked to run it outside the sandbox. Once per session of a chat with the office tools, the
        engine is told how to convert and render instead (meshpool-office convert_document runs outside it)."""
        modes = self.manifest.get("no_soffice_in") or []
        if self.mode not in modes or not self.office_on or not self.manifest.get("office", True):
            return ""
        key = (self.acp_session, self.mode)
        if getattr(self, "_sandbox_noted", None) == key:
            return ""
        self._sandbox_noted = key
        return self.SANDBOX_NOTE

    def _skip_note(self) -> str:
        """Skip permissions: the engine is told once per session to act without asking (its own instructions may say
        to confirm first); meshpool still stops real destruction at the permission request."""
        if self.plan or C.effective_mode(self.mode) not in C.SKIP_MODES:
            return ""
        key = (getattr(self, "acp_session", None), "skip")
        if getattr(self, "_skip_noted", None) == key:
            return ""
        self._skip_noted = key
        from meshpool_harness.agent.core import SKIP_NOTE
        return SKIP_NOTE

    def _open_file_guard(self, text: str) -> str:
        """Before an outside engine works on a message that changes an office file open in Excel, Word or PowerPoint
        (its lock file is next to it): ask first, as meshpool's own agent does. The engine writes files itself, in its
        own sandbox, so this is the one moment meshpool can stop it. Returns the hidden note for the engine ("" when
        the user said go ahead, or nothing is open). It asks in Full access too: a live lock file means the user has
        the file open, and the change would be lost when Office saves (release review, 0.0.18)."""
        if self.plan or not self.approve or C.effective_mode(self.mode) in C.SKIP_MODES:
            return ""                                  # Skip permissions: never a card for this
        from meshpool_harness import office_guard as OG
        try:
            found = OG.open_files(text, self.root)
        except Exception:  # noqa: BLE001
            return ""
        keep = []
        for name, app, lock in found:
            title, body = OG.guard_card(name, app, lock)
            opts = [{"id": "change", "label": "Change it anyway", "kind": "anyway"},
                    {"id": "keep", "label": "Don't change it", "kind": "reject_once"}]
            choice, _note = self.approve("edit", title, body, opts)
            if choice != "change" or self._stop:
                keep.append(name)
        if self._stop:
            raise ACPStopped("stopped")
        return OG.keep_note(keep) if keep else ""

    # ---------- session ------------------------------------------------------------------------------------------
    def _before_turn(self) -> list:
        return before_turn(self)

    def _ensure_session_tracked(self):
        """_ensure_session, recording whether the agent could start (hrouter/health.py: Auto skips one that cannot)."""
        hid = self.manifest.get("id")
        try:
            self._ensure_session()
        except ACPStopped:
            raise                                    # the user pressed Stop: says nothing about the install
        except Exception as e:  # noqa: BLE001 - ACPError, or the process could not even be spawned (OSError)
            self.start_error = str(e)
            if hid:
                try:
                    from meshpool_harness.hrouter import health
                    health.start_failed(hid, str(e))
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "harnesses.acp.ACPAgent._ensure_session_tracked")
            raise
        if hid:
            try:
                from meshpool_harness.hrouter import health
                health.start_ok(hid)
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "harnesses.acp.ACPAgent._ensure_session_tracked")

    def _ensure_session(self):
        if self.manifest.get("model_in_config") and self._p and self._p.poll() is None and \
                getattr(self, "_prepared_for", None) not in (None, (self.model, getattr(self, "effort", ""))):
            self.close()                       # the chat's model or effort changed: start again on the new settings,
                                               # reopening the same session (below)
        if self.acp_session and self.office_on and self._session_office != self._office_kind() \
                and self.manifest.get("office", True) \
                and self._p and self._p.poll() is None:
            # The chat started without the office server and has now asked for an office file: open the same session
            # again with the server (a harness that cannot load it starts a new one, which carries the history).
            self.loaded_from, self.acp_session = self.acp_session, None
            if not self.capabilities.get("loadSession"):
                self.loaded_from = None
        if self._start() and self.acp_session:
            # The process exited and a new one started: its session is not in the new process. Load it (or start
            # a new one), as after a hard restart.
            self.loaded_from, self.acp_session = self.acp_session, None
        if self.acp_session:
            return
        allowed = bool(self.manifest.get("office", True))
        office = bool(self.office_on and allowed)
        mcp = mcp_servers_for_acp([str(self.root)], self.id) if self.manifest.get("share_mcp", True) else []
        if self.manifest.get("lean"):          # Codex: only what the chat needs (see lean_mcp)
            mcp = lean_mcp(mcp, office, str(self.root), allowed, bool(self.office_edit), chat=self.id)
        elif allowed:
            mcp.append(office_server([str(self.root)], chat=self.id))
            office = True
        self._session_office = self._office_kind() if office else ""
        self._mcp_names = sorted((str(x.get("name") or "") for x in mcp), key=len, reverse=True)
        meta = self._claude_meta()
        lost = "the agent cannot load a session again" if self.loaded_from else ""
        if self.loaded_from and self.capabilities.get("loadSession"):
            try:
                self._replaying = True
                rl = self._request("session/load", {"sessionId": self.loaded_from, "cwd": str(self.root),
                                                    "mcpServers": mcp, **meta}, timeout=180)
                self.acp_session = self.loaded_from
                self._ask_mode((rl or {}).get("modes") or {})
                self._models_from(rl or {})
                self._reloaded = True
                self._apply_model()               # the thread's model, as after session/new
                return
            except ACPError as e:
                lost = str(e) or type(e).__name__
            finally:
                self._replaying = False
        try:
            r = self._request("session/new", {"cwd": str(self.root), "mcpServers": mcp, **meta}, timeout=180)
        except ACPError as e:
            if "auth" in str(e).lower():
                raise ACPError(f"{self.manifest.get('name')} needs you to sign in first. "
                               + (self.manifest.get("setup") or "Run its setup command in a terminal."))
            if meta and "sandbox" in str(e).lower() and ("unavailable" in str(e).lower() or "cannot" in str(e).lower()
                                                         or "could not" in str(e).lower() or "failed" in str(e).lower()):
                raise ACPError(CLAUDE_SANDBOX_NOTE) from None
            raise
        self.acp_session = r["sessionId"]
        self._ask_mode(r.get("modes") or {})
        self._models_from(r)
        self._apply_model()
        self._set_title()
        # A fresh session for a chat that already has a history (the harness lost or cannot load its old session,
        # e.g. a chat from weeks ago): it would start with no memory of the chat. Carry the history in the prompt.
        self._carry = any(e.get("type") in ("user", "assistant") for e in self._before_turn())
        self._lost = lost if self._carry else ""

    def _office_kind(self) -> str:
        return "edit" if self.office_edit else "all"

    def _set_title(self):
        """Give the session Meshpool's own title. codex-acp starts a second Codex session (about 12k tokens, on its own
        title model) to write a title for a session that has none; once a title is set explicitly it does not. An agent
        that does not know the method refuses it, and that is fine."""
        title = (self.title or "").strip()
        if not (title and self.acp_session and self.manifest.get("lean")) or os.environ.get("MH_ACP_TITLE", "1") == "0":
            return
        if getattr(self, "_title_refused", False):
            return
        try:
            self._request("session/set_title", {"sessionId": self.acp_session, "title": title[:80]}, timeout=30)
        except Exception:  # noqa: BLE001 - ACPError or a timeout: the agent titles the chat itself, as before
            self._title_refused = True

    def _models_from(self, r: dict):
        ms = r.get("models") or {}
        self.model_now = ms.get("currentModelId")
        if ms.get("availableModels"):
            self.available_models = [{"id": m.get("modelId"), "name": m.get("name") or m.get("modelId")}
                                     for m in ms["availableModels"] if m.get("modelId")]

    def _claude_meta(self) -> dict:
        """Claude Code's command sandbox for this chat, as the adapter takes it in session/new (_meta.claudeCode.options,
        claude-agent-acp 0.109.0 new-session-meta.d.ts): on, refusing to start rather than run commands unsandboxed, no
        command outside it, and writes only inside the chat's folder. Sandboxed commands still ask, so Meshpool's Ask,
        Accept edits and Full access apply to them as to every agent. {} for any other harness."""
        if not self.manifest.get("claude_sandbox") or C.effective_mode(self.mode) == "bypass":
            return {}                                # Bypass permissions: no sandbox refusing a write or a command
        return {"_meta": {"claudeCode": {"options": {"sandbox": {
            "enabled": True, "failIfUnavailable": True, "autoAllowBashIfSandboxed": False,
            "allowUnsandboxedCommands": False, "filesystem": {"allowWrite": [str(self.root)]}}}}}}

    def _ask_mode(self, modes: dict):
        """Run the harness in its own ask-before-acting mode, so every edit and command comes to Meshpool, which
        applies the user's permission setting (Ask, Accept edits, Full access) the same way for every
        harness. Without this Codex, for one, edits files on its own."""
        ids = [m.get("id") for m in modes.get("availableModes") or [] if m.get("id")]
        self.modes_seen, self.mode_now = ids, modes.get("currentModeId")
        mode, table = C.effective_mode(self.mode), (self.manifest.get("modes") or {})
        # Skip permissions: the harness's own Accept-edits mode, so its commands and deletes still come to meshpool
        # (which says yes to all but real destruction); its full-access mode would never let meshpool check them
        # Bypass permissions: the harness's own full-access mode (no sandbox of its own, nothing asked)
        want = table.get(mode) or (table.get("auto") if mode == "bypass" else None) or \
            (table.get("edits") if mode in C.SKIP_MODES else None)   # e.g. Codex: one per setting
        if getattr(self, "plan", False) and self.manifest.get("plan_mode") in ids:
            want = self.manifest["plan_mode"]        # Claude Code's own plan mode
        elif getattr(self, "plan", False) and "read-only" in ids:
            want = "read-only"           # Plan changes nothing: Codex's own modes never ask, so Plan could not block
        pick = want if want in ids else next((i for w in ("default", "ask", "untrusted") for i in ids
                                              if i.lower() == w), None)
        if pick and pick != modes.get("currentModeId"):
            try:
                self._request("session/set_mode", {"sessionId": self.acp_session, "modeId": pick}, timeout=30)
                self.mode_now = pick
            except ACPError:
                pass

    def apply_mode(self):
        """The user changed Ask / Accept edits / Full access: tell a harness that has its own modes."""
        if self.acp_session and self._p and self._p.poll() is None and getattr(self, "modes_seen", None):
            self._ask_mode({"availableModes": [{"id": i} for i in self.modes_seen], "currentModeId": self.mode_now})

    def _apply_model(self):
        from meshpool_harness import providers as PV
        bare = PV.split(self.model)[1] if self.model else ""
        if self.manifest.get("model_in_config"):
            # OpenHands reads the model from the settings file meshpool wrote for this start (prepare_openhands);
            # a new model or effort restarts it on the next message (_ensure_session)
            self.model_now = bare or PV.configured_model()
            return
        if not (bare and bare != "default" and self.acp_session):
            return                             # "default": the harness's own account picks the model
        now = getattr(self, "model_now", None) or ""
        ids = [m["id"] for m in self.available_models or [] if m.get("id")]
        eff = (getattr(self, "effort", "") or "").lower()
        pick = f"{bare}[{eff}]" if eff and eff not in ("off", "none", "default") else ""
        if pick and pick in ids:                   # the chat's effort level: Codex's own id for this model at that level
            if pick == now:
                return
            want = pick
        else:
            if bare == now or now.endswith("/" + bare) or now.startswith((bare + "[", bare + "/")):
                return                         # already on it; switching anyway makes Hermes rebuild its agent
            # Codex names its models "<model>[<effort>]" (deepseek-v4.1-flash[medium]) and refuses a bare id
            # OpenCode names them "<provider>/<model>" (meshpool/deepseek-v4.1-flash)
            want = bare if bare in ids or not ids else next(
                (i for i in ids if i.startswith((bare + "[", bare + "/")) or i.endswith("/" + bare)), bare)
        try:
            self._request("session/set_model", {"sessionId": self.acp_session, "modelId": want}, timeout=60)
            self.model_now = want
        except ACPError as e:
            # the harness stays on the model it started with (meshpool wrote it into its config): nothing for the user
            # to act on, so the reason goes to the incident log, not into the chat
            from meshpool_harness import incidents as IN
            IN.record("harness", "set_model", str(self.manifest.get("id") or "acp"), e, recovered=True,
                      action=f"kept its own model, asked for {want}")

    effort = ""

    def set_effort(self, level: str):
        self.effort = level or ""
        if self.model and self.acp_session and self._p and self._p.poll() is None:
            self._apply_model()

    def set_model(self, model: str):
        self.model = model or None
        if self.acp_session and self._p and self._p.poll() is None:
            self._apply_model()

    def current_model(self) -> str:
        if self.model:
            return self.model
        if self.manifest.get("models") == "meshpool":
            from meshpool_harness import providers as PV
            return os.environ.get("MH_MODEL") or PV.DEFAULT_MODEL
        return self.agent_info.get("title") or self.agent_info.get("name") or self.manifest.get("name", "")

    def _descendants(self) -> set:
        try:
            return proctree.tree(self._p) if self._p else set()
        except Exception:  # noqa: BLE001
            return set()

    def _kill_new_children(self, before: set):
        """Stop commands the harness started during this turn (a cancel only stops the agent between steps;
        a long command would otherwise run to the end). MCP servers started earlier are left alone."""
        try:
            proctree.kill_new(self._p, before)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "harnesses.acp.ACPAgent._kill_new_children")

    def _prompt_call(self, prompt: list) -> dict:
        """One session/prompt request; its usage goes to the ledger once (_record_usage)."""
        self._usage_recorded = False
        r = self._prompt(prompt)                         # the turn's and chat's own counts (ws17); the ledger row is below
        self._record_usage(r, "".join(str(p.get("text") or "") for p in prompt if isinstance(p, dict)),
                           "".join(self._text))
        return r

    def _record_usage(self, r: dict, prompt_text: str, final_text: str) -> None:
        """The harness's own usage from a prompt response, else one call counted from the text sizes (flagged as an
        estimate, never free). At most once per response: other code that records it sets _usage_recorded."""
        if self._usage_recorded:
            return
        self._usage_recorded = True
        try:
            hid = str(self.manifest.get("id") or "acp")
            extra = None
            if self._cost_now > self._cost_seen:
                extra = {"reported_cost": round(self._cost_now - self._cost_seen, 6)}
                self._cost_seen = self._cost_now
            from meshpool_harness import providers as PV
            base = PV.price_base(self.manifest, self.model)
            # Codex's own ids carry the effort: "deepseek-v4.1-flash[medium]" is priced as deepseek-v4.1-flash
            model = re.sub(r"\[(?:none|minimal|low|medium|high|xhigh|max)\]$", "", str(
                getattr(self, "model_now", None) or self.model or (PV.configured_model() if base else hid)))
            USAGE.record(model, (r.get("usage") if isinstance(r, dict) else None) or None, base=base,
                         source=f"external:{hid}", task=self.usage_task or None, extra=extra,
                         request_chars=len(prompt_text), reply_chars=len(final_text))
            if self.usage_task and USAGE.over_budget(self.usage_task) is not None and not self._stop:
                self.budget_stopped = True               # the call that crossed the limit is kept; nothing more runs
                self._emit({"type": "error", "text": str(USAGE.over_budget(self.usage_task)) + " The agent was "
                            "stopped. Raise the limit in Settings or send a message to continue."})
                self.stop()
        except Exception as _e:  # noqa: BLE001 - accounting never breaks a turn
            swallowed(_e, "harnesses.acp.ACPAgent._record_usage")

    def send(self, text: str, images: list | None = None) -> str:
        over = USAGE.over_budget(self.usage_task) if self.usage_task else None
        if over is not None:                             # the spending limit: an outside agent cannot be refused per call
            self.budget_stopped = True
            self._emit({"type": "error", "text": str(over) + " Raise the limit in Settings or send a message to continue."})
            return ""
        self.budget_stopped = False
        with self.__dict__.setdefault("_park_lock", threading.Lock()):
            self._idle_since = None                      # a turn starts: never parked while it runs (B4)
        kt = getattr(self, "_kill_timer", None)
        if kt:
            kt.cancel()                                  # the sweep after a Stop must not hit this new turn's commands
            self._kill_timer = None
        self._stop = False
        self.start_error = None                          # set when this turn's agent could not start (Session hands off)
        self.turn_failed = None                          # the engine's own error when the turn failed before any work
        self._before = None                              # taken once the process and its MCP servers run (below)
        if not self.title:
            self.title = (CT.ask_lines(text) or ["Session"])[0][:80]  # first line only, links as their site
        shown = text.split("\n\n\u200b")[0]          # attached skill text and image OCR go to the agent only
        from meshpool_harness.deck_state import says_change
        self._asked_text, self._deck_turn = shown, says_change(text)   # the slide guard reads them (_permission)
        try:                                             # the user's own words for the office server (asked_file)
            from engines.forge.units import latest_first
            from meshpool_harness import fsio
            every = [str(e.get("text") or "") for e in self.events if e.get("type") == "user"]
            prev = [x for x in every[:-2] if "Attached files (in " in x][-2:] + every[-2:]     # the brief stays, however long the chat
            fsio.atomic_write_text(asked_file(self.id), latest_first(prev + [shown]), fsync=False)
        except Exception as _e:  # noqa: BLE001 - a nicety for the slides engine; the turn goes on without it
            swallowed(_e, "harnesses.acp.ACPAgent.send")
        self._turn_at = len(self.events)                 # the chat before this turn (earlier_context)
        self._turn_t0, self._turn_text = time.time(), text                      # what this turn made (a malformed reply ends on it)
        office_finish.opened(getattr(self, "dir", None), self._turn_t0, text)
        self._emit({"type": "user", "text": shown, "images": [im.get("name", "image") for im in images or []],
                    "plan": self.plan})
        if self.manifest.get("engine_line"):     # the user sees meshpool, and which engine does the work
            self._emit({"type": "status", "text": self.manifest["engine_line"]})
        self.save()                                       # the thread survives a restart mid-turn
        from meshpool_harness.core import runtrace as RT
        body = RT.log_note(self, text)                    # "all the logs of this chat": the app's log, not one made by hand
        if self.plan:
            body = ("[Plan mode] Investigate as needed, then reply with a clear, numbered plan for the request below. "
                    "Do not change any files or run commands that change anything; the user will review the plan "
                    "first.\n\n" + body)
        self._text = []
        final = ""
        self.usage["calls"] += 1
        self._turn = {"in": 0, "cached": 0, "out": 0, "calls": 0}
        self.turn_bill = None
        self._in_turn = True
        ended = self.plan                                # the files of this turn were looked at (_office_finish)
        self._log_at = _engine_log_size(self.manifest)
        try:
            self._emit({"type": "model_start"})
            self._turn_tools = 0
            self._convert_failed = ""
            done = self._office_direct(shown)
            if done is not None:                         # a plain "make a PDF of X": meshpool did it, no engine call
                return done
            body += self._convert_failed                 # its own conversion failed: the engine is told, plainly
            body += self._open_file_guard(shown)
            self._ensure_session_tracked()
            if self._stop:                               # Stop pressed while the harness was starting
                raise ACPStopped("stopped")
            body += self._sandbox_note()
            body += self._skip_note()
            self._before = self._descendants()           # Stop then ends only what this turn starts
            if getattr(self, "_carry", False):
                self._carry = False
                body = earlier_context(self._before_turn()) + body
                say_reopen_failed(self)
            prompt = [{"type": "text", "text": body}]
            if images:
                if (self.capabilities.get("promptCapabilities") or {}).get("image"):
                    prompt += [{"type": "image", "mimeType": im.get("mime") or "image/png", "data": im["data"]}
                               for im in images[:6]]
                else:
                    self._emit({"type": "status", "text": f"{self.manifest.get('name')} does not take images; "
                                                          "they were left out."})
            r = self._prompt_call(prompt)
            if (r.get("stopReason") == "refusal" and getattr(self, "_reloaded", False) and not self._text
                    and not self._stop):                 # a refusal to a stopped prompt is just the stop
                self.acp_session, self.loaded_from = None, None     # the reloaded session was gone: start fresh
                self._ensure_session()
                if getattr(self, "_carry", False):        # and it starts knowing the chat so far
                    self._carry = False
                    prompt[0]["text"] = earlier_context(self._before_turn()) + prompt[0]["text"]
                    self._lost = "the agent refused the first message in the reopened session"
                    say_reopen_failed(self)
                r = self._prompt_call(prompt)
            self._reloaded = False
            final = "".join(self._text)
            if (not final.strip() and not self._stop and r.get("stopReason", "end_turn") == "end_turn"
                    and getattr(self, "_turn_tools", 0) == 0):
                # An empty reply with nothing done (the model sometimes returns a blank turn): ask once more.
                self._text = []
                r = self._prompt_call([
                    {"type": "text", "text": "Your last reply was empty. Please answer my previous message."}])
                final = "".join(self._text)
                if not final.strip() and not self._stop and getattr(self, "_turn_tools", 0) == 0:
                    self._emit({"type": "status", "text": f"{self.manifest.get('name', 'The harness')} didn't "
                                                          "answer. Try sending your message again."})
            for _ in range(2 if os.environ.get("MH_CARRY_ON", "1") != "0" else 0):
                # It stopped after a tool result with no reply: the 0.0.36 DCF ran two tool calls, ended its turn in
                # silence and sat for 90 minutes until the user typed "resume". Tell it to carry on, twice at most.
                if (final.strip() or self._stop or r.get("stopReason", "end_turn") != "end_turn"
                        or not getattr(self, "_turn_tools", 0)):
                    break
                if self._stop:                          # Stop pressed while the last call ended: no new call
                    break
                self._text = []
                self._emit({"type": "status", "text": "It stopped without finishing; asking it to carry on."})
                nudge = ("You stopped after a tool result without finishing or replying. Carry on with my request "
                         "from where you are, and end with the reply (the file and its path, if one was asked for).")
                if self.plan:                           # plan mode holds on the carry-on too
                    nudge = ("[Plan mode] Do not change any files or run commands that change anything. "
                             "You stopped without replying: reply now with the numbered plan for my request.")
                r = self._prompt_call([{"type": "text", "text": nudge}])
                final = "".join(self._text)
            if final.strip() and not self._stop and getattr(self, "_turn_tools", 0) == 0 and _engine_error(final):
                # Codex writes a failed model call as its reply ("unexpected status 404 Not Found: ..., url: ..."):
                # an error, not an answer. Session.emit says it in plain words; Session may run it on meshpool's agent.
                self._text, self.turn_failed = [], final.strip()
                self._emit({"type": "stream_reset"})     # the error text shown as it streamed goes
                self._emit({"type": "error", "text": final.strip()})
                final = ""
            final = self._answer_in_words(final)
            if not self.plan and (final.strip() or self._made_files()):
                ended = True
                final = self._office_finish(final, r.get("stopReason", "end_turn") != "end_turn")      # every office file the turn wrote, checked
            self._flush_text()
            stop = r.get("stopReason", "end_turn")
            failed = _engine_model_failure(self.manifest, getattr(self, "_log_at", None),
                                           getattr(self, "acp_session", None))
            if failed and not self._stop:                # the engine's model calls failed and it ended the turn without
                self._emit({"type": "error", "text": failed})   # saying so (Hermes on a gateway budget refusal, 0.0.35)
            if _auth_failure(final):
                # Some harnesses (Hermes) reply with the raw HTTP error as plain text. Say what to do instead.
                from meshpool_harness.core import errtext as _ETk
                _t = _ETk.key_rejected()
                self._emit({"type": "error", "text": _t, **({"signin": True} if _t == _ETk.SIGNIN_ENDED else {})})
            if stop == "cancelled" or self._stop:
                self._emit({"type": "interrupted", "text": "Stopped. Send a message to continue."})
            elif stop in ("max_tokens", "max_turn_requests"):
                self._emit({"type": "status", "text": f"The harness stopped early ({stop.replace('_', ' ')})."})
            elif stop == "refusal":
                self._emit({"type": "error", "text": "The harness refused this request."})
        except ACPStopped:
            self._flush_text()
            self._emit({"type": "interrupted", "text": "Stopped. Send a message to continue."})
        except ACPError as e:
            self._flush_text()
            if self._stop:                               # an error while stopping is just the stop
                self._emit({"type": "interrupted", "text": "Stopped. Send a message to continue."})
            else:
                if getattr(self, "_turn_tools", 0) == 0:
                    self.turn_failed = str(e)            # the engine refused the prompt before doing anything
                # A stall: the line offers Try again (Session.retry runs the message again, files as they are). With
                # nothing done yet, Session moves an Auto chat to meshpool's own agent (_engine_fallback).
                self._emit({"type": "error", "text": str(e), **({"again": True} if isinstance(e, ACPStall) else {})})
        finally:
            self._in_turn = False
            self._close_open_tools()
            if not ended and self._made_files():         # an error or Stop before that: they are named as not checked
                self._office_finish("", gone=True)
            office_finish.ended(getattr(self, "dir", None))
            self.turn_bill = USAGE.absorb_bill(self.usage_task, self.usage, 1)
            self._emit({"type": "turn_end", "turn": dict(self._turn), "session": dict(self.usage),
                        "context": self.context})
            self.save()
            self._idle_since = time.time()
            watch_idle(self)
        return final

    def park_if_idle(self, now: float, limit: float) -> bool:
        """B4: idle for `limit` seconds with only its MCP servers running: end the process and its helpers. The next
        message starts it again and reopens the same session (see _ensure_session)."""
        with self.__dict__.setdefault("_park_lock", threading.Lock()):
            p, since = self._p, getattr(self, "_idle_since", None)
            if (p is None or p.poll() is not None or self._in_turn or since is None or now - since < limit
                    or not only_helpers(p)):
                return False
            if not getattr(self, "capabilities", {"loadSession": True}).get("loadSession"):
                return False                             # it cannot reopen its session: ending it would lose it
            self._idle_since = None
            self.close()
            return True

    def _office_finish(self, final: str, gone: bool = False) -> str:
        """The end of the turn (office_end). gone: the engine ended the turn on an error, so it is asked nothing more."""
        def ask(msg: str) -> str | None:
            self._text = []
            try:
                self._prompt_call([{"type": "text", "text": msg}])
                return "".join(self._text)
            except ACPError:
                return None                               # no more rounds: what is known is recorded
            finally:
                self._text = []
        self._flush_text()                               # a finished answer: what comes next is held against it
        return office_end(self, final, ask, gone)

    def _made_files(self) -> bool:
        return bool(office_finish.enabled() and office_finish.changed(self.root, getattr(self, "_turn_t0", 0) or time.time(), 1))

    def _answer_in_words(self, final: str) -> str:
        """A final reply that is a raw command, tool markup, JSON or mostly a path is not an answer (Priya, round 3:
        Codex ended on "mkdir -p /tmp/... && soffice --headless ... 2>&1; cat", a link, a path and "30000"). It goes
        from the chat, the engine is asked once to answer in words, and a second miss ends on what the turn made."""
        from meshpool_harness.core import textcalls as TC
        if self._stop or not TC.malformed_reply(final):
            return final
        self._text = []
        self._emit({"type": "stream_reset"})
        try:
            self._prompt_call([{"type": "text", "text": TC.MALFORMED_NUDGE}])
        except ACPError:
            pass
        again = "".join(self._text)
        if again.strip() and not TC.malformed_reply(again):
            return again
        from meshpool_harness.agent.core import malformed_fallback
        self._emit({"type": "stream_reset"})
        done = malformed_fallback(self.root, getattr(self, "_turn_t0", 0) or (time.time() - 3600))
        self._text = [done]
        return done

    def _prompt(self, prompt: list) -> dict:
        """One session/prompt. The token usage a harness reports with its answer (ACP PromptResponse.usage, e.g.
        Codex) goes into the turn's and the chat's usage, so the usage ledger counts outside harnesses too."""
        r = self._request("session/prompt", {"sessionId": self.acp_session, "prompt": prompt})
        if isinstance(r, dict) and not r.get("usage"):
            mu = self._metrics_usage()                   # OpenHands: from its running totals
            if mu:
                r = dict(r, usage=mu)
        u = r.get("usage") if isinstance(r, dict) else None
        if isinstance(u, dict):
            def n(*keys):
                for k in keys:
                    try:
                        return max(0, int(u.get(k) or 0))
                    except (TypeError, ValueError):
                        continue
                return 0
            cached = n("cachedReadTokens", "cached_read_tokens")
            # ACP counts cached input apart (Codex: inputTokens 200 + cachedReadTokens 1000 for a 1,200-token
            # prompt); Meshpool's "in" is the whole prompt, cached part included, as for Pi and the built-in agents
            add = {"in": n("inputTokens", "input_tokens") + cached + n("cachedWriteTokens", "cached_write_tokens"),
                   "cached": cached, "out": n("outputTokens", "output_tokens") + n("thoughtTokens", "thought_tokens"),
                   "calls": 1}
            turn = getattr(self, "_turn", None)          # none outside a send() (a bare prompt call)
            for k, v in add.items():
                if turn is not None:
                    turn[k] += v
                if k != "calls":                         # calls: counted once per message in send()
                    self.usage[k] += v
        return r

    def stop(self):
        self._stop = True
        self._stop_t = time.time()
        if not getattr(self, "keep_builds", False):      # (not the user's Stop: the chat closes)
            stamp_stop(self.id)                          # sub-agents and builds in this chat's MCP servers stop too
        if self.acp_session and self._p and self._p.poll() is None:
            try:
                self._write({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": self.acp_session}})
            except ACPError:
                pass
            before = getattr(self, "_before", None)
            if before is not None:
                self._kill_new_children(before)          # now, and again in a moment for anything just starting
                t = threading.Timer(1.0, self._kill_new_children, args=(before,))
                self._kill_timer = t                     # cancelled if a new turn starts first (see send)
                t.start()

    def forget_session(self):
        """Undo cut the chat: the harness's own session still holds the undone turns. The next message opens a new
        session, which gets the chat as it now is (see _carry in _ensure_session)."""
        self.acp_session = None
        self.loaded_from = None

    def reset(self):
        self.acp_session = None
        self.loaded_from = None
        self.events = []
        self.title = ""

    def close(self):
        p = self._p
        if not p:
            return
        _kill_tree(p)                                 # commands it started must not outlive the thread
        take_builds(self)
        try:
            p.stdin.close()
        except Exception as _e:
            swallowed(_e, "harnesses.acp.ACPAgent.close")
        try:
            p.terminate()
            p.wait(timeout=5)
        except Exception:
            try:
                p.kill()
            except Exception as _e:
                swallowed(_e, "harnesses.acp.ACPAgent.close")

    def save(self):
        if getattr(self, "deleted", False):           # the user deleted this thread; never bring it back
            return
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            SS.write_snapshot(self.dir, {
                "id": self.id, "workdir": str(self.root), "title": self.title, "created": self.created,
                "updated": time.time(), "harness": self.manifest.get("id"), "kind": self.manifest.get("mode", "cowork"),
                "acp_session": self.acp_session or self.loaded_from, "usage": self.usage,
                "events": self.events[-2000:]})
        except OSError:
            pass

    @classmethod
    def resume(cls, data: dict, manifest: dict, **kw) -> "ACPAgent":
        a = cls(manifest, data["workdir"], session_id=data["id"], **kw)
        a.title = data.get("title", "")
        a.created = data.get("created", a.created)
        a.events = data.get("events") or []
        a.usage = data.get("usage") or a.usage
        a.loaded_from = data.get("acp_session")
        return a
