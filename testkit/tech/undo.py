"""The person's own files: random changes through every way a chat can write a file, then Undo, and every file has to be
as it was, byte for byte. Also what is not the chat's: a file the person changed or made in between stays theirs.

python testkit/technical.py undo --app DIR [--seed N] [--only "link where"]"""
from __future__ import annotations

import base64
import hashlib
import os
import random
import re
import shlex
import shutil
import stat
import time
from pathlib import Path

from .lab import App

WORDS = "rent margin cash region month plan board price volume cost team lease store plant order bank loan rate tax fee".split()


def fixture(d: Path, rng: random.Random):
    """A folder as a person has it: office files, text in several encodings, odd names, a hidden file, a script, a link."""
    import docx
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from pptx import Presentation
    (d / "Reports 2026" / "Q3").mkdir(parents=True)
    (d / "empty folder").mkdir()
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in range(1, 30):
        ws.append([f"Item {r}", rng.randint(10, 999), f"=B{r}*2"])
    ws["A3"].comment = Comment("checked by Ada", "Ada")
    wb.create_sheet("Notes")["A1"] = "keep"
    wb.save(d / "plan.xlsx")
    w = docx.Document()
    for i in range(12):
        w.add_paragraph(f"Paragraph {i + 1}: " + " ".join(rng.choices(WORDS, k=9)))
    w.save(d / "Reports 2026" / "memo.docx")
    p = Presentation()
    for i in range(4):
        s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text, s.placeholders[1].text = f"Slide {i + 1}", " ".join(rng.choices(WORDS, k=6))
    p.save(d / "board.pptx")
    text = "\n".join(f"{i}: " + " ".join(rng.choices(WORDS, k=6)) for i in range(40)) + "\n"
    (d / "notes.md").write_text(text)
    (d / "crlf.txt").write_bytes(text.replace("\n", "\r\n").encode())
    (d / "latin.csv").write_bytes("Région;Loyer\nÎle;1,5\nCafé;2,5\n".encode("latin-1"))
    (d / "bom.csv").write_bytes(b"\xef\xbb\xbf" + "Name,Wert\nMüller,3\n".encode())
    (d / "no end.txt").write_bytes(b"last line without an end")
    (d / "empty.txt").write_bytes(b"")
    (d / "تقرير.txt").write_text("سطر أول\nسطر ثان\n")
    (d / "Reports 2026" / "Q3" / "raw.bin").write_bytes(rng.randbytes(70_000))
    (d / "big.csv").write_text("a,b\n" + "\n".join(f"{i},{i * 3}" for i in range(60_000)))
    (d / ".hidden").write_text("a setting\n")
    (d / "run.sh").write_text("#!/bin/sh\necho hello\n")
    (d / "run.sh").chmod(0o755)


def snap(d: Path) -> dict:
    """Every file with its bytes and whether it can be run, every link with where it points, every folder."""
    out = {}
    for root, dirs, files in os.walk(d):
        for n in dirs + files:
            p = Path(root) / n
            r = p.relative_to(d).as_posix()
            if p.is_symlink():
                out[r] = "link " + os.readlink(p)
            elif p.is_dir():
                out[r + "/"] = "folder"
            else:
                out[r] = hashlib.sha256(p.read_bytes()).hexdigest()[:16] + (" run" if p.stat().st_mode & stat.S_IXUSR else "")
    return out


def py(code: str) -> list:
    return ["shell", {"command": "python3 -c " + shlex.quote(code)}]


