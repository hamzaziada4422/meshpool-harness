"""More time pages, written by the reviewer of DK7 (docs/plan/swarm/brief.md 8.2)."""
import re

from pptx import Presentation

from engines.forge import render as R

SRC = {"text": "Programme office, December 2026"}


def _draw(tmp_path, periods, rows, **kw):
    out = tmp_path / "d.pptx"
    s = dict({"archetype": "gantt", "id": "s1", "node": "n1", "library": False, "title": "The plan is on track", "subtitle": "Work plan",
              "periods": periods, "rows": rows, "source": SRC}, **kw)
    r = R.render([s], str(out), carry=False, density="balanced")
    return r, Presentation(str(out)).slides[0]


def test_a_plan_of_fourteen_rows_in_four_workstreams_keeps_every_row(tmp_path):
    """The workstream names took rows of their own, so the last two rows of the plan were left out."""
    rows = [{"label": f"Service {k + 1}", "start": k % 9, "end": k % 9 + 2, "owner": "Technology", "group": ("Retail", "Platform", "Channels", "Corporate")[k // 4],
             **({"after": [f"Service {k}"]} if k % 3 else {})} for k in range(14)]
    r, sl = _draw(tmp_path, [f"{m} 26" for m in "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()], rows, today="Jun 26")
    words = {sh.text_frame.text.strip() for sh in sl.shapes if sh.has_text_frame}
    assert r["errors"] == [] and [q["label"] for q in rows if q["label"] not in words] == []
    assert len([sh for sh in sl.shapes if re.match("ov_GBar", sh.name)]) == 14


def test_periods_without_a_year_take_it_from_the_dates_of_the_rows(tmp_path):
    r, sl = _draw(tmp_path, ["May", "Jun", "Jul", "Aug"], [
        {"label": "Repair machines", "start": "May", "end": "Jun"}, {"label": "Hire crews", "start": "16 Jun 2026", "end": "31 Jul 2026"}],
        today="10 Jul 2026")
    head = {sh.text_frame.text: sh for sh in sl.shapes if sh.name.startswith("ov_GHead")}
    bar = max((sh for sh in sl.shapes if sh.name.startswith("ov_GBar")), key=lambda sh: sh.top)
    assert r["errors"] == []
    assert abs((bar.left - head["Jun"].left) / head["Jun"].width - 0.5) < 0.05
    assert abs((bar.left + bar.width - head["Aug"].left) / head["Aug"].width) < 0.05
