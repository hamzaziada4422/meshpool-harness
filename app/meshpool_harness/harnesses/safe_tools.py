"""MCP tools that run without asking in every access mode: they read, or only touch Meshpool's own memory and
schedule. One list for the built-in agent (agent/core.py) and Pi (pi_rpc.py, which hands it to pi_gate.js)."""
from __future__ import annotations

SAFE_MCP = frozenset({
    "mcp__meshpool_web__web_search", "mcp__meshpool_web__web_fetch", "mcp__meshpool_web__web_research",
    "mcp__meshpool_assistant__memory_view", "mcp__meshpool_assistant__memory_save",
    "mcp__meshpool_assistant__project_note",
    # memory_forget and schedule_task ask in Supervised: one deletes, the other starts runs later on its own
    "mcp__meshpool_assistant__list_scheduled_tasks", "mcp__meshpool_assistant__search_chats",
    "mcp__meshpool_assistant__run_subtasks", "mcp__meshpool_office__read_document",
    "mcp__meshpool_office__office_job_status", "mcp__meshpool_tools__current_time",
    "mcp__meshpool_tools__calculate", "mcp__meshpool_office__check_deck",
    "mcp__meshpool_office__check_workbook", "mcp__meshpool_office__measure_office_file",
    "mcp__meshpool_office__check_document", "mcp__meshpool_office__find_icon",
    "mcp__meshpool_office__slide_layouts",
    # edit helpers that only measure or read back (recalc_values recalculates a copy in a temporary folder)
    "mcp__meshpool_office__fit_text", "mcp__meshpool_office__place_on_grid", "mcp__meshpool_office__recalc_values",
    # recalculates a copy in a temporary folder; save=true only stores the computed results in formula cells that
    # have none, as meshpool does itself at the end of every turn (xl_values.fill)
    "mcp__meshpool_office__recalc_and_read",
    # they draw in their own headless browser and only write pictures into Meshpool outputs
    "mcp__browser__ui_audit", "mcp__browser__ui_smoke", "mcp__browser__view_output",
})
