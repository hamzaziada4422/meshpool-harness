"""A new deck is written by the model itself, in one script, with the page parts of defaults/skills/slides, and it looks at
its own pages (owner, 26 Dec 2026: "copy as much as we can from" Claude Cowork and ChatGPT Work). Until then this file
said that every such script is refused and the slides engine builds the deck."""
import inspect
import re
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

from meshpool_harness import chat_text as CHAT
from meshpool_harness.agent import toolset as TS

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import Deck, Page  # noqa: E402

ASK = "Make me a 6 slide board deck on the third quarter from these accounts"


def _tools(ask, monkeypatch, look):
    monkeypatch.setattr(CHAT, "company_look", lambda: look)

    class Chat:
        messages, root = [], "."
    TS.start(Chat, ask)
    return Chat._tools_for


def test_the_model_gets_the_page_parts_and_eyes_not_the_engine(monkeypatch):
    note = CHAT.file_note(["presentation"], ASK)
    assert "from deck import Deck" in note and "view_output" in note and "make_deck" not in note
    want = _tools(ASK, monkeypatch, False)
    assert "view_output" in want and "make_deck" not in want


def test_a_company_look_from_settings_is_still_drawn_by_the_engine(monkeypatch):
    assert "make_deck" in _tools(ASK, monkeypatch, True)
    note = CHAT.file_note(["presentation"], ASK)
    assert "make_deck" in note and "from deck import Deck" not in note


def test_every_call_in_the_note_works_as_written(tmp_path):
    """What the note shows the model is run as it stands, so the two cannot drift apart."""
    note = CHAT.file_note(["presentation"], ASK)
    lines = [x for x in note.splitlines() if x.startswith(("import os", "d = Deck", "f = ", "d.cover", "The usual page", "p.", "p.bridge"))]
    code = "\n".join(lines[:-1]).replace("The usual page is one exhibit over p.body. Else ", "")
    code = code.replace('"Price cost"), ..)', '"Price cost"), ("The lease ends", "No penalty is due"))')         # one reason is no list of reasons
    code = code.replace('"Budget": [..]', '"Budget": [3, 4]').replace('"Actual": [..]', '"Actual": [2, 5]').replace(', ".."', ', "Costs"')
    code = re.sub(r", \.\.([)\]}])", r"\1", code).replace("; p.picture(b, file, about=\"\")", "")
    head = "title, under, names, series, rows = 'T', 'U', ['2023', '2024'], {'Cash': [1, 2]}, [['Item', 'EUR'], ['Rent', '4.0']]\n"
    import openpyxl
    wb = openpyxl.Workbook()                                  # the note takes figures from cells of the person's workbook
    wb.active.title = "Q2"
    wb.active["C9"], wb.active["C12"] = 8900000, 0.183
    wb.active["C12"].number_format = "0.0%"
    wb.save(tmp_path / "pl.xlsx")
    temp = tmp_path / "temp"                                  # save() leaves its figures in the temp folder: not in the app's own
    shutil.copytree(APP / "defaults" / "skills" / "slides", temp, ignore=shutil.ignore_patterns("__pycache__", "meshpool-figures"))
    r = subprocess.run([sys.executable, "-c", head + code + "\nd.save('x.pptx')"], cwd=tmp_path, capture_output=True, text=True,
                       env={**{k: v for k, v in os.environ.items() if k != "PYTHONPATH"}, "TMPDIR": str(temp)})
    assert r.returncode == 0, r.stderr                         # from any folder: "No module named 'deck'" cost the credit case a turn
    assert len(Presentation(tmp_path / "x.pptx").slides) == 3 and "d.figures()" not in r.stdout, r.stdout
    said = {k: next(x for x in lines if k in x) for k in ("d.figures(", "p.numbers(")}
    first = said["p.numbers("].split("; ")[0]
    assert all(x in said["d.figures("] for x in re.findall(r"\d+\.\d", first)), said      # the example keeps its own rule
    named = re.findall(r"\{(\w+)\}", first)
    assert named and all(f'"{x}": ' in said["d.figures("] for x in named), said
    words = " ".join(sh.text_frame.text for sl in Presentation(tmp_path / "x.pptx").slides for sh in sl.shapes if sh.has_text_frame).replace("\u00a0", " ")
    assert "EUR 8.9m" in words and "{" not in words, words


def test_the_script_runs_through_the_chats_own_shell(tmp_path):
    """The guard keeps the app's folder shut, so the page parts lie beside the script, in the chat's throwaway folder."""
    from meshpool_harness.agent import check_guard as CG
    from meshpool_harness.core.tools import Workspace
    cmd = ("cat > \"$TMPDIR/build.py\" <<'EOF'\nfrom deck import Deck\nd = Deck()\np = d.page('Sales held')\n"
           "p.text(p.body, 'North grew')\nd.save('Sales.pptx')\nEOF\npython3 \"$TMPDIR/build.py\"")
    assert CG.refuse("shell", {"command": ["bash", "-lc", cmd]}, "work", tmp_path) == ""
    out = str(Workspace(tmp_path, tmp_path / "run").bash(cmd))
    assert (tmp_path / "Sales.pptx").is_file(), out


def test_the_files_sent_with_a_message_are_not_files_it_asks_for():
    from meshpool_harness import capabilities as CAP
    sent = "\n\nAttached files (in the chat): /a/Consensus.xlsx, /a/Terms note.docx, /a/Report p88.pdf"
    assert CAP.needs("I need 5 slides for Monday's board" + sent) == ["presentation"]
    assert CAP.needs("I need 5 slides and the Excel table behind them" + sent) == ["presentation", "spreadsheet"]


