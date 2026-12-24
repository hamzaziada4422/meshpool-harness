"""Check the ask set: python testkit/asks/check.py [index.json of the look profile]. Prints counts, never the asks."""
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
KINDS = ("question or rewrite", "small file job")
TEXT = ("id", "kind", "lang", "stakes", "size", "ask")
LISTS = ("files", "follow_ups", "must", "must_not")
FLAGS = ("sample", "held_out")
ALLOWED = {
    "kind": set(KINDS),
    "lang": {"en", "ar", "ar-gulf", "arabizi", "mixed", "fr"},
    "stakes": {"low", "normal", "high"},
    "size": {"small", "normal", "large"},
}


def problems(asks, files, index):
    bad = []
    for a in asks:
        name = a.get("id", "no id")
        if set(a) != {*TEXT, *LISTS, *FLAGS}:
            bad.append(f"{name}: wrong fields")
            continue
        bad += [f"{name}: {k} is empty" for k in TEXT if not (isinstance(a[k], str) and a[k].strip())]
        bad += [f"{name}: {k} is not a list of text" for k in LISTS
                if not (isinstance(a[k], list) and all(isinstance(x, str) and x.strip() for x in a[k]))]
        bad += [f"{name}: {k} is not true or false" for k in FLAGS if not isinstance(a[k], bool)]
        bad += [f"{name}: {k} is {a[k]!r}" for k, ok in ALLOWED.items() if a[k] not in ok]
        if not a["must"] or not a["must_not"]:
            bad.append(f"{name}: needs a must and a must_not")
        if a["sample"] and a["held_out"]:
            bad.append(f"{name}: in the sample and held out")
        bad += [f"{name}: {f} is not in files.json" for f in a["files"] if f not in files]
    for field in ("id", "ask"):
        bad += [f"{field} used twice: {v}" for v, n in Counter(a.get(field) for a in asks).items() if n > 1]
    for kind in KINDS:
        n = sum(a.get("kind") == kind and a.get("sample") is True for a in asks)
        if n != 10:
            bad.append(f"{kind}: {n} in the sample, not 10")
    used = {f for a in asks for f in a.get("files", [])}
    bad += [f"{f}: no ask uses it" for f in files if f not in used]
    for name, f in files.items():
        if f.get("from") not in ("profile", "to make") or not f.get("what"):
            bad.append(f"{name}: needs from and what")
        elif index is not None and (name in index) != (f["from"] == "profile"):
            bad.append(f"{name}: from is {f['from']!r}, the profile says otherwise")
        elif index is not None and f["from"] == "profile" and f.get("project") != index[name]:
            bad.append(f"{name}: is in project {index[name]!r}")
    return bad


def main():
    asks = [json.loads(line) for line in (HERE / "asks.jsonl").read_text(encoding="utf-8").splitlines()]
    files = json.loads((HERE / "files.json").read_text(encoding="utf-8"))
    index = None
    if len(sys.argv) > 1:
        index = {f["file"]: f["project"] for f in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))}
    bad = problems(asks, files, index)
    print("\n".join(bad) if bad else "ok")
    for field in ("kind", "lang", "stakes", "size"):
        print(field, dict(Counter(a.get(field) for a in asks)))
    print("asks", len(asks), "| sample", sum(a.get("sample") is True for a in asks),
          "| held out", sum(a.get("held_out") is True for a in asks),
          "| with follow-up", sum(bool(a.get("follow_ups")) for a in asks))
    print("files", dict(Counter(f.get("from") for f in files.values())))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
