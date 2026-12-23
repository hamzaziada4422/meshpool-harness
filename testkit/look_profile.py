#!/usr/bin/env python3
"""Sara Haddad's realistic profile, used for every design picture (docs/plan/look/agents.md).

    testkit/look_profile.py files HOME              write her files to HOME/Documents/<project>/
    testkit/look_profile.py pages [HOME]            the same files, plus a picture of their pages
                                                    in /tmp/mp-look/files/pages/ and /tmp/mp-look/files/index.json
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
    a.add_argument("part", choices=["files", "pages"])
    a.add_argument("home", nargs="?", default="/tmp/mp-look/home")
    a.add_argument("--only")
    a.add_argument("--main", action="store_true")
    a.add_argument("--out", default="/tmp/mp-look/files")
    o = a.parse_args()
    done = files(o.home, o.only, o.main, keep=False)
    print(f"{len(done)} files in {o.home}/Documents")
    if o.part == "pages":
        from look_profile.pages import run
        run(done, o.out)