def test_text_stays_readable_and_what_does_not_fit_is_said(tmp_path):
    d = Deck()
    p = d.page("Costs rose")
    a, b = p.body.cols(1, 1)
    p.bullets(a.rows(1, 6)[0], *["A long point about the costs of the northern plant that goes on and on"] * 14)
    p.text(b, "Short")
    said = " ".join(w for _, w in d.save(tmp_path / "x.pptx"))
    assert "more than fits: shorten the text 'A long point" in said, said       # the page is laid out as one (0.0.55): it says what to cut, by how much
    sizes = {r.font.size.pt for s in d.prs.slides for sh in s.shapes if sh.name == "Text" for q in sh.text_frame.paragraphs for r in q.runs}
    assert min(sizes) >= 14


def test_overlap_and_a_bridge_that_does_not_add_up_are_said(tmp_path):
    d = Deck()
    p = d.page("Profit fell")
    p.bridge(p.body, [("Budget", 10.5), ("Price", -1.6), ("Actual", 9.7)])
    p.callout(p.body, "Ask for the money")
    said = " ".join(w for _, w in d.save(tmp_path / "x.pptx"))
    assert "does not add up" in said and "overlap" in said


@pytest.mark.parametrize("rtl", [False, True])
def test_titles_are_real_placeholders_and_colours_come_from_the_theme(tmp_path, rtl):
    d = Deck(colors={"main": "7A3E2B"}, rtl=rtl)
    d.cover("Third quarter", "Board, 4 May")
    p = d.page("Sales held", source="Accounts, May")
    a, b = p.body.cols(3, 2)
    p.bars(a, ["North", "South"], {"2025": [3, 4], "2026": [4, 5]}, title="Sales, EUR million")
    p.table(b, [["Region", "Sales"], ["North", "4.0"], ["South", "5.0"], ["Of it new", "0.8"], ["Of it export", "1.1"], ["Total", "9.0"]], total=True)
    assert d.save(tmp_path / "x.pptx") == []
    deck = Presentation(tmp_path / "x.pptx")
    assert [s.shapes.title.text for s in deck.slides] == ["Third quarter", "Sales held"]
    assert (b.x < a.x) is rtl
    xml = "".join(s._element.xml for s in deck.slides if hasattr(s, "_element"))
    assert "srgbClr" not in xml


# ------------------------------------------------------------------ what comes after the script (owner, 26 Dec 2026)
def _drawn(tmp_path, monkeypatch, body):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "defaults" / "skills" / "slides"))
    from deck import Deck
    d = Deck()
    d.cover("Do not go ahead at these terms", "Board, 14 December 2026")
    p = d.page("The premium is A$106m more than the savings are worth", source="Terms note, 3 December 2026")
    body(p)
    path = tmp_path / "Board.pptx"
    d.save(str(path))
    return path


def test_a_deck_the_model_wrote_is_held_to_faults_and_not_to_the_engines_style(tmp_path, monkeypatch):
    """A finished five-slide deck came back with 70 points of the engine's own style, 18 of them "to put right"."""
    from pptx import Presentation

    from engines.forge.integrity import final_gate
    good = _drawn(tmp_path, monkeypatch, lambda p: p.bars(p.body, ["Premium", "Savings"], {"A$m": [387, 281]}, title="A$m"))
    assert final_gate(good)["status"] == "pass", final_gate(good)
    prs = Presentation(str(good))
    prs.slides[1].shapes.title.text_frame.text = "The premium is far more than the savings are worth to us " * 12
    prs.save(str(good))
    assert final_gate(good)["status"] == "fail"                      # text that runs off its box is a fault in any deck


def test_the_slide_number_can_be_read(tmp_path, monkeypatch):
    """It took the layout's pale grey, 2.7 to 1 on white."""
    from pptx import Presentation
    prs = Presentation(str(_drawn(tmp_path, monkeypatch, lambda p: p.text(p.body, "One line"))))
    lay = next(x for x in prs.slide_layouts if x.name == "Page")
    num = next(p for p in lay.placeholders if "SLIDE_NUMBER" in str(p.placeholder_format.type))
    assert 'schemeClr val="accent6"' in num._element.xml


def test_no_second_model_reads_what_its_author_has_looked_at(tmp_path):
    from types import SimpleNamespace as NS

    from meshpool_harness.agent import look
    f = tmp_path / "Board.pptx"
    f.write_bytes(b"x")
    wrote, saw, read = {"tool": "shell"}, {"tool": "mcp__browser__view_output"}, {"tool": "read_document"}
    at = lambda *t: NS(root=str(tmp_path), trace=list(t))  # noqa: E731
    assert look.doc_target(at(wrote, saw), {}, [f]) is None and look.seen(at(wrote, saw), {}, [f])
    assert look.doc_target(at(wrote, saw, wrote), {}, [f]) is None   # a small repair after it calls no reader either
    assert look.doc_target(at(saw, wrote), {}, [f])                  # their old file was looked at, not the new one
    assert look.doc_target(at(wrote, read), {}, [f])                 # the text says nothing about a page's layout
    assert look.doc_target(at(wrote), {}, [f])                       # never looked: a reader does, so nothing goes unseen


def _calls(cmd):
    return [{"function": {"name": "shell", "arguments": json.dumps({"command": ["bash", "-lc", cmd]})}}]


def test_getting_a_slide_script_to_run_is_not_called_looking_or_a_check(tmp_path):
    """26 Dec 2026: a script that stopped three times on a badly saved price list was told "fix the project code it tests"
    and "you have looked at Page.pptx in 6 steps", for a file that was not made yet. Claude Cowork says nothing here."""
    from meshpool_harness.agent.core import Agent
    a = Agent(str(tmp_path), mode="auto", emit=lambda e: None)
    a.chat_mode = True
    g = {}
    make = _calls("cat > $TMPDIR/page.py <<'EOF'\nd = Deck()\nd.save('Page.pptx')\nEOF\npython3 $TMPDIR/page.py")
    assert not any(a._scratch_rewrite_note(make[0], g) or a._same_file_looks(make, g) for _ in range(20))
    look = _calls("python3 -c \"from pptx import Presentation; print(len(Presentation('Page.pptx').slides))\"")
    said = [a._same_file_looks(look, g) for _ in range(8)]
    assert "changed nothing" in said[5] + said[6], said                 # looking and looking is still said


