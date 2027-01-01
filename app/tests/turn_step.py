"""For tests with a stand-in model: a file is a turn's when a step of the turn wrote it (meshpool_harness/turn_steps.py)."""
import contextlib


@contextlib.contextmanager
def step(agent, *said):
    """What is written in here is written by a step of the agent's running turn, as by a command of a real model."""
    book, sid = agent._book, object()
    book.begin(sid, *said)
    try:
        yield
    finally:
        book.end(sid)


def made_in_turn(agent, write) -> None:
    """A step of the agent's next turn, before its first model call, writes the file."""
    inner = agent._turn_inner

    def turn(*a, **k):
        agent._turn_inner = inner
        with step(agent):
            write()
        return inner(*a, **k)
    agent._turn_inner = turn
