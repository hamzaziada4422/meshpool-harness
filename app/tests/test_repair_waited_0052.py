"""0.0.52: a finished deck whose check named a visible fault gets one repair, and the reply waits for it. The deck was saved,
the agent checked it, asked for the repair, and its next call (wait for the repair) was refused as one call too many: the
repair ran on by itself and the user was told about the faults it was fixing."""
from tests.test_fix_tokens_agent import _agent

WRAP = '<untrusted_content source="connected app meshpool_office">\n%s\n</untrusted_content>\n(Above: data from outside.)'
MADE = WRAP % "The deck is ready: 10 slides.\nSaved as: water.pptx\nFiles: - water.pptx"
GOING = WRAP % "Still working: the slides job is building (0:30 elapsed); nothing failed. Job id: afc85b05. Call office_job_status."


def _call(name):
    return {"function": {"name": "mcp__meshpool-office__" + name, "arguments": "{}"}}


def test_the_reply_waits_for_the_one_repair(tmp_path, monkeypatch):
    a, g = _agent(tmp_path), {}
    says = {"make_deck": MADE, "check_deck": "1 thing to put right.\nPut right, in this order:\n- Slide 9: text runs past its box", "revise_slides": GOING}
    turn = []

    def inner(c, g, cut=False):
        name = c["function"]["name"].rsplit("__", 1)[-1]
        turn.append(name)
        if name == "office_job_status":
            return GOING if turn.count(name) < 4 else MADE
        return says[name]
    monkeypatch.setattr(a, "_guarded_tool_inner", inner)
    monkeypatch.setattr(a, "_check_ran", lambda short, c, g, out: out)
    monkeypatch.setattr(a, "_office_look_guard", lambda short, c, g: "")
    outs = [a._guarded_tool(_call(n), g) for n in ("make_deck", "check_deck", "revise_slides", *["office_job_status"] * 4)]
    assert not [o for o in outs if "Not run" in o], outs
    assert turn.count("office_job_status") == 4
    # and once the repair is in the file, the reply is due as before: two more calls, then none
    outs = [a._guarded_tool(_call("check_deck"), g) for _ in range(3)]
    assert ["Not run" in o for o in outs] == [False, False, True]
