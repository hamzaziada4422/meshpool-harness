"""Golden flow: "build me a DCF" ends in a workbook that opens, recalculates with no errors and shows its sources,
whatever the model does on the way: write in one piece, get cut off at the output limit, promise and stop, meet a
provider error or lose the network."""
from tests.golden import fixtures as F
from tests.golden import verify as V
from tests.golden.harness import errors, run_flow, send_again, transcript
from tests.golden.replay import Drop, HttpError, Say, office, run, write_file

ASK = "Build a five-year sales and profit forecast workbook for Edita Food Industries. Research the inputs yourself and cite each one."
FILE = "Edita_forecast.xlsx"


def _check(out, name=FILE):
    f = out.proj / name
    assert f.exists(), f"no workbook was written; the chat ended {out.state}:\n{transcript(out)}"
    assert V.xlsx(f) == []


def _build_steps():
    return [write_file("part1.py", F.model_part_1()), write_file("build.py", F.model_part_2()),
            run("python3 build.py"), office("check_workbook", {"path": FILE}),
            Say(f"Built {FILE}: net profit FY2030 is in Summary!B3; every input has its source.")]


def test_the_model_writes_the_workbook_in_one_go(proj, model):
    r = model(*_build_steps())
    out = run_flow(proj, r, ASK)
    assert out.state == "idle"
    _check(out)


def test_the_run_leaves_a_trace_that_names_every_step_and_the_file(proj, model):
    """Hamza, 8 Dec 2026: nobody could see why a run went wrong. Every run's trace holds the input, each model call,
    each tool call and the files it left with their hashes, and zips into one bundle to attach to a report."""
    import json
    import zipfile

    from meshpool_harness.core import runtrace as RT
    r = model(*_build_steps())
    out = run_flow(proj, r, ASK)
    rows = out.trace()
    assert rows[0]["ev"] == "run" and "Edita" in rows[0]["input"]["text"] and rows[0]["model"]
    assert sum(x["ev"] == "llm" for x in rows) >= 4 and all(x["ok"] for x in rows if x["ev"] == "llm")
    tools = [x["name"] for x in rows if x["ev"] == "tool"]
    assert any(t.endswith("check_workbook") for t in tools) and any(x["ev"] == "verdict" for x in rows)
    assert FILE in [f["path"] for f in rows[-1]["files"]] and all(f["sha256"] for f in rows[-1]["files"])
    z = RT.bundle(out.s.agent.dir, out.proj.parent / "report.zip")
    with zipfile.ZipFile(z) as zf:
        assert json.loads(zf.read("manifest.json"))["steps"]["tool"] == len(tools)


def test_a_write_cut_off_at_the_output_limit_is_split_and_the_workbook_still_arrives(proj, model):
    """Edita, 8 Dec 2026: the one-shot write hit the 8192-token cap. The cut-off call must not run, the model must be told
    to split it, and the chat must end with the file."""
    r = model(write_file("part1.py", F.model_part_1()), write_file("build.py", F.model_part_2(), truncate_at=900),
              write_file("build.py", F.model_part_2()), run("python3 build.py"),
              office("check_workbook", {"path": FILE}), Say(f"Built {FILE}."))
    out = run_flow(proj, r, ASK)
    assert "cut off" in out.sent_to_model().lower(), out.sent_to_model()[-1500:]
    _check(out)


def test_a_promise_without_a_call_is_not_the_end(proj, model):
    """Edita: "Writing the model now" and then nothing. A turn that promises work and calls no tool is sent back."""
    r = model(Say("Now I have the inputs. Writing the model now."), *_build_steps())
    out = run_flow(proj, r, ASK)
    _check(out)


def test_a_provider_500_is_retried_and_the_work_finishes_unattended(proj, model):
    r = model(HttpError(500), *_build_steps())
    out = run_flow(proj, r, ASK)
    assert not errors(out), errors(out)
    _check(out)


def test_a_connection_that_drops_mid_reply_is_retried_and_the_work_finishes_unattended(proj, model):
    r = model(Drop(after_bytes=260), *_build_steps())
    out = run_flow(proj, r, ASK)
    assert not errors(out), errors(out)
    _check(out)


def test_an_outage_is_waited_out_and_the_work_carries_on_where_it_stopped(proj, model):
    """The network is down for the first three requests (the health checks included), then back: no restart, no
    message needed from the user, the file arrives."""
    r = model(*_build_steps(), outage=3)
    out = run_flow(proj, r, ASK)
    assert not errors(out), errors(out)
    _check(out)


def test_a_rate_limit_is_waited_out_not_surfaced(proj, model):
    r = model(HttpError(429, '{"error":{"message":"rate limited","type":"rate_limit"}}'), *_build_steps())
    out = run_flow(proj, r, ASK)
    assert not errors(out)
    _check(out)
