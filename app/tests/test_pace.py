from meshpool_harness import pace as P


def test_quick_questions_and_quick_research():
    for t in ("What's the capital of France?", "Do some quick research and tell me which CRM small agencies use",
              "Explain what a REST API is in two sentences.", "Compare Notion and Asana for my team",
              "give me 3 name ideas for a coffee shop"):
        assert P.classify(t) == "quick", t


def test_jobs_and_deep_requests_keep_full_effort():
    for t in ("Write a project proposal as a Word document", "fix the failing test in calc.py",
              "Build a revenue model in Excel", "create a landing page for my bakery", "hi"):
        assert P.classify(t) == "normal", t
    assert P.classify("Do a deep research report on the EV battery market") == "deep"
    assert P.classify("What is this?", has_files=True) == "normal"


def test_ci_and_build_problems_are_never_a_quick_answer():
    """Owner, Dec 2026: "why is CI failing?" got the quick budget (3 rounds, 25 s, "do not change files") and stopped
    before it had read a log."""
    for t in ("why is CI failing?", "CI is failing, can you look?", "what is wrong with our CI pipeline?",
              "why does npm ci fail in the workflow", "the docker build breaks, why?", "why does the deploy crash?",
              "can you check the GitHub Actions run?", "lint fails on main"):
        assert P.classify(t) == "normal", t


def test_note_is_hidden_in_the_chat():
    assert P.NOTE.startswith("\n\n​")


def test_a_pasted_zero_width_space_is_user_text_not_a_note():
    # text pasted from the web often carries ​: only the exact "\n\n​" separator starts a hidden note
    assert P.classify("Can you​ write a project proposal as a Word document") == "normal"
    assert P.classify("What's the capital of France?" + P.NOTE) == "quick"
    assert P.classify("hi\n\n​Write a project proposal as a Word document") == "normal"


def test_a_short_question_in_a_chat_with_files_is_about_that_work(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    from meshpool_harness.ui import agent_api as A
    s = A.Session.__new__(A.Session)
    s.id, s.workdir = "abc123", str(tmp_path / "elsewhere")
    monkeypatch.setattr(A.Session, "attachments_dir", lambda self: tmp_path / "up")
    assert P.classify("lindiwe says cover everything. should we?") == "quick" and not s._about_files()
    (tmp_path / "up").mkdir()
    assert not s._about_files()
    (tmp_path / "up" / "policy.docx").write_bytes(b"x")
    assert s._about_files()
