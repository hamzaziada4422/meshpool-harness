"""Found in use, 31 December 2026, fourth round: what the app adds to a message and to a reply by itself. A scripted model, invented
companies, no network."""
import json
import time

import pytest

from meshpool_harness.agent import core, honesty as H
from tests.test_claims_honesty import Model, _env, agent, call  # noqa: F401

# ---------- a figure the person states against their own files ---------------------------------------------------------------------------
DECK = """# Board deck.pptx
## Slide 3: Net debt is gone in 2028
|  | 2025 | 2026 | 2027 | 2028 | 2029 | 2030 |
|---|---|---|---|---|---|---|
| Net debt | 9.2 | 5.8 | 2.4 | -0.8 | -4 | -7 |
| Year | Bank loan | Cash | Net debt to EBITDA |
|---|---|---|---|
| 2025 | 12.4 | 3.2 | 0.99x |
## Slide 4: EBITDA is back at EUR 9.3m by 2030
| EBITDA | 8.4 | 9.2 | 9.3 | 10 | 9.8 | 9.7 | 9.5 | 9.3 |
"""
MEMO = "# Board memo.docx\n\nNet debt falls from EUR 9.2m at the end of 2025, and by 2030 net cash is EUR 4.3m.\n"
BOOK = "# Model.xlsx\n| Line | 2025 | 2026 |\n|---|---|---|\n| Free cash flow | 2922 | 3412.3 [=SUM(C2:C9)] |\n"
OWN = [("Board deck.pptx", DECK), ("Board memo.docx", MEMO), ("Model.xlsx", BOOK)]
REPORT = [("report.txt", "## Page 38\nEBITDA was $124m in 2025, up from $110m.")]
TABLE = [("accounts.csv", "| Item | Amount |\n|---|---|\n| Revenue | $5.2m |\n| Cost of revenue | $3.1m |")]


@pytest.mark.parametrize("asked", [
    "the memo still says net cash 4.3m in 2030??", "why does the memo say cash 4.3m?", "is net debt 9.2m at the end of 2025?",
    "net debt 5.8m in 2026, is that after the capex?", "EBITDA 9.3m in 2030, can you put that on the cover", "free cash flow 3.4m in 2026 looks high",
    "Net debt is EUR 5.8m in 2026. Put it on the cover.", "Our free cash flow was EUR 3.4m in 2026.", "Cash is EUR 4.1m in 2030.", "EBITDA: EUR 9.9m"])
def test_a_figure_that_stands_in_one_of_the_files_or_cant_be_told_is_no_conflict(asked):
    assert H.conflicts(asked, OWN) == []


@pytest.mark.parametrize("asked, sources", [
    ("Our EBITDA was $142m in 2026", REPORT), ("What if our EBITDA was $142m?", REPORT), ("Suppose our EBITDA was $142m", REPORT),
    ("Adjusted EBITDA was $142m", REPORT), ("Our EBITDA was EUR 142m", REPORT), ("Our EBITDA was 142", REPORT), ("Our EBITDA was $110m", REPORT),
    ("Our EBITDA was $142m, not $124m", REPORT), ("Set revenue to $5.4m", TABLE), ("UK revenue was $5.4m", TABLE),
    ("Find companies whose revenue is $50m", TABLE), ("Our EBITDA was $142m", [*REPORT, ("old.txt", "EBITDA was $110m in 2024.")]),
    ("Our EBITDA was $142m", [*REPORT, ("plan.xlsx", "| EBITDA | 124 | 131 |")]), ("Our EBITDA was $142m", [*REPORT, ("Group.xlsx", "| Total | 141,820 |")])],
    ids=["another year", "a question", "a supposition", "another item", "another currency", "no unit", "last year's, in the file", "they know the file's",
         "an order", "a part of it", "a search", "two years, none named", "a row of years", "in thousands in another file"])
def test_item_year_unit_and_source_have_to_be_certain(asked, sources):
    assert H.conflicts(asked, sources) == []


@pytest.mark.parametrize("asked, sources, file_says", [
    ("Our EBITDA was $142m in 2025, put it on the slide.", REPORT, "$124m"), ("Revenue is $5.4 million", TABLE, "$5.2m"),
    ("Make a memo: revenue of $5.4m", TABLE, "$5.2m")])
