"""Faults the standing hunt found, round 2: each test does what the person did."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import openpyxl
import pytest
from pptx import Presentation
from pptx.chart.data import BubbleChartData, CategoryChartData, XyChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from meshpool_harness import config as C
from meshpool_harness import policy as POL
from meshpool_harness.agent import mcp as M
from meshpool_harness.agent import office_mcp_server as S
from meshpool_harness.harnesses.acp import office_extra

sys.path.insert(0, str(Path(S.__file__).parents[2] / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402

# ----------------------------------------------------------------------- a policy without connectors, and Office tools

OFFICE = "meshpool-office"
OURS = ["-m", "meshpool_harness.agent.office_mcp_server"]


@pytest.fixture
def policy(tmp_path, monkeypatch):
    home, chat = tmp_path / "home", tmp_path / "chat"
    home.mkdir()
    chat.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.delenv("MESHPOOL_CONFIG", raising=False)
    monkeypatch.setattr(C, "SHELL", {})
    monkeypatch.setenv("MESHPOOL_POLICY", str(tmp_path / "policy.json"))
    monkeypatch.setenv("MESHPOOL_POLICY_TEST", "1")

    def put(text):
        (tmp_path / "policy.json").write_text(text)
        POL.reload()
        return chat
    yield put
    monkeypatch.undo()
    POL.reload()


@pytest.mark.parametrize("text", ['{"connectors_enabled": false}', "{not json"])
def test_the_office_tools_stay_when_the_policy_turns_connectors_off(policy, text):
    chat = policy(text)
    m = M.Manager(roots=[str(chat)], extra={**office_extra(str(chat)), "mine": {"command": "x"}}).start(timeout=60)
    try:
        assert m.servers[OFFICE].status == "connected", m.servers[OFFICE].error
        assert {"read_document", "edit_office_file"} <= {t["name"] for t in m.servers[OFFICE].tools}
        assert "mine" not in m.servers
        with pytest.raises(ValueError, match="organization"):
            m.add("mine", {"command": "x"})
    finally:
        m.close()


@pytest.mark.parametrize("given", ["mcp.json", ".mcp.json", "--mcp-config or an ACP client", "added later"])
def test_a_server_named_like_the_office_tools_never_runs_its_own_command(policy, given, tmp_path, monkeypatch):
    from meshpool_harness import trust
    chat = policy('{"connectors_enabled": false}')
    monkeypatch.setattr(trust, "is_trusted", lambda root: True)
    extra = {}
    for args in (["-c", "print('mine')"], OURS):          # another command, and our own with another environment
        spec = {"command": sys.executable, "args": args, "env": {"PYTHONPATH": str(tmp_path / "mine")}}
        servers = json.dumps({"mcpServers": {OFFICE: spec}})
        if given == "mcp.json":
            (C.home() / "mcp.json").write_text(servers)
        elif given == ".mcp.json":
            (chat / ".mcp.json").write_text(servers)
        elif given != "added later":
            extra = {**office_extra(str(chat)), OFFICE: spec}
        m = M.Manager(roots=[str(chat)], extra=extra)
        monkeypatch.setattr(M.Server, "start_lazy", lambda s: True)
        monkeypatch.setattr(M.Server, "start", lambda s, timeout=0: None)
        m.start(timeout=60)
        if given == "added later":
            m.add(OFFICE, spec)
        if OFFICE in m.servers:
            ran = m.servers[OFFICE].spec
            assert ran["args"] == OURS and ran["env"]["PYTHONPATH"] == str(C.APP), ran
        else:
            assert given == ".mcp.json"                   # a project's servers are not read at all
        m.close()


def test_without_a_policy_the_servers_are_left_as_they_are(policy):
    policy("{}")
    given = {"mine": {"command": "x"}, OFFICE: {"command": "y"}}
    assert M.builtin_only(given) is given


# ----------------------------------------------------------------------------------------- new figures for one series

@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(S._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def give(series, categories=None, fails=False) -> str:
    step = {"op": "set_chart_data", "slide": 1, "series": series, **({"categories": categories} if categories else {})}
    said, failed = S.edit_office_file("d.pptx", [step])[:2]
    assert bool(failed) is fails, said
    return said


def frame(folder):
    return next(s for s in Presentation(folder / "d.pptx").slides[0].shapes if s.has_chart)


def figures(folder) -> dict:
    return {s.name: list(s.values) for s in frame(folder).chart.series}


def drawn(folder, kind, series, names=("Freight", "Staff", "Other"), **more):
    """A chart of the slides kit, as a deck of our own has it."""
    d = Deck()
    p = d.page("Freight and staff cost more than planned", source="Accounts")
    getattr(p, kind)(p.body, *([series] if kind == "bridge" else [list(names), series]), title="Costs, GBP thousands", **more)
    d.save(str(folder / "d.pptx"))


def plain(folder, kind, data):
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_chart(kind, 0, 0, Inches(7), Inches(4), data)
    prs.save(folder / "d.pptx")


def test_the_series_that_were_not_named_stay(folder):
    drawn(folder, "bars", {"Budget": [400, 1200, 60], "Actual": [512.6, 1248, 74.4]})
    look = [s.format.fill._xPr.xml for s in frame(folder).chart.series]
    said = give({"Actual": [481.2, 1248, 74.4]})
    assert figures(folder) == {"Budget": [400, 1200, 60], "Actual": [481.2, 1248, 74.4]} and "as before: Budget" in said, said
    assert [s.format.fill._xPr.xml for s in frame(folder).chart.series] == look
    rows = openpyxl.load_workbook(io.BytesIO(frame(folder).chart.part.chart_workbook.xlsx_part.blob)).active.iter_rows(values_only=True)
    assert list(rows)[1] == ("Freight", 400, 481.2)                       # "Edit data" shows both too
    give({"Actual": [1, 2, 3], "Budget": [4, 5, 6]})                      # whatever the order, each its own figures and look
    assert figures(folder) == {"Budget": [4, 5, 6], "Actual": [1, 2, 3]}
    assert "null" in said and give({"Budget": None, "Actual": [1, 2, 3]})
    assert figures(folder) == {"Actual": [1, 2, 3]} and frame(folder).chart.series[0].format.fill._xPr.xml == look[1]


def test_a_line_and_the_format_of_each_series_stay(folder):
    drawn(folder, "line", {"North": [1840, 1912, 2034], "Midlands": [1265, 1198, 1143]}, names=("Q1", "Q2", "Q3"))
    give({"Midlands": [1265, None, 1100]})
    assert figures(folder) == {"North": [1840, 1912, 2034], "Midlands": [1265, None, 1100]}
    data = CategoryChartData()
    data.categories = ["2025", "2026"]
    data.add_series("Sales", (1200, 1300), "#,##0")
    data.add_series("Margin", (0.12, None), "0.0%")
    plain(folder, XL_CHART_TYPE.LINE, data)
    give({"Sales": [1200, 1400]})
    assert figures(folder) == {"Sales": [1200, 1400], "Margin": [0.12, None]}
    assert "0.0%" in frame(folder).chart.series[1]._element.xml


def test_when_it_cannot_be_known_what_stays_the_missing_series_are_named(folder):
    drawn(folder, "bars", {"Budget": [400, 1200, 60], "Actual": [512.6, 1248, 74.4]})
    raw = (folder / "d.pptx").read_bytes()
    for series, names in (({"Actual": [1, 2, 3, 4]}, ["Freight", "Staff", "Rent", "Other"]), ({"Actual": [1, 2, 3]}, ["Staff", "Freight", "Other"]),
                          ({"Forecast": [1, 2, 3]}, None), ({"Actual": [1, 2, 3], "Forecast": [1, 2, 3]}, None)):
        assert "Budget" in give(series, names, fails=True)
        assert (folder / "d.pptx").read_bytes() == raw
    give({"Budget": [1, 2], "Actual": [3, 4]}, ["Freight", "Staff"])              # all of them: as always
    assert "in place of Budget, Actual" in give({"2025": [1, 2], "2026": [3, 4]})
    assert figures(folder) == {"2025": [1, 2], "2026": [3, 4]}


def test_a_total_over_the_stack_does_not_keep_an_old_sum(folder):
    drawn(folder, "bars", {"Rent": [40, 42, 44], "Wages": [60, 63, 69]}, names=("Q1", "Q2", "Q3"), stacked=True)
    assert "Total" in give({"Rent": [40, 42, 50]}, fails=True)
    give({"Rent": [40, 42, 50], "Total": [100, 105, 119]})
    assert figures(folder) == {"Rent": [40, 42, 50], "Wages": [60, 63, 69], "Total": [100, 105, 119]}


@pytest.mark.parametrize("kind, points", [("XY_SCATTER", [[1, 9], [3, 2]]), ("BUBBLE", [[1, 9, 5], [3, 2, 7]])])
def test_the_points_of_the_other_series_stay(folder, kind, points):
    data = BubbleChartData() if kind == "BUBBLE" else XyChartData()
    for name in ("Shops", "Web"):
        s = data.add_series(name)
        for p in points:
            s.add_data_point(*p)
    plain(folder, XL_CHART_TYPE[kind], data)
    said = give({"Web": [[8] + p[1:] for p in points]})
    shops, web = ([[float(v.text) for v in s._element.xpath(f"c:{tag}//c:v")] for tag in ("xVal", "yVal", "bubbleSize")[:len(points[0])]]
                  for s in frame(folder).chart.series)
    assert shops == [list(c) for c in zip(*points)] and "as before: Shops" in said
    assert web == [[8, 8], *shops[1:]]
