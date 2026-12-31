"""What counts as repeating oneself: small facts about a call and its answer for the loop guards (agent_guards.py).

A loop is a call that can bring nothing new. These are not loops: a key pressed again, a row added again, an inbox
looked at a minute later, a command whose answer changed, a file changed from outside, tests run five times because
the person asked for five."""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

LATER_S = 20                                 # an outside service asked again after this long may have news
_ACTS = re.compile(r"(?:^|[_\-.])(?:press|click|tap|scroll|swipe|type|key|keys|hotkey|drag|move|next|prev|previous|back|"
                   r"forward|zoom|append|insert|increase|decrease|"
                   r"play|pause|undo|redo|roll)(?:$|[_\-.])", re.I)
_TIMES = re.compile(r"\b\d+(?:\.\d+)?\s*(?:s|ms|us|µs|ns|secs?|seconds?|min|minutes?)\b|\b\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\b|"
                    r"\b(?=\d*[a-f])(?=[a-f]*\d)[0-9a-f]{7,40}\b", re.I)
_WRAP = re.compile(r"(?m)^(?:Chunk ID|Wall time|Total output lines|Original token count)\b[^\n]*\n?")        # what exec_command puts on top
_TIMED = re.compile(r"\d\s*(?:s|ms|us|µs|ns|secs?|seconds?)\b", re.I)
_NUMBER = {"twice": 2, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
           "مرتين": 2, "ثلاث": 3, "أربع": 4, "اربع": 4, "خمس": 5, "ست": 6, "سبع": 7, "ثمان": 8, "تسع": 9, "عشر": 10}
# "run it 5 times", never "3 times larger", "200 x 100 pixels" or "12x EBITDA"
_N_TIMES = re.compile(r"(?i)(?<![\w.])(\d{1,3}|two|three|four|five|six|seven|eight|nine|ten|ثلاث|أربع|اربع|خمس|ست|سبع|ثمان|تسع|"
                      r"عشر)\s*(?:more\s+)?(?:(?:times|runs|rounds|tries)(?!\w)(?!\s+(?:as|larg|small|big|more|less|fast|slow|high|low|the|sales|revenue|ebitda|earnings|\w+er\b))|(?:مرات|مرة|مره|مرّات)(?!\w))|(?<!\w)(twice|مرتين)(?!\w)")
_AGAIN = re.compile(r"(?i)\b(?:repeatedly|flaky|over and over|keep (?:on )?(?:trying|checking|running|polling|watching)|"
                    r"until (?:it|they|the)|every \d+\s*(?:s|sec|min|m\b)|in a loop|stress[- ]test)|كل \d+|لحد ما|حتى ي|حتى ت|كرر")

_CHANGES = re.compile(r"(?:^|[_\-.])(?:create|add|new|send|post|put|update|edit|set|write|delete|remove|upload|move|make|"
                      r"generate|duplicate|copy|rename|book|cancel)(?:$|[_\-.])", re.I)


def changes(name: str) -> bool:
    """A tool whose name says it changes something, whatever else it says: create_page is not a look at a page."""
    return acts(name) or bool(_CHANGES.search(str(name).split("__", 2)[-1]))


def acts(name: str) -> bool:
    """A tool that does something each time it is called with the same words: press_key, scroll, append_row. Not one
    that sends or creates: the same message or invoice four times is a loop, and other people see it."""
    return bool(_ACTS.search(re.sub(r"(?<=[a-z])(?=[A-Z])", "_", str(name).split("__", 2)[-1])))


def asked_runs(asked: str) -> int:
    """How often the person wants the same thing done ("run the tests 5 times", "until it passes"); 0 when not said."""
    t = str(asked or "")[:4000]
    n = 0
    for m in _N_TIMES.finditer(t):
        w = (m[1] or m[2]).lower()
        n = max(n, _NUMBER.get(w) or int(w) if w in _NUMBER or w.isdigit() else 0)
    return max(n, 10 if _AGAIN.search(t) else 0)


