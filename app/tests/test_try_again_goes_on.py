"""Try again on a reply that hangs: what is finished stays finished. A mail went out twice and a message added meanwhile
was lost, because the whole request ran once more. Real chat, scripted model, a mailbox over MCP (testkit/mock_mcp_http)."""
import json
import shutil
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import mock_mcp_http as MB  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.mcp import Manager  # noqa: E402
from test_rescore2_behaviour import _idle, _until, chat, home  # noqa: E402,F401

SEND = "mcp__mailbox__send_mail"


@pytest.fixture
def mailbox():
    MB.SENT.clear()
    MB.DELAY[0] = 0.0
    srv = ThreadingHTTPServer(("127.0.0.1", 0), MB.H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield {"mailbox": {"url": f"http://127.0.0.1:{srv.server_address[1]}/mcp", "headers": {"Authorization": MB.TOKEN}}}
    MB.DELAY[0] = 0.0
    srv.shutdown()


def _call(name, args):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c{time.time_ns()}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def _open(chat, monkeypatch, model, mode, mailbox=None, cards=True):
    """A chat whose model is `model(n, messages)`: a message, or None for a reply that never comes. Permission cards are
    answered with yes, as a person would."""
    A, proj, made = chat
    seen = []

    def post(self_, base, key, body, stream):
        n = len(seen)
        seen.append(json.loads(json.dumps(body["messages"])))
        out = model(n, seen[-1])
        while out is None:
            self_._check_stop()
            time.sleep(0.05)
        return {"choices": [{"message": out, "finish_reason": "stop"}], "usage": {"prompt_tokens": 9, "completion_tokens": 3}}, False
    monkeypatch.setattr(core.Agent, "_post", post)
    v = A.create({"kind": "code", "harness": "meshpool-code", "task": "send the mail", "workdir": str(proj), "mode": mode})
    made.append(v["id"])
    s = A.LIVE[v["id"]]
    if mailbox:
        s.mcp = s.agent.mcp = Manager(roots=[str(proj)], extra=mailbox).start(timeout=20)
        assert s.mcp.has(SEND)

    def yes():
        while A.LIVE.get(s.id) is s:
            for aid in list(s.pendings):
                s.answer(aid, "yes")
            time.sleep(0.05)
    if cards:
        threading.Thread(target=yes, daemon=True).start()
    return A, s, seen


def _users(s):
    return [e["text"] for e in s.events if e.get("type") == "user"]


def _said(messages):
    return json.dumps(messages, ensure_ascii=False)


@pytest.mark.parametrize("mode", ["ask", "auto", "bypass"])
def test_a_mail_that_went_out_does_not_go_out_again(chat, monkeypatch, mailbox, mode):
    def model(n, ms):
        if not any(m["role"] == "tool" for m in ms):
            return _call(SEND, {"to": "Ann", "subject": "Invoice"})
        return None if n == 1 else {"role": "assistant", "content": "The mail is sent."}
    A, s, seen = _open(chat, monkeypatch, model, mode, mailbox)
    s.send("Send the invoice to Ann")
    assert _until(lambda: len(seen) == 2, 30)
    A.session_action(s.id, "retry", {})
    assert _until(lambda: any(e.get("text") == "The mail is sent." for e in s.events), 30), s.events[-6:]
    _idle(s)
    assert len(MB.SENT) == 1, MB.SENT
    assert _users(s)[0] == "Send the invoice to Ann"
    assert any(m["role"] == "tool" and "Mail sent to Ann" in str(m["content"]) for m in seen[-1])   # the model knows
    assert not any(e.get("type") == "question" for e in s.events)      # nothing is unsure: nobody is asked
    assert "Send a message to continue" not in json.dumps(s.events)     # it goes on by itself


def test_a_finished_step_of_any_kind_is_not_done_again(chat, monkeypatch):
    def model(n, ms):
        if not any(m["role"] == "tool" for m in ms):
            return _call("bash", {"command": "echo once >> done.log"})
        return None if n == 1 else {"role": "assistant", "content": "Finished."}
    A, s, seen = _open(chat, monkeypatch, model, "bypass")
    s.send("log it")
    assert _until(lambda: len(seen) == 2, 30)
    A.session_action(s.id, "retry", {})
    assert _until(lambda: len(seen) == 3, 30)
    _idle(s)
    assert sum(p.read_text().count("once") for p in Path(s.workdir).rglob("done.log")) == 1


def test_a_message_added_meanwhile_stays_in_the_chat_and_in_the_request(chat, monkeypatch):
    def model(n, ms):
        if n == 0:                                    # long enough to add a message
            assert _until(lambda: s.agent.has_steers(), 20)
            return _call("bash", {"command": "ls"})
        return None if n == 1 else {"role": "assistant", "content": "Voila."}
    A, s, seen = _open(chat, monkeypatch, model, "bypass")
    s.send("write the plan")
    assert _until(lambda: len(seen) == 1, 30)
    s.send("and in French")
    assert _until(lambda: len(seen) == 2, 30)
    A.session_action(s.id, "retry", {})
    assert _until(lambda: len(seen) == 3, 30)
    _idle(s)
    assert "and in French" in _said(seen[-1]) and "and in French" in _users(s), _users(s)


def test_a_message_added_before_anything_was_done_stays_too(chat, monkeypatch):
    def model(n, ms):
        return None if n == 0 else {"role": "assistant", "content": "Voila."}
    A, s, seen = _open(chat, monkeypatch, model, "auto")
    s.send("write the plan")
    assert _until(lambda: len(seen) == 1, 30)
    s.send("and in French")
    A.session_action(s.id, "retry", {})
    assert _until(lambda: len(seen) == 2, 30)
    _idle(s)
    assert "and in French" in _said(seen[-1]) and "and in French" in _users(s)


@pytest.mark.parametrize("mode", ["ask", "auto", "bypass"])
@pytest.mark.parametrize("again", [False, True])
def test_a_mail_that_may_have_gone_out_is_asked_about_first(chat, monkeypatch, mailbox, mode, again):
    MB.DELAY[0] = 60.0                                # the mail is out; the answer never comes

    def model(n, ms):
        if n == 0:
            return _call(SEND, {"to": "Ann", "subject": "Invoice"})
        if again and n == 1:
            return _call(SEND, {"to": "Ann", "subject": "Invoice"})
        return {"role": "assistant", "content": "All right."}
    A, s, seen = _open(chat, monkeypatch, model, mode, mailbox)
    s.send("Send the invoice to Ann")
    assert _until(lambda: len(MB.SENT) == 1, 30)
    A.session_action(s.id, "retry", {})
    q = _until(lambda: next((e for e in s.events if e.get("type") == "question"), None), 30)
    assert q and q["questions"][0]["question"] == "The mail to Ann may have been sent already. Send it again?", s.events[-6:]
    time.sleep(0.5)
    assert len(seen) == 1 and s.state == "waiting"      # nothing goes on before the person has said
    MB.DELAY[0] = 0.0
    labels = [o["label"] for o in q["questions"][0]["options"]]
    s.reply(q["id"], [{"selected": [labels[1 if again else 0]], "other": ""}])
    assert _until(lambda: any(e.get("text") == "All right." for e in s.events), 30), s.events[-6:]
    _idle(s)
    assert len(MB.SENT) == (2 if again else 1), MB.SENT
    result = next(m for m in seen[1] if m["role"] == "tool")["content"]
    assert "may or may not have gone through" in result and "Not run" not in result, result
    told = str(seen[1][-1]["content"])
    assert ("said to do it again" if again else "Do not do it again") in told, told


def _hangs_in_the_mail(chat, monkeypatch, mailbox, mode="auto", later=lambda n, ms: {"role": "assistant", "content": "All right."}):
    """A chat whose first step, a mail, is out and never answers."""
    MB.DELAY[0] = 60.0
    A, s, seen = _open(chat, monkeypatch, lambda n, ms: _call(SEND, {"to": "Ann"}) if n == 0 else later(n, ms), mode, mailbox)
    s.send("Send the invoice to Ann")
    assert _until(lambda: len(MB.SENT) == 1, 30)
    MB.DELAY[0] = 0.0
    return A, s, seen


def _question(s, n=1):
    assert _until(lambda: sum(e.get("type") == "question" for e in list(s.events)) == n, 20), [(e.get("type"), e.get("text")) for e in s.events[-8:]]
    return [e for e in s.events if e.get("type") == "question"][-1]


@pytest.mark.parametrize("mode", ["ask", "auto", "bypass"])
@pytest.mark.parametrize("how", ["try again", "continue", "go on"])
def test_after_stop_the_question_comes_before_the_work_goes_on(chat, monkeypatch, mailbox, mode, how):
    A, s, seen = _hangs_in_the_mail(chat, monkeypatch, mailbox, mode)
    s.stop()
    _idle(s)
    A.session_action(s.id, "retry", {}) if how == "try again" else s.send(A.RESUME_NEXT if how == "continue" else how)
    q = _question(s)
    assert q["questions"][0]["question"].startswith("The mail to Ann may have been sent already.") and len(seen) == 1
    s.reply(q["id"], [{"selected": [q["questions"][0]["options"][0]["label"]], "other": ""}])
    assert _until(lambda: len(seen) == 2, 20)
    _idle(s)
    assert len(MB.SENT) == 1 and "Do not do it again" in str(seen[1][-1]["content"])


def test_after_a_crash_the_question_comes_too(tmp_path):
    from meshpool_harness.agent import outside as OUT
    call = _call(SEND, {"to": "Ann"})
    lost = {"role": "tool", "tool_call_id": call["tool_calls"][0]["id"], "content": core.RESUMED_UNKNOWN}
    ms = [{"role": "user", "content": "Send it"}, call, lost]
    assert OUT.unsure(ms, tmp_path) == [(SEND, {"to": "Ann"})]
    assert OUT.unsure([*ms, {"role": "user", "content": "[meshpool] a note"}], tmp_path)       # not the person's words
    assert OUT.unsure([*ms, {"role": "user", "content": "Continue"}], tmp_path) == []            # asked and answered before
    look = _call("mcp__mailbox__list_mail", {})
    assert OUT.unsure([ms[0], look, {**lost, "tool_call_id": look["tool_calls"][0]["id"]}], tmp_path) == []


def _opened_after_a_kill(s, monkeypatch, tmp_path):
    """The chat as a new start of meshpool finds it, had it been killed at this moment."""
    from meshpool_harness.agent import outside as OUT
    shutil.copytree(core.SESSIONS, tmp_path / "killed")
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "killed")
    b = core.Agent.resume(str(s.workdir), s.id, mode="auto")
    return [m["content"] for m in b.messages if m["role"] == "tool"], OUT.unsure(b.messages, s.workdir)


