"""Meshpool assistant tools as an MCP server, shared by every harness: memory, scheduled tasks, past-chat search and
parallel sub-agents. The data lives in the Meshpool data folder (see meshpool_harness.assistant)."""
from __future__ import annotations

import os

from meshpool_harness import assistant as A
from meshpool_harness.agent.mcp_stdio import Tool, ToolFailed, cancel_check, private_args, serve


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


def _project() -> str:
    """The folder of the chat this call serves: the app sends it with each call (one process serves every chat), an
    outside harness sets MESHPOOL_PROJECT for a process of its own."""
    return str(private_args().get("_project") or os.environ.get("MESHPOOL_PROJECT", ""))


def _chat() -> str:
    """The chat this call serves (the app's _chat), else MH_CHAT_ID of an outside harness's own process."""
    return str(private_args().get("_chat") or os.environ.get("MH_CHAT_ID", ""))


def _scope() -> str:
    return A.chat_scope(_chat(), _project())


def _wrap(fn):
    def call(**kw):
        from meshpool_harness.core import usage as U
        try:
            with U.bind_chat(_chat()):             # a sub-agent's model calls count for the chat that asked
                return fn(**kw)
        except (ValueError, KeyError) as e:
            raise ToolFailed(str(e))
    return call


def memory_save(fact: str) -> str:
    if not A.settings()["memory_on"]:
        raise ToolFailed("The user turned memory off in meshpool settings.")
    return A.saved_beside(A.remember(fact), fact, _scope())


def project_note(note: str, folder: str = "") -> str:
    if not A.settings()["memory_on"]:
        raise ToolFailed("The user turned memory off in meshpool settings.")
    root = folder or _project() or os.getcwd()
    said, scope = A.remember_project(root, note), _scope()
    return A.saved_beside(said, note, scope) if scope == A.project_scope(root) else said      # saved lines of this chat's project only


def memory_view() -> str:
    return A.memory(_scope()) or "Memory is empty."


def memory_forget(text: str) -> str:
    return A.forget(text, _scope())


def schedule_task(prompt: str, when: str, name: str = "", time: str = "09:00", day: str = "mon", at: str = "",
                  minutes: int = 60, folder: str = "", mode: str = "", only_on_change: bool = False,
                  cron: str = "") -> str:
    if not mode:                                     # a task runs as a chat of the tab it was asked in
        mode = "code" if os.environ.get("MH_CHAT_KIND") == "code" else "cowork"
        try:
            from meshpool_harness.ui.agent_api import read_meta
            from meshpool_harness.ui.hub import is_code_session
            m = read_meta(_chat()) if _chat() else {}
            if m.get("kind") == "code":              # one of the Chat tab that has a folder is of that kind too: it stays there
                mode = "code" if is_code_session(m) else "cowork"
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "agent.assistant_mcp_server.schedule_task")
    t = A.add_task(name, prompt, when, time, day, at, minutes, folder or _project(),
                   "", mode, only_on_change, cron=cron)
    return (f"Scheduled \"{t['name']}\" {A.describe(t)}. It runs while meshpool is open on this computer; the user "
            "can change or delete it in Settings, Scheduled tasks. To also run it while meshpool is closed, they can turn on "
            "\"Also run tasks when meshpool is closed\" on the Scheduled tasks page.")


def list_scheduled_tasks() -> str:
    rows = A.tasks()
    return "\n".join(f"- {t['id']}: {t['name']} ({A.describe(t)})" for t in rows) or "No scheduled tasks."


def delete_scheduled_task(id: str) -> str:
    try:
        return "Deleted." if A.delete_task(id) else "No task with that id or name."
    except ValueError as e:                          # several tasks share the name: say which
        return str(e)


def search_chats(query: str = "") -> str:
    return A.search_chats(query, this_chat=_chat())


