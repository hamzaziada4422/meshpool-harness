"""The reader of the slides' wording reads a line once in a build: a line it has read is not paid for again."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.forge import clarity as C  # noqa: E402


class Client:
    def __init__(self, edits=(), fail=False):
        self.seen, self.edits, self.fail = [], list(edits), fail

    def chat(self, *, model, messages, **kw):
        self.seen.append(messages[-1]["content"])
        if self.fail:
            raise RuntimeError("503")
        return {"choices": [{"message": {"content": json.dumps({"edits": self.edits})}}]}


def _slides():
    return [{"archetype": "bar_takeaway", "title": "Kestrel Ports covers its interest in every year", "bullets": [{"text": "Volumes fall in the second year"}]}]


def test_a_line_that_was_read_is_not_read_again():
    slides, seen, c = _slides(), set(), Client()
    C.review(slides, c, main_model="m", seen=seen)
    assert len(c.seen) == 1
    r = C.review(slides, c, only={0}, main_model="m", seen=seen)
    assert len(c.seen) == 1 and r["checked"] == 0
    slides[0]["title"] = "Kestrel Ports misses its interest in the second year"
    C.review(slides, c, only={0}, main_model="m", seen=seen)
    assert len(c.seen) == 2 and "misses its interest" in c.seen[1] and "Volumes fall" not in c.seen[1]


def test_the_readers_own_wording_is_not_read_again():
    slides, seen = _slides(), set()
    c = Client([{"id": C.lines(slides)[1][0], "text": "Volumes fall in year two"}])
    r = C.review(slides, c, main_model="m", seen=seen)
    assert r["changed"] == 1
    C.review(slides, c, main_model="m", seen=seen)
    assert len(c.seen) == 1


def test_a_line_nobody_could_read_is_still_to_be_read():
    slides, seen, c = _slides(), set(), Client(fail=True)
    C.review(slides, c, main_model="m", seen=seen)
    c.fail, n = False, len(c.seen)
    C.review(slides, c, main_model="m", seen=seen)
    assert len(c.seen) == n + 1