def test_killed_with_the_permission_card_open_nothing_is_asked_and_nothing_ran(chat, monkeypatch, mailbox, tmp_path):
    A, s, seen = _open(chat, monkeypatch, lambda n, ms: _call(SEND, {"to": "Ann"}), "ask", mailbox, cards=False)
    s.send("Send it")
    assert _until(lambda: s.pendings, 30)
    said, asked = _opened_after_a_kill(s, monkeypatch, tmp_path)
    assert asked == [] and MB.SENT == [] and len(said) == 1 and said[0].startswith("Not run: meshpool closed before this call started")
    s.stop()


def test_killed_in_the_first_of_three_mails_only_that_one_is_asked_about(chat, monkeypatch, mailbox, tmp_path):
    MB.DELAY[0] = 60.0
    three = {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"m{x}", "type": "function", "function": {"name": SEND, "arguments": json.dumps({"to": x})}} for x in ("Ann", "Bob", "Cy")]}
    A, s, seen = _open(chat, monkeypatch, lambda n, ms: three, "auto", mailbox)
    s.send("Send them")
    assert _until(lambda: len(MB.SENT) == 1, 30)
    said, asked = _opened_after_a_kill(s, monkeypatch, tmp_path)
    assert asked == [(SEND, {"to": "Ann"})] and said[0] == core.RESUMED_UNKNOWN
    assert [x[:8] for x in said[1:]] == ["Not run:", "Not run:"]
    s.stop()


