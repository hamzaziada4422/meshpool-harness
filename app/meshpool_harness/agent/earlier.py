"""read_document{version}: a file as it was before this chat changed it, from what Undo keeps.

"Put back the old intro" two changes later: Undo would take the later change along, and the model no longer has the old
words. Version 1 is the file before this chat's last change to it, 2 the one before that. It only reads: the old file
goes into a temporary folder and is read there."""
from __future__ import annotations

import tempfile
from pathlib import Path


def versions(cp, name: str) -> tuple[str | None, list]:
    """(the file's path in the project, [(message that changed it, its contents before) ...], newest first). A value
    of None: that turn made the file."""
    from meshpool_harness import checkpoints as CP
    rel = CP._rel_in_root(cp.root, name)
    out = []
    for t in reversed(cp._load()["turns"]):
        try:
            pre, post = cp._pre_post(t, live=True)
        except ValueError:                                   # a damaged record: the turns before it still count
            continue
        keys = set(pre) | set(post)
        if rel not in keys and not out:                       # "Proposal.docx" for a file one folder down
            same = [k for k in keys if Path(k).name.casefold() == Path(str(name)).name.casefold()]
            rel = same[0] if len(same) == 1 and not (rel and (cp.root / rel).is_file()) else rel
        if rel in keys and not CP._same(pre.get(rel), post.get(rel)):
            out.append((str(t.get("title") or ""), pre.get(rel)))
    return rel, out


def read(cp, args: dict) -> str | None:
    """The answer to a read_document call that asks for an earlier version; None when it asks for none."""
    want = args.get("version")
    if want in (None, "", 0, "0", "current", "latest"):
        return None
    try:
        n = abs(int(want))
    except (TypeError, ValueError):
        return "`version` is a number: 1 is the file before this chat's last change to it, 2 the one before that."
    name = str(args.get("path") or "")
    if cp is None:
        return "There are no earlier versions here: Undo is off in this chat."
    rel, found = versions(cp, name)
    if not found:
        return f"This chat has not changed {Path(name).name}, so there is no earlier version of it."
    if n > len(found):
        return f"This chat changed {Path(name).name} {len(found)} time(s): version goes from 1 to {len(found)}."
    title, value = found[n - 1]
    from meshpool_harness import checkpoints as CP
    if value is None:
        return f"{Path(name).name} did not exist before that change: this chat made it."
    if not CP._stored(value):
        return f"No copy of {Path(name).name} was kept from before that change."
    try:
        data = cp._get(CP._sha(value))
    except CP.MissingObject:
        return f"The kept copy of {Path(name).name} from before that change is gone."
    from meshpool_harness import docread
    with tempfile.TemporaryDirectory(prefix="mh-earlier-") as d:
        p = Path(d) / Path(rel).name
        p.write_bytes(data)
        more = {k: args[k] for k in ("sheet", "pages") if args.get(k)}
        ref = str(args.get("range") or "").strip()
        try:
            text = docread.xlsx_range(p, ref, args.get("sheet")) if ref and p.suffix.lower() in (".xlsx", ".xlsm") \
                else docread.extract(p, **more)
        except Exception as e:  # noqa: BLE001 - an old file a reader cannot open: said, never a crash
            return f"Could not read the earlier {Path(name).name}: {e}"
    head = (f"{Path(name).name} as it was before the change asked for with \"{title[:80]}\" (version {n} of "
            f"{len(found)}). The file itself is as it is now: to put words back, change them in it.\n\n")
    return head + str(text)
