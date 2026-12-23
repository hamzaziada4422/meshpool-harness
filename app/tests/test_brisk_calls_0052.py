"""0.0.52: a build waited two to four minutes per step for a model that thought ten times longer than it wrote."""
from engines.forge import timeline as T


class _Client:
    def __init__(self):
        self.got = []

    def chat(self, **kw):
        self.got.append(kw)
        return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {}}


def _ask(content="Write the slide", model="deepseek-v4.1-flash", task="t-c1"):
    c, msgs = _Client(), [{"role": "system", "content": "s"}, {"role": "user", "content": content}]
    T.GuardedClient(c).chat(model=model, messages=msgs, task_id=task)
    assert msgs[-1]["content"] == content                       # the caller's own message is not changed
    return c.got[0]["messages"]


def test_every_call_of_a_build_asks_for_short_thinking():
    sent = _ask()
    assert sent[0]["content"] == "s" and sent[-1]["content"].startswith("Write the slide\n\nWork fast. Think in at most 120 words")
    assert "at most 250 words" in _ask(task="t-story")[-1]["content"]
    page = _ask([{"type": "image_url", "image_url": {"url": "x"}}])[-1]["content"]
    assert len(page) == 2 and page[1]["text"].startswith("Work fast.")


def test_a_model_with_its_own_setting_is_asked_as_before(monkeypatch):
    assert _ask(model="claude-x")[-1]["content"] == "Write the slide"
    monkeypatch.setenv("MH_DECK_BRISK", "0")
    assert _ask()[-1]["content"] == "Write the slide"
