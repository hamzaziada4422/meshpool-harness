"""A chat's title never comes from the hidden notes meshpool adds after the user's words (the date line, Full access,
resume notes). "hi" used to be titled "Today is Friday 04 December 2026..." because the greeting was joined with the
next line, which was the hidden date block."""
import pytest

DATE = "\n\n​Today is Friday 04 December 2026, 08:17 local time."


@pytest.mark.parametrize("msg,want", [
    ("hi" + DATE, "hi"),
    ("Hello!" + DATE, "Hello!"),
    ("Hello!\n\nplease summarise X" + DATE, "Hello! please summarise X"),
    ("hello" + DATE + "\n\n​[meshpool] Full access is on: do not check in.", "hello"),
    ("Summarise the Q3 report" + DATE + "\n\n​[meshpool] Your previous turn was cut off.", "Summarise the Q3 report"),
])
def test_title_ignores_hidden_notes(tmp_path, msg, want):
    from meshpool_harness.agent.core import Agent
    from test_agent_robustness import _script
    a = Agent(str(tmp_path), mode="auto")
    _script(a, [{"role": "assistant", "content": "Done."}])
    a.send(msg)
    assert a.title == want
    assert "Today is" not in a.title and "meshpool" not in a.title and "​" not in a.title


def test_greeting_only_chat_is_named_from_the_reply():
    from meshpool_harness.ui.agent_api import reply_title, thin_message
    assert thin_message("hi" + DATE) and thin_message("Hello!")
    assert reply_title("Hello!", "# Quarterly report help\n\nHello! I can help.") == "Quarterly report help"
    assert reply_title("hi", "Hello! I can read your files and build decks. What would you like to do?") \
        == "I can read your files and build decks"
