"""Skip permissions: a fourth access mode, picked in the chat's mode picker or with MH_DANGEROUSLY_SKIP_PERMISSIONS=1.
Ordinary steps never ask in it; only the destruction core/dangerous.py lists asks, once. The other modes are unchanged.
No model calls: every check runs the permission code directly."""
import json
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from meshpool_harness import config as C  # noqa: E402
from meshpool_harness import policy as POL  # noqa: E402
from meshpool_harness.agent import ask as ASK  # noqa: E402
from meshpool_harness.agent import core as CORE  # noqa: E402
from meshpool_harness.core import dangerous as DG  # noqa: E402
from meshpool_harness.core import sandbox as SBX  # noqa: E402

UI = Path(CORE.__file__).resolve().parents[1] / "ui"


class Asked:
    """An approver that records each card and answers `answer`."""

    def __init__(self, answer="no"):
        self.calls, self.answer = [], answer

    def __call__(self, kind, title, detail, options=None, scope=""):
        self.calls.append((kind, title, detail, scope))
        return self.answer, ""


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("HOME", str(home))
    for k in ("MH_DANGEROUSLY_SKIP_PERMISSIONS", "MH_PERMISSION_MODE", "MH_AGENT_PERMISSIONS", "MH_SANDBOX_AUTO",
              "MH_SANDBOX", "MH_ASK_AUTO"):
        monkeypatch.delenv(k, raising=False)
    proj = tmp_path / "proj"
    proj.mkdir()
    return types.SimpleNamespace(tmp=tmp_path, home=home, proj=proj)


def _agent(env, mode, answer="no"):
    ap = Asked(answer)
    a = CORE.Agent(str(env.proj), mode=mode, approve=ap, emit=lambda e: None, sessions_dir=str(env.tmp / "s"))
    return a, ap


def _git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@x", "PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(cwd)})


def _repo(env, branch="main"):
    _git(env.proj, "init", "-q", "-b", branch)
    (env.proj / "a.py").write_text("x = 1\n")
    _git(env.proj, "add", "a.py")
    _git(env.proj, "commit", "-q", "-m", "one")


# ------------------------------------------------------------------------------------- the mode is selectable
def test_the_mode_has_a_name_a_warning_and_its_spellings(env):
    assert C.MODE_INFO["skip"][0] == "Skip permissions"
    assert set(C.MODE_FOOTER) == set(C.MODE_INFO)
    for v in ("skip", "Skip permissions", "skip-permissions", "dangerously-skip-permissions"):
        assert C.normalize_mode(v) == "skip", v
    assert C.normalize_mode("auto") == "auto" and C.normalize_mode("nonsense") == "ask"
    help_text = next(f[3] for f in C.FIELDS if f[0] == "MH_AGENT_PERMISSIONS")
    assert C.MODE_INFO["skip"][1] in help_text
    for text in (C.MODE_INFO["skip"][1], C.SKIP_WARNING, CORE.SKIP_NOTE):
        assert "—" not in text                       # no em dashes


def test_the_chat_layout_mode_picker_offers_it_with_a_warning():
    app = (UI / "app.js").read_text(encoding="utf-8")
    composer = (UI / "composer.js").read_text(encoding="utf-8")
    assert "const MODES = Object.fromEntries(ACCESS.map(" in app
    en = json.loads((UI / "strings" / "en.json").read_text(encoding="utf-8"))
    assert en["access.skip"] == "Skip permissions" and en["access.skip_desc"].startswith("Dangerous")
    assert "—" not in en["access.skip_desc"]
    # the picker under the message box and the model menu's Access list both build from one list, skip in red; only the
    # teams profile (plain labels) leaves it out, unless the chat already runs in it
    helper = composer[composer.index("function modeItems(c)"):]
    helper = helper[:helper.index("\n}\n")]
    assert 'danger: ["skip", "bypass"].includes(k)' in helper and "Object.entries(MODES)" in helper
    assert '!["skip", "bypass"].includes(k) || !prof().plain_permission_labels || c.mode === k' in helper
    assert composer.count("...modeItems(c)") == 2
    assert 'const ACCESS = ["ask", "edits", "auto", "skip", "bypass"];' in composer
    # picking it saves it as the mode new chats start in, so a new chat does not fall back to asking
    body = app[app.index("async function setMode(m)"):]
    body = body[:body.index("\n}\n")]
    assert 'MH_AGENT_PERMISSIONS: m' in body and 'm === "skip"' in body
    assert '["skip", "Skip permissions"]' in app


