"""The slides engine resumes a stopped build from its last finished step, and the 0.0.32 audit's S4-S11 deck faults.

No model and no network: a stub client answers each kind of call (storyline, slide writer, repair) and counts them.
A "kill" is a BaseException raised from inside a call, which nothing in the build catches, as a stopped process."""
from __future__ import annotations

import json
import re
import sys
import textwrap
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

BRIEF = ("Northwind revenue was $420m in the North, $310m in the South and $220m in the East in 2025; "
         "North grew 18%.")


class Killed(BaseException):
    """The computer ending the engine: nothing in the build may catch it."""


class _Client:
    """Answers the deck's model calls like the forge tests' stub, and counts them by kind. kill(kind, n) raises Killed
    on the n-th call of that kind; down(n) makes the first n storyline calls fail as a gateway outage."""

    def __init__(self, kill: tuple[str, str] | None = None, down: int = 0):
        self.kill, self.down = kill, down
        self.calls: list[tuple[str, str, str]] = []          # (kind, model, slide node)
        self.lock = threading.Lock()

    def chat(self, *, model, messages, **kw):
        sys_, user = messages[0]["content"], messages[1]["content"]
        kind = ("story" if "engagement manager" in sys_ else "fix" if re.search("Fix this one (?:consulting )?slide", sys_)
                else "slide" if re.search("ONE (?:consulting )?slide", sys_) else "other")
        x = json.loads(user.split("This slide: ", 1)[1].split("\n\nFacts", 1)[0]) if kind == "slide" else {}
        with self.lock:
            self.calls.append((kind, model, str(x.get("node", ""))))
            if kind == "story" and self.down:
                self.down -= 1
                raise ConnectionError("502 Bad Gateway: the gateway is down")
            if self.kill and self.kill == (kind, str(x.get("node", ""))):
                raise Killed(kind)
        if model != "main":
            raise RuntimeError(f"{model} unavailable")
        if kind == "story":
            n = int(re.search(r"Exactly (\d+) slides", sys_).group(1))
            body = [{"node": f"1.{i + 1}", "section": "Where we stand", "title": f"North revenue grew 18% in part {i + 1}",
                     "archetype": "bar_takeaway", "evidence": []} for i in range(n - 1)]
            out = {"slides": [{"node": "0", "title": "Northwind growth plan", "archetype": "cover"}] + body}
        elif kind == "slide":
            out = (dict(x, subtitle="Board discussion", date="November 2026") if x["archetype"] == "cover" else
                   dict(x, subtitle="Revenue by region, $m, 2025",
                        chart={"kind": "bar", "categories": ["North", "South", "East"],
                               "series": [{"name": "Revenue", "values": [420, 310, 220]}], "unit": "$m"},
                        takeaway={"text": "North carries the growth"}, bullets=[{"text": "North grew 18% on new stores"}],
                        source={"text": "Company accounts"}))
        elif kind == "fix":
            out = json.loads(user.split("Slide:\n", 1)[1].split("\n\nFacts", 1)[0])
        else:
            out = {"edits": []}
        return {"choices": [{"message": {"content": json.dumps(out)}}]}

    def n(self, kind: str) -> int:
        return sum(1 for k, _, _ in self.calls if k == kind)