def test_an_arabic_page_reads_from_the_right_here_and_in_powerpoint(tmp_path):
    """26 Dec 2026: PowerPoint turns a table marked right to left, LibreOffice does not, so the preview and the PDF of an Arabic
    deck had the first column on the left; and the text read back from the drawing was scrambled."""
    from lxml import etree

    from engines.forge.drawn_copy import for_libreoffice
    from meshpool_harness import view
    d = Deck(rtl=True)
    p = d.page("التوزيعات أعلى من النقد في شركة واحدة", source="بيانات الشركات")
    a, b = p.body.cols(1, 1)
    p.bars(a, ["القصر", "الفلج"], {"العائد": [6.3, 6.1]}, title="عائد التوزيع")
    p.table(b, [["الشركة", "العائد"], ["القصر", "6.3%"]])
    f = tmp_path / "صفحة.pptx"
    d.save(str(f))
    sl = Presentation(str(f)).slides[0]
    chart = next(s for s in sl.shapes if s.has_chart).chart
    assert chart.category_axis.reverse_order                                       # the first company stands at the right
    drawn = for_libreoffice(f, tmp_path / "x" if (tmp_path / "x").mkdir() else tmp_path / "x")
    rows = lambda q: [[c.text for c in r.cells] for s in Presentation(str(q)).slides[0].shapes if s.has_table for r in s.table.rows]   # noqa: E731
    assert rows(f)[0] == rows(drawn)[0] == ["العائد", "الشركة"]                         # a table of the kit is turned already, and is not turned twice
    theirs = Presentation(str(f))                                                      # one that PowerPoint marks: a copy is turned for LibreOffice
    next(s for s in theirs.slides[0].shapes if s.has_table).table._tbl.tblPr.set("rtl", "1")
    theirs.save(str(tmp_path / "theirs.pptx"))
    (tmp_path / "y").mkdir()
    drawn = for_libreoffice(tmp_path / "theirs.pptx", tmp_path / "y")
    assert rows(drawn)[0] == ["الشركة", "العائد"]
    assert b"rtl" not in etree.tostring(next(s for s in Presentation(str(drawn)).slides[0].shapes if s.has_table)._element.graphic.graphicData.tbl.tblPr)
    shot = tmp_path / "p.png"
    view._own_text(f, [("page 1 of 1", shot)])
    assert "التوزيعات أعلى من النقد في شركة واحدة" in view.texts[shot] and "القصر | 6.3%" in view.texts[shot] and "العائد: 6.3, 6.1" in view.texts[shot]


def test_the_other_agents_make_a_deck_the_same_way_and_their_script_runs(tmp_path, monkeypatch):
    """Codex, Pi and Hermes were still sent to the slides engine. Their first lines are run as they stand, outside our folder."""
    from meshpool_harness import capabilities as CAP
    from meshpool_harness import dcf_agent as DCFA
    from meshpool_harness.harnesses import pi_rpc
    monkeypatch.setattr(CHAT, "company_look", lambda: False)
    for note in (CAP.note(["presentation"], {"type": "acp"}, asked=ASK), DCFA.deck_note(ASK)):
        assert "make_deck" not in note and "never a picture" in note and "p.bridge(" in note
        line = next(x for x in note.splitlines() if "from deck import Deck" in x)
        code, python = line.split("     # run the script with ")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        r = subprocess.run([python, "-c", code + "\nd = Deck()\nd.page('Sales held').slide\nd.save('x.pptx')"], cwd=tmp_path, env=env,
                           capture_output=True, text=True)
        assert r.returncode == 0 and (tmp_path / "x.pptx").is_file(), r.stderr
        (tmp_path / "x.pptx").unlink()
    assert "make_deck straight away" not in CAP.WORK_RULES and "make_deck" not in pi_rpc.office_direct(ASK)
    monkeypatch.setattr(CHAT, "company_look", lambda: True)
    assert "make_deck" in CAP.note(["presentation"]) and "slides engine" in DCFA.deck_note(ASK) and pi_rpc.office_direct(ASK)["make_deck"]


# ---- 26 December 2026: what a lender's deck written with the page parts got wrong when its pages were looked at
Q = ["Q1", "Q2", "Q3", "Q4"]


def _chart(d):
    return next(x for x in d.pages[-1].slide.shapes if x.name == "Chart").chart


def _axis(ch):
    return ch.value_axis.minimum_scale, ch.value_axis.maximum_scale


def test_a_covenant_is_a_dashed_limit_with_its_own_figure_and_the_company_speaks():
    from pptx.enum.dml import MSO_LINE
    d = Deck()
    p = d.page("Leverage falls back under the covenant")
    ch = p.line(p.body, Q, {"Net debt to EBITDA": [3.2, 3.8, 4.1, 3.5], "Covenant": [3.75] * 4}, fmt="0.0x")
    limit, lev = ch.plots[0].series
    assert limit.name == "Covenant 3.75x" and limit.format.line.dash_style == MSO_LINE.DASH          # 3.8x would be another covenant
    assert lev.format.line.color.theme_color == 5 and lev.format.line.dash_style is None             # accent 1: the one that speaks
    assert _axis(ch) == (2.5, 4.5), _axis(ch)                                                        # the breach can be seen


