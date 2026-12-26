"""Put first on PYTHONPATH of a program the agent runs (core/write_hold/__init__.py). Before a write that Undo could not take
back the program is stopped with a PermissionError, and the file is named in the log, so the person can be asked. The log also
names each file outside the folder that it did write, with a copy of what was there, and the decks it opened. Every Python from 3.8 on, on every system; an older one runs as before. No import of meshpool here: this is the person's Python."""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))


def _hold(conf):
    norm = lambda p: os.path.normcase(os.path.realpath(p))  # noqa: E731
    root, log = norm(conf["root"]), conf["log"]
    home = norm(os.path.expanduser("~"))
    free = [norm(p) for p in conf["free"] + [sys.prefix, sys.base_prefix, sys.exec_prefix] if p]
    allowed, unkept = {norm(p) for p in conf["allowed"]}, {norm(p) for p in conf["unkept"]}
    removable = {norm(p) for p in conf["removable"]}               # a yes to a change is no yes to a deletion
    secret = [norm(os.path.join(home, p)) for p in conf["secret"]]
    documents, only, limit, mine = set(conf["documents"]), conf["only_documents"], conf["limit"], {norm(p) for p in conf["made"]}
    said, kept = set(), set()
    writes = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC

    def under(p, base):
        return p == base or p.startswith(base.rstrip(os.sep) + os.sep)

    def note(*words):
        if words in said:
            return
        said.add(words)
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write("\t".join((conf["step"],) + words) + "\n")
        except OSError:
            pass

    def keep(p, there):
        """A file outside the folder before its first write: a program stopped later is run again from the start, so what
        it wrote by then has to go back."""
        if p in kept:
            return
        kept.add(p)
        copy = os.path.join(os.path.dirname(log), "before-%d-%d" % (os.getpid(), len(kept))) if there else ""
        try:
            if there and os.path.getsize(p) > 50000000:
                copy = "-"
            elif there:
                with open(p, "rb") as a, open(copy, "wb") as b:
                    b.write(a.read())
        except OSError:
            copy = "-"
        note("kept", p, copy)

    def why(path, new, delete):
        p = norm(os.fsdecode(path))
        if p.startswith(("/dev/", "/proc/", "\\\\.\\")):
            return "", p
        there, kind, outside = os.path.isfile(p), "", False
        document = os.path.splitext(p)[1].lower() in documents
        if under(p, root):
            if there and document and (p in unkept or os.path.getsize(p) > limit):
                kind = "undo"
        elif not any(under(p, f) for f in free):
            dot = under(p, home) and os.path.relpath(p, home).split(os.sep)     # a tool's own folder: caches, settings
            outside = not (dot and len(dot) > 1 and dot[0].startswith(".") and not any(under(p, s) for s in secret))
            if outside and (there or new and not only) and (document or not only):
                kind = "outside"
        if kind and conf["stops"] and p not in mine and p not in (removable if delete else allowed):
            return kind, p
        if outside and not os.path.isdir(p):
            keep(p, there)
        if not there:
            mine.add(p)
        return "", p

    def check(path, new=True, delete=False):
        if isinstance(path, (str, bytes, os.PathLike)):
            kind, p = why(path, new, delete)
            if kind:
                note("held", kind, "delete" if delete else "write", p)
                raise PermissionError(13, "stopped before this write: " + (
                    "the file is outside the project folder" if kind == "outside" else "Undo keeps no copy of this file")
                    + ", so the person is asked first", p)

    def tree(path):
        for base, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(base, d))]
            for f in files:
                check(os.path.join(base, f), False, True)

    def command(words, cwd):
        """A plain cp, mv, rm or the like that the program starts: what it writes over or removes."""
        name = os.path.basename(str(words[0])) if words else ""
        plain = [os.path.join(cwd, os.fsdecode(w)) for w in words[1:] if not os.fsdecode(w).startswith("-")]
        if name in ("cp", "mv", "install", "rsync", "ln") and len(plain) > 1:
            last = plain[-1]
            for p in [os.path.join(last, os.path.basename(x)) for x in plain[:-1]] if os.path.isdir(last) else [last]:
                check(p, False)
        if name in ("rm", "unlink", "shred", "mv"):
            for p in plain[:-1] if name == "mv" else plain:
                tree(p) if os.path.isdir(p) and not os.path.islink(p) else check(p, False, True)
        elif name in ("truncate", "tee"):
            for p in plain:
                check(p, False)

    def shell(text, cwd):
        import shlex
        lex = shlex.shlex(text, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        words = []
        for w in [*lex, ";"]:
            if words and words[-1] in (">", ">>", ">|"):
                check(os.path.join(cwd, w), False)
            if w and not w.strip(";&|()"):
                command(words, cwd)
                words = []
            else:
                words.append(w)

    def started(event, args):
        words, cwd = (args[1], args[2]) if event == "subprocess.Popen" else (args[0], None)
        cwd = os.fsdecode(cwd or os.getcwd())
        if isinstance(words, (str, bytes)):
            return shell(os.fsdecode(words), cwd)
        words = [os.fsdecode(w) for w in words]
        if len(words) > 2 and os.path.basename(words[0]) in ("sh", "bash", "zsh", "dash") and words[1].endswith("c"):
            return shell(words[2], cwd)
        command(words, cwd)

    def hook(event, args):
        if event == "open":
            if isinstance(args[0], (str, bytes)) and args[0] != log and "__pycache__" not in str(args[0]):
                if args[2] and args[2] & writes:
                    check(args[0])
                elif os.fsdecode(args[0]).lower().endswith((".pptx", ".pptm", ".potx", ".docx")):
                    note("opened", norm(os.fsdecode(args[0])))         # what a new deck was made from (agent/step_files.py)
        elif event == "os.remove":
            if args[1] == -1 and not os.path.islink(args[0]):
                check(args[0], False, True)
        elif event in ("os.rename", "os.link", "shutil.move"):
            if event != "os.link" and not under(norm(args[0]), root):
                check(args[0], False, True)
            if not os.path.isdir(args[1]):
                check(args[1])
        elif event in ("subprocess.Popen", "os.system"):
            try:
                started(event, args)
            except (ValueError, TypeError, UnicodeError):       # words that cannot be read: the program goes on
                pass
        elif event == "os.truncate":
            check(args[0], False)
        elif event == "shutil.rmtree":
            if not os.path.islink(args[0]):
                tree(args[0])
    sys.addaudithook(hook)


try:
    if hasattr(sys, "addaudithook") and os.environ.get("MESHPOOL_WRITE_HOLD"):
        import json
        with open(os.environ["MESHPOOL_WRITE_HOLD"], encoding="utf-8") as _f:
            _conf = json.load(_f)
        _hold(_conf)
except Exception:  # noqa: BLE001, S110 - the person's program starts whatever happens here
    pass

# the Python's own sitecustomize, which this one stands in front of
_me, _path = sys.modules.pop("sitecustomize", None), sys.path[:]
sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != _HERE]
try:
    import sitecustomize  # noqa: F401
except ImportError:
    pass
finally:
    if "sitecustomize" not in sys.modules and _me is not None:
        sys.modules["sitecustomize"] = _me