def call_key(name: str, args: str, most: int = 2000) -> str:
    """One call, by its name and its arguments. Long arguments are cut and end in two marks of the whole: one that stays when only
    numbers change (letters) and one that never does (digits). Two long scripts with the same first page are two scripts: thirty
    of them were refused as "this command has run 12 times"."""
    args = str(args or "")
    if len(args) <= most:
        return f"{name}:{args}"
    def mark(t):
        return hashlib.md5(t.encode("utf-8", "replace")).hexdigest()
    kind = mark(re.sub(r"\d+", "#", args)).translate(str.maketrans("0123456789", "ghijklmnop"))
    return f"{name}:{args[:most]}~{kind}~{int(mark(args), 16)}"


_SCRIPTS = re.compile(r"(?i)\.(?:py|sh|js|mjs|ts|rb|r|pl|ps1|bat|exe)$")
# a clock in the command, not the word: "time to deliver" is a clause of a contract
_CLOCK = re.compile(r"\b(?:timeit|perf_counter|hyperfine|benchmark|bench|time\.\w+\()|\b(?:import|from)\b[^\n;]*\btime\b|(?m:(?:^|[;&|(])\s*time\s+(?!=)\S)")
_NAMED = re.compile(r"'([^'\n]+)'|\"([^\"\n]+)\"|((?:\\.|[^\s'\"|;&<>()=])+)")


def looks_at_file(root, words: str) -> bool:
    """The command reads a file of the folder: it names one that is there, runs no script and measures no time. What it
    answers comes out of the file, so other figures are another part of it and not the same sum with another number."""
    words = str(words or "")[:20000]
    if _CLOCK.search(words):
        return False
    found = False
    for m in _NAMED.finditer(words):
        name = (m[1] or m[2] or re.sub(r"\\(.)", r"\1", m[3] or "")).strip()
        for one in [name, *(a or b for a, b in re.findall(r"'([^'\n]+)'|\"([^\"\n]+)\"", name))]:      # python3 -c "open('log.txt')"
            if not 2 < len(one) < 240:
                continue
            if _SCRIPTS.search(one):
                return False
            try:
                found = found or os.path.isfile(os.path.join(str(root), os.path.expanduser(one)))
            except (OSError, ValueError):
                continue
    return found


_FIGURE = re.compile(r"\d[\d.,]*")
FULL = 6                     # so many new figures in one answer: a statement, a page of a table


def same_but_for_time(out: str) -> str:
    """A fingerprint of an answer that leaves out times and hashes: "1 failed in 1.2s" and "1 failed in 1.3s" are the same
    answer. "starting" and "ready" are not, and neither are 4.31 and 4.32: a rate or a multiple is the answer."""
    return hashlib.md5(_TIMES.sub("#", _WRAP.sub("", str(out))).encode("utf-8", "replace")).hexdigest()


MANY = 60                    # small steps in a row that bring nothing new to see: far more than real work of one kind needs


_LINES = re.compile(r"\b(\d+),(\d+)p\b|\b(?:head|tail)\s+-(?:n\s*)?(\d+)\b")   # the part of a file a look shows: sed -n '41,80p'
SAME_LINES = 5               # a look at mostly the same lines, moved up or down a little: from the 5th in a row


def _lines(key: str) -> tuple:
    """(the look without the lines it picks, those lines), or (key, None)."""
    m = _LINES.search(key)
    return (_LINES.sub("#", key), (int(m[1] or 1), int(m[2] or m[3]))) if m else (key, None)


def _seen(at: tuple, before: list) -> bool:
    """More than two thirds of these lines were shown (half of a look at a few lines). The next page of a file is new, also
    one that starts halfway down the last, and so is a look twice as wide around the same clause."""
    n = at[1] - at[0] + 1
    return any((s := min(at[1], b) - max(at[0], a) + 1) * 3 > 2 * n or n < 10 and 2 * s >= n for a, b in before)


_ROWS = re.compile(r"\bsed\s+-n\s+\W{0,3}(\d+)(?:,(\d+))?p\b")
ROOM = 8                     # so many commands after the word about it: enough to do the rest in one script


