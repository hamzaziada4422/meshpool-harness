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

An install into a folder (--target) puts what pip would put beside the runtime into that folder instead, so settle()
moves it where a native pip puts it (checked against the native build of Nov 30 2026):
  site-packages/bin      -> RUNTIME/bin, and each command starts RUNTIME/bin/python3, the form a native pip writes, so
                            packaging/build_all.py makes them relocatable like any other build
  site-packages/share    -> RUNTIME/share (Jupyter's kernel spec, nbconvert's templates: without them notebook export
                            fails)
  site-packages/include  -> RUNTIME/include/python3.X (C headers, such as greenlet.h)
  site-packages/etc      -> RUNTIME/etc
and drops the installer's lock file.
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


def merge(src: Path, dst: Path) -> int:
    """Move everything under src into dst, replacing files of the same name; remove src. Returns the files moved."""
    n = 0
    if not src.is_dir():
        return n
    for f in sorted(src.rglob("*")):
        if f.is_dir() and not f.is_symlink():
            continue
        target = dst / f.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() or target.is_file():
            target.unlink()
        shutil.move(str(f), str(target))
        n += 1
    shutil.rmtree(src)
    return n


def settle(site: Path, runtime: Path) -> dict[str, int]:
    """Put what an install into site-packages left there where a native pip puts it (see the module notes)."""
    version = site.parent.name                                   # python3.12
    moved = {"bin": len(move_scripts(site / "bin", runtime / "bin", runtime / "bin" / "python3")),
             "share": merge(site / "share", runtime / "share"),
             "include": merge(site / "include", runtime / "include" / version),
             "etc": merge(site / "etc", runtime / "etc")}
    (site / ".lock").unlink(missing_ok=True)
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
    moved = settle(site, runtime)
    print(f"cross_install: installed for {triple} into {site}; moved beside the runtime: {moved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