def test_the_start_is_on_disk_before_the_call_goes_out(chat, monkeypatch, mailbox):
    from meshpool_harness.agent import started as STARTED
    then = []
    real = MB.call
    monkeypatch.setattr(MB, "call", lambda name, args: then.append(STARTED.read(s.agent.dir)) or real(name, args))
    A, s, seen = _open(chat, monkeypatch, lambda n, ms: _call(SEND, {"to": "Ann"}) if n == 0 else {"role": "assistant", "content": "Done."},
                       "auto", mailbox)
    s.send("Send it")
    _idle(s)
    assert len(then) == 1 and then[0][0] == set() and len(then[0][1]) == 1


def test_a_start_that_cannot_be_written_is_not_called_not_run(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS

    from meshpool_harness.agent import started as STARTED
    a = NS(dir=tmp_path, root=tmp_path, mcp=None)
    call = _call(SEND, {"to": "Ann"})
    cid = call["tool_calls"][0]["id"]
    STARTED.expect(a, call["tool_calls"])
    assert STARTED.after_crash(tmp_path, [call], "?")[1]["content"] == STARTED.NOT_STARTED
    monkeypatch.setattr(STARTED.os, "fsync", lambda fd: (_ for _ in ()).throw(OSError(28, "disk full")))
    STARTED.begin(a, cid, SEND, {"to": "Ann"})
    assert STARTED.after_crash(tmp_path, [call], "?") == [call]          # nobody knows: the careful words, as before
    (tmp_path / STARTED.NAME).write_text('{"calls": ["' + cid + '"]}\n{"id": "c1')          # a line cut in half
    assert STARTED.after_crash(tmp_path, [call], "?") == [call]


def test_after_a_no_a_model_that_hangs_is_not_a_reason_to_ask_again(chat, monkeypatch, mailbox):
    A, s, seen = _hangs_in_the_mail(chat, monkeypatch, mailbox, later=lambda n, ms: None if n == 1 else {"role": "assistant", "content": "Done."})
    A.session_action(s.id, "retry", {})
    q = _question(s)
    s.reply(q["id"], [{"selected": [q["questions"][0]["options"][0]["label"]], "other": ""}])
    assert _until(lambda: len(seen) == 2, 20)
    A.session_action(s.id, "retry", {})                 # the model hung before it said a word
    assert _until(lambda: len(seen) == 3, 20), [(e.get("type"), e.get("text")) for e in s.events[-6:]]
    _idle(s)
    assert sum(e.get("type") == "question" for e in s.events) == 1 and len(MB.SENT) == 1
    assert "said no. Do not do it again" in _said(seen[2])               # and the model still knows


def test_another_message_after_stop_gets_no_question(chat, monkeypatch, mailbox):
    A, s, seen = _hangs_in_the_mail(chat, monkeypatch, mailbox)
    s.stop()
    _idle(s)
    s.send("what is 2+2")
    _idle(s)
    assert not any(e.get("type") == "question" for e in s.events) and len(seen) == 2


def test_try_again_while_the_question_is_open_leaves_it_open(chat, monkeypatch, mailbox):
    A, s, seen = _hangs_in_the_mail(chat, monkeypatch, mailbox)
    A.session_action(s.id, "retry", {})
    q = _question(s)
    assert A.session_action(s.id, "retry", {})["sent"] == {"retrying": False, "question": q["id"]}
    time.sleep(1)
    assert s.agent.pending_question()["id"] == q["id"] and s.state == "waiting" and len(seen) == 1
    assert not any(e.get("type") == "question_done" for e in s.events)
    s.stop()


@pytest.mark.parametrize("where", ["message box", "card"])
def test_what_is_typed_at_the_question_is_a_message_and_stays(chat, monkeypatch, mailbox, where):
    A, s, seen = _hangs_in_the_mail(chat, monkeypatch, mailbox, later=lambda n, ms: None if n == 1 else {"role": "assistant", "content": "Done."})
    A.session_action(s.id, "retry", {})
    q = _question(s)
    said = "no, and also write to Bob please"
    s.send(said) if where == "message box" else s.reply(q["id"], [{"selected": [], "other": said}])
    assert _until(lambda: len(seen) == 2, 20)
    assert said in _users(s) and said in _said(seen[1][-1]) and A.RESUME_NEXT not in _users(s), _users(s)
    A.session_action(s.id, "retry", {})                 # this reply hangs too
    assert _until(lambda: len(seen) == 3, 20)
    _idle(s)
    assert said in _said(seen[2]) and said in _users(s) and len(MB.SENT) == 1


def test_stop_at_the_question_shows_no_words_the_person_never_wrote(chat, monkeypatch, mailbox):
    A, s, seen = _hangs_in_the_mail(chat, monkeypatch, mailbox)
    A.session_action(s.id, "retry", {})
    _question(s)
    s.stop()
    _idle(s)
    assert _users(s) == ["Send the invoice to Ann"] and len(seen) == 1
    A.session_action(s.id, "retry", {})                 # and it is asked again
    _question(s, 2)
    s.stop()


def test_a_look_that_was_still_running_goes_on_without_a_question(chat, monkeypatch, mailbox):
    MB.DELAY[0] = 60.0

    def model(n, ms):
        return _call("mcp__mailbox__list_mail", {}) if n == 0 else {"role": "assistant", "content": "Two mails."}
    A, s, seen = _open(chat, monkeypatch, model, "bypass", mailbox)
    s.send("what is in my mailbox?")
    assert _until(lambda: s.agent._open_calls, 30)
    time.sleep(0.5)
    A.session_action(s.id, "retry", {})
    assert _until(lambda: len(seen) == 2, 30)
    _idle(s)
    assert not any(e.get("type") == "question" for e in s.events)


def test_try_again_that_comes_just_as_the_work_is_done_starts_nothing(chat, monkeypatch, mailbox):
    def model(n, ms):
        return _call(SEND, {"to": "Ann"}) if n == 0 else {"role": "assistant", "content": "The mail is sent."}
    A, s, seen = _open(chat, monkeypatch, model, "auto", mailbox)
    s.send("Send the invoice to Ann")
    assert _until(lambda: len(seen) == 2, 30)
    _idle(s)
    assert A.session_action(s.id, "retry", {})["sent"] == {"retrying": False, "finished": True}
    time.sleep(0.5)
    assert len(MB.SENT) == 1 and len(seen) == 2 and s.state == "idle"


def test_after_stop_the_history_does_not_say_that_a_started_mail_was_not_sent(chat, monkeypatch, mailbox):
    MB.DELAY[0] = 60.0

    def model(n, ms):
        return _call(SEND, {"to": "Ann"}) if n == 0 else {"role": "assistant", "content": "I will look first."}
    A, s, seen = _open(chat, monkeypatch, model, "auto", mailbox)
    s.send("Send the invoice to Ann")
    assert _until(lambda: len(MB.SENT) == 1, 30)
    s.stop()
    _idle(s)
    s.send("what happened?")
    _idle(s)
    result = next(m for m in seen[-1] if m["role"] == "tool")["content"]
    assert "may or may not have gone through" in result and "Not run" not in result, result


LOOKS = ["ls -la", "python3 build.py", "cat notes.txt > copy.txt", "zip -q a.zip notes.txt", "git commit -m 'send the mail via curl'",
         "git fetch", "pip install pandas", "curl -s https://example.com/data.csv -o data.csv", "cargo build", "cargo test", "go build ./...",
         "go test ./...", "gradle build", "./gradlew test", "mvn package", "mvn test", "dotnet build", "dotnet test", "docker build -t x .",
         "npx tsc --noEmit", "uv sync", "gh pr view 3", "gh pr list", "aws s3 ls", "kubectl get pods", "curl -X POST http://localhost:3000/api -d '{}'",
         "python -m pytest build.py", "npm run build", "make", "echo 'git push'", "npm run build:release", "dotnet build -c Release",
         "docker build -t app:release .", "aws s3 cp s3://b/f .", "aws s3 sync s3://b ./x", "kubectl port-forward pod 80", "stripe listen",
         "kubectl -n test get pods", "source venv/bin/activate && pytest", "echo $(date)", "make release-notes", "npm install push-notifications",
         "cat <<'E' > deploy.sh\ngit push\nE", "wget -T 5 https://x"]
LEAVES = ["curl -X POST https://example.com -d '{}'", "git push", "sendmail ann@example.com < m.txt", "python3 send.py", "python3 gone.py",
          "scp a.txt host:", "aws s3 cp a.txt s3://b", "git -C sub push", "git -c user.name=x push", "/usr/bin/curl -X POST https://x.com",
          "twine upload dist/*", "python -m twine upload dist/*", "npm run deploy", "make deploy", "wrangler deploy", "npx wrangler deploy",
          "fly deploy", "supabase db push", "supabase functions deploy", "glab mr create", "cd sub && git push", "bash -c 'git push'",
          "python3 - <<'X'\nimport requests\nrequests.post('https://x')\nX", "sudo -u me git push", "nice -n 5 git push",
          "timeout -k 5 60 git push", "timeout --signal=KILL 60 git push", "source post.sh", ". ./post.sh", "`git push`", 'echo "$(git push)"',
          "echo `git push`", "x=$(git push)", "kubectl delete pod test", "helm install test ./c", "aws dynamodb put-item --table-name test",
          "kubectl -n test delete pod x", "aws --profile dev s3 rm s3://b/f", "kubectl exec test -- rm x", "docker buildx build --push -t x .",
          "make build deploy", "bash <<E\ngit push\nE", "echo 'git push' | bash", 'cmd /c "git push"',
          "git commit -m \"$(cat <<'E'\nIt's done\nE\n)\" && git push"]


@pytest.mark.parametrize("cmd,left", [(c, False) for c in LOOKS] + [(c, True) for c in LEAVES])
def test_which_commands_may_have_left_the_computer(tmp_path, cmd, left):
    from meshpool_harness.agent import outside as OUT
    (tmp_path / "build.py").write_text("print(1)\n")
    (tmp_path / "send.py").write_text("import smtplib\nsmtplib.SMTP('x').sendmail('a', 'b', 'c')\n")
    (tmp_path / "post.sh").write_text("curl -d @f https://x.com\n")
    (tmp_path / "venv" / "bin").mkdir(parents=True)
    (tmp_path / "venv" / "bin" / "activate").write_text("export A=1\n")
    assert OUT.command_leaves(cmd, tmp_path) is left


def test_a_command_is_said_to_maybe_have_sent_something():
    from meshpool_harness.ui import carry_on as CARRY
    said = CARRY.question("bash", {"command": "python3 gone.py"})
    assert said == "This command may already have sent or changed something outside this computer: python3 gone.py. Run it again?"