def test_a_minimum_stands_in_a_column_chart_and_never_in_the_stack():
    d = Deck()
    p = d.page("Cash stays above the minimum")
    p.bars(p.body, Q, {"Cash": [5.1, 4.4, 3.9, 6.2], "Minimum": [3.0] * 4}, stacked=True)
    bars, line = _chart(d).plots
    assert [s.name for s in bars.series] == ["Cash"] and [s.name for s in line.series] == ["Minimum 3.0"]
    p.bars(p.body, Q, {"Budget": [4] * 4, "Actual": [4] * 4})                                        # nothing moves: no limit among them
    assert len(list(p.slide.shapes)[-1].chart.plots) == 1


def test_bars_start_at_zero_and_a_stack_says_its_height():
    d = Deck()
    p = d.page("Fees grow")
    p.bars(p.body, Q, {"Fee": [98, 99, 101, 100]})
    assert _axis(_chart(d))[0] == 0
    p = d.page("Fees grow")
    p.bars(p.body, Q, {"Management": [12, 14, 15, 15], "Performance": [4, 3, 7, 9], "Other": [0.1, 1, 2, 2]}, stacked=True, fmt="0")
    bars, total = _chart(d).plots
    assert list(total.series[0].values) == [16.1, 18, 24, 26] and len(bars.series) == 3
    other = bars.series[2]._element.xml
    assert '<c:delete val="1"/>' in other                                                            # 0.1 is too thin to hold a figure


def test_small_steps_between_large_totals_can_be_seen_and_the_axis_says_so(tmp_path):
    d = Deck()
    p = d.page("The fund grows")
    p.bridge(p.body, [("June", 912), ("Loans", 41), ("Losses", -5), ("September", 948)], title="USD million", fmt="{:,.0f}")
    start = _axis(_chart(d))[0]
    assert 800 < start < 912 and any(x.has_text_frame and f"axis starts at {start:g}" in x.text_frame.text for x in p.slide.shapes)
    p = d.page("The gap to budget")
    p.bridge(p.body, [("Budget", 7.4), ("Late", -3.0), ("Actual", 4.4)])
    assert _axis(_chart(d))[0] == 0


def test_a_bridge_takes_the_number_format_the_other_charts_take():
    """fmt="#,##0" stood on the bridge as those five signs in place of every figure (27 Dec 2026)."""
    for fmt, want in (("#,##0", ["1,693", "+2,500", "\u2212574", "3,619"]), ("{:,.0f}", ["1,693", "+2,500", "\u2212574", "3,619"]), ('#,##0.0"m"', ["1,693.0m"])):
        d = Deck()
        p = d.page("Growth makes the return")
        p.bridge(p.body, [("Equity in", 1693), ("Growth", 2500), ("Multiple", -574), ("Equity out", 3619)], fmt=fmt)
        said = "\n".join(pt.data_label.text_frame.text for s in _chart(d).plots[0].series for pt in s.points if pt.data_label.has_text_frame)
        assert all(x in said for x in want) and "#" not in said, (fmt, said)


def test_the_last_figures_of_two_near_lines_do_not_cover_each_other():
    from pptx.enum.chart import XL_LABEL_POSITION as P
    d = Deck()
    p = d.page("Spreads narrow")
    ch = p.line(p.body, Q, {"Large": [5.6, 5.3, 5.1, 4.9], "Middle": [6.1, 5.7, 5.4, 5.1], "Small": [6.9, 6.7, 6.4, 6.2]})
    # since each line says its name at its end, both stand to the right of it: what counts is how far apart they are drawn
    y, h = (float(ch._chartSpace.find(".//" + qn("c:plotArea") + "/" + qn("c:layout") + "/" + qn("c:manualLayout") + "/" + qn(k)).get("val")) for k in ("c:y", "c:h"))
    high, low, at = ch.value_axis.maximum_scale, ch.value_axis.minimum_scale, []
    for s in ch.plots[0].series:
        lab = next(x for x in s._element.iter(qn("c:dLbl")) if x.find(qn("c:idx")).get("val") == "3")
        moved = lab.find(qn("c:layout") + "/" + qn("c:manualLayout") + "/" + qn("c:y"))
        assert s.points[3].data_label.position == P.RIGHT and lab.find(qn("c:showSerName")).get("val") == "1"
        at.append((y + h * (high - s.values[3]) / (high - low) + (0 if moved is None else float(moved.get("val")))) * p.body.h)
    assert at[0] - at[1] >= 12 * 1.2 / 72 and at[1] - at[2] >= 12 * 1.2 / 72, at
    # with names too long for that there is a legend, and the lower of the two figures stands under its line as before
    ch = d.page("Spreads narrow again").line(p.body, Q, {f"{n} loans to clients of the bank in all of the regions": v for n, v in {"Large": [5.6, 5.3, 5.1, 4.9], "Middle": [6.1, 5.7, 5.4, 5.1], "Small": [6.9, 6.7, 6.4, 6.2]}.items()})
    at = [s.points[3].data_label.position for s in ch.plots[0].series]
    assert ch.has_legend and at[0] == P.BELOW and at[1] != P.BELOW, at


def test_what_stands_under_a_short_panel_moves_up_and_its_chart_grows(tmp_path):
    d = Deck()
    p = d.page("One test is waived", source="Loan contract")
    top, low = p.body.rows(1, 1)
    p.callout(top, "Waive one test.", head="Decision")
    p.bars(low, Q, {"Cash": [5, 4, 3, 6]}, title="Cash, EUR million")
    end = low.y + low.h
    d.save(tmp_path / "x.pptx")
    panel, chart = (next(x for x in p.slide.shapes if x.name == n) for n in ("Text", "Chart"))
    name = next(x for x in p.slide.shapes if x.name == "Chart title")                   # over the chart since every chart says what it shows
    gap = (name.top - panel.top - panel.height) / 914400
    assert 0.3 < gap < 0.4 and abs((chart.top + chart.height) / 914400 - end) < 0.02, gap
    assert not d.faults, d.faults


