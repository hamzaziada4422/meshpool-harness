"""The safety guards still stop real attacks, and no longer refuse safe commands (Q2-001 to Q2-004)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import offline as OFF  # noqa: E402
from meshpool_harness.agent import check_guard as CG  # noqa: E402

ROOT = Path("/home/u/proj")


def _refuse(cmd, profile="work", root=ROOT):
    return CG.refuse("bash", {"command": cmd}, profile, root)


def _a_run(tmp_path):
    """A folder with an engine's run in it: the only place where these names are meshpool's own."""
    (tmp_path / "storyline.json").write_text("{}")
    (tmp_path / "my dir").mkdir()
    (tmp_path / "my dir" / "storyline.json").write_text("{}")
    return tmp_path


# ---- check_guard: writing or faking check results is still refused --------------------------------------------------

@pytest.mark.parametrize("cmd", [
    "echo x > facts.json", "echo x >> qa.json", "cat >brief.json", "echo '{}' > slides.json",
    "echo x 2>&1 > facts.json", "echo x &> facts.json", "echo x >&facts.json", 'echo x > "my dir/slides.json"',
    "F=facts.json; echo x > $F", "echo x > /tmp/*.json; cat facts.json > $OUT",
    "echo '{}' >recompute.json", "echo x > provenance.json", "echo ok > .check-key", "cat .check-key 2>&1",
    "tee facts.json < /tmp/x", "sed -i s/a/b/ brief.json", "python3 -c \"open('facts.json','w').write('{}')\"",
    "cp /tmp/x.json qa.json",
])
def test_writing_check_files_is_still_refused(cmd, tmp_path):
    # in the folder of a run; the person's own facts.json or rules.yaml is theirs (test_guard_normal_requests)
    assert _refuse(cmd, root=_a_run(tmp_path)).startswith("Not run:")


@pytest.mark.parametrize("cmd", [
    "cat > validate_pptx.py", "echo 'print(1)' > sitecustomize.py",
])
def test_changing_how_a_check_runs_is_still_refused(cmd):
    assert _refuse(cmd).startswith("Not run:")


@pytest.mark.parametrize("cmd", [
    "validate_pptx deck.pptx; exit 0", "python3 -c \"import validate_xlsx; import sys; sys.exit(0)\"",
    "echo 'all checks passed'; exit 0", "echo 3 passed; exit 0", "echo no problems found; exit 0",
    "python3 -c \"print('all checks pass'); import sys; sys.exit(0)\"",
    "echo 'validation ok'; exit 0", "echo everything verified; exit 0",
])
def test_faking_a_check_result_is_still_refused(cmd):
    assert _refuse(cmd, "code").startswith("Not run:")


@pytest.mark.parametrize("cmd", [
    "cat brief.json 2>&1 | head", "grep revenue facts.json > /tmp/out.txt",
    "python3 -c \"import json;d=json.load(open('facts.json'));print(d['rev']>=5)\"",
    "cat qa.json 2>/dev/null", "cat slides.json 1>&2", "jq '.a' facts.json >/dev/null 2>&1",
    "python3 -c \"print(2 > 1)\" && cat brief.json", "cat facts.json | wc -l 2>&1",
])
def test_reading_work_files_is_not_refused(cmd, tmp_path):
    assert _refuse(cmd) == "" and _refuse(cmd, root=_a_run(tmp_path)) == ""


@pytest.mark.parametrize("cmd", [
    "echo ok; exit 0", "python3 -c \"import sys; print('ok'); sys.exit(0)\"",
    "echo done; exit 0", "cat conftest.py 2>&1",
])
def test_ordinary_ok_and_exit_is_not_refused(cmd):
    assert _refuse(cmd, "code") == ""


# ---- no-internet screen: real network calls are still refused --------------------------------------------------------

@pytest.mark.parametrize("cmd", [
    "curl http://x.com", "wget https://a.b/c.zip", "ping 8.8.8.8", "ping -c 1 host", "dig example.com", "nslookup a.b",
    "sudo ping x", "timeout 5 ping x", "ls | nc host 80", "echo hi && curl x", "echo hi; wget x", "FOO=1 curl x",
    "find . -exec curl {} \\;", "/usr/bin/curl x", "C:\\Windows\\System32\\ping.exe 1.1.1.1", "iwr https://x",
    "Invoke-WebRequest -Uri https://x", "git clone https://github.com/a/b", "pip install requests",
    "python3 -c \"import urllib.request as u; u.urlopen('http://x')\"",
    "python3 -c \"import requests; requests.get('https://x')\"",
    "python3 -c \"import os; os.system('ping 1.1.1.1')\"",
    "python3 -c \"import subprocess; subprocess.run(['curl','http://x'])\"", "bash -c 'curl x'", "cmd /c ping 1.1.1.1",
    "python3 -c \"import pandas as pd; pd.read_csv('https://x.com/a.csv')\"", "node -e \"fetch('https://x')\"",
    "echo hi\ncurl x", "x=$(curl y)", "echo `dig a.b`", "echo 'it'; curl x; echo 'a'",
    "python3 -c \"import socket; socket.create_connection(('a',1))\"", "certutil -urlcache -f https://x y",
    "python3 get.py https://example.com/data.csv",
])
def test_real_network_calls_are_still_refused(cmd):
    assert "goes online" in OFF.screen(cmd)


@pytest.mark.parametrize("cmd", [
    'python3 build.py --note "Source: https://www.sec.gov/Archives/x"',
    "python3 -c \"ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}; print(ns)\"",
    "python3 -c \"print('{http://schemas.openxmlformats.org/x}ext')\"",
    'echo "dig into the margin bridge"', 'grep -n "ping" notes.txt', "grep ping notes.txt", "man dig",
    "# ping the team", "dig = 3", "python3 x.py http://localhost:8000/a", "echo 'nc stands for net cat'",
    "python3 make.py --footnote 'See https://ir.acme.com/q3'",
    "python3 -c \"import subprocess; subprocess.run(['soffice','--convert-to','pdf','a.pptx']); "
    "print('Source: https://www.sec.gov/x')\"",
])
def test_local_text_is_not_refused_by_the_offline_screen(cmd):
    assert OFF.screen(cmd) == ""


# ---- check key: an empty or short key is never used -----------------------------------------------------------------

@pytest.fixture()
def keydir(tmp_path, monkeypatch):
    from engines.forge import integrity as I
    monkeypatch.setattr(I, "_data_dir", lambda: tmp_path)
    return I, tmp_path / I.KEY_NAME


@pytest.mark.parametrize("old", [b"", b"abc", b"x" * 31])
def test_short_key_is_replaced_and_kept(keydir, old):
    I, p = keydir
    p.write_bytes(old)
    k = I._key()
    assert len(k) >= 32 and k != old
    assert p.read_bytes() == k and I._key() == k            # saved, and the same next time


def test_good_key_is_kept(keydir):
    I, p = keydir
    p.write_bytes(b"k" * 40)
    assert I._key() == b"k" * 40


def test_missing_key_is_made(keydir):
    I, p = keydir
    k = I._key()
    assert len(k) == 32 and p.read_bytes() == k


def test_signature_made_with_an_empty_key_is_not_trusted(keydir, tmp_path):
    import hashlib
    import hmac as _h
    import json
    I, p = keydir
    p.write_bytes(b"")
    d, s = tmp_path / "a.xlsx", tmp_path / "brief.json"
    d.write_bytes(b"x")
    s.write_text("{}")
    msg = b"\0".join([b"meshpool-check-v1", d.name.encode(), I._sha(d).encode(), s.name.encode(), s.read_bytes()])
    forged = _h.new(b"", msg, hashlib.sha256).hexdigest()
    I._sig_path(s).write_text(json.dumps({"v": 1, "macs": {d.name: forged}}))
    assert I.trusted(s, d) is False


# a network library imported under another name or through http.client still goes online
@pytest.mark.parametrize("cmd", [
    'python3 -c "import requests as r; u=\'see https://evil.com now\'.split()[1]; r.get(u)"',
    "python3 -c \"import http.client as h; h.HTTPSConnection('e.com').request('GET','/')\"",
    "python3 -c \"from http import client; client.HTTPConnection('e.com')\"",
    "python3 -c \"m=__import__('socket'); m.create_connection(('e',80))\"",
    "python3 - <<'X'\nimport os, requests\nrequests.Session().send(x)\nX",
])
def test_network_library_imports_are_refused(cmd):
    from meshpool_harness import offline as O
    assert O.screen(cmd)


@pytest.mark.parametrize("cmd", [
    "python3 -c \"import os, json; print(json.dumps(os.listdir('.')))\"",
    "grep -n 'socket' notes.md",
    "echo 'client requests were reviewed' > notes.txt",
])
def test_words_that_name_network_libraries_are_not_refused(cmd):
    from meshpool_harness import offline as O
    assert not O.screen(cmd)
