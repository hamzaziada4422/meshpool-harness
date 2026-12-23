"""delegate_task: sub-agents for Meshpool's own agent, modelled on Hermes Agent's delegate_task.

A chat hands self-contained parts of a job to sub-agents. Each starts fresh (it knows nothing of the chat), gets its
goal and context, works with the chat's own tools and permission mode, and returns one report. They run in this
process (nothing is trusted across processes), several at once, and the chat shows their progress live.

- Tools: the chat's tools minus what needs a person or is the chat's own: ask_user, memory, scheduling and (beyond
  the allowed depth) delegate_task. MCP tools come along, minus the assistant server's memory and scheduling.
  Settings can limit them to editing without commands, or to reading and research.
- Permissions: the chat's mode and plan mode as they are at each step. A sub-agent cannot ask, so anything that
  would need a yes is refused (or, with "Sub-agents approve their own actions" on, allowed once), as in Hermes.
  Sub-agents never read outside the project.
- They work inside the chat's turn, unlike Hermes's background delegation: the turn's checkpoint, diff and Undo
  cover what they change, Stop stops them (finished reports still come back), and goals, scheduled tasks and
  restarts need nothing special.
- Results: per task a status, the report (capped; the full text goes to a file), steps, time, tokens, files
  written and a short tool trace. Their tokens count toward the chat's usage.
- Isolation: when two or more sub-agents may edit files, each works in its own isolated copy of the project
  (worktrees.py: a git worktree made from the project's files as they are now, unsaved edits included; a plain copy
  without git). When all have reported, the chat applies their changes to the project one by one, without a commit,
  so the turn's checkpoint and Undo still cover them. Changes that conflict with an earlier sub-agent's are not
  applied: the report says so and, in a git project, they stay on a branch.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from meshpool_harness.core import usage


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


BLOCKED = {"ask_user"}                                  # needs a person
ASSISTANT_MCP = "mcp__meshpool_assistant__"           # memory, other chats, schedules, run_subtasks: none for them
# a goal that is nothing but a placeholder ("TODO", "task 3", "<goal>", "{task}"); "<title> tags" or
# format("{user}") inside a real goal are fine (Hermes narrowed its check for the same reason)
_PLACEHOLDER = re.compile(r"^\s*(todo|tbd|task\s*\d*|goal\s*\d*|\.\.\.|placeholder|<[^<>]{1,40}>|\{[^{}]{1,40}\})\s*$",
                          re.I)
# office_task counts as a command for sub-agents: its engines run model-written code
NO_COMMANDS = {"bash", "bash_start", "bash_many", "probe", "trace", "run_tests", "office_task"}
REPORTS_BUDGET = 60000


# ---------- settings ----------------------------------------------------------------------------------------------
def settings() -> dict:
    """Sub-agent settings (Settings, Advanced; meshpool.config), read from the file so changes apply at once."""
    from meshpool_harness import assistant as A
    s = A.subagent_settings()
    from meshpool_harness import config as C
    try:
        saved = C.read()
    except Exception:  # noqa: BLE001
        saved = {}

    def get(key, default=""):
        return (saved[key] if key in saved else os.environ.get(key)) or default

    def flag(key, default):
        return str(get(key, default)).strip().lower() not in ("0", "off", "false", "no")

    def num(key, default, lo, hi):
        try:
            return max(lo, min(hi, int(float(get(key, default)))))
        except (ValueError, OverflowError):              # "inf", "nan": the default
            return default
    def steps_or_none(hi):
        """0 (the default), blank or text: no step limit (0.0.36, the owner: "no limits at all"); a number caps it."""
        try:
            n = int(float(get("MH_SUBAGENT_STEPS", "0") or 0))
        except (ValueError, OverflowError):              # "inf", "nan": the default, no limit
            return 0
        return 0 if n <= 0 else max(5, min(hi, n))
    access = str(get("MH_SUBAGENT_ACCESS", "inherit")).strip().lower()
    s.update(auto_approve=flag("MH_SUBAGENT_AUTO_APPROVE", "0"),
             depth=num("MH_SUBAGENT_DEPTH", 1, 1, 3),
             summary_chars=num("MH_SUBAGENT_SUMMARY_CHARS", 24000, 2000, 200000),
             # in-process sub-agents have no MCP call timeout to stay under: Hermes-sized limits
             parallel=num("MH_SUBAGENT_PARALLEL", 4, 1, 10), max_tasks=12,
             steps=steps_or_none(250), minutes=num("MH_SUBAGENT_MINUTES", 0, 0, 240),
             access=access if access in ("read", "edit") else "inherit")
    return s


# Meshpool's office server reads local files and runs without asking; other servers' "path" is often remote (a repo,
# a bucket, an API) and they need a yes from a sub-agent anyway (and in Full access it has bash)
OFFICE_MCP = "mcp__meshpool_office__"
PATH_KEYS = ("path", "paths", "file", "files", "file_path", "filename", "to", "deck")


def step_pictures(args) -> list[str]:
    """The picture files that the steps of edit_office_file read (insert_picture, replace_picture), under every name
    word_edit takes for the field. They are as much a read of the computer as `path` is."""
    ops = args.get("operations") if isinstance(args, dict) else None
    if isinstance(ops, str):                                   # the list as text, which the tool also takes
        try:
            ops = json.loads(ops)
        except ValueError:
            return []
    ops = [ops] if isinstance(ops, dict) else ops if isinstance(ops, list) else []
    return [o[k] for o in ops if isinstance(o, dict) for k in ("image", "path", "file", "picture_path", "image_path")
            if isinstance(o.get(k), str) and o[k].strip()]


def _mcp_paths_outside(root, args, chat=None) -> bool:
    """An MCP tool given a file path outside the project (its servers resolve them the same way: ~ and relative to
    the project); the files the user attached are fine."""
    vals = []
    for k in PATH_KEYS:
        v = args.get(k)
        vals += [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and x.strip()]
    vals += step_pictures(args)
    if not vals:
        return False
    return _paths_outside(root, vals, _uploads(chat))


def _uploads(chat=None) -> list:
    """This chat's attached-file folders (config.upload_roots): never another chat's."""
    from meshpool_harness import config as C
    try:
        return C.upload_roots(chat)
    except Exception:  # noqa: BLE001
        return []


def _paths_outside(root, vals, uploads) -> bool:
    """Any of these paths outside the project; the files the user attached are fine."""
    return any(_files_outside(root, {"files": [v]}) and not any(_under(v, b, root) for b in uploads or ()) for v in vals)


def _abs(f, root):
    """A path as the tools read it: ~ is home, a relative path is from the project (never this process's cwd)."""
    p = Path(str(f)).expanduser()
    return (p if p.is_absolute() else Path(root) / p).resolve()


def _under(f, base, root) -> bool:
    try:
        return base is not None and _abs(f, root).is_relative_to(base)
    except (OSError, ValueError):
        return False


def _skill_file(path, root) -> bool:
    """A file inside an enabled skill's folder (use_skill tells the agent to read them by full path)."""
    from meshpool_harness import skills as SK
    try:
        q = _abs(path or "", root)
        return any(q.is_relative_to(Path(s["path"]).parent.resolve()) for s in SK.enabled())
    except Exception:  # noqa: BLE001
        return False


def _files_outside(root, args) -> bool:
    for f in args.get("files") or []:
        try:
            p = Path(str(f)).expanduser()                 # "~/x" is the home folder, as office_task reads it
            p = (p if p.is_absolute() else Path(root) / p).resolve()
            if not p.is_relative_to(Path(root).resolve()):
                return True
        except (OSError, ValueError):
            return True
    return False


def _sub_sessions():
    """Sub-agent sessions: in the user's data folder (private), outside the chat list; ones a crash left are swept."""
    from meshpool_harness import config as C
    d = C.runs_dir() / "subagent-sessions"
    try:
        d.mkdir(parents=True, exist_ok=True)
        for old in d.iterdir():
            if time.time() - old.stat().st_mtime > 86400:
                shutil.rmtree(old, ignore_errors=True)
    except OSError:
        pass
    return d


def schema(max_children: int) -> dict:
    task = {"type": "object", "properties": {
        "goal": {"type": "string", "description": "What this sub-agent should do, specific and self-contained."},
        "context": {"type": "string", "description": "Background it needs: file paths, errors, constraints, the "
                    "language and tone of the result."},
        "output_schema": {"type": "object", "description": "Optional JSON Schema the final answer must match "
                          "(the sub-agent then replies with JSON only)."},
        "agent": {"type": "string", "description": "Optional: a saved sub-agent's name (see Saved sub-agents in "
                  "your instructions)."},
        "id": {"type": "string", "description": "Optional short name for this task, for depends_on."},
        "depends_on": {"type": "array", "items": {"type": "string"}, "description": "Optional: ids of tasks that "
                       "must finish first; this one then gets their reports and sees their changes."},
        "done_when": {"type": "string", "description": "Optional shell command that exits 0 when this task is done, "
                      "such as its tests. A failure gives the sub-agent one more try."}},
        "required": ["goal"]}
    return {"type": "function", "function": {"name": "delegate_task", "description": (
        "Hand self-contained parts of a job to sub-agents, each in a fresh context with your tools and "
        "permissions; only each one's final report comes back. Use it for independent parts (several sources, "
        "several files, alternatives), not for one quick step or work that needs the user. "
        f"Up to {max_children} tasks per call; the call returns when all have reported. For steps that build on "
        "each other, use id and depends_on; a task whose dependency failed is skipped so you can replan. "
        "Sub-agents know nothing of this chat, so put everything they need in goal and context. Their reports are "
        "their own account: check important claims (a file, a link) before you rely on them."),
        "parameters": {"type": "object", "properties": {
            "tasks": {"type": "array", "minItems": 1, "items": task,
                      "description": f"The tasks, up to {max_children}."}}, "required": ["tasks"]}}}


def check_goals(tasks) -> list[dict]:
    if isinstance(tasks, str):
        try:
            tasks = json.loads(tasks)
        except ValueError:
            tasks = [{"goal": tasks}]
    rows, seen, seen_ids = [], set(), set()
    for t in tasks or []:
        t = {"goal": t} if isinstance(t, str) else t
        if not isinstance(t, dict):
            continue
        goal = str(t.get("goal") or t.get("prompt") or "").strip()
        if not goal:
            continue
        if _PLACEHOLDER.search(goal):
            raise ValueError(f"The goal {goal[:60]!r} is a placeholder. Write out what the sub-agent should do.")
        if len(tasks) > 1 and len(goal) < 10:
            raise ValueError(f"The goal {goal!r} is too short to work on alone. Make each goal self-contained.")
        if isinstance(t.get("output_schema"), str):     # sent as a JSON string: read it
            try:
                t = {**t, "output_schema": json.loads(t["output_schema"])}
            except (ValueError, RecursionError):
                raise ValueError("output_schema is not valid JSON. Give it as a JSON Schema object.")
        if t.get("output_schema") is not None and not isinstance(t.get("output_schema"), dict):
            raise ValueError("output_schema must be a JSON Schema object, like {\"type\": \"object\", ...}.")
        deps = t.get("depends_on") or []
        deps = [deps] if isinstance(deps, str) else deps
        if not isinstance(deps, list):
            raise ValueError("depends_on must be a list of task ids.")
        row = {"goal": goal, "context": str(t.get("context") or "").strip(),
               "schema": t.get("output_schema") if isinstance(t.get("output_schema"), dict) else None,
               "title": str(t.get("title") or goal.splitlines()[0])[:80],
               "agent": str(t.get("agent") or "").strip(),         # a saved sub-agent by name (agents/*.md)
               "id": str(t.get("id") or "").strip()[:60],
               "depends_on": [str(d).strip()[:60] for d in deps if str(d).strip()],
               "done_when": str(t.get("done_when") or "").strip()[:2000]}
        key = json.dumps([row["goal"], row["context"], row["schema"], row["agent"], row["id"], row["depends_on"],
                          row["done_when"]], sort_keys=True, default=str)
        if row["id"]:
            if row["id"] in seen_ids:
                raise ValueError(f"Two tasks have the id {row['id']!r}. Give each task its own id.")
            seen_ids.add(row["id"])
        if key in seen:                                 # an identical request in the same batch runs once
            continue
        seen.add(key)
        rows.append(row)
    if not rows:
        raise ValueError("Give at least one task with a goal.")
    waves(rows)                                         # raises on a broken graph, before anything starts
    return rows


def waves(rows: list[dict]) -> list[list[int]]:
    """The order to run tasks in: lists of task indexes, each list after the ones before it, its tasks at the same
    time. Without depends_on every task is in the first list (as before). Raises ValueError, naming the tasks, for a
    duplicate id, an unknown id, a task that depends on itself, or a cycle."""
    ids = {}
    for i, r in enumerate(rows):
        if r.get("id"):
            if r["id"] in ids:
                raise ValueError(f"Two tasks have the id {r['id']!r}. Give each task its own id.")
            ids[r["id"]] = i
    need = {}
    for i, r in enumerate(rows):
        need[i] = set()
        for d in r.get("depends_on") or []:
            if d not in ids:
                raise ValueError(f"Task {i + 1} depends on {d!r}, but no task has that id. Ids: {', '.join(ids) or 'none'}.")
            if ids[d] == i:
                raise ValueError(f"Task {i + 1} ({d!r}) depends on itself.")
            need[i].add(ids[d])
    out, done = [], set()
    while len(done) < len(rows):
        wave = [i for i in range(len(rows)) if i not in done and need[i] <= done]
        if not wave:
            left = [rows[i].get("id") or str(i + 1) for i in range(len(rows)) if i not in done]
            raise ValueError(f"The tasks {', '.join(left)} depend on each other in a circle. Break the cycle.")
        out.append(wave)
        done.update(wave)
    return out


# ---------- a small JSON Schema check (type, required, properties, items, enum) ------------------------------------
_TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool,
          "null": type(None)}


