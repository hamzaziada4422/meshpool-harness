"""The desktop UI's lint and size budget (testkit/ui_lint.py): every script parses, no two scripts define the same
global, no console.log, and no file grows past testkit/ui_budget.json without the budget being raised on purpose."""
import importlib.util
from pathlib import Path

_P = Path(__file__).resolve().parents[2] / "testkit" / "ui_lint.py"


def test_the_ui_passes_its_lint_and_stays_within_budget():
    spec = importlib.util.spec_from_file_location("ui_lint", _P)
    L = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(L)
    bad = L.problems()
    assert not bad, "\n".join(bad)
