# Splitting agent/core.py (P3)

`app/meshpool_harness/agent/core.py` is 9,855 lines (618 KB) at main 7ff85e5: 148 top-level functions and classes (2,503 lines) and one `Agent` class of 216 methods (lines 3664 to 9855). Every agent change lands in it, so parallel branches conflict and reviews are hard. This is the map for splitting it with no change in behaviour.

## Rules

- One extract per pull request, in the order below. No feature or fix in the same pull request.
- PR 55 merged on 6 Dec 2026 (it added about 220 lines to core.py and a new `agent/stuck.py`). Start once the client-ready integration is merged too. Rebase on main before each merge.
- Behaviour stays the same: the full suite passes before and after, and no test file changes except new import-path checks.
- `core.Agent` stays the class everyone imports. Methods move into mixin classes in new modules, and `Agent` inherits them: `class Agent(GuardsMixin, ExecMixin, ..., )`. Callers, `isinstance` checks and `monkeypatch.setattr(core.Agent, "_chat", ...)` (24 tests), `_post` (15) and `_guarded_tool` (3) keep working, because a class attribute set on `Agent` wins over a mixin's.
- Top-level helpers that move are re-exported from core (`from .agent_guards import _x  # noqa: F401`), so `core._x` still resolves.
- Module globals that tests patch on `core` stay in core, and moved code reads them through the core module (`from meshpool_harness.agent import core as _core; _core.SESSIONS`), never by importing the value. The patched ones (counted from tests/): `SESSIONS` (113), `_urlopen` (7), `_probe_once` (2), `_recalc_formulas` (1), `E2E` (1), `Agent` (1).
- A new module never imports `core` at import time (core imports it); use a function-level import where a moved method needs a core global.

## Extract order and what moves

Line numbers are at 7ff85e5 and will move after PR 55; find methods by name.

### 1. Verify-before-done, stuck and nudge budget: `agent/agent_guards.py` (`GuardsMixin`)

The checks that run around a step and at the end of a turn and decide whether the turn may finish.

- Loop and stuck detection: `_step_cap`, `_loop_tripped`, `_track_progress`, `_break_loop`, `_repeat_note`, `_repeat_guard` (147 lines), `_tree_sig`, `_write_target`, `_tool_error`, `_stuck_cycle`, `_inspection`, `_shape_run_note`, `_tree_fingerprint`, `_cycle_note`, `_scratch_rewrite_note`.
- Escalations and budgets: `_refusal_escalation`, `_budget_escalation`, `_step_budget`, `_failure_escalation`, `_v3_notes`.
- Finish gates: `_grade_info`, `_accepted_actions`, `_local_check_passed`, `_small_job`, `_small_code_verified`, `_grade_commands`, `_grade_usage`, `_grade_gate`, `grade_now`, `_final_gate_line`, `_claims_pre`, `_claims_gate`, `_blocker_stop`, `_office_verify_note`.
- PR 55 adds verify-finish and nudge-budget code here and a separate `stuck.py`; the extract takes whatever PR 55 left in core under these names.
- About 1,100 lines. Tests to run first: test_stuck, test_verify_finish, test_nudge_budget, test_auto_mode_ci, test_goal_mode, test_grader*.

### 2. Commands, exec sessions and CI: `agent/agent_exec.py` (`ExecMixin`)

- `_ci_root`, `_ci_gate`, `_ci_note`, `_ci_after`, `_irreversible`, `_sandboxed`, `_say_no_sandbox`, `_wait`, `_live_output`, plus PR 55's background exec-session handling.
- About 250 lines today, more after PR 55. Tests: test_exec_sessions, test_auto_mode_ci, test_codex171, test_sandbox*.

### 3. Context window and compaction hooks: `agent/agent_context.py` (`ContextMixin`)

- `_check_stop`, `_maybe_compact`, `compact_now`, `_ctx_window`, `_fit_body`, `_prompt_cut`, `_shrink_big_images`, `_size_with`, `_keeps_reasoning`. (`compaction.py` already holds the summarizer; this moves the Agent-side policy next to it.)
- About 200 lines. Tests: test_compaction*, test_fix_context_windows, test_history_repair.

### 4. Tool dispatch: `agent/agent_tools.py` (`ToolsMixin`)

- Schema and offer: `tool_schemas`, `_tool_schemas`, `_run_code_schema`, `_web_tools`, `_cap_offered`, `_net_off`, `_online_names`, `_tool_names`, `_with_goal_ask`, `_tool_names_base`, `_dropped`, `_dropped_route`, the capability helpers (`_cap_*`, `_get_capability`, `_save_tool`, `_saved_tool_result`).
- Running: `_guarded_tool`, `_guarded_tool_inner`, `_run_tool` (305 lines), `_diff`, `_diff_text`, `_same_bytes`, `_power_file`, `_office`, `_search`, `_fetch`, `_engine_env`, `_deck_brief`.
- Permission (`_permit`, 270 lines, and its 25 helpers from `_work_without_asking` to `_skill_blocked`) is its own module, `agent/agent_permit.py`, in the same step or right after it: it is the security boundary and deserves a reviewable file of its own.
- About 1,600 lines with permission. Tests: test_permission_rules, test_auto_mode_ci, test_codex171, test_office*, test_mcp*.

### 5. Turn lifecycle and events: `agent/agent_turn.py` (`TurnMixin`)

- `send` (145 lines), `_turn` (741 lines), `_auto_route`, `_begin_turn_state`, `_refuse_wrapped_calls`, `steer`, `has_steers`, `resume_steers`, `_take_inbox`, `take_back`, `_begin_usage`, `_end_usage`, `_absorb_usage`, `_turn_said`, `_turn_tools`, `_user_texts`, the reply clean-ups (`_without_false_sourcing`, `_without_trailing_promise`, `_without_trailing_offer`), `receipt`.
- Last, because it calls into every other group. Do not split `_turn` itself in this step; moving it whole keeps the diff a pure move that `git diff --color-moved` shows as unchanged.

### What stays in core.py

`Agent.__init__`, the route and style switches (`_style`, `_lean`, `_c171`, `_codex`, `office_c171_for` ...), `system_prompt`, the model-call path (`_body`, `_chat`, `_chat_call` 385 lines, `_post` 159 lines, `_aux_complete`, endpoint recovery `_probe` to `_post_slotted`), `save`/`resume`/`fork_id`, and the module globals tests patch. That is about 3,000 lines. The model-call path is a possible sixth extract (`agent_wire.py`) once 1 to 5 have landed and settled.

## How to check each extract is a pure move

1. `git diff --color-moved=dimmed-zebra --color-moved-ws=allow-indentation-change main -- app/meshpool_harness/agent/` shows only moved blocks plus the new class lines, imports and re-exports.
2. A test added in the same pull request: every moved name is still reachable as `core.Agent.<name>` (and `core.<name>` for top-level helpers), and `inspect.getsourcefile` puts it in the new module.
3. Targeted tests listed above, then the full suite (`MH_ALLOW_SYSTEM_SOFFICE=1 python -m pytest -q -p no:cacheprovider tests` from app/).
4. `python -m compileall -q app/meshpool_harness` and an import of `meshpool_harness.agent.core` under Python 3.10 (test_py310_compat.py).

## Why mixins and not free functions

Nearly every method reads and writes `self` state (messages, usage, route, flags set in `__init__` and `_begin_turn_state`). Turning them into free functions would change every call site and every test that patches a method on `Agent`. Mixins move the code without changing a single call.