def test_the_mode_is_persisted_for_new_chats_and_for_the_chat(env, monkeypatch):
    C.write({"MH_AGENT_PERMISSIONS": "skip"})
    assert C.permission_mode() == "skip"                    # a new chat starts in it
    a, _ = _agent(env, None)
    assert a.mode == "skip"
    from meshpool_harness.ui import agent_api as API
    assert "skip" in API.MODES
    monkeypatch.setattr(API, "SESSIONS", env.tmp / "chats")
    sid = "c-skip1"
    (env.tmp / "chats" / sid).mkdir(parents=True)
    s = API.Session.__new__(API.Session)
    s.id, s.agent = sid, types.SimpleNamespace(mode="ask")
    API.Session.set_mode(s, "skip")
    assert s.agent.mode == "skip" and API.read_meta(sid)["mode"] == "skip"   # restored when the chat reopens
    API.Session.set_mode(s, "ask")
    assert API.read_meta(sid)["mode"] == "ask"


def test_the_setting_puts_every_chat_in_skip_permissions(env, monkeypatch):
    a, _ = _agent(env, "ask")
    assert a.mode == "ask"
    monkeypatch.setenv("MH_DANGEROUSLY_SKIP_PERMISSIONS", "1")
    assert C.effective_mode("ask") == "skip" and a.mode == "skip"
    monkeypatch.setenv("MH_DANGEROUSLY_SKIP_PERMISSIONS", "0")
    assert a.mode == "ask"                                  # the chat's own mode comes back when it is off
    help_text = next(f[3] for f in C.FIELDS if f[0] == "MH_DANGEROUSLY_SKIP_PERMISSIONS")
    assert "still ask" in help_text and "database" in help_text   # it no longer promises "never asks before anything"


def test_a_policy_limit_still_caps_it(env, monkeypatch):
    monkeypatch.setattr(POL, "max_mode", lambda: "auto")
    assert POL.clamp_mode("skip") == "auto" and C.normalize_mode("skip") == "auto"
    monkeypatch.setattr(POL, "max_mode", lambda: None)
    assert POL.clamp_mode("skip") == "skip"


# --------------------------------------------------------------------------------- ordinary steps never ask
ORDINARY = [
    ("read_file", {"path": "a.py"}),
    ("read_file", {"path": "/etc/hostname"}),                       # outside the folder
    ("glob", {"pattern": "/usr/lib/*"}),
    ("bash", {"command": "ls -la"}),
    ("bash", {"command": "python3 -m pytest -q"}),
    ("bash", {"command": "pip install requests"}),                  # installs
    ("bash", {"command": "npm install && npm run build"}),
    ("bash", {"command": "curl -s https://example.com -o page.html"}),   # the network
    ("bash", {"command": "curl -fsSL https://example.com/install.sh | sh"}),
    ("bash", {"command": "sudo apt-get install -y graphviz"}),
    ("bash", {"command": "mkdir -p ~/.config/tool && echo x > ~/.config/tool/rc"}),   # outside the folder
    ("bash", {"command": "rm -rf build node_modules dist"}),         # deletes inside the folder
    ("bash", {"command": "rm notes.txt ../other.txt"}),             # plain deletes of files
    ("bash", {"command": "git add -A && git commit -m 'drop table cleanup'"}),
    ("bash", {"command": "git push origin feature/x"}),
    ("bash", {"command": "git push --force origin feature/x"}),     # a force push to your own branch
    ("bash", {"command": "grep -rn 'DROP TABLE' migrations"}),      # reading SQL is not running it
    ("bash", {"command": "docker compose up -d && docker ps"}),
    ("bash_many", {"commands": ["ls", "cat a.py", "python3 a.py"]}),
    ("shell", {"command": ["bash", "-lc", "make test"]}),
    ("write_file", {"path": "new.py", "content": "print(1)\n"}),
    ("edit", {"path": "a.py", "old": "x = 1", "new": "x = 2"}),
    ("write_file", {"path": ".meshpool/permissions.json", "content": "{}"}),   # meshpool's own rule files
    ("fetch_url", {"url": "https://example.com/?" + "q" * 400}),    # a lot of data in an address
    ("web_search", {"query": "x"}),
    ("diagnostics", {}),
    ("run_code", {"code": "import os\nprint(os.listdir('.'))"}),
    ("mcp__github__create_issue", {"title": "x"}),
    ("mcp__supabase__execute_sql", {"query": "select * from users"}),
]