def note_run(st: dict, key: str, state, out: str, looks: bool = False, nothing: bool = False) -> None:
    """Remember a command that ran: how often this one ran since a file last changed, how often the same command with
    other numbers gave the same kind of answer, and how often any command gave the very same answer. An answer that is full of new
    figures, that brings one out of a file (looks), or that is about lines of it not read before, counts for a tenth: page 61 of a list
    of statements is not the 61st time. nothing: it says that nothing is there, in whatever words: that is one and the same answer."""
    if st.get("state") != state:
        st.clear()
        st["state"] = state
    st.setdefault("keys", {})[key] = st.get("keys", {}).get(key, 0) + 1
    clean = _WRAP.sub("", str(out))
    kind = (re.sub(r"\d+", "#", key), hashlib.md5(re.sub(r"\d+", "#", clean).encode("utf-8", "replace")).hexdigest())
    if st.get("kind") != kind:
        st["kind"], st["kind_n"], st["figures"] = kind, 0, set()
    rows, m = st.setdefault("rows", set()), _ROWS.search(key)
    part = looks and not nothing and m is not None and m.groups() not in rows
    if m:
        rows.add(m.groups())
    new = set(_FIGURE.findall(clean)) - st["figures"] - set(_FIGURE.findall(key))
    st["figures"] |= new
    # a figure or two and no word (the width of one box in 300 units, or the balance of 200 loans): a third, so it ends at 200
    bare = looks and 0 < len(new) < FULL and not re.search(r"[^\W\d_]{2}", re.sub(r"\[exit \d+\]", "", clean))
    st["kind_n"] += (0.3 if bare and not part else 0.1) if not nothing and (len(new) >= FULL or looks and new) or part else 1
    look, at = _lines(key)
    if at:
        was = st.setdefault("lines", {}).setdefault(look, [])
        was[:] = [*was, at] if _seen(at, was) else [at]
    same = "nothing" if nothing else same_but_for_time(clean) if says_something(clean) else ""
    # one page found by every part of a name, and in between nothing: other questions, and no word that was not there before. A short
    # answer ("paid", "4,200") is not of that kind: it is true of another item each time
    text, texts = hash(same) if len(clean.split()) >= 8 else 0, st.setdefault("texts", set())
    old = nothing or text in texts
    if text:
        texts.add(text)
    if same and (st.get("same") == same or old and st.get("old")):
        st["same_n"] += 0.1 if part else 1
    else:
        st["same_n"], st["said"] = 1, False
    st["same"], st["old"] = same, old


def equal_answers(st: dict, most: int) -> str:
    """A word to the model some steps before long_run refuses the next one, so that it can do what is left in one script. Without
    that room the script was refused too."""
    n = int(st.get("same_n", 0))
    if n < most - ROOM or st.get("said"):
        return ""
    st["said"] = True
    return (f"\n[meshpool] The last {n} commands all gave an answer you already had. If there is more to check, check all of the rest in one script "
            "now. If not, answer.")


def many(asked: str) -> int:
    """How many small steps of one kind are still work: MANY, or as many as a number in the request ("all 300 steps",
    "the 120 loans"). Any number counts: too high a limit costs a few steps, too low a one ends the job half done."""
    return max([MANY, *(n for n in map(int, re.findall(r"(?<![\d.,])\d{2,4}(?![\d.,]\d|\d)", str(asked or "")[:20000])) if n <= 1000)])


def long_run(st: dict | None, key: str, state, most: int = MANY) -> str:
    """Why this command is not run once more, or "". Every kind of repeating ends somewhere, whatever is printed."""
    if not st or st.get("state") != state:
        return ""
    if st.get("keys", {}).get(key, 0) >= 12:
        return ("this command has run 12 times and no file changed. Say what you are waiting for, or do something different.")
    look, at = _lines(key)
    was = st.get("lines", {}).get(look, [])
    if at and len(was) >= SAME_LINES - 1 and _seen(at, was):
        # not remembered as shown: what lies further down was never seen, and a look at it runs
        if at[1] - at[0] < 9:                  # a few lines at a time is no way to read on: the next small step counts too
            was.append(at)
        return (f"you have looked at these lines {len(was)} times, moved a little each time, and no file changed. They are plain "
                f"text, with no hidden characters unless a tool says so. Lines after {max(b for _, b in was)} were not shown yet: read "
                "on from there, make the change, run your check, or answer.")
    if st.get("kind_n", 0) >= most and st["kind"][0] == re.sub(r"\d+", "#", key):
        return (f"this command has run {most} times with only its numbers changed, and the answers differ only in numbers. Do the "
                "rest in one script, or answer with what you have.")
    if st.get("same_n", 0) >= most:
        return f"the last {int(st['same_n'])} commands all gave an answer you already had, and no file changed. Answer with what you have."
    return ""


