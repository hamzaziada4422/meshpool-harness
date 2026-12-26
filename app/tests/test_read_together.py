"""The files of one job read together, once, by a model that did not make them (office_finish.Gate._read, engines/review/
together.read). Invented companies."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.review import together as T  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.core import models as MD  # noqa: E402

ASK = "Write a credit memo and a one-slide deck on the loan to Kestrel Ports, with the model behind it. Should we lend?"


def _memo(p: Path, lines=("Kestrel Ports: term loan", "We recommend to lend the $80m.", "Cover is 1.31x in the base case.")):
    from docx import Document
    d = Document()
    for x in lines:
        d.add_paragraph(x)
    d.save(str(p))


def _deck(p: Path, title="Decline the loan to Kestrel Ports"):
    from pptx import Presentation
    d = Presentation()
    s = d.slides.add_slide(d.slide_layouts[5])
    s.shapes.title.text = title
    d.save(str(p))


def _model(p: Path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Scenarios"
    for r in (["Case", "Cover"], ["Base case", 1.31], ["Volumes fall 30%", 0.74]):
        ws.append(r)
    wb.save(str(p))


def _problem(**kw):
    return {"kind": "decision", "file": "Slides.pptx", "quote": "Decline the loan to Kestrel Ports", "against": "We recommend to lend the $80m",
            "against_file": "Memo.docx", "fix": "Say that we lend the $80m.", **kw}


@pytest.fixture
def job(tmp_path):
    _memo(tmp_path / "Memo.docx")
    _deck(tmp_path / "Slides.pptx")
    _model(tmp_path / "Model.xlsx")
    return tmp_path


def _read(job, *problems, **kw):
    seen = []

    def ask(system, user):
        seen.append(user)
        return json.dumps({"problems": list(problems)})
    got = T.read(ask, [job / n for n in ("Memo.docx", "Slides.pptx", "Model.xlsx")], ASK, job, **kw)
    return got, seen


# ---------------------------------------------------------------- what the reader says, and what code lets through
def test_one_call_holds_every_file_and_the_job_sheet(job):
    sheet = {"files": [{"what": "credit memo", "limit": 2, "unit": "page"}], "assumed": [{"what": "volume growth", "value": "4%"}],
             "decisions": [{"question": "Lend the $80m to Kestrel Ports?", "answer": "lend"}], "dropped": [{"what": "old thing"}]}
    _, seen = _read(job, sheet=sheet)
    assert len(seen) == 1
    for x in ("We recommend to lend", "Decline the loan", "Volumes fall 30%", "volume growth", "Lend the $80m to Kestrel Ports?"):
        assert x in seen[0]
    assert "old thing" not in seen[0]


def test_an_objection_has_the_shape_every_check_returns(job):
    got, _ = _read(job, _problem())
    (f,), = got.values()
    assert f["rule"] == "together:decision" and f["file"] == "Slides.pptx" and f["scope"] == "content"
    assert f["said"] == "Decline the loan to Kestrel Ports" and "lend the $80m" in f["should"] and f["why"] and f["message"]


@pytest.mark.parametrize("bad", [
    {"quote": "Decline the bridge loan to Kestrel Ports"},                                           # words that are not there
    {"against": "We recommend to buy the port"},
    {"kind": "assumed", "quote": "Volumes grow 9% a year"},
    {"kind": "alone", "quote": ""},
    {"kind": "worst", "quote": "", "against": "a case the model does not have"},
    {"kind": "unanswered", "quote": "", "against": "Compare the price with five peers"},                # nobody asked for that
    {"kind": "style"},
    {"file": "Other.docx"},
])
def test_code_drops_an_objection_whose_words_are_not_there(job, bad):
    assert _read(job, _problem(**bad))[0] == {}


def test_a_left_out_worst_case_and_an_unanswered_task_quote_what_shows_them(job):
    got, _ = _read(job, _problem(kind="worst", file="Memo.docx", quote="We recommend to lend the $80m", against="Volumes fall 30%", against_file="Model.xlsx"),
                   _problem(kind="unanswered", file="Memo.docx", quote="", against="Should we lend?", against_file="the request"))
    assert [f["rule"] for f in got[job / "Memo.docx"]] == ["together:worst", "together:unanswered"]


def test_an_answer_that_cannot_be_read_is_no_reading(job):
    assert T.read(lambda s, u: "sorry", [job / "Memo.docx", job / "Slides.pptx"], ASK, job) is None
    assert _read(job)[0] == {}                                      # read, and nothing wrong


# ---------------------------------------------------------------- a page's words against its own chart, table or summary
def _charted(p: Path, line="Leverage rose every year", values=(4.2, 3.8, 2.6), fmt='0.0"x"'):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    d = Presentation()
    s = d.slides.add_slide(d.slide_layouts[5])
    s.shapes.title.text = line
    c = CategoryChartData(number_format=fmt)
    c.categories = ["2023", "2024", "2025"]
    c.add_series("Net debt / EBITDA", values)
    plot = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(6), Inches(4), c).chart.plots[0]
    plot.has_data_labels = True
    plot.data_labels.number_format, plot.data_labels.number_format_is_linked = fmt, False
    d.save(str(p))


def _said(**kw):
    return {"kind": "chart", "file": "Slides.pptx", "quote": "Leverage rose every year", "values": ["4.2", "2.6"], "fix": "Say that leverage fell from 4.2x to 2.6x.", **kw}


def test_the_reader_gets_each_slides_chart_as_a_table_beside_its_words(job):
    _charted(job / "Slides.pptx")
    _, (seen,) = _read(job)
    page = seen[seen.index("Leverage rose every year"):seen.index("Leverage rose every year") + 220]
    assert "Net debt / EBITDA | 4.2 | 3.8 | 2.6" in page and "2023 | 2024 | 2025" in page and "x" in page.split("Net debt")[0]


def test_percent_that_excel_keeps_as_a_part_of_one_is_shown_as_percent(job):
    _charted(job / "Slides.pptx", "Margin", (0.312, 0.3, 0.28), "0.0%")
    _, (seen,) = _read(job)
    assert "31.2 | 30 | 28" in seen and "0.312" not in seen


def test_a_chart_in_a_memo_is_read_too(job):
    from docx import Document
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import parse_xml
    from pptx import Presentation
    _charted(job / "x.pptx")
    blob = next(x for x in Presentation(str(job / "x.pptx")).slides[0].shapes if x.has_chart).chart.part.blob
    os.remove(job / "x.pptx")
    d = Document()
    d.add_paragraph("Leverage by year")
    rid = d.part.relate_to(Part(PackURI("/word/charts/chart1.xml"), "application/vnd.openxmlformats-officedocument.drawingml.chart+xml", blob, d.part.package),
                           "http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart")
    d.add_paragraph()._p.append(parse_xml('<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:drawing><c:chart xmlns:c="http://schemas.openxmlformats.org/'
                                          f'drawingml/2006/chart" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="{rid}"/></w:drawing></w:r>'))
    d.save(str(job / "Memo.docx"))
    _, (seen,) = _read(job)
    assert "Net debt / EBITDA | 4.2 | 3.8 | 2.6" in seen and "Leverage by year" in seen.split("Net debt / EBITDA")[0]


@pytest.mark.parametrize("kw,kept", [
    ({}, True), ({"values": ["4,2", "2,6x"]}, True), ({"quote": "Leverage fell every year"}, False), ({"values": ["4.2", "9.9"]}, False),
    ({"values": []}, False), ({"quote": ""}, False), ({"values": "4.2"}, False)])
def test_a_line_against_its_chart_quotes_the_line_and_values_that_are_there(job, kw, kept):
    _charted(job / "Slides.pptx")
    got, _ = _read(job, _said(**kw))
    assert bool(got) is kept
    if kept:
        (f,), = got.values()
        assert f["rule"] == "together:chart" and f["where"] == "slide 1" and "2.6" in f["message"]


def test_words_about_an_earlier_draft_need_only_their_quote(job):
    _charted(job / "Slides.pptx", "Corrected after the last review: leverage falls")
    p = {"kind": "making", "file": "Slides.pptx", "quote": "Corrected after the last review", "fix": "Take it out."}
    assert _read(job, p)[0] and not _read(job, dict(p, quote="Updated from version 1"))[0]


def test_a_point_is_closed_when_its_words_or_its_values_have_gone(job):
    _charted(job / "Slides.pptx")
    (f,), = _read(job, _said())[0].values()
    paths = [job / n for n in ("Memo.docx", "Slides.pptx", "Model.xlsx")]
    assert T.still(paths, {job / "Slides.pptx": [f]}) == {job / "Slides.pptx": [f]}
    _charted(job / "Slides.pptx", values=(2.1, 2.4, 3.0))
    assert T.still(paths, {job / "Slides.pptx": [f]}) == {}
    _charted(job / "Slides.pptx", "Leverage fell every year")
    assert T.still(paths, {job / "Slides.pptx": [f]}) == {}


# ---------------------------------------------------------------- the gate
@pytest.fixture
def gate(job, monkeypatch):
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "1")
    monkeypatch.setenv("MESHPOOL_HOME", str(job / "home"))
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)

    class G:
        calls: list = []
        problems: list = [_problem()]
        wait = 0.0
        fail = False
        second = "m-second"

        def new(self, **kw):
            g = OF.Gate(job, 0, job / "s", render=False, request=ASK, words=ASK, writer="m-main", **kw)
            g.checked = True                                    # the free checks had their round: these tests are on the reader
            return g
    G.calls = []
    me = G()

    class Client:
        def chat(self, *, model, messages, **kw):
            me.calls.append((model, messages[-1]["content"]))
            time.sleep(me.wait)
            if me.fail:
                raise RuntimeError("503")
            return {"choices": [{"message": {"content": json.dumps({"problems": me.problems})}}]}
    from engines.sheets import scanned as SN
    monkeypatch.setattr(SN, "_review_client", lambda: Client())
    monkeypatch.setattr(MD, "second_reader", lambda writer="": me.second if writer == "m-main" else "")
    return me


def _qa(job):
    return json.loads((job / "s" / "qa.json").read_text(encoding="utf-8"))["office_gate"]


@pytest.mark.parametrize("read", [True, False])                  # an outside agent's turn, and meshpool's own with the look on
def test_two_files_are_read_together_once_by_the_other_model(gate, job, read):
    g = gate.new(read=read)
    msg = g.step()
    assert [m for m, _ in gate.calls] == ["m-second"]
    assert "Memo.docx" in gate.calls[0][1] and "Slides.pptx" in gate.calls[0][1] and "Model.xlsx" in gate.calls[0][1]
    assert "Slides.pptx" in msg and "Decline the loan to Kestrel Ports" in msg
    _deck(job / "Slides.pptx", "Lend the $80m to Kestrel Ports")
    assert g.step() == "" and g.done and len(gate.calls) == 1      # one reading, one repair round
    assert _qa(job)["reader"]["read"] is True and _qa(job)["reader"]["model"] == "m-second"


def test_one_allowed_model_reads_nothing_and_the_person_is_told(gate, job, monkeypatch):
    from meshpool_harness import checks as CK
    said = []
    monkeypatch.setattr(CK, "not_checked", lambda *a, **k: said.append(a))
    gate.second = ""
    g = gate.new()
    assert g.step() == "" and g.done and gate.calls == []
    assert _qa(job)["reader"]["read"] is False
    assert [a[1:3] for a in said if a[0] == "job_reader"] == [("these files read together by a second model", "no second model is set up or allowed")]


@pytest.mark.parametrize("mended", [True, False])
def test_what_stays_open_after_the_one_repair_is_told_in_plain_words(gate, job, mended):
    g = gate.new()
    assert g.step()
    if mended:
        _deck(job / "Slides.pptx", "Lend the $80m to Kestrel Ports")
    assert g.step() == "" and len(gate.calls) == 1
    assert ("Decline the loan to Kestrel Ports" in g.note) is not mended
    assert _qa(job)["reader"]["open"] == (0 if mended else 1)


@pytest.mark.parametrize("how", ["slow", "broken"])
def test_a_slow_or_broken_reader_never_holds_the_turn_or_counts_as_a_reading(gate, job, monkeypatch, how):
    monkeypatch.setattr(OF, "JOB_READ_WAIT_S", 0.3)
    gate.wait, gate.fail = (1.2, False) if how == "slow" else (0.0, True)
    g = gate.new()
    t = time.monotonic()
    assert g.step() == "" and time.monotonic() - t < 5
    assert _qa(job)["reader"]["read"] is False
    time.sleep(1.2 if how == "slow" else 0)
    assert not g.remarks and not [x for f in g.report["files"] for x in f["fails"] if x["rule"].startswith("together")]


def test_stop_ends_the_wait(gate, monkeypatch):
    monkeypatch.setattr(OF, "JOB_READ_WAIT_S", 30)
    gate.wait = 2.0
    t = time.monotonic()
    assert gate.new(stop=lambda: True).step() == "" and time.monotonic() - t < 1.5


def test_a_small_change_is_not_read(gate, job):
    g = OF.Gate(job, 0, job / "s", render=False, request="Change 8% to 9% in the memo", words="Change 8% to 9% in the memo",
                before={"Memo.docx", "Slides.pptx", "Model.xlsx"}, writer="m-main")
    g.checked = True
    assert g.step() == "" and gate.calls == []


def _only(job, *names):
    for n in ("Memo.docx", "Slides.pptx", "Model.xlsx"):
        if n not in names:
            os.remove(job / n)


def _book(p: Path, rows: int):
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(["Line", 2025, 2026])
    for i in range(rows):
        wb.active.append([f"Cost centre {chr(65 + i)}", 10 + i, 12 + i])
    wb.save(str(p))


def _turn(gate, job, request, **kw):
    """A turn whose file is new: what stood in the folder before is a day old."""
    g = OF.Gate(job, time.time() - 60, job / "s", render=False, request=request, words=request, writer="m-main", **kw)
    g.checked = True
    return g


# a request that names no stakes, no page count and no check: what the file says decides, not the words of the request
@pytest.mark.parametrize("name, make, request_", [
    ("Slides.pptx", lambda p: _charted(p), "Make a slide on leverage"),
    ("Slides.pptx", lambda p: _charted(p, "\u6760\u6746\u9010\u5e74\u4e0a\u5347"), "\u505a\u4e00\u9875\u5e7b\u706f\u7247"),
    ("Memo.docx", lambda p: _memo(p, ("Leverage at Kestrel", "Net debt fell from 4.2x EBITDA in 2023 to 2.6x.", "Cover rose from 1.1x to 1.31x in two years.")), "Write a memo on leverage"),
    ("Model.xlsx", lambda p: _book(p, 20), "Build a model of the cost centres"),
])
@pytest.mark.parametrize("engine", [False, True])
def test_a_finished_file_on_its_own_gets_the_same_one_reading(gate, job, monkeypatch, name, make, request_, engine):
    _only(job, name)
    make(job / name)
    monkeypatch.setattr(OF, "_engine_built", lambda *a: engine)
    gate.problems = []
    g = _turn(gate, job, request_, read=False)
    assert g.step() == "" and g.done
    assert [m for m, _ in gate.calls] == ["m-second"] and name in gate.calls[0][1]
    assert _qa(job)["reader"]["read"] is True and _qa(job)["reader"]["files"] == [name]


def test_two_files_are_read_for_what_they_say_too(gate, job):
    _only(job, "Memo.docx", "Slides.pptx")
    _charted(job / "Slides.pptx")
    gate.problems = []
    _turn(gate, job, "Make a page and a slide on leverage", read=False).step()
    assert len(gate.calls) == 1 and "Memo.docx" in gate.calls[0][1]


def test_a_false_chart_title_of_a_deck_on_its_own_comes_back(gate, job):
    _only(job, "Slides.pptx")
    _charted(job / "Slides.pptx")
    gate.problems = [_said()]
    msg = _turn(gate, job, "Make a slide on leverage", read=False).step()
    assert "Leverage rose every year" in msg and "all the files" not in msg


@pytest.mark.parametrize("name, make", [
    ("Model.xlsx", lambda p: _book(p, 4)),
    ("Memo.docx", lambda p: _memo(p, ("Dear Ms Aziz,", "Thank you for the visit last week.", "Kind regards"))),
])
def test_a_small_table_or_a_note_without_figures_costs_no_call(gate, job, name, make):
    _only(job, name)
    make(job / name)
    assert _turn(gate, job, "Put this in a file", read=False).step() == "" and gate.calls == []


@pytest.mark.parametrize("old, new", [("Slides.pptx", "Slides.docx"), ("costs.csv", "Costs.xlsx")])
def test_a_file_that_was_only_converted_costs_no_call(gate, job, old, new):
    _only(job)
    line = "Net debt fell from 4.2x EBITDA in 2023 to 2.6x in 2025."
    if old == "Slides.pptx":
        _deck(job / old, line)
        _memo(job / new, (line, line))
    else:
        (job / old).write_text("Line,2025,2026\n" + "".join(f"Cost centre {chr(65 + i)},{10 + i},{12 + i}\n" for i in range(20)))
        _book(job / new, 20)
    os.utime(job / old, (time.time() - 90000,) * 2)
    assert _turn(gate, job, "Give me this in the other format", read=False).step() == "" and gate.calls == []


def test_who_asked_for_no_check_gets_none(gate, job):
    _only(job, "Slides.pptx")
    _charted(job / "Slides.pptx")
    assert _turn(gate, job, "Make a slide on leverage, no review please", read=False).step() == "" and gate.calls == []


def test_one_file_that_nobody_could_read_is_told_as_one_file(gate, job, monkeypatch):
    from meshpool_harness import checks as CK
    said = []
    monkeypatch.setattr(CK, "not_checked", lambda *a, **k: said.append(a))
    _only(job, "Slides.pptx")
    _charted(job / "Slides.pptx")
    gate.fail = True
    assert _turn(gate, job, "Make a slide on leverage", read=False).step() == ""
    assert [a[1] for a in said if a[0] == "job_reader"] == ["this file read by a second model"]


def test_a_file_that_is_written_again_is_read_and_a_small_change_to_it_is_not(gate, job):
    _only(job, "Memo.docx")
    gate.problems = []
    _turn(gate, job, "Change 1.31x to 1.35x in the memo", read=False, before={"Memo.docx"}).step()
    assert gate.calls == []
    _turn(gate, job, "Rewrite the credit memo for the investment committee", read=False, before={"Memo.docx"}).step()
    assert len(gate.calls) == 1


def test_with_one_allowed_model_one_file_keeps_the_makers_own_look(gate, job):
    _only(job, "Memo.docx")
    gate.second = ""
    g = gate.new(read=False)
    assert g.step() == "" and gate.calls == [] and g.reader is None          # the look has it, and names no second reader


def test_the_look_does_not_read_again_what_was_read_together(gate, job):
    from types import SimpleNamespace

    from meshpool_harness.agent import look as L
    a = SimpleNamespace(root=str(job), _tidy_before=None, _asked_text=ASK, messages=[{"role": "user", "content": ASK}])
    g = {"office_gate": gate.new(read=False)}
    assert L._read_for(a, g, str(job / "Memo.docx")).needed
    g["office_gate"].step()
    assert not L._read_for(a, g, str(job / "Memo.docx")).needed


# ---------------------------------------------------------------- what the person is told
def test_the_makers_own_look_at_finance_work_claims_no_reader():
    from meshpool_harness.agent import lookreview as LR
    ok = {"persona": "a member of the investment committee", "problems": [], "pass": True, "also": ""}
    st = {"persona": "a member of the investment committee", "evals": [ok], "last": {}}
    assert "investment committee" in LR.summary_line("doc", st)
    assert LR.summary_line("doc", dict(st, own_look=True)) == "Checked: found nothing to fix."


# ---------------------------------------------------------------- the whole way, through meshpool's own agent
@pytest.fixture
def account(monkeypatch, tmp_path):
    """A model service on this computer whose list the test chooses, and what was asked of it."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from meshpool_harness.core import context as CTX
    box = {"models": ["m-main"], "read": [], "also": {"file": "Memo.docx", "kind": "making", "quote": "Cover is 1.31x in the base case", "against": ""}}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, o):
            b = json.dumps(o).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self._json({"object": "list", "data": [{"id": m, "object": "model"} for m in box["models"]]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if "files of one piece of work together" in str(body["messages"][0]["content"]):
                box["read"].append(body["model"])
            self._json({"choices": [{"message": {"role": "assistant", "content": json.dumps({"problems": [_problem(), _problem(**box["also"])]})}, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 10}})
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("MESHPOOL_BASE_URL", f"http://127.0.0.1:{s.server_port}/v1")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_MODEL", "m-main")
    for k, v in (("MH_OFFICE_FINISH_GATE", "1"), ("MH_OFFICE_GATE_RENDER", "0"), ("MH_LOOK_REVIEW", "1"), ("MH_LOOK_REVIEWER", "1"), ("MH_LEAN_WORK", "0"),
                 ("MH_CLAIMS", "0")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    CTX.forget()
    yield box
    s.shutdown()
    CTX.forget()


@pytest.mark.parametrize("files", [2, 1])
@pytest.mark.parametrize("second", [True, False])
def test_the_agents_own_turn_gets_the_reading_when_the_account_has_a_second_model(account, tmp_path, monkeypatch, second, files):
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    account["models"] += ["claude-sonnet-5.5"] if second else []
    proj = tmp_path / "proj"
    proj.mkdir()
    a = core.Agent(str(proj), mode="auto")
    asked = []

    def fake(base, key, body, stream):
        asked.append(json.dumps(body["messages"][-1]))
        if len(asked) == 1:
            _memo(proj / "Memo.docx")
            if files == 2:
                _deck(proj / "Slides.pptx")
        return {"choices": [{"message": {"role": "assistant", "content": "Lend. The memo and the slides are saved."}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.emit = lambda e: None
    a.send(ASK)
    qa = json.loads((a.dir / "qa.json").read_text(encoding="utf-8"))["office_gate"]
    assert account["read"] == (["claude-sonnet-5.5"] if second else [])
    assert (qa["reader"]["read"] if files == 2 or second else "reader" in qa) is second
    assert any("These points came up" in x for x in asked) is second
