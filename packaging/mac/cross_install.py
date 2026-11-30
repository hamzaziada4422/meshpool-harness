"""Install the app's Python packages into a Mac runtime for another CPU than this machine's.

Usage: <a Python for this machine, same version, with uv> cross_install.py RUNTIME TRIPLE -- <uv pip install arguments>
  RUNTIME  the target's python folder (python-build-standalone's install_only tree: bin/, lib/python3.X/site-packages)
  TRIPLE   uv's --python-platform, aarch64-apple-darwin for the Apple silicon app

The release builds the Apple silicon app on an Intel Mac, because GitHub's Apple silicon machines are often unavailable
(docs/plan/CI_LOCAL.md). An Intel Mac cannot run that runtime's own pip, so uv resolves and installs for the target
instead: wheel tags and environment markers both (pip's --platform changes only the tags, so nemo-relay, which Hermes
needs on Apple silicon only, would be left out). MACOSX_DEPLOYMENT_TARGET picks wheels for the app's oldest macOS. A
pure-Python package published only as source is built here, which is fine for any CPU; a compiled one would come out
for this machine's CPU, and packaging/mac/check_arch.py stops the build on it.

Commands that pip would have put in RUNTIME/bin (pytest, ruff, playwright ...) land in site-packages/bin with this
machine's Python on their first line: they move to RUNTIME/bin and start RUNTIME/bin/python3, the same form a native
pip writes, so packaging/build_all.py makes them relocatable like any other build.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


def site_packages(runtime: Path) -> Path:
    found = sorted((runtime / "lib").glob("python3.*/site-packages"))
    if not found:
        sys.exit(f"cross_install: no lib/python3.*/site-packages in {runtime}")
    return found[-1]


def move_scripts(src: Path, dst: Path, python: Path) -> list[str]:
    """Move the commands in src to dst. A text command that starts a Python on its first line starts `python` instead.
    Returns the names moved."""
    moved = []
    if not src.is_dir():
        return moved
    dst.mkdir(parents=True, exist_ok=True)
    for f in sorted(src.iterdir()):
        target = dst / f.name
        if target.is_symlink() or target.is_file():
            target.unlink()
        data = f.read_bytes() if f.is_file() and not f.is_symlink() else b""
        first, sep, rest = data.partition(b"\n")
        if first.startswith(b"#!") and b"python" in first.rsplit(b"/", 1)[-1]:
            target.write_bytes(b"#!" + str(python).encode() + sep + rest)
            target.chmod(f.stat().st_mode | 0o111)
            f.unlink()
        else:
            shutil.move(str(f), str(target))
        moved.append(f.name)
    src.rmdir()
    return moved


def main(argv: list[str]) -> int:
    if len(argv) < 4 or "--" not in argv:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    runtime, triple = Path(argv[1]).resolve(), argv[2]
    rest = argv[argv.index("--") + 1:]
    site = site_packages(runtime)
    version = site.parent.name.removeprefix("python")
    if f"{sys.version_info.major}.{sys.version_info.minor}" != version:
        sys.exit(f"cross_install: run it with a Python {version} (this is {sys.version.split()[0]}), so the packages "
                 "built from source and the bytecode match the runtime")
    subprocess.run([sys.executable, "-m", "uv", "pip", "install", "--python", sys.executable, "--target", str(site),
                    "--python-platform", triple, "--python-version", version, *rest], check=True)
    moved = move_scripts(site / "bin", runtime / "bin", runtime / "bin" / "python3")
    print(f"cross_install: installed for {triple} into {site}; {len(moved)} commands moved to {runtime / 'bin'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