def ways(rng: random.Random, files: list[str], n: int, kind: str) -> tuple[str, list]:
    """One change: its name and the tool calls that make it."""
    f = rng.choice(files)
    texts = [x for x in files if x.endswith((".md", ".txt", ".csv", ".sh")) and "latin" not in x]
    t, q, tag = rng.choice(texts or files), shlex.quote, f"{n}-{rng.randint(100, 999)}"
    new = rng.choice([f"new {tag}.txt", f"Reports 2026/new {tag}.md", f"fresh/deep {tag}/a file.txt", f"تقرير {tag}.txt", f".dot{tag}"])
    sh = lambda c: [["shell", {"command": c}]]
    some = " ".join(rng.choices(WORDS, k=8))
    w = {
        "write a new file": lambda: [py(f"import pathlib;p=pathlib.Path({new!r});p.parent.mkdir(parents=True,exist_ok=True);p.write_text({some!r})")],
        "write over a file": lambda: [py(f"open({f!r},'wb').write({rng.randbytes(rng.choice([0, 1, 40, 5000]))!r})")],
        "add to a file": lambda: sh(f"echo {q(some)} >> {q(f)}"),
        "change in place (sed)": lambda: sh(f"sed -i '1,3s/./X/' {q(t)}"),
        "delete": lambda: sh(f"rm -f {q(f)}"),
        "rename": lambda: sh(f"mv {q(f)} {q('renamed ' + tag + Path(f).suffix)}"),
        "rename, upper and lower case only": lambda: sh(f"mv {q(f)} {q(str(Path(f).with_name(Path(f).name.swapcase())))}"),
        "move into a new folder": lambda: sh(f"mkdir -p {q('moved ' + tag)} && mv {q(f)} {q('moved ' + tag)}/"),
        "copy over another": lambda: sh(f"cp {q(f)} {q(t)}"),
        "swap two files": lambda: sh(f"mv {q(f)} .swap{n} && mv {q(t)} {q(f)}; mv .swap{n} {q(t)}"),
        "a folder where a file was": lambda: sh(f"rm -f {q(f)} && mkdir {q(f)} && echo inside > {q(f)}/in.txt"),
        "a link where a file was": lambda: sh(f"mv {q(f)} {q('real ' + tag)} && ln -s \"$PWD/\"{q('real ' + tag)} {q(f)}"),
        "delete a folder": lambda: sh(f"rm -rf {q(rng.choice(['Reports 2026', 'Reports 2026/Q3']))}"),
        "make it runnable": lambda: sh(f"chmod +x {q(t)}; chmod -x run.sh"),
        "write by a background job": lambda: sh(f"(sleep 1; echo {q(some)} > {q('late ' + tag + '.txt')}; echo more >> {q(t)}) & sleep 0.1") + sh("sleep 2"),
        "unpack an archive": lambda: sh(f"mkdir -p z{n} && tar cf .z{n}.tar {q(f)} && echo changed > {q(f)} && tar xf .z{n}.tar -C z{n} && rm .z{n}.tar"),
        "new time stamp, same length": lambda: [py(f"import os;p={f!r};s=os.stat(p);b=open(p,'rb').read();open(p,'wb').write(bytes(reversed(b)) or b'x');os.utime(p,ns=(s.st_atime_ns,s.st_mtime_ns))")],
        "patch: change": lambda: _patch(t),
        "patch: new file": lambda: [["apply_patch", {"input": f"*** Begin Patch\n*** Add File: patched {tag}.md\n+{some}\n+second\n*** End Patch"}]],
        "patch: delete": lambda: [["apply_patch", {"input": f"*** Begin Patch\n*** Delete File: {f}\n*** End Patch"}]],
        "sheet: cell": lambda: [["edit_office_file", {"path": "plan.xlsx", "operations": [{"op": "set_cell", "sheet": "Plan", "cell": f"B{rng.randint(1, 28)}", "value": rng.randint(1, 9999)}]}]],
        "sheet: rows": lambda: [["edit_office_file", {"path": "plan.xlsx", "operations": [{"op": "insert_rows", "sheet": "Plan", "row": 3, "count": 2}, {"op": "add_sheet", "name": f"N{n}"}]}]],
        "memo: words": lambda: [["edit_office_file", {"path": "Reports 2026/memo.docx", "operations": [{"op": "append_paragraph", "text": some}]}]],
        "deck: title": lambda: [["edit_office_file", {"path": "board.pptx", "operations": [{"op": "set_title", "slide": 2, "text": some[:40]}]}]],
        "make a document": lambda: [["make_document", {"markdown": f"# Memo\n\n{some}\n\nSecond paragraph.", "filename": rng.choice(["notes.docx", f"made {tag}.docx"])}]],
        "make a PDF": lambda: [["make_pdf", {"markdown": f"# Memo\n\n{some}", "filename": f"made {tag}.pdf"}]],
        "convert": lambda: [["convert_document", {"path": "notes.md", "to": "docx"}]],
    }

    def _patch(p):
        if not p.endswith((".md", ".txt")) or "crlf" in p:
            p = "notes.md"
        return [["shell", {"command": "true"}], ["PATCH", p]]
    if kind == "code":
        for k in [k for k in w if k.split(":")[0] in ("sheet", "memo", "deck", "patch") or k in ("make a document", "make a PDF", "convert")]:
            w.pop(k)
    name = rng.choice([k for k in w if re.search(ways.only, k)] or list(w))
    return name, w[name]()