def outside_state(root, args: str) -> str:
    """The size and time of the files outside the folder a command names: a rate file somebody refreshed is another look."""
    out = []
    for p in set(re.findall(r"(?<![\w.])(?:~|\.\.|/|[A-Za-z]:[\\/])[^\s\"'`;|&<>()*]+", str(args))):
        full = os.path.realpath(os.path.join(str(root), os.path.expanduser(p)))
        try:
            if os.path.isfile(full) and not full.startswith(os.path.realpath(str(root)) + os.sep):
                st = os.stat(full)
                out.append(f"{full}:{st.st_size}:{st.st_mtime_ns}")
        except OSError:
            continue
    return "|".join(sorted(out))


def is_timing(out: str) -> bool:
    """The answer reports how long something took."""
    return bool(_TIMED.search(_WRAP.sub("", str(out))))


def says_something(out: str) -> bool:
    """More than an exit code: a silent mv or mkdir is not a check that keeps giving the same answer."""
    return bool(re.sub(r"\[exit \d+\]|Process exited with code -?\d+|\(no output\)|(?:Wall time|Chunk ID|Output)\b[^\n]*|\W", "",
                       str(out)))


def file_state(root, path) -> tuple | None:
    """A file's size and time of change, so a read after a change from outside is not called a repeat."""
    try:
        st = os.stat(Path(root) / os.path.expanduser(str(path)))
        return (st.st_mtime_ns, st.st_size)
    except (OSError, ValueError):
        return None


def named_files(root, args) -> tuple:
    """The files a tool's arguments name, with the size and time of each: ((name, state), ...)."""
    out, todo = [], [args]
    while todo:
        v = todo.pop()
        if isinstance(v, dict):
            todo += [x for k, x in v.items() if not str(k).startswith("_")]
        elif isinstance(v, (list, tuple)):
            todo += v[:200]
        elif isinstance(v, str) and 2 < len(v) < 400 and "\n" not in v:
            try:
                if os.path.isfile(os.path.join(str(root), os.path.expanduser(v))):
                    out.append((v, file_state(root, v)))
            except (OSError, ValueError):
                continue
    return tuple(sorted(out))


def still_there(messages: list, out: str) -> bool:
    """The model can still see this answer. A compaction shortens old answers: what is gone may be read again."""
    head = str(out)[:80].strip()
    tools = [str(m.get("content") or "") for m in messages if isinstance(m, dict) and m.get("role") == "tool"]
    return not head or not tools or any(head in t for t in tools if not t.startswith(_CUT))


_CUT = "[elided"                                 # core/loop._compact: of a shortened answer only its first lines are left


def whole_answers(messages: list) -> set:
    """The calls whose answers still stand in the chat as they were."""
    return {m.get("tool_call_id") for m in messages if isinstance(m, dict) and m.get("role") == "tool" and not str(m.get("content") or "").startswith(_CUT)}


def tiny_edit(name: str, args: dict) -> tuple[str, str]:
    """(what an edit takes out, what it puts in), without the unchanged lines of a patch."""
    if name == "apply_patch":
        lines = str(args.get("input") or "").split("\n")
        return ("\n".join(x[1:] for x in lines if x.startswith("-")),
                "\n".join(x[1:] for x in lines if x.startswith("+")))
    if name == "write_file":
        return "", str(args.get("content") or "")
    return str(args.get("old") or args.get("old_string") or ""), str(args.get("new") or args.get("new_string") or "")


def goes_over_it_again(st: dict, old: str, new: str) -> bool:
    """This small edit repeats one made before, or changes what one of them put in: tuning the same line again and
    again. Twenty names corrected in one letter are twenty different edits. st remembers the edits of one file."""
    done, put = st.setdefault("done", set()), st.setdefault("put", set())
    again = (old, new) in done or bool(old.strip()) and old in put
    done.add((old, new))
    if new.strip():
        put.add(new)
    return again
