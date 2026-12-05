"""The Apple silicon app is built on an Intel Mac (GitHub's Apple silicon machines are often unavailable). These cover the
helpers that make that safe: cross_install.py, check_arch.py, old_macos_wheels.py --target, and the scripts that must
not run an Apple silicon program on an Intel Mac."""
import os
import importlib.util
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MAC = ROOT / "packaging" / "mac"


def _load(name: str):
    sys.path.insert(0, str(MAC))
    try:
        spec = importlib.util.spec_from_file_location(name, MAC / f"{name}.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path.remove(str(MAC))


def _thin(path: Path, cpu: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<IiiI", 0xFEEDFACF, cpu, 0, 6) + b"\0" * 64)
    return path


def _fat(path: Path, cpus: list[int]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    head = struct.pack(">II", 0xCAFEBABE, len(cpus)) + b"".join(struct.pack(">iiIII", c, 0, 4096, 64, 12) for c in cpus)
    path.write_bytes(head + b"\0" * 64)
    return path


ARM, X86 = 0x0100000C, 0x01000007


def test_check_arch_finds_a_program_without_the_apps_cpu(tmp_path):
    ca = _load("check_arch")
    app = tmp_path / "Meshpool.app"
    _thin(app / "Contents/MacOS/Meshpool", ARM)
    _fat(app / "Contents/Resources/python/lib/libx.dylib", [X86, ARM])          # universal: fine
    _thin(app / "Contents/Resources/python/lib/compiled_here.so", X86)          # built from source on the Intel Mac
    _thin(app / "Contents/Resources/app/vendor/pandoc/pandoc", X86)             # allowed, with the reason in the file
    (app / "Contents/Resources/Hello.class").write_bytes(struct.pack(">II", 0xCAFEBABE, 52) + b"\0" * 32)  # Java
    n, bad = ca.check(app, "arm64")
    assert n == 4 and bad == {"Contents/Resources/python/lib/compiled_here.so": ["x86_64"]}
    assert ca.main(["check_arch.py", str(app), "arm64"]) == 1
    (app / "Contents/Resources/python/lib/compiled_here.so").unlink()
    assert ca.main(["check_arch.py", str(app), "arm64"]) == 0
    # the Intel app has no exceptions: judged for x86_64, the arm64 launcher is the one wrong file
    assert ca.check(app, "x86_64")[1] == {"Contents/MacOS/Meshpool": ["arm64"]}
    assert ca.ALLOWED["x86_64"] == set()


@pytest.mark.skipif(os.name == "nt", reason="the Mac build runs on a Mac or Linux build machine, where files carry execute permission bits")
def test_cross_install_moves_the_commands_to_the_runtime_and_starts_its_python(tmp_path):
    ci = _load("cross_install")
    rt = tmp_path / "rt" / "python"
    site = rt / "lib" / "python3.12" / "site-packages"
    (site / "bin").mkdir(parents=True)
    (rt / "bin").mkdir(parents=True)
    (site / "bin" / "pytest").write_text("#!/build/host/python/bin/python3.12\nimport sys\nsys.exit(0)\n")
    (site / "bin" / "ruff").write_bytes(struct.pack("<I", 0xFEEDFACF) + b"\0" * 16)   # a program, moved as it is
    (rt / "bin" / "pytest").write_text("old")                                          # replaced
    moved = ci.move_scripts(site / "bin", rt / "bin", rt / "bin" / "python3")
    assert moved == ["pytest", "ruff"] and not (site / "bin").exists()
    text = (rt / "bin" / "pytest").read_text()
    assert text.splitlines()[0] == f"#!{rt / 'bin' / 'python3'}" and text.endswith("sys.exit(0)\n")
    assert (rt / "bin" / "pytest").stat().st_mode & 0o111
    assert (rt / "bin" / "ruff").read_bytes().startswith(struct.pack("<I", 0xFEEDFACF))
    assert ci.site_packages(rt) == site


def test_cross_install_runs_uv_for_the_target_with_this_python(tmp_path, monkeypatch):
    ci = _load("cross_install")
    rt = tmp_path / "python"
    ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    (rt / "lib" / f"python{ver}" / "site-packages").mkdir(parents=True)
    calls = []
    monkeypatch.setattr(ci.subprocess, "run", lambda cmd, check: calls.append(cmd))
    assert ci.main(["cross_install.py", str(rt), "aarch64-apple-darwin", "--", "-r", "req.txt"]) == 0
    cmd = calls[0]
    assert cmd[:4] == [sys.executable, "-m", "uv", "pip"] and cmd[-2:] == ["-r", "req.txt"]
    for a, b in (("--python-platform", "aarch64-apple-darwin"), ("--python-version", ver), ("--python", sys.executable)):
        assert cmd[cmd.index(a) + 1] == b
    assert cmd[cmd.index("--target") + 1] == str(rt.resolve() / "lib" / f"python{ver}" / "site-packages")


def test_old_wheels_into_another_cpus_runtime_say_which_platform(tmp_path, monkeypatch):
    """pip refuses an Apple silicon wheel on an Intel Mac unless it is told the target platform (seen when the swap was
    first run against a cross-installed runtime)."""
    ow = _load("old_macos_wheels")

    class Dist:
        metadata = {"Name": "playwright"}
        version = "1.65.2"
        files = None

        def read_text(self, name):
            return "Tag: py3-none-macosx_14_0_arm64\n"

    seen = {}
    monkeypatch.setattr(ow.metadata, "distributions", lambda path=None: seen.setdefault("path", path) and [Dist()])
    monkeypatch.setattr(ow, "needs", lambda d, arch: (13, 5))
    calls = []

    def run(cmd, check=False):
        calls.append(cmd)
        if "download" in cmd:
            d = Path(cmd[cmd.index("-d") + 1])
            (d / "playwright-1.65.2-py3-none-macosx_11_0_arm64.whl").write_bytes(b"")

        class R:
            returncode = 0
        return R()
    monkeypatch.setattr(ow.subprocess, "run", run)
    monkeypatch.setattr(sys, "argv", ["old_macos_wheels.py", "arm64", "11.0", "--target", str(tmp_path)])
    ow.main()
    assert seen["path"] == [str(tmp_path.resolve())]
    install = calls[-1]
    assert "install" in install and install[install.index("--target") + 1] == str(tmp_path.resolve())
    assert "--only-binary=:all:" in install and "macosx_11_0_arm64" in install and "--force-reinstall" not in install


def test_nothing_runs_an_apple_silicon_program_on_an_intel_mac():
    git = (MAC / "build_git.sh").read_text()
    assert 'elif [ "$(uname -m)" = arm64 ]; then v="$("$OUT/bin/git" --version)"' in git
    repack = (MAC / "repack.sh").read_text()
    assert 'PY="${MAC_HOST_PYTHON:-$PY}"' in repack
    build = (ROOT / "packaging" / "build_all.py").read_text()
    assert 'if plat == "mac-arm64" and platform.machine() != "arm64":' in build
    assert 'os.environ.get("MESHPOOL_HOST_PYTHON")' in build
    smoke = (MAC / "smoke_dmg.sh").read_text()
    assert '"$R/git/bin/git" --version' in smoke                  # the Git build could not start it, so the smoke test does


@pytest.mark.skipif(os.name == "nt", reason="the Mac build runs on a Mac or Linux build machine, where files carry execute permission bits")
@pytest.mark.parametrize("plat, machine, host_runs_target", [
    ("mac-arm64", "x86_64", False), ("mac-arm64", "arm64", True), ("mac-x64", "arm64", True), ("mac-x64", "x86_64", True)])
def test_the_chromium_download_uses_a_python_this_mac_can_run(monkeypatch, tmp_path, plat, machine, host_runs_target):
    spec = importlib.util.spec_from_file_location("build_all_x", ROOT / "packaging" / "build_all.py")
    ba = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ba)
    exe = tmp_path / "rt" / "bin" / "python3"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    monkeypatch.setitem(ba.RT, plat, tmp_path / "rt")
    monkeypatch.setattr(ba.sys, "platform", "darwin")
    monkeypatch.setattr(ba.platform, "machine", lambda: machine)
    monkeypatch.setenv("MESHPOOL_HOST_PYTHON", "/host/python3")
    used = []

    class Stop(Exception):
        pass

    def run(cmd, env=None):
        used.append(cmd[0])
        raise Stop
    monkeypatch.setattr("subprocess.run", run)
    fn = next(getattr(ba, n) for n in dir(ba) if "chromium" in n.lower() and callable(getattr(ba, n)))
    with pytest.raises(Stop):
        fn(tmp_path / "app", plat)
    assert used == [str(exe) if host_runs_target else "/host/python3"]


def test_settle_puts_data_files_and_headers_where_a_native_pip_does(tmp_path):
    """The first cross-built app (run 46502136646) had Jupyter's kernel spec and nbconvert's templates in
    site-packages/share and greenlet's header in site-packages/include: uv's --target puts them there, a native pip
    puts them beside the runtime, where Jupyter looks. Compared with the native build of Nov 30, file by file."""
    ci = _load("cross_install")
    rt = tmp_path / "python"
    site = rt / "lib" / "python3.12" / "site-packages"
    for rel in ("share/jupyter/kernels/python3/kernel.json", "share/jupyter/nbconvert/templates/lab/index.html.j2",
                "include/greenlet/greenlet.h", "etc/jupyter/nbconfig/x.json", ".lock", "numpy/__init__.py"):
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        (site / rel).write_text(rel)
    (site / "bin").mkdir()
    (site / "bin" / "jupyter").write_text("#!/host/python3\nprint(1)\n")
    (rt / "share" / "jupyter" / "kernels" / "python3").mkdir(parents=True)
    (rt / "share" / "jupyter" / "kernels" / "python3" / "kernel.json").write_text("old")       # replaced
    moved = ci.settle(site, rt)
    assert moved == {"bin": 1, "share": 2, "include": 1, "etc": 1}
    assert (rt / "share/jupyter/kernels/python3/kernel.json").read_text() == "share/jupyter/kernels/python3/kernel.json"
    assert (rt / "share/jupyter/nbconvert/templates/lab/index.html.j2").is_file()
    assert (rt / "include/python3.12/greenlet/greenlet.h").is_file() and (rt / "etc/jupyter/nbconfig/x.json").is_file()
    assert (rt / "bin" / "jupyter").read_text().startswith(f"#!{rt / 'bin' / 'python3'}\n")
    assert sorted(p.name for p in site.iterdir()) == ["numpy"]                       # packages stay, the rest moved
