"""A build's progress lines and checks reach the chat that started it (0.0.32, Costco deck).

The office server is one process for every chat; the app begins each chat's turn in its own process. The office
server and its engine processes had no run of their own, so checks.current() fell through to the pointer file: the
chat that began a turn last. A Costco deck's "Deck: still building" lines showed in the chat the user had moved to.
"""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from meshpool_harness import checks as K  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    for k in ("MH_CHECK_RUN", "MH_CHECK_CHAT"):
        monkeypatch.delenv(k, raising=False)
    yield tmp_path
    for k in ("MH_CHECK_RUN", "MH_CHECK_CHAT"):
        os.environ.pop(k, None)


def _app_begins(*runs):
    """The app process begins these turns (the last one owns the pointer); this process is then the office server,
    which never began any of them."""
    for r in runs:
        K.begin(r)
    K._ACTIVE.clear()
    K._RUN.set("")
    os.environ.pop("MH_CHECK_RUN", None)


def _stages(run):
    return [r["label"] for r in K._rows(run) if r.get("kind") == "stage"]


def test_a_build_of_one_chat_writes_to_that_chat_not_to_the_chat_that_began_last():
    _app_begins("costco:100", "other:200")              # the user moved to another chat after starting the deck
    with K.bind_chat("costco"):
        K.stage("Deck: still building, 1:10")
        K.passed("deck_rules", "design rules", 5)
    assert _stages("costco:100") == ["Deck: still building, 1:10"]
    assert _stages("other:200") == []
    assert not K._rows("other:200")


def test_unbound_work_keeps_the_pointer_as_before():
    _app_begins("costco:100", "other:200")
    K.stage("x")
    assert _stages("other:200") == ["x"]


def test_a_chat_with_no_turn_records_nowhere_rather_than_into_another_chat():
    _app_begins("other:200")
    with K.bind_chat("costco"):
        assert K.stage("Deck: starting") is False
    assert _stages("other:200") == []


def test_a_chat_whose_id_starts_like_another_does_not_take_its_turn():
    _app_begins("ab_cd:300")
    assert K.run_for("ab") == ""
    assert K.run_for("ab_cd") == "ab_cd_300"


def test_the_engine_process_follows_its_chat_into_a_turn_that_begins_while_it_runs(home):
    _app_begins("costco:100", "other:200")
    env = dict(os.environ, **K.env_for("costco"), PYTHONPATH=str(ROOT))
    assert env["MH_CHECK_CHAT"] == "costco"
    _app_begins("costco:150", "other:250")              # the user writes again in the Costco chat, then elsewhere
    code = textwrap.dedent("""
        from meshpool_harness import checks as K
        K.stage("Deck: writing the slides")
    """)
    subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=60)
    assert _stages("costco:150") == ["Deck: writing the slides"]
    assert _stages("other:250") == [] and _stages("costco:100") == []


def test_office_jobs_bind_the_jobs_own_chat(monkeypatch):
    from meshpool_harness.agent import office_jobs as OJ
    _app_begins("costco:100", "other:200")
    assert OJ.check_chat({"scope": "pid123"}) == "" and OJ.check_chat({"scope": "costco"}) == "costco"
    seen = {}
    monkeypatch.setattr(OJ, "_run", lambda jid, **k: (K.stage("Workbook: step 4"), seen.setdefault("run", K.current())))
    monkeypatch.setitem(OJ.JOBS, "j1", {"scope": "costco", "engine": "slides", "started": 0})
    OJ.run("j1")
    assert seen["run"] == "costco_100" and _stages("costco:100") == ["Workbook: step 4"]
    K.stage("Deck: rendering")                         # recorded for the job's chat, read back for it
    with K.bind_chat("costco"):
        K.stage("Deck: checking the slides")
    import time
    OJ.JOBS["j1"]["started"] = time.time()
    msg = OJ.still_running("j1")                       # 0.0.37: the stage is recorded, never narrated in the chat
    assert "Still working" in msg and "Deck: checking the slides" not in msg


def test_slides_tools_refuse_a_workbook_as_the_deck():
    """0.0.29: add_slides got "Model (2).xlsx" as the deck and the engine died merging spreadsheet parts as slides."""
    from meshpool_harness.agent import office_mcp_server as S
    for fn in (S.add_slides, S.revise_slides):
        txt, err = fn("Model (2).xlsx", "add a summary slide")
        assert err and "not a PowerPoint deck" in txt and 'files=["Model (2).xlsx"]' in txt
    assert S._not_a_deck("Board.pptx", "add_slides") == ""


def test_a_pdf_that_is_not_a_pdf_is_explained_not_retried(tmp_path):
    """0.0.30 Mac: read_financials met "PDFium: Data format error" and could only pass the library's words on."""
    pdfium = pytest.importorskip("pypdfium2")
    from meshpool_harness.core.toolerr import describe
    f = tmp_path / "statements.pdf"
    f.write_text("<html>a saved web page</html>")
    with pytest.raises(Exception) as e:
        pdfium.PdfDocument(str(f))
    txt = describe(e.value, "read_financials", "Could not read the statements in statements.pdf: ")
    assert "damaged or is not really a PDF" in txt and "do not try the same file again" in txt
