"""Damage a valid reply or set of arguments the way models do. Shared by the 0.0.52 tests of malformed input."""
import copy
import json

JUNK = (None, 0, -3.5, True, "", "x", "12%", "$4.2bn", [], {}, [None], [1, 2], [[1], [2]], {"text": "t"}, {"value": 3},
        [{"text": "a"}, 3, None], "word " * 3000, 1e18, float("nan"), float("inf"), 10 ** 30, "a\x00\x0bb", "\ud800",
        "=1+1", {"a": {"b": [1]}})
REPLIES = (None, {}, {"choices": []}, {"choices": None}, {"choices": [None]}, {"choices": [{"message": None}]},
           {"choices": [{"message": {"content": None}}]}, {"error": {"message": "overloaded"}})


def spots(x):
    out = []
    for k, v in x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ():
        out += [(x, k)] + spots(v)
    return out


def damage(value, rnd):
    value = copy.deepcopy(value)
    for _ in range(rnd.choice((1, 1, 2, 3))):
        found = spots(value)
        if not found:
            break
        box, k = rnd.choice(found)
        how = rnd.random()
        if how < 0.7:
            box[k] = copy.deepcopy(rnd.choice(JUNK))
        elif how < 0.8 and isinstance(box, dict):
            box.pop(k)
        elif how < 0.9:
            box[k] = [box[k]]
        else:
            box[k] = {"value": box[k]}
    return value


def as_text(value, rnd):
    t, how = json.dumps(value), rnd.random()
    return (t if how < 0.75 else t[:rnd.randrange(len(t) + 1)] if how < 0.8 else "" if how < 0.84
            else f"Here it is:\n```json\n{t}\n```\nSay {{if}} it helps." if how < 0.89 else json.dumps([value])
            if how < 0.92 else t[:-1] + ",}" if how < 0.95 else t + t if how < 0.98 else "I cannot do that.")


class Client:
    """A model whose every answer is damaged. `answer(messages)` gives the valid one."""

    def __init__(self, answer, rnd):
        self.answer, self.rnd, self.said = answer, rnd, []

    def chat(self, *, model=None, messages=(), **kw):
        how = self.rnd.random()
        if how < 0.05:
            return copy.deepcopy(self.rnd.choice(REPLIES))
        if how < 0.07:
            raise ConnectionError("connection dropped")
        self.said.append(as_text(damage(self.answer(messages), self.rnd), self.rnd))
        return {"choices": [{"message": {"content": self.said[-1]}}], "usage": {}}


class Says:
    """A model that gives these replies in turn (text, or an object), then the last one again."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), 0

    def chat(self, **kw):
        r = self.replies[min(self.calls, len(self.replies) - 1)]
        self.calls += 1
        return {"choices": [{"message": {"content": r if isinstance(r, str) else json.dumps(r)}}]}