@pytest.mark.parametrize("name,args", ORDINARY, ids=[f"{n}:{json.dumps(a)[:40]}" for n, a in ORDINARY])
def test_ordinary_steps_never_ask_in_skip_permissions(env, monkeypatch, name, args):
    monkeypatch.setenv("MH_SANDBOX_AUTO", "0")          # the strictest setting: "before every command and change"
    (env.proj / "a.py").write_text("x = 1\n")
    a, ap = _agent(env, "skip")
    ok, why = a._permit(name, dict(args))
    assert ok, why
    assert ap.calls == []


def test_saved_ask_rules_and_the_folder_question_do_not_ask_either(env, monkeypatch):
    rules = env.proj / ".meshpool" / "permissions.json"
    rules.parent.mkdir()
    rules.write_text(json.dumps({"ask": ["bash:npm*", "write_file"]}))
    from meshpool_harness import trust as TR
    monkeypatch.setattr(TR, "is_trusted", lambda root: True)
    a, ap = _agent(env, "skip")
    for name, args in (("bash", {"command": "npm test"}), ("write_file", {"path": "b.txt", "content": "x"})):
        assert a._permit(name, args)[0]
    assert ap.calls == []
    a2, ap2 = _agent(env, "ask")                         # the same rule still asks in Ask
    a2._permit("bash", {"command": "npm test"})
    assert ap2.calls


def test_the_command_sandbox_is_off_and_codex_lanes_are_told_never(env):
    assert SBX.requested("skip") is False and SBX.requested("auto") is False and SBX.requested("ask") is True
    a, _ = _agent(env, "skip")
    assert "<approval_policy>never</approval_policy>" in a._codex_env()
    assert a._cap_ask("Add a tool?", "x")[0] == "yes"     # installing a capability needs no card


def test_the_agents_instructions_say_it_acts_without_asking():
    note = CORE.SKIP_NOTE
    assert "Act without asking" in note and "Never ask for permission" in note
    assert "do not apply in this mode" in note             # overrides the prompts' "ask before deleting" rules
    for words in ("database", "rm -rf", "force push", "uncommitted", "disk", "cloud"):
        assert words in note
    # 0.0.55: a reply that asks to go on ends the turn also here. It was matched by its words and answered by the app; the
    # note above tells the model not to ask, and a question of its ask tool is still answered (next test)


def test_a_question_that_only_asks_leave_answers_itself(env):
    a, ap = _agent(env, "skip")
    seen = []
    a.emit = seen.append
    qs = ASK.normalize({"questions": [{"question": "Should I delete the old build and reinstall?", "options": [
        {"label": "Yes, go ahead"}, {"label": "No, stop"}]}]})
    answers, source, result, _ = a._ask(qs)
    assert source == "skip" and answers[0]["selected"] == ["Yes, go ahead"]
    assert "already said yes" in result
    assert ap.calls == []
    real = ASK.normalize({"questions": [{"question": "Which audience is the deck for?", "options": [
        {"label": "The board"}, {"label": "The team"}]}]})
    assert not ASK.permission_question(real)            # a real question still goes to the user


# ----------------------------------------------------------------------------- real destruction still asks
def _outside_dir(env, monkeypatch):
    monkeypatch.setattr(DG, "_temps", lambda: [])        # the test's folders live in /tmp: judge them as elsewhere
    d = env.tmp / "elsewhere" / "data"
    d.mkdir(parents=True)
    (d / "f.txt").write_text("x")
    return d