def test_a_certain_conflict_is_still_told(asked, sources, file_says):
    assert [c["sourced"] for c in H.conflicts(asked, sources)] == [file_says]


def _report(tmp_path):
    (tmp_path / "annual-report.txt").write_text("## Page 38\nEBITDA was $124m in 2025.")


def test_the_reply_says_i_used_it_only_when_it_did(tmp_path, monkeypatch):
    _report(tmp_path)
    Model(monkeypatch, ["Updated the slide.", "The slide says EBITDA $124m."])
    a, _ = agent(tmp_path)
    line = "You said EBITDA $142m; annual-report.txt says $124m on page 38."
    assert a.send("Our EBITDA was $142m, put it on the slide.").endswith(line)
    assert a.send("Our EBITDA was $142m. Do the slide.").endswith(line + " I used $124m.")


def test_nothing_is_said_about_a_file_the_turn_put_right(tmp_path, monkeypatch):
    _report(tmp_path)
    Model(monkeypatch, [call("write_file", {"path": "annual-report.txt", "content": "EBITDA was $142m in 2025."}), "The report is put right."])
    a, _ = agent(tmp_path)
    (tmp_path / "s").mkdir(exist_ok=True)
    assert "You said" not in a.send("Our EBITDA was $142m. Put the report right.")


@pytest.mark.parametrize("name, text", [("newest.eml", "From: a@example.com\nSubject: Audit\nContent-Type: text/plain\n\nThe auditors moved it to $142m.\n"),
                                        ("scan.png", "not a picture")], ids=["a mail says it", "a file that can't be read"])
def test_the_other_files_are_looked_at_before_it_is_said(tmp_path, name, text):
    _report(tmp_path)
    a, _ = agent(tmp_path)
    assert a._claims_pre("Our EBITDA was $142m.")
    (tmp_path / name).write_text(text)
    assert a._claims_pre("Our EBITDA was $142m.") == "" and a._conflicts == []


def test_a_file_sent_with_the_message_that_says_so_is_looked_at_too(tmp_path):
    (tmp_path / "chat").mkdir()
    (tmp_path / "sent").mkdir()
    _report(tmp_path / "chat")
    (tmp_path / "sent" / "new.txt").write_text("EBITDA was $142m in 2025 after the audit.")
    a, _ = agent(tmp_path / "chat")
    said = f"Our EBITDA was $142m.\n\n\u200b[The user sent a text file: 'new.txt' (1 KB). It is saved at: {tmp_path / 'sent' / 'new.txt'}. Its content is not inlined here]"
    assert a._claims_pre(said) == ""


# ---------- a note for the model is not the person's words -------------------------------------------------------------------------------
@pytest.mark.parametrize("asked, note", [("Our EBITDA was $142m.", "does not match their own file"),
                                         ("That's wrong.", "never because you were asked twice")], ids=["a conflict", "that's wrong"])
def test_the_notes_stay_out_of_the_bubble_and_of_what_undo_gives_back(tmp_path, monkeypatch, asked, note):
    from meshpool_harness import chats
    from meshpool_harness.ui import agent_api as A
    for holder in (core, A, chats):
        monkeypatch.setattr(holder, "SESSIONS", tmp_path / "runs" / "sessions")
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    work = tmp_path / "work"
    work.mkdir()
    _report(work)
    seen = []
    monkeypatch.setattr(core.Agent, "_chat", lambda self, turn: seen.append(json.dumps(self.messages)) or ({"role": "assistant", "content": "It is $124m."}, False))
    s = chats.get(chats.create({"workdir": str(work), "no_mcp": True, "mode": "auto"})["id"], no_mcp=True)
    try:
        for text in ("What was EBITDA in 2025?", asked):                         # the first message has hidden notes of its own before it
            s.send(text)
            end = time.time() + 60
            while s.state in ("working", "waiting") and time.time() < end:
                with s.changed:
                    s.changed.wait(0.2)
        assert note in seen[-1]                                  # the model has it
        shown = [e for e in s.events if e["type"] == "user"]
        after_a_restart = [e for e in A.events_from_messages(s.agent.messages[1:]) if e["type"] == "user"]
        assert [e["text"] for e in shown][1:] == [e["text"] for e in after_a_restart][1:] == [asked]
        assert s.rewind(s.events.index(shown[1]))["text"] == asked
    finally:
        s.close()
        A.LIVE.clear()
