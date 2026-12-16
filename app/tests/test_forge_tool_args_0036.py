"""0.0.36 release gate (coffee deck): the model called slide_layouts with a deck path and no message. The forge wrapper
takes any arguments, so the call crashed with a TypeError logged as an engine failure. A call that does not fit the
tool is now the model's mistake to fix, said plainly, with no incident."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import office_mcp_server as OMS  # noqa: E402


def test_slide_layouts_without_a_message_says_what_it_takes_and_logs_nothing(monkeypatch):
    seen = []
    from meshpool_harness import incidents as IN
    monkeypatch.setattr(IN, "record", lambda *a, **k: seen.append((a, k)))
    text, failed = OMS._forge_tool("slide_layouts")(kind="all")
    assert failed is True
    assert "Bad arguments" in text and "message" in text and "measure_office_file" in text
    assert seen == []


def test_a_fitting_call_still_runs():
    text, failed = OMS._forge_tool("slide_layouts")(message="Revenue doubled in five years")
    assert failed is False and text.startswith("Layouts for:")


def test_the_mcp_call_turns_the_misfit_into_a_tool_failure_not_a_crash(monkeypatch):
    from meshpool_harness.agent.mcp_stdio import ToolFailed
    from meshpool_harness import incidents as IN
    seen = []
    monkeypatch.setattr(IN, "record", lambda *a, **k: seen.append((a, k)))
    fn, _d, props, _r = OMS.TOOLS["slide_layouts"]
    call = OMS._as_mcp(fn, props)
    try:
        call(path="deck.pptx", pages="1")
        raise AssertionError("expected a tool failure")
    except ToolFailed as e:
        assert "Ignored unknown argument(s): pages, path" in str(e) and "Bad arguments" in str(e)
    assert seen == []