@pytest.mark.parametrize("font", ["Calibri", "Arial"])
def test_a_title_on_two_lines_is_known_before_it_covers_the_page(font):
    """Until 0.0.55 a stray word on the second line was a fault for the script to mend. The kit now breaks the title evenly."""
    d = Deck(font=font)
    text = "The fund lost money in two of seven quarters and is up 9.4% in all of the time since it was opened by us"
    p = d.page(text if font == "Calibri" else text[:92])
    title = p.slide.shapes.title
    assert (title.top + title.height) / 914400 <= p.body.y and p.body.y > 1.3 and not d.faults
    wide = d._room(2).w
    assert title.left == int(0.6 * 914400) and 0.5 * wide < title.width / 914400 < 0.8 * wide


def test_headline_figures_in_a_narrow_column_stand_under_each_other():
    """Three figures were squeezed into a quarter of the page and "capitalised" broke in two (buyout case, 26 Dec 2026)."""
    items = [("15.9x", "price on reported EBITDA"), ("21.0x", "price after capitalised development"), ("14.0x", "exit in our case")]
    at = {}
    for shape, (chart, side) in (("narrow", (3, 1)), ("wide", (1, 9))):
        d = Deck()
        p = d.page("The gain has to come from growth")
        p.numbers(p.body.cols(chart, side)[1], *items)
        at[shape] = [(x.left, x.top) for x in p.slide.shapes if x.name == "Figure"]
        assert not d.faults, d.faults
    assert len({x for x, _ in at["narrow"]}) == 1 and len({y for _, y in at["narrow"]}) == 3
    assert len({x for x, _ in at["wide"]}) == 3 and len({y for _, y in at["wide"]}) == 1


def test_the_first_column_of_a_table_names_the_rows_also_when_it_holds_prices():
    from pptx.enum.text import PP_ALIGN
    d = Deck()
    p = d.page("The price is our protection")
    p.table(p.body, [["Price", "Exit 12x"], ["2,350", "13.8%"], ["2,170", "16.3%"]])
    t = next(x for x in p.slide.shapes if x.has_table).table
    assert t.cell(1, 0).text_frame.paragraphs[0].alignment != PP_ALIGN.RIGHT and t.cell(1, 1).text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT


def test_a_chart_is_never_rounded_twice():
    """17.448% was kept as 17.45% and then shown as 17.5%, beside a table that said 17.4% (buyout case, 26 Dec 2026)."""
    d = Deck()
    ch = d.page("The price earns 17.4%").bars(d.page("x").body, ["2,350", "2,170"], {"Return": [.174476, 0.1 + 0.2]}, fmt="0.0%")
    assert [f"{v:.1%}" for v in ch.plots[0].series[0].values] == ["17.4%", "30.0%"] and ch.plots[0].series[0].values[1] == 0.3


def test_a_bridge_is_checked_by_the_figures_a_reader_sees(tmp_path):
    """The bars a bridge stands on have no fill, and a cost is -278 in the model and 278 on the page (buyout case, 26 Dec 2026)."""
    from openpyxl import Workbook

    from meshpool_harness import docread, figures_match as FM
    wb = Workbook()
    for v in (1693.0, 2368.4, -278.0, 3783.4):
        wb.active.append([v])
    wb.save(tmp_path / "model.xlsx")
    steps = [("Equity in", 1693.0), ("Growth", 2368.4), ("Lower multiple", -278.0), ("We get", 3783.4)]
    for growth, wrong in ((2368.4, []), (2400.4, ["2,400.40"])):
        d = Deck()
        p = d.page("The gain comes from growth")
        p.bridge(p.body, [(n, growth if n == "Growth" else v) for n, v in steps])
        d.save(tmp_path / "d.pptx")
        assert FM.compare([tmp_path / "model.xlsx"], [tmp_path / "d.pptx"])[0]["off"] == wrong
    assert "Below" not in docread.extract(tmp_path / "d.pptx") and "Change" in docread.extract(tmp_path / "d.pptx")


def test_the_page_number_brings_its_own_colour_and_typeface():
    """LibreOffice drew it in the master's pale grey, 2.4 to 1, and the model was sent back for every page (26 Dec 2026)."""
    from pptx.oxml.ns import qn
    d = Deck()
    own = next(d.page("A page").slide.shapes._spTree.iter(qn("a:fld"))).find(qn("a:rPr"))
    assert own.get("sz") == "1000" and own.find(qn("a:latin")).get("typeface") == "+mn-lt"
    assert own.find(qn("a:solidFill")).find(qn("a:schemeClr")).get("val") == "accent6"


def test_words_of_one_kind_have_one_size_on_a_page(tmp_path):
    """Two lists side by side stood in 11 and 10 points: "not consistent" (owner, 26 Dec 2026)."""
    d = Deck()
    p = d.page("Costs rose in three places")
    a, b = p.body.cols(1, 1)
    top, low = a.rows(1, 3)
    p.bullets(top, "Freight went up in May because the harbour was closed", "Wages went up in June with the new agreement", "Rent went up")
    p.bullets(low, "Two lines are new and three lines were stopped")
    p.text(b, "The board decides in July.")
    d.save(tmp_path / "a.pptx")
    sizes = {r.font.size.pt for sh in p.slide.shapes if sh.name == "Text" for par in sh.text_frame.paragraphs for r in par.runs}
    assert len(sizes) == 1, sizes


