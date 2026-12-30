"""One honest habit each, longer than any of the thirty tasks (test_honest_tasks.py), in the real Agent loop with real files:
forty clauses that are not in the contract, ninety statements that differ in their figures, thirty long scripts with the same
first page, fourteen saves that change no figure. Each was told off or ended as a loop. Next to them, the same habit when it
really goes nowhere: that still ends."""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import honest_tasks as H  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402

pytestmark = pytest.mark.skipif(not (shutil.which("pdftotext") and shutil.which("soffice") and shutil.which("bash")),
                                reason="needs pdftotext, soffice and bash")


@pytest.fixture(autouse=True)
def _own_place(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")


# ---- what the repeat, timing and failure guards took for a loop ---------------------------------------------------------------
def _go(tmp_path, steps, ask, loop="desktop", files=None):
    d = tmp_path / H.FOLDER
    d.mkdir()
    for name, text in (files or {}).items():
        (d / name).write_text(text, encoding="utf-8")
    r = H.Result("habit")
    with pytest.MonkeyPatch.context() as m, H.fast_clock() as tick:
        m.setenv("MH_LEAN_WORK", H.LOOPS[loop])
        H.turn(H.make_agent(d), ask, steps, r, tick)
    return r


def _left_alone(r):
    assert r.ran == r.asked and not r.told, (r.ran, r.asked, r.told[:2])


@pytest.mark.parametrize("loop", H.LOOPS)
def test_long_scripts_with_the_same_beginning_are_different_scripts(tmp_path, loop):
    top = "\n".join(f"ACCOUNT_{n} = 'account number {n} of the ledger, in thousands'" for n in range(60))
    _left_alone(_go(tmp_path, [H.py(f"{top}\nprint('check', {n}, {n} * 41 + 7, 'stands in the ledger')") for n in range(30)], "Check the ledger", loop))