def run_subtasks(tasks: list, max_parallel: int = 0) -> str:
    """For Hermes, Codex, Pi and other harnesses: read-only sub-agents in this server's project. Meshpool's own chats
    run sub-agents in the app instead (agent/core.py _run_subtasks), where their mode and project are known."""
    import time
    asked, t0 = cancel_check(), time.time()

    def cancelled() -> bool:
        # Stop in Hermes, Codex or Pi: the call's notifications/cancelled when the harness forwards it, and in any
        # case the chat's own Stop stamp (MESHPOOL_STOP_FILE), so sub-agents never run on after Stop.
        if asked():
            return True
        f = os.environ.get("MESHPOOL_STOP_FILE")
        if not f:
            return False
        try:
            with open(f, encoding="utf-8") as fh:
                return float(fh.read().strip() or 0) >= t0
        except (OSError, ValueError):
            return False
    return A.run_subtasks(tasks, _project(), max_parallel, cancelled=cancelled)


TOOLS = {
    "memory_save": Tool(_wrap(memory_save), "Save one lasting fact or preference about the user or their work to "
                        "meshpool memory, shared by all future chats and harnesses. Use it when the user asks you to "
                        "remember something or states something durable about themselves (role, company, clients, tools, "
                        "style). Never save tasks, to-dos, bugs, feature requests, release plans or work in progress: "
                        "those stay in the chat. One short sentence per call, no dashes. Never save secrets, "
                        "passwords or keys.",
                        {"fact": {"type": "string"}}, ["fact"]),
    "project_note": Tool(_wrap(project_note), "Save one durable fact about this project for future chats in it: the "
                         "command that runs its tests or build, a convention, where something lives, a known pitfall. "
                         "One short sentence. Not tasks or progress; never secrets.",
                         {"note": {"type": "string"}, "folder": {"type": "string"}}, ["note"]),
    "memory_view": Tool(memory_view, "Show everything in meshpool memory."),
    "memory_forget": Tool(_wrap(memory_forget), "Remove memory lines that contain the given text. Use it when the "
                          "user asks you to forget something or a saved fact is wrong.", {"text": {"type": "string"}},
                          ["text"]),
    "schedule_task": Tool(_wrap(schedule_task), "Schedule work for later or on repeat, such as a daily news brief, a "
                          "weekly report or a one-time reminder. Each run starts a new chat with the prompt. "
                          "when: once (give `at` as a local date and time like 2026-11-20T09:00), hourly, daily, "
                          "weekdays, weekly (give `day`), every (give `minutes`, at least 15), or cron (give `cron`, "
                          "five fields in local time, like 30 8 * * 1-5). `time` is local "
                          "HH:MM. Write the prompt so it makes sense on its own later.",
                          {"prompt": {"type": "string"}, "when": {"type": "string", "enum": list(A.WHEN)},
                           "name": {"type": "string"}, "time": {"type": "string"}, "day": {"type": "string"},
                           "at": {"type": "string"}, "minutes": {"type": "integer"}, "cron": {"type": "string"},
                           "mode": {"type": "string", "enum": ["cowork", "code"]},
                           "only_on_change": {"type": "boolean", "description": "Only tell the user when the result "
                                              "changed from the last run."}}, ["prompt", "when"]),
    "list_scheduled_tasks": Tool(list_scheduled_tasks, "List the scheduled tasks."),
    "delete_scheduled_task": Tool(_wrap(delete_scheduled_task), "Delete a scheduled task by id or name.",
                                  {"id": {"type": "string"}}, ["id"]),
    "search_chats": Tool(_wrap(search_chats), "Search the user's earlier meshpool chats for a topic, by meaning and in "
                         "English or Arabic, and get the chats with the passage that matched. Use it when the user refers to something from a past chat.",
                         {"query": {"type": "string"}}, ["query"], words="query"),
    "run_subtasks": Tool(_wrap(run_subtasks), "Run independent parts of a big job in parallel with sub-agents. Each "
                         "part gets its own agent that can search and read the web and read files (it changes files only "
                         "when Settings allow sub-agents to edit) and returns a sourced report. Use it to research many companies or people, "
                         "compare many options, or review many documents at once. Give each part a complete, "
                         "standalone prompt. Up to 12 parts.",
                         {"tasks": {"type": "array", "items": {"type": "object", "properties": {
                             "title": {"type": "string"}, "prompt": {"type": "string"}}, "required": ["prompt"]}},
                          "max_parallel": {"type": "integer", "description": "1 to 6; at most the number set in "
                                                                          "Settings (default 4)"}},
                         ["tasks"]),
}

if __name__ == "__main__":
    serve("meshpool-assistant", TOOLS)
