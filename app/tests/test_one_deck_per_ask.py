"""Live run (Dec 2026): "One slide that shows TAM, SAM and SOM for EV charging in Europe" took 18.6 minutes and left 8
decks. The engine researched POOL CORP for 6 minutes (the brief said "a large pool"), shipped a shape past the slide's
edge, the end-of-turn checks sent the agent back to hand-edit the engine's deck, and every fix became a new file."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytestmark = pytest.mark.fast


def _deck(path, x=0, w=1000000):
    from pptx import Presentation
    from pptx.util import Emu
    prs = Presentation()
    prs.slide_width, prs.slide_height = 12192000, 6858000
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    tb = sl.shapes.add_textbox(Emu(x), Emu(100000), Emu(w), Emu(400000))
    tb.text_frame.text = "TAM"
    prs.save(str(path))
    return path


def test_the_engine_ships_no_shape_past_the_slide_edge(tmp_path):
    from engines.forge.build import keep_inside
    from pptx import Presentation
    p = _deck(tmp_path / "d.pptx", x=11500000, w=1200000)
    assert keep_inside(str(p))
    sh = Presentation(str(p)).slides[0].shapes[0]
    assert sh.left + sh.width <= 12192000 and sh.left >= 0
    assert keep_inside(str(p)) == []                       # nothing left to move


def test_the_off_slide_check_leaves_an_engine_deck_alone(tmp_path, monkeypatch):
    from meshpool_harness.agent import core, office_jobs as OJ
    p = _deck(tmp_path / "d.pptx", x=11500000, w=1200000)
    monkeypatch.setattr(core, "_recent_office", lambda root, since, ext: [p])
    assert "past the edge" in core._off_slide_miss(tmp_path, 0, "")
    monkeypatch.setattr(OJ, "engine_built_since", lambda f, scope, since, engine="slides": True)
    assert core._off_slide_miss(tmp_path, 0, "chat1") == ""


def test_labelled_estimates_and_engine_figures_are_not_sent_back():
    from meshpool_harness import web as W
    led = {"ts": 10, "sources": [{"passage": "Europe had 632,423 public charging points in 2023.", "title": "ACEA"}]}
    reply = ("I made a one-slide overview. The €6.7bn TAM, €2.3bn SAM and €23m SOM are clearly marked as "
             "illustrative assumptions rather than published market figures. Europe had 632,423 public points.")
    assert "NOT found" not in W.verify_numbers(reply, "", [led], labelled_ok=True)
    assert "NOT found" in W.verify_numbers(reply, "", [led])           # the plain check still lists them
    said = "The market is worth €6.7bn and growing 14% a year."
    assert "NOT found" in W.verify_numbers(said, "", [led], labelled_ok=True)      # unlabelled: still sent back
    assert "NOT found" not in W.verify_numbers(said, "", [led], extra_ok="TAM €6.7bn; growth 14% a year")


def test_a_fix_to_a_deck_this_chat_made_stays_in_the_same_file(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S, office_jobs as OJ
    deck = _deck(tmp_path / "europe_ev.pptx")
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setattr(S, "_readable", lambda p: True)
    monkeypatch.setattr(S, "_resolve", lambda v, find=True: Path(v) if Path(v).is_absolute() else tmp_path / v)
    monkeypatch.setattr(S._CALL, "chat", "chat1", raising=False)
    monkeypatch.setattr(OJ, "engine_made", lambda f, scope, limit=200: str(f) == str(deck.resolve()))
    from engines.office_kits import tools as KT

    def fake_fill(path, spec, output=None):
        output = KT._out_path(path, output, "filled")
        Path(output).write_bytes(Path(path).read_bytes())
        return f"saved {output}", False
    monkeypatch.setitem(KT.TOOLS, "deck_fill", (fake_fill,) + tuple(KT.TOOLS["deck_fill"][1:]))
    call = S._kit_tool("deck_fill")
    for out in (None, str(deck)):
        text, failed = call(path=str(deck), spec="{}", **({"output": out} if out else {}))
        assert not failed and "in place" in text
    assert sorted(f.name for f in tmp_path.iterdir()) == ["europe_ev.pptx"]
    other = _deck(tmp_path / "users_template.pptx")             # the user's own file: never written over
    text, failed = call(path=str(other), spec="{}")
    assert not failed and "in place" not in text and (tmp_path / "users_template_filled.pptx").exists()


def test_failed_fill_leaves_the_deck_as_it_was(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    deck = _deck(tmp_path / "d.pptx")
    before = deck.read_bytes()
    text, failed = S._in_place(lambda **kw: ("bad spec", True), {"path": str(deck), "spec": "{}"})
    assert failed and deck.read_bytes() == before and [f.name for f in tmp_path.iterdir()] == ["d.pptx"]


def test_dcf_answers_with_a_bare_yes_do_not_crash_the_build():
    """Seen live: the model answered accept=true; clean_answers did list(True) and the DCF build crashed."""
    from engines.valuation import answers as AN
    for v in (True, False, 1, {"a": 1}, [1, 2]):
        out, bad = AN.clean_answers({"accept": v})
        assert "accept" not in out or out["accept"] == []
    out, bad = AN.clean_answers({"accept": True})
    assert any(i["key"] == "accept" for i in bad)
    assert AN.clean_answers({"accept": "ronic"})[0]["accept"] == ["ronic"]
    assert AN.clean_answers({"accept": ["ronic"]})[0]["accept"] == ["ronic"]


def test_an_office_tool_called_without_a_required_argument_is_a_fixable_mistake_not_a_crash(monkeypatch):
    """Seen live: edit_office_file() with no path raised TypeError inside the server and was logged as a crash."""
    import pytest
    from meshpool_harness.agent import office_mcp_server as S
    from meshpool_harness.agent.mcp_stdio import ToolFailed

    def tool(path, ops=None):
        return "ok", False
    call = S._as_mcp(tool, {"path": {}, "ops": {}})
    with pytest.raises(ToolFailed) as e:
        call(ops=[])
    assert "path" in str(e.value) and "Bad arguments" in str(e.value)
    assert call(path="x") == "ok"


def test_research_stops_at_its_time_budget_instead_of_waiting_for_slow_pages(tmp_path):
    """A one-slide dossier ran 275 s against a 120 s budget: the budget was only checked before each question, and
    every search and page read after it was waited for. The corpus now returns at its deadline."""
    import time
    from engines.research.library import Corpus

    def slow_search(q, *a):
        time.sleep(0.3)
        return [{"url": f"https://example.org/{abs(hash(q)) % 999}/{i}", "title": "t"} for i in range(3)]

    def slow_fetch(url):
        time.sleep(30)
        return {"title": "t", "text": "x", "url": url}
    c = Corpus(str(tmp_path), search_fn=slow_search, fetch_fn=slow_fetch)
    c.deadline = time.time() + 2.0
    t0 = time.time()
    c.search_and_read(["a b", "c d"], max_new=3, workers=3)
    assert time.time() - t0 < 5
    assert any("time budget" in f["why"] for f in c.failures), c.failures   # it did reach the slow pages
    t1 = time.time()
    assert c.search_and_read(["e f"]) == [] and time.time() - t1 < 0.5      # past the deadline: nothing is waited for


def test_bad_tool_arguments_reach_the_model_and_leave_no_incident(monkeypatch, tmp_path):
    """Autodesk real-model run (0.0.32): edit_office_file() with no path was answered "Bad arguments", but the TypeError
    behind it was logged as an unrecovered tool incident, which failed the run. The model's mistake is not a fault."""
    import io
    import json
    import sys
    from meshpool_harness.agent import office_mcp_server as S
    from meshpool_harness.agent.mcp_stdio import Tool, serve

    log = tmp_path / "incidents.jsonl"
    monkeypatch.setenv("MH_INCIDENTS", str(log))

    def tool(path, ops=None):
        return "ok", False
    call = S._as_mcp(tool, {"path": {}, "ops": {}})
    req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "edit_office_file", "arguments": {"ops": []}}}
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(req) + "\n"))
    monkeypatch.setattr(sys, "stdout", out)
    try:
        serve("bad-args-test", {"edit_office_file": Tool(call, "x", {"path": {}, "ops": {}})})
    except SystemExit:
        pass
    reply = next(json.loads(x) for x in out.getvalue().splitlines() if x.strip().startswith("{") and '"id": 1' in x)
    assert reply["result"]["isError"] and "Bad arguments" in reply["result"]["content"][0]["text"]
    assert not log.exists() or not log.read_text().strip()


def test_a_template_profile_is_a_working_file_kept_out_of_the_user_s_folder(tmp_path, monkeypatch):
    """0.0.36 client run: deck_profile left "CI Capital Introduction_profile.json" beside the user's deck."""
    from meshpool_harness.agent import office_mcp_server as S
    deck = _deck(tmp_path / "CI Capital Introduction.pptx")
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setattr(S, "_readable", lambda p: True)
    monkeypatch.setattr(S, "_resolve", lambda v, find=True: Path(v) if Path(v).is_absolute() else tmp_path / v)
    from engines.office_kits import tools as KT
    seen = {}

    def fake_profile(path, output=None):
        seen["out"] = output
        Path(output).write_text("{}")
        return f"Profile written to {output}", False
    monkeypatch.setitem(KT.TOOLS, "deck_profile", (fake_profile,) + tuple(KT.TOOLS["deck_profile"][1:]))
    text, failed = S._kit_tool("deck_profile")(path=str(deck))
    assert not failed
    assert Path(seen["out"]).parent == tmp_path / ".meshpool" / "kits"
    assert sorted(f.name for f in tmp_path.iterdir() if not f.name.startswith(".")) == ["CI Capital Introduction.pptx"]
