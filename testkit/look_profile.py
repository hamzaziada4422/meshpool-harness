#!/usr/bin/env python3
"""Sara Haddad's realistic profile, used for every design picture (docs/plan/look/agents.md).

    testkit/look_profile.py files HOME              write her files to HOME/Documents/<project>/
    testkit/look_profile.py pages [HOME]            the same files, plus a picture of their pages
                                                    in /tmp/mp-look/files/pages/ and /tmp/mp-look/files/index.json
    testkit/look_profile.py home HOME               a MESHPOOL_HOME with her three weeks: 40 chats, four projects, two
                                                    connected apps, two scheduled tasks, memory, costs. The files go to
                                                    HOME/user/Documents, or stay where they are with --docs DIR
    testkit/look_profile.py small DIR --out OUT     small WebP copies of the pictures of look_shots.js, for the repository;
                                                    --only light-1440-en,dark-760-ar takes some of them
    --only TEXT   only files whose name or project contains TEXT      --main   only the main files
    --out DIR     another place for the pictures

Run it through testkit/heavy.sh after `. testkit/swarm_env.sh`: it starts LibreOffice and a browser.
The parts live in the folder testkit/look_profile/: facts.py has the numbers all files share."""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def chosen(only, main):
    import importlib

    from look_profile.facts import PROJECTS
    for look, project in PROJECTS.items():
        for item in importlib.import_module("look_profile." + look).FILES:
            if (not main or item.pages) and (not only or only.lower() in (project + "/" + item.name).lower()):
                yield look, project, item


def files(home, only=None, main=False, keep=False):
    made = []
    for look, project, item in chosen(only, main):
        p = Path(home) / "Documents" / project / item.name
        p.parent.mkdir(parents=True, exist_ok=True)
        if not (keep and p.exists()):
            item.make(p, item)
            t = item.at.timestamp()
            os.utime(p, (t, t))
        made.append((look, project, item, p))
    return made


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("part", choices=["files", "pages", "home", "small"])
    a.add_argument("home", nargs="?", default="/tmp/mp-look/home")
    a.add_argument("--only")
    a.add_argument("--main", action="store_true")
    a.add_argument("--out", default="/tmp/mp-look/files")
    a.add_argument("--docs", help="home: use the project folders that are here already")
    a.add_argument("--port", type=int, default=8911, help="home: the port of the test model")
    a.add_argument("--lang", choices=["en", "ar"], default="en", help="home: the language of the interface")
    o = a.parse_args()
    if o.part == "small":
        from look_profile.small import small
        n, size = small(o.home, o.out, o.only)
        print(f"{n} pictures in {o.out}, {size / 1e6:.1f} MB")
        raise SystemExit
    if o.part == "home":
        from look_profile.home import SHIFT, fill
        docs = o.docs or o.home + "/user/Documents"
        if not o.docs:
            for *_, p in files(o.home + "/user"):
                os.utime(p, (p.stat().st_mtime + SHIFT,) * 2)
        print(f"{fill(o.home, docs, o.port, o.lang)} chats in {o.home}, files in {docs}")
        raise SystemExit
    done = files(o.home, o.only, o.main, keep=False)
    print(f"{len(done)} files in {o.home}/Documents")
    if o.part == "pages":
        from look_profile.pages import run
        run(done, o.out)