def schema_errors(value, sch, path="$") -> list[str]:
    errs = []
    t = sch.get("type")
    if isinstance(t, str) and t in _TYPES:
        ok = isinstance(value, _TYPES[t]) and not (t in ("integer", "number") and isinstance(value, bool))
        if not ok:
            return [f"{path}: expected {t}"]
    # a schema the model wrote may be malformed (enum: 20, required: "name"): check only what is well formed
    if isinstance(sch.get("enum"), list) and value not in sch["enum"]:
        errs.append(f"{path}: not one of {sch['enum']}")
    if isinstance(value, dict):
        req = sch.get("required")
        for k in (req if isinstance(req, list) else []):
            if isinstance(k, str) and k not in value:
                errs.append(f"{path}: missing {k!r}")
        props = sch.get("properties")
        for k, sub in (props.items() if isinstance(props, dict) else ()):
            if k in value and isinstance(sub, dict):
                errs += schema_errors(value[k], sub, f"{path}.{k}")
    if isinstance(value, list) and isinstance(sch.get("items"), dict):
        for i, v in enumerate(value):
            errs += schema_errors(v, sch["items"], f"{path}[{i}]")
    return errs[:10]


def _json_of(text: str):
    """The JSON in a reply: plain (a string value may hold a ``` fence), the whole reply in one fence, or the first
    fenced block with prose around it. ValueError when there is none."""
    t = (text or "").strip()
    tries = [t]
    m = re.match(r"```[A-Za-z]*\s*(.*)```\s*$", t, re.S)
    if m:
        tries.append(m.group(1).strip())
    tries += [x.strip() for x in re.findall(r"```[A-Za-z]*\s*(.*?)```", t, re.S)]
    err = None
    for x in tries:
        try:
            return json.loads(x)
        except RecursionError:                            # absurdly deep nesting: not usable JSON
            err = ValueError("nested too deeply")
        except ValueError as e:
            err = err or e
    raise err or ValueError("no JSON")