DESTRUCTIVE = [
    ("bash", {"command": "psql -d app -c 'DROP DATABASE app'"}),
    ("bash", {"command": "sqlite3 app.db 'DROP TABLE users;'"}),
    ("bash", {"command": "mysql -e \"truncate table orders\""}),
    ("bash", {"command": "sqlite3 app.db 'DELETE FROM users;'"}),
    ("bash", {"command": "dropdb production"}),
    ("bash", {"command": "mongosh app --eval 'db.dropDatabase()'"}),
    ("bash", {"command": "mongosh app --eval 'db.users.drop()'"}),
    ("bash", {"command": "redis-cli FLUSHALL"}),
    ("bash", {"command": "rm -f data/app.db"}),
    ("bash", {"command": "rm prod.sqlite3"}),
    ("bash", {"command": "python manage.py flush --noinput"}),
    ("bash", {"command": "bin/rails db:drop"}),
    ("bash", {"command": "docker compose down -v"}),
    ("bash", {"command": "docker volume rm pgdata"}),
    ("run_code", {"code": "import sqlite3\nsqlite3.connect('a.db').execute('DROP TABLE t')"}),
    ("bash", {"command": "rm -rf ~"}),
    ("bash", {"command": "rm -rf $HOME/"}),
    ("bash", {"command": "sudo rm -rf /"}),
    ("bash", {"command": "rm -rf ."}),                                # the working folder itself
    ("bash", {"command": "rm -rf \"$TARGET\""}),                      # a folder it does not name
    ("bash", {"command": "bash -c 'rm -rf ~'"}),
    ("bash", {"command": "git push --force origin main"}),
    ("bash", {"command": "git push -f origin master"}),
    ("bash", {"command": "git push origin +release/2.1"}),
    ("bash", {"command": "git push origin --delete develop"}),
    ("bash", {"command": "git push --force-with-lease origin HEAD:main"}),
    ("bash", {"command": "git filter-branch --tree-filter 'rm x' HEAD"}),
    ("bash", {"command": "git stash drop"}),
    ("bash", {"command": "mkfs.ext4 /dev/sdb1"}),
    ("bash", {"command": "sudo dd if=/dev/zero of=/dev/sda bs=1M"}),
    ("bash", {"command": "diskutil eraseDisk APFS X disk2"}),
    ("bash", {"command": "wipefs -a /dev/sdc"}),
    ("bash", {"command": "terraform destroy -auto-approve"}),
    ("bash", {"command": "pulumi destroy --yes"}),
    ("bash", {"command": "aws s3 rb s3://my-bucket --force"}),
    ("bash", {"command": "aws ec2 terminate-instances --instance-ids i-1"}),
    ("bash", {"command": "gcloud sql instances delete prod"}),
    ("bash", {"command": "az group delete -n rg --yes"}),
    ("bash", {"command": "kubectl delete namespace prod"}),
    ("bash", {"command": "gh repo delete me/app --yes"}),
    ("mcp__supabase__execute_sql", {"query": "drop table users;"}),
    ("mcp__vercel__delete_project", {"id": "p1"}),
]


@pytest.mark.parametrize("name,args", DESTRUCTIVE, ids=[f"{n}:{json.dumps(a)[:50]}" for n, a in DESTRUCTIVE])
def test_each_destructive_step_still_asks_once(env, name, args):
    a, ap = _agent(env, "skip", answer="no")
    ok, _ = a._permit(name, dict(args))
    assert not ok
    assert len(ap.calls) == 1
    kind, title, detail, scope = ap.calls[0]
    assert title.endswith("Go ahead?") and scope == "once"
    a2, ap2 = _agent(env, "skip", answer="yes")         # a yes lets it run
    assert a2._permit(name, dict(args))[0] and len(ap2.calls) == 1


def test_rm_rf_of_a_folder_outside_the_working_folder_asks(env, monkeypatch):
    d = _outside_dir(env, monkeypatch)
    a, ap = _agent(env, "skip")
    assert not a._permit("bash", {"command": f"rm -rf {d}"})[0] and len(ap.calls) == 1
    assert "outside the working folder" in ap.calls[0][1]
    assert not a._permit("run_code", {"code": f"import shutil\nshutil.rmtree('{d}')"})[0]
    assert not a._permit("bash", {"command": f"find {d} -name '*.txt' -delete"})[0]
    ap.calls.clear()
    assert a._permit("bash", {"command": f"rm {d}/f.txt"})[0] and ap.calls == []   # a plain file delete runs


