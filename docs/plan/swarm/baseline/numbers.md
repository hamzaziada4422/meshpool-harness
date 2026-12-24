# Baseline at 79e6d1de

- `testkit/ask_matrix.py`: 30 of 31 asks lose a file.
- `testkit/ask_e2e.py`: 4 of 4 asks fail.
- `MH_` settings: 552 (65 shown, 487 for developers).
- Refusal lines (`grep -rn --include=*.py "Not run" app/meshpool_harness/agent`): see below.
- refusal lines in .py: 52
- Full suite at 831e3f6d (same product code as 79e6d1de), 74 minutes on a busy 4-core machine: 13,881 passed, 30 failed, 194 skipped.
  - 23 or so golden flow failures come from the swarm's own block on paid calls (it sets a proxy that is not there): `tests/golden/test_smoke.py` passes without it. Item T1 makes them pass with it.
  - The others are listed below; T1 sorts them into real and computer-only.
- Decks: 0 of 12 pass every rule the first time. Failures: P13 55, P7 36, P20 11, P14 11, P9 7, P15 7, P12 6, P24 6. The file format check is clean on all 12.

```
tests/test_ledger017_packaging.py::test_a_plain_pip_install_ships_defaults_profiles_and_fonts
tests/test_lo_orphans.py::test_sigterm_and_sighup_chain_to_the_handler_that_was_there
tests/test_lo_orphans.py::test_sigint_still_raises_keyboardinterrupt
tests/test_pty_term.py::test_ctrl_c_and_job_control_reach_the_program_in_front[sh]
tests/test_master_strict.py::test_built_deck_passes_every_check
tests/test_master_strict.py::test_sample_deck_on_a_strict_profile
tests/test_master_strict.py::test_strict_deck_with_grid_parts_benchmark_and_waterfall_passes_the_checker
```