# ---------- MCP tools a sub-agent may use -----------------------------------------------------------------------------
class ChildMcp:
    """The chat's MCP servers, minus the assistant server (memory, other chats, schedules, sub-agents). ``project``:
    the sub-agent's isolated copy. The servers are the chat's, started for the real project (MESHPOOL_PROJECT), so
    each call names the copy: the office tools then read and write there, not in the project the copy came from."""
    def __init__(self, mcp, project: str | None = None):
        self.m = mcp
        self.project = project
        self.last_images: list = []

    def _ok(self, name: str) -> bool:
        return not name.replace("-", "_").startswith(ASSISTANT_MCP)

    def has(self, name: str) -> bool:
        return self._ok(name) and self.m.has(name)

    def coerce(self, name: str, args: dict) -> dict:
        return self.m.coerce(name, args) if hasattr(self.m, "coerce") else args

    def schemas(self) -> list:
        return [s for s in self.m.schemas() if self._ok(s["function"]["name"])]

    def call_with_images(self, name: str, args: dict, project: str | None = None):
        """A nested sub-agent calls through its parent's ChildMcp: the nearest isolated copy still applies."""
        project = project or self.project
        if project:
            return self.m.call_with_images(name, args, project=project)
        if not hasattr(self.m, "call_with_images"):
            out = self.m.call(name, args)
            return out, list(getattr(self.m, "last_images", []) or [])
        return self.m.call_with_images(name, args)

    def call(self, name: str, args: dict):
        if self.project:                                 # an isolated copy: the call works in the copy
            out, self.last_images = self.call_with_images(name, args)
            return out
        if hasattr(self.m, "call_with_images"):          # this call's own images, not a sibling's
            out, self.last_images = self.m.call_with_images(name, args)
            return out
        out = self.m.call(name, args)
        self.last_images = list(getattr(self.m, "last_images", []) or [])
        return out

    def __getattr__(self, k):
        return getattr(self.m, k)


# ---------- one delegation (a call with one or more tasks) ----------------------------------------------------------
def _hook(parent, event: str, payload: dict) -> None:
    """Runs the user's hooks for a sub-agent event (agent/extras.py). Never raises."""
    try:
        from meshpool_harness.agent import extras as EX
        EX.run_hooks(parent.root, event, payload, timeout=15)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "agent.delegate._hook")