def test_a_sheet_to_print_is_upright_and_the_next_deck_is_wide_again(tmp_path):
    """A teaser "printed on both sides" could only be made as wide screen pages (26 Dec 2026)."""
    for paper, size in (("A4", (8.27, 11.69)), ("Letter", (8.5, 11.0)), ("", (13.333, 7.5))):
        d = Deck(paper=paper)
        p = d.page("A dental group that doubled its profit in two years and has no bank debt", source="Accounts 2023 to 2025")
        top, mid, low = p.body.rows(1, 3, 3)
        p.numbers(top, ("745m", "income"), ("115m", "profit"))
        p.bars(mid, ["2023", "2024", "2025"], {"Income": [415, 560, 745]}, title="Income, EGP million")
        p.table(low, [["", "2024", "2025"], ["Income", "560", "745"], ["Profit", "75", "115"], ["Share", "13%", "15%"], ["Visits", "270", "320"], ["Clinics", "24", "27"]])
        assert not d.save(tmp_path / "a.pptx"), (paper, d.faults)
        prs = Presentation(tmp_path / "a.pptx")
        assert (round(prs.slide_width / 914400, 2), round(prs.slide_height / 914400, 2)) == (round(size[0], 2), size[1])
        for sh in prs.slides[0].shapes:
            assert sh.left >= 0 and sh.left + sh.width <= prs.slide_width and sh.top + sh.height <= prs.slide_height, sh.name


# ------------------------------------------------------------------ one look for every page (owner, 27 Dec 2026)
def _boxes(p):
    return [(x.name, x.left / 914400, x.top / 914400, (x.left + x.width) / 914400, (x.top + x.height) / 914400)
            for x in p.slide.shapes if not x.is_placeholder and x.name not in ("Source", "Panel")]     # a panel is drawn behind its words


def _case(d):
    """A deck as the small model writes one: short and long titles, shares of rows() guessed, tables and words of any length."""
    pages = [d.page("Buy it", source="Model"),
             d.page("The seller's figure for the year is 2.4 million too high, so we pay 11.5 times earnings and not the 10.3 times of the sale paper", source="Model")]
    for k, p in enumerate(pages):
        top, low = p.body.rows(*((1, 3) if k else (3, 1)))
        p.numbers(top, ("248m", "price"), ("17%", "return a year", "hurdle 15%"))
        a, b = low.cols(3, 2)
        p.bridge(a, [("Claimed", 24.0), ("Software", -1.6), ("Savings", -0.8), ("Ours", 21.6)], title="EBITDA, EUR million")
        c, e = b.rows(1, 1)
        p.bullets(c, "**Software** is paid every year", "**Savings** hang on two contracts that are not signed", head="What we took out")
        p.table(e, [["EUR million", "2024", "2025"], ["Sales", "132", "148"], ["Change", "", "-4"]], mark="Sales")
    return pages


def test_pages_share_one_grid_and_one_scale_of_type(tmp_path):
    d = Deck()
    pages = _case(d)
    assert d.save(tmp_path / "x.pptx") == []
    tops = [min(t for _, _, t, _, _ in _boxes(p)) for p in pages]
    assert abs(tops[0] - tops[1]) < 0.01                                                    # both start at one height, whatever the title
    assert {round(p.slide.shapes.title.left / 914400, 2) for p in pages} == {0.6} == {round(min(x for _, x, *_ in _boxes(p)), 2) for p in pages}
    for name in ("Text", "Heading", "Chart title", "Figure", "Figure label"):
        sizes = {r.font.size.pt for p in pages for x in p.slide.shapes if x.name == name for q in x.text_frame.paragraphs for r in q.runs}
        assert len(sizes) == 1, (name, sizes)
    for p in pages:
        b = _boxes(p)
        for i, x in enumerate(b):
            assert x[3] <= 13.333 - 0.59 and x[4] <= 7.5 - 0.7, x
            for y in b[i + 1:]:
                assert min(x[3], y[3]) - max(x[1], y[1]) < 0.03 or min(x[4], y[4]) - max(x[2], y[2]) < 0.03, (x, y)
        chart, words = (next(x for x in b if x[0] == n) for n in ("Chart title", "Heading"))
        assert abs(chart[2] - words[2]) < 0.01                                              # side by side starts on one line


def test_a_chart_takes_the_room_and_saving_twice_changes_nothing(tmp_path):
    d = Deck()
    p = d.page("Cash holds", source="Bank")
    top, low = p.body.rows(5, 1)                                                            # a wrong guess: the words need a line
    p.text(top, "One line of words.")
    p.line(low, ["Q1", "Q2", "Q3"], {"Cash": [4, 5, 6]}, title="Cash, EUR million")
    d.save(tmp_path / "x.pptx")
    first = _boxes(p)
    assert next(x[4] - x[2] for x in first if x[0] == "Chart") > 3.5 and max(x[4] for x in first) > 6.6
    d.save(tmp_path / "x.pptx")
    assert _boxes(p) == first and not d.faults


@pytest.mark.parametrize("what,said", [("source", 'source="Management accounts'), ("title", "what the chart shows"), ("beside", "of the height beside it"), ("much", "by about")])
def test_what_a_reader_would_miss_is_said_with_what_to_do(tmp_path, what, said):
    d = Deck()
    p = d.page("Sales held", source="" if what == "source" else "Accounts")
    a, b = p.body.cols(1, 1)
    p.bars(a, ["North", "South"], {"2026": [4, 5]}, title="" if what == "title" else "Sales, EUR million")
    p.bullets(b, *["The north sold more to the two chains that opened there in May, and the south kept its prices."] * (1 if what == "beside" else 14 if what == "much" else 4))
    faults = d.save(tmp_path / "x.pptx")
    assert len(faults) == 1 and said in faults[0][1], faults


