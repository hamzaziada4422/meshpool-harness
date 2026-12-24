"""A sentence for a person that Python makes, kept with the key and the values it was made from.

A `Said` is its English text, so the model, the logs and every caller that wants a str read it as before. Beside the
text it remembers which parts of it came from a sentence of ui/strings/*.json. The server sends those parts along
(fields), and the page shows the person's language (SAY in ui/i18n.js) without ever reading the English.

    say("read.rows_shown", f"Rows {a:,} to {b:,} of {n:,} are shown.", a=a, b=b, n=n)

A value is a str (a file name, an extension: kept left to right), an int (shown as 1,234), another Said (a sentence or
a counted word inside this one) or a list of these. A key that ends in .one, .two, .few, .many or .other in the strings
is a counted word: the page picks the form for the value n (counted()).

Put texts together with + and join(): an f-string or str() keeps the English only.
"""
from __future__ import annotations


class Said(str):
    """bits: (English text, key or None, values) of each part, in order; () when no part has a key."""

    def __new__(cls, text="", bits=None):
        s = super().__new__(cls, text)
        s.bits = tuple(bits) if bits is not None else getattr(text, "bits", ())
        return s

    def __add__(self, other):
        return Said(str(self) + str(other), _bits(self) + _bits(other)) if isinstance(other, str) else NotImplemented

    def __radd__(self, other):
        return Said(str(other) + str(self), _bits(other) + _bits(self)) if isinstance(other, str) else NotImplemented

    def __getitem__(self, k):
        """A slice keeps the sentences that are whole in it; one that is cut goes on as its English text."""
        text = str(self)[k]
        if not isinstance(k, slice) or k.step not in (None, 1) or not self.bits:
            return text
        a, b, _ = k.indices(len(self))
        out, at = [], 0
        for t, key, v in self.bits:
            lo, hi = max(a - at, 0), min(b - at, len(t))
            if lo < hi:
                out.append((t, key, v) if hi - lo == len(t) else (t[lo:hi], None, None))
            at += len(t)
        return Said(text, out)

    def lstrip(self, chars=None):
        return self[len(self) - len(str(self).lstrip(chars)):]

    def rstrip(self, chars=None):
        return self[:len(str(self).rstrip(chars))]

    def strip(self, chars=None):
        return self.lstrip(chars).rstrip(chars)

    def removeprefix(self, prefix):
        return self[len(prefix):] if prefix and self.startswith(prefix) else self


def _bits(x: str) -> tuple:
    return getattr(x, "bits", ()) or (((str(x), None, None),) if x else ())


def say(key: str, text: str, **values) -> Said:
    return Said(text, [(str(text), key, values)])


def counted(key: str, n: int, one: str, more: str = "") -> Said:
    """A number with its word: counted("read.rows", 1000, "row") is "1,000 rows", and any number of rows in Arabic."""
    return say(key, f"{n:,} {one if n == 1 else more or one + 's'}", n=n)


def join(sep: str, parts) -> Said:
    text, bits = [], []
    for i, p in enumerate(parts):
        text.append(str(p))
        bits += (_bits(sep) if i else ()) + _bits(p)
    return Said(str(sep).join(text), bits)


def _value(v):
    if isinstance(v, Said) and v.bits:
        return {"say": wire(v)}
    return [_value(x) for x in v] if isinstance(v, (list, tuple)) else v if isinstance(v, int) else str(v)


def wire(x: str) -> list | None:
    """The parts of a text as the page takes them: a str as it is, or [key, values]. None when no part has a key."""
    out = []
    for text, key, v in getattr(x, "bits", ()):
        if key:
            out.append([key, {k: _value(y) for k, y in v.items()}])
        elif out and isinstance(out[-1], str):
            out[-1] += text
        else:
            out.append(text)
    return out if any(not isinstance(p, str) for p in out) else None


def fields(name: str, text: str) -> dict:
    """{"note": the English text, "note_say": its parts} for an answer to the page; the first alone without a key."""
    parts = wire(text)
    return {name: str(text)} | ({name + "_say": parts} if parts else {})


def error(e: BaseException, name: str = "error") -> dict:
    """fields() for the sentence an exception was raised with."""
    return fields(name, e.args[0] if len(e.args) == 1 and isinstance(e.args[0], str) else str(e))