class Delegation:
    def __init__(self, parent, rows: list[dict], cfg: dict, depth: int, defs: dict | None = None):
        self.parent, self.rows, self.cfg, self.depth = parent, rows, cfg, depth
        self.defs = defs or {}                         # saved sub-agents by name (subagents.py)
        self.id = "deleg_" + uuid.uuid4().hex[:8]
        self.children: dict[str, dict] = {}            # subagent_id -> {agent, row, index, status, ...}
        self.lock = threading.Lock()
        self.stopped = False
        self.t0 = time.time()
        # parallel editors each get an isolated copy; read-only sub-agents and a single sub-agent share the project
        self.isolate = cfg.get("access") != "read" and len(rows) > 1

    # progress relayed into the chat, tagged with the sub-agent it comes from
    def _relay(self, sid: str, index: int, rec: dict):
        title = self.rows[index]["title"]

        def emit(ev):
            t = ev.get("type")
            if t == "tool_start":
                nm = str(ev.get("name") or "")
                nm = nm.split("__", 2)[-1] if nm.startswith("mcp__") else nm
                rec["trace"].append({"tool": nm, "target": str(ev.get("summary") or "")[:120], "ok": None})
                self.parent.emit({"type": "subagent", "delegation": self.id, "sid": sid, "index": index,
                                  "count": len(self.rows), "title": title, "kind": "tool", "tool": nm,
                                  "text": str(ev.get("summary") or "")[:160]})
            elif t == "tool_end" and rec["trace"]:
                rec["trace"][-1]["ok"] = bool(ev.get("ok"))
                path = rec.pop("pending_path", None)
                if ev.get("ok") and path and str(ev.get("name")) in ("write_file", "edit"):
                    rec["files"].add(str(path)[:300])
            elif t == "usage":
                for k in ("in", "cached", "out", "calls"):
                    rec["usage"][k] += int(ev.get(k) or 0)
                if isinstance(ev.get("cost"), (int, float)):
                    rec["usage"]["cost"] = rec["usage"].get("cost", 0.0) + float(ev["cost"])
            elif t == "error":
                rec["errors"].append(str(ev.get("text") or "")[:300])
        return emit

    def _child(self, sid: str, index: int, rec: dict):
        from meshpool_harness.agent import core as K
        parent, cfg, depth = self.parent, self.cfg, self.depth
        root = (rec.get("wt") or {}).get("workdir") or str(parent.root)   # its isolated copy, or the project
        names = [n for n in parent._tool_names() if n not in BLOCKED and n != "delegate_task"]
        defn = self.defs.get(self.rows[index]["agent"]) if self.rows[index].get("agent") else None
        if self.rows[index].get("agent") and not defn:   # never a general sub-agent with every tool in its place
            raise RuntimeError(f"no saved sub-agent named {self.rows[index]['agent']}")
        if defn:                                         # a saved sub-agent: its tools, from the chat's own
            from meshpool_harness.agent import subagents as SA
            names = SA.tool_names(defn, names) or [n for n in names if n in K.READ_ONLY]
        if cfg["access"] == "read":                      # read and research only
            names = [n for n in names if n in K.READ_ONLY and n != "office_task"]
        elif cfg["access"] == "edit":                    # read and edit files, never run commands
            names = [n for n in names if n not in NO_COMMANDS]
        names = [n for n in names if n not in cfg.get("deny", ())]   # run_readonly: no network, no asking the user
        nested = depth + 1 < cfg["depth"] and not cfg.get("deny")    # this child may delegate in turn
        top = getattr(parent, "_delegate_top", parent)   # the chat itself, however deep this sub-agent is
        deleg = self

        def bypass() -> bool:                            # the chat is in Bypass permissions now: nothing asks
            return K.C.effective_mode(getattr(top, "mode", None)) == "bypass"

        def approve(kind, title, detail):                # nobody to ask: refuse, or allow once
            if cfg["auto_approve"] or bypass():
                return "yes", ""
            return "no", ("sub-agents cannot ask for approval; this needs the user (or the setting \"Sub-agents "
                          "approve their own actions\")")

        class Child(K.Agent):
            final_only = False
            reports_to_agent = True      # its answer goes to the parent model (often JSON), not to the user

            def _net_off(self):          # the chat's internet switch, however deep this sub-agent is
                return top._net_off()

            def _tool_names(self):
                return names + (["delegate_task"] if nested else [])

            def _permit(self, name, args):              # unattended: never read outside the project, any mode
                if self.final_only:                      # out of steps: only the report is left
                    return False, "you are out of steps: no more tool calls; reply with your report now"
                web = name.replace("-", "_") in ("fetch_url", "mcp__meshpool_web__web_fetch")
                if name == "read_file" and _skill_file(args.get("path"), root):
                    return True, ""                      # a skill's own files: use_skill already shows SKILL.md
                if not bypass() and ((self._outside(name, args) and not web) or \
                        (name == "office_task" and _paths_outside(root, args.get("files") or [], _uploads(getattr(top, "id", None)))) or \
                        (name.replace("-", "_").startswith(OFFICE_MCP) and _mcp_paths_outside(root, args, getattr(top, "id", None)))):
                    return False, ("sub-agents only read inside the project; ask the user to attach the file")
                if name in ("write_file", "edit"):
                    rec["pending_path"] = args.get("path")
                self.mode = top.mode                     # the chat's mode now: the user may have tightened it
                if getattr(top, "plan", False) and name not in K.PLAN_TOOLS and \
                        name.replace("-", "_") not in K.PLAN_MCP:   # what the chat itself may do in plan mode
                    return False, "the chat is in plan mode now: nothing may change"
                if name == "office_task" and self.mode not in ("auto", "skip", "bypass") and "office_task" not in self.always:
                    # its engines run model-written code: for a sub-agent that is a command, so it needs approval
                    decision, note = self.approve("bash", "Run an office engine job?",
                                                  json.dumps(args, ensure_ascii=False)[:3000])
                    return decision in ("yes", "always"), note or ""
                return super()._permit(name, args)

            def _check_stop(self):                       # Stop or the time limit
                if deleg.stopped or rec.get("stop"):
                    raise K.Interrupted()
                super()._check_stop()

        a = Child(root, mode=parent.mode, profile=parent.profile, approve=approve,
                  emit=self._relay(sid, index, rec), session_id="sub-" + sid, max_steps=cfg["steps"],
                  sessions_dir=str(_sub_sessions()),     # the user's own data folder, not the chat list
                  mcp=ChildMcp(parent.mcp, project=root if rec.get("wt") else None)
                  if parent.mcp and cfg["access"] == "inherit" else None)
        a._delegate_rec = rec                            # its own sub-agents' files count as its files
        a.usage_source = "subagent"                      # its calls are recorded under a task of its own, below
        a.usage_task = usage.start_task(chat=parent.id, parent=parent._ensure_task(), label="subagent")
        a._delegate_depth = depth + 1
        a._delegate_top = top
        a.always = top.always                            # "Allow ... in this chat" grants cover its sub-agents
        grep = a.ws.grep

        def grep_in_project(pattern, path=".", glob=None, **opts):   # a symlink must not carry a read outside the project
            # the places a sub-agent may read: the project, its own folder (full tool outputs), attached files
            return grep(pattern, path, glob, inside_only=[a.root, a.dir] + _uploads(getattr(top, "id", None)), **opts)
        a.ws.grep = grep_in_project
        glob = a.ws.glob

        def glob_in_project(pattern):                    # nor a symlinked folder a listing outside it
            return glob(pattern, inside_only=True)
        a.ws.glob = glob_in_project
        a.model = (defn or {}).get("model") or cfg["model"] or parent.current_model()
        if defn and defn.get("effort"):
            a.effort = K.effort_choice(defn["effort"])
        if defn and defn.get("omit_instructions"):        # the project's AGENTS.md and the like stay out
            a._no_instructions = True
            a.messages[0]["content"] = a.system_prompt()
        row = self.rows[index]
        block = ("\n\nYou are a focused sub-agent working on one part of a larger job; other sub-agents may work on "
                 "other parts at the same time. You know nothing about the conversation that started you: your task "
                 "and context below are all you have.\n\nYOUR TASK:\n" + row["goal"])
        if defn:
            block += (f"\n\nYOUR ROLE ({defn['name']}), " + ("saved by the user" if defn.get("own") else
                      "from this project's agents folder") + ":\n" + defn["prompt"][:20000])
        if defn and defn.get("skills"):                   # skills the definition loads up front
            from meshpool_harness import skills as SK
            got, room = [], 30000
            for sk in defn["skills"][:8]:
                try:
                    t = SK.instructions(sk, by_user=True)
                except ValueError:
                    continue
                if len(t) <= room:
                    got.append(t)
                    room -= len(t)
            if got:
                block += "\n\nSKILLS LOADED FOR YOU (follow them):\n\n" + "\n\n---\n".join(got)
        if row["context"]:
            block += "\n\nCONTEXT:\n" + row["context"]
        if row.get("dep_reports"):
            block += ("\n\nTHE STEPS THIS TASK BUILDS ON (done; their changes are already in the project):\n"
                      + row["dep_reports"])
        if row.get("done_when"):
            block += ("\n\nDONE WHEN: this command exits 0 in the workspace (it is run when you report): "
                      + row["done_when"])
        block += f"\n\nWORKSPACE: {root}" + (
            "" if getattr(a, "_no_instructions", False) else " (the project's instructions above apply to you too)")
        if rec.get("wt"):
            block += (f"\n(This is your own isolated copy of the project {parent.root}: work only in the copy. Other "
                      "sub-agents cannot see your edits; the chat applies them to the project when you report.)")
        block += ("\n\nWhen you are done, reply with a tight report: what you did, what you found (with a file path "
                  "or link for every fact), files you created or changed, and anything you could not do. You cannot "
                  "ask the user anything; if something needs them, say so in the report.")
        if row["schema"]:
            block += ("\n\nOUTPUT CONTRACT (checked by a machine): your final reply must be only JSON matching this "
                      "schema, with no other text:\n" + json.dumps(row["schema"])[:4000])
        a.messages[0]["content"] += block
        return a

    def _one(self, index: int) -> dict:
        row = self.rows[index]
        sid = f"sa-{index}-{uuid.uuid4().hex[:8]}"
        rec = {"index": index, "status": "running", "trace": [], "files": set(), "errors": [], "stop": False,
               "usage": {"in": 0, "cached": 0, "out": 0, "calls": 0}, "t0": time.time(), "goal": row["goal"]}
        with self.lock:
            self.children[sid] = rec
        self.parent.emit({"type": "subagent", "delegation": self.id, "sid": sid, "index": index,
                          "count": len(self.rows), "title": row["title"], "kind": "start"})
        _hook(self.parent, "SubagentStart", {"subagent": sid, "title": row["title"], "goal": str(row["goal"])[:2000]})
        if self.stopped:
            rec.update(status="interrupted", summary="Not started: the sub-agents were stopped.")
            return self._entry(sid, rec)
        a = None
        try:
            if self.isolate:
                rec["wt"] = self._copy(row)
            a = rec["agent"] = self._child(sid, index, rec)
            cfg_steps0 = a.max_steps
            reply = a.send(row["goal"]) or ""
            # Stop is decided per agent, at the moment its own work ended: a report that was already written is
            # kept even if Stop is pressed a moment later (self.stopped only keeps new agents from starting)
            stopped = bool(a._stop or rec["stop"])
            if row["schema"] and reply.strip() and not stopped:
                rec["schema_retries"] = 0
                errs = self._check(reply, row["schema"])
                used = sum(1 for m in a.messages if m.get("role") == "assistant")
                if errs and (not cfg_steps0 or used < cfg_steps0):   # one correction, as in Hermes, within the budget
                    rec["schema_retries"] = 1
                    a.max_steps = cfg_steps0 - used if cfg_steps0 else 0
                    reply = a.send("Your reply does not match the output schema: " + "; ".join(errs) +
                                   ". Reply again with only the JSON.") or reply
                    stopped = bool(a._stop or rec["stop"])
                    errs = self._check(reply, row["schema"])
                rec["schema_valid"], rec["schema_errors"] = not errs, errs
            hit_steps = any("Stopped after" in e for e in rec["errors"])
            if hit_steps and not stopped:                 # out of steps: one last answer, no tools, with the report
                a.final_only, a._no_tools, a.max_steps = True, True, 1   # tools stay listed; tool_choice "none"
                final = a.send("You have used all your steps. Stop working now and reply with your report: what "
                               "you did, what you found, files you changed, and what is left undone." +
                               (" Your reply must still be only JSON matching the output schema." if row["schema"]
                                else "")) or ""
                stopped = bool(a._stop or rec["stop"])
                if final.strip() or stopped:
                    reply = final
                else:                                     # no report even then: say so, never stale narration
                    last = next((m.get("content") for m in reversed(a.messages) if m.get("role") == "assistant"
                                 and isinstance(m.get("content"), str) and m["content"].strip()), "")
                    reply = (f"This sub-agent used all {cfg_steps0} of its steps without writing a report. Its last "
                             "actions: " + ", ".join(f"{t['tool']}({t['target'][:40]})" for t in rec["trace"][-5:])
                             + (f"\n\nIts last note: {last.strip()[:1000]}" if last.strip() else ""))
                if row["schema"]:                         # the report still answers to the output contract
                    errs = self._check(reply, row["schema"])
                    rec["schema_valid"], rec["schema_errors"] = not errs, errs
                    rec.setdefault("schema_retries", 0)
            if stopped:
                rec["status"], rec["exit"] = "interrupted", "interrupted"
            elif hit_steps:
                rec["status"], rec["exit"] = "completed", "max_steps"
            elif not reply.strip() or (rec["errors"] and not reply.strip()):
                rec["status"], rec["exit"] = "failed", "error"
            else:
                rec["status"], rec["exit"] = "completed", "completed"
            if row.get("done_when") and rec["status"] == "completed" and rec.get("exit") == "completed" and not stopped:
                reply = self._done_check(a, row, rec, reply, cfg_steps0)
            if not reply.strip():                         # stopped or failed: what it had written so far
                reply = next((m.get("content") for m in reversed(a.messages) if m.get("role") == "assistant"
                              and isinstance(m.get("content"), str) and m["content"].strip()), "")
                if rec["status"] == "failed" and rec["errors"]:   # say why, so the chat can decide to retry
                    rec["error"] = rec["errors"][-1]
                    reply = (f"Error: {rec['error']}" + (f"\n\nWritten before it failed:\n{reply.strip()}"
                                                         if reply.strip() else ""))
            rec["summary"] = reply.strip() or (rec["errors"][-1] if rec["errors"] else "(no report)")
        except Exception as e:  # noqa: BLE001 - one failed part must not sink the rest
            rec.update(status="error", exit="error", error=f"{type(e).__name__}: {e}"[:300],
                       summary=f"This sub-agent failed: {type(e).__name__}: {e}")
        finally:
            if a is not None:
                out_dir = str(a.ws.run_dir)                # a full tool output its report points to: keep it
                keep = self.parent.ws.run_dir / f"subagent-{sid}-output"
                forms = [(out_dir, str(keep)), (json.dumps(out_dir)[1:-1], json.dumps(str(keep))[1:-1])]  # JSON too
                summ = str(rec.get("summary") or "")
                if any(o in summ for o, _ in forms) and a.ws.run_dir.is_dir():
                    try:
                        shutil.copytree(a.ws.run_dir, keep, dirs_exist_ok=True)
                        for o, n in forms:
                            summ = summ.replace(o, n)
                        rec["summary"] = summ
                    except OSError:
                        pass
                shutil.rmtree(a.dir, ignore_errors=True)
                rec["steps"] = sum(1 for m in a.messages if m.get("role") == "assistant")
        return self._entry(sid, rec)

    def _halted(self, a, rec) -> bool:
        return bool(self.stopped or rec.get("stop") or getattr(a, "_stop", False))

    def _run_check(self, a, cmd: str, rec: dict):
        """(passed, output) for a done check run as the sub-agent's own command (its folder, its permissions: a
        sub-agent cannot ask, so a command that needs a yes is not run). passed is None when it did not run or was
        stopped: Stop or the time limit is never a failed check."""
        from meshpool_harness.agent import core as K
        if self._halted(a, rec):
            return None, "not run: the sub-agents were stopped"
        if "bash" not in a._tool_names():
            return None, "not run: sub-agents here cannot run commands (Settings, sub-agent access)"
        try:
            out = str(a._run_tool({"id": f"done-check-{uuid.uuid4().hex[:6]}", "type": "function",
                                   "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}) or "")
        except K.Interrupted:
            return None, "not run: the sub-agents were stopped"
        if self._halted(a, rec):
            return None, "not finished: the sub-agents were stopped while it ran"
        m = re.search(r"\[exit (-?\d+)\]", out)
        if not m:
            return None, ("not run: a sub-agent cannot ask for approval, and this command needs it (the user can run "
                          "it, or turn on Settings, Sub-agents approve their own actions)")
        return m.group(1) == "0", out.strip()[-1500:]

    def _done_check(self, a, row: dict, rec: dict, reply: str, steps0: int) -> str:
        """The task's done_when command after its report; one more try with the output when it fails. A task with
        an output schema keeps its reply as JSON: the result goes in done_check, never into the reply."""
        passed, out = self._run_check(a, row["done_when"], rec)
        runs = 0 if out.startswith("not run") else 1
        used = sum(1 for m in a.messages if m.get("role") == "assistant")
        if passed is False and (not steps0 or used < steps0) and not self._halted(a, rec):
            a.max_steps = steps0 - used if steps0 else 0
            fixed = a.send("The done check for this task failed. Command: " + row["done_when"] + "\nOutput:\n"
                           + out[-3000:] + "\nFix it so the command exits 0, then report again."
                           + (" Your reply must still be only JSON matching the output schema." if row["schema"]
                              else "")) or ""
            if fixed.strip():
                reply = fixed
                if row["schema"]:                         # the new reply answers to the contract too
                    errs = self._check(reply, row["schema"])
                    rec["schema_valid"], rec["schema_errors"] = not errs, errs
            if not self._halted(a, rec):
                passed, out = self._run_check(a, row["done_when"], rec)
                runs += 0 if out.startswith("not") else 1
            else:
                passed, out = None, "not finished: the sub-agents were stopped"
        rec["done_check"] = {"command": row["done_when"], "passed": passed, "tries": runs, "output": out[-600:]}
        if passed is False:
            rec["status"], rec["exit"] = "failed", "done_check_failed"
        if row["schema"]:
            return reply
        if passed is False:
            return (reply or "").rstrip() + ("\n\nDone check FAILED (" + row["done_when"] + "):\n" + out[-800:])
        if passed is None:
            return (reply or "").rstrip() + "\n\nDone check " + out[:300]
        return reply

    @staticmethod
    def _check(reply: str, sch: dict) -> list[str]:
        try:
            value = _json_of(reply)
        except ValueError as e:
            return [f"not valid JSON ({e})"]
        try:
            return schema_errors(value, sch)
        except Exception:  # noqa: BLE001 - a schema too broken to check must not lose the report
            return []

    def _entry(self, sid: str, rec: dict) -> dict:
        p = self.parent
        if isinstance(getattr(p, "_delegate_rec", None), dict):   # a sub-agent's sub-agent wrote these
            p._delegate_rec["files"].update(rec["files"])
        turn = getattr(p, "_turn_usage", None)
        if hasattr(p, "_absorb_usage"):
            p._absorb_usage(turn)                         # the sub-agents' calls sit in the chat's task: count them once
        summary = str(rec.get("summary") or "")
        # every report of one call shares a budget (about 60k characters) so the result fits the chat's context;
        # a report cut to fit is kept in full in a file the model can read
        cap = min(self.cfg["summary_chars"], max(3000, REPORTS_BUDGET // max(1, len(self.rows))))
        truncated = len(summary) > cap
        if truncated:                                      # head and tail; the full report goes to a file
            f = p.ws.run_dir / f"subagent-{sid}.txt"
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(summary, encoding="utf-8")
                where = f" The full report is in {f} (read it with read_file)."
            except OSError:
                where = ""
            summary = (summary[:cap * 3 // 4] + f"\n\n[... {len(summary) - cap} characters left out.{where} ...]\n\n"
                       + summary[-cap // 4:])
        e = {"task_index": rec["index"], "subagent_id": sid, "goal": rec["goal"][:200], "status": rec["status"],
             "exit_reason": rec.get("exit", rec["status"]), "summary": summary, "truncated": truncated,
             "duration_seconds": round(time.time() - rec["t0"], 1), "steps": rec.get("steps", 0),
             "tokens": {"input": rec["usage"]["in"], "output": rec["usage"]["out"]},
             "files_written": sorted(rec["files"])[:50],
             "tool_trace": [f"{t['tool']}({t['target'][:60]}){'' if t['ok'] is not False else ' failed'}"
                            for t in rec["trace"][-30:]]}
        for k in ("error", "schema_valid", "schema_errors", "schema_retries", "done_check"):
            if k in rec:
                e[k] = rec[k]
        rec["entry"] = e
        self.parent.emit({"type": "subagent", "delegation": self.id, "sid": sid, "index": rec["index"],
                          "count": len(self.rows), "title": self.rows[rec["index"]]["title"], "kind": "done",
                          "status": e["status"], "text": f"{e['status']} in {e['duration_seconds']:.0f} s"})
        _hook(self.parent, "SubagentStop", {"subagent": sid, "status": rec.get("status"), "summary": str(rec.get("summary") or "")[:2000]})
        return e

    def _copy(self, row: dict) -> dict | None:
        """An isolated copy of the project for one sub-agent, or None (it then works in the project itself)."""
        from meshpool_harness import worktrees as WT
        return WT.subagent_copy(self.parent.root, self.id, row["title"])

    def _apply(self, results: list) -> None:
        """Bring each sub-agent's changes into the project, in task order, and remove its copy. A sub-agent whose
        changes conflict with earlier ones is reported (and its work kept on its branch), never forced in."""
        from meshpool_harness import worktrees as WT
        by_sid = {r.get("subagent_id"): r for r in results}
        with self.lock:
            items = sorted(self.children.items(), key=lambda kv: kv[1]["index"])
        for sid, rec in items:
            wt = rec.pop("wt", None)
            if not wt:
                continue
            res = WT.apply_subagent_copy(wt)
            kept = res["kept_branch"]
            e = by_sid.get(sid)
            if e is None:
                continue
            base, root = str(wt["workdir"]), str(self.parent.root)
            e["files_written"] = [root + f[len(base):] if f.startswith(base + os.sep) else f
                                  for f in e["files_written"]]
            e["changes_applied"] = res["ok"]
            if not res["ok"]:
                bad = res["bad"]
                e["conflicts"] = bad[:50]
                e["summary"] = (e["summary"] + "\n\nIts changes were NOT applied to the project: "
                                + res["reason"]
                                + (f" Files: {', '.join(bad[:10])}." if bad else "")
                                + (f" They are kept on git branch {kept}." if kept else "")
                                + (f" Its files are kept in {res['kept_dir']}." if res.get("kept_dir") else ""))

    def _drop_copies(self) -> None:
        from meshpool_harness import worktrees as WT
        with self.lock:
            wts = [r.pop("wt", None) for r in self.children.values()]
        kept = []
        for wt in wts:
            if wt:
                try:
                    d = WT.discard(wt["id"], keep_work=True)     # unmerged work is kept, never deleted
                except Exception:  # noqa: BLE001
                    d = {"kept_dir": wt.get("workdir")}         # not removed: it is still where it was
                if d.get("kept_branch") or d.get("kept_dir"):
                    kept.append(f"git branch {d['kept_branch']}" if d.get("kept_branch") else str(d["kept_dir"]))
        partial = getattr(self, "partial", None)
        if kept and isinstance(partial, dict):
            partial["note"] = ((partial.get("note") or "") + " Unapplied sub-agent work is kept in: "
                               + ", ".join(kept) + ".").strip()

    def run(self, cancelled=lambda: False) -> dict:
        """Run every task (at most cfg['parallel'] at once) until done, the time limit, or Stop."""
        from concurrent.futures import ThreadPoolExecutor
        deadline = self.t0 + self.cfg["minutes"] * 60 if self.cfg["minutes"] else None
        done = threading.Event()

        def watch():
            while not done.is_set():
                if not self.stopped and ((deadline and time.time() > deadline) or cancelled()):
                    self.stop_all("the time limit" if deadline and time.time() > deadline else "Stop")
                done.wait(0.5)
        threading.Thread(target=watch, daemon=True).start()
        ex = ThreadPoolExecutor(max(1, min(self.cfg["parallel"], len(self.rows))))
        results, futs = [], []
        by_index: dict[int, dict] = {}
        ids = {r["id"]: i for i, r in enumerate(self.rows) if r.get("id")}
        try:
            for wave in waves(self.rows):
                run, futs = [], []
                for i in wave:
                    deps = [ids[d] for d in self.rows[i].get("depends_on") or []]
                    bad = [d for d in deps if not _finished(by_index.get(d))]
                    if bad or self.stopped:
                        e = self._skipped(i, [] if self.stopped else bad, by_index)   # a stop is not a failure
                        by_index[i] = e
                        results.append(e)
                    else:
                        if deps:
                            self.rows[i]["dep_reports"] = _dep_reports([by_index[d] for d in deps], self.rows)
                        run.append(i)
                # parallel editors each get an isolated copy, a step running alone works in the project itself
                self.isolate = self.cfg.get("access") != "read" and len(run) > 1
                futs = [ex.submit(self._one, i) for i in run]
                got = [f.result() for f in futs]
                self._apply(got)                         # the next steps see these changes in the project
                for e in got:
                    by_index[e["task_index"]] = e
                futs = []
                results += got
        except BaseException:                            # Ctrl+C in the terminal agent: stop them all, wait, go on
            self.stop_all("Stop")
            while True:
                try:
                    ex.shutdown(wait=True)
                    break
                except BaseException:  # noqa: BLE001 - a second Ctrl+C while they stop: keep waiting (about 1 s)
                    continue
            self.why = "Ctrl+C"
            got = {e["task_index"]: e for e in results}
            for f in futs:
                if f.done() and not f.exception():
                    got.setdefault(f.result()["task_index"], f.result())
            for i in range(len(self.rows)):               # steps of later waves never started: say so
                if i not in got and not any(r.get("index") == i for r in self.children.values()):
                    got[i] = self._skipped(i, [], {})
            self.partial = self._result(list(got.values()))
            self._drop_copies()                           # unapplied work stays on its branch
            raise
        finally:
            done.set()
            ex.shutdown(wait=False)
        return self._result(results)

    def _result(self, results: list) -> dict:
        out = {"delegation_id": self.id, "results": sorted(results, key=lambda r: r["task_index"]),
               "total_duration_seconds": round(time.time() - self.t0, 1)}
        if getattr(self, "why", ""):
            out["note"] = f"The sub-agents were stopped by {self.why}; unfinished parts report what they had."
        skipped = [r for r in results if r["status"] == "skipped"]
        failed = [r for r in results if r["status"] in ("failed", "error") or r.get("changes_applied") is False]
        if skipped and not failed and getattr(self, "why", ""):
            pass                                          # only a stop: the note above says so
        elif skipped or (failed and any(r.get("depends_on") for r in self.rows)):
            out["note"] = ((out.get("note") or "") + f" {len(failed)} step(s) did not finish and {len(skipped)} step(s) "
                           "that depend on them were not started. Replan: fix what failed (the reports say why), then "
                           "call delegate_task again with the steps that are left, or do them yourself.").strip()
        return out

    def _skipped(self, index: int, bad: list, by_index: dict) -> dict:
        """The entry of a step that was not started: a step it depends on did not finish, or Stop came first."""
        row = self.rows[index]
        sid = f"sa-{index}-skipped"
        if bad:
            why = "; ".join(f"task {d + 1} ({self.rows[d].get('id') or self.rows[d]['title'][:40]}) "
                            f"{_why_unfinished(by_index.get(d))}" for d in bad)
            text = f"Not started: it depends on {why}."
        else:
            text = "Not started: the sub-agents were stopped."
        self.parent.emit({"type": "subagent", "delegation": self.id, "sid": sid, "index": index,
                          "count": len(self.rows), "title": row["title"], "kind": "done",
                          "status": "skipped" if bad else "interrupted", "text": text[:160]})
        return {"task_index": index, "subagent_id": sid, "goal": row["goal"][:200],
                "status": "skipped" if bad else "interrupted",
                "exit_reason": "dependency_failed" if bad else "interrupted", "summary": text, "truncated": False,
                "duration_seconds": 0.0, "steps": 0, "tokens": {"input": 0, "output": 0}, "files_written": [],
                "tool_trace": []}

    def stop_all(self, why: str = "Stop"):
        self.stopped, self.why = True, why
        with self.lock:
            agents = [r.get("agent") for r in self.children.values()]
        for a in agents:
            if a is not None and not getattr(a, "_stop", False):
                a.stop()


def _finished(e: dict | None) -> bool:
    """A step its dependents can build on: it reported normally, its done check did not fail, its changes applied."""
    dc = e.get("done_check") if e else None
    return bool(e) and e["status"] == "completed" and e.get("exit_reason") == "completed" \
        and (dc is None or dc.get("passed") is True) and e.get("changes_applied") is not False


def _why_unfinished(e: dict | None) -> str:
    if not e:
        return "did not run"
    if e.get("changes_applied") is False:
        return "finished, but its changes could not be applied"
    if (e.get("done_check") or {}).get("passed") is False:
        return "failed its done check"
    if e.get("done_check") and e["done_check"].get("passed") is None:
        return "could not be checked (its done check " + str(e["done_check"].get("output") or "")[:120] + ")"
    return f"ended as {e['status']} ({e.get('exit_reason')})"


def _dep_reports(entries: list, rows: list, cap: int = 3000) -> str:
    """The reports of the steps a task builds on, each cut to cap characters."""
    out = []
    for e in entries:
        r = rows[e["task_index"]]
        text = str(e.get("summary") or "")
        out.append(f"- {r.get('id') or 'task ' + str(e['task_index'] + 1)}: {r['goal'][:200]}\n"
                   + (text if len(text) <= cap else text[:cap] + " [...]"))
    return "\n\n".join(out)


# ---------- the tool -------------------------------------------------------------------------------------------------
def report(result: dict) -> str:
    """The results as the model reads them: a short text, then the JSON."""
    lines = []
    for r in result["results"]:
        lines.append(f"## Task {r['task_index'] + 1}: {r['goal'][:80]}\nstatus: {r['status']} ({r['exit_reason']}), "
                     f"{r['duration_seconds']} s, {r['steps']} steps"
                     + (f", files: {', '.join(r['files_written'][:10])}" if r["files_written"] else "")
                     + ({True: ", done check passed", False: ", done check FAILED", None: ", done check not run"}
                        [r["done_check"].get("passed")] if r.get("done_check") else "")
                     + "\n\n" + r["summary"])
    head = f"{len(result['results'])} sub-agent report(s) (delegation {result['delegation_id']})."
    if result.get("note"):
        head += " " + result["note"]
    return head + "\n\n" + "\n\n".join(lines) + "\n\n```json\n" + _json_block(result) + "\n```"


def _json_block(result: dict, limit: int = 8000) -> str:
    """The machine-readable part, always whole JSON: made smaller step by step (tool traces, then file lists,
    then goals) until it fits, never cut in the middle."""
    rows = [{k: v for k, v in r.items() if k != "summary"} for r in result["results"]]
    steps = [lambda r: r.update(tool_trace=r.get("tool_trace", [])[-5:]),
             lambda r: r.pop("tool_trace", None),
             lambda r: r.update(files_written=r.get("files_written", [])[:5]),
             lambda r: r.update(goal=str(r.get("goal", ""))[:60]),
             lambda r: r.pop("schema_errors", None),
             lambda r: r.update(files_written=[f[-80:] for f in r.get("files_written", [])][:2])]
    for shrink in [None] + steps:
        if shrink:
            for r in rows:
                shrink(r)
        text = json.dumps({**result, "results": rows}, ensure_ascii=False)
        if len(text) <= limit:
            return text
    return text


def run_tool(parent, args: dict) -> tuple[str, bool]:
    """delegate_task for an Agent: runs the sub-agents and returns (text for the model, ok) when all have reported,
    or as soon as they stop (Stop in the chat, the time limit): finished reports always come back."""
    cfg = settings()
    if not cfg["on"]:
        return "Sub-agents are off in Settings, Advanced. Do the parts yourself, one after another.", False
    depth = getattr(parent, "_delegate_depth", 0)
    if depth >= cfg["depth"]:
        return f"Sub-agents cannot start more sub-agents here (depth limit {cfg['depth']}).", False
    try:
        rows = check_goals(args.get("tasks"))
    except ValueError as e:
        return str(e), False
    if len(rows) > cfg["max_tasks"]:
        return (f"Too many tasks ({len(rows)}): at most {cfg['max_tasks']} per call. Split the work into fewer, "
                "larger parts, or call again for the rest."), False
    parent.__dict__.pop("_delegate_partial", None)       # never an older call's reports
    from meshpool_harness.agent import subagents as SA
    defs = SA.definitions(parent.root) if any(r.get("agent") for r in rows) else {}
    unknown = sorted({r["agent"] for r in rows if r.get("agent") and SA._slug(r["agent"]) not in defs})
    if unknown:
        return (f"No saved sub-agent named {', '.join(unknown)}. Saved ones: {', '.join(defs) or 'none'}. Leave "
                "agent out to use a general sub-agent."), False
    for r in rows:
        if r.get("agent"):
            r["agent"] = SA._slug(r["agent"])
            r["title"] = f"{r['agent']}: {r['title']}"[:80]
    d = Delegation(parent, rows, cfg, depth, defs)
    reg = parent.__dict__.setdefault("_delegations", {})
    reg[d.id] = d
    gen = getattr(parent, "_gen", 0)
    if hasattr(parent, "_ensure_task"):
        parent._ensure_task()                             # one usage task for every sub-agent, made before they start
    try:
        res = d.run(cancelled=lambda: parent._stop or getattr(parent, "_gen", 0) != gen)
    except KeyboardInterrupt:                             # Ctrl+C: the turn ends, but what finished is kept as the
        if getattr(d, "partial", None):                   # tool's result (Agent._repair puts it in)
            parent._delegate_partial = report(d.partial)
        raise
    finally:
        reg.pop(d.id, None)
    if hasattr(parent, "_absorb_usage"):                  # every sub-agent has finished: count any call whose ledger
        parent._absorb_usage(getattr(parent, "_turn_usage", None))   # record landed after its report (CI run, 3.11)
    ok = any(r["status"] in ("completed", "interrupted") for r in res["results"])   # reports came back
    return report(res), ok


# run_readonly: what a fresh-eyes diagnosis may not use. The failing output and the diff go into its context, so it
# gets no tool that reaches the network (nothing leaves the machine that did not already go to the chat's own model).
DIAG_DENY = frozenset({"fetch_url", "web_search", "web_research", "office_task", "ask_user", "report_blocker",
                       "get_capability", "save_tool", "mcp_find_tools"})


def run_readonly(parent, goal: str, context: str = "", steps: int = 15, minutes: int = 5, cap: int = 2500) -> str:
    """One read-only sub-agent on the chat's own model and endpoint (the delegate machinery, access "read", no network
    tools), for a diagnosis that must not see the chat's earlier assumptions. Returns its report cut to `cap`
    characters, or "" when it did not finish or sub-agents are off. Stop in the chat stops it. Raises nothing but
    Stop (Interrupted / KeyboardInterrupt)."""
    cfg = settings()
    depth = getattr(parent, "_delegate_depth", 0)
    if not cfg["on"] or depth >= cfg["depth"]:
        return ""
    cfg = {**cfg, "access": "read", "parallel": 1, "steps": min(cfg["steps"], steps) if cfg["steps"] else steps, "deny": DIAG_DENY,
           "minutes": min(cfg["minutes"], minutes) if cfg["minutes"] else minutes, "auto_approve": False}
    try:
        rows = check_goals([{"goal": goal, "context": context, "title": "Diagnose a failing check"}])
        d = Delegation(parent, rows, cfg, depth)
        reg = parent.__dict__.setdefault("_delegations", {})
        reg[d.id] = d
        gen = getattr(parent, "_gen", 0)
        if hasattr(parent, "_ensure_task"):
            parent._ensure_task()
        try:
            res = d.run(cancelled=lambda: parent._stop or getattr(parent, "_gen", 0) != gen)
        finally:
            reg.pop(d.id, None)
        if hasattr(parent, "_absorb_usage"):
            parent._absorb_usage(getattr(parent, "_turn_usage", None))
        r = res["results"][0]
        if r["status"] != "completed" or r.get("exit_reason") != "completed":
            return ""
        return str(r.get("summary") or "").strip()[:cap]
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as e:  # noqa: BLE001 - an extra diagnosis never fails the caller
        if type(e).__name__ == "Interrupted":
            raise
        return ""


def stop_all(parent):
    """Stop in the chat: every sub-agent it is running."""
    for d in list(getattr(parent, "_delegations", {}).values()):
        d.stop_all("Stop")