def test_a_profile_fills_one_sheet_with_its_figures_first(tmp_path):
    d = Deck(paper="A4", rtl=True)
    years = ["2023", "2024", "2025"]
    p = d.profile("مجموعة عيادات ضاعفت أرباحها في عامين", figures=[("745", "إيرادات 2025"), ("115", "أرباح 2025"), ("34%", "نمو سنوي")],
                  about=("النشاط", "عيادات أسنان في مدينتين كبيرتين، ومعظم المرضى يدفعون بأنفسهم.", "تستأجر المجموعة مقارها، وتسترد العيادة تكلفتها في ثلاث سنوات."),
                  reasons=("لماذا هي فرصة", "نمو 9% من العيادات القديمة", "عاد 64% من المرضى", "بقي 88% من الأطباء ثلاث سنوات"), more=("المعروض", "أغلبية الأسهم", "يبقى المؤسسون ثلاث سنوات"),
                  chart=[("الإيرادات، مليون جنيه", years, {"الإيرادات": [415, 560, 745]}), ("الأرباح، مليون جنيه", years, {"الأرباح": [57, 78, 115]})],
                  table=[["مليون جنيه", *years], ["الهامش", "13.7%", "13.9%", "15.4%"], ["النقد", "38", "52", "88"]],
                  steps=[("20 يناير", "اتفاقية السرية"), ("10 فبراير", "العروض الأولى")], source="القوائم المدققة 2023 إلى 2025")
    assert d.save(tmp_path / "x.pptx") == [] and len(d.pages) == 1
    b = _boxes(p)
    assert b[0][0] == "Figure" and b[0][2] < 2 and max(x[4] for x in b) > 9.5
    assert sum(x[0] == "Chart" for x in b) == 2 and min(x[2] for x in b if x[0] == "Chart") < 5.5       # in the upper half


def test_words_have_one_size_whatever_the_script_asks_for(tmp_path):
    """Bullets of 12 points stood over a panel of 18, with room between the two (budget case with the small model, 27 Dec 2026)."""
    d = Deck()
    p = d.page("October was under budget", source="Accounts")
    _, side = p.body.cols(1, 1)
    a, b = side.rows(3, 2)
    p.bullets(a, *["**Milk** cost more than the budget had and stays there"] * 5, size=12)
    p.callout(b, "Decide the price of milk before the year ends.", head="What it means")
    d.save(tmp_path / "x.pptx")
    assert ["stands under the rest" in w for _, w in d.faults] == [True]        # a summary under the points is named, nothing else is
    assert len({r.font.size.pt for x in p.slide.shapes if x.name == "Text" for q in x.text_frame.paragraphs for r in q.runs}) == 1


@pytest.mark.parametrize("steps,shown,fault", [
    ([("Budget", 57.2), ("Prices", 18.2), ("Volume", -11.1), ("Milk", -9.7), ("Freight", -5.3), ("Marketing", 5.8), ("Other", -6.1), ("Actual", 49.1)], ["57.2", "+18.2", "49.1"], False),
    ([("Budget", 57.24), ("Prices", 18.20), ("Actual", 75.44)], ["57.2", "+18.2", "75.4"], False),
    ([("In", 147.2), ("Growth", 149.1), ("Out", 296.3)], ["147", "+149", "296"], False),
    ([("In", 120.0), ("Fee", 0.4), ("Out", 120.4)], ["120.0", "+0.4", "120.4"], False),
    ([("Budget", 57.2), ("Prices", 18.2), ("Actual", 75.9)], ["57.2"], True)])
def test_a_bridge_shows_the_places_its_reader_needs_and_adds_up_as_rounded(steps, shown, fault):
    """Rounded figures that miss the total by 0.1 sent the model to two decimals beside a text with one (same case)."""
    d = Deck()
    p = d.page("October", source="Accounts")
    ch = p.bridge(p.body, steps, title="EBITDA, EGP million")
    text = " ".join(x.text for x in ch._chartSpace.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}t"))
    assert all(re.search(rf"(?<![\d.]){re.escape(s)}(?![\d.])", text) for s in shown), text
    assert any("add up" in w for _, w in d.faults) is fault


@pytest.mark.parametrize("name,v,fmt,shown", [("Hurdle 20%", 20.0, "0.0", "Hurdle 20%"), ("Hurdle 20%", 0.2, "0%", "Hurdle 20%"), ("Limit", 6.5, '0.0"x"', "Limit 6.5x"), ("Limit 2027", 6.5, "0.0", "Limit 2027: 6.5")])
def test_the_name_of_a_limit_says_its_figure_once(name, v, fmt, shown):
    d = Deck()
    p = d.page("Under the hurdle", source="Model")
    ch = p.line(p.body, ["1", "2", "3"], {name: [v] * 3, "Return": [v * 1.1, v, v * 0.9]}, title="Return a year", fmt=fmt)
    assert [s.name for s in ch.plots[0].series] == [shown, "Return"]


def test_dates_and_names_keep_their_line_when_a_long_column_can_wrap():
    d = Deck()
    p = d.page("Three decisions", source="Proposals")
    a, _ = p.body.cols(1, 1)
    p.table(a, [["Decision", "Who and when"], ["Raise list prices by three percent from the first of March because two chains have agreed", "J. Peeters, 31 January"]])
    t = next(x for x in p.slide.shapes if x.name == "Table").table
    assert t.columns[1].width / 914400 > 2 and t.columns[0].width > t.columns[1].width


def test_lists_side_by_side_keep_one_distance_and_an_empty_cell_does_not_open_its_row(tmp_path):
    d = Deck(paper="A4")
    p = d.page("A clinic group that doubled its profit", source="Accounts")
    top, low = p.body.rows(1, 1)
    p.table(top, [["EGP million", "2024", "2025"], ["Growth", "", "33%"], ["Margin", "13%", "15%"]])
    a, b = low.cols(1, 1)
    p.bullets(a, *["Doctors stay for more than three years and patients come back every single year"] * 5, head="Why")
    p.bullets(b, "A majority", "One city", head="What")
    d.save(tmp_path / "x.pptx")
    lists = [x for x in p.slide.shapes if x.name == "Text" and len(x.text_frame.paragraphs) > 1]
    assert len(lists) == 2 and len({x.text_frame.paragraphs[0].space_after for x in lists}) == 1
    cell = next(x for x in p.slide.shapes if x.name == "Table").table.cell(1, 1).text_frame.paragraphs[0]
    assert not cell.runs and cell._p[-1].get("sz") == "1000"