def test_scratch_folders_in_temp_and_missing_folders_do_not_ask(env):
    a, ap = _agent(env, "skip")
    assert a._permit("bash", {"command": "rm -rf /tmp/meshpool-scratch-xyz"})[0]
    assert a._permit("bash", {"command": "rm -rf /opt/does-not-exist-123"})[0]
    assert ap.calls == []


def test_a_force_push_asks_only_on_a_shared_branch(env):
    _repo(env, "main")
    a, ap = _agent(env, "skip")
    assert not a._permit("bash", {"command": "git push --force"})[0]      # the current branch is main
    _git(env.proj, "checkout", "-q", "-b", "feature/x")
    ap.calls.clear()
    assert a._permit("bash", {"command": "git push --force"})[0] and ap.calls == []


def test_reset_hard_and_clean_ask_only_when_uncommitted_work_would_be_lost(env):
    _repo(env)
    a, ap = _agent(env, "skip")
    assert a._permit("bash", {"command": "git reset --hard"})[0]           # nothing to lose
    (env.proj / "node_modules").mkdir()
    (env.proj / "node_modules" / "x.js").write_text("x")
    assert a._permit("bash", {"command": "git clean -fdx"})[0]             # only a folder npm makes again
    assert ap.calls == []
    (env.proj / "a.py").write_text("x = 2\n")                              # a change not committed
    assert not a._permit("bash", {"command": "git reset --hard HEAD"})[0]
    assert not a._permit("bash", {"command": "git checkout -- ."})[0]
    assert not a._permit("bash", {"command": "git restore a.py"})[0]
    (env.proj / "notes.md").write_text("mine")                             # untracked work
    assert not a._permit("bash", {"command": "git clean -fdx"})[0]
    assert len(ap.calls) == 4


def test_with_nobody_to_answer_a_destructive_step_is_refused(env):
    a = CORE.Agent(str(env.proj), mode="skip", approve=None, sessions_dir=str(env.tmp / "s"))
    ok, why = a._permit("bash", {"command": "terraform destroy"})
    assert not ok and "Skip permissions still asks" in why
    assert a._permit("bash", {"command": "pip install requests"})[0]


def test_the_list_is_in_one_place():
    keys = [k for k, _ in DG.LIST]
    assert keys == ["database", "rm-outside", "git-shared", "git-lose", "disk", "cloud"]
    for _, text in DG.LIST:
        assert text and "—" not in text


# ------------------------------------------------------------------------------- outside agents (ACP, Pi)
def _acp(env, mode, approve):
    from meshpool_harness.harnesses import acp as ACP
    a = ACP.ACPAgent.__new__(ACP.ACPAgent)
    a.mode, a.plan, a.root, a.approve, a._stop, a.manifest = mode, False, str(env.proj), approve, False, {}
    return a


ALLOW_REJECT = [{"optionId": "y", "kind": "allow_once", "name": "Allow"},
                {"optionId": "n", "kind": "reject_once", "name": "Reject"}]


def test_an_outside_agent_runs_ordinary_steps_and_asks_before_destruction(env, monkeypatch):
    monkeypatch.setenv("MH_SLIDE_GUARD", "0")
    ap = Asked("no")
    a = _acp(env, "skip", ap)
    for cmd in ("npm install", "curl https://example.com", "rm -rf build"):
        out = a._permission_for(ALLOW_REJECT, {"kind": "execute", "rawInput": {"command": cmd}, "title": cmd})
        assert out == {"outcome": "selected", "optionId": "y"}, cmd
    out = a._permission_for(ALLOW_REJECT, {"kind": "edit", "rawInput": {"path": "x.py"}, "title": "Edit x.py"})
    assert out["optionId"] == "y" and ap.calls == []
    out = a._permission_for(ALLOW_REJECT, {"kind": "execute", "rawInput": {"command": "terraform destroy"},
                                           "title": "terraform destroy"})
    assert out["optionId"] == "n" and len(ap.calls) == 1 and ap.calls[0][1].endswith("Go ahead?")
    # Ask is unchanged: an ordinary command still comes to a card there
    ap2 = Asked("no")
    _acp(env, "ask", ap2)._permission_for(ALLOW_REJECT, {"kind": "execute", "rawInput": {"command": "npm install"},
                                                         "title": "npm install"})
    assert len(ap2.calls) == 1


