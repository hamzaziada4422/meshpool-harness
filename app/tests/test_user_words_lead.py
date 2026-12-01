"""Owner, Dec 2026: "the prompt is the main driver and it kept ignoring it". The slides engine planned the deck from the
agent's wording of the request and used the user's own words only for units. Now the user's words lead the brief, the
newest message first, and an outside agent's chat (Hermes, Pi, Codex) passes them on too."""
from engines.forge import units as UN
from engines.forge.brief import slide_count


def test_the_newest_message_comes_first():
    out = UN.latest_first(["make a 10 slide deck on our market", "", "make it one slide, no gray text"])
    assert out.startswith("Latest message:\nmake it one slide, no gray text")
    assert out.index("Earlier messages:") < out.index("make a 10 slide deck")
    assert UN.latest_first([]) == "" and UN.latest_first(["only one"]) == "Latest message:\nonly one"


def test_the_users_words_lead_the_brief_and_win():
    agent = "Build a 10 slide deck on the TAM with charts"
    words = UN.latest_first(["One slide only. Use our blue #1F4E79, no gray text."])
    led = UN.lead_with_user_words(agent, words)
    assert led.startswith("The user's own words") and led.index("One slide only") < led.index(agent)
    assert slide_count(UN.latest_of(words)) == 1                   # the user's count, read from the latest message
    assert UN.lead_with_user_words(agent, "") == agent
    assert UN.lead_with_user_words(led, words) == led              # never twice


def test_the_engine_builds_from_the_users_words(monkeypatch, tmp_path):
    from engines.forge import engine as E
    seen = {}

    import engines.forge.brief as BR

    def complete(task, attached=None, fields=None):
        seen["task"], seen["slides"] = task, (fields or {}).get("slides")
        raise RuntimeError("stop here")
    monkeypatch.setattr(BR, "complete", complete)
    task = UN.with_user_words("Build a 10 slide deck on the TAM", UN.latest_first(["just one slide on the TAM"]))
    try:
        E.solve(task, workdir=str(tmp_path), task_id="t1")
    except RuntimeError:
        pass
    assert "just one slide on the TAM" in seen.get("task", "") and seen["task"].startswith("The user's own words")
    assert seen.get("slides") == 1                                 # the user's one slide, not the agent's 10


def test_an_outside_agents_chat_passes_the_words_to_the_office_server(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    from meshpool_harness.harnesses import acp
    f = tmp_path / "asked.txt"
    f.write_text(UN.latest_first(["make it one slide"]), encoding="utf-8")
    monkeypatch.setenv("MESHPOOL_ASKED_FILE", str(f))
    assert O._asked_file().startswith("Latest message:\nmake it one slide")
    monkeypatch.delenv("MESHPOOL_ASKED_FILE")
    assert O._asked_file() == ""
    assert acp.asked_file("c1").name == "asked.txt" and acp.asked_file("c1").parent.name == "c1"