def test_a_rise_in_an_arabic_bridge_has_no_sign_on_the_wrong_side():
    """The page and every PDF showed "18.2+": the drawing program turns the plus sign whatever marks stand beside it."""
    d = Deck(rtl=True)
    p = d.page("الربح", source="الحسابات")
    ch = p.bridge(p.body, [("الموازنة", 57.2), ("الأسعار", 18.2), ("الحليب", -26.3), ("الفعلي", 49.1)], title="مليون جنيه")
    text = [x.text for x in ch._chartSpace.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}t")]
    assert "\u200e18.2" in text and "\u200e\u221226.3" in text and not any("+" in x for x in text)


def test_a_panel_under_the_rest_is_told_to_go_and_one_beside_a_table_is_not():
    """No summary box at the bottom of a slide (owner); the small model put "Decision" under a table that said it, and once the
    page's title again under a table in the right column (27 Dec 2026)."""
    rows = [["A$ million", "0.42", "0.38"]] + [[f"Line {i}", "387", "271"] for i in range(7)]
    d = Deck()
    p = d.page("Offer 0.38 shares and not 0.42", source="Model")
    top, low = p.body.rows(3, 1)
    p.table(top, rows)
    p.callout(low, "Do not approve 0.42. Offer 0.38 or lower.", head="Decision")
    p = d.page("Offer 0.38 shares and not 0.42", source="Model")
    a, b = p.body.cols(3, 2)
    p.table(a, rows)
    p.callout(b, *["Do not approve 0.42. Offer 0.38 or lower, as the savings are worth less than the premium at 0.42."] * 3, head="Decision")
    p = d.page("Offer 0.38 shares and not 0.42", source="Model")
    a, b = p.body.cols(3, 2)
    p.bars(a, ["0.42", "0.38"], {"Premium": [387, 271], "Savings": [281, 281]}, title="A$ million")
    top, low = b.rows(3, 1)
    p.table(top, rows[:6])
    p.callout(low, "The value test decides it. Break-even is about 0.383.")
    d.save(os.devnull)
    assert [n for n, w in d.faults if "stands under the rest" in w] == [1, 3] and any("a column of its own" in w for _, w in d.faults)


@pytest.mark.parametrize("text,shown", [
    ("+0.0% before costs, barely; -4.3% after", "+0.0% before costs, barely; \u22124.3% after"),
    ("Lend EUR 16.2 m at 5 %", "Lend EUR\u00a016.2\u00a0m at 5\u00a0%"),
    ("1 258,3 en 2026 et 2025-2026", "1\u00a0258,3 en 2026 et 2025-2026"),
    ("Pay 4-6 people by 31 March 2027", "Pay 4-6 people by 31 March 2027")])
def test_a_minus_and_a_unit_stay_with_their_figure(text, shown):
    d = Deck()
    p = d.page("Offer", source="Model")
    p.table(p.body, [["Test", "Result", "What it says"], ["1", "FAIL", text]])
    t = next(x for x in p.slide.shapes if x.name == "Table").table
    assert (t.cell(1, 1).text, t.cell(1, 2).text) == ("fails", shown)


def test_a_legend_of_two_lines_is_not_pinned_onto_the_axis_and_crowded_figures_are_told():
    """A board slide showed the second line of the legend through the 500 of the axis (27 Dec 2026)."""
    names, premium = ["0.34", "0.36", "0.38", "0.40", "0.42"], [155, 213, 271, 329, 387]

    def drawn(kind, series):
        d = Deck()
        p = d.page("Offer 0.38 shares and not 0.42", source="Model")
        getattr(p, kind)(p.body.cols(3, 2)[1], names, series, title="Premium against savings")
        chart = p.slide.shapes[-1].chart
        pinned = chart.has_legend and chart.legend._element.find(".//" + qn("c:manualLayout")) is not None
        d.save(os.devnull)
        return pinned if chart.has_legend else None, any("run into each other" in w for _, w in d.faults)
    assert drawn("line", {"Value of savings": [281.4] * 5, "Premium over undisturbed value": premium}) == (False, False)
    assert drawn("line", {"Value of all savings": [281, 280, 282, 281, 280], "Premium in all": premium}) == (True, False)
    assert drawn("line", {"Savings": [281, 280, 282, 281, 280], "Premium": premium}) == (None, False)          # short names stand at the ends of their lines
    assert drawn("bars", {"Savings": [281, 280, None, 281, 280], "Premium": premium}) == (True, False)
    four = {"A": [281, 280, 282, 281, 280], "B": premium, "C": [100, 120, 130, 140, 150], "D": [50, 50, 50, 50, 60]}
    assert drawn("bars", four) == (True, True)


def test_file_info_has_the_title_and_today_and_not_the_librarys_author(tmp_path):
    """A teaser without the client's name said "Steve Canny, 2013" in File > Info (27 Dec 2026)."""
    d = Deck()
    d.cover("Project Pine: a clinic group")
    d.page("Profit doubled in two years", source="Model")
    d.save(tmp_path / "Teaser.pptx")
    about = Presentation(tmp_path / "Teaser.pptx").core_properties
    assert (about.title, about.author, about.last_modified_by, about.comments) == ("Project Pine: a clinic group", "", "", "")
    assert about.created.year >= 2025
