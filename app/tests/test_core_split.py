"""agent/core.py is split into mixin modules with no change in behaviour (docs/plan/CORE_SPLIT.md). Each moved method is
still reachable as core.Agent.<name>, lives in its new module, and reads core's own globals at call time, so tests that
patch core.NAME still reach it. Either module can be imported first."""
import inspect
import subprocess
import sys
from pathlib import Path

from meshpool_harness.agent import agent_guards as G
from meshpool_harness.agent import core

APP = Path(__file__).resolve().parents[1]

GUARDS = ["_step_cap", "_loop_tripped", "_track_progress", "_break_loop", "_repeat_note", "_repeat_guard", "_tree_sig",
          "_write_target", "_tool_error", "_stuck_cycle", "_inspection", "_shape_run_note", "_tree_fingerprint",
          "_cycle_note", "_scratch_rewrite_note", "_refusal_escalation", "_budget_escalation", "_step_budget",
          "_failure_escalation", "_v3_notes", "_nudge_limit", "_nudge_ok", "_nudged", "_grade_info",
          "_accepted_actions", "_local_check_passed", "_small_job", "_small_code_verified", "_grade_commands",
          "_grade_usage", "_grade_gate", "grade_now", "_claims_pre", "_claims_gate", "_blocker_stop",
          "_office_verify_note"]


def test_guards_moved_and_still_on_agent():
    assert issubclass(core.Agent, G.GuardsMixin)
    for n in GUARDS:
        assert n in vars(G.GuardsMixin), n
        assert n not in vars(core.Agent), n                       # one definition, not a copy left behind
        fn = inspect.getattr_static(core.Agent, n)
        fn = getattr(fn, "__func__", fn)
        assert inspect.getsourcefile(fn).endswith("agent_guards.py"), n


def test_nudge_limit_stays_a_staticmethod():
    assert isinstance(inspect.getattr_static(core.Agent, "_nudge_limit"), staticmethod)


def test_moved_code_reads_core_globals_at_call_time(monkeypatch):
    src = inspect.getsource(G)
    assert "_c.E2E" in src and "_c.Interrupted" in src
    assert G._c is core
    monkeypatch.setattr(core, "E2E", "patched")                  # what tests patching core.E2E rely on
    assert G._c.E2E == "patched"


def test_either_module_imports_first():
    for first in ("meshpool_harness.agent.agent_guards", "meshpool_harness.agent.core"):
        r = subprocess.run([sys.executable, "-c", f"import {first}; from meshpool_harness.agent import core; "
                            "assert core.Agent._repeat_guard"], cwd=str(APP), capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
