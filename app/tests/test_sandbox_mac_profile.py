"""The Seatbelt profile a Mac's commands run in, judged here by a small reader of the profile (simulated: no Mac). It
follows sandbox-exec's rules: a path is judged by its real name, the last rule that matches wins."""
import os
import re
import shutil

import pytest

from meshpool_harness import fsnames
from meshpool_harness.core import sandbox as SB


def _parse(text):
    toks = re.findall(r'\(|\)|#"[^"]*"|"(?:\\.|[^"\\])*"|[^\s()"]+', text, re.S)
    assert "".join(toks) == re.sub(r"\s", "", text) or '"' in text
    stack = [[]]
    for t in toks:
        if t == "(":
            stack.append([])
        elif t == ")":
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(t)
    assert len(stack) == 1, "the profile's brackets do not match"
    return stack[0]


class Seatbelt:
    def __init__(self, argv):
        assert argv[:2] == ["sandbox-exec", "-p"]
        self.rules = _parse(argv[2])
        assert all(r[0] in ("version", "allow", "deny") for r in self.rules), "a path was read as a rule"

    @staticmethod
    def _hit(flt, path):
        kind, val = flt
        if kind == "regex":
            return re.search(val[2:-1], path) is not None
        val = re.sub(r"\\(.)", r"\1", val[1:-1], flags=re.S)
        return path == val or (kind == "subpath" and path.startswith(val.rstrip("/") + "/"))

    def ok(self, op, path):
        ans = True
        for r in self.rules:
            if r[0] == "version" or not any(op == o or (o.endswith("*") and op.startswith(o[:-1])) or o == "default"
                                            for o in r[1:] if isinstance(o, str)):
                continue
            flts = [x for x in r[1:] if isinstance(x, list)]
            if not flts or any(self._hit(f, str(path)) for f in flts):
                ans = r[0] == "allow"
        return ans

    def writes(self, path):
        return self.ok("file-write-data", path) and self.ok("file-write-create", path)

    def moves(self, path):
        return self.ok("file-write-unlink", path)


@pytest.fixture
def mac(tmp_path, monkeypatch):
    home = tmp_path / "Users" / "omar"
    for d in ("Library/Caches", ".cache", ".local/share", "Documents", ".ssh"):
        (home / d).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("MH_SANDBOX", "1")
    monkeypatch.delenv("UserInstallation", raising=False)
    monkeypatch.setattr(SB, "_data_folder", lambda: None)
    real = SB._writable
    # this host's /tmp holds the test's home: a Mac's does not
    monkeypatch.setattr(SB, "_writable", lambda *a: [p for p in real(*a) if p not in ("/tmp", "/var/tmp")])
    return home


def box(root, offline=False):
    return Seatbelt(SB.wrap(["bash", "-c", "x"], root, platform="darwin", which=lambda n: "/usr/bin/" + n, mode="ask",
                            offline=offline))


@pytest.mark.parametrize("offline", [False, True])
@pytest.mark.parametrize("name", ["plain", "Q3 numbers", 'Q3 "final"', "a[1] (b)", "back\\slash", "تقرير أسبوعي",
                                  "Re\u0301sume\u0301", 'x") (subpath "', "o'brien", "new\nline"])
def test_simulated_any_folder_name_is_writable_and_nothing_else(mac, name, offline):
    root = mac / "Documents" / name
    root.mkdir()
    b = box(root, offline)
    assert b.writes(root / "out.txt") and b.writes(root / "sub" / "x")
    assert b.writes("/dev/null") and b.writes("/dev/stderr") and b.writes("/dev/fd/2") and b.writes("/dev/ttys001")
    for p in (mac / "Documents" / "tax.txt", mac / ".zshrc", "/etc/hosts", "/Users/x", str(root) + "2/a", "/Applications/A.app/x"):
        assert not b.writes(p), p


def test_simulated_a_linked_project_is_named_by_where_it_is(mac, tmp_path):
    root = mac / "Documents" / "p"
    root.mkdir()
    os.symlink(root, mac / "link")
    b = box(mac / "link")
    assert b.writes(root / "a") and not b.writes(mac / "Documents" / "a")


@pytest.mark.parametrize("offline", [False, True])
@pytest.mark.parametrize("name", [".npm", ".cache", ".cargo", ".local"])
@pytest.mark.parametrize("to", ["", "Documents", ".ssh", "/etc", "Library"])
def test_simulated_a_cache_folder_replaced_by_a_link_opens_nothing(mac, offline, name, to):
    """`rm -rf ~/.npm; ln -s ~ ~/.npm` in one command made the whole home folder writable for the next one."""
    root = mac / "p"
    root.mkdir()
    (mac / name).mkdir(exist_ok=True)
    assert not box(root, offline).moves(mac / name) or offline        # the folder itself cannot be taken away
    shutil.rmtree(mac / name)
    os.symlink(to if to.startswith("/") else mac / to, mac / name)
    b = box(root, offline)
    for p in (mac / ".zshrc", mac / "Documents/tax.pdf", mac / ".ssh/authorized_keys", mac / "Library/LaunchAgents/x.plist",
              "/etc/hosts"):
        assert not b.writes(p), p
    assert b.writes(root / "a") and not b.moves(root)
    w = SB.wrap(["x"], root, platform="linux", which=lambda n: "/usr/bin/" + n, mode="ask", offline=offline)
    bound = str(mac / name) in [w[i + 1] for i, x in enumerate(w) if x == "--bind"]         # bubblewrap follows it too:
    assert not bound or to == "/etc"            # out of home it may (a person's bigger disk; a command cannot make it there)