ways.only = ""


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 300, only: str = "", say=print) -> dict:
    changes = amount
    rng, ways.only = random.Random(seed), only          # only: a regex over the names of the ways
    app = App(app_dir, work)
    done, back, faults, count, idle, r, made, rounds = 0, 0, [], {}, 0, 0, 0, []
    try:
        while made < changes:                              # the changes made, not those that came back: every version gets the same ones
            r += 1
            d = work / f"folder {r}"
            d.mkdir()
            fixture(d, rng)
            app.project(d)
            kind = "code" if r % 3 == 0 else "cowork"
            sid = app.chat(d, kind=kind)
            states, turns = [snap(d)], []
            for turn in range(rng.randint(1, 3)):
                files = sorted(k for k, v in snap(d).items() if not k.endswith("/") and not v.startswith("link"))
                if not files:
                    break
                steps, names = [], []
                for _ in range(rng.randint(1, 4)):
                    if made + len(names) + sum(len(t) for t in turns) >= changes + 3:
                        break
                    name, calls = ways(rng, files, made * 10 + len(names) + turn * 100, kind)
                    for c in calls:
                        if c[0] == "PATCH":                # the first line as it stands at that moment
                            c[:] = py("import pathlib,subprocess;p=pathlib.Path(%r);print(p.exists())" % c[1])
                            f = d / "notes.md"
                            if f.exists() and not steps:
                                first = f.read_text(errors="replace").split("\n")[0]
                                c[:] = ["apply_patch", {"input": f"*** Begin Patch\n*** Update File: notes.md\n@@\n-{first}\n+{first} and one more word\n*** End Patch"}]
                    names.append(name)
                    steps.append({"calls": calls})
                before = snap(d)
                app.send(sid, "Go on with the files, please", [*steps, {"text": "The files are changed."}])
                v = app.wait(sid, 240)
                if v.get("state") != "idle":
                    faults.append({"round": r, "what": f"the chat ended in {v.get('state')}", "ways": names, "stuck": bool(v.get("stuck"))})
                after = snap(d)
                if after == before:
                    idle += len(names)
                    names = []
                turns.append(names)
                states.append(after)
                rounds.append({"round": r, "turn": turn + 1, "ways": names, "files changed": sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))})
            made += sum(map(len, turns))
            # one Undo to a random turn, or one turn after the other from the last
            theirs = rng.random() < 0.25
            mine = "my own.txt"
            if theirs:
                (d / mine).write_text("made by the person after the turn")
            way = rng.choice(["all at once", "one by one"])
            todo = [1] if way == "all at once" else list(range(len(turns), 0, -1))
            for k in todo:
                if not turns[k - 1] and way == "one by one":
                    continue
                res = app.api(f"/api/agent/{sid}/revert", {"turn": k, "since": 0})
                now = snap(d)
                own = now.pop(mine, None)
                if theirs and own is None:
                    faults.append({"round": r, "what": "Undo took away a file the person made", "lost": True})
                want = states[k - 1]
                names = [n for t in (turns[k - 1:] if way == "all at once" else [turns[k - 1]]) for n in t]
                bad = {p: (want.get(p, "not there"), now.get(p, "not there")) for p in sorted(set(want) | set(now)) if want.get(p) != now.get(p)}
                for n in names:
                    count[n] = count.get(n, 0) + 1
                done += len(names)
                if bad or res.get("error"):
                    notes = (res.get("undone") or {})
                    said = [e.get("text", "") + " " + str(e.get("detail") or "") for e in res.get("events") or [] if e.get("type") == "status"][-2:]
                    faults.append({"round": r, "kind": kind, "undo": f"{way}, turn {k}", "ways": names, "not back": dict(list(bad.items())[:8]), "error": res.get("error"), "said": said, "undone": notes})
                    say(f"round {r} seed {seed}: {names}: {len(bad)} not back {list(bad.items())[:3]} {res.get('error') or ''} said {said}")
                    break
                back += len(names)
            shutil.rmtree(d, ignore_errors=True)
            if r % 10 == 0:
                say(f"{done} changes, {back} back, {len(faults)} faults, {time.strftime('%H:%M:%S')}")
    finally:
        app.close()
    return {"said": f"{back} of {done} changes came back; {len(count)} ways of writing, {made - done} more were not tried after a fault in the same chat, {idle} changes had no effect and are not counted", "changes": done, "back": back, "without effect": idle, "made": made, "not tried after a fault in the same chat": made - done, "rounds": rounds, "ways": count, "faults": faults, "pass": done == made >= changes and back == done and not faults}