@pytest.fixture()
def deck_env(monkeypatch):
    """A quick stub build: LibreOffice is not started (the render check reports itself as not checked), nothing is
    fetched, and the model names are the stub's."""
    import engines.forge.build as B
    from engines.forge import common, validate_pptx

    def no_soffice(*a, **k):
        raise FileNotFoundError("soffice is not started in these tests")
    monkeypatch.setattr(common, "soffice_convert", no_soffice)
    monkeypatch.setattr(validate_pptx, "soffice_convert", no_soffice)
    for k, v in {"MH_LIBRARY_THUMBS": "0", "MH_FETCH_LOGOS": "0", "MH_DOSSIER": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_RESUME", raising=False)
    monkeypatch.delenv("FORGE_START_FROM", raising=False)
    monkeypatch.setattr(B, "_wait", lambda s: None)
    from engines.forge import timeline as TLN               # the guard waits out outages for every stage
    monkeypatch.setattr(TLN, "_wait", lambda s: None)
    monkeypatch.setattr(B, "MODEL", "main")
    monkeypatch.setattr(B, "STORY_MODEL", "main")
    return B


def _kept_nodes(out: Path) -> set[str]:
    from meshpool_harness import checkpoint as CP
    cp = CP.Checkpoint(out, read=True)
    return {str((cp.get(s) or {}).get("plan", ["?"])[0]) for s in cp.kept("slide:")}


def test_a_build_stopped_while_writing_slides_resumes_without_writing_them_again(tmp_path, deck_env, monkeypatch):
    """Killed while the slides were being written: the storyline and every slide that came back are kept, the resumed
    build asks only for the slide that was cut off, and the storyline's gateway outage was waited out (S4)."""
    B = deck_env
    first = _Client(kill=("slide", "1.3"), down=1)
    with pytest.raises(Killed):
        B.build(BRIEF, str(tmp_path), 4, client=first, task_id="t")
    assert first.n("story") == 2                         # the outage was retried, not the end of the build (S4)
    kept = _kept_nodes(tmp_path)
    assert kept == {"0", "1.1", "1.2"}                   # every slide whose call came back, as soon as it came back

    monkeypatch.setenv("MH_RESUME", "1")
    again = _Client()
    res = B.build(BRIEF, str(tmp_path), 4, client=again, task_id="t")
    assert again.n("story") == 0                         # the storyline is not planned again
    assert {node for k, _, node in again.calls if k == "slide"} == {"1.3"}     # only the slide that was cut off
    from pptx import Presentation
    assert len(Presentation(res["pptx"]).slides) == 4


def test_a_build_stopped_after_drawing_makes_no_writer_call_when_resumed(tmp_path, deck_env, monkeypatch):
    """Killed after the deck was drawn (in the layout repair): the resumed build starts from the drawn deck, with no
    storyline or slide-writer call, and says which step it went on from. The model is the one the first run used,
    even if the setting changed in between, and the time already spent counts against the same budget."""
    B = deck_env
    from engines.forge import relayout as RL
    real_repair, stopping = RL.repair, [True]

    def stop(*a, **k):
        if stopping[0]:
            raise Killed("layout")
        return real_repair(*a, **k)
    monkeypatch.setattr(RL, "repair", stop)
    first = _Client()
    with pytest.raises(Killed):
        B.build(BRIEF, str(tmp_path), 4, client=first, task_id="t")
    assert first.n("story") == 1 and first.n("slide") == 4
    from meshpool_harness import checkpoint as CP
    cp = CP.Checkpoint(tmp_path, read=True)
    assert "drawn" in cp.steps() and cp.spent() > 0
    spent_before = cp.spent()

    stopping[0] = False                                  # the layout step works again
    monkeypatch.setattr(B, "MODEL", "a-different-model")             # the setting changed while it was stopped
    monkeypatch.setattr(B, "STORY_MODEL", "a-different-model")
    monkeypatch.setenv("MH_RESUME", "1")
    from engines.forge import timeline as TLN
    seen = {}
    real_begin = TLN.begin

    def begin(budget_s=None, spent=0.0):
        seen["spent"] = spent
        real_begin(budget_s, spent)
    monkeypatch.setattr(TLN, "begin", begin)
    again = _Client()
    res = B.build(BRIEF, str(tmp_path), 4, client=again, task_id="t")
    assert again.n("story") == 0 and again.n("slide") == 0
    assert res["resumed"] == cp.steps()[-1] and CP.Checkpoint(tmp_path, read=True).has("layout")
    assert {m for _, m, _ in again.calls} <= {"main"}                # pinned to the first run's model
    assert seen["spent"] == pytest.approx(spent_before)              # the budget goes on, it does not start again
    from pptx import Presentation
    assert len(Presentation(res["pptx"]).slides) == 4


def test_a_fresh_build_does_not_read_an_old_journal(tmp_path, deck_env):
    """Without MH_RESUME the journal is started again: an earlier build's steps are never reused by a new request."""
    B = deck_env
    B.build(BRIEF, str(tmp_path), 3, client=_Client(), task_id="t")
    again = _Client()
    B.build(BRIEF, str(tmp_path), 3, client=again, task_id="t")
    assert again.n("story") == 1 and again.n("slide") == 3


# ---------------------------------------------------------------- S4: the storyline waits out a gateway outage

def test_an_outage_is_waited_out_and_other_errors_are_not(monkeypatch):
    import engines.forge.build as B
    from engines.forge import timeline as TLN
    waits = []
    monkeypatch.setattr(B, "_wait", waits.append)
    tries = iter([ConnectionError("connection reset"), RuntimeError("HTTP 502 Bad Gateway"), "ok"])

    def call():
        x = next(tries)
        if isinstance(x, BaseException):
            raise x
        return x
    assert B._through_outage(call, "planning the storyline") == "ok" and waits == [10, 20]
    with pytest.raises(ValueError):                      # a bad answer is not an outage: no wait, no retry
        B._through_outage(lambda: (_ for _ in ()).throw(ValueError("not JSON")), "x")
    assert not B._model_down(TLN.TimedOut("did not answer"))     # its own deadline already retried once
    with pytest.raises(ConnectionError):                 # past the deadline the outage goes up
        B._through_outage(lambda: (_ for _ in ()).throw(ConnectionError("down")), "x", until=0)


# ---------------------------------------------------------------- S5 and S11: the engine's own answers

def _small_deck(path: Path, n: int = 2) -> Path:
    from pptx import Presentation
    prs = Presentation()
    for _ in range(n):
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "North grew 18%"
    prs.save(str(path))
    return path


def test_a_crash_after_the_deck_was_drawn_hands_it_over_as_a_draft_with_the_reason(tmp_path, monkeypatch):
    import engines.forge.build as B
    from engines.forge import engine as E

    def crash(brief, out_dir, *a, **k):
        _small_deck(Path(out_dir) / "deck.pptx")
        raise KeyError("trace")
    monkeypatch.setattr(B, "build", crash)
    res = E.solve("Make a 2 slide deck on Northwind's regions", workdir=str(tmp_path), task_id="t", client=None)
    assert res["ok"] is False and len(res["artifacts"]) == 1
    draft = Path(res["artifacts"][0])
    assert draft.is_file() and "DRAFT" in draft.name and not (tmp_path / "deck.pptx").exists()
    assert "stopped on an error" in res["answer"] and "KeyError" in res["answer"] and "KeyError" in res["reason"]


def test_a_crash_before_any_deck_and_a_dropped_connection_still_go_up(tmp_path, monkeypatch):
    import engines.forge.build as B
    from engines.forge import engine as E
    monkeypatch.setattr(B, "build", lambda *a, **k: (_ for _ in ()).throw(KeyError("early")))
    with pytest.raises(KeyError):
        E.solve("Make a 2 slide deck on Northwind's regions", workdir=str(tmp_path), task_id="t", client=None)

    def dropped(brief, out_dir, *a, **k):
        _small_deck(Path(out_dir) / "deck.pptx")
        raise ConnectionError("reset")                   # the CLI runs it again / the job resumes it
    monkeypatch.setattr(B, "build", dropped)
    with pytest.raises(ConnectionError):
        E.solve("Make a 2 slide deck on Northwind's regions", workdir=str(tmp_path), task_id="t", client=None)


def test_strict_mode_without_enough_figures_asks_the_user(tmp_path, monkeypatch):
    import engines.forge.build as B
    from engines.forge import engine as E
    from engines.forge.research import NeedFacts
    monkeypatch.setattr(B, "build", lambda *a, **k: (_ for _ in ()).throw(
        NeedFacts("Only 3 sourced figures found, 40 needed")))
    res = E.solve("Make a 5 slide deck on the EV battery market", workdir=str(tmp_path), task_id="t", client=None)
    assert res["ok"] is False and res["reason"] == "needs an answer" and res["artifacts"] == []
    assert "only 3 sourced figures" in res["answer"] and res["answer"].rstrip().endswith(".")
    assert "?" in res["answer"]


_STOPPED = textwrap.dedent("""
    import json, os, sys
    from pptx import Presentation
    out = sys.argv[sys.argv.index("--out") + 1]
    {make}
    print(json.dumps({{"ok": False, "steps": [{{"engine": "slides", "ok": False, "reason": {reason!r},
                                              "answer": {answer!r}, "artifacts": []}}]}}))
""")


@pytest.fixture()
def jobs(monkeypatch):
    from meshpool_harness.agent import office_jobs as OJ
    saved = dict(OJ.JOBS)
    OJ.JOBS.clear()
    yield OJ
    OJ.JOBS.clear()
    OJ.JOBS.update(saved)


def _run_job(OJ, tmp_path, monkeypatch, script: str, name: str):
    f = tmp_path / f"{name}.py"
    f.write_text(script)
    monkeypatch.setattr(OJ, "_python_m", lambda: [sys.executable, str(f)])
    project = tmp_path / name
    project.mkdir()
    jid, _ = OJ.start("slides", "a deck on Northwind's regions", [], project, scope=f"chat-{name}")
    OJ.run(jid, timeout=60)
    return OJ.report(jid, rel_to=project)


def test_a_job_that_crashed_with_a_deck_in_its_folder_reports_a_draft_and_why(tmp_path, monkeypatch, jobs):
    script = _STOPPED.format(make='p = Presentation(); p.slides.add_slide(p.slide_layouts[5]); '
                                  'p.save(os.path.join(out, "deck.pptx"))',
                             reason="The slides engine stopped on an error: KeyError: 'trace'", answer="")
    text, failed = _run_job(jobs, tmp_path, monkeypatch, script, "Crash")
    assert ".pptx" in text and "DRAFT, NOT FINISHED" in text and "KeyError: 'trace'" in text, text
    assert "stopped on an error before it finished" in text


def test_a_job_whose_engine_asks_a_question_reports_the_question(tmp_path, monkeypatch, jobs):
    q = "Which reports should the figures come from?"
    script = _STOPPED.format(make="pass", reason="needs an answer", answer=q)
    text, failed = _run_job(jobs, tmp_path, monkeypatch, script, "Ask")
    assert not failed and "ask_user" in text and q in text, text


# ---------------------------------------------------------------- S6: the render step never stops the build

def test_any_render_fault_is_a_check_not_run(tmp_path, monkeypatch):
    from engines.forge import validate_pptx as V
    from engines.forge.render import render
    deck = tmp_path / "d.pptx"
    render([{"archetype": "title_only", "title": "North revenue grew 18% in 2025"}], str(deck))
    monkeypatch.setattr(V, "soffice_convert", lambda path, fmt, td, *a: str(Path(td) / "d.pdf"))
    monkeypatch.setattr(V, "_pdf_spans", lambda pdf: (_ for _ in ()).throw(RuntimeError("bad xref table")))
    res = V.validate(str(deck), render=True)
    got = [f for f in res["failures"] if f.get("rule") == "P1" and f.get("status") == "not_run"]
    assert got and "bad xref table" in got[0]["message"]
    assert ("how the slides look when drawn", "bad xref table") in V.unchecked_list(res["failures"])
    monkeypatch.setattr(V, "_render_check", lambda *a: (_ for _ in ()).throw(IndexError("page 9")))
    res = V.validate(str(deck), render=True)
    assert any("page 9" in f["message"] for f in res["failures"] if f.get("status") == "not_run")


# ---------------------------------------------------------------- S7: the budget does not count sleep

def test_the_build_budget_reads_a_clock_that_leaves_out_sleep_and_goes_on_after_a_resume(monkeypatch):
    from engines.forge import timeline as TLN
    src = Path(TLN.__file__).read_text()
    assert "time.monotonic()" not in src and "time.time()" not in src     # only the awake clock times the build
    now = [1000.0]
    monkeypatch.setattr(TLN, "_now", lambda: now[0])
    TLN.begin(420, spent=300)
    assert TLN.elapsed() == pytest.approx(300)          # 300 s spent before the stop count against the same 420
    now[0] += 130
    assert TLN.over_budget("a review round")
    assert callable(TLN._awake_clock())


# ---------------------------------------------------------------- S8: one try per finishing step

def test_a_failed_finishing_step_does_not_skip_the_ones_after_it(tmp_path, monkeypatch):
    import engines.forge.build as B
    from engines.forge import deck_gates as DG
    from engines.forge import engine as E

    def built(brief, out_dir, *a, **k):
        p = _small_deck(Path(out_dir) / "deck.pptx", 3)
        return {"pptx": str(p), "rules": {}, "unresolved": {}, "calls": 3, "not_checked": []}
    monkeypatch.setattr(B, "build", built)
    monkeypatch.setattr(E, "ensure_closing", lambda *a: (_ for _ in ()).throw(RuntimeError("no closing layout")))
    monkeypatch.setattr(E, "verify_deck", lambda *a: (_ for _ in ()).throw(RuntimeError("no verify")))
    gates = []
    monkeypatch.setattr(DG, "run", lambda pptx, **k: gates.append(pptx) or [])
    res = E.solve("Make a 3 slide deck on Northwind's regions", workdir=str(tmp_path), task_id="t", client=None)
    assert gates, "the deck gates ran although two earlier steps failed"
    assert res["artifacts"] and Path(res["artifacts"][0]).is_file()


# ---------------------------------------------------------------- S9: a deck open in PowerPoint

def test_a_deck_that_turns_out_locked_at_save_is_saved_beside_it(tmp_path, monkeypatch):
    import engines.forge.build as B
    from engines.forge import engine as E
    from meshpool_harness import fsio
    user = _small_deck(tmp_path / "Board.pptx", 2)
    before = user.read_bytes()
    real = fsio.atomic_write_bytes

    def locked(path, data, **k):
        if Path(path).name == "Board.pptx":
            raise PermissionError(13, "The process cannot access the file because it is being used")
        return real(path, data, **k)
    monkeypatch.setattr(fsio, "atomic_write_bytes", locked)
    work = tmp_path / "job"
    work.mkdir()

    def built(brief, out_dir, *a, **k):
        return {"pptx": str(_small_deck(Path(out_dir) / "deck.pptx", 1)), "rules": {}, "unresolved": {}, "calls": 1}
    monkeypatch.setattr(B, "build", built)
    res = E.add_to_deck("add one slide on the North", str(user), workdir=str(work), task_id="t", root=str(tmp_path))
    got = Path(res["artifacts"][0])
    assert got.name == "Board (2).pptx" and got.is_file() and res["ok"]
    assert user.read_bytes() == before                   # the open deck is untouched
    assert "Board (2).pptx" in res["answer"] and "open in another app" in res["answer"]
    assert not list(tmp_path.glob(".Board*part*"))       # no half-written file left beside it


# ---------------------------------------------------------------- S10: two inputs with one name

def test_two_inputs_with_the_same_name_are_both_staged(tmp_path, monkeypatch):
    from meshpool_harness import cli
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.fsio import staged_names
    a, b = tmp_path / "a" / "report.xlsx", tmp_path / "b" / "Report.xlsx"
    for i, f in enumerate((a, b)):
        f.parent.mkdir()
        f.write_bytes(b"file %d" % i)
    assert staged_names([a, b, a]) == ["report.xlsx", "Report (2).xlsx", "report.xlsx"]
    assert {"report.xlsx", "Report.xlsx", "Report (2).xlsx"} <= OJ._input_names([a, b])

    seen = {}

    class _Engine:
        @staticmethod
        def solve(task, *, workdir, **k):
            seen["task"], seen["files"] = task, sorted(p.name for p in Path(workdir).iterdir() if p.is_file())
            return {"ok": True, "answer": "done", "artifacts": []}
    monkeypatch.setattr(cli, "_engine", lambda name: _Engine)
    out = tmp_path / "out"
    cli._run_request("a deck from the two reports", [str(a), str(b)], str(out), engine="slides", client=object())
    assert seen["files"] == ["Report (2).xlsx", "report.xlsx"]
    assert (out / "Report (2).xlsx").read_bytes() == b"file 1" and (out / "report.xlsx").read_bytes() == b"file 0"
    assert "report.xlsx, Report (2).xlsx" in seen["task"]


def test_a_build_stopped_at_the_very_end_resumes_from_its_last_phase(tmp_path, deck_env, monkeypatch):
    """Every later phase (review, quality, trace, close-out, blockers) keeps its state: a build stopped after the last
    of them goes on from there with no model call for what was done, and ships the same deck."""
    B = deck_env
    first = _Client()
    done = B.build(BRIEF, str(tmp_path), 4, client=first, task_id="t")
    from meshpool_harness import checkpoint as CP
    steps = CP.Checkpoint(tmp_path, read=True).steps()
    assert {"research", "facts", "frame", "storyline", "slide:01", "drawn", "layout"} - set(steps) <= {"research"}
    assert steps[-1] in ("blockers", "closeout", "trace", "quality", "review:end"), steps
    assert len(list(CP.Checkpoint(tmp_path).dir.glob("state-*.pptx"))) == 1     # one copy of the deck, the newest
    monkeypatch.setenv("MH_RESUME", "1")
    again = _Client()
    res = B.build(BRIEF, str(tmp_path), 4, client=again, task_id="t")
    assert res["resumed"] == steps[-1]
    assert again.n("story") == again.n("slide") == again.n("fix") == 0
    from pptx import Presentation
    titles = lambda p: [s.shapes.title.text_frame.text if s.shapes.title else "" for s in Presentation(p).slides]  # noqa: E731
    assert titles(res["pptx"]) == titles(done["pptx"]) and res["rules"] == done["rules"]


def test_calls_inside_a_stage_that_was_stopped_are_not_paid_for_again(tmp_path, deck_env, monkeypatch):
    """Every answered model call is kept in the journal (timeline.GuardedClient): a build stopped in the middle of a
    repair round resumes without paying again for the slide fixes that had already answered in that round."""
    B = deck_env
    from engines.forge import timeline as TLN
    from engines.forge.common import load_rules as _lr
    _rules = _lr()
    _rules["repair"]["max_rounds"] = 4                # 0.0.33 default is 1; this test needs a long repair stage
    monkeypatch.setattr(B, "load_rules", lambda *a, **k: _rules)

    class StopInRepair(_Client):
        def chat(self, *, model, messages, **kw):
            if "Fix this one consulting slide" in messages[0]["content"] and self.n("fix") == 4:
                raise Killed("repair round")
            return super().chat(model=model, messages=messages, **kw)
    first = StopInRepair()
    with pytest.raises(Killed):
        B.build(BRIEF, str(tmp_path), 4, client=first, task_id="t")
    assert first.n("fix") == 4                        # four fixes answered, the fifth was cut off
    monkeypatch.setenv("MH_RESUME", "1")
    again = _Client()
    B.build(BRIEF, str(tmp_path), 4, client=again, task_id="t")
    assert again.n("story") == again.n("slide") == 0
    assert TLN.report()["spend"]["replayed"] >= 4     # the answered fixes came from the journal, not the model
