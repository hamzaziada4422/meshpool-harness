"""An agent as the reading model of the job sheet (app/engines/review/job.py), at no cost.

    python testkit/read_requests.py prompts OUT [MORE.jsonl]     one file for each request in OUT: what the reader is sent, word for word
    python testkit/read_requests.py score OUT [MORE.jsonl]       reads the answers OUT/<id>.json, puts them through the app's own code, and counts

The requests are the 43 lines of testkit/ways_to_ask.py and the lines of MORE, each a JSON object:
    {"id": "w001", "text": "the message", "earlier": ["an earlier message"], "files": {"brief.txt": "its text", "brief.docx": "path/to/brief.docx"},
     "kind": "deck", "n": 5, "unit": "slide"}   or   {"id": ..., "text": ..., "decision": true}   ("n": null: no length is given)
Several things can be asked of one request: "want": [{"kind": ..., "n": ...}, {"decision": true}]. A file ending in .txt or .md is given as its
text, any other as a path beside MORE. Run it from anywhere; the answers are the bare JSON the reader returned."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "app"), str(HERE)]


def cases(more: str | None) -> list[dict]:
    import ways_to_ask as W
    out = [{"id": f"c{i:02}", "text": t, "want": [{"kind": k, "n": n}]} for i, (t, k, n) in enumerate(W.LENGTHS, 1)]
    out += [{"id": f"d{i:02}", "text": t, "want": [{"decision": True}]} for i, t in enumerate(W.DECISIONS, 1)]
    for line in Path(more).read_text(encoding="utf-8").splitlines() if more else []:
        if line.strip():
            c = json.loads(line)
            out.append({"want": [{k: c[k] for k in ("kind", "n", "unit", "decision") if k in c}], "beside": str(Path(more).parent), **c})
    return out


def words(case: dict, folder: Path) -> str:
    from engines.review import job
    names = []
    for name, body in (case.get("files") or {}).items():
        p = folder / name
        if p.suffix.lower() in (".txt", ".md"):
            p.write_text(body, encoding="utf-8")
        else:
            shutil.copyfile(Path(case["beside"]) / body, p)
        names.append(str(p))
    last = case["text"] + (f"\n\nAttached files (in meshpool's attachments for this chat): {', '.join(names)}" if names else "")
    return job.words_of([*(case.get("earlier") or []), last])


def right(sheet: dict, want: dict) -> str:
    """"" when the sheet says what the request asks for, else what it says."""
    from engines.review import job
    if want.get("decision") is not None:
        return "" if bool(sheet["decisions"]) == want["decision"] else f"decisions: {[d['question'] for d in sheet['decisions']]}"
    a = job.limit(sheet, want["kind"])
    ok = a is None or want["n"] is None and a.n < 1 if want["n"] is None else a is not None and a.n == want["n"] and a.unit in (want.get("unit") or a.unit, "page" if want["kind"] == "deck" else "")
    return "" if ok else f"{want['kind']}: {a.words() if a else 'no length'}, wanted {want['n']}"


def main(what: str, out: str, more: str | None = None) -> int:
    out_, more = Path(out).resolve(), str(Path(more).resolve()) if more else None
    all_ = cases(more)
    from engines.review import job
    out_.mkdir(parents=True, exist_ok=True)
    missed = asked = unread = small = 0
    for c in all_:
        with tempfile.TemporaryDirectory() as d:
            said = words(c, Path(d))
            if what == "prompts":
                system, user = job.prompt(said, d)
                (out_ / f"{c['id']}.txt").write_text(f"{system}\n\n######## the request\n\n{user}\n", encoding="utf-8")
                continue
            f = out_ / f"{c['id']}.json"
            answer = f.read_text(encoding="utf-8") if f.is_file() else ""
            unread += not answer
            sheet = job.read_request(said, d, lambda s, u, a=answer: a)
            if job.small(said, d):
                small += 1
                print(f"SMALL   {c['id']} | {c['text'][:90]!r} never gets to the reader")
            for w in c["want"]:
                asked += 1
                if bad := right(sheet, w):
                    missed += 1
                    print(f"MISSED  {c['id']} | {c['text'][:90]!r} | {bad}" + (" (code read it: no usable answer)" if sheet["from"] == "code" else ""))
    if what == "prompts":
        print(f"{len(all_)} prompts in {out_}")
        return 0
    print(f"{asked - missed} of {asked} right ({100 * (asked - missed) / max(1, asked):.1f}%), {unread} of {len(all_)} requests without an answer, {small} taken as small")
    return 1 if missed else 0


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("prompts", "score"):
        print(__doc__)
        sys.exit(2)
    sys.exit(main(*sys.argv[1:4]))
