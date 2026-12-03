"""Saved sub-agents: named helpers defined in Markdown files, which delegate_task can start by name.

Where they live (yours win for the same name):
  <project>/.claude/agents/*.md    a project's Claude Code agents, read as they are, once you trust the folder
  <project>/.meshpool/agents/*.md  the project's own, once you trust the folder
  <meshpool home>/agents/*.md      yours, for every project

Each file:
  ---
  name: reviewer
  description: Reviews a diff for bugs and missing tests
  tools: read_file, grep, glob        (optional; Claude Code names such as Read, Grep, Bash also work)
  model: provider/model-id             (optional)
  ---
  The instructions the sub-agent follows.

A definition can only narrow what a sub-agent may do: its tools are picked from the chat's own, and every action is
checked like the chat's.
"""
from __future__ import annotations

import re
from pathlib import Path

from meshpool_harness import config as C

# Claude Code tool names, read as Meshpool's
ALIASES = {"read": ["read_file"], "grep": ["grep"], "glob": ["glob"], "ls": ["list_dir", "glob"],
           "bash": ["bash", "bash_many", "bash_start", "shell"], "edit": ["edit", "apply_patch", "notebook_edit"],
           "multiedit": ["edit", "apply_patch"], "write": ["write_file"], "notebookedit": ["notebook_edit"],
           "webfetch": ["fetch_url"], "websearch": ["web_search"], "todowrite": ["todo_write"],
           "task": ["delegate_task"]}
_NAME = re.compile(r"[^a-z0-9_-]+")


def _slug(s: str) -> str:
    return _NAME.sub("-", str(s or "").strip().lower()).strip("-")[:60]


def _list(v) -> list[str]:
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [x.strip() for x in re.split(r"[,\s]+", str(v or "")) if x.strip()]


def folders(root) -> list[Path]:
    """The project's folders first, the user's last, so the user's own definition wins for a name. A project's
    folders count only once the user trusts it (trust.py): its definitions steer what sub-agents do."""
    from meshpool_harness import trust as TR
    project = [Path(root) / ".claude" / "agents", Path(root) / ".meshpool" / "agents"] if TR.is_trusted(root) else []
    return project + [C.home() / "agents"]


_NO_MODEL = {"inherit", "default", "sonnet", "opus", "haiku", "fast", "best", "auto"}   # Claude Code words: the chat's model


def ensure_defaults() -> None:
    """Offer each shipped sub-agent (defaults/agents/*.md, e.g. the ECC ones) once, by copying it into <home>/agents.
    The names offered are remembered in agents/.defaults-installed, so one the user deleted or edited stays that way."""
    import json
    src, dst = C.APP / "defaults" / "agents", C.home() / "agents"
    if not src.is_dir():
        return
    marker = dst / ".defaults-installed"
    try:
        done = set(json.loads(marker.read_text(encoding="utf-8"))) if marker.exists() else set()
        new = [f for f in sorted(src.glob("*.md")) if f.name not in done]
        if not new:
            return
        dst.mkdir(parents=True, exist_ok=True)
        for f in new:
            if not (dst / f.name).exists():
                (dst / f.name).write_bytes(f.read_bytes())
        marker.write_text(json.dumps(sorted(done | {f.name for f in new})), encoding="utf-8")
    except (OSError, ValueError):
        pass                                          # read-only folder or damaged marker: the next call tries again


def definitions(root) -> dict[str, dict]:
    """name -> {name, description, tools (None for all), model, prompt, path}."""
    from meshpool_harness import skills as SK
    ensure_defaults()
    out: dict[str, dict] = {}
    for d in folders(root):
        try:
            files = sorted(d.glob("*.md"))
        except OSError:
            continue
        for f in files:
            if SK.junk_name(f.name) or f.is_symlink() or not f.is_file():   # ._x: macOS metadata; never follow a link
                continue
            try:
                text = SK.clean(f.read_text(encoding="utf-8", errors="replace")[:60000])
                meta, body = SK.parse(text)
            except Exception as e:  # noqa: BLE001 - one bad file is skipped (and logged), never a failed chat (B2)
                import sys
                print(f"  Skipped the agent file {f}: {type(e).__name__}: {e}", file=sys.stderr)
                continue
            name = _slug(meta.get("name") or f.stem)
            if not name or not body.strip():
                continue
            tools = _list(meta.get("tools")) if meta.get("tools") else None
            omit = str(meta.get("omit-project-instructions") or meta.get("omitClaudeMd") or "").strip().lower()
            out[name] = {"name": name, "description": str(meta.get("description") or "").strip()[:300],
                         "skills": SK._front_list(text, "skills"),
                         "effort": str(meta.get("effort") or "").strip().lower(),
                         "omit_instructions": omit in ("true", "yes", "1"),
                         "tools": tools, "model": (str(meta.get("model") or "").strip()
                                                   if str(meta.get("model") or "").strip().lower() not in _NO_MODEL
                                                   else "") or None,
                         "own": f.parent.resolve() == (C.home() / "agents").resolve(),
                         "prompt": body.strip(), "path": str(f)}
    return out


def tool_names(defn: dict, available: list[str]) -> list[str]:
    """The tools of a definition, from the chat's own: all of them when it names none."""
    if not defn.get("tools"):
        return list(available)
    want: set[str] = set()
    for t in defn["tools"]:
        k = t.strip()
        want.update(ALIASES.get(k.lower().replace("_", "").replace(" ", ""), [k]))
        want.add(k)
    return [n for n in available if n in want or any(n.startswith(w.rstrip("*")) for w in want if w.endswith("*"))]


def catalog_text(root) -> str:
    """For the chat's own instructions: the saved sub-agents it can name in delegate_task."""
    defs = definitions(root)
    if not defs:
        return ""
    rows = "\n".join(f"- {d['name']}: {d['description'] or '(no description)'}" for d in list(defs.values())[:30])
    return ("\n\n# Saved sub-agents\n\nThe user saved these helpers. To use one, give its name as `agent` in a "
            "delegate_task task:\n" + rows)
