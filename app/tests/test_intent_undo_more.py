"""More ways to say "undo that" (agent/undo_tool.py), from the independent review of INTENT. No model calls."""
from meshpool_harness.agent import undo_tool
from tests.test_intent_parts import OK, _do, _turn, agent  # noqa: F401 - the fixture

U = undo_tool.NAME


def _last(a):
    return [m["content"] for m in a.messages if m["role"] == "tool"][-1]


def test_one_file_then_the_rest(agent):  # noqa: F811
    a, root = agent([_do("bash", command="echo two > plan.md; echo n > n.txt"), OK, _do(U, path="n.txt"), OK, _do(U), OK])
    _turn(a, "change both")
    _turn(a, "undo n only")
    assert not (root / "n.txt").exists() and (root / "plan.md").read_text() == "two\n"
    _turn(a, "undo the rest too")
    assert (root / "plan.md").read_text() == "one\n"


def test_two_undos_in_one_turn_go_back_two_changes(agent):  # noqa: F811
    a, root = agent([_do("bash", command="echo two > plan.md"), OK, _do("bash", command="echo three > plan.md"), OK,
                     _do(U), _do(U), OK])
    for t in ("two", "three", "undo both"):
        _turn(a, t)
    assert (root / "plan.md").read_text() == "one\n"


def test_a_deleted_file_comes_back_and_a_path_outside_is_refused(agent):  # noqa: F811
    a, root = agent([_do("bash", command="rm plan.md"), OK, _do(U), OK, _do(U, path="../x"), OK])
    _turn(a, "delete the plan")
    _turn(a, "undo that")
    assert (root / "plan.md").read_text() == "one\n"
    _turn(a, "undo x")
    assert "not in this chat's folder" in _last(a)
