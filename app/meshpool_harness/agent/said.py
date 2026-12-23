"""One line in the reply that says what changed in a file, when the model's own words do not.

"Change the sign-off to Omar" was done and the reply was "Done.": the person had to open the file to see what was done
to it. The edit tools give each change in words (office_mcp_server.SAID); a text file's change is read from what Undo
keeps. A reply that already tells it is left alone. When no edit went through and the reply does not say so, it is said."""
from __future__ import annotations

import json
import re
from pathlib import Path

LINE = re.compile(r"What changed, in words:\s*(.+)")
_WORD = re.compile(r"[^\W_]{3,}|\d+(?:[.,]\d+)*")
_QUOTED = re.compile(r'"((?:[^"]|(?<=\w)"(?=\w))*)"')
_PLAIN = set("the and for are was now not you your has have had with from this that its into out took added put done file "
             "changed change updated update page paragraph row column sheet table end".split())
_NOT = re.compile(r"\b(?:not|no|unable|failed|cannot|could ?n.?t|did ?n.?t|was ?n.?t|can.?t|nothing)\b|\u0644\u0645|\u0644\u0627 |\u062a\u0639\u0630\u0631", re.I)
_ARABIC = re.compile(r"[\u0600-\u06ff]")
_TEXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".html", ".htm", ".json", ".yaml", ".yml", ".css", ".xml", ".ini", ".srt"}
_MOST = 3                                                    # files named in one reply


def note(agent, short: str, c: dict, out) -> None:
    """Keep what an edit tool said it changed, by file; called after each tool call."""
    book = agent.__dict__.setdefault("_said", {})
    if short in ("apply_patch", "edit_file", "write_file") and re.match(r"\s*(?:ERROR|Failed)", str(out or "")):
        asked = str((c.get("function") or {}).get("arguments") or "").replace("\\n", "\n")
        for name in re.findall(r"\*\*\* Update File: (.+)|\"path\": *\"([^\"]+)", asked):
            if Path("".join(name).strip()).suffix.lower() in _TEXT:
                book.setdefault(Path("".join(name).strip()).name, [])
        return
    if short not in ("edit_office_file", "write_cells", "add_table", "add_chart"):
        return
    try:
        args = json.loads((c.get("function") or {}).get("arguments") or "{}")
    except (ValueError, TypeError):
        return
    text = str(out or "")
    asked = Path(str((args if isinstance(args, dict) else {}).get("path") or "")).name
    m, did = LINE.search(text), re.search(r"(?:Changed|Saved(?: a copy)?:?)\s+(.+?\.(?:docx|xlsx|xlsm|pdf))\b", text)
    name = Path(did.group(1)).name if did else asked
    if m:
        book.setdefault(name, []).append(m.group(1).strip().rstrip("."))
    elif "Did not change" in text and asked:
        book.setdefault(asked, [])


def _words(text: str) -> set:
    return {w.casefold() for w in _WORD.findall(text)} - _PLAIN


def tells(reply: str, change: str, name: str) -> bool:
    """Whether the reply already says the change: it has the new words, or a word of what is different."""
    got = _words(reply)
    out = False
    for m in _QUOTED.finditer(change):
        w = _words(m.group(1)) - _words(Path(name).stem)
        out = out or bool(w & got)
    return out if _QUOTED.search(change) else len(got) >= 6 or bool(_words(change) & got)


def _says_no(reply: str) -> bool:
    """The reply says something was not done. The note that figures could not be checked is about something else."""
    return any(_NOT.search(x) and not re.search(r"\bcheck", x, re.I) for x in re.split(r"(?<=[.!?\u061f])\s+|\n+", reply or ""))


