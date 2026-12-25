"""Two states of an Office file compared by their parts: which parts differ at all, and for XML whether they say the same."""
from __future__ import annotations

import io
import zipfile

from lxml import etree


def parts(path) -> dict:
    data = path if isinstance(path, bytes) else open(path, "rb").read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        return {n: z.read(n) for n in z.namelist() if not n.endswith("/")}


def says(data: bytes) -> bytes:
    """An XML part without what does not change its meaning: the order of attributes, the declaration, the prefixes."""
    try:
        return etree.tostring(etree.fromstring(data), method="c14n", exclusive=True)
    except etree.XMLSyntaxError:
        return data


def differs(a, b, exact: bool = False) -> set:
    """The parts that are not the same in both; `exact`: byte for byte."""
    a, b = parts(a), parts(b)
    return {n for n in a.keys() | b.keys() if n not in a or n not in b or
            (a[n] != b[n] if exact else a[n] != b[n] and says(a[n]) != says(b[n]))}
