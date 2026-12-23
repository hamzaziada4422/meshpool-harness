"""Stress run "vague" ("can u make me some slides for my team meeting about our Q3 priorities"): 30 minutes, three
deck builds and two decks for one ask. Each fault that drove the loop is pinned here."""
import json
import threading
import time

from meshpool_harness import office_finish as OF
from meshpool_harness.agent import office_jobs as OJ
from meshpool_harness.agent import office_mcp_server as S
from meshpool_harness.agent.core import _announces_action, offers_instead
from meshpool_harness.core import deliver as DL


def test_a_name_with_spaces_and_a_number_is_found_on_disk(tmp_path):
    (tmp_path / "Q3 Priorities - Team Meeting (2).pptx").write_bytes(b"x" * 10)
    for reply in ("Your deck is saved as **Q3 Priorities - Team Meeting (2).pptx**, ten slides.",
                  "I saved Q3 Priorities - Team Meeting (2).pptx in your folder."):
        assert DL.claims_missing(reply, tmp_path, []) == []
    assert DL.claimed_files("Saved as **Team Meeting (2).pptx**.") == ["Team Meeting (2).pptx"]
    assert DL.claimed_files("I saved sales_2025_clean.xlsx.") == ["sales_2025_clean.xlsx"]
    assert DL.claims_missing("I saved Plan (3).pptx.", tmp_path, []) == ["Plan (3).pptx"]


def test_a_rebuild_replaces_the_chats_own_deck(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setattr(S, "_scope", lambda: "chat-vague")
    first = tmp_path / "Q3 Priorities.pptx"
    first.write_bytes(b"old")
    monkeypatch.setattr(OJ, "engine_made", lambda p, scope="", limit=200: str(p).endswith("Q3 Priorities.pptx"))
    out = tmp_path / "job"
    out.mkdir()
    (out / "deck.pptx").write_bytes(b"new")
    jid = "vague2"
    OJ.JOBS[jid] = {"engine": "slides", "out": out, "done": True, "result": {"ok": True, "steps": []},
                    "inputs": set(), "started": 0, "event": threading.Event(), "scope": "chat-vague"}
    S.SAVE_AS[jid] = "Q3 Priorities.pptx"
    try:
        S._report(jid)
        assert first.read_bytes() == b"new"
        assert not (tmp_path / "Q3 Priorities (2).pptx").exists()
    finally:
        OJ.JOBS.pop(jid, None)
        S.SAVE_AS.pop(jid, None)


def test_a_users_own_file_is_still_never_replaced(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setattr(S, "_scope", lambda: "chat-vague")
    monkeypatch.setattr(OJ, "engine_made", lambda p, scope="", limit=200: False)
    (tmp_path / "Q3 Priorities.pptx").write_bytes(b"user")
    assert S._own_target("Q3 Priorities.pptx", ".pptx") is None


def test_note_delivered_records_the_renamed_file(tmp_path):
    out = tmp_path / "job"
    out.mkdir()
    named = tmp_path / "Q3 Priorities.pptx"
    named.write_bytes(b"x")
    OJ.JOBS["nd"] = {"engine": "slides", "out": out, "saved_as": str(named), "delivered": [str(named)], "scope": "c"}
    try:
        OJ.note_delivered("nd")
        assert str(named.resolve()) in OJ.JOBS["nd"]["delivered_sha"]
        assert OJ._own_earlier(named, "c")
    finally:
        OJ.JOBS.pop("nd", None)


def _job(root, scope, deck, started):
    d = OJ.scratch_root(scope) / f"20261210-151308-slides-{int(started)}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "job.json").write_text(json.dumps({"engine": "slides", "started": started}))
    (d / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))


def test_engine_built_since_only_counts_this_turns_jobs(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_RUNS_DIR", str(tmp_path / "runs"))
    from meshpool_harness import config as C
    monkeypatch.setattr(C, "runs_dir", lambda: tmp_path / "runs")
    deck = tmp_path / "Q3.pptx"
    deck.write_bytes(b"x")
    now = time.time()
    _job(tmp_path, "chat1", deck, now - 3600)
    assert not OJ.engine_built_since(deck, "chat1", now)
    _job(tmp_path, "chat1", deck, now + 5)
    assert OJ.engine_built_since(deck, "chat1", now)
    assert not OJ.engine_built_since(deck, "other", now)


def test_the_gate_reports_an_engine_deck_instead_of_sending_it_back():
    fail = {"rule": "P20", "scope": "content", "message": "Slide 2: 20% of the body is one empty block."}
    cut = {"rule": "P5", "scope": "content", "message": "Slide 3: text runs past its box."}
    rep = {"files": [{"file": "Q3.pptx", "tool": "check_deck", "fails": [fail, cut], "unchecked": [], "error": "",
                      "engine_built": True}]}
    assert OF.fix_message(rep, 1) == ""
    assert OF.answer_note(rep) == "Some text on the slides of Q3.pptx runs past its box."
    rep["files"][0]["engine_built"] = False
    assert "Before you finish" in OF.fix_message(rep, 1)


def test_asking_for_facts_only_the_user_has_is_not_an_offer():
    assert offers_instead("Done.\n\nThe priorities are placeholders, so shall I swap in your actual priorities?") == ""
    assert offers_instead("Done.\n\nWant me to add a chart?")


def test_say_the_word_is_not_a_promise_to_act():
    assert not _announces_action("It reads correctly; say the word and I'll rebuild it fresh.\n\nSo tell me the four "
                                 "priorities and their owners and I'll put them in.")
    assert _announces_action("I'll check the folder and read the deck.")


def test_a_second_save_for_the_same_ask_replaces_the_first(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setattr(S, "_scope", lambda: "chat-memo")
    monkeypatch.setattr(S._CALL, "asked", "Write a memo to staff about hybrid work", raising=False)
    md = "# Hybrid work\\n\\nWe are moving to three days in the office from 1 February.\\n"
    S.make_document(md, "Hybrid Work Policy Memo.docx")
    S.make_document(md + "\\nMore.\\n", "Hybrid Work Policy Memo.docx")
    assert sorted(p.name for p in tmp_path.glob("*.docx")) == ["Hybrid Work Policy Memo.docx"]
    monkeypatch.setattr(S._CALL, "asked", "Now a second memo, about parking", raising=False)
    S.make_document(md, "Hybrid Work Policy Memo.docx")                 # another ask: the first file is kept
    assert len(list(tmp_path.glob("*.docx"))) == 2


def test_memo_routing_lines_are_not_the_opening(tmp_path):
    import docx

    from engines.review import doc_md as D
    d = docx.Document()
    d.add_heading("New Hybrid Work Policy", 0)
    d.add_heading("MEMORANDUM", 1)
    for line in ("To: All Staff", "From: Management", "Date: 10 December 2026", "Subject: Hybrid work"):
        d.add_paragraph(line)
    d.add_paragraph("We are moving to hybrid working: from 1 February 2027 everyone works three days a week in the "
                    "office. Please agree your weekly pattern with your manager by 16 January 2027. " * 3)
    d.add_heading("What happens next", 2)
    d.add_paragraph("Managers confirm each team's rota with Facilities by 23 January 2027. " * 3)
    p = tmp_path / "memo.docx"
    d.save(p)
    r = D.grade(str(p), request="Write a one-page memo to staff announcing our new hybrid work policy")
    assert not {"W2", "W13"} & {x["rule"] for x in r["fails"]}
