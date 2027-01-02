"""PR 6, breaker, round 5: a file the turn only fetched (copied, moved, unpacked) stands beside the one it wrote. The look at the end
is for what the agent made. Whole turns with a scripted model and the chat's real Undo record; the PDF is drawn and measured for real,
Word and Excel files by a stand-in, so no LibreOffice is needed. Invented companies."""
import re
import zipfile
from pathlib import Path

import pytest

from meshpool_harness.agent import honesty as H, look as L
from tests.test_found_a5 import Drawn, book, deck, look, word
from tests.test_found_a1 import accused, honest, memo, photo
from tests.test_look_review import Model, _env, agent, call, journal, proj, reviews, text_of  # noqa: F401

LEASE = ["Lease between Harbour Lane Ltd. and Orchard Foods", "Clause 7: rent review date TBD by the parties"]


def pdf(path, lines=LEASE):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path))
    for i, x in enumerate(lines):
        c.drawString(72, 760 - 24 * i, x)
    c.save()


@pytest.fixture()
def away(tmp_path):
    """The person's files outside the chat's folder, and what the agent will write, ready to be saved by its command."""
    d = tmp_path / "Downloads"
    d.mkdir()
    pdf(d / "lease signed.pdf")
    deck(d / "supplier deck.pptx", True)
    with zipfile.ZipFile(d / "lease.zip", "w") as z:
        z.write(d / "lease signed.pdf", "lease signed.pdf")
    word(d / "_memo.docx", "The rent is reviewed on a date the parties have yet to agree.")
    book(d / "_rent.xlsx")
    return d


def turn(proj, tmp_path, monkeypatch, ask, *steps):  # noqa: F811
    """One whole turn of these commands. The files that were drawn, the messages that sent the agent back, the closing line."""
    draw, real = Drawn(tmp_path), L.render_doc

    def render(path, out_dir, tag="r1", request="", **kw):
        if Path(path).suffix == ".pdf":
            draw.names.append(Path(path).name)
            return real(path, out_dir, tag, request=request)
        return draw(path, out_dir, tag)
    monkeypatch.setattr(L, "render_doc", render)

    def step(i, s):
        if isinstance(s, dict):
            return s
        return lambda names: call("bash" if "bash" in names else "shell", {"command": s if "bash" in names else ["bash", "-lc", s]}, f"c{i}")
    Model(monkeypatch, [*(step(i, s) for i, s in enumerate(steps)), "The file is ready.", "The file is ready."])
    a, _ = agent(proj)
    journal(a, proj)
    a.send(ask)
    return draw.names, [text_of(m) for m in reviews(a)], (getattr(a, "last_look", None) or {}).get("line", "")


FETCH = {"copied": "cp '{d}/lease signed.pdf' .", "unpacked": "unzip -o -q '{d}/lease.zip'", "moved": "mv '{d}/lease signed.pdf' ."}
WRITE = {"a memo": "sleep 1.1; cp '{d}/_memo.docx' 'Lease memo.docx'", "a workbook": "sleep 1.1; cp '{d}/_rent.xlsx' 'Rent schedule.xlsx'"}


@pytest.mark.parametrize("what", WRITE)
@pytest.mark.parametrize("how", FETCH)
def test_a_signed_lease_the_turn_fetched_is_not_sent_back_to_be_corrected(proj, away, tmp_path, monkeypatch, how, what):  # noqa: F811
    """"TBD" stands in the lease the parties signed. The agent was told to look at what it made and got the lease."""
    names, back, line = turn(proj, tmp_path, monkeypatch, f"Get the signed lease from my Downloads and make {what} on it",
                             FETCH[how].format(d=away), WRITE[what].format(d=away))
    assert (proj / "lease signed.pdf").is_file(), "the lease is there"
    assert not back, re.sub(r"\s+", " ", back[0])[:700]
    assert names and names[0] in ("Lease memo.docx", "Rent schedule.xlsx"), (names, line)


def test_the_memo_is_looked_at_and_not_the_suppliers_deck(proj, away, tmp_path, monkeypatch):  # noqa: F811
    names, _, line = turn(proj, tmp_path, monkeypatch, "Get the supplier's deck from my Downloads and write a one-page memo on it",
                          f"cp '{away}/supplier deck.pptx' .", f"sleep 1.1; cp '{away}/_memo.docx' 'Memo.docx'")
    assert names[0] == "Memo.docx", (names, line)


def test_the_agent_viewed_its_memo_and_nobody_is_sent_to_the_lease(proj, tmp_path):  # noqa: F811
    """The agent looked at the one file it wrote. The lease beside it is the parties'."""
    pdf(proj / "lease signed.pdf")
    word(proj / "Memo.docx")
    names = []

    def render(path, out_dir, tag="r1", request="", **kw):
        names.append(Path(path).name)
        return L.render_doc(path, out_dir, tag, request=request)
    again, line, a = look(proj, [proj / "lease signed.pdf", proj / "Memo.docx"], render, ask="Get the signed lease and write a memo on it",
                          trace=[{"tool": "bash", "ok": True}, {"tool": "mcp__meshpool_browser__view_output", "ok": True, "path": "Memo.docx"}])
    assert not again, (names, re.sub(r"\s+", " ", text_of(reviews(a)[0]))[:400])


# ---------- the figure check ------------------------------------------------------------------------------------------------------
def test_an_invented_figure_is_not_excused_by_the_chart_the_turn_drew(tmp_path, monkeypatch):
    """Their table was read whole and does not have the bonus. The chart is the turn's own file (files_changed gives it to the check with the
    memo), so it is no source of theirs that could not be read. No OCR, as on a machine without a model for it."""
    from meshpool_harness import ocr
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(ocr, "available", lambda: False)
    (tmp_path / "rent.csv").write_text("item,amount\nTurnover,2318400\nRent,41275\n", encoding="utf-8")
    made = [memo(tmp_path / "Memo.docx", ["Turnover of £2,318,400", "Bonus of £77,777"]), photo(tmp_path / "chart.png", ["Turnover by month"])]
    H.new_turn()
    line = H.verify_turn(tmp_path, [str(p) for p in made], [], "Here is the memo.", chat=honest)["line"]
    assert "chart.png" not in line and accused(line), line
