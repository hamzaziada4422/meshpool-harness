"""python testkit/users/_build/make.py [NAME ...]: see ukit.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ukit as kit
import abroad, baseline, desk, home, round2  # noqa: E401, F401

names = sys.argv[1:] or list(kit.ALL)
made = []
for n in names:
    fn, setup = kit.ALL[n]
    u = kit.User(n, setup)
    fn(u)
    made.append(u)
kit.work_out(made)
for u in made:
    for c in u.checks:
        c()
    size = sum(p.stat().st_size for p in u.files.rglob("*") if p.is_file())
    print(f"{u.name}: {sum(p.is_file() for p in u.files.rglob('*'))} files, {size // 1024} KB, {len(u.checks)} checks hold")