def text_change(old: str, new: str) -> str:
    """The first change between two versions of a text file, in words; "" when they read the same."""
    import difflib

    from meshpool_harness import textmatch as TM
    from meshpool_harness.agent.word_edit import _short
    a, b = old.splitlines(), new.splitlines()
    runs = [x for x in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if x[0] != "equal"]
    if not runs:
        return ""
    said = []
    for _tag, i, j, k, n in runs[:2]:
        was, now = " ".join(a[i:j]).strip(), " ".join(b[k:n]).strip()
        parts = TM.pieces(was, now) if was and now else []
        if len(parts) == 1 and was[parts[0][0]:parts[0][1]].strip() and parts[0][2].strip():
            was, now = was[parts[0][0]:parts[0][1]].strip(), parts[0][2].strip()
        if was or now:
            said.append(f'added "{_short(now, 70)}"' if not was else f'took out "{_short(was, 70)}"' if not now else
                        f'"{_short(was, 70)}" is now "{_short(now, 70)}"')
    more = len(runs) - 2
    return "; ".join(said) + (f"; and {more} more place{'s' if more > 1 else ''}" if more > 0 and said else "")


def _touched(agent) -> set:
    """Names of the files the open turn changed by any means: a script may do what the edit tool could not."""
    from meshpool_harness import checkpoints as CP
    cp = getattr(agent, "checkpoint", None)
    t = cp._open_turn() if cp is not None else None
    out = set()
    for rel, value in (cp._pre_post(t, live=True)[0].items() if t else ()):
        p = cp.root / rel
        if p.is_file() and (not CP._hashed(value) or CP._hash_file(p) != CP._hashed(value)):
            out.add(p.name)
    return out


def _text_files(agent) -> dict:
    """{name: change in words} for the text files the open turn changed and did not make, from the chat's checkpoint."""
    from meshpool_harness import checkpoints as CP
    from meshpool_harness.docread import decode_text
    cp = getattr(agent, "checkpoint", None)
    t = cp._open_turn() if cp is not None else None
    if not t:
        return {}
    out = {}
    for rel, value in cp._pre_post(t, live=True)[0].items():
        p = cp.root / rel
        if p.suffix.lower() not in _TEXT or not CP._stored(value) or not p.is_file() or p.stat().st_size > 400_000 or \
                ".meshpool" in p.parts:
            continue
        said = text_change(decode_text(cp._get(CP._sha(value))), decode_text(p.read_bytes()))
        if said:
            out[p.name] = said
    return out


_AR = ((re.compile(r'"([^"]*)" is now "([^"]*)"'), "\u00ab\\1\u00bb \u0623\u0635\u0628\u062d \u00ab\\2\u00bb"),
       (re.compile(r'added "([^"]*)"'), "\u0623\u0636\u0641\u062a \u00ab\\1\u00bb"),
       (re.compile(r'took out "([^"]*)"'), "\u062d\u0630\u0641\u062a \u00ab\\1\u00bb"))


def _line(name: str, change: str, arabic: bool) -> str:
    if not arabic:
        return f"{name}: {change}." if change else f"{name} was not changed."
    if not change:
        return f"\u0644\u0645 \u064a\u062a\u063a\u064a\u0631 \u0627\u0644\u0645\u0644\u0641 {name}."
    for pat, to in _AR:
        change = pat.sub(to, change)
    rest = re.sub("\u00ab[^\u00bb]*\u00bb", "", change)
    return f"\u200f{name}: {change}." if not re.search(r"[a-z]{3}", rest) else f"\u0639\u062f\u0651\u0644\u062a \u0627\u0644\u0645\u0644\u0641 {name}."


def lines(agent, reply: str) -> str:
    """What to add under the reply, or ""."""
    book = dict(getattr(agent, "_said", None) or {})
    changes = {n: "; ".join(dict.fromkeys(v)) for n, v in book.items()}
    if getattr(agent, "profile", "") == "work":
        for n, change in _text_files(agent).items():
            changes[n] = changes.get(n) or change
    if "" in changes.values():
        done = _touched(agent)
        changes = {n: change for n, change in changes.items() if change or n not in done}
    arabic = bool(_ARABIC.search(reply or "") or _ARABIC.search(str(getattr(agent, "_asked_text", "") or "")))
    out = []
    for name, change in list(changes.items())[:_MOST]:
        if change and not tells(reply, change, name) or not change and not _says_no(reply):
            out.append(_line(name, change if len(change) <= 400 else change[:397].rstrip() + "...", arabic))
    return "\n".join(out)