@pytest.mark.parametrize("offline", [False, True])
@pytest.mark.parametrize("cache", ["plain", "disk", "home", "mac caches"])
def test_simulated_libreoffice_gets_a_profile_it_may_write(mac, tmp_path, offline, cache):
    """N4: with ~/.cache on another disk the command was given a profile folder the sandbox kept closed."""
    from urllib.parse import unquote, urlparse
    root = mac / "p"
    root.mkdir()
    if cache != "plain":
        (mac / ".cache").rmdir()
        to = {"disk": tmp_path / "Volumes" / "c", "home": mac / "Documents", "mac caches": mac / "Library/Caches"}[cache]
        to.mkdir(parents=True, exist_ok=True)
        os.symlink(to, mac / ".cache")
    argv = SB.wrap(["x"], root, platform="darwin", which=lambda n: "/usr/bin/" + n, mode="ask", offline=offline)
    ui = next(a for a in argv if a.startswith("UserInstallation="))
    assert Seatbelt(argv).writes(os.path.realpath(unquote(urlparse(ui.split("=", 1)[1]).path)) + "/user/x")


def test_linux_a_cache_on_another_disk_is_mounted_where_it_is(mac, tmp_path):
    """bubblewrap does not start when it is told to mount on a link."""
    disk = tmp_path / "disk"
    disk.mkdir()
    (mac / ".cache").rmdir()
    os.symlink(disk, mac / ".cache")
    root = mac / "p"
    root.mkdir()
    for offline in (False, True):
        w = SB.wrap(["x"], root, platform="linux", which=lambda n: "/usr/bin/" + n, mode="ask", offline=offline)
        to = [w[i + 2] for i, x in enumerate(w) if x in ("--bind", "--ro-bind")]
        assert str(disk) in to and not any(os.path.islink(p) or os.path.realpath(p) != p for p in to if p.startswith(str(mac)))


def test_simulated_a_cache_linked_inside_the_cache_folder_stays_open(mac):
    root = mac / "p"
    root.mkdir()
    (mac / ".cache" / "npm").mkdir()
    os.symlink(mac / ".cache" / "npm", mac / ".npm")
    assert box(root).writes(mac / ".cache/npm/x") and str(mac / ".npm") in SB._writable(root)


def test_simulated_go_and_pip_caches_of_a_mac_are_writable_but_not_other_apps_caches(mac):
    root = mac / "p"
    root.mkdir()
    for offline in (False, True):
        b = box(root, offline)
        assert b.writes(mac / "Library/Caches/go-build/00/x") and b.writes(mac / "Library/Caches/pip/x")
        assert not b.writes(mac / "Library/Caches/com.apple.Safari/x")


def test_simulated_a_closed_folder_cannot_be_moved_out_of_the_way(mac, monkeypatch):
    """`mv .git g; echo evil > g/hooks/pre-commit; mv g .git` changed a hook that runs outside the sandbox."""
    root = mac / "Documents" / "p"
    (root / ".git" / "hooks").mkdir(parents=True)
    (root / ".git" / "config").write_text("")
    b = box(root, offline=True)
    assert not b.writes(root / ".git/hooks/pre-commit") and not b.writes(root / ".git/config")
    assert not b.moves(root / ".git") and not b.moves(root)
    assert b.writes(root / ".git/index") and b.moves(root / ".git/index.lock") and b.moves(root / "old.txt")
    data = mac / ".local" / "share" / "meshpool"
    data.mkdir()
    monkeypatch.setattr(SB, "_data_folder", lambda: str(data))
    b = box(root)
    assert not b.writes(data / "permissions.json") and not b.moves(mac / ".local/share") and b.writes(mac / ".local/bin/x")


def test_simulated_keys_stay_unreadable_without_a_question(mac):
    root = mac / "p"
    root.mkdir()
    (mac / ".netrc").write_text("x")
    b = box(root, offline=True)
    assert not b.ok("file-read-data", mac / ".ssh/id_rsa") and not b.ok("file-read-data", mac / ".netrc")
    assert b.ok("file-read-data", mac / "Documents/a") and not b.ok("network-outbound", "x")


def test_a_project_typed_in_another_case_is_named_as_the_disk_names_it(mac, monkeypatch):
    root = mac / "Documents" / "Proj"
    root.mkdir()
    real = os.path.lexists
    monkeypatch.setattr(fsnames, "CASELESS", True)
    monkeypatch.setattr(fsnames.os.path, "lexists", lambda p: real(p) or str(p).lower() == str(root).lower())
    assert box(mac / "Documents" / "proj").writes(root / "a")