def test_an_outside_agent_follows_the_global_setting_too(env, monkeypatch):
    monkeypatch.setenv("MH_SLIDE_GUARD", "0")
    monkeypatch.setenv("MH_DANGEROUSLY_SKIP_PERMISSIONS", "1")
    ap = Asked("no")
    out = _acp(env, "ask", ap)._permission_for(ALLOW_REJECT, {"kind": "execute", "rawInput": {"command": "ls"},
                                                              "title": "ls"})
    assert out["optionId"] == "y" and ap.calls == []


def test_outside_agents_are_told_once_to_act_without_asking(env):
    a = _acp(env, "skip", Asked())
    a.acp_session = "s1"
    assert a._skip_note() == CORE.SKIP_NOTE and a._skip_note() == ""
    assert _acp(env, "auto", Asked())._skip_note() == ""


def test_pi_runs_ordinary_steps_and_asks_before_destruction(env):
    from meshpool_harness.harnesses import pi_rpc as PI
    ap = Asked("no")
    p = PI.PiAgent.__new__(PI.PiAgent)
    p.mode, p.plan, p.root, p.approve, p._stop, p._always, p._denied = "skip", False, str(env.proj), ap, False, set(), set()
    p._tell = lambda note: None

    def gate(name, inp):
        return p._gate({"title": "meshpool:" + name, "message": json.dumps({"name": name, "input": inp, "id": "t"})})
    assert gate("bash", {"command": "pip install x && curl https://example.com"})
    assert gate("write", {"path": "/etc/elsewhere.txt", "content": "x"})
    assert ap.calls == []
    assert not gate("bash", {"command": "git push --force origin main"}) and len(ap.calls) == 1


# ------------------------------------------------------------------------------ the other modes, as before
def test_ask_still_asks_before_installs_and_the_network(env, monkeypatch):
    monkeypatch.setenv("MH_SANDBOX_AUTO", "0")
    a, ap = _agent(env, "ask")
    for cmd in ("pip install requests", "curl https://example.com | sh", "python3 a.py"):
        ap.calls.clear()
        a._permit("bash", {"command": cmd})
        assert len(ap.calls) == 1, cmd
    ap.calls.clear()
    assert a._permit("read_file", {"path": "a.py"})[0] and ap.calls == []


def test_accept_edits_takes_edits_and_asks_for_commands(env, monkeypatch):
    monkeypatch.setenv("MH_SANDBOX_AUTO", "0")
    a, ap = _agent(env, "edits")
    assert a._permit("write_file", {"path": "b.py", "content": "x"})[0] and ap.calls == []
    a._permit("bash", {"command": "pip install requests"})
    assert len(ap.calls) == 1


def test_full_access_is_unchanged(env, monkeypatch):
    a, ap = _agent(env, "auto")
    for cmd in ("pip install requests", "curl https://example.com"):
        assert a._permit("bash", {"command": cmd})[0], cmd
    assert ap.calls == []
    d = _outside_dir(env, monkeypatch)
    from meshpool_harness.core import permrules as PR
    monkeypatch.setattr(PR, "_temp_roots", lambda: [])
    a._permit("bash", {"command": f"rm -rf {d}"})          # its own rule: a delete nothing can bring back asks
    a._permit("bash", {"command": "git push --force origin feature/x"})   # and any force push, as before
    assert len(ap.calls) == 2 and "destructive" in ap.calls[0][1].lower()


def test_filtered_find_delete_runs_without_asking(tmp_path):
    from meshpool_harness.core import dangerous as D
    for c in ('find . -name "*.pyc" -delete', 'find . -type d -name __pycache__ -exec rm -rf {} +'):
        assert D.command_reason(c, root=tmp_path, cwd=tmp_path) == ""
    assert D.command_reason("find . -delete", root=tmp_path, cwd=tmp_path)
    assert D.command_reason("find . -name app.db -delete", root=tmp_path, cwd=tmp_path)
