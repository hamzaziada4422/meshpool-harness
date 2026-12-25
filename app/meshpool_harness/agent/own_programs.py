"""The programs an agent wrote in this chat, and which of them a command runs.

A deck made in code is held when the code stands in the command (core._slide_by_hand). Written into a file first and run
after, it is the same deck, so what a command runs is followed to the file: by its name, as a module, from another folder,
through a shell script, through an import, under a new name. Only a file the agent made counts, and not one that a message
asked for: the person's own program runs."""
from __future__ import annotations

import os
import re

_RUNNER = re.compile(r"(?:python|pypy|ipython|py|node|deno|bun|tsx|ts-node|npx|uv|poetry|pipenv|bash|sh|zsh|dash|source|\.)[\d.]*")
_BIG = 400_000


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(_BIG)
    except (OSError, ValueError):
        return ""


def note(made: dict, created, asked: str, root) -> None:
    """After a file was written: what the agent made, with its text now (None for a program that was asked for).
    created: every file it made in this chat."""
    from meshpool_harness.office_intent import program_asked
    for p in created:
        p = os.path.realpath(os.path.join(str(root), p))
        if p not in made and os.path.isfile(p):
            made[p] = None if program_asked(asked, os.path.basename(p)) else ""
        if made.get(p) is not None:
            made[p] = _read(p) or made[p]


def _uses(text: str, made: dict, names: bool) -> list[str]:
    """The made files a program's text brings in: imported by their stem, or (names) started by their name."""
    return [p for p in made if re.search(rf"\b(?:import|from|require)\b[^\n;]*\b{re.escape(os.path.splitext(os.path.basename(p))[0])}\b", text)
            or names and os.path.basename(p) in text]


def _started(text: str, made: dict, folder: str) -> list[str]:
    """The files the commands of a shell text start, in the folders it goes to."""
    from meshpool_harness.agent import core as A
    out, bases, moved, inline = [], [folder], {}, False

    def find(word: str) -> str:
        word = re.sub(r"^\$(?:PWD|\{PWD\})/|^\$\(pwd\)/", "", word)
        for b in reversed(bases):
            p = os.path.realpath(os.path.join(b, word))
            if p in moved or p in made or os.path.isfile(p):
                return moved.get(p, p)
        return ""
    for line in [x for t in [text, *A._inner_scripts(text)] for x in t.replace("\\\n", " ").split("\n")]:
        words: list[str] = []
        for tok in [*A._tokens(line), ";"]:
            if not re.fullmatch(r"[;&|()]+", tok):
                words += [] if not words and tok in ("do", "then", "else", "!", "{") else [tok]
                continue
            for w in A._unwrap(words) if words else ():
                name = A._word0(w[0])
                if name == "cd" and len(w) > 1:
                    bases.append(os.path.join(bases[-1], w[1]))
                elif name in ("cp", "mv") and len(w) > 2 and find(w[-2]):
                    to = os.path.join(bases[-1], w[-1])
                    moved[os.path.realpath(os.path.join(to, os.path.basename(w[-2])) if os.path.isdir(to) else to)] = find(w[-2])
                elif _RUNNER.fullmatch(name):
                    for i, x in enumerate(w[1:], 1):
                        if x == "-m" and i + 1 < len(w):
                            mod = w[i + 1].replace(".", "/")
                            out += [f for f in (find(mod + ".py"), find(mod + "/__main__.py")) if f]
                            break
                        if x in ("-", "-c", "-e", "<<"):
                            inline = True
                            break
                        if not x.startswith("-") and find(x):
                            out.append(find(x))
                            break
                elif "/" in w[0] and find(w[0]):
                    out.append(find(w[0]))
            words = []
    return out + (_uses(text, made, False) if inline else [])


def code_run(command: str, made: dict, root) -> str:
    """The text of the agent's own programs this command runs, "" when it runs none."""
    todo, seen, code = _started(command, made, str(root)) if any(made.values()) else [], set(), []
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        text = _read(p) or made.get(p) or ""
        if made.get(p) or p not in made and text and text in made.values():     # its own, or a copy under another name
            code.append(text)
        todo += _started(text, made, str(root)) if p.endswith((".sh", ".bash")) else _uses(text, made, True)
    return "\n".join(code)
