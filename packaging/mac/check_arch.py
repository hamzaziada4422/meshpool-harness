"""Every program and library in a Mac app must carry code for the CPU the app is for.

Usage: python3 check_arch.py Meshpool.app arm64|x86_64

The Apple silicon app is built on an Intel Mac (GitHub's Apple silicon machines are often unavailable), and a package
compiled there from source would come out for the Intel CPU: it would only run under Rosetta, or not at all. This finds
any Mach-O file (thin or universal) without the app's architecture. The few files that are that way on purpose are
listed below with the reason; the native builds of Nov 30 2026 had exactly these and no others.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

CPU = {0x01000007: "x86_64", 0x0100000C: "arm64", 7: "i386", 12: "arm"}
ALLOWED = {
    "arm64": {
        # pandoc 2.19.2 is the newest that runs on macOS 11 (packaging/bundled_tools.py) and was never built for Apple
        # silicon: its Apple silicon wheel carries the Intel program, which runs under Rosetta.
        "Contents/Resources/app/vendor/pandoc/pandoc",
        # debugpy's helper for attaching to Intel processes; the app never loads it.
        "Contents/Resources/python/lib/python3.12/site-packages/debugpy/_vendored/pydevd/pydevd_attach_to_process/"
        "attach_x86_64.dylib",
    },
    "x86_64": set(),
}


def archs(path: Path) -> list[str] | None:
    """The architectures in a Mach-O file, or None when it is not one."""
    try:
        with open(path, "rb") as f:
            head = f.read(8)
            if len(head) < 8:
                return None
            magic = struct.unpack(">I", head[:4])[0]
            if magic in (0xCAFEBABE, 0xCAFEBABF):                # universal
                n = struct.unpack(">I", head[4:8])[0]
                if n > 20:                                       # a Java class file starts with the same bytes
                    return None
                size = 20 if magic == 0xCAFEBABE else 32
                out = []
                for i in range(n):
                    f.seek(8 + i * size)
                    out.append(CPU.get(struct.unpack(">i", f.read(4))[0], "?"))
                return out
            for order in ("<", ">"):
                if struct.unpack(order + "I", head[:4])[0] in (0xFEEDFACE, 0xFEEDFACF):
                    return [CPU.get(struct.unpack(order + "i", head[4:8])[0], "?")]
    except OSError:
        return None
    return None


def check(app: Path, arch: str) -> tuple[int, dict[str, list[str]]]:
    """(number of Mach-O files, {relative path: its architectures} for those without `arch` that are not allowed)."""
    n, bad = 0, {}
    for p in sorted(app.rglob("*")):
        if p.is_symlink() or not p.is_file():
            continue
        a = archs(p)
        if a is None:
            continue
        n += 1
        rel = p.relative_to(app).as_posix()
        if arch not in a and rel not in ALLOWED.get(arch, set()):
            bad[rel] = a
    return n, bad


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[2] not in ALLOWED:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    app, arch = Path(argv[1]), argv[2]
    n, bad = check(app, arch)
    for rel, a in bad.items():
        print(f"ERROR: {rel} has {', '.join(a)} code, not {arch}")
    print(f"{app.name}: {n} programs and libraries, {len(bad)} without {arch}")
    return 1 if bad or n == 0 else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
